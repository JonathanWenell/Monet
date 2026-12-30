"""Downloaded app references, explicit installer review and typed Store searches."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.test_store_downloads import store, APP

try:
    from PySide6 import QtCore
except ImportError:
    QtCore = None


@unittest.skipUnless(os.name == "posix", "Monet desktop")
class InstallerFiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ref = self.root / "Hämtade filer #1.flatpakref"
        self.apps = {APP["id"]: APP}

    def write(self, source="https://dl.flathub.org/repo/", branch="stable", extra=""):
        self.ref.write_text(f"[Flatpak Ref]\nName={APP['id']}\nBranch={branch}\nUrl={source}\n{extra}")

    def test_signed_catalog_is_used_instead_of_instructions_in_file(self):
        self.write(extra="Title=Another name\nGPGKey=not-used\nRuntimeRepo=https://example.org/repo\nIsRuntime=false\n")
        for value in (str(self.ref), self.ref.as_uri()):
            self.assertEqual(store.installer(value, self.apps), {"kind": "catalog", "id": APP["id"]})
        self.assertEqual(store.installer(str(self.ref), {})["kind"], "unavailable")
        self.write(branch="beta")
        self.assertEqual(store.installer(str(self.ref), self.apps)["kind"], "unavailable")

    def test_lookalike_repositories_never_select_a_flathub_app(self):
        for source in ("https://dl.flathub.org.example.org/repo/", "https://example.org/repo"):
            self.write(source=source)
            info = store.installer(str(self.ref), self.apps)
            self.assertEqual(info, dict(kind="external", name=self.ref.name, source=source.rstrip("/")))
        for source in ("http://example.org/repo", "file:///tmp", "https://dl.flathub.org@other.org/repo"):
            self.write(source=source)
            self.assertEqual(store.installer(str(self.ref), self.apps)["kind"], "invalid")

    def test_bad_files_are_rejected_without_following_links_or_blocking_on_pipes(self):
        for extra in ("Name=org.example.Other", "IsRuntime=true", "IsRuntime=maybe", "x=" + "a" * 131072):
            self.write(extra=extra)
            self.assertEqual(store.installer(str(self.ref), self.apps)["kind"], "invalid")
        self.write()
        link = self.root / "linked.flatpakref"
        link.symlink_to(self.ref)
        pipe = self.root / "pipe.flatpakref"
        os.mkfifo(pipe)
        for path in (str(link), str(pipe), "file://host/a.flatpakref", "file:///bad%00name", "relative.flatpakref"):
            self.assertEqual(store.installer(path, self.apps), {"kind": "invalid"})

    def test_windows_offers_require_a_known_filename_and_an_available_app(self):
        for name in ("Fusion Client Downloader.exe", "Fusion 360 Client Downloader (1).EXE",
                     "Fusion Admin Install.exe", "Fusion Admin Install (2).EXE"):
            path = self.root / name
            path.write_bytes(b"fixture")
            self.assertTrue(store.installer(path.as_uri(), {})["fusion"])
        path = self.root / "SpotifySetup.exe"
        path.write_bytes(b"fixture")
        self.assertNotIn("offer", store.installer(str(path), {}))
        apps = {"com.spotify.Client": {"name": "Spotify"}}
        self.assertEqual(store.installer(str(path), apps)["offer"], "com.spotify.Client")
        for name in ("SpotifySetup.exe.other.exe", "MySpotifySetup.exe", "Fusion.exe", "Game.exe",
                     "Fusion Admin Install.exe.other.exe", "Fusion Admin Install.msi"):
            self.assertEqual(store.windows_offer(self.root / name), "")

    def test_copied_links_and_commands_are_only_search_text(self):
        app_id = APP["id"]
        with patch.object(store.subprocess, "Popen", side_effect=AssertionError("ran command")):
            for value in (f"appstream://{app_id}.desktop/", f"https://flathub.org/apps/{app_id}",
                          f"https://flathub.org/en/apps/details/{app_id}?x=y",
                          f"flatpak+https://dl.flathub.org/repo/appstream/{app_id}.flatpakref",
                          f"flatpak install --user flathub {app_id}"):
                self.assertEqual(store.catalog_query(value), app_id)
            for value in (f"flatpak install flathub {app_id} && false", f"https://example.org/apps/{app_id}"):
                self.assertEqual(store.catalog_query(value), value)
        for name in ("AUTODESK FUSION", "Fusion 360", "fusion360", "Autodesk Fusion 360"):
            self.assertEqual(store.instead(name, {})["name"], "Autodesk Fusion")
        self.assertEqual(store.instead("SolidWorks", {})["name"], "SolidWorks")

    @unittest.skipUnless(QtCore, "Qt desktop")
    def test_review_is_explicit_single_use_and_rechecks_the_file(self):
        shop = store.shop_type(None)(None)
        with patch.object(store.subprocess, "Popen") as start:
            path = self.root / "Example.flatpak"
            path.write_bytes(b"fixture")
            self.assertEqual(shop.reviewInstaller(path.as_uri())["kind"], "bundle")
            start.assert_not_called()
            path.write_bytes(b"changed")
            self.assertFalse(shop.continueInstaller())
            start.assert_not_called()
            shop.reviewInstaller(path.as_uri())
            self.assertTrue(shop.continueInstaller())
            revision = ":".join(map(str, store.installer_revision(str(path))))
            start.assert_called_once_with([f"{store.LIBEXECDIR}/monet-quick", "review-flatpak", str(path), revision],
                                          start_new_session=True)
            self.assertFalse(shop.continueInstaller())
            path = self.root / "Installer with spaces.msi"
            path.write_bytes(b"fixture")
            shop.reviewInstaller(path.as_uri())
            self.assertFalse(shop.continueInstaller())  # No handoff through a shared panel.
            shop.reviewInstaller(path.as_uri())
            self.assertFalse(shop.continueInstaller("windows"))  # Not checked for Windows.
            shop.reviewInstaller(path.as_uri())
            shop.discardInstaller()
            self.assertFalse(shop.continueInstaller("monet"))
            start.assert_called_once()

    @unittest.skipUnless(QtCore, "Qt desktop")
    def test_direct_review_uses_one_literal_file_and_never_a_shared_panel_slot(self):
        from tests.test_look import quick_helper
        q = quick_helper()
        path = self.root / "File with spaces & $variables.EXE"
        other = self.root / "App.msi"
        path.write_bytes(b"fixture")
        other.write_bytes(b"other")
        first, second = store.review_type()(), store.review_type()()
        with patch.object(store.shutil, "which", return_value="/usr/bin/umu-run"), \
                patch.object(store.subprocess, "Popen") as start:
            self.assertTrue(first.reviewInstaller(path.as_uri())["here"])
            second.reviewInstaller(other.as_uri())
            start.assert_not_called()
            self.assertTrue(first.continueInstaller("monet"))
            self.assertEqual(start.call_args.args[0][1:], ["program-here", str(path), q.program_revision(path)])
            self.assertFalse(first.continueInstaller("monet"))
            other.write_bytes(b"changed")
            self.assertFalse(second.continueInstaller("monet"))
            start.assert_called_once()
            old = q.program_revision(path)
            path.write_bytes(b"replacement")
            with patch.object(q, "ok") as run, patch.object(q, "program_notice"):
                self.assertFalse(q.program_here(str(path), revision=old))
                self.assertEqual(q.program_proton(str(path), revision=old), 1)
                run.assert_not_called()

    @unittest.skipUnless(QtCore, "Qt desktop")
    def test_windows_media_tools_only_open_usb_settings(self):
        with patch.object(store.subprocess, "Popen") as start:
            for name in ("MediaCreationTool.exe", "MediaCreationToolWin11.exe",
                         "MediaCreationTool_22H2 (1).EXE", "Windows11InstallationAssistant.exe"):
                path = self.root / name
                path.write_bytes(b"fixture")
                review = store.review_type()()
                self.assertTrue(review.reviewInstaller(path.as_uri())["usb"])
                self.assertFalse(review.continueInstaller("monet"))
                review.reviewInstaller(path.as_uri())
                self.assertTrue(review.continueInstaller("alternative"))
                self.assertEqual(start.call_args.args[0], [f"{store.LIBEXECDIR}/monet-settings", "windows#windows-usb"])
            self.assertFalse(store.windows_offer(self.root / "MediaCreationTool.exe.exe"))

    @unittest.skipUnless(QtCore, "Qt desktop")
    def test_protected_game_installers_open_settings_and_never_run_the_download(self):
        with patch.object(store.subprocess, "Popen") as start:
            for name in ("EpicInstaller-18.2.0-fortnite.msi", "EpicGamesLauncherInstaller.msi",
                         "EasyAntiCheat_EOS_Setup.exe", "Install_BattlEye (1).EXE"):
                path = self.root / name
                path.write_bytes(b"fixture")
                review = store.review_type()()
                self.assertTrue(review.reviewInstaller(path.as_uri())["games"])
                self.assertFalse(review.continueInstaller("monet"))
                review.reviewInstaller(path.as_uri())
                self.assertTrue(review.continueInstaller("alternative"))
                self.assertEqual(start.call_args.args[0], [f"{store.LIBEXECDIR}/monet-settings", "games#eac"])
            self.assertFalse(store.windows_offer(self.root / "EpicInstaller.exe.exe"))
            self.assertEqual(store.windows_offer(self.root / "LibreOffice_26.2.5_Win_x86-64.msi"),
                             "org.libreoffice.LibreOffice")

    def test_runtime_checks_are_not_postponed_by_cached_launches(self):
        from tests.test_look import quick_helper
        import subprocess
        q = quick_helper()
        q.PROGRAMS_PREFIX = self.root / "programs"
        q.DATA_HOME = self.root
        runner = self.root / "Steam/compatibilitytools.d/UMU-Proton-11.0"
        for filename in ("toolmanifest.vdf", "proton", "files/bin/wine"):
            (runner / filename).parent.mkdir(parents=True, exist_ok=True)
            (runner / filename).touch()
        (q.PROGRAMS_PREFIX / "drive_c/windows/system32").mkdir(parents=True)
        marker = q.PROGRAMS_PREFIX / ".monet-runtime-checked"
        path = self.root / "App.exe"
        path.write_bytes(b"fixture")
        with patch.dict(q.os.environ, {}, clear=True), patch.object(q, "steam_proton", return_value=None), \
                patch.object(q.shutil, "which", return_value="/usr/bin/umu-run"), \
                patch.object(q, "program_notice"), patch.object(q, "program_menu"), \
                patch.object(q.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(q.program_proton(str(path)), 0)
            self.assertNotIn("UMU_RUNTIME_UPDATE", run.call_args.kwargs["env"])
            checked = marker.stat().st_mtime_ns
            self.assertEqual(q.program_proton(str(path)), 0)
            self.assertEqual(run.call_args.kwargs["env"]["UMU_RUNTIME_UPDATE"], "0")
            self.assertEqual(run.call_args.kwargs["env"]["PROTONPATH"], str(runner))
            self.assertEqual(marker.stat().st_mtime_ns, checked)
            with patch.dict(q.os.environ, {"UMU_RUNTIME_UPDATE": "1"}):
                self.assertEqual(q.program_environment()["UMU_RUNTIME_UPDATE"], "1")
            os.utime(marker, (1, 1))
            self.assertNotIn("UMU_RUNTIME_UPDATE", q.program_environment())
