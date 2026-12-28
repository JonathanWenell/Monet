"""Probe the vendor portal with a temporary home, IBus socket and D-Bus only."""
from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from tools.test import private_session, stop


UNITS = Path(__file__).resolve().parents[1] / "linux/systemd/user"
PORTAL = Path("/usr/libexec/ibus-portal")
UNIT = "monet-input-bus.service"
LINUX = UNITS.parents[1]
CACHE = LINUX / "libexec/monet-input-cache"
BUILD = LINUX / "launchers/cache-input.py"


@unittest.skipUnless(sys.platform == "linux", "IBus account cache")
class KeyboardList(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.share = self.home / "system files"
        self.registry = self.home / "cache/ibus/bus/registry"
        self.seed = self.share / "monet/ibus/registry"
        self.seed.parent.mkdir(parents=True)
        self.env = self.enterContext(private_session())
        self.env.pop("M17NDIR", None)
        self.env.update(HOME=str(self.home), XDG_CACHE_HOME=str(self.home / "cache"),
                        XDG_CONFIG_HOME=str(self.home / ".config"),
                        IBUS_COMPONENT_PATH=str(self.share / "ibus/component"))
        self.write_default(b"first")

    def write_default(self, data):
        self.seed.write_bytes(data)
        self.seed.with_suffix(".sha256").write_text(hashlib.sha256(data).hexdigest() + "\n")

    def prepare(self, **kw):
        subprocess.run([CACHE, self.share], env=dict(self.env, **kw), check=True, timeout=5)

    def test_only_the_image_prepares_the_registry(self):
        install = (LINUX / "install.sh").read_text()
        block = install.split('put 644 "$SRC/share/ibus/component/monet-snippets.xml"', 1)[1]
        self.assertIn('if [ "$IMAGE" = 1 ]; then', block.split("cache-input.py")[0])
        self.assertIn(str(BUILD.relative_to(LINUX)), block.split("\nfi")[0])
        self.assertIn(str(CACHE.relative_to(LINUX)), install)
        self.assertIn(str(CACHE.relative_to(LINUX)), (LINUX / "uninstall.sh").read_text())
        self.assertIn("ExecCondition=@LIBEXECDIR@/monet-input-cache @DATADIR@", (UNITS / UNIT).read_text())

    def test_simultaneous_starts_publish_a_complete_list_and_only_refresh_unchanged_defaults(self):
        jobs = [subprocess.Popen([CACHE, self.share], env=self.env) for _ in range(4)]
        for job in jobs:
            self.assertEqual(job.wait(timeout=8), 0)
        self.assertEqual(self.registry.read_bytes(), b"first")
        info = self.registry.stat()
        self.prepare()
        self.assertEqual(info.st_ctime_ns, self.registry.stat().st_ctime_ns)
        os.utime(self.registry, ns=(0, info.st_mtime_ns))
        self.write_default(b"new")
        self.prepare()
        self.assertEqual(self.registry.read_bytes(), b"new")
        self.registry.write_bytes(b"personal")
        self.write_default(b"newer")
        self.prepare()
        self.prepare(M17NDIR=str(self.home / "custom"))
        self.assertEqual(self.registry.read_bytes(), b"personal")

    def test_custom_keyboards_bypass_and_retire_only_the_matching_default(self):
        self.prepare(IBUS_COMPONENT_PATH="/custom")
        self.prepare(M17NDIR="/custom")
        self.assertFalse(self.registry.exists())
        self.prepare()
        self.assertTrue(self.registry.is_file())
        (self.home / ".m17n.d").mkdir()
        self.prepare()
        self.assertFalse(self.registry.exists())
        (self.home / ".m17n.d").rmdir()
        settings = self.home / "personal/ibus-anthy/engines.xml"
        settings.parent.mkdir(parents=True)
        settings.touch()
        self.prepare(XDG_CONFIG_HOME=str(self.home / "personal"))
        self.assertFalse(self.registry.exists())

    def test_unmanaged_and_special_files_are_preserved(self):
        self.registry.parent.mkdir(parents=True)
        self.registry.write_bytes(b"first")
        self.write_default(b"second")
        self.prepare()
        self.assertEqual(self.registry.read_bytes(), b"first")
        self.registry.unlink()
        self.registry.symlink_to(self.seed)
        self.prepare()
        self.assertTrue(self.registry.is_symlink())
        self.registry.unlink()
        os.mkfifo(self.registry)
        self.prepare()
        self.assertTrue(self.registry.is_fifo())

    def test_damaged_image_cache_does_not_replace_a_good_list_or_block_first_start(self):
        self.seed.write_bytes(b"")
        self.prepare()
        self.assertFalse(self.registry.exists())
        self.write_default(b"good")
        self.prepare()
        self.write_default(b"newer")
        self.seed.write_bytes(b"truncated")
        self.prepare()
        self.assertEqual(self.registry.read_bytes(), b"good")

    def test_repairs_only_a_truncated_copy_of_the_recorded_default(self):
        data = b"IBUS" + bytes(range(256))
        self.write_default(data)
        self.prepare()
        for size in (0, 114, len(data) - 1):
            self.registry.write_bytes(data[:size])
            os.utime(self.registry, ns=(0, 0))
            self.prepare()
            self.assertEqual(self.registry.read_bytes(), data)
        self.registry.write_bytes(data[:110] + b"mine")
        self.prepare()
        self.assertEqual(self.registry.read_bytes(), data[:110] + b"mine")
        self.registry.write_bytes(data[:114])
        self.write_default(data + b"new")
        self.prepare()
        self.assertEqual(self.registry.read_bytes(), data[:114])
        self.registry.with_suffix(".monet").unlink()
        self.prepare()
        self.assertEqual(self.registry.read_bytes(), data[:114])


class PortalOrdering(unittest.TestCase):
    def test_on_demand_only_and_removed_with_monet(self):
        dropin = "ibus-portal.service.d/monet-input.conf"
        ordering = (UNITS / dropin).read_text().splitlines()
        for key in ("Wants=", "After="):
            self.assertIn(key + UNIT, ordering)
        unit = (UNITS / UNIT).read_text()
        self.assertIn("StopWhenUnneeded=yes", unit)
        self.assertIn("ConditionEnvironment=!IBUS_ADDRESS", unit)
        self.assertIn("ConditionEnvironment=XDG_CURRENT_DESKTOP=KDE", unit)
        self.assertIn("Type=dbus\nBusName=org.freedesktop.IBus", unit)
        self.assertNotIn("--replace", unit)
        self.assertNotIn("WantedBy=", unit)
        for path in (UNIT, dropin):
            self.assertIn("$USERUNITDIR/" + path, (UNITS.parents[1] / "install.sh").read_text())
            self.assertIn("/etc/systemd/user/" + path, (UNITS.parents[1] / "uninstall.sh").read_text())

    @unittest.skipUnless(sys.platform == "linux" and PORTAL.is_file()
                         and Path("/usr/bin/ibus-daemon").is_file()
                         and shutil.which("busctl") and shutil.which("dbus-daemon"), "needs Fedora IBus and D-Bus")
    def test_new_and_existing_bus_serve_real_input_contexts(self):
        with private_session() as env, ExitStack() as processes:
            for key in ("IBUS_ADDRESS", "IBUS_USE_PORTAL", "DBUS_STARTER_ADDRESS",
                        "DBUS_STARTER_BUS_TYPE", "XMODIFIERS"):
                env.pop(key, None)
            env.update(IBUS_ADDRESS_FILE=str(Path(env["HOME"]) / "bus.addr"),
                       GSETTINGS_BACKEND="memory", XDG_SESSION_TYPE="wayland")
            # Only load our component and the basic keyboard. Do not start
            # registry generators belonging to the host's other engines.
            share = Path(env["HOME"]) / "share"
            components = share / "ibus/component"
            components.mkdir(parents=True)
            source = UNITS.parents[1] / "share/ibus/component/monet-snippets.xml"
            shutil.copyfile(source, components / source.name)
            shutil.copyfile("/usr/share/ibus/component/simple.xml", components / "simple.xml")
            env.update(IBUS_COMPONENT_PATH=str(components))
            (share / "monet").mkdir()
            runpy.run_path(str(BUILD))["prepare_image"](share)
            data = (share / "monet/ibus/registry").read_bytes()
            cache = Path(env["XDG_CACHE_HOME"]) / "ibus/bus/registry"
            unit = dict(line.split("=", 1) for line in (UNITS / UNIT).read_text().splitlines()
                        if line.startswith("Exec"))
            condition = shlex.split(unit["ExecCondition"].replace("@LIBEXECDIR@", str(CACHE.parent))
                                    .replace("@DATADIR@", str(share)))

            def run(args):
                return subprocess.run(args, env=env, capture_output=True, text=True, timeout=4)

            def start(args, name):
                log = processes.enter_context((components.parent / (name + ".log")).open("wb"))
                process = subprocess.Popen(args, env=env, start_new_session=True,
                                           stdout=subprocess.DEVNULL, stderr=log)
                processes.callback(stop, process)
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and process.poll() is None:
                    result = run(["busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                  "org.freedesktop.DBus", "GetConnectionUnixProcessID", "s", name])
                    if result.stdout.strip() == f"u {process.pid}":
                        return process
                    time.sleep(.025)
                self.fail(f"{name} did not acquire the expected session name")

            self.assertEqual(run(condition).returncode, 0)
            self.assertEqual(cache.read_bytes(), data)
            # IBus can answer CreateInputContext with zero engines if the
            # header survived an interrupted write. Check the actual list.
            cache.write_bytes(data[:114])
            self.assertEqual(run(condition).returncode, 0)
            self.assertEqual(cache.read_bytes(), data)
            before = cache.stat().st_ctime_ns
            bus = start(shlex.split(unit["ExecStart"]), "org.freedesktop.IBus")
            self.assertEqual(cache.stat().st_ctime_ns, before)
            self.assertIn("monet-snippets", run(["ibus", "list-engine", "--name-only"]).stdout.splitlines())
            for _ in range(2):
                self.assertEqual(run(condition).returncode, 1)
                name = "org.freedesktop.portal.IBus"
                bridge = start([str(PORTAL)], name)
                context = run(["busctl", "--user", "call", name, "/org/freedesktop/IBus",
                               "org.freedesktop.IBus.Portal", "CreateInputContext", "s", "MonetTests"])
                self.assertEqual(context.returncode, 0, context.stderr)
                self.assertIn("/org/freedesktop/IBus/InputContext_", context.stdout)
                bridge.terminate()
                bridge.wait(timeout=3)
                self.assertIsNone(bus.poll())
            self.assertNotIn("GLib-CRITICAL", (components.parent / "org.freedesktop.IBus.log").read_text())
