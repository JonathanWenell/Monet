"""Rendered Store keys, image-viewer focus and restored-window bounds."""
import gettext
import os
from pathlib import Path
import tempfile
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
        windowsChecked = Signal(str)
        loaded = Signal(); changed = Signal(str, bool, str); progress = Signal(str, float)
        installedChanged = Signal()
        fusionFinished = Signal(str)
        facts = Signal(str, "QVariant"); wanted = Signal(str)
        jobsChanged = Signal("QVariant"); queueProblem = Signal(str)

        def __init__(self, image):
            super().__init__(); self.actions = []; self.queries = []
            self.featured = None
            self.apps = [dict(id="org.example.Fixture" + str(i), name="Fixture " + str(i),
                              summary="A controlled app for native Store navigation.", developer="Fixture",
                              section="tools", state="get", icon=image, picture=image, released=0,
                              screenshots=[dict(image=image, thumb=image, caption="Controlled screenshot")])
                         for i in range(12)]

        @Slot(result="QVariant")
        def home(self): return dict(rows=[dict(id="everyday", apps=self.apps[:3])], today=self.featured, top=self.apps[:3], fresh=[])
        @Slot(result="QVariant")
        def counts(self): return dict(tools=12, games=12, installed=0)
        @Slot(result="QVariant")
        def windows(self): return []
        @Slot(str, str, str, bool, result="QVariant")
        def section(self, section, order, kind, checked):
            self.queries.append((section, order, kind, checked))
            return dict(apps=self.apps, kinds=[])
        @Slot(str, result="QVariant")
        def app(self, ident): return next((app for app in self.apps if app["id"] == ident), None)
        @Slot(str, result="QVariant")
        def find(self, query):
            if query == "Autodesk Fusion":
                return dict(apps=[], windows=[], instead=dict(name=query, apps=self.apps[:1], fusion=True,
                            bottles=self.apps[0]["state"], fusionLauncher=getattr(self, "launcher", ""),
                            fusionSetup=getattr(self, "review", "")))
            return dict(apps=self.apps, windows=[], instead=None)
        @Slot(str, result="QVariant")
        def reviewInstaller(self, value):
            from tests.test_store_downloads import store
            return store.installer(value, {a["id"]: dict(a, ref="app/" + a["id"] + "/x86_64/stable") for a in self.apps})
        @Slot()
        def discardInstaller(self): pass
        @Slot()
        def cancelWindowsCheck(self): pass
        @Slot()
        def checkWindows(self): self.windowsChecked.emit("no-windows")
        @Slot(str, result=bool)
        def continueInstaller(self, action):
            self.actions.append(("continue", "installer"))
            return True
        @Slot(str)
        def learn(self, ident): pass
        @Slot(str)
        def install(self, ident): self.actions.append((ident, "install"))
        @Slot(str)
        def open(self, ident): self.actions.append((ident, "open"))
        @Slot(str, bool)
        def finishFusion(self, reviewed, browser):
            self.actions.append((reviewed, browser))
        @Slot(str, result=bool)
        def openFusion(self, entry):
            if entry != self.launcher:
                return False
            self.actions.append((entry, "open"))
            return True
        @Slot(str)
        def remove(self, ident): self.actions.append((ident, "remove"))
        @Slot(str, str)
        def downloadAction(self, ident, action): self.actions.append((ident, action))
        @Slot()
        def poll(self): pass


@unittest.skipUnless(QT, "requires PySide6 and Kirigami")
class StoreNavigation(unittest.TestCase):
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

    def setUp(self):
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
        self.errors = []; self.engine.warnings.connect(lambda errors: self.errors.extend(e.toString() for e in errors))
        context = self.engine.rootContext(); context.setContextObject(self.words)
        for name, value in dict(shop=self.shop, helper=self.helper, windowArea=self.area, firstPage="tools", blurBehind=False,
                                banners=(ROOT / "linux/share/monet/store").as_uri() + "/",
                                art=(ROOT / "linux/share/monet/settings").as_uri() + "/",
                                brush=(ROOT / "linux/share/monet/textures/brush.png").as_uri()).items():
            context.setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "linux/share/monet/store-app/Store.qml")))
        self.assertTrue(self.engine.rootObjects(), self.errors)
        self.window = self.engine.rootObjects()[0]
        self.area.watch(self.window)
        self.shop.loaded.emit(); QTest.qWait(100)
        if os.environ.get("QT_SCALE_FACTOR"):
            self.assertAlmostEqual(self.window.devicePixelRatio(), float(os.environ["QT_SCALE_FACTOR"]), places=2)
        if os.environ.get("MONET_TEST_REQUIRE_FONTS"):
            self.assertIn("Inter", QFontDatabase.families())
            self.assertIn("Fraunces 72pt SuperSoft", QFontDatabase.families())
        if os.environ.get("MONET_TEST_REDUCED_MOTION"):
            self.assertGreaterEqual(self.window.property("speed"), 0)
            self.assertLessEqual(self.window.property("speed"), 1 / 200)

    def tearDown(self):
        self.window.close(); self.engine.deleteLater(); QTest.qWait(10)
        self.assertFalse(self.errors, "\n".join(self.errors))

    def open_app(self):
        ident = self.shop.apps[0]["id"]
        self.assertTrue(QMetaObject.invokeMethod(self.window, "openApp", Q_ARG("QVariant", ident)))
        QTest.qWait(80)
        self.assertEqual(self.window.property("pageId"), ident)
        return ident

    def test_restored_geometry_fits_the_available_screen(self):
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
        self.assertIsNotNone(review.probe)
        path.write_bytes(b"replaced")
        self.wait_for(lambda: item("Retry").isVisible())
        self.assertFalse(item("Windows").isVisible())
        self.assertFalse(item("Continue").isVisible())
        QMetaObject.invokeMethod(item("Retry"), "clicked")
        self.assertTrue(item("Continue").isVisible())
        self.assertFalse(item("Windows").isVisible())
        QMetaObject.invokeMethod(item("Options"), "clicked")
        self.assertIsNotNone(review.probe)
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
        self.assertEqual((face.role(), face.text(QAccessible.Name)), (QAccessible.PageTab, "Monet's picks"))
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

    def test_installed_refresh_updates_the_open_page_without_losing_position_or_keys(self):
        ident = self.open_app()
        page, gallery = self.item("storeAppPage"), self.item("storeScreenshotGallery")
        gallery.forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(100)
        where = page.property("contentY")
        self.shop.apps[0]["state"] = "installed"
        self.shop.installedChanged.emit()
        QTest.qWait(100)
        self.assertEqual(self.window.property("pageId"), ident)
        self.assertEqual(self.window.property("pageApp")["state"], "installed")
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
        self.assertEqual(named.get("Back"), ["storeBack"])
        self.assertEqual(named.get("Previous screenshot"), ["storeShotPrevious"])
        self.assertEqual(named.get("Next screenshot"), ["storeShotNext"])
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
