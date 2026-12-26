"""USB setup and reuse. No physical devices or live disk service."""
import copy
import os
from pathlib import Path
import pwd
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests.test_installer import load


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
        q.ok.side_effect = lambda *cmd: cmd[0] == "systemctl"
        self.assertEqual(q.windows_usb_status(), {"state": "working", "percent": 55})
        self.assertFalse(q.windows_usb_action("start"))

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
        self.dbus = SimpleNamespace(Boolean=bool, UInt64=int, SystemBus=lambda private: self.bus, DBusException=RuntimeError)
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
        self.assertFalse(self.reset(fmt="vfat")["ok"])  # no new partition appeared
        args = self.methods.CreatePartitionAndFormat.call_args.args
        self.assertEqual((args[2], args[5], args[6]["label"]), (self.q.USB_DATA_TYPE, "vfat", "MONETLIVE"))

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
