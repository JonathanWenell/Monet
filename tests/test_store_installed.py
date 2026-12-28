"""Slow or failed Flatpak listings must not freeze the Store or erase its state."""
import io
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_store_downloads import APP, jobs, module, store

try:
    from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QObject, QTimer, Signal
    from PySide6.QtGui import QGuiApplication
    QT = True
except ImportError:
    QT = False


@unittest.skipUnless(os.name == "posix", "Monet uses absolute Linux paths")
class LocalStartup(unittest.TestCase):
    def test_local_files_and_fresh_rankings_need_no_network_client(self):
        from xml.etree.ElementTree import fromstring

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            icon = root / "icons/128x128/Måla #1?%.png"
            icon.parent.mkdir(parents=True)
            icon.touch()
            component = fromstring(f'<component><icon type="cached">{icon.name}</icon></component>')
            download = root / "Måla #1?%.exe"
            download.write_bytes(b"fixture")
            cache = root / "popular.json"
            cache.write_text('{"time": 1000, "installs": {"org.example.Paint": 5}}')
            icon_uri, download_uri = icon.as_uri(), download.as_uri()
            with patch.dict("sys.modules", {"urllib.request": None, "xml.etree.ElementTree": None,
                                            "configparser": None, "queue": None}):
                local = module("local_store", "monet-store")
                self.assertEqual(local.icon_of(component, root), icon_uri)
                self.assertEqual(local.local_uri(download), download_uri)
                self.assertEqual(local.installer_path(download_uri), download)
                self.assertEqual(local.installer(download_uri, {}), {"kind": "windows", "name": download.name})
                with self.assertRaises(ValueError):
                    local.local_uri(Path("relative.exe"))
                self.assertEqual(local.popular(cache, now=1001), {APP["id"]: 5})

    def test_network_refresh_still_works_and_preserves_previous_counts_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "popular.json"
            response = b'{"hits":[{"app_id":"org.example.Paint","installs_last_month":42}]}'
            with patch("urllib.request.urlopen", side_effect=lambda *a, **kw: io.BytesIO(response)) as read:
                self.assertEqual(store.popular(cache, now=1000), {APP["id"]: 42})
                self.assertEqual(read.call_count, store.POPULAR_PAGES)
            with patch("urllib.request.urlopen", side_effect=OSError("offline")) as read:
                self.assertEqual(store.popular(cache, now=1001), {APP["id"]: 42})
                read.assert_not_called()
                self.assertEqual(store.popular(cache, now=1000 + 86400), {APP["id"]: 42})
                read.assert_called_once()


class InstalledQuery(unittest.TestCase):
    def test_only_complete_reviews_can_open_before_the_catalog(self):
        with patch.object(Path, "lstat", side_effect=AssertionError("UI thread read the installer")):
            for name in ("Tool.EXE", "Other.msi", "MediaCreationTool.exe", "EpicInstaller-18.2.0.msi",
                         "Fusion Client Downloader.exe", "App.flatpak"):
                self.assertTrue(store.local_review(Path("/tmp", name).as_uri()), name)
            for value in ("/tmp/App.flatpakref", "/tmp/SpotifySetup.exe", "file:///tmp/SpotifySetup%20(2).EXE",
                          "file://server/foo.msi", "file:///tmp/bad%FF.msi", "//server/foo.exe", "relative.exe"):
                self.assertFalse(store.local_review(value), value)

    def test_one_listing_for_local_names_with_only_valid_exported_launchers(self):
        data = "\n".join((
            "org.example.Paint\tuser\torg.example.Paint/x86_64/stable\t2.1\tMåla bilder\tflathub\tabc123\tEdit photos",
            "org.example.Paint\tsystem\torg.example.Paint/x86_64/stable\t1.0\tOlder",
            "org.example.Other\tuser\torg.example.Different/x86_64/stable\t2\tWrong id",
            "org.example.Hidden\tuser\torg.example.Hidden/x86_64/stable\t2\tBlocked",
            "org.example.NoEntry\tuser\torg.example.NoEntry/x86_64/stable\t2\tNo launcher",
            "../not.an.app\tuser\torg.example.Paint/x86_64/stable\t1\tBroken",
        ))
        details = {}
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"FLATPAK_USER_DIR": root}), \
                patch.object(store, "blocklist", return_value={"org.example.Hidden"}), \
                patch.object(subprocess, "run", return_value=SimpleNamespace(stdout=data)) as run:
            apps = Path(root) / "exports/share/applications"
            apps.mkdir(parents=True)
            for name in ("Paint", "Other", "Hidden"):
                (apps / f"org.example.{name}.desktop").touch()
            scopes = store.installed_apps(strict=True, details=details)
            run.assert_called_once()
            self.assertIn("--columns=application,installation,ref,version,name,origin,active,description", run.call_args.args[0])
        self.assertEqual(scopes[APP["id"]], "user")
        self.assertNotIn("../not.an.app", scopes)
        self.assertEqual(list(details), [APP["id"]])
        item = details[APP["id"]]
        self.assertEqual(item["deployment"], "flathub\tabc123")
        self.assertEqual((item["name"], item["summary"], item["version"]), ("Måla bilder", "Edit photos", "2.1"))
        self.assertEqual(item["launch"], "org.example.Paint.desktop")
        self.assertFalse(item["verified"])

    def test_a_successful_empty_listing_is_distinct_from_query_failure(self):
        self.assertEqual(store.installed_apps(lambda _: "", strict=True), {})
        errors = [OSError("missing executable"), subprocess.TimeoutExpired("flatpak", 30),
                  subprocess.CalledProcessError(1, "flatpak", output="org.example.Paint\tuser\n")]
        for error in errors:
            with self.subTest(error=type(error).__name__), patch.object(subprocess, "run", side_effect=error):
                with self.assertRaises(type(error)):
                    store.installed_apps(strict=True)
                self.assertEqual(store.installed_apps(), {})

    def test_flatpak_nonzero_status_is_checked_and_the_query_is_bounded(self):
        result = SimpleNamespace(stdout="org.example.Paint\tuser\n")
        with patch.object(subprocess, "run", return_value=result) as run:
            self.assertEqual(store.installed_apps(strict=True), {APP["id"]: "user"})
        run.assert_called_once_with(["flatpak", "list", "--app", "--columns=application,installation"],
                                    capture_output=True, text=True, timeout=30, check=True)


if QT:
    class QuietQueue(QObject):
        changed = Signal(object)
        problem = Signal(str)

        def poll(self): pass


@unittest.skipUnless(QT and os.name != "nt", "native Qt/Linux Store")
class InstalledRefresh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="monet-installed-")
        self.events, self.threads = [], []
        fake_jobs = SimpleNamespace(ACTIVE=jobs.ACTIVE, Queue=lambda: jobs.Queue(Path(self.tmp.name)),
                                    watch_queue=lambda queue, parent: QuietQueue(parent))
        with patch.object(store, "jobs_module", return_value=fake_jobs):
            self.shop = store.shop_type(SimpleNamespace(startup_event=lambda *a: None))(None)

    def tearDown(self):
        for event in self.events: event.set()
        for thread in self.threads: thread.join(2)
        self.until(lambda: not self.shop.installed_running)
        self.shop.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.tmp.cleanup()

    def event(self):
        event = threading.Event()
        self.events.append(event)
        return event

    @staticmethod
    def wait(ms):
        # qWait can starve the Python thread doing the lookup. Dispatch
        # queued results with the same Qt event loop as the Store.
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def until(self, condition):
        deadline = time.monotonic() + 3
        while not condition() and time.monotonic() < deadline:
            self.wait(10)
        self.assertTrue(condition(), "Store did not settle")

    def job(self, state="running", **values):
        return dict(token="a" * 32, id=APP["id"], state=state, action="install", installation="user", **values)

    def test_local_apps_are_searchable_without_becoming_install_sources(self):
        ident = APP["id"]
        details = dict(APP, summary="Edit photos", keywords=[], categories=[], screenshots=[],
                       released=0, verified=False, icon="", localOnly=True, launch=ident + ".desktop")
        self.shop.installed_ready(0, {ident: "user"}, {ident: details})
        calls = []
        self.shop.helper = SimpleNamespace(run=calls.append)
        self.assertFalse(self.shop.ready)
        self.assertEqual(self.shop.apps, {})
        self.assertEqual(self.shop.section("installed", "name", "", False)["apps"][0]["id"], ident)
        self.assertFalse(self.shop.section("installed", "name", "", True)["apps"])
        self.assertEqual(self.shop.find("photos")["apps"][0]["state"], "installed")
        self.assertEqual(self.shop.app(ident)["similar"], [])
        self.shop.open(ident)
        self.assertEqual(calls, [["helper", "menu-app-open", (ident + ".desktop").encode().hex()]])
        with patch.object(self.shop, "request") as request:
            for ref in (None, "app/org.example.Paint/x86_64/beta", APP["ref"]):
                catalog = {ident: dict(details, localOnly=False, verified=True, name="Catalog", ref=ref)} if ref else {}
                self.shop.catalog_ready(catalog, store.search_texts(catalog), store.CatalogSections(catalog))
                self.assertEqual(len(self.shop.find(ident)["apps"]), 1)
                if ref != APP["ref"]:
                    self.assertTrue(self.shop.app(ident)["localOnly"])
                    self.shop.install(ident)
                    self.shop.remove(ident)
                    request.assert_not_called()
                else:
                    self.assertEqual(self.shop.app(ident)["name"], "Catalog")
                    self.assertTrue(self.shop.card(ident)["verified"])
                    self.shop.remove(ident)
                    request.assert_called_once_with(ident, "remove", catalog[ident], "user")

    def test_new_metadata_updates_search_and_confirmed_removal_drops_local_results(self):
        ident = APP["id"]
        def read(*, details, strict):
            details[ident] = dict(APP, name=name, localOnly=True, summary="", keywords=[],
                                  categories=[], screenshots=[], released=0, verified=False, icon="")
            return {ident: "user"}
        changes = []
        self.shop.installedChanged.connect(lambda: changes.append(True))
        with patch.object(store, "installed_apps", side_effect=read):
            for name in ("Paintbrush", "Canvas"):
                self.shop.refresh_installed()
                self.until(lambda: not self.shop.installed_running)
                self.assertEqual(self.shop.find(name)["apps"][0]["name"], name)
        self.assertEqual(len(changes), 2)
        self.assertEqual(self.shop.find("Paintbrush")["apps"], [])
        with patch.object(store, "installed_apps", side_effect=OSError()):
            self.shop.refresh_installed()
            self.until(lambda: not self.shop.installed_running)
            self.assertEqual(self.shop.app(ident)["name"], "Canvas")
            self.shop.jobs_changed([dict(self.job(), action="remove")])
            self.shop.jobs_changed([dict(self.job("done"), action="remove")])
            self.until(lambda: not self.shop.installed_running)
        self.assertFalse(self.shop.find("Canvas")["apps"])
        self.assertIsNone(self.shop.app(ident))

    def test_returning_to_the_store_only_relists_when_flatpak_changed(self):
        root = Path(self.tmp.name)
        roots = {"system": root, "user": root / "new-user-install"}
        (root / ".changed").touch()
        def activate():
            self.shop.refreshLocal()
            self.until(lambda: not self.shop.windows_read.pending_read and not self.shop.installed_running)
        with patch.object(store, "flatpak_roots", return_value=roots), \
                patch.object(store, "local_windows", side_effect=OSError()), \
                patch.object(store, "installed_apps", side_effect=[{}, {APP["id"]: "user"}, {}]) as listing:
            self.shop.refresh_installed()
            self.until(lambda: not self.shop.installed_running)
            activate()
            self.assertEqual(listing.call_count, 1)
            roots["user"].mkdir()
            (roots["user"] / ".changed").touch()
            activate()
            self.assertEqual(self.shop.installed, {APP["id"]: "user"})
            activate()
            self.assertEqual(listing.call_count, 2)
            (roots["user"] / ".changed").unlink()
            activate()
            self.assertEqual(self.shop.installed, {})
            self.assertEqual(listing.call_count, 3)

    def test_sections_follow_catalog_replacements_but_install_and_rank_changes_stay_live(self):
        folder = Path(self.tmp.name)
        (folder / "example.desktop").touch()
        apps = {}
        for n, name in enumerate(("Åbc", "Abc", "Photo", "Tools", "Other")):
            i = "org.example.App" + str(n)
            cats = ["Utility", "Graphics", "Photography"] if n < 3 else (["Utility"] if n == 3 else [])
            apps[i] = dict(id=i, name=name, summary="", keywords=[], categories=cats, icon="",
                           verified=n % 2 == 0, released=n // 2, screenshots=[],
                           launch="example.desktop" if n == 0 else i + ".desktop")
        first, second = list(apps)[:2]
        self.shop.catalog_ready(apps, store.search_texts(apps), store.CatalogSections(apps, folder))
        self.shop.inventory = ""
        self.shop.popular = {second: 4}
        self.assertEqual(self.shop.counts()["graphics"], 3)
        self.assertEqual(self.shop.counts()["tools"], 4)
        self.assertEqual(self.shop.card(first)["section"], "graphics")
        self.assertEqual(self.shop.state(first), "built-in")
        self.assertEqual(self.shop.section("graphics", "name", "", False)["kinds"], [["photos", 3]])
        for order in ("popular", "updated", "name"):
            for kind, checked in (("photos", True), ("", False)):
                expected = store.shelf(apps, "graphics", order, kind, checked, self.shop.popular)
                with patch.object(store, "in_section", side_effect=AssertionError), \
                        patch.object(store, "built_in", side_effect=AssertionError), \
                        patch.object(store, "fold", side_effect=AssertionError):
                    shown = self.shop.section("graphics", order, kind, checked)["apps"]
                    self.assertEqual([app["id"] for app in shown], expected)
                    self.assertEqual(self.shop.counts()["graphics"], 3)
        self.shop.popular = {first: 7}
        self.assertEqual(self.shop.updatedHome()["top"][0]["id"], first)
        self.shop.installed = {second: "user"}
        self.assertIsNone(self.shop.updatedHome())
        self.shop.installed = {first: "user"}
        self.assertEqual(self.shop.updatedHome()["top"][0]["state"], "installed")
        self.assertEqual(self.shop.counts()["installed"], 1)
        self.assertEqual(self.shop.state(first), "installed")
        self.shop.downloads = [dict(self.job(), id=first)]
        leading = self.shop.section("graphics", "popular", "", False)["apps"][0]
        self.assertEqual((leading["id"], leading["state"]), (first, "working"))
        self.shop.downloads, self.shop.installed = [], {}
        (folder / "example.desktop").unlink()
        new = {first: dict(apps[first], categories=["Game"])}
        self.shop.catalog_ready(new, store.search_texts(new), store.CatalogSections(new, folder))
        self.assertEqual(self.shop.counts()["graphics"], 0)
        self.assertEqual(self.shop.section("graphics", "popular", "", False)["kinds"], [])
        self.assertEqual(self.shop.card(first)["section"], "games")
        self.assertEqual(self.shop.state(first), "get")

    def test_slow_launch_allows_cancel_and_duplicate_clicks_submit_once(self):
        self.shop.apps = {APP["id"]: APP}
        self.shop.installed_ready(0, {})
        entered, release = self.event(), self.event()
        threads, beats = [], []

        def wait_for_service(script):
            threads.append(threading.get_ident())
            entered.set()
            release.wait(3)

        timer = QTimer(self.shop)
        timer.timeout.connect(lambda: beats.append(True))
        timer.start(10)
        with patch.object(jobs, "start_worker", side_effect=wait_for_service) as worker:
            for _ in range(3):
                self.shop.install(APP["id"])
            self.until(entered.is_set)
            self.assertNotEqual(threads, [threading.get_ident()])
            self.shop.jobs_changed(self.shop.queue.read())
            self.shop.downloadAction(APP["id"], "cancel")
            self.until(lambda: self.shop.queue.read()[0]["state"] == "cancelled")
            self.until(lambda: len(beats) > 3)
            release.set()
            self.until(lambda: not self.shop.requests)
            worker.assert_called_once()
        self.assertEqual(self.shop.queue.read()[0]["state"], "cancelled")

    def test_failed_background_save_does_not_launch_and_is_retryable(self):
        self.shop.apps = {APP["id"]: APP}
        self.shop.installed_ready(0, {})
        problems = []
        self.shop.queueProblem.connect(problems.append)
        with patch.object(jobs, "start_worker") as worker:
            for target, method in ((self.shop.queue, "submit"), (threading.Thread, "start")):
                with self.subTest(method=method), patch.object(target, method, side_effect=OSError("busy")):
                    self.shop.install(APP["id"])
                    self.until(lambda: not self.shop.requests)
                    self.assertEqual(problems, ["storage"])
                    problems.clear()
                    self.assertFalse(self.shop.queue.read())
                    worker.assert_not_called()
            self.shop.install(APP["id"])
            self.until(lambda: not self.shop.requests)
            worker.assert_called_once()
        self.assertEqual(self.shop.queue.read()[0]["state"], "queued")

    def test_completion_keeps_the_ui_alive_and_the_new_app_usable(self):
        entered, release = self.event(), self.event()
        reads, applied, beats = [], [], []
        main_thread = threading.get_ident()

        def read(**kwargs):
            reads.append(threading.get_ident())
            entered.set()
            release.wait(3)
            return {APP["id"]: "user", "org.example.Existing": "system"}

        self.shop.installedChanged.connect(lambda: applied.append(threading.get_ident()))
        timer = QTimer(self.shop)
        timer.setInterval(10)
        timer.timeout.connect(lambda: beats.append(True))
        timer.start()
        with patch.object(store, "installed_apps", side_effect=read):
            self.shop.jobs_changed([self.job()])
            self.shop.jobs_changed([self.job("done")])
            self.until(entered.is_set)
            self.wait(150)
            self.assertGreaterEqual(len(beats), 3)
            self.assertEqual(self.shop.state(APP["id"]), "installed")
            self.assertEqual(applied, [])
            self.assertNotEqual(reads, [main_thread])
            release.set()
            self.until(lambda: not self.shop.installed_running)
        self.assertEqual(applied, [main_thread])
        timer.stop()

    def test_progress_is_quiet_and_completion_bursts_coalesce_without_publishing_stale_results(self):
        first, second, release_first, release_second = [self.event() for _ in range(4)]
        reads, published = [], []

        def read(**kwargs):
            reads.append(True)
            if len(reads) == 1:
                first.set(); release_first.wait(3)
                return {"org.example.Stale": "system"}
            second.set(); release_second.wait(3)
            return {"org.example.Latest": "user"}

        self.shop.installed = {"org.example.Kept": "user"}
        self.shop.installedChanged.connect(lambda: published.append(dict(self.shop.installed)))
        with patch.object(store, "installed_apps", side_effect=read):
            for n in range(30): self.shop.jobs_changed([self.job(progress=n / 30)])
            self.assertEqual(reads, [])
            self.shop.refresh_installed()
            self.until(first.is_set)
            for _ in range(20): self.shop.refresh_installed()
            self.assertEqual(len(reads), 1)
            release_first.set()
            self.until(second.is_set)
            self.assertEqual(published, [])
            self.assertEqual(self.shop.installed, {"org.example.Kept": "user"})
            release_second.set()
            self.until(lambda: not self.shop.installed_running)
        self.assertEqual(len(reads), 2)
        self.assertEqual(published, [{"org.example.Latest": "user"}])
        self.wait(120)
        self.assertEqual(len(reads), 2)  # No idle polling or automatic retry loop.

    def test_failed_listing_keeps_known_apps_and_a_later_refresh_can_recover(self):
        self.shop.installed = {APP["id"]: "system"}
        for error in (OSError("missing flatpak"), subprocess.CalledProcessError(1, "flatpak"),
                      subprocess.TimeoutExpired("flatpak", 30)):
            with patch.object(store, "installed_apps", side_effect=error):
                self.shop.refresh_installed()
                self.until(lambda: not self.shop.installed_running)
            self.assertEqual(self.shop.installed, {APP["id"]: "system"})
        with patch.object(store, "installed_apps", return_value={}):
            self.shop.refresh_installed()
            self.until(lambda: not self.shop.installed_running)
        self.assertEqual(self.shop.installed, {})

    def test_standard_fusion_open_skips_the_directory_scan_and_rechecks_visibility(self):
        data = Path(self.tmp.name)
        apps = data / "applications"
        apps.mkdir()
        fusion = store.fusion_module()
        shortcut = apps / fusion.APP
        shortcut.write_bytes(fusion.shortcut(fusion.bottle(data), fusion.BOTTLES))
        with patch.object(store, "account_apps", return_value=apps), patch.object(os, "access", return_value=True):
            with patch.object(os, "listdir", side_effect=AssertionError("enumerated portal entries")):
                self.assertEqual(store.fusion_launcher(), fusion.APP)
            shortcut.write_bytes(shortcut.read_bytes() + b"NoDisplay=true\n")
            self.assertFalse(store.fusion_launcher())
            shortcut.unlink()
            self.assertFalse(store.fusion_launcher())

    def test_second_window_rechecks_monet_shortcut_and_dispatches_only_the_helper(self):
        fusion = store.fusion_module()
        self.shop.installed = {fusion.BOTTLES: "system"}
        self.shop.fusion_details = {"fusionLauncher": "other.desktop"}
        self.assertFalse(self.shop.openFusion("other.desktop", True))
        self.shop.fusion_details = {"fusionLauncher": fusion.APP}
        with patch.object(store, "fusion_launcher", side_effect=[fusion.APP, ""]), \
                patch.object(store.subprocess, "Popen") as launch:
            for _ in range(2):
                self.assertTrue(self.shop.openFusion(fusion.APP, True))
                self.until(lambda: not self.shop.fusion_open.pending_read)
            launch.assert_called_once_with([store.sys.executable, "-I", fusion.__file__, "--new-window"],
                                           stdin=subprocess.DEVNULL, start_new_session=True)
            self.assertIsNone(self.shop.fusion_details)

    def test_fusion_requires_a_visible_launcher_and_rechecks_it_on_open(self):
        data = Path(self.tmp.name)
        apps = data / "applications"
        apps.mkdir()
        binary = data / "flatpak"
        binary.write_text("#!/bin/sh\nexit 1\n")
        binary.chmod(0o755)
        entry = "[Desktop Entry]\nType=Application\nName=Autodesk Fusion\n" \
                "Exec=flatpak run --command=bottles-cli com.usebottles.bottles run -p \"Autodesk Fusion\" -b CAD\n"
        calls = []
        self.shop.helper = SimpleNamespace(run=calls.append)
        self.shop.installed = {"com.usebottles.bottles": "system"}
        with patch.dict(os.environ, XDG_DATA_HOME=str(data), PATH=str(data) + os.pathsep + os.environ["PATH"]):
            for name in ("bottles-CAD-AutodeskFusion.desktop",
                         "com.usebottles.bottles.App_" + "a" * 40 + ".desktop", "monet-autodesk-fusion.desktop"):
                with self.subTest(name=name):
                    path = apps / name
                    for invalid in ("", entry + "NoDisplay=true\n", entry + "Hidden=true\n",
                                    entry.replace("Name=Autodesk Fusion", "Name=Autodesk Identity Manager"),
                                    entry.replace("com.usebottles.bottles", "com.usebottles.bottles.Other"),
                                    entry.replace("bottles-cli", "other-command")):
                        path.write_text(invalid)
                        self.assertFalse(store.fusion_launcher())
                    path.write_text(entry)
                    self.shop.refreshLocal()
                    self.assertTrue(self.shop.find("Fusion 360")["instead"]["fusionChecking"])
                    self.until(lambda: not self.shop.fusion_read.pending_read)
                    self.assertEqual(self.shop.find("Fusion 360")["instead"]["fusionLauncher"], name)
                    self.assertFalse(self.shop.openFusion("other.desktop"))
                    self.assertFalse(calls)
                    self.assertTrue(self.shop.openFusion(name))
                    self.until(lambda: not self.shop.fusion_open.pending_read)
                    self.assertEqual(calls.pop(), ["helper", "menu-app-open", name.encode().hex()])
                    path.unlink()
                    self.shop.openFusion(name)
                    self.until(lambda: not self.shop.fusion_open.pending_read)
                    self.assertIsNone(self.shop.fusion_details)
                    self.assertFalse(calls)

    def test_windows_search_uses_one_background_snapshot_and_keeps_it_on_read_error(self):
        release, started = self.event(), self.event()
        item = {"id": "app:edit", "name": "Édit Studio", "icon": "monet-windows"}

        def delayed(**kwargs):
            started.set()
            release.wait(3)
            return [item]

        with patch.object(store, "windows_apps", side_effect=delayed) as read:
            self.assertEqual(self.shop.windows(), [])
            self.until(started.is_set)
            for query in ("ed", "edit", "studio edit"):
                self.assertEqual(self.shop.find(query)["windows"], [])
            release.set()
            self.until(lambda: not self.shop.windows_read.pending_read)
            self.assertEqual(self.shop.find("studio edit")["windows"], [item])
            self.assertEqual(self.shop.find("other")["windows"], [])
            self.assertEqual(read.call_count, 1)
        with patch.object(store, "windows_apps", side_effect=OSError("temporary")):
            self.shop.refreshLocal()
            self.until(lambda: not self.shop.windows_read.pending_read)
            self.assertEqual(self.shop.windows(), [item])
        with patch.object(store, "windows_apps", return_value=[]):
            self.shop.refreshLocal()
            self.until(lambda: not self.shop.windows_read.pending_read)
            self.assertEqual(self.shop.windows(), [])

    def test_fusion_worker_only_passes_an_explicit_graphics_choice(self):
        self.shop.installed = {"com.usebottles.bottles": "user"}
        results = []
        self.shop.fusionFinished.connect(results.append)
        apps = Path(self.tmp.name) / "applications"
        with patch.object(store, "account_apps", return_value=apps), \
                patch.object(store, "fusion_module") as module:
            finish = module.return_value.finish
            finish.return_value = "ready"
            for args, expected in (((), None), ((-1,), None), ((0,), False), ((1,), True),
                                   ((2,), "automatic"), ((3,), None)):
                with self.subTest(args=args):
                    self.shop.finishFusion("reviewed", False, 0, -1, *args)
                    self.until(lambda: results and not self.shop.setting_up_fusion)
                    if args == (3,):
                        self.assertEqual(results.pop(), "failed")
                        finish.assert_not_called()
                    else:
                        self.assertEqual(results.pop(), "ready")
                        finish.assert_called_once_with(store.HOME, apps, "reviewed", False,
                                                       dpi=0, web=None, dedicated=expected)
                        finish.reset_mock()

    def test_fusion_thread_start_failure_releases_the_dialog_for_retry(self):
        self.shop.installed = {"com.usebottles.bottles": "user"}
        results = []
        self.shop.fusionFinished.connect(results.append)
        with patch.object(store, "fusion_module") as module:
            finish = module.return_value.finish
            finish.return_value = "ready"
            for error in (RuntimeError("busy"), OSError("busy")):
                with self.subTest(error=type(error).__name__), \
                        patch.object(threading.Thread, "start", side_effect=error):
                    self.shop.finishFusion("reviewed", False, 0, -1)
                    self.assertFalse(self.shop.setting_up_fusion)
                    self.assertEqual(results.pop(), "failed")
                    finish.assert_not_called()
            self.shop.finishFusion("reviewed", False, 0, -1)
            self.until(lambda: results and not self.shop.setting_up_fusion)
            self.assertEqual(results, ["ready"])
            finish.assert_called_once()

    def test_fusion_read_coalesces_times_out_and_ignores_a_stale_response(self):
        self.shop.installed = {"com.usebottles.bottles": "user"}
        self.shop.fusion_read.READ_TIMEOUT_MS = 150
        entered, release, done = self.event(), self.event(), self.event()

        def slow():
            entered.set()
            release.wait(3)
            done.set()
            return {"fusionLauncher": "old"}

        with patch.object(store, "local_fusion", side_effect=slow) as probe:
            for query in ("Autodesk Fusion", "Fusion 3", "Fusion 360"):
                self.assertTrue(self.shop.find(query)["instead"]["fusionChecking"])
            self.until(entered.is_set)
            self.until(lambda: self.shop.find("Fusion")["instead"].get("fusionError"))
            self.assertEqual(probe.call_count, 1)
        with patch.object(store, "local_fusion", return_value={"fusionLauncher": "new"}):
            self.shop.refreshLocal()
            self.shop.find("Fusion")
            self.until(lambda: not self.shop.fusion_read.pending_read)
        release.set()
        self.until(done.is_set)
        self.wait(40)
        self.assertEqual(self.shop.find("Fusion")["instead"]["fusionLauncher"], "new")

    def test_fusion_waits_for_inventory_and_preserves_a_known_entry_while_refreshing(self):
        self.shop.inventory = "checking"
        self.assertTrue(self.shop.find("Fusion")["instead"]["fusionChecking"])
        self.shop.inventory = "unavailable"
        self.assertTrue(self.shop.find("Fusion")["instead"]["fusionError"])
        self.shop.installed = {"com.usebottles.bottles": "user"}
        self.shop.inventory = ""
        self.shop.fusion_details = {"fusionLauncher": "original"}
        with patch.object(store, "local_fusion", return_value={"fusionLauncher": "updated"}):
            self.shop.refreshLocal()
            self.assertEqual(self.shop.find("Fusion")["instead"]["fusionLauncher"], "original")
            self.until(lambda: not self.shop.fusion_read.pending_read)
            self.assertEqual(self.shop.find("Fusion")["instead"]["fusionLauncher"], "updated")

    def test_cancelling_a_pending_fusion_open_drops_a_late_shortcut(self):
        self.shop.installed = {"com.usebottles.bottles": "user"}
        self.shop.fusion_details = {"fusionLauncher": "fusion.desktop"}
        calls = []
        self.shop.helper = SimpleNamespace(run=calls.append)
        entered, release, done = self.event(), self.event(), self.event()

        def check():
            entered.set()
            release.wait(3)
            done.set()
            return "fusion.desktop"

        with patch.object(store, "fusion_launcher", side_effect=check) as lookup:
            for _ in range(3):
                self.assertTrue(self.shop.openFusion("fusion.desktop"))
            self.until(entered.is_set)
            self.shop.cancelFusionOpen()
            release.set()
            self.until(done.is_set)
            self.wait(40)
            self.assertEqual(lookup.call_count, 1)
            self.assertEqual(calls, [])

    def test_launcher_refusal_rechecks_inventory_but_a_lost_reply_never_retries(self):
        calls, outcomes = [], []
        self.shop.helper = SimpleNamespace(run=lambda command: calls.append(command) or len(calls))
        entry = "monet-autodesk-fusion.desktop"
        self.shop.fusion_details = {"fusionLauncher": entry}
        self.shop.fusion_stale = False
        self.shop.launchResult.connect(lambda *args: outcomes.append(args))
        with patch.object(self.shop, "refresh_installed") as refresh:
            self.shop.open_entry(entry, "Autodesk Fusion")
            self.shop.launch_result(88, "", 1, "")
            self.shop.launch_result(1, "", 2, "")
            self.shop.launch_result(1, "", 1, "")
            self.assertEqual(outcomes, [(entry, "Autodesk Fusion", 2)])
            self.assertFalse(self.shop.fusion_stale)
            refresh.assert_not_called()
            self.shop.open_entry(entry, "Autodesk Fusion")
            self.shop.launch_result(2, "", 1, "")
            self.assertTrue(self.shop.fusion_stale)
            refresh.assert_called_once_with()
            self.assertEqual(outcomes[-1], (entry, "Autodesk Fusion", 1))
            self.assertEqual(len(calls), 2)

    def test_local_matches_and_fusion_open_do_not_wait_for_the_catalog(self):
        release, reading = self.event(), self.event()
        calls = []
        self.shop.helper = SimpleNamespace(run=calls.append)
        name = "monet-autodesk-fusion.desktop"
        windows = [({"id": "app:paint", "name": "Paint"}, "paint")]

        def delayed(*args):
            reading.set()
            release.wait(5)
            return {}, {}, store.CatalogSections({})

        with patch.object(self.shop, "read_catalog_data", side_effect=delayed), \
                patch.object(store, "local_fusion", return_value={"fusionLauncher": name}), \
                patch.object(store, "local_windows", return_value=windows), \
                patch.object(store, "fusion_launcher", return_value=name), \
                patch.object(store, "installed_apps", return_value={"com.usebottles.bottles": "user"}):
            self.assertTrue(self.shop.find("Fusion")["instead"]["fusionChecking"])
            self.shop.start_catalog()
            self.until(reading.is_set)
            self.until(lambda: bool(self.shop.find("Fusion")["instead"].get("fusionLauncher")))
            self.until(lambda: bool(self.shop.find("Paint")["windows"]))
            self.assertTrue(self.shop.openFusion(name))
            self.until(lambda: bool(calls))
            self.assertEqual(calls, [["helper", "menu-app-open", name.encode().hex()]])
            self.assertFalse(self.shop.ready)
            release.set()
            self.until(lambda: self.shop.ready)
            self.assertEqual(self.shop.find("Fusion")["instead"]["fusionLauncher"], name)

    def test_first_catalog_keeps_inflight_listing_and_explicit_reload_rechecks(self):
        entered, release = self.event(), self.event()

        def delayed(*args, **kwargs):
            entered.set()
            release.wait(3)
            return {APP["id"]: "user"}

        data = {}, {}, store.CatalogSections({})
        with patch.object(store, "installed_apps", side_effect=delayed) as listing, \
                patch.object(self.shop, "read_catalog_data", return_value=data):
            self.shop.refresh_installed()
            self.until(entered.is_set)
            self.shop.jobs_changed([self.job("cancelled", updated=time.time() - 300)])
            self.shop.start_catalog()
            self.until(lambda: self.shop.ready)
            self.assertEqual(self.shop.inventory, "checking")
            release.set()
            self.until(lambda: not self.shop.installed_running)
            self.assertEqual(listing.call_count, 1)
            self.assertEqual(self.shop.installed, {APP["id"]: "user"})
            self.shop.reload()
            self.until(lambda: not self.shop.loading and not self.shop.installed_running)
            self.assertEqual(listing.call_count, 2)

    def test_completion_during_first_listing_still_refreshes_from_first_queue_snapshot(self):
        release = self.event()

        def delayed(*args, **kwargs):
            release.wait(3)
            return {}

        with patch.object(store, "installed_apps", side_effect=delayed) as listing:
            self.shop.refresh_installed()
            self.shop.jobs_changed([self.job("done", updated=time.time())])
            release.set()
            self.until(lambda: not self.shop.installed_running)
            self.assertEqual(listing.call_count, 2)

    def test_unavailable_threads_leave_both_listings_retryable(self):
        with patch.object(threading.Thread, "start", side_effect=RuntimeError("busy")):
            self.shop.start_catalog()
            self.until(lambda: not self.shop.windows_read.pending_read)
            self.assertTrue(self.shop.ready)
            self.assertFalse(self.shop.loading or self.shop.installed_running)
            self.assertEqual(self.shop.inventory, "unavailable")
        data = {}, {}, store.CatalogSections({})
        with patch.object(store, "installed_apps", return_value={}) as listing, \
                patch.object(self.shop, "read_catalog_data", return_value=data) as parse:
            self.shop.reload()
            self.until(lambda: not self.shop.loading and not self.shop.installed_running)
            self.assertEqual(self.shop.inventory, "")
            listing.assert_called_once()
            parse.assert_called_once()

    def test_damaged_metadata_releases_loading_and_permits_a_clean_retry(self):
        directory = Path(self.tmp.name)
        (directory / "appstream.xml").touch()
        blocklist = directory / "blocklist"
        blocklist.write_bytes(b"\xff")
        app = dict(APP, summary="", keywords=[], screenshots=[], icon="", verified=False,
                   released=0, categories=["Utility"], launch=APP["id"] + ".desktop")
        read = store.blocklist
        with patch.object(store, "CATALOGS", (directory,)), \
                patch.object(store, "blocklist", side_effect=lambda: read(blocklist)), \
                patch.object(store, "installed_apps", return_value={}), \
                patch.object(store, "combined_catalog", return_value={APP["id"]: app}) as parse, \
                patch.object(store, "popular", return_value={}), patch.object(subprocess, "run"):
            self.shop.start_catalog()
            self.until(lambda: self.shop.ready and not self.shop.loading)
            parse.assert_not_called()
            self.assertFalse(self.shop.apps)
            blocklist.write_text("")
            self.shop.reload()
            self.until(lambda: not self.shop.loading)
            self.assertEqual(list(self.shop.apps), [APP["id"]])
            parse.assert_called_once()

    def test_installed_info_requires_the_exact_ref_and_a_complete_reply_for_repair(self):
        ref = APP["ref"]
        meta = "[Application]\nname=org.example.Paint\n[Context]\nshared=network;\n"
        line = f"{ref} flathub 53000000\n{meta}"
        complete = store.installed_facts(line, ref)
        self.assertTrue(complete["canRepair"])
        self.assertTrue(complete["known"])
        self.assertEqual(complete["reach"], ["network"])
        self.assertTrue(complete["installed"])
        commented = line.replace("[Application]", "# Info\n[Application]").replace("\n", "\r\n")
        self.assertEqual(store.installed_facts(commented, ref), complete)
        other = store.installed_facts(line.replace("flathub", "other"), ref)
        self.assertTrue(other["known"])
        self.assertFalse(other["canRepair"])
        for malformed in ("", line.replace("stable", "test"), line.splitlines()[0],
                          line.replace("name=org.example.Paint", "name=org.example.Other"),
                          line.replace(meta, "[Application]\n"),
                          line.replace("53000000", "-1"), line.replace("53000000", str(1 << 63))):
            self.assertFalse(store.installed_facts(malformed, ref)["known"])
            self.assertFalse(store.installed_facts(malformed, ref)["canRepair"])

    def test_details_coalesce_and_cancel_only_the_superseded_flatpak_read(self):
        folder = Path(self.tmp.name)
        command = folder / "flatpak"
        log = folder / "requests"
        command.write_text("""#!/bin/sh
echo "$@" >> "$TRACE"
if [ "$1" = remote-info ]; then exec sleep 15; fi
printf '%s flathub 1000000\\n[Application]\\nname=org.example.Paint\\n[Context]\\nshared=network;\\n' "$3"
""")
        command.chmod(0o755)
        ident = APP["id"]
        self.shop.apps = {ident: APP}
        received = []
        self.shop.facts.connect(lambda i, facts: received.append((i, facts)))
        with patch.dict(os.environ, PATH=str(folder) + os.pathsep + os.environ["PATH"], TRACE=str(log)):
            self.shop.learn(ident)
            self.until(lambda: log.exists() and log.read_text())
            remote = self.shop.fact_process
            self.shop.learn(ident)
            self.assertIs(self.shop.fact_process, remote)
            self.shop.installed[ident] = "user"
            self.shop.learn(ident)
            self.until(lambda: bool(received))
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0][0], ident)
            self.assertTrue(received[0][1]["canRepair"])
            self.assertEqual(log.read_text().splitlines(), [
                f"remote-info --system flathub {APP['ref']} --show-metadata",
                f"info --user {APP['ref']} --show-ref --show-origin --show-size --show-metadata"])
            self.shop.installed.clear()
            self.shop.learn(ident)
            self.until(lambda: len(log.read_text().splitlines()) == 3)
            self.shop.cancelFacts()
            self.wait(50)
            self.assertIsNone(self.shop.fact_process)
            self.assertEqual(len(received), 1)

    def test_remote_details_use_the_install_destination_even_with_two_remotes(self):
        folder = Path(self.tmp.name)
        command = folder / "flatpak"
        command.write_text("""#!/bin/sh
[ "$1 $2 $3 $4" = "remote-info --system flathub $REF" ] || exit 1
if [ "$5" = "--show-metadata" ]; then
    printf '[Application]\\nname=org.example.Paint\\n[Context]\\nshared=network;\\n'
elif [ "$LC_ALL" = C.UTF-8 ] && [ "$LANGUAGE" = C ]; then
    printf ' Download: 10 MB\\n Installed: 24 MB\\n'
else
    exit 1
fi
""")
        command.chmod(0o755)
        self.shop.apps = {APP["id"]: APP}
        received = []
        self.shop.facts.connect(lambda i, facts: received.append(facts))
        with patch.dict(os.environ, PATH=str(folder), REF=APP["ref"], LANGUAGE="sv"):
            self.shop.learn(APP["id"])
            self.until(lambda: bool(received))
            self.assertEqual(os.environ["LANGUAGE"], "sv")
        self.assertEqual(received, [dict(known=True, canRepair=False, reach=["network"],
                                         download="10 MB", installed="24 MB")])

    def test_failed_info_command_never_enables_repair_even_with_partial_output(self):
        folder = Path(self.tmp.name)
        command = folder / "flatpak"
        command.write_text("#!/bin/sh\necho \"$3 flathub 42\"\necho '[Application]'\nexit 1\n")
        command.chmod(0o755)
        ident = APP["id"]
        self.shop.apps = {ident: APP}
        self.shop.installed[ident] = "system"
        received = []
        self.shop.facts.connect(lambda i, facts: received.append(facts))
        with patch.dict(os.environ, PATH=str(folder)):
            self.shop.learn(ident)
            self.until(lambda: len(received) == 1)
            command.unlink()
            self.shop.learn(ident)
            self.until(lambda: len(received) == 2)
        self.assertFalse(any(f["known"] or f["canRepair"] for f in received))

    def test_cached_rankings_apply_before_the_first_shelf_and_skip_fetch_when_current(self):
        apps = {}
        for name in ("Apple", "Zebra"):
            key = "org.example." + name
            apps[key] = dict(APP, id=key, name=name, summary="", keywords=[], screenshots=[], icon="",
                             verified=False, released=0, categories=["Utility"], launch=key + ".desktop")
        initial = {"org.example.Zebra": 42}
        orders = []
        self.shop.loaded.connect(lambda: orders.append(
            [app["name"] for app in self.shop.section("tools", "popular", "", False)["apps"]]))
        data = apps, store.search_texts(apps), store.CatalogSections(apps)
        with patch.object(self.shop, "read_catalog_data", return_value=data), \
                patch.object(store, "saved_popularity", return_value=(initial, True)), \
                patch.dict("sys.modules", {"xml.etree.ElementTree": None}), \
                patch.object(store, "popular") as fetch:
            self.shop.load()
            fetch.assert_not_called()
        self.assertEqual(orders, [["Zebra", "Apple"]])

    def test_slow_ranking_refresh_cannot_delay_browsing_or_duplicate_an_update(self):
        entered, release = self.event(), self.event()
        app = dict(APP, summary="", keywords=[], screenshots=[], icon="", verified=False,
                   released=0, categories=["Utility"], launch=APP["id"] + ".desktop")
        apps = {APP["id"]: app}
        initial, newer = {APP["id"]: 3}, {APP["id"]: 8}
        seen = []
        self.shop.loaded.connect(lambda: seen.append(self.shop.popular))

        def delayed():
            entered.set()
            release.wait(5)
            return newer

        data = apps, store.search_texts(apps), store.CatalogSections(apps)
        with patch.object(self.shop, "read_catalog_data", return_value=data), \
                patch.object(store, "saved_popularity", return_value=(initial, False)), \
                patch.object(store, "popular", side_effect=delayed) as fetch:
            worker = threading.Thread(target=self.shop.load)
            self.threads.append(worker)
            worker.start()
            self.until(lambda: entered.is_set() and self.shop.ready)
            self.assertEqual(seen, [initial])
            self.shop.load(refresh=True)
            self.assertEqual(seen, [initial, initial])
            self.assertEqual(fetch.call_count, 1)
            release.set()
            self.until(lambda: self.shop.popular == newer)
            self.assertEqual(seen, [initial, initial, newer])
        with patch.object(self.shop, "read_catalog_data", return_value=data), \
                patch.object(store, "saved_popularity", return_value=(initial, False)), \
                patch.object(store, "popular", return_value=initial):
            self.shop.load(refresh=True)
        self.assertEqual(seen, [initial, initial, newer, newer])

    def test_refreshed_catalog_replaces_the_searchable_names(self):
        folder = Path(self.tmp.name)
        (folder / "appstream.xml").touch()
        app = dict(APP, name="Étoile", summary="", keywords=[], screenshots=[], icon="",
                   verified=False, released=0, categories=[], launch=APP["id"] + ".desktop")
        catalogs = [{APP["id"]: app}, {APP["id"]: dict(app, name="Stern")}]
        with patch.object(store, "CATALOGS", (folder,)), \
                patch.object(store, "combined_catalog", side_effect=catalogs), \
                patch.object(store, "popular", return_value={}), \
                patch.object(self.shop, "read_installed", return_value={}):
            for old, new in (("Stern", "etoile"), ("etoile", "Stern")):
                worker = threading.Thread(target=self.shop.load)
                self.threads.append(worker)
                worker.start()
                self.until(lambda: bool(self.shop.find(new)["apps"]))
                self.assertEqual(self.shop.find(old)["apps"], [])
                self.assertEqual([a["id"] for a in self.shop.find(new)["apps"]], [APP["id"]])
                worker.join(2)

    def test_slow_initial_listing_does_not_block_browsing_or_undo_a_newer_install(self):
        entered, release = self.event(), self.event()
        directory = Path(self.tmp.name) / "catalog"
        directory.mkdir()
        (directory / "appstream.xml").touch()
        reads = []

        def read(**kwargs):
            reads.append(True)
            if len(reads) == 1:
                entered.set(); release.wait(3)
                return {"org.example.Old": "system"}
            return {APP["id"]: "user"}

        app = dict(APP, summary="", keywords=[], screenshots=[], icon="", verified=False,
                   released=0, categories=[], launch=APP["id"] + ".desktop")
        with patch.object(store, "installed_apps", side_effect=read), \
                patch.object(store, "CATALOGS", (directory,)), \
                patch.object(store, "combined_catalog", return_value={APP["id"]: app}), \
                patch.object(store, "popular", return_value={}):
            self.shop.start_catalog()
            self.until(entered.is_set)
            self.until(lambda: self.shop.ready)
            self.assertTrue(self.shop.installed_running)
            self.assertEqual(self.shop.find("Paint")["apps"][0]["state"], "checking")
            self.assertEqual(self.shop.section("installed", "name", "", False)["inventory"], "checking")
            with patch.object(self.shop.queue, "submit") as submit:
                self.shop.install(APP["id"])
                self.shop.remove(APP["id"])
                submit.assert_not_called()
            self.shop.jobs_changed([self.job()])
            self.shop.jobs_changed([self.job("done")])
            self.assertEqual(self.shop.installed, {APP["id"]: "user"})
            release.set()
            self.until(lambda: not self.shop.installed_running)
        self.assertEqual(len(reads), 2)
        self.assertEqual(self.shop.installed, {APP["id"]: "user"})
        self.assertEqual(self.shop.inventory, "")

    def test_failed_first_listing_can_be_rechecked_without_reloading_the_catalog(self):
        directory = Path(self.tmp.name)
        (directory / "appstream.xml").touch()
        with patch.object(store, "installed_apps", side_effect=[OSError(), {}]) as listing, \
                patch.object(store, "CATALOGS", (directory,)), \
                patch.object(store, "combined_catalog", return_value={}) as parse:
            self.shop.start_catalog()
            self.until(lambda: self.shop.ready and not self.shop.installed_running)
            self.assertEqual(self.shop.inventory, "unavailable")
            self.assertIsNone(self.shop.counts()["installed"])
            self.shop.checkInstalled()
            self.shop.checkInstalled()
            self.assertEqual(self.shop.inventory, "checking")
            self.until(lambda: not self.shop.installed_running)
            self.assertEqual(self.shop.inventory, "")
            self.assertEqual(self.shop.counts()["installed"], 0)
            self.assertEqual(listing.call_count, 2)
            parse.assert_called_once()

    def test_confirmed_removal_is_immediate_but_old_history_is_not_replayed(self):
        with patch.object(store, "installed_apps", return_value={APP["id"]: "user"}):
            self.shop.jobs_changed([dict(self.job("done"), action="remove")])
            self.until(lambda: not self.shop.installed_running)
        self.assertEqual(self.shop.installed, {APP["id"]: "user"})
        with patch.object(store, "installed_apps", side_effect=OSError("offline")):
            self.shop.jobs_changed([dict(self.job(), action="remove")])
            self.shop.jobs_changed([dict(self.job("done"), action="remove")])
            self.assertEqual(self.shop.state(APP["id"]), "get")
            self.until(lambda: not self.shop.installed_running)
        self.assertEqual(self.shop.installed, {})
