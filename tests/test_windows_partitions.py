"""Partition retries use saved identities; all storage is fake or disposable files."""
from contextlib import contextmanager, nullcontext, redirect_stdout
import copy
import errno
import fcntl
import hashlib
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import URLError

from tests.test_installer import load


class ManualWindowsMedia(unittest.TestCase):
    def setUp(self):
        self.quick = load("linux/libexec/monet-quick", "windows_iso_picker_fixture")
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)

    def test_recovery_only_authorizes_the_installed_preparer_after_fresh_review(self):
        q = self.quick
        q.LIBEXECDIR = str(self.folder / "system")
        installed = Path(q.LIBEXECDIR) / "monet-prepare-windows"
        installed.parent.mkdir()
        installed.write_text("older installer")
        q.__file__ = str(self.folder / "monet_quick.py")
        preview = self.folder / "monet-windows-inspect"
        preview.write_text("--reinstall-windows")
        token = "b" * 64
        probe = json.dumps(dict(state="available", token=token))
        usb = SimpleNamespace(active=lambda: False)
        with patch.object(q, "windows_setup_running", return_value=False), \
                patch.object(q, "windows_usb_module", return_value=usb), \
                patch.object(q, "read_text", return_value="installed"), \
                patch.object(q, "run", return_value=probe) as inspect, patch.object(q, "ok", return_value=True) as launch:
            self.assertEqual(q.windows_recovery_review("repair"), {"state": "update"})
            inspect.assert_called_once_with(str(preview), "--review-windows", "repair")
            self.assertFalse(q.start_windows_recovery("reinstall", token))
            installed.write_text("--repair-windows --reinstall-windows")
            self.assertFalse(q.start_windows_recovery("reinstall", "a" * 64))
            self.assertFalse(q.start_windows_recovery("format", token))
            usb.active = lambda: True
            self.assertFalse(q.start_windows_recovery("reinstall", token))
            usb.active = lambda: False
            inspect.return_value = "{}"
            self.assertFalse(q.start_windows_recovery("repair", token))
            launch.assert_not_called()
            inspect.return_value = probe
            self.assertTrue(q.start_windows_recovery("repair", token))
            self.assertEqual(launch.call_args.args[-4:], ("pkexec", str(installed), "--repair-windows", token))

    def write_iso(self, path, blocks_written=24):
        sector = 2048
        descriptor = bytearray(sector)
        descriptor[:7] = b"\x01CD001\x01"
        descriptor[80:84] = (24).to_bytes(4, "little")
        with path.open("wb") as stream:
            stream.seek(16 * sector)
            stream.write(descriptor)
            stream.truncate(blocks_written * sector)

    def test_setup_capacity_failure_requires_a_review_or_an_explicit_iso(self):
        state = self.folder / "windows-setup"
        state.write_text("no-space")
        progress = self.folder / "progress"
        progress.write_text("0\tThe Windows image and drivers exceed the space saved for setup files. Choose a smaller Windows 11 ISO.")
        token = "b" * 64
        iso = self.folder / "Windows 11.iso"
        self.write_iso(iso)
        q = self.quick
        with patch.object(q, "WINDOWS_SETUP_STATUS", state), patch.object(q, "WINDOWS_SETUP_PROGRESS", progress), \
                patch.object(q, "windows_setup_running", return_value=False), \
                patch.object(q, "downloaded_windows_iso", side_effect=AssertionError("do not reselect rejected media")), \
                patch.object(q, "check_windows_space", return_value={"state": "available", "token": token}), \
                patch.object(q, "ok", return_value=True) as launch:
            info = q.windows_setup_state()
            self.assertTrue(info["reviewSetupSpace"])
            self.assertFalse(info["iso"])
            self.assertFalse(q.start_windows_setup())
            self.assertFalse(q.start_windows_setup(retry=True))
            self.assertFalse(q.start_windows_setup(review="a" * 64))
            launch.assert_not_called()
            self.assertTrue(q.start_windows_setup(review=token))
            self.assertEqual(launch.call_args.args[-2:], ("prepare-windows-space", token))
            progress.unlink()
            marker = self.folder / "windows-media-limit"
            marker.write_text("download 8412 8192\n")
            self.assertEqual(q.windows_setup_state()["mediaLimit"]["required"], 8412)
            for name in ("windows-partitions.json", "windows-space.json", "windows-reserved-mib", "windows-setup-mib"):
                receipt = self.folder / name
                receipt.touch()
                self.assertFalse(q.windows_setup_state()["reviewSetupSpace"])
                self.assertFalse(q.start_windows_setup(review=token))
                receipt.unlink()
            marker.write_text("iso 11500 8192\n")
            self.assertFalse(q.windows_setup_state()["reviewSetupSpace"])
            self.assertFalse(q.start_windows_setup(review=token))
            self.assertTrue(q.start_windows_setup(iso))
            self.assertEqual(launch.call_args.args[-2:], ("--iso", str(iso)))

    def test_partition_conflict_blocks_every_retry_until_the_drive_is_clear(self):
        q = self.quick
        q.WINDOWS_SETUP_STATUS = self.folder / "windows-setup"
        q.WINDOWS_SETUP_STATUS.write_text("failed")
        q.WINDOWS_SETUP_PROGRESS = self.folder / "progress"
        q.WINDOWS_SETUP_PROGRESS.write_text("0\t" + q.WINDOWS_FOREIGN_FS)
        q.WINDOWS_SETUP_LOG = self.folder / "log"
        receipt = self.folder / "windows-partitions.json"
        receipt.touch()
        win = dict(type="part", partlabel="Monet Windows", fstype="ntfs", mountpoints=[None],
                   label="MONETWIN", size=126 << 30)
        setup = dict(type="part", partlabel="Monet Setup", fstype=None, mountpoints=[None])
        root = dict(type="part", children=[dict(type="crypt", mountpoints=["/sysroot"])])
        drive = dict(type="disk", children=[root, win, setup])
        with patch.object(q, "windows_setup_running", return_value=False), \
                patch.object(q, "run") as inventory, patch.object(q, "ok", return_value=True) as launch, \
                patch.object(q, "downloaded_windows_iso", side_effect=AssertionError("irrelevant ISO lookup")):
            inventory.return_value = json.dumps({"blockdevices": [drive]})
            state = q.windows_setup_state()
            self.assertTrue(state["partitionConflict"] and state["reviewDrive"])
            self.assertEqual(state["reviewVolume"], {"name": "MONETWIN", "size": 126 << 30})
            win["label"] = "<img src='unsafe'>"
            inventory.return_value = json.dumps({"blockdevices": [drive]})
            self.assertIsNone(q.windows_setup_state()["reviewVolume"])
            self.assertEqual(state["iso"], "")
            self.assertFalse(q.start_windows_setup())
            self.assertFalse(q.start_windows_setup(retry=True))
            self.assertFalse(q.start_windows_setup(self.folder / "Win11.iso"))
            with patch.object(q, "emit") as emit:
                q.main(["windows-setup-iso"])
                emit.assert_called_once_with(None)
            inventory.return_value = "malformed"
            self.assertFalse(q.start_windows_setup())
            win["fstype"] = None
            setup["mountpoints"] = ["/run/media/test"]
            inventory.return_value = json.dumps({"blockdevices": [drive]})
            self.assertFalse(q.start_windows_setup())
            launch.assert_not_called()
            setup["mountpoints"] = [None]
            inventory.return_value = json.dumps({"blockdevices": [drive]})
            state = q.windows_setup_state()
            self.assertTrue(state["reviewDrive"])
            self.assertFalse(state["partitionConflict"])
            self.assertTrue(q.start_windows_setup())
            self.assertEqual(launch.call_args.args[-1], "prepare-windows")
            receipt.unlink()  # A signature detected before any partition was created.
            inventory.reset_mock()
            self.assertTrue(q.windows_setup_state()["reviewDrive"])
            inventory.assert_not_called()

    def test_reboot_uses_only_the_matching_final_failure_from_the_log(self):
        q = self.quick
        q.WINDOWS_SETUP_STATUS = self.folder / "windows-setup"
        q.WINDOWS_SETUP_STATUS.write_text("failed")
        q.WINDOWS_SETUP_PROGRESS = self.folder / "progress"
        q.WINDOWS_SETUP_LOG = self.folder / "log"
        q.WINDOWS_SETUP_LOG.write_text("previous\n2026-12-27 04:03:48 [0%] " + q.WINDOWS_FOREIGN_FS + "\n")
        self.assertEqual(q.windows_drive_issue("failed", ""), {"blocked": False})
        self.assertFalse(q.windows_drive_issue("failed", "other failure"))
        self.assertFalse(q.windows_drive_issue("download-failed", ""))
        os.utime(q.WINDOWS_SETUP_LOG, (1, 1))
        self.assertFalse(q.windows_drive_issue("failed", ""))
        with q.WINDOWS_SETUP_LOG.open("a") as out:
            out.write("2026-12-27 04:04:48 [0%] another problem\n")
        self.assertFalse(q.windows_drive_issue("failed", ""))

    def test_download_filesystem_shortage_is_still_retryable(self):
        state = self.folder / "windows-setup"
        state.write_text("no-space")
        progress = self.folder / "progress"
        progress.write_text("0\tThere isn't enough free space to download and prepare Windows.")
        q = self.quick
        with patch.object(q, "WINDOWS_SETUP_STATUS", state), patch.object(q, "WINDOWS_SETUP_PROGRESS", progress), \
                patch.object(q, "windows_setup_running", return_value=False), \
                patch.object(q, "downloaded_windows_iso", return_value=None), patch.object(q, "ok", return_value=True):
            self.assertIsNone(q.windows_setup_state()["mediaLimit"])
            self.assertTrue(q.start_windows_setup())

    def test_saved_space_only_downloads_on_request_and_does_not_guess_an_iso(self):
        state = self.folder / "windows-setup"
        state.write_text("reserved\n")
        state.with_name("windows-reserved-mib").write_text("131072\n")
        with patch.object(self.quick, "WINDOWS_SETUP_STATUS", state), \
                patch.object(self.quick, "windows_setup_running", return_value=False), \
                patch.object(self.quick, "suggested_windows_iso", side_effect=AssertionError), \
                patch.object(self.quick, "ok", return_value=True) as run:
            info = self.quick.windows_setup_state()
            self.assertEqual((info["status"], info["reservedMiB"], info["iso"]), ("reserved", 131072, ""))
            self.assertEqual(info["setupMiB"], 8192)
            size = state.with_name("windows-setup-mib")
            size.write_text("0")
            self.assertTrue(self.quick.windows_setup_state()["reservationMissing"])
            self.assertFalse(self.quick.start_windows_setup())
            size.write_text("10240\n")
            self.assertEqual(self.quick.windows_setup_state()["setupMiB"], 10240)
            run.assert_not_called()
            self.assertTrue(self.quick.start_windows_setup())
            self.assertEqual(run.call_args.args[-1], "prepare-windows")
            state.write_text("not-found")
            self.assertFalse(self.quick.start_windows_setup())
            state.write_text("reserved")
            state.with_name("windows-reserved-mib").unlink()
            self.assertTrue(self.quick.windows_setup_state()["reservationMissing"])
            self.assertFalse(self.quick.start_windows_setup())
            run.assert_called_once()

    def test_selected_file_passes_unchanged_to_privileged_preparation(self):
        iso = self.folder / "Windows å #1 $LAB %.ISO"
        iso.write_bytes(b"media fixture")
        with patch.object(self.quick, "read_text", return_value="download-failed"), \
                patch.object(self.quick, "ok", side_effect=[False, True]) as run:
            self.assertEqual(self.quick.main(["windows-setup-start", iso.as_uri().encode().hex()]), 0)
        self.assertEqual(run.call_args.args, (
            "systemd-run", "--user", "--quiet", "--collect", "--expand-environment=no",
            f"--unit={self.quick.WINDOWS_SETUP_UNIT}", "pkexec", f"{self.quick.BINDIR}/monet",
            "helper", "prepare-windows", "--iso", str(iso.resolve()),
        ))

    def test_rejects_unusable_selections(self):
        (self.folder / "empty.iso").touch()
        (self.folder / "download.iso.part").write_bytes(b"partial")
        (self.folder / "directory.iso").mkdir()
        for url in ((self.folder / name).as_uri() for name in
                    ("empty.iso", "download.iso.part", "directory.iso", "missing.iso")):
            self.assertIsNone(self.quick.selected_windows_iso(url.encode().hex()), url)
        self.assertIsNone(self.quick.selected_windows_iso(b"file://remote/windows.iso".hex()))

    def test_offers_complete_windows_media_from_either_download_location(self):
        downloads, custom = (self.folder / name for name in ("Downloads", "Custom"))
        downloads.mkdir()
        custom.mkdir()
        iso = downloads / "Windows11_Client_x64_en-us.iso"
        self.write_iso(iso)
        os.utime(iso, (1, 1))
        self.write_iso(custom / "Win11_incomplete.iso", 20)
        self.write_iso(custom / "Win11.iso.part")
        self.write_iso(custom / "Win10.iso")
        (custom / "Windows 11 linked.iso").symlink_to(iso)
        with patch.object(self.quick, "HOME", self.folder), \
                patch.object(self.quick, "downloads_dir", return_value=custom), \
                patch.object(self.quick, "read_text", side_effect=["download-failed", "0\tMicrosoft blocked the automatic download", ""]), \
                patch.object(self.quick, "ok", return_value=False):
            self.assertEqual(self.quick.windows_setup_state()["iso"], iso.as_uri())
            newer = custom / "Win11_x64.iso"
            self.write_iso(newer)
            self.assertEqual(self.quick.downloaded_windows_iso(), newer)

    def test_first_run_and_settings_share_localized_download_and_desktop_detection(self):
        config = self.folder / ".config"
        config.mkdir()
        (config / "user-dirs.dirs").write_text(
            'XDG_DESKTOP_DIR="$HOME/Skrivbord"\nXDG_DOWNLOAD_DIR="$HOME/Hämtningar"\n'
        )
        desktop, downloads = self.folder / "Skrivbord", self.folder / "Hämtningar"
        desktop.mkdir()
        downloads.mkdir()
        valid = desktop / "Windows 11 x64 å.iso"
        self.write_iso(valid)
        self.write_iso(downloads / "Win11_x64_incomplete.iso", 20)
        with patch.object(self.quick, "HOME", self.folder), patch.object(self.quick, "CONFIG", config), \
                patch.object(self.quick, "read_text", side_effect=lambda path: "waiting"
                             if path == self.quick.WINDOWS_SETUP_STATUS else ""), \
                patch.object(self.quick, "ok", side_effect=lambda *args: args[0] == "systemd-run") as run:
            response = StringIO()
            with redirect_stdout(response):
                self.quick.main(["windows-setup-iso"])
            self.assertEqual(json.loads(response.getvalue()), str(valid))
            self.assertEqual(self.quick.windows_setup_state()["iso"], valid.as_uri())
            self.assertTrue(self.quick.start_windows_setup())
            self.assertEqual(run.call_args.args[-2:], ("--iso", str(valid)))

    def test_iso_failure_suggests_the_replacement_without_reoffering_the_failed_file(self):
        downloads = self.folder / "Downloads"
        downloads.mkdir()
        rejected = downloads / "Win11_rejected.iso"
        self.write_iso(rejected)
        progress = self.folder / "progress"
        progress.write_text("0\tthe Windows ISO could not be opened")
        error_time = rejected.stat().st_ctime_ns
        os.utime(progress, ns=(error_time, error_time))
        with patch.object(self.quick, "HOME", self.folder), \
                patch.object(self.quick, "downloads_dir", return_value=downloads), \
                patch.object(self.quick, "WINDOWS_SETUP_PROGRESS", progress), \
                patch.object(self.quick, "read_text", side_effect=lambda path: progress.read_text()
                             if path == progress else "download-failed"), \
                patch.object(self.quick, "ok", side_effect=lambda *args: args[0] == "systemd-run") as run:
            self.assertEqual(self.quick.windows_setup_state()["iso"], "")
            new = downloads / "Win11_replacement.iso"
            self.write_iso(new)
            self.assertEqual(self.quick.windows_setup_state()["iso"], new.as_uri())
            self.assertTrue(self.quick.start_windows_setup(retry=True))
            self.assertEqual(run.call_args.args[-2:], ("--iso", str(new)))

    def test_interrupted_preparation_can_retry_only_after_its_worker_releases_the_lock(self):
        lockfile = self.folder / "windows-setup.lock"
        with lockfile.open("wb") as lock, patch.object(self.quick, "WINDOWS_SETUP_LOCK", lockfile), \
                patch.object(self.quick, "read_text", side_effect=lambda path: "preparing"
                             if path == self.quick.WINDOWS_SETUP_STATUS else "68\tPreparing Windows"), \
                patch.object(self.quick, "downloaded_windows_iso", return_value=None), \
                patch.object(self.quick, "ok", side_effect=lambda *args: args[0] == "systemd-run") as run:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertTrue(self.quick.windows_setup_state()["active"])
            self.assertFalse(self.quick.start_windows_setup())
            self.assertFalse(any(call.args[0] == "systemd-run" for call in run.call_args_list))
            fcntl.flock(lock, fcntl.LOCK_UN)
            state = self.quick.windows_setup_state()
            self.assertEqual(state["status"], "failed")
            self.assertEqual(state["message"], "Windows setup did not finish")
            self.assertEqual(state["percent"], 0)
            self.assertTrue(self.quick.start_windows_setup())
            self.assertEqual(run.call_args.args[-2:], ("helper", "prepare-windows"))

    def test_setup_report_distinguishes_an_absent_file_from_a_partial_or_stale_read(self):
        q = self.quick
        state = self.folder / "windows-setup"
        with patch.object(q, "WINDOWS_SETUP_STATUS", state), \
                patch.object(q, "WINDOWS_SETUP_PROGRESS", self.folder / "progress"), \
                patch.object(q, "windows_setup_running", return_value=False) as running, \
                patch.object(q, "downloaded_windows_iso", return_value=None):
            self.assertEqual(q.windows_setup_report()["status"], "")
            state.touch()
            self.assertIsNone(q.windows_setup_report())
            state.write_text("waiting")
            self.assertEqual(q.windows_setup_report()["status"], "waiting")
            def finish_during_check(_):
                state.write_text("pending")
                return False

            running.side_effect = finish_during_check
            self.assertIsNone(q.windows_setup_report())
            running.side_effect = None
            self.assertTrue(q.windows_setup_report()["interrupted"])
            state.write_text("preparing")
            running.return_value = True
            for record in ("", "15", "999\tInvalid", "x\tInvalid"):
                q.WINDOWS_SETUP_PROGRESS.write_text(record)
                self.assertIsNone(q.windows_setup_report())
            q.WINDOWS_SETUP_PROGRESS.write_text("15\tPreparing\n")
            self.assertEqual(q.windows_setup_report()["percent"], 15)
            q.WINDOWS_SETUP_PROGRESS.write_text("")
            running.return_value = False
            self.assertEqual(q.windows_setup_report()["status"], "failed")

    def test_open_windows_routes_download_failure_to_recovery(self):
        with patch.object(self.quick, "read_text", return_value="download-failed"), \
                patch.object(self.quick, "open_settings") as settings, \
                patch.object(self.quick, "ok") as run:
            self.quick.main(["open-windows"])
            self.assertEqual(self.quick.main(["windows-setup-start"]), 1)
        settings.assert_called_once_with("windows")
        self.assertFalse(any(call.args[0] == "systemd-run" for call in run.call_args_list))

    def test_missing_status_uses_setup_but_preserves_a_working_windows_entry(self):
        with patch.object(self.quick, "read_text", return_value=""), patch.object(self.quick, "open_settings") as settings, \
                patch.object(self.quick, "run", side_effect=["  Windows   Not found", "  Windows   Ready"]), \
                patch.object(self.quick.os, "execv") as launch:
            self.quick.main(["open-windows"])
            launch.assert_not_called()
            self.quick.main(["open-windows"])
            settings.assert_called_once_with("windows")
            self.assertEqual(launch.call_args.args[1][-2:], ["windows", "--confirm"])

    def test_setup_without_a_reservation_requires_the_same_space_review(self):
        token = "b" * 64
        iso = self.folder / "Windows 11.iso"
        iso.write_bytes(b"fixture")
        with patch.object(self.quick, "read_text", return_value="not-found"), \
                patch.object(self.quick, "windows_setup_running", return_value=False), \
                patch.object(self.quick, "check_windows_space", return_value={"state": "available", "token": token}), \
                patch.object(self.quick, "ok", return_value=True) as launch:
            self.assertFalse(self.quick.start_windows_setup())
            self.assertFalse(self.quick.start_windows_setup(review="a" * 64))
            self.assertFalse(self.quick.start_windows_setup(review=token, retry=True))
            launch.assert_not_called()
            self.assertEqual(self.quick.main(["windows-setup-start", "--space", token, iso.as_uri().encode().hex()]), 0)
            self.assertEqual(launch.call_args.args[-4:], ("prepare-windows-space", token, "--iso", str(iso)))

    def test_windows_setup_only_retries_unarmed_installation_or_download_on_request(self):
        for status, progress, should_retry in (
            ("pending", "100\tWindows installs itself at the next restart", False),
            ("pending", "", True),
            ("download-failed", "0\tMicrosoft blocked the automatic download", True),
            ("installed", "", False),
        ):
            with self.subTest(status=status, progress=progress), \
                    patch.object(self.quick, "read_text", side_effect=lambda path:
                                 progress if path == self.quick.WINDOWS_SETUP_PROGRESS else status), \
                    patch.object(self.quick, "downloaded_windows_iso", return_value=None), \
                    patch.object(self.quick, "ok", side_effect=lambda *args: args[0] == "systemd-run") as run:
                state = self.quick.windows_setup_state()
                self.assertEqual(state["interrupted"], status == "pending" and not progress)
                self.assertEqual(self.quick.main(["windows-setup-start", "--retry"]), int(not should_retry))
                starts = [call.args for call in run.call_args_list if call.args[0] == "systemd-run"]
                self.assertEqual(len(starts), int(should_retry))
                if starts:
                    self.assertEqual(starts[0][-2:], ("helper", "prepare-windows"))


class Beta3Repair(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = self.p = load("tools/repair-beta3-windows.py", "reset_fixture")
        p.STATE = Path(tmp.name)
        p.HELPER = p.STATE / "preparer"
        p.HELPER.write_bytes(b"fixture")
        p.ORIGINAL = hashlib.sha256(p.HELPER.read_bytes()).hexdigest()
        p.LOCK = p.STATE / "lock"
        p.PROGRESS = p.STATE / "progress"
        p.STATUS = p.STATE / "windows-setup"
        p.STATUS.write_bytes(b"no-space")
        probe = patch.object(p.subprocess, "check_output", return_value=b'{"state":"available","setupGiB":10}')
        self.probe = probe.start()
        self.addCleanup(probe.stop)

    def test_preview_reset_is_only_for_an_unplanned_legacy_failure(self):
        p = self.p
        self.assertTrue(p.eligible())
        with patch.object(p.subprocess, "run", return_value=SimpleNamespace(returncode=126)) as authenticate:
            for name in ("windows-partitions.json", "windows-space.json", "windows-reserved-mib",
                         "windows-staging.json", "windows-setup-mib", "windows-media-limit"):
                guard = p.STATE / name
                guard.touch()
                self.assertFalse(p.reset())
                guard.unlink()
            p.PROGRESS.write_text("0\tThere isn't enough free space to download and prepare Windows.")
            self.assertFalse(p.reset())
            p.PROGRESS.unlink()
            self.probe.return_value = b'{"state":"existing"}'
            self.assertFalse(p.reset())
            self.probe.return_value = b'{"state":"available","setupGiB":10}'
            authenticate.assert_not_called()
            self.assertFalse(p.reset())  # user cancelled
            authenticate.assert_called_once()
            self.assertEqual(p.STATUS.read_bytes(), b"no-space")
            p.HELPER.write_bytes(b"new helper")
            self.assertFalse(p.eligible())

    @unittest.skipUnless(shutil.which("flock") and shutil.which("sed"), "requires flock and sed")
    def test_preview_uses_the_preparer_lock_and_exact_status_only(self):
        p = self.p
        run = subprocess.run
        def as_user(command):
            self.assertEqual(command[:4], ["/usr/bin/pkexec", "/usr/bin/flock", "-n", str(p.LOCK)])
            self.assertEqual(command[4:7], ["/usr/bin/sed", "-z", "-i"])
            self.assertEqual(command[-1], str(p.STATUS))
            return run(command[1:])  # disposable marker, no authentication

        with patch.object(p.subprocess, "run", side_effect=as_user) as repair:
            with p.LOCK.open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.assertFalse(p.reset())
                self.assertEqual(p.STATUS.read_bytes(), b"no-space")
            self.assertTrue(p.reset())
            self.assertEqual(p.STATUS.read_text(), "not-found")
            self.assertFalse(p.reset())
            self.assertEqual(repair.call_count, 2)
            p.STATUS.write_bytes(b"preparing")
            as_user(repair.call_args.args[0])
            self.assertEqual(p.STATUS.read_bytes(), b"preparing")


class DownloadRecovery(unittest.TestCase):
    def test_http_resume_checks_representation_and_range(self):
        prepare = load("linux/libexec/monet-prepare-windows", "windows_download_fixture")
        prepare.log = prepare.progress = lambda *args: None
        full = b"0123456789"
        tag, changed = '"original"', '"changed"'
        complete = (200, full, {"ETag": tag, "Content-Length": "10"})
        partial = (200, full[:5], {"ETag": tag, "Content-Length": "10"})
        resumed = (206, full[5:], {"ETag": tag, "Content-Range": "bytes 5-9/10", "Content-Length": "5"})
        stale = (416, b"", {"ETag": tag, "Content-Range": "bytes */4"})
        unvalidated = (200, full[:5], {"Content-Length": "10"})
        replaced = (200, full, {"ETag": changed, "Content-Length": "10"})
        finished = (416, b"", {"ETag": tag, "Content-Range": "bytes */10"})
        fresh, offset = (None, None), ("bytes=5-", tag)
        for scenario, responses, expected in (
            ("resume", [partial, resumed], [fresh, offset]),
            ("changed", [partial, replaced], [fresh, offset]),
            ("no strong tag", [unvalidated, complete], [fresh, fresh]),
            ("stale 416", [partial, stale, complete], [fresh, offset, fresh]),
            ("bad 206 offset", [partial, (206, full[4:], {"ETag": tag, "Content-Range": "bytes 4-9/10"}),
                                complete], [fresh, offset, fresh]),
            ("bad 206 tag", [partial, (206, full[5:], {"ETag": changed, "Content-Range": "bytes 5-9/10"}),
                             complete], [fresh, offset, fresh]),
            ("validated 416", [complete, finished], [fresh, ("bytes=10-", tag)]),
            ("short 416", [partial, (416, b"", {"ETag": tag, "Content-Range": "bytes */5"}), complete],
             [fresh, offset, fresh]),
            ("different link", [complete, replaced], [fresh, fresh]),
        ):
            requests = []

            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    requests.append((self.headers.get("Range"), self.headers.get("If-Range")))
                    status, body, headers = responses.pop(0) if responses else (500, b"", {})
                    self.send_response(status)
                    for name, value in headers.items():
                        self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, *args):
                    pass

            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as work, \
                    HTTPServer(("127.0.0.1", 0), Handler) as server, patch.object(prepare.time, "sleep"):
                thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
                thread.start()
                try:
                    target = Path(work) / "windows.iso"
                    target.write_bytes(b"old download with no identity")
                    url = f"http://127.0.0.1:{server.server_port}/windows.iso"
                    prepare.download(url, target, expected_size=10)
                    if scenario == "validated 416":
                        prepare.download(url, target)
                    if scenario == "different link":
                        prepare.download(url + "?new=1", target)
                    self.assertEqual(target.read_bytes(), full)
                    self.assertEqual(requests, expected)
                    self.assertFalse(responses)
                finally:
                    server.shutdown()
                    thread.join()

    def test_work_dir_rejects_links_and_unprotected_directories(self):
        prepare = load("linux/libexec/monet-prepare-windows", "windows_download_directory_fixture")
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            prepare.WORK = root / "download"
            prepare.check_work_dir()
            self.assertEqual(prepare.WORK.stat().st_mode & 0o777, 0o700)
            prepare.WORK.chmod(0o777)
            with self.assertRaisesRegex(prepare.Stop, "not protected"):
                prepare.check_work_dir()
            prepare.WORK.rmdir()
            prepare.WORK.symlink_to(root, target_is_directory=True)
            with self.assertRaisesRegex(prepare.Stop, "not protected"):
                prepare.check_work_dir()


class CatalogMedia(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = load("linux/libexec/monet-prepare-windows", "catalog_fixture")
        self.p.WORK = Path(tmp.name)
        self.p.SHARE = self.p.WORK / "share"
        self.p.STATE = self.p.WORK / "state"
        self.catalog = self.p.SHARE / "winpe/windows-media.json"
        self.catalog.parent.mkdir(parents=True)
        shutil.copyfile(Path(__file__).resolve().parents[1] / "linux/share/monet/winpe/windows-media.json", self.catalog)
        self.p.log = self.p.progress = lambda *a: None

    def test_faster_export_keeps_old_reservations_compact(self):
        state = self.p.STATE
        state.mkdir()
        self.assertEqual(self.p.download_compression(), "--compress=LZX")
        (state / "windows-reserved-mib").write_text("102400")
        (state / "windows-setup-mib").write_text("8192")
        self.assertEqual(self.p.download_compression(), "--compress=LZX")
        (state / "windows-setup-mib").write_text("10240")
        self.assertEqual(self.p.download_compression(), "--compress=LZX:20")
        (state / "windows-setup-mib").write_text("invalid")
        with self.assertRaises(self.p.Stop):
            self.p.download_compression()

    def test_pins_cover_the_installer_languages_and_cannot_redirect(self):
        for language in set(self.p.LANGUAGES.values()):
            with self.subTest(ui=language):
                url, size, digest = self.p.windows_download_link(language)
                self.assertTrue(url.startswith("http://dl.delivery.mp.microsoft.com/filestreamingservice/files/"))
                self.assertTrue(url.endswith("_x64FRE_" + language.lower() + ".esd"))
                self.assertGreater(size, 4 << 30)
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
        data = json.loads(self.catalog.read_text())
        for field, value in (("id", "../../elsewhere"), ("size", -1), ("sha256", "bad")):
            broken = copy.deepcopy(data)
            broken["languages"]["en-us"][field] = value
            self.catalog.write_text(json.dumps(broken))
            with self.assertRaises(self.p.Stop):
                self.p.windows_download_link("en-US")
        for bad in ("{}", "bad"):
            self.catalog.write_text(bad)
            with self.assertRaises(self.p.Stop):
                self.p.windows_download_link("sv-SE")
        self.catalog.unlink()
        with self.assertRaises(self.p.Stop):
            self.p.download_windows("en-US")

    def test_unavailable_or_redirected_server_never_reaches_a_second_host(self):
        for code in (302, 403, 404):
            calls = []

            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    calls.append(self.path)
                    self.send_response(code)
                    self.send_header("Location", "/elsewhere")
                    self.end_headers()

                def log_message(self, *args):
                    pass

            with self.subTest(code=code), HTTPServer(("127.0.0.1", 0), Handler) as server:
                thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
                thread.start()
                try:
                    with self.assertRaises(self.p.Stop) as error:
                        self.p.download(f"http://127.0.0.1:{server.server_port}/source", self.p.WORK / "image")
                    self.assertEqual(error.exception.status, "download-failed")
                    self.assertEqual(calls, ["/source"])
                finally:
                    server.shutdown()
                    thread.join()

    def test_offline_retry_preserves_resumable_content(self):
        target = self.p.WORK / "windows.esd"
        target.write_bytes(b"partial")
        target.with_suffix(".etag").write_text(hashlib.sha256(b"http://example.invalid").hexdigest() + '\n"one"')
        with patch.object(self.p.urllib.request, "build_opener") as opener, patch.object(self.p.time, "sleep") as sleep, \
                patch.object(self.p, "progress") as progress:
            opener.return_value.open.side_effect = URLError("offline")
            with self.assertRaises(self.p.Stop) as error:
                self.p.download("http://example.invalid", target, expected_size=10)
            self.assertEqual(error.exception.status, "download-failed")
            self.assertEqual(target.read_bytes(), b"partial")
            self.assertTrue(target.with_suffix(".etag").exists())
            self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2, 4, 8, 15])
            self.assertEqual(progress.call_args.args[2], 70)

    def test_write_failures_do_not_trigger_network_retries(self):
        target = self.p.WORK / "windows.esd"
        target.write_bytes(b"partial")
        target.with_suffix(".etag").write_text(hashlib.sha256(b"http://example.invalid").hexdigest() + '\n"one"')
        original = Path.open
        for number, status in ((errno.ENOSPC, "no-space"), (errno.EDQUOT, "no-space"), (errno.EROFS, "failed")):
            def no_space(path, mode="r", *args, **kwargs):
                if path == target and mode == "ab":
                    raise OSError(number, "fixture")
                return original(path, mode, *args, **kwargs)

            with self.subTest(number=number), patch.object(self.p.urllib.request, "build_opener") as opener, \
                    patch.object(Path, "open", no_space), patch.object(self.p.time, "sleep") as sleep:
                reply = opener.return_value.open.return_value.__enter__.return_value
                reply.status = 206
                reply.headers = {"ETag": '"one"', "Content-Range": "bytes 7-9/10", "Content-Length": "3"}
                with self.assertRaises(self.p.Stop) as error:
                    self.p.download("http://example.invalid", target, expected_size=10)
                self.assertEqual(error.exception.status, status)
                sleep.assert_not_called()
                opener.return_value.open.assert_called_once()
                self.assertEqual(target.read_bytes(), b"partial")

    def test_disconnect_after_final_byte_still_requires_the_catalog_checksum(self):
        body = b"0123456789"
        url = "http://example.invalid/source"
        target = self.p.WORK / "windows.esd"
        self.p.windows_download_link = lambda ui: (url, len(body), hashlib.sha256(body).hexdigest())
        for offset, content, error in ((0, body, IncompleteRead(b"")), (5, body, ConnectionResetError()),
                                       (0, b"wrongbytes", TimeoutError())):
            target.unlink(missing_ok=True)
            if offset:
                target.write_bytes(body[:offset])
                target.with_suffix(".etag").write_text(hashlib.sha256(url.encode()).hexdigest() + '\n"one"')
            with self.subTest(offset=offset, content=content), patch.object(self.p.shutil, "disk_usage",
                    return_value=SimpleNamespace(free=20 << 30)), patch.object(self.p.urllib.request, "build_opener") as opener, \
                    patch.object(self.p.time, "sleep") as sleep:
                request = opener.return_value.open
                reply = request.return_value.__enter__.return_value
                reply.status = 206 if offset else 200
                reply.headers = {"ETag": '"one"', "Content-Range": "bytes 5-9/10"} if offset else {}
                reply.read1.side_effect = [content[offset:], error]
                if content == body:
                    self.assertEqual(self.p.download_windows("en-US").read_bytes(), body)
                else:
                    with self.assertRaisesRegex(self.p.Stop, "did not match"):
                        self.p.download_windows("en-US")
                    self.assertFalse(target.exists())
                request.assert_called_once()
                sleep.assert_not_called()

    def test_bad_saved_prefix_gets_one_fresh_copy_and_a_second_verification(self):
        body = b"0123456789"
        url = "http://example.invalid/source"
        target = self.p.WORK / "windows.esd"
        self.p.windows_download_link = lambda ui: (url, len(body), hashlib.sha256(body).hexdigest())
        from unittest.mock import MagicMock
        for replacement in (body, b"x" * len(body)):
            target.write_bytes(b"xxxxx")
            target.with_suffix(".etag").write_text(hashlib.sha256(url.encode()).hexdigest() + '\n"one"')
            partial, fresh = MagicMock(), MagicMock()
            partial.status, fresh.status = 206, 200
            partial.headers = {"ETag": '"one"', "Content-Range": "bytes 5-9/10", "Content-Length": "5"}
            fresh.headers = {"ETag": '"one"', "Content-Length": "10"}
            partial.read1.side_effect = [body[5:], b""]
            fresh.read1.side_effect = [replacement, b""]
            with self.subTest(valid=replacement == body), patch.object(self.p.shutil, "disk_usage",
                    return_value=SimpleNamespace(free=20 << 30)), patch.object(self.p.urllib.request, "build_opener") as opener:
                request = opener.return_value.open
                request.return_value.__enter__.side_effect = [partial, fresh]
                if replacement == body:
                    self.assertEqual(self.p.download_windows("en-US").read_bytes(), body)
                else:
                    with self.assertRaises(self.p.Stop):
                        self.p.download_windows("en-US")
                    self.assertFalse(target.exists())
                self.assertEqual([c.args[0].get_header("Range") for c in request.call_args_list], ["bytes=5-", None])

    def test_only_bytes_matching_the_packaged_size_and_hash_can_be_used(self):
        target = self.p.WORK / "windows.esd"
        body = b"media"
        self.p.windows_download_link = lambda ui: ("http://example.invalid/source", 5, hashlib.sha256(body).hexdigest())
        with patch.object(self.p.shutil, "disk_usage", return_value=SimpleNamespace(free=20 << 30)):
            for bad in (b"other", b"med"):
                def download(url, path, *, expected_size):
                    path.write_bytes(bad)
                    path.with_suffix(".etag").write_text("tag")
                with patch.object(self.p, "download", download), self.assertRaises(self.p.Stop):
                    self.p.download_windows("sv-SE")
                self.assertFalse(target.exists())
                self.assertFalse(target.with_suffix(".etag").exists())
            target.write_bytes(b"wrong")
            with patch.object(self.p, "download", side_effect=lambda *a, **k: target.write_bytes(body)) as fetch:
                self.assertEqual(self.p.download_windows("en-US"), target)
                self.assertEqual(self.p.download_windows("en-US"), target)
                fetch.assert_called_once()
            target.unlink()
        with patch.object(self.p.shutil, "disk_usage", return_value=SimpleNamespace(free=9 << 30)), \
                patch.object(self.p, "download") as fetch, self.assertRaises(self.p.Stop):
            self.p.download_windows("en-US")
        fetch.assert_not_called()

    def test_catalog_exports_only_client_edition_and_cleans_up_temporary_media(self):
        esd = self.p.WORK / "windows.esd"
        esd.write_bytes(b"verified fixture")
        calls = []

        def command(*args, **kwargs):
            calls.append(args)
            if args[1] == "apply":
                for name in ("sources/setup.exe", "efi/boot/bootx64.efi", "efi/microsoft/boot/bcd", "boot/boot.sdi"):
                    path = args[4] / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"setup")
            if args[1] == "export":
                args[4].write_bytes(b"boot image")
            if args[1] == "info":
                return "Boot Index: 2\n"

        def export(source, index, single, name):
            self.assertEqual((source, index, name), (esd, 4, "Windows 11 Home"))
            single.write_bytes(b"windows")

        self.p.run = command
        self.p.wim_images = lambda path: [(2, "WinPE"), (3, "Setup"), (4, "Windows 11 Home")]
        self.p.STATE = self.p.WORK / "state"
        with patch.object(self.p.shutil, "disk_usage", return_value=SimpleNamespace(free=20 << 30)), \
                patch.object(self.p, "export_downloaded_edition", export), \
                self.p.windows_media(None, downloaded=esd) as (folder, single, name):
            self.assertTrue(single.exists())
            self.assertEqual(name, "Windows 11 Home")
            self.assertEqual([x[3] for x in calls if x[1] == "export"], ["2", "3"])
            self.assertIn("--boot", calls[2])
            self.assertEqual([x[2].name for x in calls if x[1] == "verify"], ["boot.wim", "windows.wim"])
        self.assertFalse(folder.exists())
        self.assertFalse(single.exists())
        self.assertTrue(esd.exists())

    @unittest.skipUnless(shutil.which("wimlib-imagex"), "native WIM tools")
    def test_real_image_export_reports_progress_and_keeps_only_the_selected_edition(self):
        folder = self.p.WORK / "fixture"
        folder.mkdir()
        (folder / "test.txt").write_bytes(b"x" * 1000000)
        source, single = self.p.WORK / "fixture.esd", self.p.WORK / "selected.wim"
        for action, name in (("capture", "Setup"), ("append", "Windows 11 Pro")):
            (folder / "name").write_text(name)
            subprocess.run(["wimlib-imagex", action, folder, source, name, "--solid"],
                           check=True, capture_output=True, timeout=30)
        updates = []
        self.p.progress = lambda *args: updates.append(args)
        self.p.export_downloaded_edition(source, 2, single, "Windows 11 Pro")
        self.assertTrue(updates)
        self.assertEqual(updates[-1][-1], 100)
        self.assertEqual([u[0] for u in updates], sorted(u[0] for u in updates))
        name = subprocess.check_output(["wimlib-imagex", "extract", single, "1", "/name", "--to-stdout"])
        self.assertEqual(name, b"Windows 11 Pro")
        with self.assertRaises(self.p.Stop):
            self.p.export_downloaded_edition(source, 9, self.p.WORK / "missing.wim", "Missing")


class CompletedSetupHandoff(unittest.TestCase):
    def test_only_a_completed_current_job_is_armed_and_at_most_once(self):
        prepare = load("linux/libexec/monet-prepare-windows", "windows_handoff_fixture")
        with tempfile.TemporaryDirectory() as folder:
            prepare.STATE = Path(folder)
            prepare.STATUS = prepare.STATE / "windows-setup"
            prepare.PROGRESS = prepare.STATE / "windows-progress"
            prepare.STATUS.write_text("pending")
            job = {"id": "example", "partitions": {"efi": {"guid": "expected-partition"}}}
            saved = {"version": 1, "job": job}
            with patch.object(prepare, "read_staging", return_value=saved), \
                    patch.object(prepare, "root_disk", return_value="/dev/sdz") as root_disk, \
                    patch.object(prepare, "staged_volumes", return_value=({"path": "/dev/sdz2"}, {})) as volumes, \
                    patch.object(prepare, "staged_phase", return_value="applied") as phase, \
                    patch.object(prepare, "windows_zone", return_value="UTC"), \
                    patch.object(prepare, "run", side_effect=prepare.Stop("failed", "reboot refused")) as run:
                prepare.continue_completed_setup("/usr/bin/monet")
                root_disk.assert_not_called()  # A receipt from older media cannot arm the handoff.
                saved["handoff"] = 1
                prepare.PROGRESS.touch()
                prepare.continue_completed_setup("/usr/bin/monet")
                root_disk.assert_not_called()  # No reboot during the session that prepared WinPE.
                prepare.PROGRESS.unlink()
                prepare.continue_completed_setup("/usr/bin/monet")
                volumes.assert_called_once_with("/dev/sdz", saved)
                phase.assert_called_once_with("/dev/sdz2", saved)
                run.assert_not_called()
                phase.return_value = "complete"
                with self.assertRaises(prepare.Stop):
                    prepare.continue_completed_setup("/usr/bin/monet")
                run.assert_called_once_with("/usr/bin/monet", "helper", "start-windows-setup",
                                            "expected-partition", "UTC", timeout=45)
                self.assertEqual(prepare.STATUS.read_text(), "staged")
                # Even if another service restores the old status, never start this job again.
                prepare.STATUS.write_text("pending")
                prepare.continue_completed_setup("/usr/bin/monet")
                self.assertEqual(run.call_count, 1)


class PartitionDiscovery(unittest.TestCase):
    def test_composefs_resolves_the_installed_disk_before_considering_labels(self):
        prepare = load("linux/libexec/monet-prepare-windows", "windows_root_fixture")
        with patch.object(prepare.subprocess, "run", side_effect=(
            SimpleNamespace(stdout="composefs\n"), SimpleNamespace(stdout="/dev/sdz3[/root]\n"),
        )) as findmnt, patch.object(prepare, "run", return_value="/dev/sdz3 part\n/dev/sdz disk\n") as lsblk:
            self.assertEqual(prepare.root_disk(), "/dev/sdz")
        self.assertEqual([call.args[0][-1] for call in findmnt.call_args_list], ["/", "/sysroot"])
        lsblk.assert_called_once_with("lsblk", "-snrpo", "NAME,TYPE", "--", "/dev/sdz3", capture=True)

    def test_encrypted_root_resolves_only_one_physical_disk(self):
        p = load("linux/libexec/monet-prepare-windows", "encrypted_fixture")
        chain = "/dev/dm-0 crypt\n/dev/nvme0n1p3 part\n/dev/nvme0n1 disk\n"
        with patch.object(p.subprocess, "run", return_value=SimpleNamespace(stdout="/dev/dm-0\n")), \
                patch.object(p, "run", side_effect=[chain, chain + "/dev/sdz disk\n"]):
            self.assertEqual(p.root_disk(), "/dev/nvme0n1")
            with self.assertRaises(p.Stop):
                p.root_disk()

    def setUp(self):
        self.p = load("linux/libexec/monet-prepare-windows", "partition_discovery_fixture")
        self.p.log = lambda message: None

    def test_explicit_tree_finds_partitions_when_path_omits_name_and_excludes_mapper(self):
        child = dict(path="/dev/fixturep1", type="part", children=[dict(path="/dev/mapper/fixture", type="crypt")])
        def command(*args, **kwargs):
            # Reproduce lsblk's native flat output contract, rather than always
            # supplying the tree shape the caller expects.
            rows = [dict(path="/dev/mapper/fixture", type="crypt"), child, dict(path="/dev/fixture", type="disk")]
            if "--tree" in args:
                rows = [dict(path="/dev/fixture", type="disk", children=[child])]
            return json.dumps(dict(blockdevices=rows))
        self.p.run = command
        self.assertEqual(self.p.partitions("/dev/fixture"), [child])

    def test_missing_ambiguous_and_malformed_disk_roots_are_rejected(self):
        for rows in (None, [], [dict(path="/dev/foreign")],
                     [dict(path="/dev/fixture", children={})],
                     [dict(path="/dev/fixture"), dict(path="/dev/fixture")]):
            with self.subTest(rows=rows), patch.object(self.p, "lsblk", return_value=rows):
                with self.assertRaisesRegex(self.p.Stop, "partition list"):
                    self.p.partitions("/dev/fixture")

    @unittest.skipUnless(shutil.which("lsblk"), "native lsblk unavailable")
    def test_native_read_only_discovery_includes_kernel_partitions(self):
        candidates = [p for p in Path("/sys/class/block").glob("*") if (p / "partition").exists()]
        candidates = [p for p in candidates if Path("/dev", p.name).exists()]
        if not candidates:
            self.skipTest("no native partition devices exposed")
        part = candidates[0]
        parent = part.resolve().parent.name
        found = self.p.partitions(str(Path("/dev", parent)))
        self.assertIn(str(Path("/dev", part.name)), [row["path"] for row in found])
        self.assertTrue(all(row["type"] == "part" for row in found))


class ExistingMonetDisk(unittest.TestCase):
    def setUp(self):
        self.p = load("linux/libexec/monet-prepare-windows", "inspect_space_fixture")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p.STATE = Path(tmp.name)
        self.p.STATUS = self.p.STATE / "windows-setup"
        self.p.STATUS.write_text("not-found")
        self.p.LOG = self.p.STATE / "test.log"
        self.disk = dict(path="/dev/fixture", type="disk", ro=False, rm=False, pttype="gpt",
            ptuuid="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", size=512 << 30, children=[
                dict(type="part", parttype=self.p.EFI_SYSTEM, partuuid="11111111-1111-1111-1111-111111111111",
                     fstype="vfat", start=2048, size=1 << 30),
                dict(type="part", parttype="0fc63daf-8483-4772-8e79-3d69d8477de4", fstype="crypto_LUKS",
                     partuuid="22222222-2222-2222-2222-222222222222", start=2048 + (1 << 21), size=310 << 30,
                     children=[dict(type="crypt", mountpoints=["/sysroot", "/var"])])])
        self.disk["log-sec"] = 512
        self.table = dict(id=self.disk["ptuuid"], sectorsize=512, firstlba=2048, lastlba=(512 << 21) - 34,
            partitions=[dict(uuid=p["partuuid"], start=p["start"], size=p["size"] // 512, type=p["parttype"])
                        for p in self.disk["children"]])

    def test_internal_recovery_is_bound_to_the_action_and_both_volumes(self):
        p = self.p
        parts = self.disk["children"]
        for part in parts:
            part["partlabel"] = None
        for index, name, label, fs in [(3, p.WINDOWS_LABEL, "MONETWIN", "ntfs"),
                                        (4, p.SETUP_LABEL, "MONETSETUP", "vfat")]:
            parts.append(dict(path=f"/dev/fixture{index}", type="part", parttype=p.BASIC_DATA,
                              partuuid=str(index) * 32, partlabel=name, fstype=fs, uuid=label + "1",
                              label=label, start=index * (100 << 21), size=10 << 30,
                              ro=False, mountpoints=[None]))
        def review(action="repair"):
            return p.inspect_recovery([self.disk], action)
        token = review()["token"]
        self.assertNotEqual(review("reinstall")["token"], token)
        for obj, change in [(self.disk, dict(ptuuid="other")), (parts[0], dict(start=4096)),
                            (parts[2], dict(uuid="other")), (parts[3], dict(uuid="other"))]:
            with patch.dict(obj, change):
                self.assertNotEqual(review()["token"], token)
        for part in parts[2:]:
            with patch.dict(part, mountpoints=["/mounted"]):
                self.assertEqual(review(), {"state": "busy"})
            with patch.dict(part, label="other"):
                self.assertEqual(review(), {"state": "unsupported"})
        with patch.dict(self.disk, rm=True):
            self.assertEqual(review(), {"state": "unsupported"})

    def test_repair_media_accepts_mixed_case_efi_and_excludes_installation_files(self):
        p = self.p
        source, setup = p.STATE / "source", p.STATE / "setup"
        setup.mkdir()
        sentinel = setup / "previous"
        sentinel.touch()
        for name in ("sources/boot.wim", "sources/install.swm", "EFI/Boot/bootx64.efi",
                     "EFI/Microsoft/Boot/BCD", "Boot/boot.sdi", "autounattend.xml"):
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        link = source / "Boot/link"
        link.symlink_to(sentinel)
        with self.assertRaises(p.Stop):
            p.stage_repair(setup, source, {})
        self.assertTrue(sentinel.exists())
        link.unlink()
        with patch.object(p, "write_setup_handoff") as seal:
            p.stage_repair(setup, source, {})
            seal.assert_called_once_with(setup, {}, repair=True)
        self.assertEqual({f.relative_to(setup).as_posix() for f in setup.rglob("*") if f.is_file()},
                         {"sources/boot.wim", "efi/Boot/bootx64.efi", "efi/Microsoft/Boot/BCD", "boot/boot.sdi"})

    def test_free_filesystem_bytes_and_interior_gaps_are_not_install_targets(self):
        for field, value in [("ro", True), ("rm", True), ("pttype", "dos")]:
            self.assertEqual(self.p.inspect_space([dict(self.disk, **{field: value})])["state"], "unsupported")
        self.assertEqual(self.p.inspect_space([self.disk, self.disk])["state"], "unsupported")
        other = dict(type="disk", rm=False, children=[dict(fstype="ntfs")])
        self.assertEqual(self.p.inspect_space([self.disk, other])["state"], "existing")
        self.disk["children"][-1]["start"] = 200 << 21
        self.assertEqual(self.p.inspect_space([self.disk])["state"], "short")

    def test_only_the_reviewed_tail_is_used_and_changes_block_retries(self):
        p = self.p
        info = p.inspect_space([self.disk])
        self.assertEqual((info["windowsGiB"], info["setupGiB"]), (128, 10))
        p.save_state("windows-space.json", {"token": info["token"]})
        with patch.object(p, "sector_size", return_value=512), patch.object(p, "largest_free", return_value=(0, 0)), \
                patch.object(p, "space_review", return_value=info), patch.object(p, "run", return_value=str(self.disk["size"])):
            plan = p.new_partition_plan(self.disk["path"], self.table)
            self.assertEqual(p.check_partition_plan(self.table, plan), plan["owned"])
            win, setup = plan["owned"]
            self.assertEqual(win["start"], 2048 + (311 << 21))
            self.assertEqual((win["size"], setup["size"]), (128 << 21, 10 << 21))
            for change in ({"id": "different"}, {"lastlba": 1234}, {"sectorsize": 4096}):
                with self.assertRaises(p.Stop):
                    p.new_partition_plan(self.disk["path"], dict(self.table, **change))
            self.table["partitions"][0]["size"] -= 1
            with self.assertRaises(p.Stop):
                p.new_partition_plan(self.disk["path"], self.table)

    def test_changed_review_cannot_start_a_download_or_modify_setup_state(self):
        p = self.p
        wifi = p.STATE / "wifi"
        wifi.mkdir()
        with patch.object(p.sys, "argv", ["monet-prepare-windows", "--use-space", "a" * 64]), \
                patch.object(p.os, "geteuid", return_value=0), patch.object(p.Path, "is_dir", return_value=True), \
                patch.object(p, "root_disk", return_value=self.disk["path"]), patch.object(p, "require_setup_payload"), \
                patch.object(p, "space_review", return_value=p.inspect_space([self.disk])), \
                patch.object(p, "partition_table", return_value=self.table), patch.object(p, "download_windows") as download, \
                patch.object(p, "make_partitions") as partitions:
            self.assertEqual(p.prepare_main(), 2)
            self.assertEqual(p.STATUS.read_text(), "not-found")
            self.assertFalse((p.STATE / "windows-space.json").exists())
            self.assertTrue(wifi.is_dir())
            download.assert_not_called()
            partitions.assert_not_called()

    @contextmanager
    def reviewed_disk(self, review):
        p = self.p
        with (
            patch.object(p.os, "geteuid", return_value=0),
            patch.object(p.Path, "is_dir", return_value=True),
            patch.object(p, "require_setup_payload"),
            patch.object(p, "root_disk", return_value=self.disk["path"]),
            patch.object(p, "sector_size", return_value=512),
            patch.object(p, "partition_table", return_value=self.table),
            patch.object(p, "space_review", return_value=review),
            patch.object(p, "run", return_value=str(self.disk["size"])),
            patch.object(p, "check_work_dir"),
            patch.object(p, "filesystem", return_value={}),
            patch.object(p, "largest_free", side_effect=AssertionError("must not fall back to another gap")),
        ):
            yield

    def test_download_retry_keeps_the_review_until_setup_is_staged(self):
        p = self.p
        p.PROGRESS = p.STATE / "progress"
        review = p.inspect_space([self.disk])
        iso = p.STATE / "fixture.iso"
        argv = ["monet-prepare-windows", "--use-space", review["token"]]
        with patch.object(p.sys, "argv", argv), self.reviewed_disk(review), \
                patch.object(p, "download_windows", side_effect=p.Stop("download-failed", "offline")) as download, \
                patch.object(p, "windows_media", return_value=nullcontext("fixture")) as media, \
                patch.object(p, "make_partitions", return_value=("win", "setup", 4)) as partitions, \
                patch.object(p, "deployment_manifest", return_value={}), patch.object(p, "stage") as stage, \
                patch.object(p, "boot_setup_once") as boot, redirect_stdout(StringIO()):
            self.assertEqual(p.prepare_main(), 2)
            self.assertEqual(p.STATUS.read_text(), "download-failed")
            self.assertEqual(json.loads((p.STATE / "windows-space.json").read_text()), {"token": review["token"]})
            argv[1:] = ["--iso", str(iso)]
            with patch.dict(self.table, id="different-drive"):
                self.assertEqual(p.prepare_main(), 2)
                self.assertEqual(p.STATUS.read_text(), "no-space")
            media.assert_not_called()
            partitions.assert_not_called()
            boot.assert_not_called()
            self.assertEqual(p.prepare_main(), 0)
            self.assertEqual(p.STATUS.read_text(), "pending")
            download.assert_called_once()
            media.assert_called_once_with(iso, downloaded=None)
            partitions.assert_called_once_with(self.disk["path"])
            stage.assert_called_once()
            boot.assert_called_once_with(self.disk["path"], 4)

    def test_legacy_recovery_reuses_only_reviewed_unallocated_space_and_cached_media(self):
        p = self.p
        self.disk["children"][-1]["size"] = 374 << 30
        self.table["partitions"][-1]["size"] = 374 << 21
        review = p.inspect_space([self.disk])
        self.assertEqual((review["windowsGiB"], review["setupGiB"]), (126, 10))
        p.STATUS.write_text("no-space")
        p.PROGRESS = p.STATE / "progress"
        p.WORK = p.STATE / "cache"
        p.WORK.mkdir()
        cached = p.WORK / "windows.esd"
        cached.write_bytes(b"fixture")
        marker = p.STATE / "windows-media-limit"
        marker.write_text("download 8300 8192\n")
        plans = []
        def prepare(disk):
            plan = p.new_partition_plan(disk, self.table)
            self.assertEqual(p.check_partition_plan(self.table, plan), plan["owned"])
            plans.append(plan)
            return ("win", "setup", 4)

        with patch.object(p.sys, "argv", ["monet-prepare-windows", "--use-space", review["token"]]), \
                self.reviewed_disk(review), \
                patch.object(p, "windows_download_link", return_value=("unused", cached.stat().st_size, p.file_digest(cached))), \
                patch.object(p, "download", side_effect=AssertionError("cached download should be reused")), \
                patch.object(p, "windows_media", return_value=nullcontext("fixture")) as media, \
                patch.object(p, "make_partitions", side_effect=prepare), patch.object(p, "deployment_manifest", return_value={}), \
                patch.object(p, "stage"), patch.object(p, "boot_setup_once"), redirect_stdout(StringIO()):
            for name in ("windows-space.json", "windows-partitions.json", "windows-reserved-mib", "windows-setup-mib"):
                receipt = p.STATE / name
                receipt.write_text("102400")
                self.assertEqual(p.prepare_main(), 2)
                self.assertEqual(receipt.read_text(), "102400")
                self.assertEqual(p.STATUS.read_text(), "no-space")
                self.assertTrue(marker.exists())
                self.assertFalse(plans)
                receipt.unlink()
            self.assertEqual(p.prepare_main(), 0)
            media.assert_called_once_with(None, downloaded=cached)
            self.assertEqual([x["size"] for x in plans[0]["owned"]], [126 << 21, 10 << 21])
            self.assertFalse(marker.exists())
            self.assertEqual(p.STATUS.read_text(), "pending")


class Recovery(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="monet-windows-partitions-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.p = load("linux/libexec/monet-prepare-windows", "prepare_partition_fixture")
        self.p.STATE = self.root / "state"
        self.p.MOUNT = self.root / "run"
        self.p.MIN_WINDOWS_MIB, self.p.SETUP_MIB = 16, 8
        self.disk = "/dev/fixture-never-real"
        self.table = dict(label="gpt", unit="sectors", id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                          sectorsize=512, lastlba=262110,
                          partitions=[dict(uuid="11111111-1111-1111-1111-111111111111", start=2048, size=2048,
                                           type=self.p.BASIC_DATA, name="Keep this partition", node="/dev/fixture1")])
        self.calls, self.fs, self.nodes = [], {}, {}
        self.delays = 0
        self.partial_append = False
        self.fail_format = None
        self.fail_after_format = False
        self.mounted = False
        self.children = False
        self.windows = False
        self.signatures = []
        self.p.run = self.command
        self.p.sector_size = lambda disk: 512
        self.p.largest_free = lambda disk: (4096, self.table["lastlba"] - 4096 + 1)
        self.p.partitions = self.partitions
        self.p.filesystem = lambda path: copy.deepcopy(self.fs.get(path, {}))
        self.p.has_windows = lambda path: self.windows
        self.p.progress = lambda *args: None
        self.sleeps = []
        self.sleep_patch = patch.object(self.p.time, "sleep", side_effect=lambda seconds: self.sleeps.append(seconds))
        self.sleep_patch.start()
        self.addCleanup(self.sleep_patch.stop)

    @property
    def receipt(self):
        return self.p.STATE / "windows-partitions.json"

    def command(self, *args, **kwargs):
        args = tuple(map(str, args))
        self.calls.append((args, kwargs))
        if args[:2] == ("sfdisk", "--json"):
            return json.dumps({"partitiontable": self.table})
        if args[:2] == ("sfdisk", "--append"):
            plan = json.loads(self.receipt.read_text())
            for owned in plan["owned"]:
                if owned["uuid"] not in kwargs["stdin"]:
                    continue
                node = str(self.root / ("partition-" + owned["uuid"]))
                Path(node).write_bytes(bytes(4096))
                part = self.p.part_identity(owned)
                part["node"] = node
                self.nodes[owned["uuid"]] = node
                self.table["partitions"].append(part)
                if self.partial_append:
                    raise self.p.Stop("failed", "fixture: interrupted append")
            return True
        if args[0] in ("partx", "udevadm"):
            return False  # An already-known kernel partition is harmless.
        if args[:3] == ("wipefs", "--no-act", "--json"):
            return json.dumps(dict(signatures=self.signatures))
        if args[0].startswith("mkfs."):
            if self.fail_format == args[0] and not self.fail_after_format:
                raise self.p.Stop("failed", "fixture: interrupted format")
            kind = "ntfs" if args[0] == "mkfs.ntfs" else "vfat"
            label = "MONETWIN" if kind == "ntfs" else "MONETSETUP"
            self.fs[args[-1]] = dict(TYPE=kind, LABEL=label,
                                   UUID="0123456789ABCDEF" if kind == "ntfs" else "1234-ABCD",
                                   VERSION="3.1" if kind == "ntfs" else "FAT32")
            if self.fail_format == args[0]:
                raise self.p.Stop("failed", "fixture: formatter exited after writing")
            return ""
        raise AssertionError(f"Unmocked command: {args}")

    def partitions(self, disk):
        if self.delays:
            self.delays -= 1
            return []
        return [dict(path=p["node"], partuuid=p["uuid"], partlabel=p["name"], size=p["size"] * 512,
                     partn=i + 1, mountpoints=["/fixture"] if self.mounted else [],
                     children=[{}] if self.children else []) for i, p in enumerate(self.table["partitions"])]

    def formats(self):
        return [cmd for cmd, _ in self.calls if cmd[0].startswith("mkfs.")]

    def appends(self):
        return [kwargs["stdin"] for cmd, kwargs in self.calls if cmd[:2] == ("sfdisk", "--append")]

    def recovery_fixture(self):
        p = self.p
        esp = self.table["partitions"][0]
        esp.update(type=p.EFI_SYSTEM, name="EFI System")
        self.fs[esp["node"]] = dict(TYPE="vfat", VERSION="FAT32", UUID="ABCD-EF34")
        win, setup, _ = p.make_partitions(self.disk)
        self.calls.clear()
        self.windows = True
        p.STATUS = p.STATE / "windows-setup"
        p.set_status("installed")
        p.root_disk = lambda: self.disk
        p.recovery_review = lambda action: dict(state="available", token="a"*64, drive=self.disk,
                                               windows=win, setup=setup, windowsId="0123456789ABCDEF", setupId="1234-ABCD")
        p.run = lambda *a, **k: True if a[0] == "ntfs-3g.probe" else self.command(*a, **k)
        return win, setup

    def test_explicit_recovery_requires_current_ownership_serial_and_inactive_volumes(self):
        win, setup = self.recovery_fixture()
        p = self.p
        original = self.receipt.read_bytes()
        with self.assertRaises(p.Stop):
            p.recovery_target("reinstall", "b"*64)
        self.mounted = True
        with self.assertRaises(p.Stop):
            p.recovery_target("repair", "a"*64)
        self.mounted = False
        for path in (win, setup):
            with patch.dict(self.fs[path], UUID="ABCD-4321"):
                with self.assertRaises(p.Stop):
                    p.recovery_target("reinstall", "a"*64)
        self.table["partitions"][0]["start"] += 1
        with self.assertRaises(p.Stop):
            p.recovery_target("reinstall", "a"*64)
        self.assertEqual(self.receipt.read_bytes(), original)
        self.assertEqual(self.formats(), [])
        self.assertEqual(self.appends(), [])

    def test_planned_windows_with_old_filesystem_is_never_an_ordinary_retry(self):
        win, setup = self.recovery_fixture()
        p = self.p
        plan = json.loads(self.receipt.read_text())
        for part in plan["owned"]:
            part.pop("fs_uuid")
            part["phase"] = "planned"
        p.save_partition_plan(plan)
        self.fs[setup] = {}
        original = p.recovery_review
        p.recovery_review = lambda action: dict(original(action), setupId=None)
        with self.assertRaises(p.Stop):
            p.make_partitions(self.disk)
        self.assertEqual(p.recovery_target("repair", "a"*64)[2][0]["path"],win)
        self.windows = False
        with self.assertRaises(p.Stop):
            p.recovery_target("reinstall", "a"*64)
        self.assertFalse(self.formats())

    def test_missing_entry_repair_does_not_download_format_or_restart(self):
        self.recovery_fixture()
        p = self.p
        with patch.object(p,"restore_windows_entry",return_value=True), patch.object(p,"download_windows") as download, \
                patch.object(p,"boot_setup_once") as arm:
            self.assertEqual(p.recover_windows("repair","a"*64),0)
            download.assert_not_called()
            arm.assert_not_called()
        self.assertEqual(p.STATUS.read_text(),"installed")
        self.assertEqual((p.STATE/"windows-recovery").read_text(),"repaired")
        self.assertFalse(self.formats())

    def test_entry_registration_requires_both_boot_files_and_preserves_boot_order(self):
        self.recovery_fixture()
        p = self.p
        plan = json.loads(self.receipt.read_text())
        folder = self.root / "esp/EFI/Microsoft/Boot"
        folder.mkdir(parents=True)
        esp = self.table["partitions"][0]
        real = p.run
        writes = []
        def firmware(*args, **kwargs):
            if args[0] != "efibootmgr":
                return real(*args,**kwargs)
            if "--create-only" in args:
                writes.append(args)
                return True
            return ("Boot0005* Windows Boot Manager\tHD(1,GPT,"+esp["uuid"]+
                    ",0x800,0x800)/\\EFI\\Microsoft\\Boot\\bootmgfw.efi\n") if writes else ""
        p.run = firmware
        failed = p.STATE / "bad-entries"
        failed.write_text("0002\n0005\n0003")
        with patch.object(p,"recovery_mount",return_value=nullcontext(self.root/"esp")):
            (folder/"bootmgfw.efi").write_bytes(b"MZ")
            self.assertFalse(p.restore_windows_entry(self.disk,plan))
            self.assertEqual(writes,[])
            self.assertEqual(failed.read_text(), "0002\n0005\n0003")
            (folder/"BCD").write_bytes(b"regf")
            self.assertTrue(p.restore_windows_entry(self.disk,plan))
            self.assertEqual(failed.read_text(), "0002\n0003")
            failed.write_text("0005\n0003")
            self.assertFalse(p.restore_windows_entry(self.disk,plan))
            self.assertEqual(failed.read_text(), "0005\n0003")
            self.assertTrue(p.restore_windows_entry(self.disk,plan,after_repair=True))
            self.assertEqual(failed.read_text(), "0003")
        self.assertEqual(len(writes),1)
        self.assertEqual(writes[0][1:6],("--create-only","-d",self.disk,"-p",1))
        self.assertFalse(self.formats())

    def test_reinstall_rechecks_after_download_and_before_format(self):
        win, setup = self.recovery_fixture()
        p = self.p
        disk,plan,devices,review = p.recovery_target("reinstall","a"*64)
        for key in (win, setup):
            with patch.dict(self.fs[key],UUID="another-volume"):
                with self.assertRaises(p.Stop):
                    p.replace_windows_volume(disk,plan,devices,review)
        with patch.object(p,"root_disk",return_value="/dev/different"):
            with self.assertRaises(p.Stop):
                p.replace_windows_volume(disk,plan,devices,review)
        self.assertFalse(self.formats())
        with patch.object(p,"require_setup_payload"), patch.object(p,"check_work_dir"), \
                patch.object(p,"region",return_value=("en-US","en-US","us","UTC")), \
                patch.object(p,"download_windows",side_effect=p.Stop("download-failed","damaged media")):
            self.assertEqual(p.recover_windows("reinstall","a"*64),2)
        self.assertEqual(p.STATUS.read_text(),"installed")
        self.assertFalse(self.formats())
        self.assertEqual(self.appends(), [])

    def test_media_size_includes_boot_files_and_only_applicable_drivers(self):
        self.p.SETUP_MIB = 8192
        self.p.SHARE = self.root / "payload"
        drivers = self.p.SHARE / "drivers"
        drivers.mkdir(parents=True)
        single = self.root / "windows.wim"
        # Sparse fixtures for the December x64 consumer media and offline drivers.
        with single.open("wb") as file:
            file.truncate(7720175610)
        with (drivers / "offline").open("wb") as file:
            file.truncate(128 * 1024**2)
        boot = 729805317 + 52436992
        with patch.object(self.p, "offline_drivers", return_value=None):
            self.p.check_setup_capacity(boot, single)
        with patch.object(self.p, "offline_drivers", return_value=drivers):
            with self.assertRaisesRegex(self.p.Stop, "exceed") as error:
                self.p.check_setup_capacity(boot, single)
            self.assertEqual(error.exception.status, "no-space")
            self.p.STATE.mkdir(exist_ok=True)
            (self.p.STATE / "windows-reserved-mib").write_text("102400")
            (self.p.STATE / "windows-setup-mib").write_text("10240")
            self.p.check_setup_capacity(boot, single)
        self.assertFalse(self.calls)

    def test_setup_budget_must_match_the_reviewed_reservation(self):
        self.p.STATE.mkdir(exist_ok=True)
        size = self.p.STATE / "windows-setup-mib"
        size.write_text("10240\n")
        with self.assertRaises(self.p.Stop):
            self.p.new_partition_plan(self.disk, self.table)
        (self.p.STATE / "windows-reserved-mib").write_text("131072")
        mib = 2048
        self.table["lastlba"] = (128 + 8 + 1) * 1024 * mib - 34
        with self.assertRaises(self.p.Stop):
            self.p.new_partition_plan(self.disk, self.table)
        self.table["lastlba"] += 2 * 1024 * mib
        plan = self.p.new_partition_plan(self.disk, self.table)
        self.assertEqual([part["size"] for part in plan["owned"]], [131072 * mib, 10240 * mib])
        self.p.check_partition_plan(self.table, plan)
        for value in ("8192", "0", "12288", "bad"):
            size.write_text(value)
            with self.assertRaises(self.p.Stop):
                self.p.check_partition_plan(self.table, plan)
        self.assertFalse(self.calls)

    def test_only_the_reviewed_tail_space_can_be_used(self):
        self.p.STATE.mkdir(exist_ok=True)
        marker = self.p.STATE / "windows-reserved-mib"
        marker.write_text("131072")
        self.p.SETUP_MIB = 8192
        mib = 2048
        self.table["lastlba"] = (128 + 8 + 1) * 1024 * mib - 34
        plan = self.p.new_partition_plan(self.disk, self.table)
        self.assertEqual(plan["owned"][0]["size"], 131072 * mib)
        # Fedora reqpart can use 600 MiB EFI and 1 GiB boot, less than
        # Setup's 1 GiB EFI and 2 GiB boot. The extra space stays free.
        self.table["lastlba"] += (3072 - 600 - 1024) * mib
        plan = self.p.new_partition_plan(self.disk, self.table)
        self.assertEqual(plan["owned"][0]["size"], 131072 * mib)
        self.table["lastlba"] -= (3072 - 600 - 1024) * mib
        for size in ("bad", "65536", "102400"):
            marker.write_text(size)
            with self.assertRaises(self.p.Stop):
                self.p.new_partition_plan(self.disk, self.table)
        marker.write_text("131072")
        self.table["lastlba"] -= 2 * 1024 * mib
        with self.assertRaises(self.p.Stop):
            self.p.new_partition_plan(self.disk, self.table)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.calls)

    def test_new_partitions_are_recorded_before_creation_and_verified_before_return(self):
        with patch.object(self.p, "progress") as progress:
            result = self.p.make_partitions(self.disk)
        # Media verification is complete by the time we touch the drive.
        self.assertGreater(progress.call_args.args[0], 73)
        self.assertLess(progress.call_args.args[0], 76)
        plan = json.loads(self.receipt.read_text())
        self.assertEqual(self.receipt.stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(self.appends()), 1)
        self.assertEqual(len(self.formats()), 2)
        self.assertEqual(result[2], 3)
        self.assertTrue(all(p["phase"] == "formatted" and p["fs_uuid"] for p in plan["owned"]))
        self.assertNotIn("-F", self.formats()[0])  # Do not override NTFS's mounted-device guard.
        self.assertEqual(self.table["partitions"][0]["name"], "Keep this partition")
        self.p.make_partitions(self.disk)
        self.assertEqual(len(self.formats()), 2)
        self.assertEqual(len(self.appends()), 1)

    def test_delayed_devices_and_retry_after_discovery_exhaustion_do_not_append_twice(self):
        self.delays = 6
        with self.assertRaisesRegex(self.p.Stop, "saved plan will be reused"):
            self.p.make_partitions(self.disk)
        self.assertEqual(self.sleeps, [1] * 5)
        self.assertFalse(self.formats())
        self.assertEqual(len(self.appends()), 1)
        self.delays = 2
        self.p.make_partitions(self.disk)
        self.assertEqual(len(self.appends()), 1)
        self.assertEqual(len(self.formats()), 2)

    def test_partial_partition_creation_only_adds_the_missing_recorded_partition(self):
        self.partial_append = True
        with self.assertRaisesRegex(self.p.Stop, "interrupted append"):
            self.p.make_partitions(self.disk)
        first = self.table["partitions"][-1]["uuid"]
        self.partial_append = False
        self.p.make_partitions(self.disk)
        self.assertEqual(len(self.table["partitions"]), 3)
        self.assertNotIn(first, self.appends()[-1])

    def test_retry_after_first_format_does_not_format_it_again(self):
        self.fail_format = "mkfs.vfat"
        with self.assertRaises(self.p.Stop):
            self.p.make_partitions(self.disk)
        self.fail_format = None
        self.p.make_partitions(self.disk)
        self.assertEqual(sum(c[0] == "mkfs.ntfs" for c in self.formats()), 1)
        self.assertEqual(sum(c[0] == "mkfs.vfat" for c in self.formats()), 2)

    def test_formatter_failure_after_writing_resumes_without_reformat(self):
        self.fail_format, self.fail_after_format = "mkfs.ntfs", True
        with self.assertRaises(self.p.Stop):
            self.p.make_partitions(self.disk)
        self.fail_format = None
        self.p.make_partitions(self.disk)
        self.assertEqual(sum(c[0] == "mkfs.ntfs" for c in self.formats()), 1)

    def test_labels_and_missing_filesystem_do_not_authorize_adopting_old_partitions(self):
        for label in (self.p.WINDOWS_LABEL, self.p.SETUP_LABEL):
            with self.subTest(label=label):
                self.table["partitions"][0]["name"] = label
                with self.assertRaisesRegex(self.p.Stop, "no ownership record"):
                    self.p.make_partitions(self.disk)
                self.assertFalse(self.receipt.exists())
                self.assertFalse(self.appends())
                self.assertFalse(self.formats())

    def pending(self):
        self.delays = 6
        with self.assertRaises(self.p.Stop):
            self.p.make_partitions(self.disk)

    def legacy_plan(self):
        self.pending()
        plan = json.loads(self.receipt.read_text())
        self.receipt.unlink()
        self.delays = 0
        self.calls.clear()
        return plan

    def test_legacy_inspection_changes_nothing_and_explicit_recovery_reuses_exact_partitions(self):
        plan = self.legacy_plan()
        before = copy.deepcopy(self.table)
        self.p.recover_partition_plan(self.disk, plan)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.formats())
        self.assertFalse(self.appends())
        self.p.recover_partition_plan(self.disk, plan, adopt=True)
        self.assertEqual(json.loads(self.receipt.read_text()), plan)
        self.p.make_partitions(self.disk)
        self.assertEqual(self.table, before)
        self.assertFalse(self.appends())
        self.assertEqual(len(self.formats()), 2)
        # Re-running the explicit repair preserves both formatted filesystems.
        self.p.recover_partition_plan(self.disk, plan, adopt=True)
        self.p.make_partitions(self.disk)
        self.assertEqual(len(self.formats()), 2)

    def test_legacy_recovery_rejects_signatures_mounts_missing_and_changed_partitions(self):
        plan = self.legacy_plan()
        original = copy.deepcopy(self.table)
        cases = ("filesystem", "signature", "mounted", "holder", "missing", "changed", "other-disk", "staged")
        for case in cases:
            with self.subTest(case=case):
                self.table = copy.deepcopy(original)
                self.fs.clear()
                self.signatures = []
                self.mounted = self.children = False
                (self.p.STATE / "windows-staging.json").unlink(missing_ok=True)
                if case == "filesystem": self.fs[self.table["partitions"][2]["node"]] = dict(TYPE="ext4")
                if case == "signature": self.signatures = [dict(type="gpt")]
                if case == "mounted": self.mounted = True
                if case == "holder": self.children = True
                if case == "missing": self.table["partitions"].pop()
                if case == "changed": self.table["partitions"][0]["size"] += 1
                if case == "other-disk": self.table["id"] = "foreign"
                if case == "staged": (self.p.STATE / "windows-staging.json").write_text("{}")
                with self.assertRaises(self.p.Stop):
                    self.p.recover_partition_plan(self.disk, plan, adopt=True)
                self.assertFalse(self.receipt.exists())
                self.assertFalse(self.formats())
                self.assertFalse(self.appends())

    def test_legacy_probe_failure_cannot_authorize_recovery(self):
        plan = self.legacy_plan()
        with patch.object(self.p, "filesystem", side_effect=self.p.Stop("failed", "unreadable")):
            with self.assertRaisesRegex(self.p.Stop, "unreadable"):
                self.p.recover_partition_plan(self.disk, plan, adopt=True)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.formats())

    def test_inspection_entry_point_does_not_change_status_or_start_preparation(self):
        plan = self.legacy_plan()
        file = self.root / "reviewed-plan.json"
        file.write_text(json.dumps(plan))
        for invalid in (False, True):
            with self.subTest(invalid=invalid):
                if invalid:
                    self.signatures = [dict(type="ntfs")]
                with patch.object(self.p.sys, "argv", ["monet-prepare-windows", "--inspect-recovery", str(file)]), \
                        patch.object(self.p.os, "geteuid", return_value=0), \
                        patch.object(self.p.Path, "is_dir", return_value=True), \
                        patch.object(self.p, "root_disk", return_value=self.disk), \
                        patch.object(self.p, "set_status") as status, \
                        patch.object(self.p, "make_partitions") as prepare:
                    self.assertEqual(self.p.prepare_main(), 2 if invalid else 0)
                    status.assert_not_called()
                    prepare.assert_not_called()
                self.assertFalse(self.receipt.exists())

    def test_unavailable_media_stops_before_recovery_receipt_or_any_storage_changes(self):
        plan = self.legacy_plan()
        file = self.root / "reviewed-plan.json"
        file.write_text(json.dumps(plan))
        self.p.STATUS = self.p.STATE / "windows-setup"
        self.p.WORK = self.root / "downloads"
        errors = {
            "blocked": (self.p.Stop("download-failed", "blocked"), "blocked"),
            "missing-catalog": (self.p.Stop("download-failed", "No catalog"), "No catalog"),
        }
        for kind in (*errors, "interrupted", "missing-iso", "empty-iso"):
            with self.subTest(kind=kind):
                iso = self.root / "input.iso"
                iso.unlink(missing_ok=True)
                if kind == "empty-iso": iso.touch()
                args = ["monet-prepare-windows", "--recover-plan", str(file)]
                if kind.endswith("iso"): args += ["--iso", str(iso)]
                with patch.object(self.p.sys, "argv", args), \
                        patch.object(self.p.os, "geteuid", return_value=0), \
                        patch.object(self.p.Path, "is_dir", return_value=True), \
                        patch.object(self.p, "root_disk", return_value=self.disk), \
                        patch.object(self.p, "require_setup_payload"), \
                        patch.object(self.p, "resume_staged_setup", return_value=None), \
                        patch.object(self.p, "check_work_dir"), \
                        patch.object(self.p.shutil, "disk_usage", return_value=SimpleNamespace(free=32 << 30)), \
                        patch.object(self.p, "windows_download_link", side_effect=errors.get(kind, (None,))[0],
                                     return_value=("http://example.invalid/windows.esd", 7, "0" * 64)), \
                        patch.object(self.p, "download", side_effect=self.p.Stop("download-failed", "interrupted")), \
                        patch.object(self.p, "progress") as progress:
                    self.assertEqual(self.p.prepare_main(), 2)
                    if kind in errors:
                        progress.assert_called_with(0, errors[kind][1])
                self.assertEqual(self.p.STATUS.read_text(), "download-failed")
                self.assertFalse(self.receipt.exists())
                self.assertFalse(self.formats())
                self.assertFalse(self.appends())

    def test_pending_setup_with_no_verified_payload_does_not_download_or_change_storage(self):
        self.p.STATUS = self.p.STATE / "windows-setup"
        self.p.STATE.mkdir(parents=True, exist_ok=True)
        self.p.STATUS.write_text("pending")
        with patch.object(self.p.sys, "argv", ["monet-prepare-windows"]), \
                patch.object(self.p.os, "geteuid", return_value=0), \
                patch.object(self.p.Path, "is_dir", return_value=True), \
                patch.object(self.p, "root_disk", return_value=self.disk), \
                patch.object(self.p, "require_setup_payload"), \
                patch.object(self.p, "windows_download_link") as download, \
                patch.object(self.p, "make_partitions") as partition, \
                patch.object(self.p, "progress") as progress:
            self.assertEqual(self.p.prepare_main(), 2)
            download.assert_not_called()
            partition.assert_not_called()
            progress.assert_called_with(0, "the prepared Windows installation could not be found")
        self.assertEqual(self.p.STATUS.read_text(), "failed")

    def test_invalid_iso_stops_before_partitioning_or_staging(self):
        self.p.STATUS = self.p.STATE / "windows-setup"
        self.p.STATE.mkdir(exist_ok=True)
        self.p.STATUS.write_text("waiting")
        self.p.WORK = self.root / "downloads"
        iso = self.root / "input.iso"
        iso.write_bytes(b"not an empty ISO")
        iso_dir = self.p.MOUNT / "iso"
        for name in ("sources/boot.wim", "sources/install.wim", "efi/boot/bootx64.efi",
                     "efi/microsoft/boot/bcd", "boot/boot.sdi"):
            path = iso_dir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")

        for failure in ("mount", "verify", "oversize", "link"):
            calls = []
            if failure == "link":
                (iso_dir / "linked-file").symlink_to(iso)

            def command(*args, **kwargs):
                calls.append(args)
                if args[0] == "mount":
                    if failure == "mount":
                        raise self.p.Stop("failed", "fixture ISO could not be mounted")
                elif args[:2] == ("wimlib-imagex", "info"):
                    return "Boot Index: 2\n"
                elif args[:2] == ("wimlib-imagex", "export"):
                    args[4].write_bytes(b"exported edition")
                elif failure == "verify" and args[:2] == ("wimlib-imagex", "verify") and args[2].name == "windows.wim":
                    raise self.p.Stop("failed", "fixture checksum mismatch")

            with self.subTest(failure=failure), \
                    patch.object(self.p.sys, "argv", ["monet-prepare-windows", "--iso", str(iso)]), \
                    patch.object(self.p.os, "geteuid", return_value=0), \
                    patch.object(self.p.Path, "is_dir", return_value=True), \
                    patch.object(self.p, "root_disk", return_value=self.disk), \
                    patch.object(self.p, "require_setup_payload"), \
                    patch.object(self.p, "resume_staged_setup", return_value=None), \
                    patch.object(self.p, "check_work_dir"), \
                    patch.object(self.p, "wim_images", return_value=[(2, "Windows Setup")]), \
                    patch.object(self.p, "run", side_effect=command), \
                    patch.object(self.p, "make_partitions") as partitions, \
                    patch.object(self.p, "stage") as stage:
                self.assertEqual(self.p.prepare_main(), 2)
                partitions.assert_not_called()
                stage.assert_not_called()
            self.assertEqual(self.p.STATUS.read_text(), "no-space" if failure == "oversize" else "download-failed")
            marker = self.p.STATE / "windows-media-limit"
            if failure == "oversize":
                self.assertRegex(marker.read_text(), r"^iso [0-9]+ 8\n$")
            else:
                self.assertFalse(marker.exists())
            self.assertTrue(iso.exists())
            self.assertEqual(list(self.p.WORK.iterdir()), [])
            if failure != "mount":
                self.assertIn(("umount", iso_dir), calls)
            if failure == "link":
                self.assertEqual([call[0] for call in calls], ["mount", "umount"])

    def test_corrupt_cached_download_is_cleared_but_interrupted_download_is_kept(self):
        self.p.STATUS = self.p.STATE / "windows-setup"
        self.p.STATE.mkdir(exist_ok=True)
        self.p.STATUS.write_text("waiting")
        self.p.WORK = self.root / "downloads"
        self.p.WORK.mkdir()
        iso = self.p.WORK / "windows.esd"
        receipt = iso.with_suffix(".etag")
        for interrupted in (True, False):
            def download(url, target, *, expected_size):
                self.assertEqual(expected_size, 7)
                target.write_bytes(b"fixture")
                receipt.write_text("download identity")
                if interrupted:
                    raise self.p.Stop("download-failed", "connection interrupted")

            with self.subTest(interrupted=interrupted), \
                    patch.object(self.p.sys, "argv", ["monet-prepare-windows"]), \
                    patch.object(self.p.os, "geteuid", return_value=0), \
                    patch.object(self.p.Path, "is_dir", return_value=True), \
                    patch.object(self.p, "root_disk", return_value=self.disk), \
                    patch.object(self.p, "require_setup_payload"), \
                    patch.object(self.p, "resume_staged_setup", return_value=None), \
                    patch.object(self.p, "check_work_dir"), \
                    patch.object(self.p.shutil, "disk_usage", return_value=SimpleNamespace(free=32 << 30)), \
                    patch.object(self.p, "windows_download_link", return_value=("http://example.invalid/media", 7, hashlib.sha256(b"fixture").hexdigest())), \
                    patch.object(self.p, "download", side_effect=download), \
                    patch.object(self.p, "windows_media", side_effect=self.p.Stop("download-failed", "corrupt media")), \
                    patch.object(self.p, "make_partitions") as partitions:
                self.assertEqual(self.p.prepare_main(), 2)
                partitions.assert_not_called()
            self.assertEqual(self.p.STATUS.read_text(), "download-failed")
            self.assertEqual(iso.exists(), interrupted)
            self.assertEqual(receipt.exists(), interrupted)

    def test_legacy_recovery_refuses_preformatted_input_and_existing_record_changes(self):
        plan = self.legacy_plan()
        wrong = copy.deepcopy(plan)
        wrong["owned"][0]["phase"] = "formatted"
        with self.assertRaisesRegex(self.p.Stop, "unformatted partition plan"):
            self.p.recover_partition_plan(self.disk, wrong, adopt=True)
        self.p.save_partition_plan(wrong)
        self.table["partitions"][1]["size"] -= 1
        with self.assertRaises(self.p.Stop):
            self.p.recover_partition_plan(self.disk, plan, adopt=True)
        self.assertEqual(json.loads(self.receipt.read_text()), wrong)
        self.assertFalse(self.formats())

    def test_changed_disk_reused_partition_or_new_user_partition_is_never_formatted(self):
        self.pending()
        original = copy.deepcopy(self.table)
        for change in (lambda: self.table.update(id="different-disk"),
                       lambda: self.table["partitions"][1].update(size=10),
                       lambda: self.table["partitions"][1].update(uuid="22222222-2222-2222-2222-222222222222"),
                       lambda: self.table["partitions"].append(dict(self.table["partitions"][0], start=1, uuid="other"))):
            self.table = copy.deepcopy(original)
            change()
            with self.assertRaises(self.p.Stop):
                self.p.make_partitions(self.disk)
            self.assertFalse(self.formats())

    def test_retry_rejects_old_monet_label_before_any_download_iso_or_partition_work(self):
        p = self.p
        self.pending()
        self.calls.clear()
        plan = json.loads(self.receipt.read_text())
        p.STATUS, p.PROGRESS, p.LOG = (p.STATE / f for f in ("windows-setup", "progress", "test.log"))
        p.STATUS.write_text("failed")
        for source in ([], ["--iso", "fixture.iso"]):
            for index in (0, 1):
                entry = plan["owned"][index]
                found = dict(TYPE=entry["fstype"], LABEL=entry["fslabel"], UUID="unknown")
                with self.subTest(source=source, index=index), \
                        patch.object(p.sys, "argv", ["monet-prepare-windows", *source]), \
                        patch.object(p.os, "geteuid", return_value=0), patch.object(p.Path, "is_dir", return_value=True), \
                        patch.object(p, "root_disk", return_value=self.disk), patch.object(p, "require_setup_payload"), \
                        patch.object(p, "resume_staged_setup", return_value=None), \
                        patch.object(p, "filesystem", side_effect=[{}] * index + [found]) as probe, \
                        patch.object(p, "check_work_dir") as work, patch.object(p, "download_windows") as download, \
                        patch.object(p, "windows_media") as media, patch.object(p, "make_partitions") as partitions:
                    self.assertEqual(p.prepare_main(), 2)
                    self.assertEqual(p.STATUS.read_text(), "failed")
                    self.assertIn("unexpected filesystem", p.LOG.read_text().splitlines()[-1])
                    self.assertEqual(probe.call_args.kwargs["extent"], (entry["start"] * 512, entry["size"] * 512))
                    for command in work, download, media, partitions:
                        command.assert_not_called()
                    self.assertEqual(json.loads(self.receipt.read_text()), plan)
        self.assertFalse(self.formats())
        self.assertFalse(self.appends())

    def test_preflight_validates_the_saved_plan_and_existing_filesystem_serials(self):
        self.p.make_partitions(self.disk)
        plan = json.loads(self.receipt.read_text())
        probes = [self.fs[self.nodes[p["uuid"]]] for p in plan["owned"]]
        with patch.object(self.p, "filesystem", side_effect=probes):
            self.p.preflight_windows_space(self.disk)
        with patch.object(self.p, "filesystem", return_value=dict(probes[0], UUID="different")), \
                self.assertRaisesRegex(self.p.Stop, "unexpected filesystem"):
            self.p.preflight_windows_space(self.disk)
        with patch.dict(self.table, id="replacement"), patch.object(self.p, "filesystem") as read, \
                self.assertRaisesRegex(self.p.Stop, "does not match"):
            self.p.preflight_windows_space(self.disk)
        read.assert_not_called()

    def test_foreign_second_filesystem_is_detected_before_first_format(self):
        self.pending()
        setup = self.table["partitions"][2]["node"]
        self.fs[setup] = dict(TYPE="ext4", UUID="personal-data")
        with self.assertRaisesRegex(self.p.Stop, "unexpected filesystem"):
            self.p.make_partitions(self.disk)
        self.assertFalse(self.formats())

    def test_missing_previously_formatted_setup_stops_before_any_new_format(self):
        self.pending()
        plan = json.loads(self.receipt.read_text())
        plan["owned"][1].update(phase="formatted", fs_uuid="lost-filesystem")
        self.p.save_partition_plan(plan)
        with self.assertRaisesRegex(self.p.Stop, "filesystem is missing"):
            self.p.make_partitions(self.disk)
        self.assertFalse(self.formats())

    def test_mounted_and_active_device_mapper_targets_are_rejected(self):
        self.pending()
        self.mounted = True
        with self.assertRaisesRegex(self.p.Stop, "in use"):
            self.p.make_partitions(self.disk)
        self.mounted, self.children = False, True
        with self.assertRaisesRegex(self.p.Stop, "in use"):
            self.p.make_partitions(self.disk)
        self.assertFalse(self.formats())

    def test_completed_or_changed_filesystem_is_not_reformatted(self):
        self.p.make_partitions(self.disk)
        count = len(self.formats())
        win = self.table["partitions"][1]["node"]
        saved = dict(self.fs[win])
        for replacement in ({}, {**saved, "UUID": "replacement"}, {**saved, "LABEL": "Windows"}):
            self.fs[win] = replacement
            with self.assertRaises(self.p.Stop):
                self.p.make_partitions(self.disk)
            self.assertEqual(len(self.formats()), count)
        self.fs[win], self.windows = saved, True
        with self.assertRaisesRegex(self.p.Stop, "automatic reinstall"):
            self.p.make_partitions(self.disk)
        self.assertEqual(len(self.formats()), count)

    def test_receipt_failure_does_not_change_the_partition_table(self):
        with patch.object(self.p, "save_partition_plan", side_effect=OSError("fixture: full disk")):
            with self.assertRaises(OSError):
                self.p.make_partitions(self.disk)
        self.assertFalse(self.appends())
        self.assertFalse(self.formats())

    def test_device_removal_between_preflight_and_format_cannot_format_a_stale_path(self):
        self.pending()
        original = self.p.mapped_partitions
        calls = []
        def remove_before_second_read(disk, plan):
            calls.append(True)
            if len(calls) == 2:
                self.table["partitions"].pop()
            return original(disk, plan)
        self.p.mapped_partitions = remove_before_second_read
        with self.assertRaisesRegex(self.p.Stop, "disappeared before formatting"):
            self.p.make_partitions(self.disk)
        self.assertFalse(self.formats())

    def test_stale_kernel_path_with_matching_cached_guid_is_rejected(self):
        self.pending()
        original = self.p.partitions
        def stale(disk):
            parts = original(disk)
            parts[1]["path"] = "/dev/someone-elses-data"
            return parts
        self.p.partitions = stale
        with self.assertRaisesRegex(self.p.Stop, "kernel's Windows partition identity"):
            self.p.make_partitions(self.disk)
        self.assertFalse(self.formats())

    def test_concurrent_setup_does_not_touch_status_or_storage(self):
        self.p.MOUNT.mkdir()
        with (self.p.MOUNT / "windows-setup.lock").open("a") as lock, \
                patch.object(self.p.os, "geteuid", return_value=0), patch.object(self.p, "prepare_main") as main:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.p.main(), 2)
            main.assert_not_called()

    def test_deployment_handoff_binds_both_filesystems_and_the_existing_shared_efi(self):
        esp = self.table["partitions"][0]
        esp["type"] = self.p.EFI_SYSTEM
        self.fs[esp["node"]] = dict(TYPE="vfat", VERSION="FAT32", UUID="CAFE-1234")
        self.p.make_partitions(self.disk)
        count = len(self.formats())
        manifest = self.p.deployment_manifest(self.disk)
        self.assertEqual(manifest["disk_guid"], self.table["id"])
        self.assertEqual(manifest["efi"]["guid"], esp["uuid"])
        self.assertEqual(manifest["efi"]["filesystem_id"], "CAFE-1234")
        self.assertEqual(manifest["windows"]["offset"], self.table["partitions"][1]["start"] * 512)
        self.assertEqual(manifest["setup"]["filesystem_id"], "1234-ABCD")
        self.assertEqual(len(self.formats()), count)
        self.fs[esp["node"]]["VERSION"] = "FAT16"
        with self.assertRaisesRegex(self.p.Stop, "verified FAT32"):
            self.p.deployment_manifest(self.disk)

    def test_handoff_rejects_missing_or_ambiguous_efi(self):
        self.p.make_partitions(self.disk)
        with self.assertRaisesRegex(self.p.Stop, "identified uniquely"):
            self.p.deployment_manifest(self.disk)

    def test_handoff_rejects_stale_efi_device_and_invalid_filesystem_ids(self):
        esp = self.table["partitions"][0]
        esp["type"] = self.p.EFI_SYSTEM
        self.fs[esp["node"]] = dict(TYPE="vfat", VERSION="FAT32", UUID="CAFE-1234")
        self.p.make_partitions(self.disk)
        original = self.p.partitions
        def stale(disk):
            rows = original(disk)
            rows[0]["path"] = "/dev/not-the-shared-efi"
            return rows
        with patch.object(self.p, "partitions", side_effect=stale):
            with self.assertRaisesRegex(self.p.Stop, "shared EFI identity"):
                self.p.deployment_manifest(self.disk)
        self.fs[esp["node"]]["UUID"] = "not-a-volume-id"
        with self.assertRaisesRegex(self.p.Stop, "invalid identity"):
            self.p.deployment_manifest(self.disk)
        self.fs[esp["node"]]["UUID"] = "CAFE-1234"
        setup = self.table["partitions"][-1]["node"]
        self.fs[setup]["VERSION"] = "FAT16"
        with self.assertRaisesRegex(self.p.Stop, "verified FAT32"):
            self.p.deployment_manifest(self.disk)


class FilesystemProbe(unittest.TestCase):
    def test_short_extent_cannot_be_treated_as_empty(self):
        prepare = load("linux/libexec/monet-prepare-windows", "prepare_short_extent")
        with tempfile.NamedTemporaryFile() as file, patch.object(prepare.subprocess, "run") as read:
            file.truncate(8192)
            with self.assertRaisesRegex(prepare.Stop, "short partition extent"):
                prepare.filesystem(file.name, extent=(4096, 8192))
            read.assert_not_called()

    def test_unreadable_or_conflicting_probe_is_not_treated_as_empty(self):
        prepare = load("linux/libexec/monet-prepare-windows", "prepare_probe_fixture")
        with tempfile.NamedTemporaryFile() as file:
            file.write(bytes(4096)); file.flush()
            for code, out, error, empty in ((2, "", "", True), (2, "", "read error", False),
                                           (8, "TYPE=ntfs", "", False), (4, "", "", False)):
                with self.subTest(code=code, error=error), patch.object(prepare.subprocess, "run", return_value=
                        subprocess.CompletedProcess([], code, out, error)):
                    if empty:
                        self.assertEqual(prepare.filesystem(file.name), {})
                    else:
                        with self.assertRaises(prepare.Stop):
                            prepare.filesystem(file.name)


@unittest.skipUnless(shutil.which("sfdisk") and shutil.which("blkid"), "native GPT/blkid tools")
class NativeImages(unittest.TestCase):
    @unittest.skipUnless(shutil.which("mkfs.ntfs"), "native NTFS formatter")
    def test_old_ntfs_at_a_real_gpt_offset_is_detected_before_the_first_append(self):
        with tempfile.TemporaryDirectory(prefix="monet-ntfs-offset-") as tmp:
            root = Path(tmp)
            p = load("linux/libexec/monet-prepare-windows", "prepare_native_offset")
            p.STATE, p.LOG = root / "state", root / "log"
            disk, volume = root / "disk.img", root / "old.img"
            # Use scaled-down test partitions in ordinary files. Never create
            # kernel devices or run a formatter on the simulated system disk.
            with disk.open("wb") as file:
                file.truncate(160 << 20)
            layout = "label: gpt\nstart=2048, size=2048, name=Keep\n"
            subprocess.run(["sfdisk", str(disk)], input=layout, text=True, capture_output=True, check=True, timeout=10)
            with volume.open("wb") as file:
                file.truncate(126 << 20)
            subprocess.run(["mkfs.ntfs", "-Q", "-F", "-L", "MONETWIN", str(volume)],
                           check=True, capture_output=True, timeout=30)
            before = p.partition_table(disk)
            p.MIN_WINDOWS_MIB, p.SETUP_MIB = 100, 10
            with patch.object(p, "sector_size", return_value=512), \
                    patch.object(p, "largest_free", return_value=(4096, 137 * 2048)):
                p.preflight_windows_space(str(disk))
                with disk.open("r+b") as out, volume.open("rb") as src:
                    out.seek(2 << 20)
                    shutil.copyfileobj(src, out, length=1 << 20)
                with self.assertRaisesRegex(p.Stop, "unexpected filesystem"):
                    p.preflight_windows_space(str(disk))
            self.assertEqual(p.partition_table(disk), before)
            self.assertFalse((p.STATE / "windows-partitions.json").exists())

    def test_reviewed_tail_appends_to_a_real_gpt_without_changing_existing_data(self):
        with tempfile.TemporaryDirectory(prefix="monet-gpt-review-") as tmp:
            root = Path(tmp)
            p = load("linux/libexec/monet-prepare-windows", "prepare_native_review")
            p.STATE, p.LOG = root / "state", root / "log"
            disk = root / "disk.img"
            with disk.open("wb") as file:
                file.truncate(170 << 30)  # sparse regular file, no loop device
            layout = f"label: gpt\nstart=2048, size=2097152, type={p.EFI_SYSTEM}\nsize=20971520, name=Keep\n"
            subprocess.run(["sfdisk", str(disk)], input=layout, text=True, capture_output=True, check=True, timeout=10)
            before = p.partition_table(disk)
            offset = before["partitions"][1]["start"] * 512 + 4096
            with disk.open("r+b") as file:
                file.seek(offset)
                file.write(b"keep")
            children = [dict(type="part", fstype="vfat" if i == 0 else "btrfs", start=m["start"],
                             size=m["size"] * 512, partuuid=m["uuid"], parttype=m["type"])
                        for i, m in enumerate(before["partitions"])]
            device = dict(path=str(disk), type="disk", ro=False, rm=False, pttype="gpt", ptuuid=before["id"],
                          size=disk.stat().st_size, children=children, mountpoints=["/sysroot"])
            device["log-sec"] = 512
            review = p.inspect_space([device])
            p.save_state("windows-space.json", {"token": review["token"]})
            run = p.run

            def on_file(*args, **kwargs):
                if args[:2] == ("blockdev", "--getsize64"):
                    return str(device["size"])
                self.assertEqual((args[0], args[-1]), ("sfdisk", str(disk)))
                return run(*args, **kwargs)

            # Run the production append and readback. Stop before device discovery or formatting.
            with patch.object(p, "sector_size", return_value=512), patch.object(p, "space_review", return_value=review), \
                    patch.object(p, "run", side_effect=on_file), patch.object(p, "progress"), \
                    patch.object(p, "discover_partitions", side_effect=StopIteration):
                p.preflight_windows_space(str(disk))
                self.assertEqual(p.partition_table(str(disk)), before)
                with self.assertRaises(StopIteration):
                    p.make_partitions(str(disk))
            after = p.partition_table(disk)
            plan = json.loads((p.STATE / "windows-partitions.json").read_text())
            self.assertEqual(p.check_partition_plan(after, plan), [])
            self.assertEqual(after["partitions"][:2], before["partitions"])
            self.assertEqual([x["size"] for x in after["partitions"][2:]], [128 << 21, 10 << 21])
            with disk.open("rb") as file:
                file.seek(offset)
                self.assertEqual(file.read(4), b"keep")

    @unittest.skipUnless(shutil.which("mkfs.ntfs") and shutil.which("mkfs.vfat"), "native NTFS/FAT formatters")
    def test_real_filesystems_are_verified_and_an_interrupted_receipt_does_not_reformat(self):
        with tempfile.TemporaryDirectory(prefix="monet-fs-fixture-") as tmp:
            root = Path(tmp)
            prepare = load("linux/libexec/monet-prepare-windows", "prepare_native_fs")
            prepare.STATE = root / "state"
            for kind, label in (("ntfs", "MONETWIN"), ("vfat", "MONETSETUP")):
                disk = root / (kind + ".img")
                with disk.open("wb") as output:
                    output.truncate(64 * 1024**2)
                # Force is used only by this fixture to create a regular-file NTFS image.
                # Production formatting deliberately omits that mounted-device override.
                args = ["mkfs.ntfs", "-F", "-Q", "-L", label] if kind == "ntfs" else ["mkfs.vfat", "-F", "32", "-n", label]
                subprocess.run([*args, str(disk)], capture_output=True, check=True, timeout=30)
                found = prepare.filesystem(disk)
                self.assertEqual((found["TYPE"], found["LABEL"]), (kind, label))
                wanted = dict(phase="formatting", fstype=kind, fslabel=label)
                with patch.object(prepare, "run", side_effect=AssertionError("must not format on recovery")):
                    prepare.prepare_filesystem({"path": str(disk)}, wanted, {"owned": [wanted]})
                self.assertEqual(wanted["phase"], "formatted")
                self.assertEqual(wanted["fs_uuid"], found["UUID"])

    def test_real_gpt_guids_survive_lost_discovery_and_partial_append(self):
        with tempfile.TemporaryDirectory(prefix="monet-gpt-fixture-") as tmp:
            root = Path(tmp)
            disk = root / "disk.img"
            with disk.open("wb") as file:
                file.truncate(128 * 1024**2)
            subprocess.run(["sfdisk", str(disk)], input="label: gpt\nstart=2048, size=2048, name=Keep\n",
                           text=True, capture_output=True, check=True, timeout=10)
            prepare = load("linux/libexec/monet-prepare-windows", "prepare_native_gpt")
            prepare.STATE, prepare.LOG = root / "state", root / "log"
            prepare.MIN_WINDOWS_MIB, prepare.SETUP_MIB = 16, 8
            prepare.sector_size = lambda disk: 512
            table = prepare.partition_table(disk)
            plan = prepare.new_partition_plan(disk, table)
            prepare.save_partition_plan(plan)
            owned = plan["owned"][0]
            first = f'start={owned["start"]}, size={owned["size"]}, type={owned["type"]}, uuid={owned["uuid"]}, name="{owned["name"]}"\n'
            subprocess.run(["sfdisk", "--append", str(disk)], input=first, text=True, capture_output=True, check=True, timeout=10)
            missing = prepare.check_partition_plan(prepare.partition_table(disk), plan)
            self.assertEqual([p["uuid"] for p in missing], [plan["owned"][1]["uuid"]])
            second = missing[0]
            line = f'start={second["start"]}, size={second["size"]}, type={second["type"]}, uuid={second["uuid"]}, name="{second["name"]}"\n'
            subprocess.run(["sfdisk", "--append", str(disk)], input=line, text=True, capture_output=True, check=True, timeout=10)
            after = prepare.partition_table(disk)
            self.assertEqual(prepare.check_partition_plan(after, plan), [])
            self.assertEqual(prepare.part_identity(after["partitions"][0]), prepare.part_identity(table["partitions"][0]))
            blank = root / "empty-partition"
            blank.write_bytes(bytes(8192))
            self.assertEqual(prepare.filesystem(blank), {})


if __name__ == "__main__":
    unittest.main()
