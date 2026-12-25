"""Simulate firmware, a default deployment and separate boots. Never write hardware."""
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from linux.share.monet import monet_runtime
from linux.share.monet.monet_runtime import secure_boot as fw
from tests.test_look import quick_helper


def setting(name, locked=False, **fields):
    return dict(BiosSettingId=name, BiosSettingReadOnly=locked, BiosSettingType=1,
                BiosSettingPossibleValues=["Disable", "Enable"]) | fields


class Firmware(unittest.TestCase):
    def test_selects_one_setting_using_exact_ids(self):
        boot = setting(fw.LENOVO_BOOT)
        ca = setting(fw.LENOVO_CA)
        self.assertEqual(fw.setting_choice([setting(fw.LENOVO_BOOT, True), ca], False),
                         ("certificate", fw.LENOVO_CA, "Enable"))
        self.assertEqual(fw.setting_choice([boot, ca], True), ("enable", fw.LENOVO_BOOT, "Enable"))
        dell = setting(fw.DELL_BOOT, BiosSettingPossibleValues=["Enabled", "Disabled"])
        self.assertEqual(fw.setting_choice([dell], True), ("enable", fw.DELL_BOOT, "Enabled"))
        for records, trust in [([boot], False), ([ca], False), ([dell], False), ([boot], None),
                               ([boot, ca], None), ([boot, boot], True), ([dell, boot], True),
                               ([setting(fw.LENOVO_BOOT, True), ca], True),
                               ([boot, setting(fw.LENOVO_CA, True)], False),
                               ([setting("vendor.SecureBoot")], True), ([None], True)]:
            self.assertIsNone(fw.setting_choice(records, trust))
        for bad in [dict(BiosSettingType=0), dict(BiosSettingPossibleValues=["Enable", "Reset"]),
                    dict(BiosSettingCurrentValue="Enable"), dict(BiosSettingReadOnly=None)]:
            self.assertIsNone(fw.setting_choice([boot | bad], True))

    def test_passive_reads_are_unprivileged_and_handle_old_services(self):
        with patch.object(fw.subprocess, "run") as call:
            for data in (b"{}", b"null", b"malformed", b'{"Error":{},"BiosSettings":[{}]}'):
                call.return_value.stdout = data
                self.assertEqual(fw.firmware_settings(), [])
            call.return_value.stdout = json.dumps({"BiosSettings": [setting(fw.LENOVO_BOOT)]})
            self.assertEqual(fw.firmware_settings(), [setting(fw.LENOVO_BOOT)])
            for request in call.call_args_list:
                self.assertIn("--no-authenticate", request.args[0])
                self.assertIn("get-bios-settings", request.args[0])
                self.assertNotIn("set-bios-setting", request.args[0])
            call.side_effect = subprocess.TimeoutExpired([], 1)
            self.assertEqual(fw.firmware_settings(), [])

    def test_no_changes_during_pending_boot_or_bios_management(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            attrs = root / "thinklmi/attributes"
            auth = root / "thinklmi/authentication/Admin"
            for d in (attrs, auth):
                d.mkdir(parents=True)
            for waiting, mode, admin, expected in (("0", "single", "0", False), ("0", "bulk", "0", None),
                                                   ("0", "single", "1", None), ("1", "single", "0", True),
                                                   ("?", "single", "0", None)):
                (attrs / "pending_reboot").write_text(waiting)
                (attrs / "save_settings").write_text(mode)
                (auth / "is_enabled").write_text(admin)
                self.assertIs(fw.pending(fw.LENOVO_CA, root), expected)
            self.assertIsNone(fw.pending(fw.DELL_BOOT, root))

    def test_preview_reads_only_an_active_default_short_form_shim(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            current = root / "BootCurrent-guid"
            order = root / "BootOrder-guid"
            entry = root / "Boot00AF-guid"
            current.write_bytes(struct.pack("<IH", 6, 0xAF))
            order.write_bytes(struct.pack("<IHH", 7, 0xAF, 1))
            hd = struct.pack("<BBHIQQ16sBB", 4, 1, 42, 1, 2048, 524288, bytes(range(16)), 2, 2)
            file = ("\\EFI\\fedora\\shimx64.efi\0").encode("utf-16-le")
            path = hd + struct.pack("<BBH", 4, 4, 4 + len(file)) + file + b"\x7f\xff\x04\x00"

            def option(flags=1, name="Monet", nodes=path):
                return struct.pack("<IIH", 7, flags, len(nodes)) + (name + "\0").encode("utf-16-le") + nodes

            entry.write_bytes(option())
            self.assertTrue(fw.preview_shim(root, "guid"))
            for wrong in (b"", option(0), option(1, "other\0Monet"), option(nodes=path[1:]),
                          option().replace(b"s\0h\0i\0m", b"g\0r\0u\0b"),
                          option()[:-1], option() + b"extra", option(nodes=hd + path)):
                entry.write_bytes(wrong)
                self.assertFalse(fw.preview_shim(root, "guid"))
            entry.write_bytes(option())
            for wrong in (b"", struct.pack("<IHH", 7, 1, 0xAF), struct.pack("<IHB", 7, 0xAF, 1)):
                order.write_bytes(wrong)
                self.assertFalse(fw.preview_shim(root, "guid"))
            order.write_bytes(struct.pack("<IH", 7, 0xAF))
            current.unlink()
            self.assertFalse(fw.preview_shim(root, "guid"))

    def test_require_the_default_active_shim_and_a_verified_kernel(self):
        entries = "BootCurrent: 0001\nBootOrder: 0001,0000\nBoot0001* Monet\tHD(1,GPT,id)/\\EFI\\fedora\\shimx64.efi\n"
        self.assertTrue(fw.boots_shim(entries))
        for wrong in ("", "BootNext: 0001\n" + entries, entries.replace("shimx64", "grubx64"),
                      entries.replace("0001,0000", "0000,0001"), entries.replace(".efi", ".efi1234")):
            self.assertFalse(fw.boots_shim(wrong))
        with tempfile.TemporaryDirectory() as folder, patch.object(fw.subprocess, "run") as run:
            root = Path(folder)
            (root / "PK-guid").write_bytes(b"test key")
            mode = root / "SetupMode-guid"
            mode.write_bytes(bytes(5))
            kernel = root / "deployment" / ("vmlinuz-" + os.uname().release)
            kernel.parent.mkdir()
            kernel.touch()
            run.return_value.stdout = entries
            args = root, "guid", root / "PK-guid", root
            initramfs = kernel.with_name("initramfs-" + os.uname().release + ".img")
            self.assertFalse(fw.boot_chain(*args))
            kernel.with_name("initramfs-other.img").write_bytes(b"old")
            self.assertFalse(fw.boot_chain(*args))
            initramfs.touch()
            self.assertFalse(fw.boot_chain(*args))
            initramfs.unlink()
            initramfs.mkdir()
            self.assertFalse(fw.boot_chain(*args))
            initramfs.rmdir()
            initramfs.write_bytes(b"image")
            self.assertTrue(fw.boot_chain(*args))
            self.assertEqual(run.call_args.args[0], ["/usr/bin/sbverify", "--cert", "/dev/stdin", str(kernel)])
            self.assertTrue(run.call_args.kwargs["check"])
            with patch.object(fw, "preview_shim", return_value=True) as preview:
                run.reset_mock()
                self.assertTrue(fw.boot_chain(*args, preview=True))
                preview.assert_called_once_with(root, "guid")
                self.assertEqual([call.args[0][0] for call in run.call_args_list], ["/usr/bin/sbverify"])
                run.return_value.stdout = entries.replace("shimx64", "grubx64")
                self.assertFalse(fw.boot_chain(*args))  # Applying must check the full boot listing.
                self.assertEqual(run.call_args.args[0], ["/usr/bin/efibootmgr"])
                preview.return_value = False
                self.assertFalse(fw.boot_chain(*args, preview=True))
                self.assertEqual(run.call_args.args[0], ["/usr/bin/efibootmgr"])
            run.side_effect = [subprocess.CompletedProcess([], 0, stdout=entries), subprocess.CalledProcessError(1, [])]
            self.assertFalse(fw.boot_chain(*args))
            run.reset_mock()
            for name in ("MokSBStateRT-id", "MokDel-id", "BootNext-guid"):
                (root / name).touch()
                self.assertFalse(fw.boot_chain(*args))
                (root / name).unlink()
            mode.write_bytes(bytes(4) + b"\x01")
            self.assertFalse(fw.boot_chain(*args))
            run.assert_not_called()

    def test_write_only_whitelisted_enable_values_and_never_request_reboot(self):
        with patch.object(fw, "pending", return_value=False) as pending, patch.object(fw.subprocess, "run") as call:
            for choice in [("enable", fw.LENOVO_BOOT, "Disable"), ("certificate", fw.LENOVO_BOOT, "Enable"),
                           ("enable", fw.LENOVO_CA, "Enable"), ("enable", "other", "Enabled")]:
                self.assertFalse(fw.apply(choice))
            choice = "certificate", fw.LENOVO_CA, "Enable"
            pending.return_value = True
            self.assertFalse(fw.apply(choice))
            call.assert_not_called()
            pending.return_value = False
            self.assertTrue(fw.apply(choice))
            self.assertEqual(call.call_args.args[0], ["/usr/bin/fwupdmgr", "--json", "--no-reboot-check",
                                                      "set-bios-setting", fw.LENOVO_CA, "Enable"])
            self.assertTrue(call.call_args.kwargs["check"])
            call.side_effect = subprocess.CalledProcessError(1, [])
            self.assertFalse(fw.apply(choice))


class Review(unittest.TestCase):
    def setUp(self):
        self.q = quick_helper()
        self.q.DATADIR = str(Path(__file__).resolve().parents[1] / "linux/share")
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.q.RUNTIME = Path(self.folder.name)
        self.q.BOOT_RECEIPT = self.q.RUNTIME / "state/secure-boot-request.json"
        self.q.BOOT_ID_PATH = self.q.RUNTIME / "boot-id"
        self.boot = "12345678-9abc-4def-a123-456789abcde0"
        self.next_boot = self.boot[:-1] + "1"
        self.q.BOOT_ID_PATH.write_text(self.boot)
        self.update_status = self.q.update_waiting
        self.enterContext(patch.dict(os.environ, XDG_RUNTIME_DIR=self.folder.name))
        for name, value in (("encrypted", True), ("encryption_setup", "complete"), ("secure_boot", "off"),
                            ("key_trusted", True), ("update_waiting", False),
                            ("thinkpad_boot", {"thinkPad": True, "thirdPartyCA": False})):
            self.enterContext(patch.object(self.q, name, return_value=value))
        # Patch the exact module loaded by the account preview and installed helper.
        self.enterContext(patch.dict("sys.modules", {"monet_runtime": monet_runtime}))
        self.enterContext(patch.object(fw, "ATTRIBUTES", self.q.RUNTIME / "firmware-attributes"))
        self.settings = self.enterContext(patch.object(fw, "firmware_settings", return_value=[
            setting(fw.LENOVO_BOOT, True), setting(fw.LENOVO_CA)]))
        self.pending = self.enterContext(patch.object(fw, "pending", return_value=False))
        self.chain = self.enterContext(patch.object(fw, "boot_chain", return_value=True))
        self.apply = self.enterContext(patch.object(fw, "apply", return_value=True))

    def test_changed_default_blocks_approval_even_if_inactive_boot_flag_is_omitted(self):
        q = self.q
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "certificate")
        # A finalized deployment became the default after the review opened.
        status = json.dumps({"deployments": [{"staged": False}, {"booted": True}]})
        with patch.object(q, "update_waiting", self.update_status), patch.object(q, "run", return_value=status):
            self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
            self.assertEqual(q.boot_review()[0]["secureBootStage"], "update")
        self.apply.assert_not_called()
        self.assertFalse(q.BOOT_RECEIPT.exists())

    def test_one_step_per_boot_recheck_and_separate_firmware_confirmation(self):
        q = self.q
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "certificate")
        self.assertIs(self.chain.call_args.kwargs["preview"], True)
        self.apply.assert_not_called()
        self.assertFalse(q.apply_secure_boot("enable", "recovery-confirmed")["ok"])
        self.assertFalse(q.apply_secure_boot("certificate", "unencrypted")["ok"])
        self.apply.assert_not_called()
        self.assertTrue(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.assertIs(self.chain.call_args.kwargs["preview"], False)
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "pending")
        self.assertEqual(q.boot_review()[0]["secureBootRequested"], "certificate")
        self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.apply.assert_called_once_with(("certificate", fw.LENOVO_CA, "Enable"))
        (q.RUNTIME / "monet-secure-boot.request").unlink()
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "pending")
        self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        q.BOOT_ID_PATH.write_text(self.next_boot)
        q.thinkpad_boot.return_value["thirdPartyCA"] = True
        self.settings.return_value[0] = setting(fw.LENOVO_BOOT)
        self.assertNotIn("secureBootRequested", q.boot_review()[0])
        self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.assertTrue(q.apply_secure_boot("enable", "recovery-confirmed")["ok"])
        self.assertEqual(q.boot_review()[0]["secureBootRequested"], "enable")
        self.apply.assert_called_with(("enable", fw.LENOVO_BOOT, "Enable"))
        self.assertEqual(q.boot_review()[0]["secureBoot"], "off")
        q.secure_boot.return_value = "on"
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "")
        self.assertEqual(q.boot_review()[0]["secureBoot"], "on")

    def test_second_window_can_check_an_in_progress_request_without_repeating_it(self):
        q = self.q
        marker = q.RUNTIME / "monet-secure-boot.request"
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "certificate")
        self.assertFalse(marker.exists())  # A passive check doesn't create a lock file.
        with q.boot_request_lock():
            self.settings.reset_mock()
            state, request = q.boot_review()
            self.assertEqual(state["secureBootStage"], "requesting")
            self.assertIsNone(request)
            self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
            self.settings.assert_not_called()
            self.apply.assert_not_called()
        # A cancelled approval releases the lock. A new review is required.
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "certificate")
        def approving(choice):
            self.assertEqual(q.boot_review()[0]["secureBootStage"], "requesting")
            return True
        self.apply.side_effect = approving
        self.assertTrue(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "pending")
        self.apply.assert_called_once()

    def test_runtime_marker_error_after_approval_keeps_the_sign_in_reminder(self):
        q = self.q
        with q.boot_request_lock() as marker, patch.object(marker, "write", side_effect=OSError()), \
                patch.object(q, "boot_request_lock", return_value=q.contextlib.nullcontext(marker)):
            self.assertTrue(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.assertEqual(q.boot_receipt(), {"boot": self.boot, "stage": "certificate"})
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "pending")
        self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.apply.assert_called_once()

    def test_invalid_boot_id_cannot_start_a_request_or_consume_a_reminder(self):
        q = self.q
        q.write_private(q.BOOT_RECEIPT, json.dumps({"boot": self.boot, "stage": "certificate"}))
        with patch.object(q, "run") as run:
            for content in (b"", b"invalid", b"\xff"):
                q.BOOT_ID_PATH.write_bytes(content)
                state, request = q.boot_review()
                self.assertEqual(state["secureBootStage"], "check-boot")
                self.assertIsNone(request)
                self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
                q.secure_boot_result()
                self.assertTrue(q.BOOT_RECEIPT.exists())
            run.assert_not_called()
        self.apply.assert_not_called()

    def test_external_change_can_lock_the_control_before_restart(self):
        q = self.q
        for records, ca in [
                ([setting(fw.LENOVO_BOOT, True), setting(fw.LENOVO_CA, True)], False),
                ([setting(fw.LENOVO_BOOT, True)], True),
                ([setting(fw.DELL_BOOT, BiosSettingCurrentValue="Enable")], True)]:
            self.settings.return_value = records
            q.thinkpad_boot.return_value["thirdPartyCA"] = ca
            for waiting, expected in ((True, "pending"), (None, "check-firmware"), (False, "")):
                self.chain.reset_mock()
                self.pending.return_value = waiting
                state, request = q.boot_review()
                self.assertEqual(state["secureBootStage"], expected)
                self.assertNotIn("secureBootRequested", state)
                self.assertIsNone(request)
                self.assertFalse(q.apply_secure_boot("enable", "recovery-confirmed")["ok"])
                if waiting is not False:
                    self.chain.assert_not_called()
        self.apply.assert_not_called()

    def test_manual_setup_never_recommends_enabling_with_unverified_startup_files(self):
        self.chain.return_value = False
        for records in ([], [setting(fw.DELL_BOOT, True)], [setting(fw.LENOVO_BOOT, True)]):
            self.settings.return_value = records
            for ca in (False, True):
                with self.subTest(records=records, ca=ca):
                    self.q.thinkpad_boot.return_value["thirdPartyCA"] = ca
                    state, request = self.q.boot_review()
                    self.assertEqual(state["secureBootStage"], "check-boot")
                    self.assertIsNone(request)
        self.apply.assert_not_called()

    def test_notice_after_restart_uses_live_state_and_opens_security_only_on_action(self):
        q = self.q
        self.assertTrue(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.assertEqual(json.loads(q.BOOT_RECEIPT.read_text()), {"stage": "certificate", "boot": self.boot})
        self.assertEqual(q.BOOT_RECEIPT.stat().st_mode & 0o777, 0o600)
        self.apply.reset_mock()
        with patch.object(q, "run", side_effect=["open\n", ""]) as run, patch.object(q, "linux_boot_ca", return_value=True):
            q.secure_boot_result()
            run.assert_not_called()
            q.BOOT_ID_PATH.write_text(self.next_boot)
            q.secure_boot_result()
            notice, settings = run.call_args_list
            self.assertEqual(notice.args[0], "notify-send")
            self.assertIn("certificate is ready", notice.args[-1])
            self.assertEqual(settings.args[0], "systemd-run")
            self.assertEqual(settings.args[-2:], (f"{q.LIBEXECDIR}/monet-settings", "security#security-device"))
            self.assertFalse(q.BOOT_RECEIPT.exists())
            q.secure_boot_result()
            self.assertEqual(run.call_count, 2)
        self.apply.assert_not_called()

    def test_result_cannot_infer_success_from_request_and_dismissal_is_final(self):
        q = self.q
        q.BOOT_ID_PATH.write_text(self.next_boot)
        for stage, status, message in (("enable", "off", "still off"), ("enable", "on", "Setup is complete"),
                                       ("certificate", "off", "still off"), ("enable", "unknown", "confirm Secure Boot")):
            q.write_private(q.BOOT_RECEIPT, json.dumps({"boot": self.boot, "stage": stage}))
            q.secure_boot.return_value = status
            with patch.object(q, "run", return_value="") as run, patch.object(q, "linux_boot_ca", return_value=None):
                q.secure_boot_result()
                run.assert_called_once()
                self.assertIn(message, run.call_args.args[-1])
                self.assertFalse(q.BOOT_RECEIPT.exists())
        self.apply.assert_not_called()

    def test_unavailable_notifications_and_new_requests_are_preserved(self):
        q = self.q
        q.BOOT_ID_PATH.write_text(self.next_boot)
        q.write_private(q.BOOT_RECEIPT, json.dumps({"boot": self.boot, "stage": "enable"}))
        with patch.object(q, "run", return_value=None):
            q.secure_boot_result()
        self.assertEqual(q.boot_receipt()["boot"], self.boot)
        def new_request(*args, **kwargs):
            q.write_private(q.BOOT_RECEIPT, json.dumps({"boot": self.next_boot, "stage": "enable"}))
            return ""
        with patch.object(q, "run", side_effect=new_request):
            q.secure_boot_result()
        self.assertEqual(q.boot_receipt()["boot"], self.next_boot)
        self.apply.assert_not_called()

    def test_missing_invalid_or_unwritable_receipt_never_requests_firmware(self):
        q = self.q
        with patch.object(q, "run") as run:
            q.secure_boot_result()
            for content in ("{}", "invalid", "[]", '{"boot":"bad","stage":"enable"}', "x" * 520):
                q.write_private(q.BOOT_RECEIPT, content)
                q.secure_boot_result()
            run.assert_not_called()
        self.apply.assert_not_called()
        with patch.object(q, "write_private", side_effect=OSError()):
            self.assertTrue(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
            self.assertEqual(q.boot_review()[0]["secureBootStage"], "pending")
            self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.apply.assert_called_once()

    def test_no_write_when_safety_checks_change_or_approval_fails(self):
        q = self.q
        for name, value in (("encrypted", None), ("encryption_setup", "pending"), ("key_trusted", False),
                            ("secure_boot", "unknown"), ("update_waiting", True), ("update_waiting", None)):
            with patch.object(q, name, return_value=value):
                self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.pending.return_value = True
        self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.pending.return_value = False
        self.chain.return_value = False
        self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.apply.assert_not_called()
        self.chain.return_value = True
        self.apply.return_value = False
        self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
        self.assertFalse(q.BOOT_RECEIPT.exists())
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "certificate")

    def test_fwupd_outage_cannot_turn_a_known_control_into_a_manual_bios_prompt(self):
        q = self.q
        self.settings.return_value = []
        for driver in ("thinklmi", "dell-wmi-sysman"):
            control = fw.ATTRIBUTES / driver / "attributes/SecureBoot"
            control.mkdir(parents=True)
            self.assertEqual(q.boot_review()[0]["secureBootStage"], "check-controls")
            self.assertFalse(q.apply_secure_boot("certificate", "recovery-confirmed")["ok"])
            control.rmdir()
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "")
        q.thinkpad_boot.return_value["thirdPartyCA"] = None
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "check-certificate")
        self.settings.return_value = [setting(fw.LENOVO_BOOT, True), setting(fw.LENOVO_CA)]
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "check-certificate")
        self.assertFalse(q.apply_secure_boot("enable", "recovery-confirmed")["ok"])
        q.thinkpad_boot.return_value["thirdPartyCA"] = False
        self.assertEqual(q.boot_review()[0]["secureBootStage"], "certificate")
        self.apply.assert_not_called()

    def test_incomplete_checks_produce_guidance_and_no_firmware_request(self):
        q = self.q
        for field, value, reason in [
                (q.update_waiting, True, "update"), (q.update_waiting, None, "check-update"),
                (q.encrypted, None, "check-recovery"), (q.encryption_setup, "pending", "check-recovery"),
                (self.pending, None, "check-firmware"), (self.chain, False, "check-boot")]:
            with self.subTest(reason=reason):
                previous = field.return_value
                field.return_value = value
                try:
                    state, request = q.boot_review()
                    self.assertIsNone(request)
                    self.assertEqual(state["secureBootStage"], reason)
                finally:
                    field.return_value = previous
        self.settings.return_value = []
        state, request = q.boot_review()
        self.assertIsNone(request)
        self.assertEqual(state["secureBootStage"], "")
        self.assertIs(self.chain.call_args.kwargs["preview"], False)  # Manual firmware instructions.
        self.apply.assert_not_called()
