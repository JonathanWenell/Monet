"""Exercise the public monet-quick launcher as both a command and an imported helper."""
import importlib.util
import marshal
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from unittest import mock


LINUX = Path(__file__).resolve().parents[1] / "linux"


class QuickLauncher(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.command = self.root / "monet-quick"
        self.source = self.root / "monet_quick.py"
        shutil.copyfile(LINUX / "launchers/monet-quick", self.command)

    def compile_cache(self):
        return Path(py_compile.compile(str(self.source), doraise=True,
                                       invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH))

    def invoke(self, *args):
        return subprocess.check_output([sys.executable, "-I", "-B", self.command, *args],
                                       text=True, timeout=15).strip()

    def test_cli_and_module_share_the_public_entry_point_and_module_globals(self):
        shutil.copyfile(LINUX / "libexec/monet-quick", self.source)
        shutil.copyfile(LINUX / "share/monet/monet_runtime/settings_reads.py", self.root / "monet_settings_reads.py")
        self.compile_cache()
        self.assertEqual(self.invoke("say", "Ready %1", "now"), "Ready now")
        loader = SourceFileLoader("monet_quick", str(self.command))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        self.assertEqual(module.__file__, str(self.command))
        module.PREFS = self.root / "prefs.json"
        module.PREFS.write_text('{"snap": false, "glass": "solid"}')
        self.assertFalse(module.prefs()["snap"])

    def test_updated_source_with_same_timestamp_and_size_is_used(self):
        self.source.write_text('print("old")\n')
        cache = self.compile_cache()
        before = self.source.stat()
        self.source.write_text('print("new")\n')
        os.utime(self.source, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertTrue(cache.exists())
        self.assertEqual(self.invoke(), "new")

    def run_doorbell(self, probe):
        self.source.write_text('raise AssertionError("loaded the full helper while idle")\n')
        env = dict(os.environ, XDG_RUNTIME_DIR=str(self.root))
        code = ("import os, runpy, select, sys, time\n"
                "sys.argv = [sys.argv[1], 'listen']\n"
                "fifo = os.path.join(os.environ['XDG_RUNTIME_DIR'], 'monet-settings')\n"
                + probe + "\nrunpy.run_path(sys.argv[0], run_name='__main__')")
        return subprocess.check_output([sys.executable, "-I", "-B", "-c", code, self.command],
                                       env=env, text=True, timeout=5).strip()

    def test_doorbell_rearms_after_an_empty_writer_and_returns_only_two_words(self):
        self.assertEqual(self.run_doorbell("""
original = select.select
messages = iter((b'', b'program    fixture  ignored\\n'))
def send(readers, *args):
    with open(fifo, 'wb', buffering=0) as writer:
        writer.write(next(messages))
    return original(readers, *args)
select.select = send
"""), "program fixture")

    def test_doorbell_waits_for_the_parent_or_hour_without_periodic_wakeups(self):
        self.assertEqual(self.run_doorbell("""
parent, writer = os.pipe()
os.pidfd_open = lambda pid: parent
def parent_exit(readers, write, error, timeout):
    assert parent in readers and 3599 < timeout <= 3600
    print("parent")
    return [parent], [], []
select.select = parent_exit
"""), "parent")
        self.assertEqual(self.run_doorbell("""
os.pidfd_open = lambda pid: os.open(os.devnull, os.O_RDONLY)
now = 0
time.monotonic = lambda: now
def timeout(readers, write, error, seconds):
    global now
    assert seconds == 3600 and now == 0
    now += seconds
    print("deadline")
    return [], [], []
select.select = timeout
"""), "deadline")

    def test_doorbell_restricted_host_stops_when_plasma_changes(self):
        self.assertEqual(self.run_doorbell("""
def denied(pid):
    raise PermissionError()
os.pidfd_open = denied
def changed(readers, write, error, timeout):
    assert len(readers) == 1 and timeout == 1
    print("fallback")
    os.getppid = lambda: -1
    return [], [], []
select.select = changed
"""), "fallback")

    def doorbell_api(self):
        loader = SourceFileLoader("monet_quick", str(LINUX / "libexec/monet-quick"))
        helper = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(helper)
        helper.FIFO = self.root / "monet-settings"
        return helper

    def test_doorbell_never_replaces_files_or_uses_symlinks(self):
        helper = self.doorbell_api()
        fifo = helper.FIFO
        fifo.write_bytes(b"keep")
        for kind in ("file", "link"):
            with self.subTest(kind=kind):
                if kind == "link":
                    fifo.unlink()
                    os.mkfifo(self.root / "other")
                    fifo.symlink_to(self.root / "other")
                self.assertEqual(self.run_doorbell(""), "")
                with mock.patch.object(helper.select, "select", side_effect=AssertionError):
                    helper.listen()
                if kind == "file":
                    self.assertFalse(helper.doorbell("program"))
                    self.assertEqual(fifo.read_bytes(), b"keep")
                else:
                    self.assertTrue(fifo.is_symlink())
                    fd = os.open(self.root / "other", os.O_RDONLY | os.O_NONBLOCK)
                    try:
                        self.assertFalse(helper.doorbell("program"))
                        self.assertEqual(os.read(fd, 16), b"")
                    finally:
                        os.close(fd)

    def test_doorbell_rechecks_the_open_descriptor_and_handles_a_creation_race(self):
        helper = self.doorbell_api()
        os.mkfifo(helper.FIFO)
        other = self.root / "unrelated"
        other.write_bytes(b"unchanged")
        real_open = os.open

        def replaced(path, flags):
            self.assertTrue(flags & os.O_NOFOLLOW)
            return real_open(other, flags)

        with mock.patch.object(os, "open", replaced):
            self.assertFalse(helper.doorbell("program"))
            helper.listen()
        self.assertEqual(other.read_bytes(), b"unchanged")
        self.assertEqual(self.run_doorbell("""
original = os.open
def replaced(path, flags, *args, **kwargs):
    if str(path) == fifo:
        assert flags & os.O_NOFOLLOW
        return original(os.path.join(os.path.dirname(fifo), 'unrelated'), flags)
    return original(path, flags, *args, **kwargs)
os.open = replaced
"""), "")
        # A concurrent creator left the expected FIFO. It remains usable.
        fd = os.open(helper.FIFO, os.O_RDONLY | os.O_NONBLOCK)
        try:
            with mock.patch.object(os, "getuid", return_value=os.getuid() + 1):
                self.assertFalse(helper.doorbell("program foreign"))
                helper.listen()
            self.assertEqual(self.run_doorbell("os.getuid = lambda: -1"), "")
            self.assertTrue(helper.doorbell("program fixture"))
            self.assertEqual(os.read(fd, 256), b"program fixture\n")
        finally:
            os.close(fd)

    def test_idle_service_defers_commands_until_a_shared_interface_appears(self):
        # No firewall or socket operations. Exercise the installed entry
        # point through a symlink, with a slow reader and a simulated clock.
        self.source.write_text('print("watching")\n')
        (self.root / "monet-secure").write_text("""
import time
SHARED = 'fixture'
now = 0
def sleep(seconds):
    global now
    print('sleep', seconds)
    now += seconds
time.monotonic = lambda: now
time.sleep = sleep
zones = iter([None, {}, {'fixture': {'interfaces': []}},
              {'other': {'interfaces': ['test0']}}, {'fixture': {'interfaces': ['test1']}}])
def active_zones():
    global now
    now += 3
    return next(zones)
""")
        shortcut = self.root / "commands/monet-quick"
        shortcut.parent.mkdir()
        shortcut.symlink_to(self.command)
        env = dict(os.environ, LOGNAME="tester", USER="tester")
        out = subprocess.check_output([sys.executable, "-I", "-B", shortcut, "listening"],
                                      env=env, text=True, timeout=5)
        self.assertEqual(out.splitlines(), ["sleep 57"] * 4 + ["watching"])
        self.assertEqual(self.invoke("say"), "watching")

    def test_idle_service_skips_guests_and_keeps_retry_for_older_readers(self):
        self.source.write_text('print("retry in watcher")\n')
        reader = self.root / "monet-secure"

        def listen(account):
            return subprocess.check_output([sys.executable, "-I", "-B", self.command, "listening"],
                                           env=dict(os.environ, LOGNAME=account, USER=account),
                                           text=True, timeout=5).strip()

        self.assertEqual(listen("tester"), "retry in watcher")
        reader.write_text('raise SyntaxError()\n')
        self.assertEqual(listen("tester"), "retry in watcher")
        reader.write_text('SHARED = "fixture"\n')
        self.assertEqual(listen("tester"), "retry in watcher")
        reader.write_text('raise AssertionError("guest should not read the zone")\n')
        self.assertEqual(listen("guest"), "")

    def test_listener_rechecks_a_disconnected_interface_before_scanning(self):
        shutil.copyfile(LINUX / "libexec/monet-quick", self.source)
        self.compile_cache()
        (self.root / "monet-secure").write_text("""
import time
from pathlib import Path
SHARED = 'fixture'
def active_zones():
    print('check')
    marker = Path(__file__).with_name('connected')
    if marker.exists():
        return {}
    marker.touch()
    return {SHARED: {'interfaces': ['test0']}}
def sleep(seconds):
    assert 50 < seconds <= 60
    print('idle')
    raise SystemExit(0)
time.sleep = sleep
""")
        # A connection disappearing during startup must skip all socket
        # and permission checks and return to the idle interval.
        out = subprocess.check_output([sys.executable, "-I", "-B", self.command, "listening"],
                                      env=dict(os.environ, LOGNAME="tester", USER="tester", PATH=str(self.root)),
                                      text=True, timeout=5)
        self.assertEqual(out.splitlines(), ["check", "check", "idle"])

    @unittest.skipUnless(hasattr(sys, "get_lazy_imports"), "Python with deferred imports")
    def test_short_command_skips_unrelated_imports_in_the_installed_launcher(self):
        shutil.copyfile(LINUX / "libexec/monet-quick", self.source)
        self.compile_cache()
        # Inspect the command itself, without the test runner's imports. Keep
        # the full source-verified launcher in the measured path.
        probe = """
import sys
before = set(sys.modules)
sys.argv = sys.argv[1:]
__file__ = sys.argv[0]
try:
    exec(compile(open(__file__, 'rb').read(), __file__, 'exec'))
finally:
    unexpected = (set(sys.modules) - before) & {'getpass', 'subprocess', 'tempfile'}
    if unexpected:
        raise RuntimeError(sorted(unexpected))
"""
        output = subprocess.check_output([sys.executable, "-I", "-B", "-c", probe,
                                          self.command, "say", "Ready %1", "now"],
                                         text=True, timeout=15)
        self.assertEqual(output.strip(), "Ready now")

    def test_missing_or_incomplete_cache_runs_the_source(self):
        self.source.write_text('print("ready")\n')
        cache = self.compile_cache()
        header = cache.read_bytes()[:16]
        for payload in (b"", marshal.dumps(None)):
            with self.subTest(payload=payload):
                cache.write_bytes(header + payload)
                self.assertEqual(self.invoke(), "ready")
        cache.unlink()
        self.assertEqual(self.invoke(), "ready")
