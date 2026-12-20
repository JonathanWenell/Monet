"""Downloaded app references, explicit installer review and typed Store searches."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.test_store_downloads import store, APP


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

    def test_review_is_explicit_single_use_and_rechecks_the_file(self):
        try:
            from PySide6 import QtCore
        except ImportError:
            self.skipTest("Qt desktop")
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
            start.assert_called_once_with(["/usr/bin/bazaar-daemon", path.as_uri()], start_new_session=True)
            self.assertFalse(shop.continueInstaller())
            path = self.root / "Installer with spaces.msi"
            path.write_bytes(b"fixture")
            shop.reviewInstaller(path.as_uri())
            self.assertTrue(shop.continueInstaller())
            self.assertEqual(start.call_args.args[0][-2:], ["windows-program", str(path)])
