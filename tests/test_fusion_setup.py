"""Use a disposable Bottles layout. Nothing here opens a Windows program."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.test_store_downloads import store


fusion = store.fusion_module()


@unittest.skipUnless(os.name == "posix", "Monet desktop")
class FusionSetup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.apps = self.home / ".local/share/applications"
        self.root = self.home / ".var/app/com.usebottles.bottles/data/bottles/bottles/Autodesk-Fusion-360"
        prod = self.root / "drive_c/Program Files/Autodesk/webdeploy/production"
        self.launch = prod / ("1" * 32) / "FusionLauncher.exe"
        self.build = prod / ("a" * 40)
        self.identity = self.build / "Autodesk Identity Manager/AdskIdentityManager.exe"
        for path in (self.launch, self.identity, self.build/"FusionLauncher.exe", self.build/"Fusion360.exe"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"MZfixture")
        self.ini = self.launch.with_suffix(".exe.ini")
        self.ini.write_text('[Launcher]\r\ncmd = ""C:\\Program Files\\Autodesk\\webdeploy\\production\\'
                            + self.build.name + '\\Fusion360.exe""\r\n', encoding="utf-16")
        self.config = self.root / "bottle.yml"
        self.initial = (b"Name: Autodesk Fusion 360\nEnvironment: Application\nPath: Autodesk-Fusion-360\n"
                        b"Arch: win64\nCustom_Path: false\nDLL_Overrides: {}\nNotes: keep\n")
        self.config.write_bytes(self.initial)
        self.fingerprint = fusion.inspect(self.home, self.apps)
        self.assertTrue(self.fingerprint)
        self.ps = self.enterContext(patch.object(fusion.subprocess, "check_output", return_value=""))
        self.update = self.enterContext(patch.object(fusion.subprocess, "run"))
        self.handler = self.enterContext(patch.object(fusion, "browser_handler", return_value=None))

    def finish(self, browser=False):
        return fusion.finish(self.home, self.apps, self.fingerprint, browser)

    def test_setup_uses_the_updating_launcher_and_leaves_browser_alone_by_default(self):
        self.assertEqual(self.finish(), "ready")
        self.assertEqual(self.config.with_name("bottle.yml.before-monet-fusion").read_bytes(), self.initial)
        self.assertEqual(self.config.read_bytes(), self.initial.replace(b" {}", b"\n    bcp47langs: d"))
        entry = (self.apps / fusion.APP).read_text()
        self.assertIn(str(self.launch), entry)
        self.assertNotIn(str(self.build), entry)
        self.assertNotIn(".lnk", entry)
        self.assertIn("Terminal=false", entry)
        self.assertFalse((self.apps / fusion.IDENTITY).exists())
        self.handler.assert_not_called()
        self.assertFalse(fusion.inspect(self.home, self.apps))
        self.update.assert_called_once()

    def test_opt_in_only_registers_the_installed_identity_manager(self):
        self.assertEqual(self.finish(True), "ready")
        entry = (self.apps / fusion.IDENTITY).read_text()
        self.assertIn('"' + str(self.identity) + '" -- %u\n', entry)
        self.assertIn("NoDisplay=true", entry)
        self.assertIn("MimeType=x-scheme-handler/adskidmgr;", entry)
        self.assertNotIn("monet-store", entry)

    def test_running_session_and_existing_association_are_protected(self):
        self.ps.return_value = "org.example.App\ncom.usebottles.bottles  \n"
        self.assertEqual(self.finish(), "busy")
        self.ps.return_value = ""
        self.handler.return_value = object()
        self.assertEqual(self.finish(True), "handler")
        self.assertEqual(self.config.read_bytes(), self.initial)
        self.assertFalse(self.apps.exists())

    def test_existing_backup_and_profile_edits_are_preserved(self):
        backup = self.config.with_name("bottle.yml.before-monet-fusion")
        backup.write_bytes(b"earlier profile")
        self.assertEqual(self.finish(), "changed")
        self.assertEqual(backup.read_bytes(), b"earlier profile")
        self.assertEqual(self.config.read_bytes(), self.initial)
        self.assertFalse((self.apps / fusion.APP).exists())
        self.config.write_bytes(self.initial + b"Comment: edited\n")
        self.assertEqual(self.finish(), "changed")
        self.assertTrue(self.config.read_bytes().endswith(b"Comment: edited\n"))

    def test_refresh_failure_leaves_the_completed_installation_intact(self):
        self.update.side_effect = FileNotFoundError
        self.assertEqual(self.finish(), "refresh")
        self.assertIn(b"bcp47langs: d", self.config.read_bytes())
        self.assertTrue((self.apps / fusion.APP).is_file())
        self.assertFalse(fusion.inspect(self.home, self.apps))

    def test_recheck_rejects_replaced_executable_and_custom_settings(self):
        self.launch.write_bytes(b"MZdifferent")
        self.assertEqual(self.finish(), "changed")
        self.config.write_bytes(self.initial.replace(b"{}", b"{d3d9: n}"))
        self.assertFalse(fusion.inspect(self.home, self.apps))
        self.assertFalse(self.apps.exists())

    def test_missing_stale_or_redirected_files_do_not_offer_setup(self):
        self.launch.unlink()
        self.assertFalse(fusion.inspect(self.home, self.apps))
        self.launch.symlink_to(self.build / "FusionLauncher.exe")
        self.assertFalse(fusion.inspect(self.home, self.apps))
        self.launch.unlink()
        self.launch.write_bytes(b"MZ")
        self.ini.write_text("placeholder", encoding="utf-16")
        self.assertFalse(fusion.inspect(self.home, self.apps))

    def test_partial_install_rolls_back_without_overwriting_other_shortcuts(self):
        self.apps.mkdir(parents=True)
        path = self.apps / fusion.IDENTITY
        path.symlink_to(self.home / "missing")
        self.assertEqual(self.finish(True), "failed")
        self.assertTrue(path.is_symlink())
        self.assertEqual(self.config.read_bytes(), self.initial)
        self.assertFalse((self.apps / fusion.APP).exists())
        self.update.assert_not_called()
