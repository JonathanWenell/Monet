"""Rendered Store keys, image-viewer focus and restored-window bounds."""
import gettext
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from tests import test_settings_navigation as navigation
from tests import test_settings_feedback as feedback

ROOT = Path(__file__).resolve().parents[1]
QT = navigation.QT
if QT:
    from PySide6.QtCore import QObject, QMetaObject, QSettings, QUrl, Qt, Q_ARG, Signal, Slot
    from PySide6.QtGui import QAccessible, QDesktopServices, QFontDatabase, QImage
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtTest import QTest

    class Shop(QObject):
        launchResult = Signal(str, str, int)
        windowsChecked = Signal(str)
        installerReady = Signal("QVariant")
        installerFinished = Signal(str)
        loaded = Signal(); changed = Signal(str, bool, str); progress = Signal(str, float)
        installedChanged = Signal()
        localChanged = Signal()
        fusionFinished = Signal(str)
        facts = Signal(str, "QVariant"); wanted = Signal(str)
        jobsChanged = Signal("QVariant"); queueProblem = Signal(str)

        def __init__(self, image):
            super().__init__(); self.actions = []; self.queries = []
            self.featured = None
            self.home_reads = 0
            self.apps = [dict(id="org.example.Fixture" + str(i), name="Fixture " + str(i),
                              summary="A controlled app for native Store navigation.", developer="Fixture",
                              section="tools", state="get", icon=image, picture=image, released=0,
                              screenshots=[dict(image=image, thumb=image, caption="Controlled screenshot")])
                         for i in range(12)]

        @Slot(result="QVariant")
        def updatedHome(self):
            self.home_reads += 1
            return dict(rows=getattr(self, "rooms", [dict(id="everyday", apps=self.apps[:3])]),
                        today=self.featured, top=self.apps[:getattr(self, "ranks", 3)],
                        fresh=getattr(self, "fresh", []))
        @Slot(result="QVariant")
        def counts(self):
            size = getattr(self, "catalogSize", len(self.apps))
            return dict(tools=size, games=size, installed=sum(a["state"] == "installed" for a in self.apps))
        @Slot()
        def reload(self): self.actions.append(("catalog", "retry"))
        @Slot(result="QVariant")
        def windows(self): return getattr(self, "windowsApps", [])
        @Slot()
        def refreshLocal(self): pass
        @Slot()
        def cancelFusionOpen(self): pass
        @Slot(str)
        def openWindows(self, ident): self.actions.append((ident, "windows"))
        @Slot(str, str, str, bool, result="QVariant")
        def section(self, section, order, kind, checked):
            self.queries.append((section, order, kind, checked))
            return dict(apps=self.apps, kinds=[], inventory=getattr(self, "inventory", ""))
        @Slot()
        def checkInstalled(self):
            self.actions.append(("installed", "check"))
        @Slot(str, result="QVariant")
        def app(self, ident): return next((app for app in self.apps if app["id"] == ident), None)
        @Slot(str, result="QVariant")
        def find(self, query):
            if query == "Autodesk Fusion":
                return dict(apps=[], windows=[], instead=dict(name=query, apps=self.apps[:1], fusion=True,
                            bottles=self.apps[0]["state"] if self.apps else "", fusionLauncher=getattr(self, "launcher", ""),
                            fusionChecking=getattr(self, "checking", False), fusionError=getattr(self, "failed", False),
                            fusionOptions=getattr(self, "fusionOptions", {}),
                            fusionSetup=getattr(self, "review", "")))
            return dict(apps=self.apps, windows=self.windows(), instead=None)
        @Slot(str)
        def prepareInstaller(self, value):
            from tests.test_store_downloads import store
            if hasattr(self, "pendingReads"):
                self.pendingReads.append(value)
                return
            self.installerReady.emit(store.installer(value, {a["id"]: dict(a, ref="app/" + a["id"] + "/x86_64/stable") for a in self.apps}))
        @Slot(str, result=bool)
        def localReview(self, value):
            from tests.test_store_downloads import store
            return store.local_review(value)
        @Slot()
        def discardInstaller(self): pass
        @Slot()
        def cancelWindowsCheck(self): pass
        @Slot()
        def checkWindows(self): self.windowsChecked.emit("no-windows")
        @Slot(str)
        def submitInstaller(self, action):
            self.actions.append(("continue", "installer"))
            self.installerFinished.emit("started")
        @Slot(str)
        def learn(self, ident): self.lastLearned = ident
        @Slot()
        def cancelFacts(self): self.factsCancelled = True
        @Slot(str)
        def install(self, ident): self.actions.append((ident, "install"))
        @Slot(str)
        def open(self, ident): self.actions.append((ident, "open"))
        @Slot(str, bool, int, int, int)
        def finishFusion(self, reviewed, browser, dpi, web, dedicated):
            self.dedicated = dedicated
            self.display = (dpi, web)
            self.actions.append((reviewed, browser))
        @Slot(str, result=bool)
        @Slot(str, bool, result=bool)
        def openFusion(self, entry, second=False):
            if entry != self.launcher:
                return False
            self.actions.append((entry, "second" if second else "open"))
            return True
        @Slot(str)
        def remove(self, ident): self.actions.append((ident, "remove"))
        @Slot(str, str)
        def downloadAction(self, ident, action): self.actions.append((ident, action))
        @Slot()
        def poll(self): pass


@unittest.skipUnless(QT, "requires PySide6 and Kirigami")
class StoreWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        navigation.SettingsNavigation.setUpClass.__func__(cls)
        cls.app.setApplicationName("store-navigation")

    @classmethod
    def tearDownClass(cls):
        navigation.SettingsNavigation.tearDownClass.__func__(cls)

    item = navigation.SettingsNavigation.item
    wait_for = navigation.SettingsNavigation.wait_for
    capture = navigation.SettingsNavigation.capture
    assert_visible_in = navigation.SettingsNavigation.assert_visible_in

    def open_window(self, first='tools', *, loaded=True):
        language = os.environ.get("MONET_SETTINGS_TEST_LANGUAGE", "en")
        words = gettext.translation("monet", localedir=str(ROOT / "linux/share/locale"),
                                    languages=[language], fallback=language == "en")
        translation = patch.object(self.games, "WORDS", words)
        translation.start(); self.addCleanup(translation.stop)
        settings = QSettings(); settings.clear()
        if "restored_geometry" in self._testMethodName:
            settings.setValue("Store/windowWidth", 3000)
            settings.setValue("Store/windowHeight", 2000)
        settings.sync()
        self.temporary = tempfile.TemporaryDirectory(prefix="monet-store-navigation-")
        self.addCleanup(self.temporary.cleanup)
        path = Path(self.temporary.name) / "screenshot.png"
        image = QImage(320, 180, QImage.Format_RGB32); image.fill(0xff376f68); self.assertTrue(image.save(str(path)))
        self.image = path.as_uri(); self.shop = Shop(self.image)
        self.engine = QQmlApplicationEngine(); self.words = self.games.Words(); self.helper = feedback.FakeHelper()
        self.area = self.games.WindowArea()
        self.activity = self.games.WindowActivity()
        self.errors = []; self.engine.warnings.connect(lambda errors: self.errors.extend(e.toString() for e in errors))
        context = self.engine.rootContext(); context.setContextObject(self.words)
        for name, value in dict(shop=self.shop, helper=self.helper, windowArea=self.area, windowActivity=self.activity,
                                firstPage=first, blurBehind=False,
                                banners=(ROOT / "linux/share/monet/store").as_uri() + "/",
                                art=(ROOT / "linux/share/monet/settings").as_uri() + "/",
                                brush=(ROOT / "linux/share/monet/textures/brush.png").as_uri()).items():
            context.setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "linux/share/monet/store-app/Store.qml")))
        self.assertTrue(self.engine.rootObjects(), self.errors)
        self.window = self.engine.rootObjects()[0]
        self.area.watch(self.window)
        self.activity.watch(self.window)
        if loaded:
            self.shop.loaded.emit()
        QTest.qWait(100)
        if os.environ.get("QT_SCALE_FACTOR"):
            self.assertAlmostEqual(self.window.devicePixelRatio(), float(os.environ["QT_SCALE_FACTOR"]), places=2)
        if os.environ.get("MONET_TEST_REQUIRE_FONTS"):
            self.assertIn("Inter", QFontDatabase.families())
            self.assertIn("Fraunces 72pt SuperSoft", QFontDatabase.families())
        if os.environ.get("MONET_TEST_REDUCED_MOTION"):
            self.assertGreaterEqual(self.window.property("speed"), 0)
            self.assertLessEqual(self.window.property("speed"), 1 / 200)

    def tearDown(self):
        if not hasattr(self, "window"):
            return
        self.window.close(); self.engine.deleteLater(); QTest.qWait(10)
        self.assertFalse(self.errors, "\n".join(self.errors))


class StoreNavigation(StoreWindow):
    def setUp(self):
        # Other Store fixtures also borrow this setup method.
        StoreWindow.open_window(self)

    def open_app(self):
        ident = self.shop.apps[0]["id"]
        self.assertTrue(QMetaObject.invokeMethod(self.window, "openApp", Q_ARG("QVariant", ident)))
        QTest.qWait(80)
        self.assertEqual(self.window.property("pageId"), ident)
        return ident

    def test_recheck_keeps_warning_until_success_even_for_an_empty_list(self):
        self.shop.queueProblem.emit("storage")
        self.assertEqual(self.window.property("section"), "downloads")
        self.assertTrue(self.window.property("queueIssue"))
        self.assertTrue(QMetaObject.invokeMethod(self.item("storeDownloads"), "recheck"))
        self.assertTrue(self.window.property("queueIssue"))
        self.shop.queueProblem.emit("")
        self.assertEqual(self.window.property("queueIssue"), "")
        self.assertEqual(self.window.property("section"), "downloads")

    def test_compact_sections_leave_space_for_cards_and_keep_keyboard_access(self):
        from PySide6.QtCore import QPointF
        # A late Wayland configure can otherwise restore the previous width
        # between the resize and the first compact layout.
        self.wait_for(self.window.isExposed)
        self.window.setMinimumWidth(420)
        self.window.setMaximumWidth(425)
        self.window.resize(425, self.window.height())
        self.wait_for(lambda: self.window.property("compact"))
        nav = self.item("storeNavigation")
        games = self.item("storeSection-games")
        self.wait_for(lambda: nav.width() < 60)
        shelf = self.item("storeShelf")
        self.assertGreaterEqual(shelf.width(), 300)
        for name in ("storeOpenInstaller", "storeSearch"):
            control = self.item(name)
            self.assertTrue(control.isVisible())
            self.assertGreater(control.width(), 60)
            self.assertLessEqual(control.mapToScene(QPointF(0, control.height())).y(),
                                 shelf.mapToScene(QPointF()).y())
        self.assertTrue(QAccessible.queryAccessibleInterface(games).text(QAccessible.Name))
        games.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("section") == "games")
        if self.window.property("availableWidth") >= 750:
            self.window.setMaximumWidth(720)
            self.window.setMinimumWidth(720)
            self.window.resize(720, self.window.height())
            self.wait_for(lambda: nav.width() > 200)
            self.assertTrue(games.hasActiveFocus())

    def test_restored_geometry_fits_the_available_screen(self):
        self.engine.rootContext().setContextProperty("windowArea", None)
        QTest.qWait(20)
        self.assertGreater(self.window.property("availableWidth"), 0)
        self.assertGreater(self.window.property("availableHeight"), 0)
        self.engine.rootContext().setContextProperty("windowArea", self.area)
        area = self.window.screen().availableGeometry()
        self.assertLessEqual(self.window.width(), area.width())
        self.assertLessEqual(self.window.height(), area.height())
        self.assertLessEqual(self.window.minimumWidth(), area.width())
        self.assertLessEqual(self.window.minimumHeight(), area.height())
        QTest.qWait(350)
        self.capture("store-fit")

    def test_keypad_enter_selects_sections_sort_and_checked_filter(self):
        section = self.item("storeSection-games"); section.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Enter); QTest.qWait(30)
        self.assertEqual(self.window.property("section"), "games")
        order = self.item("storeOrder-name"); order.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Enter); QTest.qWait(30)
        self.assertEqual(self.window.property("order"), "name")
        checked = self.item("storeCheckedFilter"); checked.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Enter); QTest.qWait(30)
        self.assertTrue(self.window.property("checkedOnly"))
        self.assertTrue(checked.hasActiveFocus())

    def test_opening_again_restores_maximized_and_preserves_the_requested_page(self):
        from PySide6.QtGui import QWindow
        self.assertTrue(self.window.title())
        self.assertFalse(self.item("windowTitleLabel").isVisible())
        self.assertTrue(self.item("windowClose").isVisible())
        self.window.showMaximized()
        QTest.qWait(30)
        self.window.showMinimized()
        QTest.qWait(30)
        self.shop.wanted.emit("games")
        QTest.qWait(30)
        self.assertEqual(self.window.visibility(), QWindow.Maximized)
        self.assertEqual(self.window.property("section"), "games")

    def test_a_normal_window_that_fits_keeps_its_chosen_size(self):
        width, height = self.window.property("availableWidth") - 8, self.window.property("availableHeight") - 8
        self.window.resize(width, height)
        QMetaObject.invokeMethod(self.window, "fitAvailableScreen")
        QTest.qWait(50)
        self.assertEqual((self.window.width(), self.window.height()), (width, height))

    def test_search_is_in_the_sidebar_tab_order(self):
        first_section = self.item("storeSection-home")
        first_section.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Backtab)
        self.assertTrue(self.item("storeSearch").hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Tab)
        self.assertTrue(first_section.hasActiveFocus())

    def test_standalone_downloads_settle_before_show_and_never_run_on_escape(self):
        from tests.test_store_downloads import store
        from PySide6.QtQuick import QQuickItem
        for name in ("Utility.exe", "SpotifySetup.exe", "EpicInstaller-18.2.0-fortnite.msi", "MediaCreationTool.exe"):
            with self.subTest(name=name), patch.object(store.shutil, "which", return_value="/usr/bin/umu-run"), \
                    patch.object(store.subprocess, "Popen") as start:
                file = Path(self.temporary.name) / name
                file.write_bytes(b"fixture")
                review = store.review_type()()
                engine = QQmlApplicationEngine()
                engine.rootContext().setContextObject(self.words)
                engine.rootContext().setContextProperty("shop", review)
                engine.rootContext().setContextProperty("downloadUrl", file.as_uri())
                engine.load(QUrl.fromLocalFile(str(ROOT / "linux/share/monet/store-app/InstallerWindow.qml")))
                window = engine.rootObjects()[0]
                sizes = []
                window.visibleChanged.connect(lambda: sizes.append(window.size()))
                self.wait_for(window.isVisible)
                QTest.qWait(120)
                self.assertEqual(sizes[0], window.size())
                self.assertEqual(window.findChild(QQuickItem, "installerContinue").isVisible(),
                                 not name.startswith(("Epic", "MediaCreationTool")))
                self.assertEqual(window.findChild(QQuickItem, "installerAlternative").isVisible(),
                                 name != "Utility.exe")
                QTest.keyClick(window, Qt.Key_Escape)
                self.wait_for(lambda: not window.isVisible())
                start.assert_not_called()
                engine.deleteLater()
                QTest.qWait(10)

    def open_windows_review(self, path, *, options=False):
        from tests.test_store_downloads import store
        from PySide6.QtQuick import QQuickItem
        engine = QQmlApplicationEngine()
        self.addCleanup(engine.deleteLater)
        review = store.review_type()()
        review.setParent(engine)
        engine.warnings.connect(lambda errors: self.errors.extend(e.toString() for e in errors))
        context = engine.rootContext()
        context.setContextObject(self.words)
        context.setContextProperty("shop", review)
        context.setContextProperty("downloadUrl", path.as_uri())
        context.setContextProperty("downloadOptions", options)
        engine.load(QUrl.fromLocalFile(str(ROOT / "linux/share/monet/store-app/InstallerWindow.qml")))
        window = engine.rootObjects()[0]
        self.addCleanup(window.close)
        self.wait_for(window.isVisible)
        return window, review, lambda name: window.findChild(QQuickItem, "installer" + name)

    def windows_probe(self):
        # A real asynchronous child without loading user settings or touching Windows.
        from tests.test_store_downloads import store
        folder = Path(self.temporary.name)
        probe = folder / "monet-quick"
        probe.write_text("""#!/usr/bin/python3
import sys, json, time
from pathlib import Path
assert sys.argv[1] == "program-options" and len(sys.argv) == 4
if Path(sys.argv[2]).name.startswith("Slow"):
    time.sleep(.35)
status = "no-windows" if Path(sys.argv[2]).name.startswith("Missing") else "ok"
print(json.dumps({"path": sys.argv[2], "windows": status}))
""")
        probe.chmod(0o700)
        self.enterContext(patch.object(store, "LIBEXECDIR", str(folder)))
        self.enterContext(patch.object(store.shutil, "which", return_value="/usr/bin/umu-run"))
        return folder, self.enterContext(patch.object(store.subprocess, "Popen"))

    def test_two_windows_choices_use_their_own_files_and_restart_needs_a_click(self):
        from tests.test_store_downloads import store
        folder, launch = self.windows_probe()
        a = folder / "First & $quoted.exe"
        b = folder / "Other's copy.msi"
        a.write_bytes(b"first")
        b.write_bytes(b"second")
        first, one, left = self.open_windows_review(a)
        QMetaObject.invokeMethod(left("Options"), "clicked")
        second, two, right = self.open_windows_review(b, options=True)
        self.wait_for(lambda: left("Windows").isVisible() and right("Windows").isVisible())
        self.assertEqual(left("Name").property("text"), a.name)
        self.assertEqual(right("Name").property("text"), b.name)
        self.assertFalse(right("Windows").hasActiveFocus())
        launch.assert_not_called()
        QMetaObject.invokeMethod(left("Back"), "clicked")
        self.assertFalse(left("Windows").isVisible())
        self.assertTrue(left("Continue").isVisible())
        QMetaObject.invokeMethod(left("Continue"), "clicked")
        self.wait_for(lambda: not first.isVisible())
        self.assertTrue(second.isVisible())
        QMetaObject.invokeMethod(right("Windows"), "clicked")
        self.wait_for(lambda: not second.isVisible())
        self.assertEqual([c.args[0][1:] for c in launch.call_args_list],
                         [[cmd, str(file), ":".join(map(str, store.installer_revision(str(file))))]
                          for cmd, file in (("program-here", a), ("program-windows", b))])
        self.assertFalse(one.continueInstaller("monet"))
        self.assertFalse(two.continueInstaller("windows"))

    def test_missing_windows_opens_only_settings_and_back_revokes_the_check(self):
        folder, launch = self.windows_probe()
        path = folder / "Missing Windows.exe"
        path.write_bytes(b"fixture")
        window, review, item = self.open_windows_review(path, options=True)
        self.wait_for(lambda: item("Settings").isVisible())
        self.assertFalse(item("Windows").isVisible())
        QMetaObject.invokeMethod(item("Back"), "clicked")
        self.assertTrue(item("Continue").isVisible())
        self.assertFalse(review.windows_status)
        QMetaObject.invokeMethod(item("Options"), "clicked")
        self.wait_for(lambda: item("Settings").isVisible())
        launch.assert_not_called()
        QMetaObject.invokeMethod(item("Settings"), "clicked")
        self.wait_for(lambda: not window.isVisible())
        launch.assert_called_once_with([str(folder / "monet-settings"), "windows"], start_new_session=True)

    def test_slow_download_review_times_out_and_late_result_cannot_replace_retry(self):
        from tests.test_store_downloads import store
        folder, launch = self.windows_probe()
        path = folder / "Utility.exe"
        path.write_bytes(b"fixture")
        original = store.read_installer
        blocked, release, finished = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def delayed(value, apps):
            if not blocked.is_set():
                blocked.set()
                release.wait(5)
                finished.set()
                return value, None, {"kind": "invalid"}
            return original(value, apps)

        review_type = store.review_type()
        review_type.READ_TIMEOUT_MS = 500
        with patch.object(store, "review_type", return_value=review_type), patch.object(store, "read_installer", delayed):
            window, review, item = self.open_windows_review(path)
            self.assertTrue(blocked.is_set())
            self.assertFalse(finished.is_set())
            self.assertTrue(item("Cancel").isVisible())
            self.assertFalse(item("Continue").isVisible())
            self.wait_for(lambda: item("Retry").isVisible())
            self.assertIsNone(review.review)
            QMetaObject.invokeMethod(item("Retry"), "clicked")
            self.wait_for(lambda: item("Continue").isVisible())
            release.set()
            self.wait_for(finished.is_set)
            QTest.qWait(50)
            self.assertEqual(item("Name").property("text"), path.name)
            self.assertTrue(item("Continue").isVisible())
            QTest.keyClick(window, Qt.Key_Escape)
            self.wait_for(lambda: not window.isVisible())
        launch.assert_not_called()

    def test_escape_during_final_recheck_cannot_launch_after_the_window_closes(self):
        from tests.test_store_downloads import store
        folder, launch = self.windows_probe()
        path = folder / "Utility.exe"
        path.write_bytes(b"fixture")
        window, review, item = self.open_windows_review(path)
        original = store.read_installer
        started, release, finished = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def delayed(value, apps):
            started.set()
            release.wait(5)
            result = original(value, apps)
            finished.set()
            return result

        with patch.object(store, "read_installer", delayed):
            QMetaObject.invokeMethod(item("Continue"), "clicked")
            self.wait_for(started.is_set)
            self.assertFalse(item("Continue").isEnabled())
            QTest.keyClick(window, Qt.Key_Escape)
            self.wait_for(lambda: not window.isVisible())
            self.assertIsNone(review.review)
            self.assertFalse(finished.is_set())
            release.set()
            self.wait_for(finished.is_set)
            QTest.qWait(50)
        launch.assert_not_called()

    def test_replaced_download_needs_another_review_and_explicit_click(self):
        folder, launch = self.windows_probe()
        path = folder / "Utility.exe"
        path.write_bytes(b"fixture")
        window, review, item = self.open_windows_review(path)
        path.write_bytes(b"new copy")
        QMetaObject.invokeMethod(item("Continue"), "clicked")
        self.wait_for(lambda: item("Retry").isVisible())
        self.assertIsNone(review.review)
        QMetaObject.invokeMethod(item("Retry"), "clicked")
        self.wait_for(lambda: item("Continue").isVisible())
        launch.assert_not_called()
        QMetaObject.invokeMethod(item("Continue"), "clicked")
        self.wait_for(lambda: not window.isVisible())
        launch.assert_called_once()

    def test_unavailable_helper_and_wrong_file_reply_can_retry_without_launching(self):
        folder, launch = self.windows_probe()
        path = folder / "Setup.exe"
        path.write_bytes(b"fixture")
        probe = folder / "monet-quick"
        saved = probe.read_text()
        probe.unlink()
        window, review, item = self.open_windows_review(path, options=True)
        self.wait_for(lambda: item("Retry").isVisible())
        self.assertFalse(item("Windows").isVisible())
        probe.write_text(saved.replace('"path": sys.argv[2]', '"path": "Another.exe"'))
        probe.chmod(0o700)
        QMetaObject.invokeMethod(item("Retry"), "clicked")
        self.wait_for(lambda: item("Retry").isVisible())
        self.assertFalse(item("Windows").isVisible())
        probe.write_text(saved)
        QMetaObject.invokeMethod(item("Retry"), "clicked")
        self.wait_for(lambda: item("Windows").isVisible())
        window.close()
        self.assertFalse(review.continueInstaller("windows"))
        launch.assert_not_called()

    def test_changed_windows_file_needs_a_new_review_and_escape_discards_pending_probe(self):
        folder, launch = self.windows_probe()
        path = folder / "Slow installer.exe"
        path.write_bytes(b"original")
        window, review, item = self.open_windows_review(path, options=True)
        self.wait_for(lambda: review.probe is not None)
        path.write_bytes(b"replaced")
        self.wait_for(lambda: item("Retry").isVisible())
        self.assertFalse(item("Windows").isVisible())
        self.assertFalse(item("Continue").isVisible())
        QMetaObject.invokeMethod(item("Retry"), "clicked")
        self.wait_for(lambda: item("Continue").isVisible())
        self.assertFalse(item("Windows").isVisible())
        QMetaObject.invokeMethod(item("Options"), "clicked")
        self.wait_for(lambda: review.probe is not None)
        QTest.keyClick(window, Qt.Key_Escape)
        self.wait_for(lambda: not window.isVisible())
        QTest.qWait(100)
        self.assertFalse(review.continueInstaller("monet"))
        self.assertIsNone(review.probe)
        launch.assert_not_called()

    def test_installer_review_fusion_options_and_escape(self):
        self.assertTrue(self.item("storeOpenInstaller").isVisible())
        file = Path(self.temporary.name) / "Fusion Client Downloader.exe"
        file.write_bytes(b"fixture")
        self.shop.wanted.emit(file.as_uri())
        self.wait_for(lambda: self.item("installerCancel").hasActiveFocus())
        self.capture("fusion-installer")
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: not self.item("installerCancel").isVisible())
        self.assertFalse(self.shop.actions)
        self.shop.wanted.emit(str(file))
        self.wait_for(lambda: self.item("installerAlternative").isVisible())
        self.item("installerAlternative").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("query") == "Autodesk Fusion")
        self.wait_for(lambda: self.item("fusionDownload").isVisible())
        QTest.qWait(150)
        self.capture("fusion-options")
        for name in ("fusionDownload", "fusionOnline", "fusionBottles"):
            self.assertTrue(self.item(name).isVisible())
        urls = []
        class Browser(QObject):
            @Slot(QUrl)
            def receive(self, url):
                urls.append(bytes(url.toEncoded()).decode())
        browser = Browser()
        QDesktopServices.setUrlHandler("https", browser, "receive")
        try:
            for name in ("fusionDownload", "fusionOnline"):
                self.item(name).forceActiveFocus()
                QTest.keyClick(self.window, Qt.Key_Return)
            self.assertEqual(urls, [
                "https://dl.appstreaming.autodesk.com/production/installers/Fusion%20Client%20Downloader.exe",
                "https://fusion.online.autodesk.com/"])
        finally:
            QDesktopServices.unsetUrlHandler("https")
        self.assertFalse(self.shop.actions)

    def test_open_ref_in_running_store_requires_install_click(self):
        ident = self.shop.apps[0]["id"]
        ref = Path(self.temporary.name) / "Hämtat #1.flatpakref"
        ref.write_text(f"[Flatpak Ref]\nName={ident}\nBranch=stable\nUrl=https://dl.flathub.org/repo/\n")
        self.shop.wanted.emit(ref.as_uri())
        self.wait_for(lambda: self.window.property("pageId") == ident)
        self.assertFalse(self.shop.actions)

    def test_new_reviews_keep_focus_and_wait_for_the_previous_file(self):
        first, second = (Path(self.temporary.name) / name for name in ("One.exe", "Two.msi"))
        for path in (first, second):
            path.write_bytes(b"fixture")
        ident = self.shop.apps[0]["id"]
        QMetaObject.invokeMethod(self.window, "openApp", Q_ARG("QVariant", ident))
        self.shop.wanted.emit(first.as_uri())
        self.shop.wanted.emit(first.as_uri())
        self.shop.wanted.emit(second.as_uri())
        self.shop.wanted.emit(second.as_uri())
        QTest.qWait(160)  # App-page focus and the popup entrance have both run.
        close = self.item("installerCancel")
        self.assertTrue(close.hasActiveFocus())
        self.assertEqual(self.item("installerName").property("text"), first.name)
        self.assertFalse(self.item("storeSearch").isEnabled())
        QTest.keyClick(self.window, Qt.Key_Left, Qt.AltModifier)
        self.assertEqual(self.window.property("pageId"), ident)
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: self.item("installerName").property("text") == second.name and close.hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: not close.isVisible())
        QTest.qWait(50)
        self.assertTrue(self.item("storeSearch").isEnabled())
        self.assertFalse(self.shop.actions)

    def test_new_file_does_not_cover_fusion_setup_or_inherit_its_confirmation(self):
        self.shop.review = "reviewed"
        self.window.setProperty("query", "Autodesk Fusion")
        self.wait_for(lambda: self.item("fusionFinish").isVisible())
        self.item("fusionFinish").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.item("fusionSetupClose").hasActiveFocus())
        path = Path(self.temporary.name) / "Other.exe"
        path.write_bytes(b"fixture")
        self.shop.wanted.emit(path.as_uri())
        self.assertIsNone(self.window.findChild(QObject, "installerReview"))
        self.assertTrue(self.item("fusionSetupClose").hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: self.window.findChild(QObject, "installerReview") is not None)
        self.wait_for(lambda: self.item("installerCancel").hasActiveFocus())
        self.assertFalse(self.item("fusionSetupClose").isVisible())
        self.assertEqual(self.item("installerName").property("text"), path.name)
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: not self.item("installerCancel").isVisible())
        self.assertFalse(self.shop.actions)

    def test_fusion_can_open_bottles_as_soon_as_it_is_installed(self):
        self.window.setProperty("query", "Autodesk Fusion")
        QTest.qWait(100)
        self.assertFalse(self.item("fusionOpenBottles").isVisible())
        self.shop.apps[0]["state"] = "installed"
        self.shop.installedChanged.emit()
        self.wait_for(lambda: self.item("fusionOpenBottles").isVisible())
        self.item("fusionOpenBottles").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [("com.usebottles.bottles", "open")])

    def test_finish_fusion_requires_review_and_a_separate_browser_choice(self):
        self.shop.apps[0]["state"] = "installed"
        self.shop.review = "reviewed"
        self.window.setProperty("query", "Autodesk Fusion")
        self.wait_for(lambda: self.item("fusionFinish").isVisible())
        self.assertFalse(self.item("fusionDownload").isVisible())
        def click(name):
            self.item(name).forceActiveFocus()
            QTest.keyClick(self.window, Qt.Key_Return)
            QTest.qWait(20)
        click("fusionFinish")
        self.wait_for(lambda: self.item("fusionSetupClose").hasActiveFocus())
        self.assertFalse(self.item("fusionBrowserReturn").property("checked"))
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: not self.item("fusionSetupClose").isVisible())
        self.assertFalse(self.shop.actions)
        click("fusionFinish")
        self.wait_for(lambda: self.item("fusionSetupConfirm").isVisible())
        click("fusionSetupConfirm")
        self.assertEqual(self.shop.actions, [("reviewed", False)])
        self.shop.fusionFinished.emit("busy")
        self.wait_for(lambda: self.item("fusionSetupConfirm").isVisible())
        self.item("fusionBrowserReturn").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Space)
        click("fusionSetupConfirm")
        self.assertEqual(self.shop.actions[-1], ("reviewed", True))
        self.shop.review = ""
        self.shop.launcher = "monet-autodesk-fusion.desktop"
        self.shop.fusionFinished.emit("ready")
        self.wait_for(lambda: self.item("fusionLaunch").isVisible())
        self.assertFalse(self.item("fusionFinish").isVisible())
        self.assertFalse(self.item("fusionSecondWindow").isVisible())

    def test_second_window_requires_an_explicit_action_on_installed_fusion(self):
        self.shop.apps[0]["state"] = "installed"
        self.shop.launcher = "monet-autodesk-fusion.desktop"
        self.shop.fusionOptions = dict(installed=True)
        self.window.setProperty("query", "Autodesk Fusion")
        self.wait_for(lambda: self.item("fusionSecondWindow").isVisible())
        self.assertFalse(self.shop.actions)
        self.item("fusionSecondWindow").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [(self.shop.launcher, "second")])

    def test_fusion_display_settings_preserve_browser_choice(self):
        self.shop.apps[0]["state"] = "installed"
        self.shop.launcher = "monet-autodesk-fusion.desktop"
        self.shop.review = "reviewed"
        self.shop.fusionOptions = dict(installed=True, dpi=96, web=False, canWeb=True)
        self.window.setProperty("query", "Autodesk Fusion")
        self.wait_for(lambda: self.item("fusionFinish").isVisible())
        self.assertTrue(self.item("fusionLaunch").isVisible())
        self.item("fusionFinish").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.item("fusionSoftware").isVisible())
        help_text = self.item("fusionSoftwareHelp")
        self.assertTrue(help_text.isVisible())
        self.assertEqual(help_text.property("text"), self.games.WORDS.gettext(
            "This can increase CPU use. It only affects web content."))
        self.assertFalse(self.item("fusionBrowserReturn").isVisible())
        self.assertFalse(self.item("fusionDedicated").isVisible())
        scale = self.item("fusionScale")
        if self.window.devicePixelRatio() > 1:
            self.assertTrue(scale.isVisible())
            self.assertFalse(scale.property("checked"))
            scale.forceActiveFocus()
            QTest.keyClick(self.window, Qt.Key_Space)
        else:
            self.assertFalse(scale.isVisible())
        self.item("fusionSoftware").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Space)
        self.item("fusionSetupConfirm").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [("reviewed", False)])
        self.assertEqual(self.shop.display, (min(240, round(96 * self.window.devicePixelRatio()))
                                           if self.window.devicePixelRatio() > 1 else 0, 1))
        self.assertEqual(self.shop.dedicated, -1)

    def test_fusion_graphics_use_the_reviewed_choice_and_send_only_edits(self):
        self.shop.apps[0]["state"] = "installed"
        self.shop.launcher = "monet-autodesk-fusion.desktop"
        self.shop.review = "reviewed"
        for before, toggle, sent in ((True, True, 0), (False, True, 1), (False, False, -1)):
            self.shop.fusionOptions = dict(installed=True, dpi=96, web=True, canWeb=True, dedicated=before)
            self.window.setProperty("query", "Autodesk Fusion")
            self.shop.localChanged.emit()
            self.wait_for(lambda: self.item("fusionFinish").isVisible())
            self.item("fusionFinish").forceActiveFocus()
            QTest.keyClick(self.window, Qt.Key_Return)
            self.wait_for(lambda: self.item("fusionDedicated").isVisible())
            gpu = self.item("fusionDedicated")
            self.assertEqual(gpu.property("checked"), before)
            gpu.forceActiveFocus()
            if toggle:
                QTest.keyClick(self.window, Qt.Key_Space)
            self.item("fusionSetupConfirm").forceActiveFocus()
            QTest.keyClick(self.window, Qt.Key_Return)
            self.assertEqual(self.shop.dedicated, sent)
            self.assertEqual(self.shop.display[1], 1)
            self.shop.fusionFinished.emit("ready")
            self.item("fusionSetupClose").forceActiveFocus()
            QTest.keyClick(self.window, Qt.Key_Return)
            self.wait_for(lambda: not self.window.property("reviewing"))

    def test_fusion_automatic_graphics_preserves_manual_choice(self):
        self.shop.apps[0]["state"] = "installed"
        self.shop.launcher = "monet-autodesk-fusion.desktop"
        self.shop.review = "reviewed"
        for before, toggle, sent in ((False, True, 2), (True, False, -1), (True, True, 1)):
            self.shop.fusionOptions = dict(installed=True, dpi=96, dedicated=True, automatic=before)
            self.window.setProperty("query", "Autodesk Fusion")
            self.shop.localChanged.emit()
            self.wait_for(self.item("fusionFinish").isVisible)
            self.item("fusionFinish").forceActiveFocus()
            QTest.keyClick(self.window, Qt.Key_Return)
            auto = self.item("fusionAutomaticGraphics")
            self.wait_for(auto.isVisible)
            self.assertFalse(self.item("fusionSoftwareHelp").isVisible())
            manual = self.item("fusionDedicated")
            self.assertEqual(auto.property("checked"), before)
            self.assertEqual(manual.isVisible(), not before)
            auto.forceActiveFocus()
            if toggle:
                QTest.keyClick(self.window, Qt.Key_Space)
            self.assertTrue(manual.property("checked"))
            self.assertEqual(manual.isVisible(), sent == 1)
            self.item("fusionSetupConfirm").forceActiveFocus()
            QTest.keyClick(self.window, Qt.Key_Return)
            self.assertEqual(self.shop.dedicated, sent)
            self.shop.fusionFinished.emit("ready")
            self.item("fusionSetupClose").forceActiveFocus()
            QTest.keyClick(self.window, Qt.Key_Return)
            self.wait_for(lambda: not self.window.property("reviewing"))

    def test_suggested_app_controls_are_created_only_for_matching_searches(self):
        from tests.settings_support import visual_item
        self.assertIsNone(visual_item(self.window, "fusionDownload"))
        for _ in range(2):
            self.window.setProperty("query", "Autodesk Fusion")
            self.wait_for(lambda: self.item("fusionDownload").isVisible())
            self.assertGreater(self.item("fusionDownload").width(), 0)
            self.window.setProperty("query", "Paint")
            self.wait_for(lambda: visual_item(self.window, "fusionDownload") is None)
            self.assertGreater(self.item("storeResults").property("count"), 0)
        self.assertFalse(self.shop.actions)

    def test_forward_restores_the_focused_fusion_suggestion(self):
        # A visible Wayland window may still be waiting for keyboard focus.
        self.wait_for(self.window.isActive)
        self.shop.launcher = "bottles-CAD-AutodeskFusion.desktop"
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "games"))
        self.window.setProperty("query", "Autodesk Fusion")
        self.wait_for(lambda: self.item("fusionLaunch").isVisible())
        self.item("fusionLaunch").forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Left, Qt.AltModifier)
        self.wait_for(lambda: self.window.property("section") == "tools" and not self.window.property("query"))
        QTest.keyClick(self.window, Qt.Key_Right, Qt.AltModifier)
        self.wait_for(lambda: self.window.property("query") == "Autodesk Fusion")
        self.wait_for(lambda: self.item("fusionLaunch").hasActiveFocus())
        self.assertFalse(self.shop.actions)

    def test_fusion_check_and_retry_never_offer_a_second_install(self):
        self.shop.checking = True
        self.window.setProperty("query", "Autodesk Fusion")
        self.wait_for(lambda: self.item("fusionOnline").isVisible())
        self.assertFalse(self.item("fusionDownload").isVisible())
        self.assertFalse(self.item("fusionRetry").isVisible())
        self.shop.checking, self.shop.failed = False, True
        self.shop.localChanged.emit()
        self.wait_for(lambda: self.item("fusionRetry").isVisible())
        self.assertFalse(self.item("fusionDownload").isVisible())
        self.shop.failed = False
        self.shop.launcher = "monet-autodesk-fusion.desktop"
        self.item("fusionRetry").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Enter)
        self.wait_for(lambda: self.item("fusionLaunch").isVisible())
        self.assertFalse(self.item("fusionDownload").isVisible())
        self.assertEqual(self.shop.actions, [("installed", "check")])

    def test_installed_fusion_opens_from_search_and_recovers_if_removed(self):
        self.shop.apps[0]["state"] = "installed"
        self.shop.launcher = "bottles-CAD-AutodeskFusion.desktop"
        self.window.setProperty("query", "Autodesk Fusion")
        self.wait_for(lambda: self.item("fusionLaunch").isVisible())
        self.assertFalse(self.item("fusionDownload").isVisible())
        self.assertTrue(self.item("fusionOnline").isVisible())
        self.assertFalse(self.shop.actions)
        self.item("fusionLaunch").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [(self.shop.launcher, "open")])
        self.shop.launcher = ""
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.item("fusionDownload").isVisible())
        self.assertFalse(self.item("fusionLaunch").isVisible())
        self.assertEqual(len(self.shop.actions), 1)

    def test_image_escape_closes_only_the_image_and_restores_gallery_focus(self):
        ident = self.open_app(); gallery = self.item("storeScreenshotGallery")
        QTest.keyClick(self.window, Qt.Key_Tab); QTest.qWait(30)
        self.assertTrue(gallery.hasActiveFocus())
        self.assertTrue(self.item("storeScreenshotFocus").isVisible())
        self.assert_visible_in(gallery, self.item("storeAppPage"))
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("picture") == self.image)
        QTest.qWait(50); QTest.keyClick(self.window, Qt.Key_Escape); QTest.qWait(50)
        self.assertEqual(self.window.property("picture"), "")
        self.assertEqual(self.window.property("pageId"), ident)
        self.wait_for(gallery.hasActiveFocus)
        self.assert_visible_in(gallery, self.item("storeAppPage"))
        self.capture("store-gallery-focus")

    def test_image_keypad_enter_tab_find_and_close_stay_in_the_viewer(self):
        ident = self.open_app(); gallery = self.item("storeScreenshotGallery")
        QTest.keyClick(self.window, Qt.Key_Tab); QTest.qWait(30)
        self.assertTrue(gallery.hasActiveFocus())
        self.assert_visible_in(gallery, self.item("storeAppPage"))
        QTest.keyClick(self.window, Qt.Key_Enter)
        self.wait_for(lambda: self.window.property("picture") == self.image)
        close = self.item("storePictureClose")
        self.wait_for(close.hasActiveFocus)
        for key in (Qt.Key_Tab, Qt.Key_Backtab):
            QTest.keyClick(self.window, key); QTest.qWait(20)
            self.assertTrue(close.hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_F, Qt.ControlModifier); QTest.qWait(20)
        self.assertTrue(close.hasActiveFocus())
        self.capture("store-image-viewer")
        QTest.keyClick(self.window, Qt.Key_Enter); QTest.qWait(50)
        self.assertEqual(self.window.property("picture"), "")
        self.assertEqual(self.window.property("pageId"), ident)
        self.wait_for(gallery.hasActiveFocus)
        self.assert_visible_in(gallery, self.item("storeAppPage"))
        self.assertEqual(self.shop.actions, [])

    def test_home_defers_unseen_rooms_and_keeps_loaded_pictures(self):
        def descendants(item):
            for child in item.childItems():
                yield child
                yield from descendants(child)

        self.wait_for(self.window.isExposed)
        self.wait_for(self.window.isActive)
        home = self.item("storeHome")
        # A late Wayland configure can change the column count and replace
        # delegates. Isolate the scrolling check from that separate resize.
        width = self.window.minimumWidth()
        self.window.setMaximumWidth(width)
        self.window.resize(width, self.window.height())
        self.wait_for(lambda: home.property("hung") == 1)
        for app in self.shop.apps:
            app["shot"] = self.image
        self.shop.rooms = [dict(id=name, apps=self.shop.apps[:])
                           for name in ("play", "talk", "watch", "work", "everyday")]
        self.shop.ranks = 10
        self.shop.fresh = self.shop.apps[:8]
        for _ in range(3):
            self.shop.installedChanged.emit()
        QTest.qWait(50)
        self.assertEqual(self.shop.home_reads, 0)
        self.assertFalse(any(c.objectName().startswith("storeRanked-") for c in descendants(home)))
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "home"))
        # The delegates can exist a frame before the column positions them.
        self.wait_for(lambda: home.property("contentHeight") > home.height())
        self.assertEqual(self.shop.home_reads, 1)
        ranks = [c.objectName() for c in descendants(home) if c.objectName().startswith("storeRanked-")]
        self.assertCountEqual(ranks, ["storeRanked-" + app["id"] for app in self.shop.apps[:10]])
        frames = [c for c in descendants(home) if c.objectName() == "storeFramedArt"]
        self.assertEqual(len(frames), 7 * home.property("hung"))
        def shot(frame):
            return next((c for c in descendants(frame) if c.objectName() == "storeFramedShot"), None)
        self.assertFalse(shot(frames[0]).property("source").isEmpty())
        self.assertIsNone(shot(frames[-1]))
        self.assertTrue(frames[-1].parentItem().property("activeFocusOnTab"))
        height = home.property("contentHeight")
        home.setProperty("contentY", height - home.height())
        self.wait_for(lambda: shot(frames[-1]) is not None)
        last = shot(frames[-1])
        self.assertFalse(last.property("source").isEmpty())
        self.assertEqual(home.property("contentHeight"), height)
        home.setProperty("contentY", 0)
        QTest.qWait(50)
        self.assertEqual(shot(frames[-1]), last)
        self.assertFalse(last.property("source").isEmpty())

        if self.window.property("availableWidth") >= 1100:
            self.window.setMaximumWidth(1040)
            self.window.setMinimumWidth(1040)
            self.window.resize(1040, self.window.height())
            self.wait_for(lambda: home.property("hung") == 2)
            resized = [c for c in descendants(home) if c.objectName() == "storeFramedArt"]
            self.assertEqual(len(resized), 14)
            self.assertFalse(shot(resized[0]).property("source").isEmpty())
            self.assertFalse(shot(resized[-1]).property("source").isEmpty())

    def test_home_status_update_keeps_the_focused_card_and_refreshes_once_on_return(self):
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "home"))
        self.wait_for(lambda: self.shop.home_reads == 1)
        home = self.item("storeHome")
        ident = self.shop.apps[0]["id"]
        card = self.item("storeRanked-" + ident)
        card.forceActiveFocus(Qt.TabFocusReason)
        self.wait_for(card.hasActiveFocus)
        QTest.qWait(350)
        position = home.property("contentY")
        height = home.property("contentHeight")
        self.shop.apps[0]["state"] = "installed"
        self.shop.installedChanged.emit()
        self.wait_for(lambda: card.property("app")["state"] == "installed")
        QTest.qWait(50)
        self.assertTrue(card.hasActiveFocus())
        self.assertEqual(home.property("contentHeight"), height)
        self.assertAlmostEqual(home.property("contentY"), position, delta=1)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("pageId") == ident)
        self.shop.apps[0]["state"] = "get"
        self.shop.installedChanged.emit()
        self.shop.loaded.emit()
        QTest.qWait(50)
        self.assertEqual(self.shop.home_reads, 2)
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: card.hasActiveFocus() and card.property("app")["state"] == "get")
        self.assertEqual(self.shop.home_reads, 3)

    def test_a_late_ranking_cannot_redirect_enter_to_a_different_app(self):
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "home"))
        self.wait_for(lambda: self.shop.home_reads == 1)
        ident = self.shop.apps[0]["id"]
        self.item("storeRanked-" + ident).forceActiveFocus(Qt.TabFocusReason)
        self.shop.apps.reverse()
        self.shop.loaded.emit()
        self.wait_for(lambda: self.shop.home_reads == 2)
        QTest.keyClick(self.window, Qt.Key_Return)
        QTest.qWait(80)
        self.assertEqual(self.window.property("pageId"), "")
        self.assertEqual(self.shop.actions, [])

    def test_back_returns_keyboard_focus_to_the_original_app_card(self):
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "home")); QTest.qWait(50)
        card = self.item("storeRanked-" + self.shop.apps[0]["id"])
        card.forceActiveFocus(Qt.TabFocusReason); QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(80)
        self.assertEqual(self.window.property("pageId"), self.shop.apps[0]["id"])
        QTest.keyClick(self.window, Qt.Key_Escape); QTest.qWait(50)
        self.assertEqual(self.window.property("pageId"), "")
        self.wait_for(card.hasActiveFocus)
        view = card.parentItem()
        while view and not view.inherits("QQuickFlickable"): view = view.parentItem()
        self.assertIsNotNone(view)
        self.assert_visible_in(card, view)

    def test_late_back_focus_does_not_override_a_new_section(self):
        self.open_app()
        QMetaObject.invokeMethod(self.window, "closePage")
        section = self.item("storeSection-games"); section.forceActiveFocus(Qt.TabFocusReason)
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "games"))
        QTest.qWait(50)
        self.assertEqual(self.window.property("section"), "games")
        self.assertTrue(section.hasActiveFocus())

    def test_back_after_the_original_card_is_removed_uses_the_search(self):
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "home")); QTest.qWait(50)
        card = self.item("storeRanked-" + self.shop.apps[0]["id"])
        card.forceActiveFocus(Qt.TabFocusReason); QTest.keyClick(self.window, Qt.Key_Enter); QTest.qWait(50)
        self.assertNotEqual(self.window.property("pageId"), "")
        self.shop.apps = []; self.shop.loaded.emit(); QTest.qWait(50)
        QTest.keyClick(self.window, Qt.Key_Escape); QTest.qWait(50)
        self.assertEqual(self.window.property("pageId"), "")
        self.assertTrue(self.item("storeSearch").hasActiveFocus())

    def test_back_by_keys_lands_on_the_name_of_the_section_shown(self):
        home, games = self.item("storeSection-home"), self.item("storeSection-games")
        home.forceActiveFocus(Qt.TabFocusReason); QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(50)
        games.forceActiveFocus(Qt.TabFocusReason); QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(50)
        self.assertEqual(self.window.property("section"), "games")
        QTest.keyClick(self.window, Qt.Key_Left, Qt.AltModifier); QTest.qWait(100)
        self.assertEqual(self.window.property("section"), "home")
        # The keys move to the section now shown, so a screen reader says where Back went.
        self.wait_for(home.hasActiveFocus)
        face = QAccessible.queryAccessibleInterface(home)
        self.assertEqual((face.role(), face.text(QAccessible.Name)),
                         (QAccessible.PageTab, self.words.i18n("Monet's picks")))
        self.assertTrue(face.state().focused and face.state().selected)
        QTest.keyClick(self.window, Qt.Key_Right, Qt.AltModifier); QTest.qWait(100)
        self.assertEqual(self.window.property("section"), "games")
        self.wait_for(games.hasActiveFocus)
        # In the search, Backspace (Back on some systems) and Shift+Backspace only edit the words.
        search = self.item("storeSearch"); search.forceActiveFocus(Qt.TabFocusReason)
        for key in (Qt.Key_Backspace, Qt.Key_F, Qt.Key_I, Qt.Key_X):
            QTest.keyClick(self.window, key)
        QTest.keyClick(self.window, Qt.Key_Backspace); QTest.qWait(50)
        self.assertEqual(self.window.property("query"), "fi")
        QTest.keyClick(self.window, Qt.Key_Backspace, Qt.ShiftModifier); QTest.qWait(50)
        self.assertEqual((self.window.property("query"), self.window.property("section")), ("f", "games"))
        self.assertTrue(search.hasActiveFocus())

    def test_back_and_forward_keep_the_keys_where_they_were_on_an_app_page(self):
        self.shop.apps[0]["similar"] = [self.shop.apps[1]]
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "home")); QTest.qWait(50)
        card = self.item("storeRanked-" + self.shop.apps[0]["id"])
        card.forceActiveFocus(Qt.TabFocusReason); QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(80)
        page, gallery = self.item("storeAppPage"), self.item("storeScreenshotGallery")
        QTest.keyClick(self.window, Qt.Key_Tab); QTest.qWait(80)
        self.assertTrue(gallery.hasActiveFocus())
        where = page.property("contentY")
        QTest.keyClick(self.window, Qt.Key_Left, Qt.AltModifier); QTest.qWait(100)
        self.wait_for(card.hasActiveFocus)
        QTest.keyClick(self.window, Qt.Key_Right, Qt.AltModifier); QTest.qWait(100)
        self.assertEqual(self.window.property("pageId"), self.shop.apps[0]["id"])
        # Forward: the keys on the screenshots again, and the page just where it was.
        self.wait_for(gallery.hasActiveFocus)
        QTest.qWait(50)
        self.assertAlmostEqual(page.property("contentY"), where, delta=1)
        # Back from an app chosen under More like this: the keys on its card again, in view.
        similar = self.item("storeSimilar-" + self.shop.apps[1]["id"])
        similar.forceActiveFocus(Qt.TabFocusReason); QTest.qWait(80)
        where = page.property("contentY")
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(80)
        self.assertEqual(self.window.property("pageId"), self.shop.apps[1]["id"])
        QTest.keyClick(self.window, Qt.Key_Escape); QTest.qWait(100)
        self.assertEqual(self.window.property("pageId"), self.shop.apps[0]["id"])
        self.wait_for(lambda: self.window.activeFocusItem().objectName() == "storeSimilar-" + self.shop.apps[1]["id"])
        QTest.qWait(50)
        self.assertAlmostEqual(page.property("contentY"), where, delta=1)
        self.assert_visible_in(self.window.activeFocusItem(), page)

    def test_repair_is_only_offered_for_a_matching_install_and_never_removes_it(self):
        self.shop.apps[0]["state"] = "installed"
        ident = self.open_app()
        repair = self.item("appRepair")
        self.assertFalse(repair.isVisible())
        self.shop.facts.emit(ident, {"canRepair": True, "known": True, "reach": []})
        self.wait_for(repair.isVisible)
        repair.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [(ident, "install")])
        self.shop.facts.emit(ident, {"canRepair": False, "known": True, "reach": []})
        self.wait_for(lambda: not repair.isVisible())

    def test_switching_installation_clears_old_repair_and_back_cancels_the_lookup(self):
        self.shop.apps[0].update(state="installed", installedScope="user")
        ident = self.open_app()
        repair = self.item("appRepair")
        self.shop.facts.emit(ident, {"canRepair": True, "known": True, "reach": []})
        self.wait_for(repair.isVisible)
        self.shop.lastLearned = ""
        self.shop.loaded.emit()
        self.assertEqual(self.shop.lastLearned, "")
        self.shop.apps[0]["installedScope"] = "system"
        self.shop.installedChanged.emit()
        self.wait_for(lambda: not repair.isVisible())
        self.assertEqual(self.shop.lastLearned, ident)
        self.shop.factsCancelled = False
        QTest.keyClick(self.window, Qt.Key_Left, Qt.AltModifier)
        self.wait_for(lambda: self.window.property("pageId") == "")
        self.assertTrue(self.shop.factsCancelled)
        self.assertEqual(self.shop.actions, [])

    def test_retry_initial_listing_on_app_page_keeps_that_page_open(self):
        self.shop.apps[0]["state"] = "checking"
        ident = self.open_app()
        self.assertFalse(hasattr(self.shop, "lastLearned"))
        check = self.item("appCheckInstalled")
        self.assertFalse(check.isVisible())
        self.shop.apps[0]["state"] = "unavailable"
        self.shop.installedChanged.emit()
        self.wait_for(check.isVisible)
        check.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [("installed", "check")])
        self.shop.apps[0]["state"] = "installed"
        self.shop.installedChanged.emit()
        self.wait_for(self.item("appOpen").isVisible)
        self.assertEqual(self.shop.lastLearned, ident)
        self.assertFalse(check.isVisible())
        self.assertEqual(self.window.property("pageId"), ident)

    def test_installed_section_retries_listing_without_reloading_catalog(self):
        self.shop.inventory = "checking"
        self.item("storeSection-installed").forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Enter)
        self.wait_for(lambda: self.window.property("waitingForApps"))
        check = self.item("retryStoreList")
        self.assertFalse(check.isVisible())
        self.shop.inventory = "unavailable"
        self.shop.installedChanged.emit()
        self.wait_for(check.isVisible)
        check.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [("installed", "check")])
        self.shop.inventory = ""
        self.shop.installedChanged.emit()
        self.wait_for(lambda: not self.window.property("waitingForApps"))
        self.assertEqual(self.window.property("section"), "installed")

    def test_installed_refresh_updates_the_open_page_without_losing_position_or_keys(self):
        shot = self.shop.apps[0]["screenshots"][0]
        self.shop.apps[0]["screenshots"] = [dict(shot, caption=name) for name in ("First", "Second")]
        ident = self.open_app()
        page, gallery = self.item("storeAppPage"), self.item("storeScreenshotGallery")
        gallery.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Right)
        QTest.qWait(100)
        self.assertEqual(page.property("shown"), 1)
        where = page.property("contentY")
        self.shop.apps[0]["state"] = "installed"
        self.shop.installedChanged.emit()
        QTest.qWait(100)
        self.assertEqual(self.window.property("pageId"), ident)
        self.assertEqual(self.window.property("pageApp")["state"], "installed")
        self.assertEqual(page.property("shown"), 1)
        self.shop.loaded.emit()
        QTest.qWait(80)
        self.assertEqual(page.property("shown"), 1)
        self.assertAlmostEqual(page.property("contentY"), where, delta=1)
        self.assertTrue(gallery.hasActiveFocus())

    def test_keys_moved_on_right_after_forward_are_followed(self):
        self.shop.apps[0]["similar"] = [self.shop.apps[1]]
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "home")); QTest.qWait(50)
        card = self.item("storeRanked-" + self.shop.apps[0]["id"])
        card.forceActiveFocus(Qt.TabFocusReason); QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(80)
        page, gallery = self.item("storeAppPage"), self.item("storeScreenshotGallery")
        QTest.keyClick(self.window, Qt.Key_Tab); QTest.qWait(80)
        QTest.keyClick(self.window, Qt.Key_Left, Qt.AltModifier); QTest.qWait(100)
        self.wait_for(card.hasActiveFocus)
        QTest.keyClick(self.window, Qt.Key_Right, Qt.AltModifier)
        self.wait_for(gallery.hasActiveFocus)
        # Tab at once, while the page is still being kept where it was: the page follows the keys.
        QTest.keyClick(self.window, Qt.Key_Tab); QTest.qWait(400)
        similar = self.item("storeSimilar-" + self.shop.apps[1]["id"])
        self.assertTrue(similar.hasActiveFocus())
        self.assert_visible_in(similar, page)

    def test_only_the_way_back_is_called_back_and_the_screenshot_arrows_keep_the_keys(self):
        shot = self.shop.apps[0]["screenshots"][0]
        self.shop.apps[0]["screenshots"] = [dict(shot, caption=name) for name in ("First", "Second", "Third")]
        self.open_app()
        named = {}
        todo = [self.item("storeAppPage")]
        while todo:
            item = todo.pop(); todo.extend(item.childItems())
            face = QAccessible.queryAccessibleInterface(item) if item.isVisible() else None
            if face and face.role() == QAccessible.Button:
                named.setdefault(face.text(QAccessible.Name), []).append(item.objectName())
        self.assertEqual(named.get(self.words.i18n("Back")), ["storeBack"])
        self.assertEqual(named.get(self.words.i18n("Previous screenshot")), ["storeShotPrevious"])
        self.assertEqual(named.get(self.words.i18n("Next screenshot")), ["storeShotNext"])
        # Enter on Next to the last one: Next can't go on, and the keys go to Previous.
        after = self.item("storeShotNext"); after.forceActiveFocus(Qt.TabFocusReason)
        for _ in range(2):
            QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(30)
        gallery = QAccessible.queryAccessibleInterface(self.item("storeScreenshotGallery"))
        self.assertEqual(gallery.text(QAccessible.Name), "Third")
        self.wait_for(self.item("storeShotPrevious").hasActiveFocus)
        QTest.keyClick(self.window, Qt.Key_Space); QTest.qWait(30)
        self.assertEqual(gallery.text(QAccessible.Name), "Second")

    def test_featured_card_opens_details_by_keyboard_and_receives_back_focus(self):
        self.shop.featured = self.shop.apps[0]; self.shop.loaded.emit()
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "home")); QTest.qWait(50)
        card = self.item("storeFeaturedCard"); card.forceActiveFocus(Qt.TabFocusReason)
        self.assertTrue(card.isVisible())
        QTest.keyClick(self.window, Qt.Key_Enter); QTest.qWait(50)
        self.assertEqual(self.window.property("pageId"), self.shop.apps[0]["id"])
        self.assertEqual(self.shop.actions, [])
        QTest.keyClick(self.window, Qt.Key_Escape); QTest.qWait(50)
        self.wait_for(card.hasActiveFocus)
        view = card.parentItem()
        while view and not view.inherits("QQuickFlickable"): view = view.parentItem()
        self.assertIsNotNone(view)
        self.assert_visible_in(card, view)


@unittest.skipUnless(QT, "requires PySide6 and Kirigami")
class StoreOpening(StoreWindow):
    """Simulate input between first paint and the catalog worker's reply."""

    def test_only_the_requested_page_is_created_and_back_reuses_it(self):
        self.open_window("home")
        for name in ("storeAppPage", "installerReview", "fusionSetup"):
            self.assertIsNone(self.window.findChild(QObject, name))
        ident = StoreNavigation.open_app(self)
        details = self.item("storeAppPage")
        self.assertTrue(details.isVisible())
        self.assertTrue(QMetaObject.invokeMethod(self.window, "goBack"))
        self.wait_for(lambda: not details.isVisible())
        self.assertTrue(QMetaObject.invokeMethod(self.window, "goForward"))
        self.wait_for(lambda: self.window.property("pageId") == ident)
        self.assertIs(self.item("storeAppPage"), details)
        self.assertIsNone(self.window.findChild(QObject, "installerReview"))
        self.assertIsNone(self.window.findChild(QObject, "fusionSetup"))

    def test_local_files_share_one_review_before_and_during_first_catalog_reply(self):
        self.open_window("home", loaded=False)
        for name in ("First.exe", "Second.msi"):
            path = Path(self.temporary.name) / name
            path.write_bytes(b"fixture")
            self.shop.wanted.emit(path.as_uri())
            self.shop.wanted.emit(path.as_uri())
        self.wait_for(lambda: self.window.findChild(QObject, "installerReview") is not None)
        cancel = self.item("installerCancel")
        self.wait_for(lambda: self.item("installerName").property("text") == "First.exe" and cancel.hasActiveFocus())
        self.assertFalse(self.window.property("loaded"))
        self.shop.loaded.emit()
        for name in ("First.exe", "Second.msi"):
            self.wait_for(lambda: self.item("installerName").property("text") == name and cancel.hasActiveFocus())
            self.assertEqual(len(self.window.findChildren(QObject, "installerReview")), 1)
            QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: not self.window.property("modalOpen"))
        self.assertIsNone(self.window.findChild(QObject, "storeAppPage"))
        self.assertFalse(self.shop.actions)

    def test_early_review_preserves_order_when_first_file_needs_an_alternative(self):
        self.open_window("home", loaded=False)
        names = ("SpotifySetup (1).exe", "Second.msi")
        for name in names:
            path = Path(self.temporary.name) / name
            path.write_bytes(b"fixture")
            self.shop.wanted.emit(path.as_uri())
        self.assertIsNone(self.window.findChild(QObject, "installerReview"))
        self.shop.loaded.emit()
        for name in names:
            self.wait_for(lambda: self.item("installerName").property("text") == name
                          and self.item("installerCancel").hasActiveFocus())
            QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: not self.window.property("modalOpen"))
        self.assertFalse(self.shop.actions)

    def test_catalog_arrival_during_file_read_cannot_replace_the_pending_review(self):
        self.open_window("home", loaded=False)
        self.shop.pendingReads = []
        first, second = "file:///tmp/first.exe", "file:///tmp/second.msi"
        self.shop.wanted.emit(first)
        self.shop.wanted.emit(second)
        self.shop.loaded.emit()
        QTest.qWait(170)
        self.assertEqual(self.shop.pendingReads, [first])
        self.shop.installerReady.emit(dict(kind="windows", name="first.exe"))
        self.wait_for(lambda: self.item("installerCancel").hasActiveFocus())
        self.assertEqual(self.item("installerName").property("text"), "first.exe")
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: self.shop.pendingReads == [first, second])
        self.assertFalse(self.shop.actions)

    def test_launch_feedback_tracks_the_right_app_and_leaves_open_focused(self):
        self.open_window("search:Autodesk Fusion", loaded=False)
        self.shop.launcher = "fusion.desktop"
        self.shop.installedChanged.emit()
        button = self.item("fusionLaunch")
        self.wait_for(button.isVisible)
        button.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        notice = self.item("launchNotice")
        self.shop.launchResult.emit("fusion.desktop", "Autodesk Fusion", 2)
        self.wait_for(notice.isVisible)
        unknown = notice.property("message")
        self.assertIn("Autodesk Fusion", unknown)
        self.assertTrue(button.hasActiveFocus())
        self.shop.launchResult.emit("paint.desktop", "Paint", 0)
        self.assertTrue(notice.isVisible())
        self.shop.launchResult.emit("fusion.desktop", "Autodesk Fusion", 0)
        self.assertFalse(notice.isVisible())
        self.shop.launchResult.emit("fusion.desktop", "Autodesk Fusion", 1)
        self.assertNotEqual(notice.property("message"), unknown)
        self.item("dismissLaunchNotice").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: not notice.isVisible())
        self.assertEqual(self.shop.actions, [("fusion.desktop", "open")])

    def test_installed_is_usable_while_loading_and_after_catalog_failure(self):
        self.open_window("installed", loaded=False)
        self.shop.catalogSize = 0
        app = self.shop.apps[0]
        app.update(state="installed", localOnly=True, screenshots=[], icon="")
        self.shop.apps = [app]
        self.shop.installedChanged.emit()
        QTest.qWait(90)
        self.assertTrue(self.item("storeShelf").isVisible())
        self.assertFalse(self.item("storeCatalogStatus").isVisible())
        self.item("storeShelfCard-" + app["id"]).forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(self.item("appOpen").hasActiveFocus)
        self.assertFalse(self.item("appRemove").isVisible())
        self.shop.loaded.emit()
        QTest.qWait(60)
        self.assertFalse(self.item("storeCatalogStatus").isVisible())
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [(app["id"], "open")])
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(self.item("storeShelf").isVisible)
        self.assertFalse(self.item("storeCatalogStatus").isVisible())

    def test_installed_failure_can_retry_before_the_catalog_responds(self):
        self.open_window("installed", loaded=False)
        self.shop.apps = []
        self.shop.inventory = "unavailable"
        self.shop.installedChanged.emit()
        retry = self.item("retryStoreList")
        self.assertTrue(retry.isVisible())
        retry.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [("installed", "check")])
        self.shop.inventory = ""
        self.shop.installedChanged.emit()
        self.assertTrue(self.item("storeShelf").isVisible())
        self.assertFalse(self.item("storeCatalogStatus").isVisible())

    def test_installed_keyboard_target_survives_catalog_reordering(self):
        self.open_window("installed", loaded=False)
        self.shop.apps = [dict(self.shop.apps[0], id=f"org.example.Item{i}", state="installed",
                               name=f"Item {i:02d}", localOnly=True) for i in range(60)]
        self.shop.installedChanged.emit()
        QTest.qWait(70)
        self.assertEqual(self.shop.queries[-1][1], "name")
        self.assertFalse(self.item("storeOrder-popular").isEnabled())
        self.assertFalse(self.item("storeCheckedFilter").isEnabled())
        shelf = self.item("storeShelf")
        QMetaObject.invokeMethod(shelf, "positionViewAtEnd")
        QTest.qWait(120)
        last = self.shop.apps[-1]["id"]
        self.item("storeShelfCard-" + last).forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(90)
        position = shelf.property("contentY")
        self.assertGreater(position, 100)
        self.shop.apps = [dict(a, localOnly=False) for a in self.shop.apps]
        self.shop.loaded.emit()
        QTest.qWait(90)
        self.assertAlmostEqual(shelf.property("contentY"), position, delta=1)
        self.assertEqual(self.shop.queries[-1][1], "name")
        self.assertTrue(self.item("storeOrder-popular").isEnabled())
        self.shop.apps.reverse()
        self.shop.loaded.emit()
        QTest.qWait(100)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.window.property("pageId"), last)

    def test_removed_local_app_page_returns_to_the_installed_list(self):
        self.open_window("installed", loaded=False)
        app = self.shop.apps[0]
        app.update(localOnly=True, state="installed")
        self.shop.apps = [app]
        self.shop.installedChanged.emit()
        QTest.qWait(80)
        self.item("storeShelfCard-" + app["id"]).forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(self.item("appOpen").hasActiveFocus)
        self.shop.apps = []
        self.shop.installedChanged.emit()
        self.wait_for(self.item("storeShelf").isVisible)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [])

    def test_local_search_result_becomes_a_full_page_without_moving_focus(self):
        self.open_window(loaded=False)
        self.shop.apps = []
        self.window.setProperty("query", "Fixture")
        app = dict(id="org.example.Fixture1", name="Fixture", summary="", icon="",
                   state="installed", localOnly=True, section="tools", screenshots=[])
        self.shop.apps = [app]
        self.shop.installedChanged.emit()
        QTest.qWait(80)
        self.assertEqual(self.item("storeResults").property("count"), 1)
        self.item("storeResultCard-" + app["id"]).forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(self.item("appOpen").hasActiveFocus)
        self.assertFalse(self.item("appRemove").isVisible())
        app.update(localOnly=False, summary="Catalog information")
        self.shop.loaded.emit()
        self.wait_for(self.item("appRemove").isVisible)
        self.assertTrue(self.item("appOpen").hasActiveFocus())
        self.assertEqual(self.shop.actions, [])

    def test_local_fusion_is_usable_during_load_and_offline_retry(self):
        self.open_window(loaded=False)
        apps, self.shop.apps = self.shop.apps, []
        self.shop.checking = True
        self.shop.wanted.emit("search:Autodesk Fusion")
        QTest.qWait(50)
        self.assertTrue(self.item("storeResults").isVisible())
        self.assertFalse(self.item("fusionDownload").isVisible())
        self.assertFalse(self.item("storeCatalogStatus").isVisible())
        self.shop.checking = False
        self.shop.launcher = "fusion.desktop"
        self.shop.installedChanged.emit()
        self.wait_for(self.item("fusionLaunch").isVisible)
        self.item("fusionLaunch").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [("fusion.desktop", "open")])
        self.shop.loaded.emit()
        QTest.qWait(50)
        self.assertFalse(self.item("storeCatalogStatus").isVisible())
        self.assertTrue(self.item("fusionLaunch").hasActiveFocus())
        self.item("retrySearchCatalog").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions[-1], ("catalog", "retry"))
        self.assertTrue(self.item("fusionLaunch").isVisible())
        self.assertEqual(self.window.property("query"), "Autodesk Fusion")
        self.shop.apps = apps
        self.shop.loaded.emit()
        QTest.qWait(60)
        self.assertTrue(self.item("fusionLaunch").isVisible())
        self.assertFalse(self.item("retrySearchCatalog").isVisible())
        self.assertFalse(self.item("fusionDownload").isVisible())

    def test_windows_apps_are_available_before_the_catalog_and_after_failure(self):
        self.open_window("windows", loaded=False)
        self.assertEqual(self.window.property("section"), "windows")
        self.shop.apps = []
        self.shop.windowsApps = [dict(id="app:paint", name="Paint", icon="")]
        self.shop.localChanged.emit()
        QTest.qWait(60)
        self.assertTrue(self.item("storeShelf").isVisible())
        self.assertFalse(self.item("storeCatalogStatus").isVisible())
        self.shop.loaded.emit()
        self.assertTrue(self.item("storeShelf").isVisible())
        self.window.setProperty("query", "Paint")
        self.wait_for(lambda: self.item("storeResults").property("count") == 1)
        self.assertFalse(self.item("storeCatalogStatus").isVisible())
        card = self.item("storeResultCard-app:paint")
        card.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [("app:paint", "windows")])

    def test_slow_windows_list_does_not_override_a_newer_search(self):
        self.open_window(loaded=False)
        self.shop.wanted.emit("windows")
        self.assertEqual(self.window.property("section"), "windows")
        self.window.setProperty("query", "Paint")
        self.shop.windowsApps = [dict(id="app:paint", name="Paint", icon="")]
        self.shop.localChanged.emit()
        self.shop.loaded.emit()
        QTest.qWait(60)
        self.assertEqual(self.window.property("query"), "Paint")
        self.assertTrue(self.item("storeResults").isVisible())
        self.assertFalse(self.item("storeShelf").isVisible())

    def test_unavailable_catalog_does_not_claim_there_are_no_results(self):
        self.open_window(loaded=False)
        self.shop.apps = []
        self.window.setProperty("query", "Paint")
        QTest.qWait(50)
        self.assertTrue(self.item("storeResults").isVisible())
        self.assertFalse(self.item("noStoreResults").isVisible())
        self.shop.loaded.emit()
        QTest.qWait(50)
        self.assertFalse(self.item("noStoreResults").isVisible())
        self.assertTrue(self.item("retrySearchCatalog").isVisible())
        self.window.setProperty("query", "")
        self.assertTrue(self.item("retryStoreList").isVisible())

    def test_late_catalog_keeps_the_windows_list_position_and_keyboard_target(self):
        self.open_window(loaded=False)
        self.shop.windowsApps = [dict(id=f"app:paint{i}", name=f"Paint {i}", icon="") for i in range(70)]
        self.shop.localChanged.emit()
        self.shop.wanted.emit("windows")
        QTest.qWait(80)
        shelf = self.item("storeShelf")
        QMetaObject.invokeMethod(shelf, "positionViewAtEnd")
        QTest.qWait(120)
        self.item("storeShelfCard-app:paint69").forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(100)
        where = shelf.property("contentY")
        self.assertGreater(where, 100)
        self.shop.loaded.emit()
        QTest.qWait(90)
        self.assertAlmostEqual(shelf.property("contentY"), where, delta=1)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.shop.actions, [("app:paint69", "windows")])

    def test_launch_search_can_be_edited_before_results(self):
        self.open_window("search:Paint", loaded=False)
        self.assertEqual(self.window.property("query"), "Paint")
        self.window.setProperty("query", "Paintbrush")
        self.shop.loaded.emit()
        QTest.qWait(80)
        self.assertEqual(self.window.property("query"), "Paintbrush")
        self.assertTrue(self.item("storeResults").isVisible())

    def test_launch_app_waits_for_catalog_then_opens_once(self):
        self.open_window("org.example.Fixture1", loaded=False)
        self.assertEqual(self.window.property("pageId"), "")
        self.shop.loaded.emit()
        self.wait_for(lambda: self.window.property("pageId") == "org.example.Fixture1")
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "office"))
        self.shop.loaded.emit()
        QTest.qWait(80)
        self.assertEqual(self.window.property("pageId"), "")
        self.assertEqual(self.window.property("section"), "office")

    def test_initial_section_cannot_clear_a_search_entered_during_loading(self):
        self.open_window("tools", loaded=False)
        self.assertFalse(self.window.property("loaded"))
        self.assertEqual(self.window.property("section"), "tools")
        search = self.item("storeSearch")
        search.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_F)
        self.assertEqual(self.window.property("query"), "f")
        self.shop.loaded.emit()
        QTest.qWait(80)
        self.assertEqual(self.window.property("query"), "f")
        self.assertTrue(search.hasActiveFocus())
        self.assertTrue(self.item("storeResults").isVisible())
        self.assertEqual(self.shop.home_reads, 0)

    def test_downloads_stay_open_when_an_earlier_section_is_ready(self):
        self.open_window("tools", loaded=False)
        self.shop.wanted.emit("downloads")
        self.wait_for(self.item("storeDownloads").isVisible)
        self.shop.loaded.emit()
        QTest.qWait(80)
        self.assertTrue(self.item("storeDownloads").isVisible())
        self.assertEqual(self.window.property("section"), "downloads")

    def test_new_section_request_is_immediate_and_does_not_replace_later_input(self):
        self.open_window("tools", loaded=False)
        self.shop.wanted.emit("games")
        QTest.qWait(50)
        self.assertEqual(self.window.property("section"), "games")
        QMetaObject.invokeMethod(self.window, "chooseSection", Q_ARG("QVariant", "office"))
        self.shop.loaded.emit()
        QTest.qWait(80)
        self.assertEqual(self.window.property("section"), "office")
        self.assertTrue(self.item("storeShelf").isVisible())
