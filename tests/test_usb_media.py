"""USB setup and reuse. No physical devices or live disk service."""
import copy
import contextlib
import errno
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests.test_installer import load

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/share/monet"))
from monet_runtime import control_jobs, setup_usb, windows_usb


class USBMedia(unittest.TestCase):
    def setUp(self):
        self.q = load("linux/libexec/monet-quick", "usb_quick")
        self.builder = load("linux/libexec/monet-windows-usb", "usb_image")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.q.WINDOWS_USB_WORK = self.work
        self.q.downloads_dir = lambda: self.work
        self.q.ok = Mock(return_value=False)
        active = patch.object(windows_usb, "active", return_value=False)
        self.active = active.start()
        self.addCleanup(active.stop)

    def test_image_remains_separate_from_internal_setup(self):
        q = self.q
        q.windows_setup_running = lambda status: False
        q.ok.side_effect = lambda *cmd: cmd[0] == "systemd-run"
        self.assertTrue(q.windows_usb_action("start"))
        launch = q.ok.call_args.args
        self.assertEqual(launch[-2:], (str(self.work), str(q.windows_usb_image())))
        self.assertNotIn("pkexec", launch)
        self.assertNotIn("prepare-windows", launch)
        q.windows_setup_running = lambda status: True
        self.assertFalse(q.windows_usb_action("start"))
        (self.work / "progress").write_text("55\tpreparing")
        self.active.return_value = True
        self.assertEqual(q.windows_usb_status(), {"state": "working", "percent": 55})
        self.assertFalse(q.windows_usb_action("start"))

    def test_remount_keeps_the_same_image_but_cannot_approve_another_file(self):
        image = self.q.windows_usb_image()
        with patch.object(self.builder, "pack", side_effect=lambda p, m, f: f.write_bytes(b"fixture")):
            self.builder.publish(SimpleNamespace(WORK=self.work), (None, None, "Windows 11 Home"), image)
        receipt = self.work / "ready"
        data = json.loads(receipt.read_text())
        self.assertTrue(data["filesystem"])
        device, tail = data["revision"].split(":", 1)
        other = f"{int(device) + 1}:{tail}"
        legacy = {"edition": data["edition"], "revision": data["revision"]}
        for expected, saved in (
                ("ready", legacy), ("exists", dict(legacy, revision=other)),
                ("ready", dict(data, revision=other)), ("exists", dict(data, filesystem="other")),
                ("exists", dict(data, revision="invalid")), ("exists", None)):
            with self.subTest(saved=saved):
                receipt.write_text(json.dumps(saved))
                self.assertEqual(self.q.windows_usb_status()["state"], expected)
        receipt.write_text(json.dumps(dict(data, revision=other)))
        # A same-size edit and a same-name replacement invalidate the approval.
        image.write_bytes(b"changed")
        self.assertEqual(self.q.windows_usb_status()["state"], "exists")
        replacement = self.work / "replacement"
        replacement.write_bytes(b"fixture")
        replacement.replace(image)
        with patch.object(self.q.subprocess, "Popen") as start:
            self.assertFalse(self.q.windows_usb_action("open"))
            self.assertFalse(self.q.windows_usb_action("start"))
            start.assert_not_called()

    def test_lost_status_cannot_start_a_second_build_or_open_a_writer(self):
        for error in (OSError(), subprocess.TimeoutExpired("systemctl", 3), ValueError()):
            self.active.side_effect = error
            with patch.object(self.q.subprocess, "Popen") as start:
                self.assertEqual(self.q.windows_usb_status()["state"], "unknown")
                self.assertFalse(self.q.windows_usb_action("start"))
                self.assertFalse(self.q.windows_usb_action("open"))
                start.assert_not_called()
        self.q.ok.assert_not_called()

    def test_interrupted_build_can_be_retried_without_repeating_a_completed_one(self):
        (self.work / "progress").write_text("83\tChecking Windows Setup")
        self.assertEqual(self.q.windows_usb_status()["state"], "interrupted")
        self.q.ok.assert_not_called()
        self.q.windows_setup_running = lambda status: False
        self.q.ok.return_value = True
        self.assertTrue(self.q.windows_usb_action("start"))
        self.q.ok.assert_called_once()
        (self.work / "progress").write_text("100\tready")
        self.assertEqual(self.q.windows_usb_status()["state"], "new")

    def test_only_completed_image_opens_writer_without_a_disk_argument(self):
        q = self.q
        output = q.windows_usb_image()
        p = SimpleNamespace(WORK=self.work)
        media = (None, None, "Windows 11 Home")
        with patch.object(self.builder, "pack", side_effect=lambda p, m, f: f.write_bytes(b"fixture")), \
                patch.object(q.subprocess, "Popen") as start:
            self.builder.publish(p, media, output)
            self.assertEqual(q.windows_usb_status()["state"], "ready")
            self.assertTrue(q.windows_usb_action("open"))
            self.assertEqual(start.call_args.args[0], ["gnome-disks", "--restore-disk-image", str(output)])
            output.write_bytes(b"replacement")
            self.assertFalse(q.windows_usb_action("open"))
            self.assertFalse(q.windows_usb_action("start"))
            with self.assertRaises(FileExistsError):
                self.builder.publish(p, media, output)
            self.assertEqual(output.read_bytes(), b"replacement")
            output.unlink()
            output.symlink_to(self.work / "ready")
            self.assertEqual(q.windows_usb_status()["state"], "exists")
            start.assert_called_once()

    def test_failed_build_does_not_publish_partial_file(self):
        q = self.q
        with patch.object(self.builder, "pack", side_effect=OSError()), self.assertRaises(OSError):
            self.builder.publish(None, None, q.windows_usb_image())
        self.assertEqual(list(self.work.iterdir()), [])

    def test_named_fallback_preserves_an_existing_file_and_cleans_up(self):
        image = self.q.windows_usb_image()
        p = SimpleNamespace(WORK=self.work)
        real_open = os.open

        def unsupported(path, flags, *args, **kwargs):
            if flags & os.O_TMPFILE == os.O_TMPFILE:
                raise OSError(errno.EOPNOTSUPP, "no anonymous files")
            return real_open(path, flags, *args, **kwargs)

        with patch.object(os, "open", unsupported), \
                patch.object(self.builder, "pack", side_effect=lambda p, m, f: f.write_bytes(b"fixture")):
            self.builder.publish(p, (None, None, "Windows 11 Home"), image)
            self.assertEqual(self.q.windows_usb_status()["state"], "ready")
            image.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                self.builder.publish(p, (None, None, "Windows 11 Home"), image)
        self.assertEqual(image.read_bytes(), b"keep")
        self.assertFalse(list(self.work.glob(".monet-usb-*")))

    def test_shortfall_identifies_the_right_volume_and_ignores_invalid_values(self):
        progress = self.work / "progress"
        for location in ("monet", "downloads"):
            progress.write_text(f"0\tno-space\t{location}\t210")
            self.assertEqual(self.q.windows_usb_status(), dict(state="no-space", location=location, missingMB=210))
        for fields in ("", "\tinvalid\t11", "\tmonet\t-31", "\tdownloads\t1000000"):
            progress.write_text("0\tno-space" + fields)
            self.assertEqual(self.q.windows_usb_status(), dict(state="no-space"))


class WindowsUSBReadback(unittest.TestCase):
    def test_packed_boot_files_must_match_before_publication(self):
        builder = load("linux/libexec/monet-windows-usb", "usb_readback")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            tree = folder / "media"
            files = ("setup.exe", "EFI/Boot/bootx64.efi", "EFI/Microsoft/Boot/BCD",
                     "boot/boot.sdi", "sources/boot.wim")
            for name in files:
                target = tree / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(name.encode() + b"\x00\xff")
            part = folder / "install.swm"
            part.write_bytes(b"split")
            p = builder.preparer(folder)
            p.run = Mock()  # Directory listings succeed even with damaged file data.
            p.progress = Mock()
            image = folder / "setup.img"
            image.touch()
            copied = {name.lower(): (tree / name).read_bytes() for name in files}
            reads = []

            def readback(cmd, **kwargs):
                name = cmd[-1].removeprefix("::/").lower()
                reads.append(name)
                body = copied[name]
                if name == damaged:
                    body = body[:-1] + b"!"
                process = Mock(stdout=io.BytesIO(body))
                process.wait.return_value = status
                return contextlib.nullcontext(process)

            with patch.object(builder, "SIZE", 2 << 20), patch.object(subprocess, "Popen", readback):
                damaged, status = None, 0
                builder.pack(p, (tree, [part], "fixture"), image)
                self.assertCountEqual(reads, copied)
                for damaged, status in (("boot/boot.sdi", 0), ("sources/boot.wim", 0), (None, 1)):
                    with self.subTest(damaged=damaged, status=status), self.assertRaises(p.Stop):
                        builder.pack(p, (tree, [part], "fixture"), image)


class WindowsUSBBuilder(unittest.TestCase):
    """Run the account worker in an isolated cache with a tiny catalog fixture."""
    data = b"catalog download"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.work = self.home / "cache"
        self.work.mkdir(mode=0o700)
        self.output = self.home / "Downloads" / "windows.img"
        self.builder = load("linux/libexec/monet-windows-usb", "usb_build")
        self.p = p = self.builder.preparer(self.work)
        self.builder.preparer = lambda work: p
        self.addCleanup(os.umask, os.umask(0o077))
        self.enterContext(patch.object(os, "geteuid", return_value=os.getuid() or 1000))
        self.space = self.enterContext(patch.object(self.builder.shutil, "disk_usage",
                                                    return_value=SimpleNamespace(free=28 << 30)))
        p.log = Mock()
        p.region = lambda: ("en-US",)
        p.windows_download_link = lambda ui: ("offline", len(self.data), hashlib.sha256(self.data).hexdigest())
        p.download = Mock(side_effect=lambda url, target, **kw: target.write_bytes(self.data))
        p.wim_images = lambda path: [(2, "WinPE"), (3, "Setup"), (4, "Windows 11 Home")]
        p.pick_edition = lambda images: images[0]
        self.esd = self.work / "windows.esd"

        def command(*args, **kwargs):
            if args[1] == "apply":
                for name in ("setup.exe", "efi/boot/bootx64.efi", "efi/microsoft/boot/bcd", "boot/boot.sdi"):
                    path = args[4] / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"setup")
                (args[4] / "sources").mkdir()
            elif args[1] == "export":
                args[4].write_bytes(b"boot image")
            elif args[1] == "info":
                return "Boot Index: 2\n"
            elif args[1] == "split":
                args[3].write_bytes(b"first")
                args[3].with_name("install2.swm").write_bytes(b"second")
            elif args[1] == "verify":
                self.assertEqual(args[2].name, "boot.wim")
            else:
                self.fail(args)

        def write(p, media, path):
            parts = media[1]
            self.assertEqual([x.read_bytes() for x in parts], [b"first", b"second"])
            self.assertFalse(parts[0].with_name("windows.wim").exists())
            self.assertEqual(self.esd.read_bytes(), self.data)
            path.write_bytes(b"finished")

        p.run = command
        p.export_downloaded_edition = lambda src, idx, dest, name: dest.write_bytes(b"export")
        p.wim_progress = Mock()
        self.builder.pack = Mock(side_effect=write)

    def build(self):
        return self.builder.build(self.work, self.output)

    def test_failed_split_check_keeps_the_download_and_blocks_publication(self):
        self.p.wim_progress.side_effect = self.p.Stop("failed", "damaged second part")
        self.assertEqual(self.build(), 1)
        self.assertFalse(self.output.exists())
        self.builder.pack.assert_not_called()
        self.assertFalse(list(self.work.glob("usb-build-*")))
        self.assertEqual(self.esd.read_bytes(), self.data)

        def check(cmd, report, *, prefix):
            self.assertEqual(cmd[:2], ["wimlib-imagex", "verify"])
            self.assertEqual(cmd[2].name, "install.swm")
            self.assertEqual(cmd[3], f"--ref={cmd[2].parent}/install*.swm")
            self.assertEqual(prefix, "Verifying file data:")
            report(75)
            self.assertEqual(windows_usb.progress(self.work)[0], "90")

        self.p.wim_progress.side_effect = check
        self.assertEqual(self.build(), 0)
        self.p.download.assert_called_once()
        self.assertEqual(self.output.read_bytes(), b"finished")
        self.assertFalse(self.esd.exists())
        self.assertFalse(list(self.work.glob("usb-build-*")))
        self.assertTrue(windows_usb.matches(json.loads((self.work / "ready").read_text()),
                                            windows_usb.identity(self.output)))

    def test_space_preflight_credits_cached_bytes_and_stops_before_downloading(self):
        reserve = 21 << 30
        self.space.return_value = SimpleNamespace(free=reserve - 1_000_000)
        self.assertEqual(self.build(), 1)
        self.assertEqual(windows_usb.progress(self.work), ["0", "no-space", "monet", "2"])
        self.space.side_effect = lambda path: SimpleNamespace(free=28 << 30 if path == self.work else (10 << 30) - 1)
        self.assertEqual(self.build(), 1)
        self.assertEqual(windows_usb.progress(self.work), ["0", "no-space", "downloads", "1"])
        self.esd.write_bytes(self.data)
        self.space.side_effect = None
        self.space.return_value = SimpleNamespace(free=reserve)
        self.assertEqual(self.build(), 0)
        self.p.download.assert_not_called()

    def test_exclusive_retry_only_reclaims_marked_scratch(self):
        scratch = self.work / "usb-build-12345678"
        scratch.mkdir(mode=0o700)
        (scratch / ".monet-usb").write_text(f"{scratch.name}:{scratch.stat().st_ino}")
        (scratch / "media-12345678").mkdir()
        (scratch / "media-12345678/windows.wim").write_bytes(b"leftover")
        other = self.work / "usb-build-99999999"
        other.mkdir(mode=0o700)
        (other / ".monet-usb").write_bytes((scratch / ".monet-usb").read_bytes())
        link = self.work / "usb-build-88888888"
        link.symlink_to(other)
        personal = self.work / "tmp00000000"
        personal.mkdir()
        (personal / "keep").write_bytes(b"mine")
        root = os.open(self.work, os.O_DIRECTORY)
        try:
            fcntl.flock(root, fcntl.LOCK_EX)
            self.assertEqual(self.build(), 1)
            self.assertTrue(scratch.exists())
            self.p.download.assert_not_called()
        finally:
            os.close(root)
        self.assertEqual(self.build(), 0)
        self.assertFalse(scratch.exists())
        self.assertTrue((other / ".monet-usb").exists())
        self.assertTrue(link.is_symlink())
        self.assertEqual((personal / "keep").read_bytes(), b"mine")

    def test_download_links_are_never_written_or_discarded(self):
        personal = self.home / "personal"
        personal.write_bytes(b"keep")
        for entry in ("windows.esd", "windows.etag"):
            path = self.work / entry
            for link in (path.symlink_to, path.hardlink_to):
                link(personal)
                self.assertEqual(self.build(), 1)
                self.p.download.assert_not_called()
                path.unlink()
                self.assertEqual(personal.read_bytes(), b"keep")


class USBReset(unittest.TestCase):
    def setUp(self):
        q = self.q = load("linux/libexec/monet-quick", "usb_disk_fixture")
        self.bus = Mock()
        self.methods = self.bus.get_object.return_value
        self.methods.CanFormat.return_value = (True, "")
        self.drive = {"ConnectionBus": "usb", "Removable": True, "Model": "Test stick"}
        self.whole = {"Device": b"/dev/testusb", "Size": 32 << 30, "Drive": "drive", "IdType": "iso9660"}
        self.objects = {
            "drive": {q.DISK_SERVICE + ".Drive": self.drive},
            "disk": {q.DISK_BLOCK: self.whole, q.DISK_TABLE: {"Type": "gpt", "Partitions": ["iso", "boot"]}},
            "iso": {q.DISK_BLOCK: {"Device": b"/dev/testusb1", "Size": 1 << 30, "IdType": "iso9660"},
                    q.DISK_PARTITION: {"Offset": 32768}, q.DISK_FILESYSTEM: {"MountPoints": []}},
            "boot": {q.DISK_BLOCK: {"Device": b"/dev/testusb2", "Size": 8 << 20, "IdLabel": "MONETEFI"},
                     q.DISK_PARTITION: {"Offset": (1 << 30) + 32768}},
        }
        self.sequence = "10"
        q.disk_sequence = lambda path: self.sequence
        q.disk_in_use = lambda path: False
        q.disk_manager = lambda bus: copy.deepcopy(self.objects)
        self.session = Mock()
        self.dbus = SimpleNamespace(Boolean=bool, UInt64=int, UInt32=int, SystemBus=lambda private: self.bus,
                                    SessionBus=lambda private: self.session, DBusException=RuntimeError)
        self.methods.Format.side_effect = self.empty

    def empty(self, *args, **kwargs):
        self.whole["IdType"] = ""
        self.objects["disk"][self.q.DISK_TABLE] = {"Type": "gpt", "Partitions": []}
        del self.objects["iso"], self.objects["boot"]

    def reset(self, token=None, fmt="exfat"):
        with patch.dict(sys.modules, dbus=self.dbus):
            return self.q.manage_storage_disks(["reset-usb", token or self.disk()["token"], "-", fmt, "1", "-"])

    def disk(self):
        return self.q.disk_layouts(self.objects)[0]

    def test_storage_inspection_is_read_only_and_rechecks_the_partition(self):
        q = self.q
        self.empty()
        volume = {"object": "data", "path": "/dev/example4", "format": "ntfs", "size": 20 << 30,
                  "mounts": [], "busy": False, "name": "Windows", "filesystemUuid": "abc", "container": False}
        disk = dict(system=True, locked=True, token="reviewed", table="gpt", partitions=[volume])
        request = ["inspect", "reviewed", volume["path"].encode().hex(), "-", "0", "-"]
        root = "/run/media/guest/Windows"
        self.methods.Mount.return_value = root
        with patch.dict(sys.modules, dbus=self.dbus), patch.object(q, "read_disk_layouts", return_value=[disk]):
            self.assertFalse(q.manage_storage_disks(["inspect", "stale", *request[2:]])["ok"])
            volume["busy"] = True
            self.assertFalse(q.manage_storage_disks(request)["ok"])
            self.methods.Mount.assert_not_called()
            volume["busy"] = False
            self.assertEqual(q.manage_storage_disks(request), dict(ok=True, root=root))
            self.assertEqual(self.methods.Mount.call_args.args[0], {"options": "ro"})
            volume["mounts"] = [root]
            release = ["release", "reviewed", request[2], root.encode().hex(), "0", "-"]
            with patch.object(q.os, "statvfs", return_value=SimpleNamespace(f_flag=0)):
                self.assertFalse(q.manage_storage_disks(release)["ok"])
            with patch.object(q.os, "statvfs", return_value=SimpleNamespace(f_flag=q.os.ST_RDONLY)):
                self.assertTrue(q.manage_storage_disks(release)["ok"])
            self.methods.Unmount.assert_called_once()
            self.methods.Format.assert_not_called()

    def test_selecting_a_backup_drive_invalidates_an_earlier_erase_review(self):
        q = self.q
        self.objects["iso"][q.DISK_BLOCK]["IdUUID"] = "1234-ABCD"
        self.objects["iso"][q.DISK_PARTITION]["UUID"] = "different-partition-id"
        with tempfile.TemporaryDirectory() as tmp:
            q.BACKUP = Path(tmp) / "backup.json"
            previous = self.disk()
            self.assertFalse(previous["locked"])
            q.save_backup(drive="1234-abcd")
            selected = self.disk()
            self.assertTrue(selected["backup"])
            self.assertTrue(selected["locked"])
            self.assertNotEqual(selected["token"], previous["token"])
            self.assertFalse(self.reset(token=previous["token"])["ok"])
            self.assertFalse(self.reset(token=selected["token"])["ok"])
            self.methods.Format.assert_not_called()
            self.assertTrue(q.choose_backup_drive("none"))
            self.assertFalse(self.disk()["locked"])

    def test_mounted_installer_becomes_one_full_exfat_volume(self):
        q = self.q
        user = pwd.getpwuid(os.getuid()).pw_name
        mounts = self.objects["iso"][q.DISK_FILESYSTEM]["MountPoints"]
        mounts.append(os.fsencode(f"/run/media/{user}/Monet"))
        self.methods.Unmount.side_effect = lambda *a, **kw: mounts.clear()

        def create(start, size, kind, name, options, fmt, flags, **kw):
            self.assertEqual((start, size, kind, fmt), (1 << 20, (32 << 30) - (2 << 20), q.USB_DATA_TYPE, "exfat"))
            self.objects["disk"][q.DISK_TABLE]["Partitions"] = ["data"]
            self.objects["data"] = {q.DISK_BLOCK: {"Device": b"/dev/testusb1", "Size": size, "IdType": fmt, "IdLabel": "USB"},
                                    q.DISK_PARTITION: {"Offset": start}}

        self.methods.CreatePartitionAndFormat.side_effect = create
        self.assertTrue(self.disk()["installer"])
        self.assertTrue(self.reset()["ok"])
        self.methods.Unmount.assert_called_once()
        self.methods.Format.assert_called_once()
        self.methods.CreatePartitionAndFormat.assert_called_once()
        self.assertFalse(self.disk()["installer"])

    def test_setup_format_requires_space_and_assigns_live_label(self):
        self.whole["Size"] = 1 << 30
        self.assertFalse(self.reset(fmt="vfat")["ok"])
        self.methods.Format.assert_not_called()
        self.whole["Size"] = 16 << 30
        self.assertFalse(self.reset(fmt="ext4")["ok"])
        self.methods.Format.assert_not_called()
        with patch.object(self.q.time, "sleep"):
            self.assertFalse(self.reset(fmt="vfat")["ok"])  # no new partition appeared
        args = self.methods.CreatePartitionAndFormat.call_args.args
        self.assertEqual((args[2], args[5], args[6]["label"]), (self.q.USB_DATA_TYPE, "vfat", "MONETLIVE"))

    def test_wait_for_partition_then_fat_label_and_mount_interface_without_reformatting(self):
        q = self.q
        def create(start, size, *args, **kwargs):
            self.objects["disk"][q.DISK_TABLE]["Partitions"] = ["data"]
            pending = {q.DISK_BLOCK: {"Device": b"/dev/testusb1", "Size": size, "IdType": "vfat"},
                       q.DISK_PARTITION: {"Offset": start, "Name": "MONETLIVE"}}
            steps = [
                lambda: self.objects.update(data=pending),
                lambda: pending[q.DISK_BLOCK].update(IdLabel="MONETLIVE"),
                lambda: pending[q.DISK_BLOCK].update(IdVersion="FAT32"),
                lambda: pending.update({q.DISK_FILESYSTEM: {"MountPoints": []}}),
            ]
            def inventory(bus):
                snapshot = copy.deepcopy(self.objects)
                if steps:
                    steps.pop(0)()
                return snapshot
            q.disk_manager = inventory
        self.methods.CreatePartitionAndFormat.side_effect = create
        with patch.object(q.time, "sleep") as pause:
            self.assertTrue(self.reset(fmt="vfat")["ok"])
        self.assertEqual(pause.call_count, 4)
        self.assertTrue(self.disk()["setupReady"])
        self.methods.Format.assert_called_once()
        self.methods.CreatePartitionAndFormat.assert_called_once()

    def test_missing_partition_followed_by_a_device_swap_stops_immediately(self):
        def create(*args, **kwargs):
            self.objects["disk"][self.q.DISK_TABLE]["Partitions"] = ["pending"]
        def swap(_):
            self.sequence = "11"
            self.objects["disk"][self.q.DISK_TABLE]["Partitions"] = []
        self.methods.CreatePartitionAndFormat.side_effect = create
        with patch.object(self.q.time, "sleep", side_effect=swap) as pause:
            self.assertFalse(self.reset(fmt="vfat")["ok"])
        pause.assert_called_once()
        self.methods.Format.assert_called_once()
        self.methods.CreatePartitionAndFormat.assert_called_once()
        self.methods.Mount.assert_not_called()

    def test_reset_refuses_system_internal_readonly_busy_or_replaced_devices(self):
        for obj, key, value in ((self.drive, "ConnectionBus", "nvme"), (self.drive, "Removable", False),
                                (self.whole, "ReadOnly", True), (self.whole, "HintSystem", True),
                                (self.objects["iso"][self.q.DISK_FILESYSTEM], "MountPoints", [b"/boot"]),
                                (self.objects["iso"][self.q.DISK_FILESYSTEM], "MountPoints", [b"/srv/data"])):
            with self.subTest(key=key), patch.dict(obj, {key: value}):
                self.assertFalse(self.reset()["ok"])
        token = self.disk()["token"]
        self.sequence = "11"
        self.assertFalse(self.reset(token)["ok"])
        self.methods.CanFormat.return_value = (False, "mkfs.exfat")
        self.assertFalse(self.reset()["ok"])
        self.q.disk_in_use = lambda path: path.endswith("2")
        self.assertFalse(self.reset()["ok"])
        self.methods.Unmount.assert_not_called()
        self.methods.Format.assert_not_called()

    def test_swap_during_format_cannot_partition_a_different_stick(self):
        def replace(*a, **kw):
            self.empty()
            self.sequence = "11"

        self.methods.Format.side_effect = replace
        self.assertFalse(self.reset()["ok"])
        self.methods.Format.assert_called_once()
        self.methods.CreatePartitionAndFormat.assert_not_called()

    def test_setup_fails_before_format_on_bad_source_or_swap_during_download(self):
        q = self.q
        q.installed_build = lambda: {"version": "0.9.9-5", "beta": 3}
        q.read_text = lambda path: "512"
        @contextlib.contextmanager
        def prepare(*args):
            self.sequence = "11"
            yield None
        with patch.dict(sys.modules, dbus=self.dbus):
            token = self.disk()["token"]
            with patch.object(setup_usb, "prepare", side_effect=setup_usb.Problem("bad download")):
                with self.assertRaisesRegex(setup_usb.Problem, "bad download"):
                    q.make_setup_usb(self.bus, "make", token, Mock())
            self.methods.Inhibit.assert_not_called()
            with patch.object(setup_usb, "prepare", prepare):
                with self.assertRaisesRegex(setup_usb.Problem, "changed"):
                    q.make_setup_usb(self.bus, "make", token, Mock())
        self.methods.Format.assert_not_called()
        self.methods.Unmount.assert_not_called()
        self.methods.Mount.assert_not_called()

    def test_repair_retries_incomplete_inventory_without_repeating_the_operation(self):
        q = self.q
        volume, _ = self.pending_setup_volume()
        volume[q.DISK_BLOCK]["IdVersion"] = "FAT32"
        volume[q.DISK_FILESYSTEM] = {"MountPoints": []}
        incomplete = dict(self.objects, boot={})
        token = self.disk()["token"]
        with patch.dict(sys.modules, dbus=self.dbus), patch.object(q.time, "sleep") as pause, \
                patch.object(q, "disk_manager", side_effect=[self.objects, incomplete, incomplete, self.objects]), \
                patch.object(setup_usb, "prepare", return_value=contextlib.nullcontext("payload")) as prepare, \
                patch.object(setup_usb, "transfer", return_value="verified") as transfer:
            self.assertEqual(q.make_setup_usb(self.bus, "repair", token, Mock())["message"], "verified")
        self.assertEqual(pause.call_count, 2)
        prepare.assert_called_once()
        transfer.assert_called_once()
        self.methods.Format.assert_not_called()
        self.methods.CreatePartitionAndFormat.assert_not_called()

    def test_missing_drive_is_final_and_incomplete_inventory_has_a_limit(self):
        q = self.q
        token = self.disk()["token"]
        incomplete = dict(self.objects, boot={})
        with patch.dict(sys.modules, dbus=self.dbus), patch.object(q.time, "sleep") as pause, \
                patch.object(q, "disk_manager", side_effect=[incomplete, {}, self.objects]) as inventory:
            self.assertFalse(self.reset(token)["ok"])
            self.assertEqual(inventory.call_count, 2)
            pause.assert_called_once()
        with patch.object(q.time, "sleep") as pause, patch.object(q, "disk_manager", return_value=incomplete) as inventory:
            self.assertFalse(self.reset(token)["ok"])
            self.assertEqual(inventory.call_count, 3)
            self.assertEqual(pause.call_count, 2)
        self.methods.Unmount.assert_not_called()
        self.methods.Format.assert_not_called()

    def test_new_fat_volume_on_same_partition_invalidates_both_repair_and_erase(self):
        q = self.q
        volume, _ = self.pending_setup_volume()
        volume[q.DISK_PARTITION]["UUID"] = "same-partition"
        volume[q.DISK_BLOCK].update(IdVersion="FAT32", IdUUID="AA11-BB22")
        volume[q.DISK_FILESYSTEM] = {"MountPoints": []}
        token = self.disk()["token"]
        volume[q.DISK_BLOCK]["IdUUID"] = "CC33-DD44"
        self.assertNotEqual(token, self.disk()["token"])
        self.assertFalse(self.reset(token)["ok"])
        with patch.dict(sys.modules, dbus=self.dbus), patch.object(setup_usb, "prepare") as prepare:
            with self.assertRaisesRegex(setup_usb.Problem, "changed"):
                q.make_setup_usb(self.bus, "repair", token, Mock())
            prepare.assert_not_called()
        self.methods.Mount.assert_not_called()
        self.methods.Format.assert_not_called()

    def test_setup_refuses_a_second_filesystem_between_format_and_first_mount(self):
        q = self.q
        q.installed_build = lambda: {"version": "0.9.9-5", "beta": 6}
        q.read_text = lambda path: "512"
        def create(start, size, *args, **kwargs):
            self.objects["disk"][q.DISK_TABLE]["Partitions"] = ["data"]
            block = {"Device": b"/dev/testusb1", "Size": size, "IdType": "vfat", "IdVersion": "FAT32",
                     "IdLabel": "MONETLIVE", "IdUUID": "1111-2222"}
            self.objects["data"] = {q.DISK_BLOCK: block, q.DISK_PARTITION: {"Offset": start, "UUID": "same"},
                                    q.DISK_FILESYSTEM: {"MountPoints": []}}
            def inventory(bus):
                snapshot = copy.deepcopy(self.objects)
                block["IdUUID"] = "3333-4444"
                return snapshot
            q.disk_manager = inventory
        self.methods.CreatePartitionAndFormat.side_effect = create
        with patch.dict(sys.modules, dbus=self.dbus), \
                patch.object(setup_usb, "prepare", return_value=contextlib.nullcontext((None, {}, "test"))):
            with self.assertRaisesRegex(setup_usb.Problem, "changed"):
                q.make_setup_usb(self.bus, "make", self.disk()["token"], Mock())
        self.methods.Format.assert_called_once()
        self.methods.CreatePartitionAndFormat.assert_called_once()
        self.methods.Mount.assert_not_called()

    def test_worker_guards_write_without_holding_display_and_releases_on_error(self):
        q = self.q
        volume, _ = self.pending_setup_volume()
        volume[q.DISK_BLOCK]["IdVersion"] = "FAT32"
        volume[q.DISK_FILESYSTEM] = {"MountPoints": []}
        token = self.disk()["token"]
        session = self.session
        with patch.dict(sys.modules, dbus=self.dbus):
            for fail in (True, False):
                session.reset_mock()
                self.methods.reset_mock()
                with tempfile.TemporaryFile() as lease:
                    fd = os.dup(lease.fileno())
                    self.methods.Inhibit.return_value.take.return_value = fd
                    def transfer(*args):
                        os.fstat(fd)
                        session.get_object.assert_not_called()
                        self.assertEqual(self.methods.Inhibit.call_args.args[0], 'sleep:shutdown')
                        if fail:
                            raise setup_usb.Problem('readback failed')
                        return 'verified'
                    with patch.object(setup_usb, 'prepare', return_value=contextlib.nullcontext('payload')), \
                            patch.object(setup_usb, 'transfer', side_effect=transfer):
                        if fail:
                            with self.assertRaisesRegex(setup_usb.Problem, 'readback failed'):
                                q.make_setup_usb(self.bus, 'repair', token, Mock())
                        else:
                            self.assertEqual(q.make_setup_usb(self.bus, 'repair', token, Mock())['message'], 'verified')
                    with self.assertRaises(OSError):
                        os.fstat(fd)

    def test_desktop_guard_survives_unavailable_login_service(self):
        self.methods.Inhibit.side_effect = RuntimeError('missing login manager')
        with patch.dict(sys.modules, dbus=self.dbus):
            with self.q.usb_write_guard(self.bus):
                self.assertEqual(self.session.get_object.return_value.AddInhibition.call_args.args[0], 1)
            self.session.close.assert_called_once_with()

    def pending_setup_volume(self):
        q = self.q
        self.whole["IdType"] = ""
        self.objects["disk"][q.DISK_TABLE]["Partitions"] = ["boot"]
        volume = self.objects["boot"]
        volume[q.DISK_BLOCK].update(IdType="vfat", IdLabel="MONETLIVE", Size=31 << 30)
        q.installed_build = lambda: {"version": "0.9.9-5", "beta": 3}
        q.read_text = lambda path: "512"
        self.assertTrue(self.disk()["setupUsb"])
        self.assertFalse(self.disk()["setupReady"])
        return volume, self.disk()["token"]

    def test_progress_disk_full_does_not_abort_copy_or_publish_unconfirmed_success(self):
        q = self.q
        save = control_jobs.atomic_json
        for failure, expected in (("initial", "failed"), ("progress", "done"),
                                  ("final", "interrupted"), ("usb", "failed")):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as work, \
                    patch.dict(os.environ, XDG_STATE_HOME=work), patch.dict(sys.modules, dbus=self.dbus):
                jobs = control_jobs.Jobs("setup-usb")
                jobs.update(state="starting")
                copied = Mock()

                def persist(path, data):
                    if ((failure == "initial" and data["state"] == "running")
                            or (failure == "progress" and data["message"] == "Writing")
                            or (failure == "final" and data["state"] in ("done", "failed"))):
                        raise OSError(errno.ENOSPC, "Disk full")
                    save(path, data)

                def prepare(bus, action, token, report, *, selected):
                    selected(self.disk())
                    report("Writing")
                    self.assertEqual(jobs.status()["state"], "running")
                    copied()
                    if failure == "usb":
                        raise OSError(errno.ENOSPC, "Stick full")
                    return dict(message="Verified", sequence=self.sequence)

                with patch.object(control_jobs, "atomic_json", persist), \
                        patch.object(q, "make_setup_usb", prepare), jobs.lock() as lock:
                    result = q.setup_usb_worker("repair", "test", os.dup(lock.fileno()))
                self.assertEqual(result, int(expected != "done"))
                self.assertEqual(copied.call_count, int(failure != "initial"))
                status = jobs.status()
                self.assertEqual(status["state"], expected)
                self.assertEqual(status["sequence"], self.sequence)
                self.assertEqual(status["message"] == "Verified", expected == "done")

    def test_finished_job_is_only_restored_for_the_same_unchanged_unmounted_stick(self):
        q = self.q
        volume, _ = self.pending_setup_volume()
        volume[q.DISK_BLOCK]["IdVersion"] = "FAT32"
        volume[q.DISK_FILESYSTEM] = {"MountPoints": [b"/run/media/test/MONETLIVE"]}
        q.current_boot_id = lambda: "boot"
        counters = [0] * 17
        q.read_text = lambda path: "512" if path.name == "logical_block_size" else " ".join(map(str, counters))
        def verify(*args):
            volume[q.DISK_FILESYSTEM]["MountPoints"] = []
            counters[6] += 50
            return "Verified"
        with patch.dict(sys.modules, dbus=self.dbus), \
                patch.object(setup_usb, "prepare", return_value=contextlib.nullcontext("payload")), \
                patch.object(setup_usb, "transfer", side_effect=verify):
            verified = q.make_setup_usb(self.bus, "repair", self.disk()["token"], Mock())
        job = dict(state="done", boot="boot", **verified)
        def status(**changes):
            return q.setup_usb_inventory_status(dict(job, **changes), [self.disk()])
        counters[2] += 80  # A passive read is harmless.
        self.assertEqual(status()["message"], "Verified")
        self.assertNotIn("receipt", status())
        self.assertNotEqual(job["receipt"], self.disk()["token"])
        self.assertEqual(status(boot="before")["state"], "idle")
        self.assertEqual(status(sequence="11")["state"], "idle")
        self.assertEqual(status(receipt="")["state"], "idle")
        self.assertEqual(q.setup_usb_inventory_status(job, [])["state"], "idle")
        with patch.dict(volume[q.DISK_PARTITION], UUID="different"):
            self.assertEqual(status()["state"], "idle")
        with patch.dict(volume[q.DISK_FILESYSTEM], MountPoints=[b"/run/media/test/MONETLIVE"]):
            self.assertEqual(status()["state"], "idle")
        for field in (4, 6, 11, 13):
            counters[field] += 1
            self.assertEqual(status()["state"], "idle")
            counters[field] -= 1
        q.read_text = lambda path: ""
        self.assertEqual(status()["state"], "idle")
        self.assertEqual(status(state="failed", message="Unplugged")["message"], "Unplugged")
        self.assertEqual(status(state="interrupted", sequence="11")["state"], "idle")

    def test_repair_waits_for_fat32_and_mount_interface_even_if_discovery_finishes_before_click(self):
        q = self.q
        volume, token = self.pending_setup_volume()
        def finish(_):
            if "boot" not in self.objects:
                self.objects["boot"] = volume
                volume[q.DISK_BLOCK]["IdVersion"] = "FAT32"
            elif "IdVersion" not in volume[q.DISK_BLOCK]:
                del self.objects["boot"]
            else:
                volume[q.DISK_FILESYSTEM] = {"MountPoints": []}
        with patch.dict(sys.modules, dbus=self.dbus), patch.object(q.time, "sleep", side_effect=finish) as wait, \
                patch.object(setup_usb, "prepare", return_value=contextlib.nullcontext("payload")) as prepare, \
                patch.object(setup_usb, "transfer", return_value="verified") as transfer:
            for attempt in (1, 2):
                result = q.make_setup_usb(self.bus, "repair", token, Mock())
                self.assertEqual(result["message"], "verified")
                self.assertEqual(wait.call_count, 3)
                self.assertEqual(prepare.call_count, attempt)
                self.assertEqual(transfer.call_count, attempt)
                self.assertTrue(transfer.call_args.args[0]["setupReady"])
            with self.assertRaises(setup_usb.Problem):
                q.make_setup_usb(self.bus, "make", token, Mock())
            self.assertEqual(prepare.call_count, 2)
        self.methods.Format.assert_not_called()
        self.methods.CreatePartitionAndFormat.assert_not_called()

    def test_pending_repair_stops_on_replacement_or_layout_change_and_times_out_before_download(self):
        q = self.q
        pending, token = self.pending_setup_volume()
        for change in ("sequence", "mount", "partition", "FAT16", "timeout"):
            volume = copy.deepcopy(pending)
            def change_volume(_):
                if change == "timeout":
                    return
                if change == "sequence":
                    self.sequence = "11"
                if change == "partition":
                    volume[q.DISK_PARTITION]["UUID"] = "other"
                volume[q.DISK_BLOCK]["IdVersion"] = "FAT16" if change == "FAT16" else "FAT32"
                volume[q.DISK_FILESYSTEM] = {"MountPoints": [b"/media/other"] if change == "mount" else []}
            with self.subTest(change=change), patch.dict(sys.modules, dbus=self.dbus), \
                    patch.dict(self.objects, boot=volume), patch.object(self, "sequence", "10"), \
                    patch.object(q.time, "sleep", side_effect=change_volume) as wait, \
                    patch.object(setup_usb, "prepare") as prepare, patch.object(setup_usb, "transfer") as transfer:
                with self.assertRaises(setup_usb.Problem):
                    q.make_setup_usb(self.bus, "repair", token, Mock())
                self.assertEqual(wait.call_count, 50 if change == "timeout" else 1)
                prepare.assert_not_called()
                transfer.assert_not_called()
                self.methods.Format.assert_not_called()

    def test_only_a_single_live_fat_volume_can_be_repaired_and_never_formatted(self):
        q = self.q
        self.whole["IdType"] = ""
        self.objects["disk"][q.DISK_TABLE]["Partitions"] = ["boot"]
        volume = self.objects["boot"]
        volume[q.DISK_PARTITION]["Name"] = "MONETLIVE"
        volume[q.DISK_BLOCK].update(IdType="vfat", IdVersion="FAT32", IdLabel="", Size=31 << 30)
        self.assertFalse(self.disk()["setupUsb"])  # GPT name alone
        volume[q.DISK_BLOCK]["IdLabel"] = "MONETLIVE"
        volume[q.DISK_FILESYSTEM] = {"MountPoints": []}
        self.assertTrue(self.disk()["setupUsb"])
        q.installed_build = lambda: {"version": "0.9.9-5", "beta": 3}
        q.read_text = lambda path: "512"
        with patch.dict(sys.modules, dbus=self.dbus), \
                patch.object(setup_usb, "prepare", return_value=contextlib.nullcontext("payload")), \
                patch.object(setup_usb, "transfer", return_value="verified") as transfer:
            self.assertEqual(q.make_setup_usb(self.bus, "repair", self.disk()["token"], Mock()),
                             {"message": "verified", "sequence": self.sequence})
            self.assertTrue(transfer.call_args.args[5])
            self.objects["disk"][q.DISK_TABLE]["Partitions"].append("iso")
            self.assertFalse(self.disk()["setupUsb"])
            with self.assertRaises(setup_usb.Problem):
                q.make_setup_usb(self.bus, "repair", self.disk()["token"], Mock())
        transfer.assert_called_once()
        self.methods.Format.assert_not_called()
        self.methods.CreatePartitionAndFormat.assert_not_called()
