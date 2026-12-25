"""Exercise the recovery window using synthetic input only, never the real TPM."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from linux.share.monet.monet_runtime import disk_recovery as recovery
from tests.test_look import quick_helper

try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QLineEdit, QPushButton
except ImportError:
    QApplication = None


class BootChecks(unittest.TestCase):
    def test_thinkpad_firmware_database_distinguishes_windows_from_linux(self):
        q = quick_helper()
        with tempfile.TemporaryDirectory() as folder, patch.object(q, "run") as query:
            base = Path(folder)
            (base / "sys_vendor").write_text("LENOVO")
            (base / "product_family").write_text("ThinkPad P16s Gen 2")
            self.assertEqual(q.thinkpad_boot(base, base), {})
            query.assert_not_called()
            (base / "Allow3rdPartyUEFICA").mkdir()
            for name, result in [("Windows UEFI CA 2023", False),
                                 ("Microsoft Windows Production PCA 2011", False),
                                 ("Microsoft Option ROM UEFI CA 2023", False),
                                 ("Microsoft UEFI CA 2023 signer", False),
                                 ("Microsoft Corporation UEFI CA 2011 test", False),
                                 ("Microsoft Corporation UEFI CA 2011", True),
                                 ("Microsoft UEFI CA 2023", True)]:
                query.return_value = "Subject: O=Microsoft Corporation, CN=" + name
                self.assertEqual(q.thinkpad_boot(base, base), {"thinkPad": True, "thirdPartyCA": result})
                query.assert_called_with("/usr/bin/mokutil", "--db", timeout=3)
            query.return_value = None
            self.assertIsNone(q.thinkpad_boot(base, base)["thirdPartyCA"])

    def test_only_one_live_tpm_root_and_no_bootstrap_key(self):
        uuid = "12345678-0000-0000-0000-123456789abc"
        args = f"rd.luks.uuid={uuid} rd.luks.options={uuid}=tpm2-device=auto"
        root = f"/dev/mapper/luks-{uuid}"
        rows = f"crypt btrfs inner {root}\npart crypto_LUKS {uuid} /dev/test3\ndisk   /dev/test\n"
        with patch.object(Path, "read_text", return_value=args) as boot, \
                patch.object(Path, "is_block_device", return_value=True), \
                patch.object(Path, "resolve", return_value=Path("/dev/test3")), \
                patch.object(subprocess, "check_output") as query:
            query.side_effect = [root+"[/root]", rows]
            self.assertEqual(recovery.system_volume(), "/dev/disk/by-uuid/" + uuid)
            for invalid in ("", args + " rd.luks.uuid=other", args + " rd.luks.key=bootstrap",
                            args.replace("tpm2-device", "other")):
                boot.return_value = invalid
                self.assertIsNone(recovery.system_volume())
            boot.return_value = args
            for invalid in (["/dev/test"], [root, rows.replace("part crypto_LUKS", "part ntfs")],
                            [root, rows.replace("/dev/test3", "/dev/test4")], [OSError()]):
                query.side_effect = invalid
                self.assertIsNone(recovery.system_volume())

    def test_only_add_after_rechecking_the_mapping(self):
        with patch.object(recovery, "system_volume", return_value="/dev/test"):
            self.assertIsNone(recovery.command("/dev/other"))
            self.assertIsNone(recovery.command(None))
            self.assertEqual(recovery.command("/dev/test"), [
                "/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/systemd-cryptenroll",
                "--unlock-tpm2-device=auto", "--recovery-key", "/dev/test"])

    def test_separate_window_cannot_receive_a_user_selected_disk_or_return_secrets(self):
        q = quick_helper()
        with patch.object(q, "encryption_setup", return_value="pending") as setup, \
                patch.object(q, "recovery_available", return_value=True), \
                patch.object(q.subprocess, "Popen") as start:
            self.assertFalse(q.open_recovery())
            start.assert_not_called()
            setup.return_value = "complete"
            self.assertTrue(q.open_recovery())
            command, = start.call_args.args
            self.assertEqual(len(command), 3)
            self.assertEqual(command[1], "-I")
            for stream in ("stdin", "stdout", "stderr"):
                self.assertEqual(start.call_args.kwargs[stream], subprocess.DEVNULL)
            with patch.object(q.os, "access", return_value=True):
                self.assertTrue(q.open_recovery(check=True))
            self.assertEqual(start.call_args.args[0], command + ["--check"])

    def test_check_is_limited_to_the_live_disk_and_does_not_use_the_tpm(self):
        with patch.object(recovery, "system_volume", return_value="/dev/test"):
            self.assertIsNone(recovery.check_command("/dev/other"))
            self.assertIsNone(recovery.check_command(None))
            self.assertEqual(recovery.check_command("/dev/test"), [
                "/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/cryptsetup", "open", "--type=luks2",
                "--test-passphrase", "--disable-external-tokens", "--tries=1", "--key-file=-", "/dev/test"])


@unittest.skipIf(QApplication is None, "Qt Widgets are unavailable")
class RecoveryWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["monet-key-test"])

    def test_review_runs_nothing_until_confirmed(self):
        with patch.object(recovery, "command") as command:
            dialog = recovery.window("/dev/test")
            dialog.show()
            QTest.keyClick(dialog, Qt.Key_Escape)
            self.assertFalse(dialog.isVisible())
            command.assert_not_called()

    def test_check_is_masked_and_never_uses_enrollment(self):
        with patch.object(recovery, "command") as enroll, patch.object(recovery, "check_command") as check:
            dialog = recovery.check_window("/dev/test")
            dialog.show()
            field = dialog.findChild(QLineEdit)
            self.assertEqual(field.echoMode(), QLineEdit.Password)
            field.setText("abcdefgh" * 7)
            close, verify, retry = dialog.findChildren(QPushButton)
            self.assertFalse(retry.isVisible())
            self.assertFalse(verify.isEnabled())
            close.click()
            self.assertFalse(field.text())
            check.assert_not_called()
            enroll.assert_not_called()

    def test_check_uses_a_pipe_and_distinguishes_failure_from_success(self):
        script = 'import sys; sys.exit(sys.stdin.buffer.read() != b"-".join([b"abcdefgh"]*8))'
        for value, expected in (("ABCDEFGH"*8, "Key verified"), ("-".join(["abcdefgh"]*8), "Key verified"),
                                ("abcdefgh"*7+"abcdefgi", "Key not verified")):
            with patch.object(recovery, "check_command", return_value=[sys.executable, "-c", script]) as check:
                dialog = recovery.check_window("/dev/test")
                dialog.show()
                field = dialog.findChild(QLineEdit)
                close, verify, retry = dialog.findChildren(QPushButton)
                field.setText(value)
                self.assertTrue(verify.isEnabled())
                verify.click()
                self.assertFalse(field.text())
                for _ in range(100):
                    if close.isEnabled():
                        break
                    QTest.qWait(20)
                self.assertTrue(close.isEnabled())
                self.assertFalse(verify.isVisible())
                self.assertEqual(retry.isVisible(), expected == "Key not verified")
                self.assertIn(recovery.tr(expected), [label.text() for label in dialog.findChildren(QLabel)])
                check.assert_called_once_with("/dev/test")
                close.click()

    def test_try_again_is_an_empty_form_and_requires_a_new_check(self):
        stub = 'import sys; sys.exit(sys.stdin.buffer.read() != b"-".join([b"abcdefgh"]*8))'
        with patch.object(recovery, "check_command", return_value=[sys.executable, "-c", stub]) as check, \
                patch.object(recovery, "command") as enroll:
            dialog = recovery.check_window("/dev/test")
            dialog.show()
            self.addCleanup(dialog.close)
            field = dialog.findChild(QLineEdit)
            close, verify, retry = dialog.findChildren(QPushButton)
            QTest.keyClicks(field, "abcdefgh"*7+"abcdefgi")
            verify.click()
            for _ in range(100):
                if retry.isVisible():
                    break
                QTest.qWait(20)
            self.assertTrue(retry.isVisible())
            self.assertTrue(close.isDefault())
            retry.click()
            QTest.qWait(20)
            self.assertTrue(field.isVisible())
            self.assertTrue(field.hasFocus())
            self.assertEqual(field.echoMode(), QLineEdit.Password)
            field.undo()
            self.assertFalse(field.text())
            self.assertFalse(verify.isEnabled())
            self.assertFalse(retry.isVisible())
            check.assert_called_once_with("/dev/test")
            field.setText("abcdefgh"*8)
            QTest.keyClick(field, Qt.Key_Return)
            for _ in range(100):
                if close.isEnabled():
                    break
                QTest.qWait(20)
            self.assertTrue(close.isEnabled())
            self.assertEqual(check.call_count, 2)
            self.assertIn(recovery.tr("Key verified"), [label.text() for label in dialog.findChildren(QLabel)])
            self.assertFalse(retry.isVisible())
            enroll.assert_not_called()

    def test_unavailable_volume_never_offers_a_retry(self):
        with patch.object(recovery, "check_command") as check:
            dialog = recovery.check_window(None)
            dialog.show()
            close, verify, retry = dialog.findChildren(QPushButton)
            self.assertTrue(close.isVisible())
            self.assertFalse(verify.isVisible())
            self.assertFalse(retry.isVisible())
            close.click()
            check.assert_not_called()

    def test_private_result_requires_reveal_and_acknowledgement(self):
        fake = "-".join(["abcdefgh"] * 8)
        script = 'print("-".join(["abcdefgh"] * 8))'
        with patch.object(recovery, "command", return_value=[sys.executable, "-c", script]) as command:
            dialog = recovery.window("/dev/test")
            dialog.show()
            cancel, create = dialog.findChildren(QPushButton)
            saved = dialog.findChild(QCheckBox)
            create.click()
            for _ in range(100):
                if saved.isVisible():
                    break
                QTest.qWait(20)
            self.assertTrue(saved.isVisible())
            self.assertFalse(saved.isEnabled())
            self.assertFalse(cancel.isEnabled())
            def revealed():
                return any(label.text().replace("\n", "") == fake for label in dialog.findChildren(QLabel))
            self.assertFalse(revealed())
            create.click()
            self.assertTrue(revealed())
            create.click()
            self.assertFalse(revealed())
            QTest.keyClick(dialog, Qt.Key_Escape)
            self.assertTrue(dialog.isVisible())
            saved.click()
            cancel.click()
            self.assertFalse(dialog.isVisible())
            command.assert_called_once()

    def test_malformed_output_never_displays(self):
        for data in (b"", b"error", b"a"*71, b"\n".join([b"abcdefgh"]*8), b"message\n"+b"-".join([b"abcdefgh"]*8)):
            self.assertFalse(recovery.recovery_text(data))
