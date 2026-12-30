"""Actual Settings keys, scroll visibility and layout at the process's display scale."""
import importlib.machinery
import importlib.util
import gettext
import json
import os
from pathlib import Path
import time
from tests.settings_support import select_settings_page, visual_item
import unittest
from unittest.mock import patch

from tests.test_look import quick_helper
from tests.test_settings_feedback import QT

ROOT = Path(__file__).resolve().parents[1]

if QT:
    from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QLocale, QMetaObject, QUrl, Qt, Q_ARG
    from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QInputDevice, QKeyEvent, QPointingDevice, QWheelEvent, QWindow
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtTest import QSignalSpy, QTest
    from tests.test_settings_feedback import FakeHelper


@unittest.skipUnless(QT, "requires PySide6 and Kirigami")
class SettingsNavigation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.old_locale = QLocale()
        cls.old_direction = cls.app.layoutDirection()
        if os.environ.get('MONET_SETTINGS_TEST_LOCALE'):
            locale = QLocale(os.environ['MONET_SETTINGS_TEST_LOCALE'])
            QLocale.setDefault(locale)
            cls.app.setLayoutDirection(locale.textDirection())
        cls.identity = (cls.app.organizationName(), cls.app.organizationDomain(), cls.app.applicationName())
        cls.app.setOrganizationName("monet-navigation-tests")
        cls.app.setOrganizationDomain("tests.invalid")
        cls.app.setApplicationName("settings")
        cls.old_font = cls.app.font()
        cls.app.setFont(QFont("Inter", int(os.environ.get("MONET_TEST_FONT_SIZE", "10"))))
        cls.font_ids = [QFontDatabase.addApplicationFont(str(p))
                        for p in (ROOT / "linux/share/fonts/monet").glob("*.ttf")]
        loader = importlib.machinery.SourceFileLoader("navigation_games", str(ROOT / "linux/libexec/monet-games"))
        cls.games = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cls.games)

    @classmethod
    def tearDownClass(cls):
        QLocale.setDefault(cls.old_locale)
        cls.app.setLayoutDirection(cls.old_direction)
        cls.app.setFont(cls.old_font)
        cls.app.setOrganizationName(cls.identity[0]); cls.app.setOrganizationDomain(cls.identity[1])
        cls.app.setApplicationName(cls.identity[2])
        for ident in cls.font_ids:
            QFontDatabase.removeApplicationFont(ident)

    def setUp(self):
        if os.environ.get("MONET_SETTINGS_TEST_LANGUAGE"):
            language_name = os.environ["MONET_SETTINGS_TEST_LANGUAGE"]
            words = gettext.translation("monet", localedir=str(ROOT / "linux/share/locale"),
                                        languages=[language_name], fallback=language_name == "en")
            language = patch.object(self.games, "WORDS", words)
            language.start(); self.addCleanup(language.stop)
        self.engine = QQmlApplicationEngine(); self.helper = FakeHelper(); self.words = self.games.Words()
        self.area = self.games.WindowArea()
        self.helper.replies.update({"power": json.dumps({"mode": "balanced", "modes": ["balanced", "power-saver", "performance"]}),
                                    "power-mode": '{"ok":true}', "battery-saver": '{"ok":true}',
                                    "battery-care": '{"supported":true,"limit":80}',
                                    **{name: "[]" for name in ("wifi-list", "bt-list", "apps-sound", "defaults")}})
        self.errors = []
        self.engine.warnings.connect(lambda errors: self.errors.extend(e.toString() for e in errors))
        context = self.engine.rootContext(); context.setContextObject(self.words)
        for name, value in {"helper": self.helper, "windowArea": self.area, "firstPage": "light", "blurBehind": False,
                            "pictures": (ROOT / "linux/share/monet/settings").as_uri() + "/",
                            "brush": (ROOT / "linux/share/monet/textures/brush.png").as_uri()}.items():
            context.setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "linux/share/monet/settings-app/MonetSettings.qml")))
        self.assertTrue(self.engine.rootObjects(), self.errors)
        self.window = self.engine.rootObjects()[0]; self.area.watch(self.window)
        self.page_fades = QSignalSpy(self.window.findChild(QObject, "settingsPageLoader").opacityChanged)
        if getattr(self, "keep_window_size", False):
            # A native display must expose the restored window before Qt can
            # incubate its first page on the render loop.
            self.assertTrue(QTest.qWaitForWindowExposed(self.window, 5000), self.errors)
        select_settings_page(self.window, self.window.property("page"))
        if not getattr(self, "keep_window_size", False): self.window.resize(760, 520)
        QTest.qWait(350)
        if os.environ.get("QT_SCALE_FACTOR"):
            self.assertAlmostEqual(self.window.devicePixelRatio(), float(os.environ["QT_SCALE_FACTOR"]), places=2)
        if os.environ.get("MONET_TEST_REDUCED_MOTION"):
            # The native KDE Units plugin clamps the disabled duration to 1ms.
            self.assertGreaterEqual(self.window.property("speed"), 0)
            self.assertLessEqual(self.window.property("speed"), 1 / 200)
        if os.environ.get("MONET_TEST_REQUIRE_FONTS"):
            self.assertIn("Inter", QFontDatabase.families())
            self.assertIn("Fraunces 72pt SuperSoft", QFontDatabase.families())

    def tearDown(self):
        self.window.close(); self.engine.deleteLater(); QTest.qWait(10)
        self.assertFalse(self.errors, "\n".join(self.errors))

    def item(self, name):
        # Store, panel and transfer fixtures also borrow this visual-tree finder.
        if self.window.metaObject().indexOfProperty("pageReady") >= 0:
            select_settings_page(self.window, self.window.property("page"))
        from PySide6.QtQuick import QQuickItem
        named = self.window.findChild(QQuickItem, name)
        if named is not None:
            return named
        named = visual_item(self.window, name)
        if named is not None:
            return named
        self.fail("Missing " + name)

    def wait_for(self, condition):
        deadline = time.monotonic() + 3
        while not condition() and time.monotonic() < deadline: QTest.qWait(10)
        self.assertTrue(condition())

    def open(self, route):
        self.assertTrue(QMetaObject.invokeMethod(self.window, "open", Q_ARG("QVariant", route)))
        QTest.qWait(350)

    def capture(self, name):
        if os.environ.get("MONET_NAV_CAPTURE"):
            path = Path(os.environ["MONET_NAV_CAPTURE"]); path.mkdir(parents=True, exist_ok=True)
            self.assertTrue(self.window.grabWindow().save(str(path / (name + ".png"))))

    def notch_editor_ready(self):
        # An asynchronous Loader can expose a visible child before onLoaded
        # connects its requested signal. Wait for the Loader to publish it.
        editor = self.window.findChild(QObject, "notchVisualEditor")
        loader = editor.parentItem() if editor is not None else None
        return loader is not None and loader.property("item") == editor

    def test_monet_health_previews_results_and_keeps_keyboard_actions_in_view(self):
        self.open("recovery#health")
        self.wait_for(lambda: self.window.property("pageReady"))
        self.assertNotIn(["helper", "troubleshooting"], self.helper.commands)
        data = dict(ok=True, checked=int(time.time()*1000), services=[], rollback=True,
                    free=2_000_000_000, total=100_000_000_000, volume="12", low=True,
                    apps=dict(state="repeated", count=2), backup=dict(state="overdue", last=1700000000000),
                    updates=dict(state="failed", last=1700000000000), pressure=dict(state="cpu", cpu=61, memory=0),
                    report="Monet Health\nFree disk space: 1907 MiB\nLow disk space: yes")
        self.helper.replies["troubleshooting"] = json.dumps(data)
        check = self.item("checkRecoveryHealth")
        check.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.item("recoveryReport").isVisible())
        self.assertEqual(self.item("recoveryReport").property("text"), data["report"])
        scroller = self.item("settingsScroller")
        for action in ("healthOpenStorage", "healthOpenBackups", "healthOpenUpdates", "healthAppUpdates", "healthTaskManager"):
            QTest.keyClick(self.window, Qt.Key_Tab)
            button = self.item(action)
            self.wait_for(button.hasActiveFocus)
            self.wait_for(lambda: button.mapToItem(scroller, QPointF()).y() >= -1
                          and button.mapToItem(scroller, QPointF(0, button.height())).y() <= scroller.height() + 1)
            self.assertLessEqual(button.mapToScene(QPointF(button.width(), 0)).x(), self.window.width() + 1)
            if action in ("healthOpenStorage", "healthTaskManager"):
                QTest.qWait(250)
                self.capture(action)
        self.assertEqual(self.helper.commands.count(["helper", "troubleshooting"]), 1)
        self.assertFalse(any(c[1] in ("search-open", "rollback", "update", "restart", "backup-now")
                             for c in self.helper.commands))

    def test_notch_editor_loads_on_first_request_and_keeps_its_tab(self):
        card = self.item("search-notch")
        self.assertIsNone(self.window.findChild(QObject, "notchVisualEditor"))
        self.assertNotIn(["helper", "notch-screens"], self.helper.commands)
        self.helper.replies.update({"notch-screens": '[{"id":93,"screen":0}]',
                                    "notch-copied-images": '{"ok":true,"enabled":false}'})
        self.helper.held_commands.add("panel-notch")
        self.window.open("light#notch")
        self.wait_for(lambda: self.notch_editor_ready() and self.helper.pending_commands)
        editor = self.item("notchVisualEditor")
        self.assertTrue(editor.property("busy"))
        self.assertTrue(editor.isVisible())
        self.assertGreater(editor.width(), 0)
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true,"mode":"wide","tabs":["tools"]}')
        self.wait_for(lambda: not editor.property("busy") and editor.property("enabledNotch"))
        editor.setProperty("page", 1)
        self.assertTrue(QMetaObject.invokeMethod(card, "discover"))
        self.assertFalse(editor.isVisible())
        self.assertTrue(QMetaObject.invokeMethod(card, "discover"))
        self.wait_for(lambda: self.helper.pending_commands)
        self.assertEqual(self.item("notchVisualEditor"), editor)
        self.assertEqual(editor.property("page"), 1)
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true,"mode":"wide"}')
        self.wait_for(lambda: not editor.property("busy") and editor.property("enabledNotch"))
        editor.requested.emit("off")
        self.assertEqual(self.helper.commands.count(["helper", "panel-notch", "93", "off"]), 1)
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true,"mode":"off"}')
        self.wait_for(lambda: not editor.property("enabledNotch"))

    def test_notch_link_opens_a_fresh_page_with_fast_screen_results(self):
        self.window.open("power")
        self.wait_for(lambda: self.window.property("page") == "power" and self.window.property("pageReady"))
        self.helper.replies.update({"notch-screens": '[{"id":42,"screen":0}]',
                                    "panel-notch": '{"ok":true,"mode":"wide","layout":{"expandedWidth":512}}',
                                    "notch-copied-images": '{"ok":true,"enabled":true}'})
        self.window.open("light#notch")
        self.wait_for(self.notch_editor_ready)
        editor = self.item("notchVisualEditor")
        self.wait_for(lambda: not editor.property("busy") and editor.property("draftWidth") == 512)
        self.assertTrue(editor.isVisible())
        self.assertEqual(self.helper.commands.count(["helper", "notch-screens"]), 1)
        self.assertEqual(self.helper.commands.count(["helper", "panel-notch", "42"]), 1)

    def test_every_page_loads_on_demand_with_its_window_context(self):
        pages = self.window.property("pages").toVariant()
        for page in [entry["id"] for entry in pages] + ["welcome"]:
            with self.subTest(page=page):
                select_settings_page(self.window, page)
                self.assertIsNotNone(self.window.findChild(QObject, "settingsPageLoader").property("item"))
                self.assertFalse(self.errors, "\n".join(self.errors))

    def test_fortnite_setup_no_automatic_auth_or_boot_changes(self):
        self.helper.replies['gaming'] = json.dumps({'eac': {'status': 'security', 'secureBoot': 'off',
                                                          'x64': True, 'epic': False, 'steam': True}})
        self.window.open("games#eac")
        QTest.qWait(300)
        self.assertEqual(self.window.property('page'), 'games')
        self.assertIn("Secure Boot", self.window.findChild(QObject, 'eacReadiness').property('detail'))
        self.assertNotIn("game-eac", [cmd[1] for cmd in self.helper.commands])
        epic = self.window.findChild(QObject, "eacEpic")
        self.helper.replies["game-eac"] = '{"ok":true,"epicShortcut":true}'
        QMetaObject.invokeMethod(epic, "clicked")
        QTest.qWait(50)
        self.assertEqual(self.helper.commands[-1][1:], ["game-eac", "install-epic"])
        self.assertEqual(epic.property("text"), "Open Epic")
        self.assertFalse(self.window.findChild(QObject, "eacEpicShortcut").isVisible())
        QMetaObject.invokeMethod(self.window.findChild(QObject, "eacAction"), "clicked")
        QTest.qWait(120)
        self.assertEqual(self.window.property("page"), "security")
        self.assertFalse(any("apply" in cmd or "restart" in cmd for cmd in self.helper.commands))

    def test_epic_shortcut_can_be_retried_without_reinstall_or_launch(self):
        self.helper.replies["gaming"] = '{"eac":{"status":"security","x64":true,"epic":true,"epicShortcut":false}}'
        self.window.open("games#eac")
        QTest.qWait(300)
        shortcut = self.window.findChild(QObject, "eacEpicShortcut")
        self.assertTrue(shortcut.isVisible())
        self.helper.replies["game-eac"] = '{"ok":false}'
        QMetaObject.invokeMethod(shortcut, "clicked")
        QTest.qWait(60)
        self.assertTrue(shortcut.isVisible())
        self.assertEqual(self.window.property("eacError"), "epic-shortcut")
        self.helper.replies["game-eac"] = '{"ok":true}'
        QMetaObject.invokeMethod(shortcut, "clicked")
        QTest.qWait(60)
        self.assertFalse(shortcut.isVisible())
        self.assertEqual([cmd[2] for cmd in self.helper.commands if cmd[1] == "game-eac"], ["epic-shortcut"] * 2)

    def test_fortnite_requires_a_review_before_applying_and_a_separate_restart(self):
        self.helper.replies["gaming"] = '{"eac":{"status":"check","steam":true}}'
        select_settings_page(self.window, "games")
        QTest.qWait(150)
        action = self.window.findChild(QObject, "eacAction")
        confirm = self.window.findChild(QObject, "eacConfirm")
        self.assertFalse(confirm.isVisible())
        self.helper.replies["game-eac"] = '{"status":"review"}'
        QMetaObject.invokeMethod(action, "clicked")
        QTest.qWait(50)
        self.assertEqual(self.helper.commands[-1][1:], ["game-eac", "check"])
        self.assertFalse(confirm.isVisible())
        QMetaObject.invokeMethod(action, "clicked")
        QTest.qWait(50)
        self.assertTrue(confirm.isVisible())
        self.assertNotIn(["helper", "game-eac", "apply"], self.helper.commands)
        self.helper.replies["game-eac"] = '{"status":"restart"}'
        QMetaObject.invokeMethod(confirm, "clicked")
        QTest.qWait(50)
        self.assertEqual(self.helper.commands[-1][1:], ["game-eac", "apply"])
        self.assertIn("Restart", action.property("text"))
        self.assertNotIn(["helper", "restart"], self.helper.commands)

    def test_managed_game_startup_has_a_reviewed_undo_and_battleye_is_separate(self):
        self.helper.replies["gaming"] = '{"eac":{"status":"check","steam":true,"canUndo":true,"x64":true}}'
        select_settings_page(self.window, "games")
        QTest.qWait(150)
        undo = self.window.findChild(QObject, "eacUndo")
        self.assertTrue(undo.isVisible())
        self.helper.replies["game-eac"] = '{"ok":true}'
        QMetaObject.invokeMethod(self.window.findChild(QObject, "battleyeSteam"), "clicked")
        QTest.qWait(50)
        self.assertEqual(self.helper.commands[-1][1:], ["game-eac", "battleye-runtime"])
        QMetaObject.invokeMethod(undo, "clicked")
        self.assertNotIn(["helper", "game-eac", "undo"], self.helper.commands)
        self.assertFalse(undo.isVisible())
        self.wait_for(self.item("eacRestoreCancel").hasActiveFocus)
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(undo.hasActiveFocus)
        self.assertTrue(self.window.isVisible())
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(self.item("eacRestoreCancel").hasActiveFocus)
        self.assertFalse(self.item("eacEpic").isEnabled())
        self.helper.replies["game-eac"] = '{"status":"restored","canUndo":false}'
        # A second activation of the old button must never submit a restore.
        QMetaObject.invokeMethod(undo, "clicked")
        self.assertNotIn(["helper", "game-eac", "undo"], self.helper.commands)
        QMetaObject.invokeMethod(self.item("eacRestore"), "clicked")
        QTest.qWait(50)
        self.assertEqual(self.helper.commands[-1][1:], ["game-eac", "undo"])
        self.assertFalse(undo.isVisible())
        self.assertNotIn(["helper", "restart"], self.helper.commands)

    def test_double_click_when_scrolling_cannot_accept_a_startup_restore(self):
        self.helper.replies["gaming"] = '{"boost":true,"eac":{"status":"check","canUndo":true,"x64":true,"steam":true}}'
        self.open("games#eac")
        view = self.item("settingsScroller")
        origin, confirm = self.item("eacUndo"), self.item("eacRestore")
        def center(button):
            return button.mapToScene(QPointF(button.width() / 2, button.height() / 2)).toPoint()

        view.setProperty("contentY", view.property("contentY") + origin.mapToItem(view, QPointF()).y() - 130)
        QTest.qWait(40)
        pos = center(origin)
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
        self.wait_for(confirm.isVisible)
        QTest.qWait(60)
        # Reproduce the review moving under the pointer independently of font metrics.
        view.setProperty("contentY", view.property("contentY") + center(confirm).y() - pos.y())
        QTest.qWait(20)
        self.assertTrue(confirm.contains(confirm.mapFromScene(QPointF(pos))))
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
        self.assertNotIn(["helper", "game-eac", "undo"], self.helper.commands)
        self.assertTrue(confirm.isVisible())
        # A separate tap away from the original point can confirm right away.
        tap = center(confirm) + QPoint(-int(confirm.width() / 4), 0)
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, tap)
        self.assertEqual(self.helper.commands.count(["helper", "game-eac", "undo"]), 1)

    def test_game_setup_ignores_outdated_scans_and_waits_for_current_card(self):
        state = {"status": "check", "x64": True, "epic": False}
        self.helper.held_commands.add("gaming")
        self.open("games#eac")
        old = self.helper.pending_commands.pop()
        self.window.loadGaming()
        QTest.qWait(1060)  # Beyond the normal deep link retry window.
        self.assertEqual(self.window.property("pendingAnchor"), "eac")
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps({"eac": state}))
        self.wait_for(lambda: self.window.property("pendingAnchor") == "")
        self.helper.complete(old, '{"eac":{"status":"security","secureBoot":"off"}}')
        self.assertEqual(self.item("eacAction").property("text"), "Check PC")
        self.helper.held_commands.add("game-eac")
        QMetaObject.invokeMethod(self.item("eacEpic"), "clicked")
        install = self.helper.pending_commands.pop()
        self.window.loadGaming()
        self.helper.complete(install, '{"ok":true,"epicShortcut":true}')
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps({"eac": dict(state, status="security")}))
        self.assertEqual(self.item("eacEpic").property("text"), "Open Epic")
        self.assertEqual(self.item("eacAction").property("text"), "Open Security")

    def test_returning_to_game_setup_rechecks_passive_requirements(self):
        self.helper.replies["gaming"] = '{"eac":{"status":"check","secureBoot":"on"}}'
        self.helper.replies["game-eac"] = '{"status":"ready"}'
        self.open("games#eac")
        QMetaObject.invokeMethod(self.item("eacAction"), "clicked")
        self.wait_for(lambda: "passed" in self.item("eacReadiness").property("detail"))
        self.open("security")
        self.helper.replies["gaming"] = '{"eac":{"status":"security","secureBoot":"off"}}'
        self.open("games#eac")
        self.assertEqual(self.item("eacAction").property("text"), "Open Security")
        self.assertEqual([cmd[2] for cmd in self.helper.commands if cmd[1] == "game-eac"], ["check"])

    def test_game_setup_review_is_visible_and_escape_cancels(self):
        self.helper.replies["gaming"] = '{"eac":{"status":"check","x64":true,"steam":true}}'
        self.helper.replies["game-eac"] = '{"status":"review","reversible":false}'
        self.open("games#eac")
        action = self.item("eacAction")
        QMetaObject.invokeMethod(action, "clicked")
        self.wait_for(lambda: "Review" in action.property("text"))
        action.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(self.item("eacCancel").hasActiveFocus)
        review, view = self.item("eacReview"), self.item("settingsScroller")
        self.wait_for(lambda: 0 <= review.mapToItem(view, QPointF()).y() <= view.height() - review.height())
        self.assertIn("cannot undo", review.property("detail"))
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(action.hasActiveFocus)
        self.assertFalse(review.isVisible())
        QMetaObject.invokeMethod(self.item("eacConfirm"), "clicked")
        self.assertEqual([cmd[2] for cmd in self.helper.commands if cmd[1] == "game-eac"], ["check"])
        QMetaObject.invokeMethod(action, "clicked")
        self.helper.replies["game-eac"] = '{"status":"review","reversible":true}'
        QMetaObject.invokeMethod(self.item("eacConfirm"), "clicked")
        self.wait_for(lambda: not self.window.property("eacBusy"))
        self.assertFalse(review.isVisible())
        self.assertEqual(self.helper.commands[-1][1:], ["game-eac", "apply-custom"])
        QMetaObject.invokeMethod(action, "clicked")
        self.assertNotIn("cannot undo", review.property("detail"))

    def test_last_game_refreshes_without_replacing_preferences_or_polling(self):
        self.helper.replies["gaming"] = '{"boost":true}'
        self.helper.replies["game-session"] = '[]'
        select_settings_page(self.window, "games")
        QTest.qWait(150)
        row = self.window.findChild(QObject, "gameSessionSummary")
        self.assertFalse(row.isVisible())
        self.helper.replies["game-session"] = '["tracked","boost","voice","downloads","shaders","budget","heat","gpu:NVIDIA RTX A500"]'
        self.window.loadGameSession()
        QTest.qWait(100)
        self.assertTrue(row.isVisible())
        for label in ("Game boost", "cool off", "NVIDIA RTX A500"):
            self.assertIn(label, row.property("detail"))
        toggle = self.window.findChild(QObject, "gameSessionToggle")
        extra = self.window.findChild(QObject, "gameSessionDetails")
        self.assertTrue(toggle.isVisible())
        self.assertFalse(extra.isVisible())
        QMetaObject.invokeMethod(toggle, "clicked")
        QTest.qWait(50)
        self.assertTrue(extra.isVisible())
        self.assertEqual(len(row.property("actions").toVariant()), 4)
        QMetaObject.invokeMethod(toggle, "clicked")
        self.assertFalse(extra.isVisible())
        self.assertTrue(self.window.findChild(QObject, "gameBoostSetting").property("checked"))
        self.helper.replies["game-session"] = '["tracked"]'
        self.window.loadGameSession()
        QTest.qWait(100)
        self.assertEqual(row.property("detail"), "No automatic boost recorded")
        self.assertFalse(toggle.isVisible())
        self.helper.replies["game-session"] = "{}"
        self.window.loadGameSession()
        QTest.qWait(100)
        self.assertFalse(row.isVisible())

    def test_game_boost_only_on_supported_pcs_and_keeps_saved_choice_on_error(self):
        self.helper.replies['gaming'] = json.dumps({'boost': None})
        select_settings_page(self.window, 'games')
        QTest.qWait(150)
        row = self.window.findChild(QObject, 'gameBoostSetting')
        self.assertFalse(row.isVisible())
        option = self.window.findChild(QObject, 'steamBatteryGpuSetting')
        self.assertFalse(option.isVisible())
        self.window.setProperty('gameInfo', {'boost': True, 'overlay': True, 'steamGPU': 'RTX A500',
                                             'steamPerGame': True, 'steamBatteryGpu': True})
        QTest.qWait(50)
        self.assertTrue(row.isVisible())
        self.assertTrue(row.property('checked'))
        self.assertIn('RTX A500', row.property('detail'))
        self.assertIn('limit busy background apps', row.property('detail'))
        self.assertIn('Steam can stay open', row.property('detail'))
        self.assertTrue(option.isVisible())
        self.assertTrue(option.property('checked'))
        self.assertIn('RTX A500', option.property('detail'))
        self.helper.replies['steam-battery-gpu'] = json.dumps({'saved': True, 'enabled': False})
        QMetaObject.invokeMethod(option, 'tapped')
        QTest.qWait(80)
        self.assertEqual(self.helper.commands[-1][1:], ['steam-battery-gpu', 'off'])
        self.assertFalse(option.property('checked'))
        self.assertTrue(row.property('checked'))
        self.helper.replies['steam-battery-gpu'] = json.dumps({'saved': False, 'enabled': False})
        QMetaObject.invokeMethod(option, 'tapped')
        QTest.qWait(80)
        self.assertEqual(self.helper.commands[-1][1:], ['steam-battery-gpu', 'on'])
        self.assertFalse(option.property('checked'))
        self.assertIn('Could not save', option.property('detail'))
        self.helper.replies['game-boost'] = json.dumps({'saved': True, 'enabled': False})
        QMetaObject.invokeMethod(row, 'tapped')
        QTest.qWait(80)
        self.assertEqual(self.helper.commands[-1][1:], ['game-boost', 'off'])
        self.assertFalse(row.property('checked'))
        self.assertNotIn('RTX A500', row.property('detail'))
        self.assertFalse(option.isVisible())
        self.assertTrue(self.window.property('gameInfo').toVariant()['overlay'])
        self.helper.replies['game-boost'] = json.dumps({'saved': False, 'enabled': False})
        QMetaObject.invokeMethod(row, 'tapped')
        QTest.qWait(80)
        self.assertEqual(self.helper.commands[-1][1:], ['game-boost', 'on'])
        self.assertFalse(row.property('checked'))
        self.assertIn('Try again', row.property('detail'))

    def test_game_preferences_survive_slow_replies_after_leaving_the_page(self):
        state = dict(steamBatteryGpu=True, boost=True, overlay=False)
        self.helper.replies["gaming"] = json.dumps(state)
        self.open("games")
        self.helper.held_commands.update(["steam-battery-gpu", "game-boost"])
        for control in ("steamBatteryGpuSetting", "gameBoostSetting"):
            QMetaObject.invokeMethod(self.item(control), "tapped")
        self.open("about")
        self.helper.held_commands.add("gaming")
        self.open("games")
        refill = self.helper.pending_commands.pop()
        for control in ("steamBatteryGpuSetting", "gameBoostSetting"):
            self.assertFalse(self.item(control).property("tappable"))
        self.assertEqual(len(self.helper.pending_commands), 2)
        for ticket in self.helper.pending_commands[:]:
            self.helper.complete(ticket, '{"saved":true,"enabled":false}')
        self.helper.complete(refill, json.dumps(state))
        QTest.qWait(80)
        self.assertFalse(self.item("gameBoostSetting").property("checked"))
        self.assertFalse(self.item("steamBatteryGpuSetting").property("checked"))

    def test_overlay_tracks_saved_state_and_accepts_a_retry(self):
        self.helper.replies["gaming"] = '{"overlay":false}'
        self.open("games")
        row = self.item("gameOverlaySetting")
        self.helper.held_commands.update(["overlay", "gaming"])
        for output, code in [('{"saved":false,"enabled":false}', 0), ("bad reply", 1)]:
            QMetaObject.invokeMethod(row, "tapped")
            QMetaObject.invokeMethod(row, "tapped")
            self.assertFalse(row.property("checked"))
            self.assertFalse(row.property("tappable"))
            self.assertEqual(len(self.helper.pending_commands), 1)
            self.helper.complete(self.helper.pending_commands.pop(), output, code)
            self.assertTrue(row.property("tappable"))
            self.assertFalse(row.property("checked"))
            self.assertIn("Try again", row.property("detail"))
        self.window.loadGaming()
        refill = self.helper.pending_commands.pop()
        for on in (True, False):
            QMetaObject.invokeMethod(row, "tapped")
            self.assertEqual(self.helper.commands[-1][1:], ["overlay", "on" if on else "off"])
            self.helper.complete(self.helper.pending_commands.pop(), json.dumps(dict(saved=True, enabled=on)))
            self.assertEqual(row.property("checked"), on)
            self.assertNotIn("Try again", row.property("detail"))
        # A scan can read the intermediate state even when both clicks have finished.
        self.helper.complete(refill, '{"overlay":true}')
        self.assertFalse(row.property("checked"))

    def test_overlay_scope_stays_with_its_switch_through_a_save_and_a_slow_scan(self):
        state = dict(overlay=False, overlayAll=False)
        self.helper.replies["gaming"] = json.dumps(state)
        self.open("games")
        base = self.item("gameOverlaySetting")
        extra = self.item("gameOverlayAllSetting")
        self.assertFalse(extra.isVisible())
        self.helper.held_commands.update(["overlay", "overlay-all", "gaming"])
        def tap(item, command):
            QMetaObject.invokeMethod(item, "tapped")
            self.assertEqual(self.helper.commands[-1][1:], command)
            self.assertFalse(base.property("tappable"))
            self.assertFalse(extra.property("tappable"))
            return self.helper.pending_commands.pop()
        self.helper.complete(tap(base, ["overlay", "on"]), '{"saved":true,"enabled":true}')
        self.assertTrue(extra.isVisible())
        self.assertFalse(extra.property("checked"))
        self.window.loadGaming()
        scan = self.helper.pending_commands.pop()
        request = tap(extra, ["overlay-all", "on"])
        QMetaObject.invokeMethod(base, "tapped")
        self.assertFalse(self.helper.pending_commands)
        self.helper.complete(request, '{"saved":true,"enabled":true}')
        self.helper.complete(scan, json.dumps(state))
        self.assertTrue(base.property("checked") and extra.property("checked"))
        self.helper.complete(tap(extra, ["overlay-all", "off"]), '{"saved":false,"enabled":true}')
        self.assertIn("Try again", extra.property("detail"))
        self.assertTrue(extra.property("checked"))
        self.helper.complete(tap(base, ["overlay", "off"]), '{"saved":true,"enabled":false}')
        self.assertFalse(extra.isVisible())
        self.helper.complete(tap(base, ["overlay", "on"]), '{"saved":true,"enabled":true}')
        self.assertFalse(extra.property("checked"))
        self.assertNotIn("Try again", extra.property("detail"))

    def test_game_switches_keep_changes_made_during_device_discovery(self):
        keys = dict(ready=True, supported=True, enabled=False)
        info = dict(functionKeys=keys, replay=True, boost=True, eac=dict(status="security", epic=True))
        self.helper.replies["gaming"] = json.dumps(info)
        self.open("games")
        replay, function = self.item("gameReplaySetting"), self.item("gameFunctionKeysSetting")
        self.helper.held_commands.update(["replay", "game-function-keys", "gaming"])
        for control in (function, replay):
            QMetaObject.invokeMethod(control, "tapped")
            QMetaObject.invokeMethod(control, "tapped")
            self.assertFalse(control.property("tappable"))
        self.assertTrue(replay.property("checked"))
        self.assertFalse(function.property("checked"))
        self.assertEqual(len(self.helper.pending_commands), 2)
        self.window.loadGaming()
        refill = self.helper.pending_commands.pop()
        self.helper.complete(self.helper.pending_commands.pop(), '{"replay":false}')
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps({"functionKeys": dict(keys, enabled=True)}))
        self.helper.complete(refill, json.dumps(info))
        self.assertFalse(replay.property("checked"))
        self.assertTrue(function.property("checked"))
        self.assertTrue(self.window.property("gameInfo").toVariant()["eac"]["epic"])
        for control in (function, replay):
            QMetaObject.invokeMethod(control, "tapped")
            self.helper.complete(self.helper.pending_commands.pop(), 'broken', 1)
            self.assertTrue(control.property("tappable"))
        self.assertFalse(replay.property("checked"))
        self.assertTrue(function.property("checked"))
        self.assertIn("Could not save", function.property("detail"))

    def test_game_function_keys_show_actual_readiness_and_use_saved_preference(self):
        self.helper.replies['gaming'] = json.dumps({'functionKeys': {'supported': True, 'ready': False, 'enabled': True}})
        select_settings_page(self.window, 'games')
        QTest.qWait(150)
        row = self.window.findChild(QObject, 'gameFunctionKeysSetting')
        self.assertIsNotNone(row)
        self.assertFalse(row.property('tappable'))
        self.window.setProperty('gameInfo', {'functionKeys': {'supported': True, 'ready': True, 'enabled': True}})
        QTest.qWait(50)
        self.assertTrue(row.property('tappable'))
        self.assertIn('Hold Fn', row.property('detail'))
        self.helper.replies['game-function-keys'] = json.dumps({'functionKeys': {'supported': True, 'ready': True, 'enabled': False}})
        QMetaObject.invokeMethod(row, 'tapped')
        QTest.qWait(80)
        self.assertEqual(self.helper.commands[-1][1:], ['game-function-keys', 'off'])
        self.assertFalse(self.window.property('gameInfo').toVariant()['functionKeys']['enabled'])
        self.assertIn('Hold Fn for F1', row.property('detail'))
        self.assertIn('Fn+Esc', row.property('detail'))
        self.helper.replies['game-function-keys'] = json.dumps({'functionKeys': {'supported': True, 'ready': True, 'enabled': True}})
        QMetaObject.invokeMethod(row, 'tapped')
        QTest.qWait(80)
        self.assertEqual(self.helper.commands[-1][1:], ['game-function-keys', 'on'])
        self.assertTrue(row.property('checked'))

    def test_mouse_settings_opens_the_wheel_profile_editor(self):
        from PySide6.QtQuick import QQuickItem
        select_settings_page(self.window, "input")
        row = self.window.findChild(QQuickItem, "wheelScrollingSettings")
        self.assertIsNotNone(row)
        row.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertIn(["helper", "utilities", "wheel-scrolling"], self.helper.commands)

    def test_battery_details_distinguish_charging_from_drain(self):
        self.helper.replies['status'] = json.dumps(dict(battery=70, plugged=False, charging=False,
            minutes=90, watts=22.1, energyWh=33.1, fullWh=47.4, batteryHealth=90.2))
        select_settings_page(self.window, 'power')
        QTest.qWait(200)
        energy = self.window.findChild(QObject, 'batteryEnergyRow')
        draw = self.window.findChild(QObject, 'batteryDrawRow')
        health = self.window.findChild(QObject, 'batteryHealthRow')
        self.assertIsNotNone(energy)
        self.assertIn('33.1', energy.property('detail'))
        self.assertIn('47.4', energy.property('detail'))
        self.assertIn('22.1', draw.property('title'))
        self.assertIn('90%', health.property('title'))
        state = self.window.findChild(QObject, 'batteryStatusRow')
        self.assertIn('current usage', state.property('detail'))
        self.window.setProperty('info', dict(battery=80, plugged=True, charging=False, minutes=None, watts=None,
            energyWh=37.7, fullWh=47.4, batteryHealth=90.2))
        self.assertFalse(draw.property('visible'))
        self.assertIn('charging paused', state.property('detail'))

    def test_input_deep_link_loads_devices_when_window_is_first_exposed(self):
        self.activity = self.games.WindowActivity()
        hidden = QWindow()
        self.activity.watch(hidden)
        self.engine.rootContext().setContextProperty("windowActivity", self.activity)
        self.helper.replies["input"] = json.dumps({"touchpads": [{"name": "Built-in pad", "id": "a" * 64}]})
        self.open("input#touchpad-clicks")
        self.assertFalse(self.window.property("pollingActive"))
        self.assertNotIn(["helper", "input"], self.helper.commands)
        self.app.processEvents()
        self.activity.watch(self.window)
        self.wait_for(lambda: bool(self.window.property("inputInfo").toVariant().get("touchpads")))
        self.assertEqual(self.window.property("currentAnchor"), "touchpad-clicks")

    def test_focus_controls_open_from_utilities_and_preserve_custom_hover_delay(self):
        from PySide6.QtQuick import QQuickItem
        state = dict(policy="FocusUnderMouse", first="custom", delay=457)
        self.helper.replies["input"] = json.dumps(dict(windowFocus=state))
        self.open("input#window-focus")
        policy = self.window.findChild(QQuickItem, "windowFocusPolicy")
        delay = self.window.findChild(QQuickItem, "windowFocusDelay")
        first = self.window.findChild(QQuickItem, "windowFirstClick")
        self.wait_for(lambda: delay.isVisible() and delay.property("currentIndex") >= 0)
        self.assertEqual(delay.property("times").toVariant()[delay.property("currentIndex")], 457)
        self.assertEqual(policy.property("current"), "")
        self.assertEqual(first.property("current"), "custom")
        self.assertFalse(any(c[1] == "window-focus" for c in self.helper.commands))
        self.helper.replies["window-focus"] = json.dumps(dict(ok=True, state=dict(state, policy="ClickToFocus")))
        click = next(item for item in policy.childItems()[0].childItems()
                     if (item.property("modelData") or [""])[0] == "click")
        click.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Space)
        self.wait_for(lambda: policy.property("current") == "click")
        self.assertFalse(delay.isVisible())
        self.assertEqual(first.property("current"), "custom")
        self.assertIn(["helper", "window-focus", "policy", "click"], self.helper.commands)

    def test_disk_key_search_waits_for_security_and_only_navigates(self):
        from PySide6.QtQuick import QQuickItem
        self.window.resize(640, 450)
        self.helper.held_commands.add("security")
        self.open("security#security-recovery")
        self.wait_for(lambda: self.helper.pending_commands)
        QTest.qWait(1100)
        self.assertEqual(self.window.property("pendingAnchor"), "security-recovery")
        self.assertEqual(self.window.property("anchorAttempts"), 0)
        # Simulate a result arriving during page entry without racing a
        # timer. The outline should track the row throughout the slide.
        loader = self.item("settingsPageLoader")
        loader.setProperty("shift", 8.0)
        state = dict(secureBoot="off", secureBootStage="certificate", keyTrusted=True,
                     encrypted=True, encryptionSetup="complete", canCheckRecovery=True, canAddRecovery=True)
        self.helper.held_commands.remove("security")
        self.helper.done.emit(self.helper.pending_commands.pop(), json.dumps(state), 0, "")
        row = self.window.findChild(QQuickItem, "search-security-recovery")
        self.wait_for(row.hasActiveFocus)
        self.assertFalse(self.window.property("pendingAnchor"))
        outline = self.item("searchHighlightOutline")
        self.assertTrue(outline.isVisible())
        for offset in (8.0, 3.5, 0.0):
            loader.setProperty("shift", offset)
            self.assertAlmostEqual(outline.mapToItem(row, QPointF()).y(), -2.0, delta=0.1)
        scroller = self.window.findChild(QQuickItem, "settingsScroller")
        for key in ("security-check-recovery", "security-add-recovery"):
            button = self.window.findChild(QQuickItem, key)
            self.assertTrue(button.isVisible())
            y = button.mapToItem(scroller, QPointF()).y()
            self.assertGreaterEqual(y, 0)
            self.assertLessEqual(y + button.height(), scroller.height())
        self.assertFalse(self.window.property("securityConfirmation"))
        for encrypted, setup in ((False, "complete"), (True, "pending"), (None, "unknown")):
            with self.subTest(encrypted=encrypted, setup=setup):
                self.helper.replies["security"] = json.dumps(dict(
                    state, encrypted=encrypted, encryptionSetup=setup))
                self.open("security#security-recovery")
                self.wait_for(self.window.findChild(QQuickItem, "search-security-encryption").hasActiveFocus)
                self.assertFalse(row.isVisible())
        self.assertFalse({"disk-recovery", "disk-recovery-check", "secure-boot-apply",
                          "restart", "firmware-setup", "trust-key"} & {c[1] for c in self.helper.commands})

    def test_late_disk_reply_does_not_follow_the_user_to_another_page(self):
        self.helper.held_commands.add("security")
        self.open("security#security-recovery")
        self.wait_for(lambda: self.helper.pending_commands)
        self.open("light")
        self.helper.done.emit(self.helper.pending_commands.pop(),
                              '{"secureBoot":"off","encrypted":true,"encryptionSetup":"complete"}', 0, "")
        self.wait_for(lambda: self.window.property("securityChecked"))
        QTest.qWait(120)
        self.assertEqual(self.window.property("page"), "light")
        self.assertFalse(self.window.property("pendingAnchor"))
        self.assertIsNone(self.window.property("highlightedItem"))

    def test_window_focus_link_waits_for_device_rows_before_scrolling(self):
        from PySide6.QtQuick import QQuickItem
        self.helper.held_commands.add("input")
        self.open("input#window-focus")
        self.wait_for(lambda: self.helper.pending_commands)
        QTest.qWait(1050)
        self.assertEqual(self.window.property("pendingAnchor"), "window-focus")
        devices = dict(mouse=dict(speed=40, natural=False, left=False), touchpad=dict(speed=50, tap=True, typing=True),
                       touchpads=[dict(name="Built-in touchpad", id="a" * 64, tap=True, fingers=3)],
                       windowFocus=dict(policy="ClickToFocus", first="pass", delay=300))
        self.helper.replies["input"] = json.dumps(devices)
        self.helper.held_commands.remove("input")
        self.helper.done.emit(self.helper.pending_commands.pop(), json.dumps(devices), 0, "")
        self.wait_for(lambda: not self.window.property("pendingAnchor"))
        scroller = self.window.findChild(QQuickItem, "settingsScroller")
        heading = self.window.findChild(QQuickItem, "search-window-focus").mapToItem(scroller, QPointF(0, 0))
        control = self.window.findChild(QQuickItem, "windowFirstClick").mapToItem(scroller, QPointF(0, 0))
        self.assertLessEqual(0, heading.y())
        self.assertLess(heading.y(), 65)
        self.assertLess(control.y(), scroller.height())
        first = self.window.findChild(QQuickItem, "windowFirstClick")
        self.assertLessEqual(first.mapToItem(scroller, QPointF(first.width(), 0)).x(), scroller.width() - 32)

    def test_visible_touchpad_list_follows_native_hotplug_signals(self):
        from PySide6.QtDBus import QDBusConnection, QDBusMessage

        bus = QDBusConnection.sessionBus()
        self.helper.replies["input"] = json.dumps({"touchpads": []})
        self.open("input#touchpad-clicks")
        self.wait_for(lambda: "touchpads" in self.window.property("inputInfo").toVariant())
        watcher = self.window.findChild(QObject, "touchpadDevicesWatcher")
        self.assertTrue(watcher.setProperty("service", bus.baseService()))
        pad = {"name": "External pad", "id": "b" * 64}
        for member, pads in (("deviceAdded", [pad]), ("deviceRemoved", [])):
            self.helper.replies["input"] = json.dumps({"touchpads": pads})
            signal = QDBusMessage.createTargetedSignal(bus.baseService(), watcher.property("path"),
                                                       watcher.property("iface"), member)
            signal.setArguments(["event9"])
            self.assertTrue(bus.send(signal))
            self.wait_for(lambda: self.window.property("inputInfo").toVariant()["touchpads"] == pads)

    def test_touchpad_switches_reported_choices_and_counts_actual_buttons(self):
        from PySide6.QtQuick import QQuickItem
        def item(name):
            return self.window.findChild(QQuickItem, name)

        full = dict(name="Built-in pad", id="a" * 64, tap=True, fingers=3, drag=True,
                    map="secondary", method="areas", methods=["areas", "fingers"])
        small = dict(name="External pad", id="b" * 64, tap=True, fingers=1, drag=False)
        self.helper.replies["input"] = json.dumps(dict(touchpads=[full, small]))
        self.open("input#touchpad-clicks")
        # Finish the anchored page navigation before sending device-selection keys:
        # its deferred reveal focuses the section caption after input discovery.
        self.wait_for(lambda: self.window.property("pendingAnchor") == ""
                      and item("touchpadTapButtons").isVisible())
        selector = item("clickTouchpadDevice")
        self.assertTrue(selector.isVisible())
        self.assertEqual(selector.property("currentIndex"), 0)
        selector.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Down)
        self.wait_for(lambda: selector.property("currentIndex") == 1)
        self.assertFalse(item("touchpadPressMethod").isVisible())
        self.assertFalse(item("touchpadTapButtons").isVisible())
        self.helper.held_commands.add("touchpad-click")
        row = item("touchpadTapEnabled")
        row.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.helper.commands.count(["helper", "touchpad-click", small["id"], "tap", "off"]), 1)
        self.helper.done.emit(self.helper.pending_commands.pop(), json.dumps({"ok": True,
            "pads": [full, dict(small, tap=False)]}), 0, "")
        self.wait_for(lambda: not row.property("checked"))

        toggle = item("touchpadTestToggle")
        toggle.forceActiveFocus(); QTest.keyClick(self.window, Qt.Key_Return)
        view = item("settingsScroller"); area = item("touchpadClickTest")
        self.wait_for(area.isVisible)
        y = area.mapToItem(view, QPointF(0, 0)).y() + view.property("contentY")
        view.setProperty("contentY", max(0, min(view.property("contentHeight") - view.height(), y - 24)))
        QTest.qWait(70)
        pt = area.mapToScene(QPointF(area.width() / 2, area.height() / 2)).toPoint()
        for button in (Qt.LeftButton, Qt.RightButton, Qt.MiddleButton):
            QTest.mouseClick(self.window, button, pos=pt)
        panel = area
        while panel and panel.metaObject().indexOfProperty("primary") < 0:
            panel = panel.parentItem()
        self.assertEqual([panel.property(key) for key in ("primary", "secondary", "middle")], [1, 1, 1])
        self.capture("touchpad-clicks")
        self.assertEqual(selector.property("displayText"), small["name"])
        self.assertLessEqual(panel.width(), panel.parentItem().width() + 1)
        selector.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Up)
        self.wait_for(lambda: item("touchpadPressMethod").isVisible())
        self.capture("finger-clicks")

    def test_mouse_settings_opens_extra_click_preferences(self):
        from PySide6.QtQuick import QQuickItem
        select_settings_page(self.window, "input")
        row = self.window.findChild(QQuickItem, "extraClickSettings")
        self.assertIsNotNone(row)
        row.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertIn(["helper", "utilities", "extra-clicks"], self.helper.commands)

    def test_default_apps_opens_last_window_preferences(self):
        from PySide6.QtQuick import QQuickItem
        select_settings_page(self.window, "apps")
        row = self.window.findChild(QQuickItem, "quitOnCloseSettings")
        self.assertIsNotNone(row)
        row.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertIn(["helper", "utilities", "quit-on-close"], self.helper.commands)

    def test_sound_settings_opens_the_media_key_editor(self):
        from PySide6.QtQuick import QQuickItem
        select_settings_page(self.window, "sound")
        row = self.window.findChild(QQuickItem, "mediaKeySettings")
        self.assertIsNotNone(row)
        row.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertIn(["helper", "utilities", "media-keys"], self.helper.commands)

    def test_first_page_is_visible_immediately_and_only_navigation_fades(self):
        self.assertTrue(self.window.title())
        self.assertFalse(self.item("windowTitleLabel").isVisible())
        self.assertTrue(self.item("windowClose").isVisible())
        loader = self.window.findChild(QObject, "settingsPageLoader")
        self.assertEqual(self.page_fades.count(), 0)
        self.assertEqual((loader.opacity(), loader.property("shift")), (1, 0))
        select_settings_page(self.window, "power")
        if self.window.property("speed") > 0:
            self.wait_for(lambda: self.page_fades.count() > 0)
        else:
            self.assertEqual(self.page_fades.count(), 0)
        self.wait_for(lambda: loader.opacity() == 1 and loader.property("shift") == 0)

    def test_rapid_page_changes_finish_on_the_last_selection(self):
        for page in ("security", "apps", "wifi", "storage", "light"):
            self.window.setProperty("page", page)
        select_settings_page(self.window, "power")
        loader = self.window.findChild(QObject, "settingsPageLoader")
        self.assertTrue(loader.property("source").toString().endswith("SettingsPower.qml"))
        self.assertEqual(self.window.property("page"), "power")
        self.assertFalse(self.errors, "\n".join(self.errors))

    def test_display_colors_are_searchable_with_an_in_place_test(self):
        self.helper.replies["display-state"] = json.dumps({
            "sizes": [{"name": "eDP-1", "width": 3840, "height": 2400, "scale": 200, "highDensity": True}],
            "features": [{"name": "eDP-1", "hdr": False, "vrr": None}],
        })
        self.open("display#color")
        self.wait_for(lambda: self.window.property("pendingAnchor") == "")
        self.assertIn(["helper", "display-state"], self.helper.commands)
        self.assertNotIn(["helper", "display-sizes"], self.helper.commands)
        self.assertTrue(self.item("screenSizeRow-eDP-1").isVisible())
        profiles = self.item("openColorProfiles")
        profiles.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: ["helper", "kde", "display"] in self.helper.commands)
        self.capture("display-colors")

        parent_size = self.window.size()
        start_test = self.item("openDisplayTest")
        start_test.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        test_window = self.window.findChild(QWindow, "displayTestWindow")
        self.assertIsNotNone(test_window)
        self.wait_for(test_window.isVisible)
        self.wait_for(lambda: self.app.focusWindow() == test_window)
        self.assertEqual(test_window.visibility(), QWindow.FullScreen)
        self.assertEqual(test_window.screen(), self.window.screen())
        if os.environ.get("MONET_NAV_CAPTURE"):
            path = Path(os.environ["MONET_NAV_CAPTURE"]) / "display-test.png"
            self.assertTrue(test_window.grabWindow().save(str(path)))
        escape = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
        QGuiApplication.sendEvent(test_window, escape)
        self.wait_for(lambda: not test_window.isVisible())
        self.assertEqual(self.window.size(), parent_size)

    def test_lan_opens_from_quick_settings_and_search_at_its_section(self):
        # Quick Settings' LAN tile and the search's "LAN settings" both open wifi#lan.
        lan = next(entry for entry in quick_helper().search_catalog() if entry["id"] == "lan")
        self.assertEqual(lan["target"], "wifi#lan")
        self.helper.replies["lan"] = json.dumps(dict(available=True, devices=[
            dict(device="enp1s0", profile="Wired connection 1", state="connected", ipv4=["192.0.2.2/24"],
                 ipv6=[], gateways=["192.0.2.1"], dns=["192.0.2.53"])]))
        self.open(lan["target"])
        self.wait_for(lambda: self.window.property("pendingAnchor") == "")
        self.assertEqual(self.window.property("page"), "wifi")
        caption = self.item("search-lan")
        self.assertTrue(caption.isVisible())
        self.assertEqual(self.window.property("highlightedItem"), caption)
        # Found by name in the window's items: wrapping every QObject in the window (timers,
        # attached objects) tripped an assertion in Fedora's PySide in the next test.
        manage = self.item("manageWiredConnections")
        manage.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: ["helper", "kde", "wifi"] in self.helper.commands)

    def test_windows_only_reads_games_after_a_current_ready_result(self):
        helper = self.helper
        helper.held_commands.add("about")
        helper.replies["windows-setup-status"] = '{"status":"not-found","active":false}'
        self.open("windows")
        self.window.load()
        self.assertEqual(helper.commands.count(["helper", "about", "windows"]), 1)
        first = helper.pending_commands.pop()
        self.open("light")
        self.open("windows")
        helper.complete(first, '{"windows":"Ready"}', 0, "")
        self.wait_for(lambda: len(helper.pending_commands) == 1)
        helper.complete(helper.pending_commands.pop(), '{"windows":"Not found"}', 0, "")
        self.wait_for(lambda: self.item("checkWindowsSpace").isVisible())
        self.assertFalse(any(c[1] in ("library", "windows-library", "game-marks", "games", "ready")
                             for c in helper.commands))
        helper.held_commands.clear()
        self.open("updates")
        self.assertIn(["helper", "about", "updates"], helper.commands)

    def test_windows_probe_retries_once_and_can_recover_without_a_restart(self):
        helper = self.helper
        helper.replies["about"] = '{"windows":"Unavailable"}'
        self.open("windows")
        retry = self.item("retryWindowsCheck")
        self.wait_for(retry.isVisible)
        self.assertEqual(helper.commands.count(["helper", "about", "windows"]), 2)
        self.assertFalse(self.item("checkWindowsSpace").isVisible())
        self.assertFalse(self.item("windowsSwitch").isVisible())
        helper.replies["about"] = '{"windows":"Ready"}'
        helper.replies["windows-library"] = '{"games":[],"updated":50}'
        retry.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.item("windowsGamesEmpty").isVisible())
        self.assertFalse(retry.isVisible())
        self.assertTrue(self.item("windowsSwitch").isVisible())
        self.assertEqual(self.window.property("gamesUpdated"), 50)
        self.assertEqual(helper.commands.count(["helper", "windows-library"]), 1)
        self.assertFalse(any(c[1] in ("windows-setup-start", "restart", "library", "game-marks") for c in helper.commands))

    def test_windows_tiles_keep_the_last_valid_list_and_retry_just_the_failed_read(self):
        # Layout binding loops go to Qt's message handler, outside engine.warnings.
        from PySide6.QtCore import qInstallMessageHandler
        loops = []
        def watch(kind, context, message):
            if "LibraryStatus" in message and "Binding loop" in message:
                loops.append(message)
            if previous:
                previous(kind, context, message)
        previous = qInstallMessageHandler(watch)
        self.addCleanup(qInstallMessageHandler, previous)
        helper = self.helper
        helper.replies["about"] = '{"windows":"Ready"}'
        helper.held_commands.add("windows-library")
        self.open("windows")
        status = self.item("windowsLibraryStatus")
        empty = self.item("windowsGamesEmpty")
        self.assertTrue(status.isVisible() and status.property("busy"))
        self.assertFalse(empty.isVisible())
        game = dict(id="steam:730", name="Counter-Strike 2", here=True, art="")
        helper.complete(helper.pending_commands.pop(), json.dumps(dict(games=[game], updated=100)), 0, "")
        self.wait_for(lambda: not status.isVisible())
        self.window.loadWindowsGames()
        self.window.loadWindowsGames()
        self.assertEqual(len(helper.pending_commands), 1)
        helper.complete(helper.pending_commands.pop(), '{"games":[null]}', 0, "")
        self.assertEqual(self.window.property("games").toVariant(), [game])
        self.assertEqual(self.window.property("gamesUpdated"), 100)
        retry = self.item("libraryRetry")
        self.wait_for(retry.isVisible)
        self.wait_for(lambda: status.height() >= retry.height() > 0)
        retry.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: len(helper.pending_commands) == 1)
        helper.complete(helper.pending_commands.pop(), '{"games":[],"updated":0}', 0, "")
        self.wait_for(empty.isVisible)
        self.assertEqual(helper.commands.count(["helper", "about", "windows"]), 1)
        self.assertEqual(self.window.property("gamesUpdated"), 0)
        self.assertFalse(status.isVisible())
        self.wait_for(self.item("windowsSwitch").hasActiveFocus)
        self.assertIsNone(self.window.property("asking"))
        self.assertEqual(loops, [])

    def test_monet_only_checks_the_drive_before_offering_windows_setup(self):
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"not-found"}', "library": "[]",
                                    "windows-setup-status": '{"status":"not-found"}'})
        self.open("windows")
        self.wait_for(lambda: not self.item("windowsSwitch").isVisible())
        self.assertFalse(self.item("startWindowsSetup").isVisible())
        self.assertFalse(self.item("chooseWindowsIso").isVisible())
        self.assertNotIn(["helper", "windows-setup-start"], self.helper.commands)
        check = self.item("checkWindowsSpace")
        self.assertTrue(check.isVisible())
        self.assertNotIn(["helper", "windows-check-space"], self.helper.commands)
        for space in ({"state": "short", "availableGiB": 4}, {"state": "unsupported"}, {"state": "existing"},
                      {"state": "update"}, {"state": "available", "token": "bad"}):
            self.helper.replies["windows-check-space"] = json.dumps(space)
            count = self.helper.commands.count(["helper", "windows-check-space"])
            check.forceActiveFocus()
            QTest.keyClick(self.window, Qt.Key_Return)
            self.wait_for(lambda: self.helper.commands.count(["helper", "windows-check-space"]) > count)
            self.wait_for(lambda: check.property("enabledPill"))
            self.assertFalse(self.item("startWindowsSetup").isVisible())
            switch = self.item("windowsSwitch")
            self.assertEqual(switch.isVisible(), space["state"] == "existing")
            if switch.isVisible():
                switch.forceActiveFocus()
                QTest.keyClick(self.window, Qt.Key_Return)
                self.assertFalse(check.isVisible())
                QTest.keyClick(self.window, Qt.Key_Escape)
                self.assertTrue(check.isVisible())
                self.assertNotIn(["monet", "windows"], self.helper.commands)
        self.helper.replies["windows-check-space"] = json.dumps({"state": "available", "windowsGiB": 123,
            "setupGiB": 10, "drive": "/dev/sda", "token": "a" * 64})
        check.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(self.item("startWindowsSetup").isVisible)
        self.assertIn("123", self.item("windowsSetupDetail").property("text"))
        self.assertIn("/dev/sda", self.item("windowsSetupDetail").property("text"))
        self.assertFalse(any("windows-setup-start" in c for c in self.helper.commands))
        self.item("startWindowsSetup").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: ["helper", "windows-setup-start", "--space", "a" * 64] in self.helper.commands)
        self.assertNotIn(["monet", "windows"], self.helper.commands)

    def test_windows_usb_writer_is_separate_from_local_setup(self):
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"waiting"}', "library": "[]",
                                    "windows-setup-status": '{"status":"waiting"}',
                                    "windows-usb-status": '{"state":"new"}'})
        self.open("windows#windows-usb")
        button = self.item("windowsUsb")
        self.wait_for(lambda: button.property("enabledPill"))
        self.assertNotIn(["helper", "windows-usb-start"], self.helper.commands)
        self.helper.replies["windows-usb-status"] = '{"state":"ready","edition":"Windows 11 Home"}'
        button.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: button.property("text") == self.words.i18n("Open USB writer…"))
        self.assertIn(["helper", "windows-usb-start"], self.helper.commands)
        self.assertNotIn(["helper", "windows-usb-open"], self.helper.commands)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: ["helper", "windows-usb-open"] in self.helper.commands)
        self.assertFalse(any("windows-setup-start" in c for c in self.helper.commands))

    def test_windows_usb_retries_only_the_check_and_keeps_progress(self):
        self.helper.replies.update({"library": "[]", "windows-setup-status": '{"status":"waiting"}'})
        self.helper.held_commands.update(("windows-usb-status", "windows-usb-progress"))
        self.open("windows#windows-usb")
        button = self.item("windowsUsb")
        row = self.item("search-windows-usb")

        def finish(method, body, code=0):
            self.wait_for(lambda: self.helper.pending_commands)
            self.assertEqual(len(self.helper.pending_commands), 1)
            ticket = self.helper.pending_commands.pop()
            self.assertEqual(self.helper.methods[ticket], method)
            self.helper.complete(ticket, body, code)

        finish("windows-usb-status", "", 1)
        finish("windows-usb-status", '{"state":"working","percent":63}')
        self.assertIn("63", row.property("detail"))
        self.assertFalse(button.property("enabledPill"))
        QTest.qWait(3150)
        finish("windows-usb-progress", "broken")
        self.assertIn("63", row.property("detail"))
        finish("windows-usb-progress", '{"state":"idle"}')
        self.assertFalse(button.property("enabledPill"))
        finish("windows-usb-status", '{"state":"ready","edition":"Windows 11 Home"}')
        self.assertTrue(button.property("enabledPill"))
        self.assertEqual(button.property("text"), self.words.i18n("Open USB writer…"))
        self.assertFalse(any(c[1] in ("windows-usb-start", "windows-usb-open", "windows-setup-start")
                             for c in self.helper.commands))

    def test_windows_usb_failed_checks_stop_until_explicit_retry(self):
        self.helper.replies.update({"library": "[]", "windows-setup-status": '{"status":"waiting"}',
                                    "windows-usb-status": '{"state":"unknown"}'})
        self.open("windows#windows-usb")
        button = self.item("windowsUsb")
        self.wait_for(lambda: button.property("enabledPill"))
        self.assertEqual(button.property("text"), self.words.i18n("Check again"))
        QTest.qWait(1200)
        self.assertEqual(self.helper.commands.count(["helper", "windows-usb-status"]), 2)
        self.helper.replies["windows-usb-status"] = '{"state":"interrupted"}'
        button.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: button.property("text") == self.words.i18n("Try again"))
        self.assertNotIn(["helper", "windows-usb-start"], self.helper.commands)
        self.assertNotIn(["helper", "windows-usb-open"], self.helper.commands)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: ["helper", "windows-usb-start"] in self.helper.commands)

    def test_windows_oversized_download_needs_a_fresh_space_review(self):
        state = {"status": "no-space", "mediaLimit": {"required": 8290, "available": 8192},
                 "reviewSetupSpace": True}
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"no-space"}',
                                    "library": "[]", "windows-setup-status": json.dumps(state)})
        self.open("windows")
        check = self.item("checkWindowsSpace")
        start = self.item("startWindowsSetup")
        detail = self.item("windowsSetupDetail")
        self.wait_for(check.isVisible)
        self.assertIn("8290", detail.property("text"))
        self.assertIn("8192", detail.property("text"))
        self.assertFalse(start.isVisible())
        self.assertTrue(self.item("chooseWindowsIso").isVisible())
        for result in ({"state": "short", "availableGiB": 32}, {"state": "update"}):
            self.helper.replies["windows-check-space"] = json.dumps(result)
            check.forceActiveFocus()
            QTest.keyClick(self.window, Qt.Key_Return)
            self.wait_for(lambda: self.item("windowsSpaceNext").isVisible())
            self.assertFalse(start.isVisible())
        self.helper.replies["windows-check-space"] = json.dumps(
            {"state": "available", "drive": "/dev/nvme0n1", "windowsGiB": 126, "setupGiB": 10, "token": "b" * 64})
        check.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(start.isVisible)
        self.assertIn("126", detail.property("text"))
        self.assertIn("10 GiB", detail.property("text"))
        self.assertNotIn(["helper", "windows-setup-start"], self.helper.commands)
        start.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: ["helper", "windows-setup-start", "--space", "b" * 64] in self.helper.commands)

    def test_windows_legacy_reset_returns_to_review_without_starting_setup(self):
        state = {"status": "no-space", "mediaLimit": {"required": 0, "available": 8192},
                 "reviewSetupSpace": True}
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"no-space"}',
                                    "library": "[]", "windows-setup-status": json.dumps(state),
                                    "windows-check-space": '{"state":"reset"}'})
        self.open("windows")
        check = self.item("checkWindowsSpace")
        self.wait_for(check.isVisible)
        check.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: check.property("text") == self.words.i18n("Reset failed setup"))
        self.assertNotIn(["helper", "windows-reset-failed"], self.helper.commands)
        self.helper.replies["windows-setup-status"] = '{"status":"not-found"}'
        self.helper.replies["windows-check-space"] = json.dumps(
            {"state": "available", "drive": "/dev/nvme0n1", "windowsGiB": 126, "setupGiB": 10, "token": "b" * 64})
        check.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        start = self.item("startWindowsSetup")
        self.wait_for(start.isVisible)
        self.assertEqual(start.property("text"), self.words.i18n("Continue setup"))
        self.assertIn("126", self.item("windowsSetupDetail").property("text"))
        self.assertIn(["helper", "windows-reset-failed"], self.helper.commands)
        self.assertFalse(any("windows-setup-start" in c for c in self.helper.commands))

    def test_windows_oversized_fixed_setup_keeps_iso_picker_without_download_loop(self):
        state = {"status": "no-space", "mediaLimit": {"required": 11300, "available": 10240},
                 "reviewSetupSpace": False}
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"no-space"}',
                                    "library": "[]", "windows-setup-status": json.dumps(state)})
        self.open("windows")
        self.wait_for(lambda: "11300" in self.item("windowsSetupDetail").property("text"))
        self.assertFalse(self.item("startWindowsSetup").isVisible())
        self.assertFalse(self.item("checkWindowsSpace").isVisible())
        self.assertTrue(self.item("chooseWindowsIso").isVisible())
        self.window.setProperty("windowsIso", QUrl("file:///tmp/other.iso"))
        self.wait_for(self.item("prepareWindowsIso").isVisible)
        self.assertNotIn(["helper", "windows-setup-start"], self.helper.commands)

    def test_reserved_windows_waits_for_explicit_download(self):
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"reserved"}', "library": "[]",
                                    "windows-setup-status": '{"status":"reserved","reservedMiB":131072,"setupMiB":10240}'})
        self.helper.held_commands.add("windows-setup-start")
        self.open("windows")
        self.wait_for(lambda: "128" in self.item("windowsSetupDetail").property("text"))
        self.assertIn("10 GiB", self.item("windowsSetupDetail").property("text"))
        self.assertFalse(self.item("windowsSwitch").isVisible())
        self.assertTrue(self.item("chooseWindowsIso").isVisible())
        self.assertNotIn(["helper", "windows-setup-start"], self.helper.commands)
        setup = self.item("startWindowsSetup")
        self.assertEqual(setup.property("text"), self.words.i18n("Download Windows 11"))
        setup.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: ["helper", "windows-setup-start"] in self.helper.commands)
        self.assertNotIn(["monet", "windows"], self.helper.commands)

    def test_windows_preparation_updates_progress_without_offering_another_download(self):
        state = {"status": "preparing", "active": True, "percent": 0}
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"preparing"}',
                                    "library": "[]", "windows-setup-status": json.dumps(state)})
        self.open("windows")
        meter = self.item("windowsPreparation")
        self.wait_for(lambda: meter.isVisible() and meter.property("indeterminate"))
        for percent in (28, 73, 100):
            state.update(percent=percent, message="Preparing Windows")
            self.helper.replies["windows-setup-status"] = json.dumps(state)
            self.window.refreshWindowsSetup()
            self.wait_for(lambda: meter.property("value") == percent)
            self.assertFalse(meter.property("indeterminate"))
            for name in ("windowsSwitch", "startWindowsSetup", "chooseWindowsIso", "prepareWindowsIso"):
                self.assertFalse(self.item(name).isVisible())
            if percent == 73:
                self.capture("windows-preparing")
        self.helper.replies["windows-setup-status"] = '{"status":"pending","active":false,"percent":100}'
        self.window.refreshWindowsSetup()
        self.wait_for(lambda: not meter.isVisible() and self.item("windowsSwitch").isVisible())
        self.capture("windows-restart")
        self.assertNotIn(["helper", "windows-setup-start"], self.helper.commands)
        self.assertNotIn(["monet", "windows"], self.helper.commands)

    def test_windows_download_failure_uses_selected_iso(self):
        self.helper.replies["about"] = '{"windows":"Not found","setup":"download-failed"}'
        self.helper.replies["library"] = "[]"
        self.helper.replies["windows-setup-status"] = '{"status":"download-failed","active":false,"percent":0}'
        self.helper.held_commands.add("windows-setup-start")
        self.open("windows")
        self.assertTrue(self.item("startWindowsSetup").isVisible())
        self.assertTrue(self.item("chooseWindowsIso").isVisible())
        self.assertTrue(self.item("windowsIsoPage").isVisible())
        setup = self.item("prepareWindowsIso")
        self.assertFalse(setup.isVisible())
        iso = QUrl.fromLocalFile("/media/USB/Windows 11.iso")
        self.assertTrue(self.window.setProperty("windowsIso", iso))
        self.wait_for(setup.isVisible)
        setup.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: ["helper", "windows-setup-start", iso.toString().encode().hex()]
                      in self.helper.commands)
        self.assertFalse(setup.isVisible())
        self.assertNotIn(["helper", "windows-setup-start"], self.helper.commands)
        self.assertNotIn(["monet", "windows"], self.helper.commands)
        message = "the Windows ISO could not be opened"
        self.helper.replies["windows-setup-status"] = json.dumps({
            "status": "download-failed", "mediaError": True, "message": message,
        })
        self.helper.done.emit(self.helper.pending_commands.pop(), "", 0, "")
        self.wait_for(lambda: self.item("windowsSetupDetail").property("text") == message)
        self.assertFalse(setup.isVisible())

    def test_windows_retry_keeps_failure_detail_and_uses_explicit_retry(self):
        for state, title, detail in (
            ({"status": "download-failed", "message": "Microsoft's download service refused the request"},
             "Retry download", "Microsoft's download service refused the request"),
            ({"status": "pending", "interrupted": True}, "Try setup again",
             "This PC returned to Monet before Windows setup finished. Try again to resume the prepared installation."),
        ):
            with self.subTest(state=state):
                self.helper.held_commands.add("windows-setup-start")
                self.helper.replies.update({"about": '{"windows":"Not found"}', "library": "[]",
                                            "windows-setup-status": json.dumps(state)})
                self.open("display")
                self.open("windows")
                expected_detail = detail if "message" in state else self.words.i18n(detail)
                self.wait_for(lambda: self.item("windowsSetupDetail").property("text") == expected_detail)
                setup = self.item("startWindowsSetup")
                self.assertTrue(setup.isVisible())
                self.assertEqual(setup.property("text"), self.words.i18n(title))
                self.assertEqual(self.item("chooseWindowsIso").isVisible(), not state.get("interrupted", False))
                setup.forceActiveFocus()
                count = self.helper.commands.count(["helper", "windows-setup-start", "--retry"])
                QTest.keyClick(self.window, Qt.Key_Return)
                self.wait_for(lambda: self.helper.commands.count(["helper", "windows-setup-start", "--retry"]) == count + 1)
                self.helper.done.emit(self.helper.pending_commands.pop(), "", 0, "")

    def test_windows_setup_uses_detected_iso_in_one_click(self):
        iso = "file:///home/fixture/Downloads/Windows11%20x64.iso"
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"download-failed"}',
                                    "library": "[]", "windows-setup-status": json.dumps({
                                        "status": "download-failed", "active": False, "iso": iso})})
        self.helper.held_commands.add("windows-setup-start")
        self.open("windows")
        setup = self.item("prepareWindowsIso")
        self.wait_for(setup.isVisible)
        self.assertFalse(self.item("windowsIsoPage").isVisible())
        setup.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: ["helper", "windows-setup-start", iso.encode().hex()] in self.helper.commands)

    def test_windows_setup_reports_preparation_failure_with_detected_iso(self):
        message = "a Windows setup partition contains an unexpected filesystem; it was not formatted"
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"failed"}',
                                    "library": "[]", "windows-setup-status": json.dumps({
                                        "status": "failed", "active": False, "message": message,
                                        "iso": "file:///home/fixture/Downloads/Win11.iso"})})
        self.open("windows")
        self.wait_for(lambda: self.item("windowsSetupDetail").property("text") == message)

    def test_windows_setup_waits_for_status_after_a_start_even_on_slow_drives(self):
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"waiting"}',
                                    "windows-usb-status": '{"state":"new"}',
                                    "windows-setup-status": '{"status":"waiting"}'})
        self.open("windows")
        start = self.item("startWindowsSetup")
        self.wait_for(start.isVisible)
        self.helper.held_commands.update(("windows-setup-status", "windows-setup-start"))
        # A poll that began before the click cannot authorize a second start.
        self.window.refreshWindowsSetup()
        first = self.helper.pending_commands.pop()
        start.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: len(self.helper.pending_commands) == 1)
        self.helper.complete(self.helper.pending_commands.pop(), "")
        self.helper.complete(first, '{"status":"waiting"}')
        self.wait_for(lambda: len(self.helper.pending_commands) == 1)
        self.assertFalse(start.isVisible())
        self.assertFalse(self.item("chooseWindowsIso").isVisible())
        self.window.startWindowsSetup("", False, "")
        self.assertEqual(self.helper.commands.count(["helper", "windows-setup-start"]), 1)
        self.helper.complete(self.helper.pending_commands.pop(), '{"status":"preparing","active":true,"percent":12}')
        self.wait_for(lambda: self.item("windowsPreparation").property("value") == 12)

    def test_windows_setup_read_failure_retries_only_the_check_then_offers_recovery(self):
        h = self.helper
        h.replies.update({"about": '{"windows":"Not found","setup":"waiting"}',
                          "windows-usb-status": '{"state":"new"}'})
        h.held_commands.add("windows-setup-status")
        self.open("windows")
        self.assertFalse(self.item("startWindowsSetup").isVisible())
        h.complete(h.pending_commands.pop(), "", 137)
        self.wait_for(lambda: len(h.pending_commands) == 1)
        h.complete(h.pending_commands.pop(), "null")
        retry = self.item("retryWindowsCheck")
        self.wait_for(retry.isVisible)
        self.assertFalse(self.item("chooseWindowsIso").isVisible())
        QTest.qWait(1200)
        self.assertEqual(h.commands.count(["helper", "windows-setup-status"]), 2)
        retry.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: len(h.pending_commands) == 1)
        h.complete(h.pending_commands.pop(), '{"status":"failed","partitionConflict":true}')
        self.wait_for(lambda: self.item("reviewWindowsDrive").isVisible())
        self.assertFalse(retry.isVisible())
        self.assertFalse(self.item("startWindowsSetup").isVisible())
        self.assertFalse(any(c[1] in ("windows-setup-start", "restart", "windows-usb-start") for c in h.commands))

    def test_windows_setup_progress_survives_bad_reads_and_an_old_page_result(self):
        h = self.helper
        h.replies.update({"about": '{"windows":"Not found","setup":"preparing"}',
                          "windows-setup-status": '{"status":"preparing","active":true,"percent":66}'})
        self.open("windows")
        meter = self.item("windowsPreparation")
        self.wait_for(lambda: meter.property("value") == 66)
        h.held_commands.add("windows-setup-status")
        self.window.refreshWindowsSetup()
        h.complete(h.pending_commands.pop(), '{"status":"preparing","active":"false"}')
        self.assertEqual(meter.property("value"), 66)
        self.wait_for(lambda: len(h.pending_commands) == 1)
        self.open("display")
        self.open("windows")
        h.complete(h.pending_commands.pop(), '{"status":"pending"}')
        self.wait_for(lambda: len(h.pending_commands) == 1)
        self.assertFalse(self.item("windowsSwitch").isVisible())
        h.complete(h.pending_commands.pop(), '{"status":"preparing","active":true,"percent":82}')
        self.wait_for(lambda: self.item("windowsPreparation").property("value") == 82)

    def test_windows_setup_poll_confirms_a_stopped_worker_before_enabling_restart(self):
        h = self.helper
        h.replies.update({"about": '{"windows":"Not found","setup":"preparing"}',
                          "windows-setup-status": '{"status":"preparing","active":true,"percent":50}'})
        self.open("windows")
        meter = self.item("windowsPreparation")
        self.wait_for(lambda: meter.property("value") == 50)
        h.held_commands.add("windows-setup-status")
        self.wait_for(lambda: len(h.pending_commands) == 1)
        self.assertIn(["helper", "windows-setup-status", "--progress"], h.commands)
        h.complete(h.pending_commands.pop(), "null")
        self.wait_for(lambda: len(h.pending_commands) == 1)
        self.assertEqual(h.commands.count(["helper", "windows-setup-status"]), 2)
        self.assertFalse(self.item("windowsSwitch").isVisible())
        self.assertEqual(meter.property("value"), 50)
        h.complete(h.pending_commands.pop(), '{"status":"pending","active":false,"percent":100}')
        self.wait_for(lambda: self.item("windowsSwitch").isVisible())
        self.assertFalse(any(c[1] in ("windows-setup-start", "restart") for c in h.commands))

    def test_windows_idle_checks_back_off_and_a_slow_read_cannot_replace_progress(self):
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"failed"}',
                                    "library": "[]", "windows-usb-status": '{"state":"new"}',
                                    "return-status": '{"items":[],"busy":false,"available":false}',
                                    "windows-setup-status": '{"status":"failed","partitionConflict":true}'})
        self.open("windows")
        self.wait_for(self.item("reviewWindowsDrive").isVisible)
        self.helper.commands.clear()
        QTest.qWait(2100)
        self.assertFalse(any(c[1] in ("windows-setup-status", "return-status") for c in self.helper.commands))
        self.helper.held_commands.add("windows-setup-status")
        for _ in range(3):
            self.window.refreshWindowsSetup()
        self.assertEqual(len(self.helper.pending_commands), 1)
        self.helper.complete(self.helper.pending_commands.pop(), '{"status":"waiting"}')
        self.wait_for(lambda: len(self.helper.pending_commands) == 1)
        self.assertTrue(self.item("reviewWindowsDrive").isVisible())
        self.helper.held_commands.clear()
        self.helper.replies["windows-setup-status"] = '{"status":"preparing","active":true,"percent":73}'
        self.helper.complete(self.helper.pending_commands.pop(), '{"status":"preparing","active":true,"percent":28}')
        self.wait_for(lambda: self.item("windowsPreparation").property("value") == 73)
        self.assertNotIn(["helper", "return-status"], self.helper.commands)

    def test_windows_early_conflict_can_recheck_only_on_request(self):
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"failed"}',
                                    "library": "[]", "windows-usb-status": '{"state":"new"}',
                                    "windows-setup-status": json.dumps({
                                        "status": "failed", "active": False, "reviewDrive": True,
                                        "partitionConflict": False, "iso": ""})})
        self.open("windows")
        review = self.item("reviewWindowsDrive")
        self.wait_for(review.isVisible)
        check = self.item("startWindowsSetup")
        self.assertTrue(check.isVisible())
        self.assertEqual(check.property("text"), self.words.i18n("Check and continue"))
        self.assertFalse(any(c[1] == "windows-setup-start" for c in self.helper.commands))
        self.capture("windows-drive-recheck")
        check.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: any(c[1] == "windows-setup-start" for c in self.helper.commands))
        self.assertEqual([c[1:] for c in self.helper.commands if c[1] == "windows-setup-start"],
                         [["windows-setup-start"]])

    def recovery_page(self, state="available", status="installed", *, ready=False):
        self.helper.replies.update({
            "about": json.dumps({"windows": "Ready" if ready else "Not found", "setup": status}),
            "windows-setup-status": json.dumps(dict(status=status, active=False, recoveryPlan=True,
                                                       partitionConflict=status == "failed")),
            "library": "[]", "windows-usb-status": '{"state":"ready","edition":"Windows 11 Home"}',
            "windows-recovery-review": json.dumps(dict(state=state, token="a"*64, drive="/dev/test",
                windows="/dev/test4", setup="/dev/test5", windowsGiB=126, setupGiB=10))})
        self.open("windows")
        self.wait_for(self.item("reinstallWindows").isVisible)

    def recovery_key(self, name):
        item = self.item(name)
        self.wait_for(item.isVisible)
        item.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)

    def test_windows_recovery_review_and_explicit_reinstall(self):
        self.recovery_page()
        self.assertFalse(self.item("windowsUsb").isVisible())
        self.assertNotIn(["helper", "windows-usb-status"], self.helper.commands)
        self.capture("windows-recovery")
        self.recovery_key("reinstallWindows")
        self.wait_for(self.item("windowsEraseConsent").isVisible)
        detail = self.item("windowsRecoverySummary").property("detail")
        for text in ("/dev/test4", "/dev/test5", "126", "10"):
            self.assertIn(text, detail)
        confirm = self.item("confirmWindowsRecovery")
        self.assertFalse(confirm.isEnabled())
        self.capture("windows-reinstall")
        consent = self.item("windowsEraseConsent")
        consent.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Space)
        self.wait_for(confirm.isEnabled)
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(self.item("reinstallWindows").isVisible)
        self.assertFalse(any(c[1] in ("windows-recovery-start", "restart") for c in self.helper.commands))
        self.recovery_key("reinstallWindows")
        self.wait_for(consent.isVisible)
        self.assertFalse(consent.property("checked"))
        consent.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Space)
        self.wait_for(confirm.isEnabled)
        self.helper.held_commands.add("windows-recovery-start")
        self.recovery_key("confirmWindowsRecovery")
        self.wait_for(lambda: ["helper","windows-recovery-start","reinstall","a"*64] in self.helper.commands)
        self.assertFalse(self.item("reinstallWindows").isVisible())
        self.assertFalse(any(c[1] in ("windows-setup-start", "restart", "windows-usb-start") for c in self.helper.commands))

    def test_windows_boot_repair_is_separate_from_reinstall_and_restart(self):
        self.recovery_page(status="failed")
        self.assertFalse(self.item("startWindowsSetup").isVisible())
        self.recovery_key("repairWindows")
        self.wait_for(self.item("confirmWindowsRecovery").isVisible)
        self.assertFalse(self.item("windowsEraseConsent").isVisible())
        self.capture("windows-repair")
        self.helper.replies["windows-setup-status"] = '{"status":"pending","recovery":"repair","active":false}'
        self.recovery_key("confirmWindowsRecovery")
        self.wait_for(lambda: ["helper","windows-recovery-start","repair","a"*64] in self.helper.commands)
        self.wait_for(self.item("windowsSwitch").isVisible)
        self.assertEqual(self.item("windowsSwitch").property("text"), self.words.i18n("Restart and repair"))
        self.assertFalse(any(c[1] in ("windows-setup-start", "windows", "restart") for c in self.helper.commands))

    def test_windows_advanced_options_are_on_demand(self):
        self.recovery_page(ready=True)
        self.assertTrue(self.item("repairWindowsReady").isVisible())
        self.assertTrue(self.item("windowsSwitch").isVisible())
        self.assertFalse(self.item("windowsUsb").isVisible())
        self.recovery_key("windowsAdvanced")
        self.wait_for(self.item("windowsUsb").isVisible)
        self.wait_for(lambda: ["helper","windows-usb-status"] in self.helper.commands)
        self.recovery_key("windowsAdvanced")
        self.wait_for(lambda: not self.item("windowsUsb").isVisible())
        self.open("windows#windows-usb")
        self.wait_for(self.item("windowsUsb").isVisible)
        self.assertFalse(any(c[1] in ("windows-usb-open","windows-usb-start") for c in self.helper.commands))

    def test_windows_recovery_older_system_never_runs_an_untrusted_helper(self):
        self.recovery_page(state="update")
        self.recovery_key("reinstallWindows")
        self.wait_for(self.item("legacyWindowsRecovery").isVisible)
        self.assertFalse(self.item("confirmWindowsRecovery").isVisible())
        self.assertFalse(self.item("windowsEraseConsent").isVisible())
        self.recovery_key("cancelWindowsRecovery")
        self.recovery_key("repairWindows")
        self.wait_for(self.item("legacyWindowsRecovery").isVisible)
        self.recovery_key("legacyWindowsRecovery")
        self.wait_for(self.item("windowsSwitch").isVisible)
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(self.item("repairWindows").isVisible)
        self.assertFalse(any(c[1] in ("windows-recovery-start","windows","restart") for c in self.helper.commands))

    def test_windows_partition_conflict_opens_system_drive_without_starting_setup(self):
        disk = dict(name="Test SSD", path="/dev/test", table="gpt", size=512 << 30,
                    system=True, locked=True, usb=False, partitions=[], gaps=[])
        self.helper.replies.update({"about": '{"windows":"Not found","setup":"failed"}',
                                    "library": "[]", "windows-usb-status": '{"state":"new"}',
                                    "storage-disks": json.dumps({"ok": True, "disks": [disk]}),
                                    "windows-setup-status": json.dumps({
                                        "status": "failed", "active": False, "partitionConflict": True,
                                        "reviewVolume": {"name": "MONETWIN", "size": 126 << 30},
                                        "iso": "file:///home/fixture/Downloads/Win11.iso"})})
        self.open("windows")
        review = self.item("reviewWindowsDrive")
        self.wait_for(review.isVisible)
        for name in ("startWindowsSetup", "prepareWindowsIso", "chooseWindowsIso", "windowsIsoPage"):
            self.assertFalse(self.item(name).isVisible(), name)
        self.assertFalse(self.item("windowsUsb").isVisible())
        self.assertIn("MONETWIN", self.item("windowsSetupDetail").property("text"))
        self.capture("windows-drive-conflict")
        review.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("page") == "storage")
        self.wait_for(lambda: self.window.property("disksLoaded"))
        self.assertEqual(self.item("diskDetails-/dev/test").property("text"), self.words.i18n("Hide details"))
        self.assertFalse(any(c[1] in ("windows-setup-start", "windows-usb-start", "restart")
                             or (c[1] == "storage-disks" and len(c) != 2) for c in self.helper.commands))

    def assert_visible_in(self, item, view):
        point = item.mapToItem(view, QPointF())
        if point.x() < -1 or point.x() + item.width() > view.width() + 1:
            self.capture('horizontal-focus-overflow')
            context = []
            parent = item
            while parent and parent != view:
                context.append(dict(type=parent.metaObject().className(), name=parent.objectName(),
                                    text=parent.property('text'), x=parent.x(), width=parent.width()))
                parent = parent.parentItem()
            print('FOCUS_OVERFLOW '+json.dumps(context, ensure_ascii=False), flush=True)
        self.assertGreaterEqual(point.y(), -1, item.objectName())
        self.assertLessEqual(point.y() + min(item.height(), view.height()), view.height() + 1, item.objectName())
        self.assertGreaterEqual(point.x(), -1, item.objectName())
        self.assertLessEqual(point.x() + item.width(), view.width() + 1, item.objectName())

    def test_long_sidebar_label_wraps_without_covering_the_next_page(self):
        from PySide6.QtQuick import QQuickItem
        row = self.item("settingsPage-input")
        below = self.item("settingsPage-power")
        label = next(item for item in row.findChildren(QQuickItem)
                     if item.inherits("QQuickText") and item.property("text") == self.words.i18n("Mouse & Keyboard"))
        row.forceActiveFocus(Qt.TabFocusReason)
        # Exercise a long translation on the normal sidebar even with the default font.
        label.setProperty("text", "Mouse, keyboard and touchpad preferences")
        for width in (760, 1000):
            self.window.resize(width, 520)
            QTest.qWait(80)
            self.assertFalse(label.property("truncated"))
            self.assertGreater(label.property("lineCount"), 1)
            self.assert_visible_in(label, row)
            self.assertLessEqual(row.y() + row.height(), below.y() + 1)
        QTest.keyClick(self.window, Qt.Key_Tab)
        self.wait_for(below.hasActiveFocus)
        self.assert_visible_in(below, self.item("settingsNavigation"))

    def test_external_settings_buttons_fit_and_keep_the_page_inside_the_window(self):
        from PySide6.QtQuick import QQuickItem
        loader = self.item("settingsPageLoader")
        for page, first, second in (
                ("input", "More mouse & keyboard settings…", "Change shortcuts…"),
                ("privacy", "More lock screen settings…", "More recent files settings…")):
            with self.subTest(page=page):
                self.open(page)
                self.wait_for(lambda: self.window.property("pageReady"))
                column = loader.property("item")

                def action(caption):
                    return next(item for item in column.findChildren(QQuickItem)
                                if item.activeFocusOnTab() and item.property("text") == self.words.i18n(caption))

                left, right = action(first), action(second)
                left.forceActiveFocus(Qt.TabFocusReason)
                QTest.qWait(120)
                self.assert_visible_in(left, self.item("settingsScroller"))
                QTest.keyClick(self.window, Qt.Key_Tab)
                self.wait_for(right.hasActiveFocus)
                QTest.qWait(120)
                self.assert_visible_in(right, self.item("settingsScroller"))
                for child in column.childItems():
                    if child.isVisible():
                        self.assertLessEqual(child.x() + child.width(), loader.width() + 1)
                self.assertTrue(left.x() + left.width() <= right.x() + 1
                                or left.y() + left.height() <= right.y() + 1)
                self.capture("more-actions-" + page)

    def test_sidebar_draws_nearby_art_once_and_keeps_each_pages_own_mark(self):
        nav = self.item("settingsNavigation")
        pages = self.window.property("pages").toVariant()
        rows = [self.item("settingsPage-" + page["id"]) for page in pages]

        def contents(parent):
            for child in parent.childItems():
                yield child
                yield from contents(child)

        def swatch(row):
            return next((child for child in contents(row)
                         if child.objectName().startswith("settingsSwatch-")), None)

        def check_visible():
            for row, page in zip(rows, pages):
                top = row.mapToItem(nav, QPointF()).y()
                if not row.isVisible() or top >= nav.height() or top + row.height() <= 0:
                    continue
                image = swatch(row)
                self.assertIsNotNone(image, page["id"])
                self.assertEqual(image.property("source").fileName(),
                                 "swatch-" + page.get("swatch", page["id"]) + ".png")
                marks = [item.property("path") for item in contents(row)
                         if item.metaObject().indexOfProperty("filled") >= 0]
                self.assertEqual(marks[:2], [page["glyph"]] * 2)

        check_visible()
        first = swatch(rows[0])
        self.assertIsNotNone(first)
        self.assertIsNone(swatch(rows[-1]))
        search = self.item("settingsSearch")
        search.setProperty("text", pages[-1]["name"])
        self.wait_for(lambda: swatch(rows[-1]) is not None)
        last = swatch(rows[-1])
        check_visible()
        search.setProperty("text", "")
        self.window.resize(840, 640)
        QTest.qWait(60)
        end = nav.property("contentHeight") - nav.height()
        self.assertGreater(end, 0)
        for y in (end, end / 2, 0):
            nav.setProperty("contentY", y)
            check_visible()
        self.assertIs(swatch(rows[0]), first)
        self.assertIs(swatch(rows[-1]), last)

    def test_tab_reaches_every_sidebar_page_and_more_settings_with_visible_focus(self):
        search = self.item("settingsSearch")
        first_page = self.item("settingsPage-light")
        first_page.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Backtab)
        self.assertTrue(search.hasActiveFocus())
        nav = self.item("settingsNavigation"); seen = set()
        expected = {"settingsPage-" + p["id"] for p in self.window.property("pages").toVariant()}
        for _ in range(len(expected) + 5):
            QTest.keyClick(self.window, Qt.Key_Tab); QTest.qWait(20)
            focused = self.window.activeFocusItem()
            if focused is None: break
            name = focused.objectName(); seen.add(name)
            if name.startswith("settingsPage-"):
                self.assert_visible_in(focused, nav)
                self.assertEqual(self.engine.newQObject(focused).property("border").property("width").toInt(), 2)
            if name == "settingsMore": break
        self.assertTrue(expected.issubset(seen), expected - seen)
        self.assertIn("settingsMore", seen)
        more = self.item("settingsMore")
        self.assertEqual(self.engine.newQObject(more).property("border").property("width").toInt(), 2)
        self.capture("sidebar-focus")
        QTest.keyClick(self.window, Qt.Key_Backtab); QTest.qWait(30)
        focused = self.window.activeFocusItem()
        self.assertTrue(focused.objectName().startswith("settingsPage-"))
        self.assert_visible_in(focused, nav)
        QTest.keyClick(self.window, Qt.Key_Tab)
        self.assertTrue(more.hasActiveFocus())

    def test_sidebar_return_keypad_enter_and_more_settings_preserve_focus(self):
        for page, key in (("wifi", Qt.Key_Return), ("bluetooth", Qt.Key_Enter)):
            row = self.item("settingsPage-" + page); row.forceActiveFocus(Qt.TabFocusReason)
            QTest.keyClick(self.window, key); QTest.qWait(350)
            self.assertEqual(self.window.property("page"), page)
            self.assertTrue(row.hasActiveFocus())
        more = self.item("settingsMore"); more.forceActiveFocus(Qt.TabFocusReason)
        for key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            before = len(self.helper.commands)
            QTest.keyClick(self.window, key); QTest.qWait(20)
            self.assertEqual(self.helper.commands[before:], [["helper", "kde", "bluetooth"]])
            self.assertTrue(more.hasActiveFocus())

    def test_sidebar_hover_clears_as_the_pointer_moves_to_the_next_row(self):
        wifi = self.item("settingsPage-wifi")
        bluetooth = self.item("settingsPage-bluetooth")
        selected = self.item("settingsPage-light")

        def move_to(row):
            point = row.mapToScene(QPointF(row.width() / 2, row.height() / 2)).toPoint()
            QTest.mouseMove(self.window, point)
            self.app.processEvents()

        move_to(wifi)
        self.wait_for(lambda: wifi.property("color").alphaF() > 0.02)
        move_to(bluetooth)
        self.assertEqual(wifi.property("color").alpha(), 0)
        self.assertGreater(bluetooth.property("color").alpha(), 0)
        move_to(selected)
        self.assertEqual(bluetooth.property("color").alpha(), 0)
        self.assertEqual(selected.property("color").alpha(), 0)
        self.assertEqual(self.window.property("page"), "light")

    def test_custom_choices_accept_both_enter_keys_once(self):
        for name, verb, value, key in (("lightChoice-mist", "light", "mist", Qt.Key_Return),
                                        ("lightChoice-smoke", "light", "smoke", Qt.Key_Enter),
                                        ("seriesChoice-hours", "series", "hours", Qt.Key_Enter)):
            choice = self.item(name); choice.forceActiveFocus(Qt.TabFocusReason)
            self.helper.commands.clear(); QTest.keyClick(self.window, key); QTest.qWait(40)
            self.assertEqual(self.helper.commands.count(["helper", verb, value]), 1)
            self.assertTrue(choice.hasActiveFocus())
        self.open("power")
        for key in (Qt.Key_Return, Qt.Key_Enter):
            choice = self.item("powerMode-power-saver"); choice.forceActiveFocus(Qt.TabFocusReason)
            self.helper.commands.clear(); QTest.keyClick(self.window, key); QTest.qWait(40)
            self.assertEqual(self.helper.commands.count(["helper", "power-mode", "power-saver"]), 1)

    def test_pill_and_tappable_row_accept_keypad_enter_and_disabled_pill_is_skipped(self):
        restore = self.item("restoreLookButton"); restore.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Enter)
        self.wait_for(lambda: self.helper.resets == 1)
        self.wait_for(lambda: not self.window.property("restoring"))
        restore.setProperty("enabledPill", False)
        self.assertFalse(restore.isEnabled())
        self.assertFalse(restore.property("activeFocusOnTab"))
        QTest.keyClick(self.window, Qt.Key_Enter); QTest.qWait(80)
        self.assertEqual(self.helper.resets, 1)
        self.open("power#battery-limit")
        row = self.item("search-battery-limit")
        self.wait_for(lambda: row.property("tappable"))
        row.forceActiveFocus(Qt.TabFocusReason); self.helper.commands.clear()
        QTest.keyClick(self.window, Qt.Key_Enter); QTest.qWait(40)
        self.assertEqual(self.helper.commands.count(["helper", "battery-limit", "100"]), 1)

    def test_find_escape_and_backward_navigation_do_not_trap_the_keyboard(self):
        self.item("settingsPage-power").forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_F, Qt.ControlModifier); QTest.qWait(20)
        search = self.item("settingsSearch"); self.assertTrue(search.hasActiveFocus())
        search.setProperty("text", "battery")
        QTest.keyClick(self.window, Qt.Key_Escape); QTest.qWait(20)
        self.assertEqual(search.property("text"), "")
        self.assertTrue(self.window.isVisible())
        self.assertTrue(search.hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Escape); QTest.qWait(20)
        self.assertFalse(self.window.isVisible())

    def test_search_recovers_from_null_and_wrong_shaped_helper_replies(self):
        search = self.item("settingsSearch")
        for index, reply in enumerate(("null", "[]", "42", "broken")):
            with self.subTest(reply=reply):
                self.helper.replies["search"] = reply
                search.setProperty("text", "battery " + str(index))
                self.wait_for(lambda: not self.window.property("searchBusy"))
                self.assertTrue(self.window.property("searchProblem"))
        self.helper.replies["search"] = '{"results":[]}'
        search.setProperty("text", "battery")
        self.wait_for(lambda: self.window.property("searchReady") == "battery")
        self.assertFalse(self.window.property("searchProblem"))

    def test_reopening_settings_restores_its_maximized_state(self):
        self.window.showMaximized()
        QTest.qWait(30)
        self.window.showMinimized()
        QTest.qWait(30)
        self.helper.wanted.emit("sound")
        self.wait_for(lambda: self.window.property("page") == "sound")
        self.assertEqual(self.window.visibility(), QWindow.Maximized)
        self.wait_for(self.window.isActive)
        close = self.item("windowClose")
        self.wait_for(lambda: abs(close.mapToScene(QPointF(close.width(), 0)).x() - self.window.width()) < 0.5
                      and abs(close.mapToScene(QPointF(0, 0)).y()) < 0.5)
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, QPoint(self.window.width() - 1, 0))
        self.wait_for(lambda: not self.window.isVisible())

    def test_a_normal_window_that_fits_keeps_its_chosen_size(self):
        width, height = self.window.property("availableWidth") - 8, self.window.property("availableHeight") - 8
        self.window.resize(width, height)
        QMetaObject.invokeMethod(self.window, "fitAvailableScreen")
        QTest.qWait(50)
        self.assertEqual((self.window.width(), self.window.height()), (width, height))

    def test_escape_cancels_privacy_and_recovery_questions_before_closing(self):
        for route, name in (("privacy", "forgetRecentApps"), ("updates", "resetPc"), ("updates", "rollbackPc")):
            with self.subTest(route=route, name=name):
                self.open(route)
                if name == "rollbackPc":
                    self.window.setProperty("previous", dict(date="2026-11-17", version="0.9.8-7"))
                    QTest.qWait(20)
                button = self.item(name)
                self.assertTrue(button.isVisible())
                before = button.property("text")
                button.forceActiveFocus(Qt.TabFocusReason)
                QTest.keyClick(self.window, Qt.Key_Return)
                self.assertNotEqual(button.property("text"), before)
                self.helper.commands.clear()
                QTest.keyClick(self.window, Qt.Key_Escape)
                QTest.qWait(20)
                self.assertTrue(self.window.isVisible())
                self.assertEqual(button.property("text"), before)
                self.assertTrue(button.hasActiveFocus())
                self.assertFalse(any(c[1] in ("forget", "reset", "rollback") for c in self.helper.commands))

    def test_escape_cancels_account_forms_and_returns_focus(self):
        self.helper.replies["users"] = json.dumps([dict(login="sample", name="Sample User", you=True, admin=True, guest=False)])
        self.open("users")
        for name, state in (("changeUserName", "renaming"), ("changeUserPassword", "passwordState")):
            with self.subTest(name=name):
                button = self.item(name)
                button.forceActiveFocus(Qt.TabFocusReason)
                QTest.keyClick(self.window, Qt.Key_Return)
                self.wait_for(lambda: self.window.property(state))
                self.helper.commands.clear()
                QTest.keyClick(self.window, Qt.Key_Escape)
                QTest.qWait(20)
                self.assertTrue(self.window.isVisible())
                self.assertFalse(self.window.property(state))
                self.assertTrue(button.hasActiveFocus())
                self.assertFalse(any(c[1] in ("rename", "password") for c in self.helper.commands))

    def test_escape_cancels_a_wifi_password_without_joining(self):
        ssid = "Example Wi-Fi"
        self.helper.replies["status"] = '{"wifi":true}'
        self.helper.replies["wifi-list"] = json.dumps([dict(name=ssid, active=False, secure=True, known=False, enterprise=False, signal=80)])
        self.open("wifi")
        row = self.item("wifiNetwork-" + ssid.encode().hex())
        row.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("joining") == ssid)
        self.helper.commands.clear()
        QTest.keyClick(self.window, Qt.Key_Escape)
        QTest.qWait(20)
        self.assertTrue(self.window.isVisible())
        self.assertEqual(self.window.property("joining"), "")
        self.assertTrue(row.hasActiveFocus())
        self.assertFalse(any(c[1] == "wifi-join" for c in self.helper.commands))

    def test_escape_cancels_windows_restart_and_trash_questions(self):
        self.helper.replies["about"] = '{"windows":"Ready"}'
        # A missing inventory reply schedules a disk retry during the key presses.
        self.helper.replies["storage-disks"] = '{"ok":true,"disks":[]}'
        for route, name in (("windows", "windowsSwitch"), ("storage", "emptyTrash")):
            with self.subTest(route=route):
                self.open(route)
                if route == "storage":
                    self.wait_for(lambda: self.window.property("disksLoaded") and self.window.property("storageLoaded"))
                    self.window.setProperty("storageInfo", dict(total=4096, used=2048, trash=1024, measured=True))
                button = self.item(name)
                self.assertTrue(button.isVisible())
                before = button.property("text")
                button.forceActiveFocus(Qt.TabFocusReason)
                QTest.keyClick(self.window, Qt.Key_Return)
                self.assertNotEqual(button.property("text"), before)
                calls = list(self.helper.commands)
                QTest.keyClick(self.window, Qt.Key_Escape)
                self.assertTrue(self.window.isVisible())
                self.assertEqual(button.property("text"), before)
                self.assertTrue(button.hasActiveFocus())
                self.assertEqual(self.helper.commands, calls)

    def test_tab_scrolls_power_controls_into_view_at_this_scale(self):
        self.open("power#keep-awake")
        self.wait_for(lambda: self.window.property("pendingAnchor") == "")
        view = self.item("settingsScroller"); focused_names = []; departed = ""
        for _ in range(26):
            QTest.keyClick(self.window, Qt.Key_Tab); QTest.qWait(30)
            item = self.window.activeFocusItem()
            ancestor = item
            while ancestor and ancestor != view: ancestor = ancestor.parentItem()
            if ancestor is None:
                departed = item.objectName() if item else "no focus"
                break
            self.assert_visible_in(item, view)
            focused_names.append(item.objectName())
        self.assertGreater(len(focused_names), 8, (focused_names, departed))
        self.capture("power-tab")

    def test_returning_to_settings_preserves_the_scroll_position(self):
        self.open("power")
        view = self.item("settingsScroller")
        choice = self.item("powerMode-power-saver")
        choice.forceActiveFocus(Qt.TabFocusReason)
        self.wait_for(choice.hasActiveFocus)
        QTest.qWait(40)  # Let the keyboard focus reveal finish before scrolling away.
        bottom = view.property("contentHeight") - view.height()
        self.assertGreater(bottom, 50)
        view.setProperty("contentY", bottom)
        QTest.qWait(40)
        other = QWindow()
        self.addCleanup(other.close)
        other.show()
        other.requestActivate()
        self.wait_for(other.isActive)
        self.window.requestActivate()
        self.wait_for(choice.hasActiveFocus)
        QTest.qWait(100)
        self.assertAlmostEqual(view.property("contentY"), bottom, delta=1)

    def test_lid_lock_label_stays_on_one_line(self):
        self.helper.replies["power"] = json.dumps({"hasLid": True, "lidAction": 1})
        self.open("power")
        group = self.item("lidActionChoices")
        self.assertTrue(group.isVisible())
        choices = [item for row in group.childItems() for item in row.childItems()
                   if item.property("modelData") is not None]
        self.assertEqual(len(choices), 4)
        for choice in choices:
            label = next(child for child in choice.childItems() if child.inherits("QQuickText"))
            self.assertEqual(label.property("lineCount"), 1, label.property("text"))
            self.assertLessEqual(label.implicitWidth(), label.width() + 1)

    def test_wheel_and_touchpad_pixel_deltas_scroll_only_the_panel_under_the_pointer(self):
        nav = self.item("settingsNavigation"); page = self.item("settingsScroller")

        def send(view, pixel):
            point = view.mapToScene(QPointF(view.width() - 24, view.height() / 2))
            screen = QPointF(self.window.mapToGlobal(point.toPoint()))
            QTest.mouseMove(self.window, point.toPoint()); QTest.qWait(20)
            samples = []
            if pixel:
                device = QPointingDevice("Fixture touchpad", 42, QInputDevice.TouchPad, QPointingDevice.Finger,
                                         QInputDevice.Position | QInputDevice.PixelScroll | QInputDevice.Scroll, 2, 0)
                for phase, delta in ((Qt.ScrollBegin, 0), (Qt.ScrollUpdate, -80), (Qt.ScrollEnd, 0)):
                    event = QWheelEvent(point, screen, QPoint(0, delta), QPoint(), Qt.NoButton,
                                        Qt.NoModifier, phase, False, Qt.MouseEventSynthesizedBySystem, device)
                    event.setTimestamp(int(time.monotonic() * 1000))
                    QGuiApplication.sendEvent(self.window, event)
                    QTest.qWait(20)
                    samples.append((str(phase), event.isAccepted(), view.property("contentY")))
            else:
                event = QWheelEvent(point, screen, QPoint(), QPoint(0, -120), Qt.NoButton,
                                    Qt.NoModifier, Qt.NoScrollPhase, False)
                event.setTimestamp(int(time.monotonic() * 1000))
                QGuiApplication.sendEvent(self.window, event)
            QTest.qWait(450)
            return samples

        for pixel in (False, True):
            for target, other in ((nav, page), (page, nav)):
                target.setProperty("contentY", 0); other.setProperty("contentY", 0)
                QTest.qWait(20)
                samples = send(target, pixel)
                self.assertGreater(target.property("contentY"), 0, (target.objectName(), pixel, samples))
                self.assertEqual(other.property("contentY"), 0, (other.objectName(), pixel))

    def test_mouse_wheel_combines_notches_and_yields_to_touchpad_input(self):
        nav = self.item("settingsNavigation")
        nav.setProperty("contentY", 0)
        point = nav.mapToScene(QPointF(nav.width() - 24, nav.height() / 2))
        screen = QPointF(self.window.mapToGlobal(point.toPoint()))
        touchpad = QPointingDevice("Settings fixture touchpad", 44, QInputDevice.TouchPad,
                                  QPointingDevice.Finger, QInputDevice.Position | QInputDevice.PixelScroll
                                  | QInputDevice.Scroll, 2, 0)
        QTest.mouseMove(self.window, point.toPoint())
        QTest.qWait(20)

        def send(amount, precise=False):
            event = QWheelEvent(point, screen, QPoint(0, amount) if precise else QPoint(),
                                QPoint() if precise else QPoint(0, amount), Qt.NoButton, Qt.NoModifier,
                                Qt.ScrollUpdate if precise else Qt.NoScrollPhase, False,
                                Qt.MouseEventSynthesizedBySystem if precise else Qt.MouseEventNotSynthesized,
                                touchpad if precise else QPointingDevice.primaryPointingDevice())
            event.setTimestamp(int(time.monotonic() * 1000))
            QGuiApplication.sendEvent(self.window, event)

        send(-120)
        animated = self.window.property("speed") > 1 / 200
        if animated:
            self.assertAlmostEqual(nav.property("contentY"), 0, delta=1)
        else:
            self.assertAlmostEqual(nav.property("contentY"), 96, delta=1)
        send(-120)
        self.wait_for(lambda: abs(nav.property("contentY") - 192) < 1)
        QTest.qWait(170)

        if animated:
            send(-120)
            send(120)
            self.wait_for(lambda: abs(nav.property("contentY") - 96) < 1)
            QTest.qWait(170)
        send(-120)
        position = nav.property("contentY")
        send(-30, precise=True)
        self.assertAlmostEqual(nav.property("contentY"), position + 30, delta=1)
        QTest.qWait(200)
        self.assertAlmostEqual(nav.property("contentY"), position + 30, delta=1)

    def test_scrolled_glyphs_do_not_paint_over_the_sidebar_title_or_search(self):
        nav = self.item("settingsNavigation")
        last = nav.property("contentHeight") - nav.height()
        positions = [last, last / 2] + [last / 2 + offset for offset in range(-20, 21, 2)]
        for position in positions:
            nav.setProperty("contentY", max(0, min(last, position)))
            QTest.qWait(30)
            image = self.window.grabWindow(); scale = self.window.devicePixelRatio()
            top = nav.mapToScene(QPointF()).y()
            # The white page marks belong inside the viewport. The title/search
            # above them use dark text on glass, including with the real fonts.
            for edge, start, end in (("above", 42, top - 3),
                                     ("below", top + nav.height() + 3, self.window.height() - 3)):
                white = sum(1 for x in range(int(24 * scale), int(36 * scale))
                            for y in range(int(start * scale), int(end * scale))
                            if min(image.pixelColor(x, y).red(), image.pixelColor(x, y).green(),
                                   image.pixelColor(x, y).blue()) > 253)
                self.assertLessEqual(white, 4, (position, scale, edge, white))
        self.capture("sidebar-clipping")

    def test_scroller_keys_and_modified_wheel_keep_native_page_steps_and_bounds(self):
        view = self.item("settingsScroller"); view.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Home)
        self.assertEqual(view.property("contentY"), 0)
        QTest.keyClick(self.window, Qt.Key_PageDown)
        self.assertGreater(view.property("contentY"), 0)
        QTest.keyClick(self.window, Qt.Key_End)
        last = view.property("contentHeight") - view.height()
        self.assertAlmostEqual(view.property("contentY"), last)
        QTest.keyClick(self.window, Qt.Key_Home)
        QTest.keyClick(self.window, Qt.Key_Down)
        self.assertAlmostEqual(view.property("contentY"), min(96, last))
        QTest.keyClick(self.window, Qt.Key_Home)
        point = view.mapToScene(QPointF(view.width() - 24, view.height() / 2))
        event = QWheelEvent(point, QPointF(self.window.mapToGlobal(point.toPoint())), QPoint(), QPoint(0, -120),
                            Qt.NoButton, Qt.ControlModifier, Qt.NoScrollPhase, False)
        QGuiApplication.sendEvent(self.window, event); QTest.qWait(50)
        self.assertAlmostEqual(view.property("contentY"), min(view.height(), last))

    def test_light_previews_share_the_hours_strip_and_keep_photo_reads_asynchronous(self):
        def image(name):
            pending = [self.item(name)]
            while pending:
                obj = pending.pop()
                if obj.metaObject().indexOfProperty("mipmap") >= 0:
                    return obj
                pending.extend(obj.childItems())
            self.fail("Missing thumbnail for " + name)

        lights = [image("lightChoice-" + key) for key in ("hours", "mist", "smoke")]
        series = [image("seriesChoice-" + key) for key in ("hours", "lilies", "haystacks", "magpie", "seasons")]
        self.assertEqual(lights[0].property("source"), series[0].property("source"))
        self.assertTrue(image("seriesChoice-photo").property("asynchronous"))
        self.wait_for(lambda: all(item.property("progress") == 1 and item.implicitWidth() > 0
                                  for item in lights + series))
        self.assertEqual(len({item.property("source").toString() for item in lights + series}), 7)

    def test_scroll_background_still_drags_the_window_and_controls_still_click(self):
        method = self.window.metaObject().indexOfSignal("backgroundMoveRequested()")
        spy = QSignalSpy(self.window, self.window.metaObject().method(method))
        view = self.item("settingsScroller")
        point = view.mapToScene(QPointF(view.width() - 24, view.height() / 2)).toPoint()
        QTest.mousePress(self.window, Qt.LeftButton, Qt.NoModifier, point)
        QTest.mouseMove(self.window, point - QPoint(40, 0), 25)
        QTest.mouseRelease(self.window, Qt.LeftButton, Qt.NoModifier, point - QPoint(40, 0))
        QTest.qWait(20)
        self.assertEqual(spy.count(), 1)
        self.assertEqual(view.property("contentY"), 0)
        choice = self.item("lightChoice-mist")
        point = choice.mapToScene(QPointF(choice.width() / 2, choice.height() / 2)).toPoint()
        self.helper.commands.clear()
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, point); QTest.qWait(20)
        self.assertEqual(self.helper.commands.count(["helper", "light", "mist"]), 1)
        self.assertEqual(spy.count(), 1)

    def test_advanced_sound_hint_wraps_in_a_narrow_window(self):
        select_settings_page(self.window, "sound")
        self.window.setWidth(800)
        QTest.qWait(100)
        hint = self.item("advancedSoundHint")
        self.assertGreater(hint.property("lineCount"), 1)
        self.assertLessEqual(hint.property("contentWidth"), hint.width() + 1)
        self.assertFalse(hint.property("truncated"))

    def test_choice_captions_are_readable_and_inside_their_cards_when_resizing(self):
        def descendants(item):
            for child in item.childItems():
                yield child
                yield from descendants(child)

        def check(names):
            cards = [self.item(name) for name in names]
            for card in cards:
                for text in (item for item in descendants(card)
                             if item.inherits("QQuickText") and item.isVisible() and item.property("text")):
                    self.assertFalse(text.property("truncated"), (card.objectName(), text.property("text")))
                    point = text.mapToItem(card, QPointF())
                    self.assertGreaterEqual(point.x(), -1, card.objectName())
                    self.assertGreaterEqual(point.y(), -1, card.objectName())
                    self.assertLessEqual(point.x() + text.width(), card.width() + 1,
                                         (card.objectName(), text.property("text")))
                    self.assertLessEqual(point.y() + text.height(), card.height() + 1,
                                         (card.objectName(), text.property("text")))
                for other in cards:
                    if card is other: continue
                    a = card.mapToScene(QPointF()); b = other.mapToScene(QPointF())
                    self.assertTrue(a.x() + card.width() <= b.x() + 1 or b.x() + other.width() <= a.x() + 1
                                    or a.y() + card.height() <= b.y() + 1 or b.y() + other.height() <= a.y() + 1,
                                    (card.objectName(), other.objectName()))

        lights = ["lightChoice-" + name for name in ("hours", "mist", "smoke")]
        series = ["seriesChoice-" + name for name in ("hours", "lilies", "haystacks", "magpie", "seasons", "photo")]
        modes = ["powerMode-" + name for name in ("power-saver", "balanced", "performance")]
        for width in (760, 900, 760):
            self.window.resize(width, 520); self.open("light")
            check(lights); check(series)
            self.capture("readable-light-" + str(width))
            self.item("seriesChoice-photo").forceActiveFocus(Qt.TabFocusReason); QTest.qWait(40)
            self.capture("readable-photo-" + str(width))
            self.open("power"); check(modes)
            self.item("powerMode-performance").forceActiveFocus(Qt.TabFocusReason); QTest.qWait(40)
            self.capture("readable-power-" + str(width))

    def test_lost_window_observers_stop_polling_and_keep_a_usable_screen_size(self):
        self.engine.rootContext().setContextProperty("windowActivity", None)
        self.engine.rootContext().setContextProperty("windowArea", None)
        QTest.qWait(40)
        self.assertFalse(self.window.property("pollingActive"))
        self.assertGreater(self.window.property("availableWidth"), 0)
        self.assertGreater(self.window.property("availableHeight"), 0)

    def test_first_battery_sample_reads_policy_once_and_real_changes_refresh_it(self):
        helper = self.helper
        helper.commands.clear()
        helper.replies["status"] = json.dumps(dict(battery=42, plugged=True))
        self.open("power")
        reads = lambda: helper.commands.count(["helper", "power"])
        self.assertEqual(reads(), 1)
        helper.replies["status"] = json.dumps(dict(battery=42, plugged=False))
        self.window.refreshConnections()
        self.wait_for(lambda: reads() == 2)
        helper.replies["status"] = json.dumps(dict(battery=41, plugged=False))
        self.window.refreshConnections()
        QTest.qWait(260)
        self.assertEqual(reads(), 2)
        helper.replies["status"] = json.dumps(dict(battery=18, plugged=False))
        self.window.refreshConnections()
        self.wait_for(lambda: reads() == 3)
        helper.replies["status"] = json.dumps(dict(battery=18, plugged=True))
        self.window.refreshConnections()
        self.wait_for(lambda: reads() == 4)

    def test_charger_event_during_power_status_read_gets_one_fresh_sample(self):
        helper = self.helper
        helper.hold_status = True
        self.open("power")
        self.assertEqual(len(helper.pending_status), 1)
        for _ in range(5):
            self.window.refreshConnections()
        self.assertEqual(len(helper.pending_status), 1)
        helper.complete(helper.pending_status.pop(), '{"battery":42,"plugged":true}')
        self.wait_for(lambda: len(helper.pending_status) == 1)
        helper.complete(helper.pending_status.pop(), '{"battery":42,"plugged":false}')
        self.wait_for(lambda: helper.commands.count(["helper", "power"]) == 2)
        self.assertEqual(helper.pending_status, [])

    def test_late_power_snapshot_cannot_undo_a_confirmed_mode(self):
        helper = self.helper
        old = helper.replies["power"]
        self.open("power")
        helper.held_commands.update(["power", "power-mode"])
        self.window.reloadPower()
        stale = helper.pending_commands.pop()
        button = self.item("powerMode-performance")
        button.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Space)
        job = helper.pending_commands.pop()
        state = dict(json.loads(old), mode="performance", activeMode="performance")
        helper.complete(job, json.dumps(dict(ok=True, state=state)))
        for ticket in helper.pending_commands[:]:
            helper.complete(ticket, json.dumps(state))
        helper.complete(stale, old)
        self.assertTrue(button.property("picked"))
        self.assertTrue(button.hasActiveFocus())

    def test_power_timers_coalesce_repeated_choices_and_keep_edits_across_pages(self):
        helper = self.helper
        state = dict(json.loads(helper.replies["power"]), hasBattery=True, hasLid=True,
                     ac=dict(screen=600, sleep=900), battery=dict(screen=300, sleep=600), lidAction=1)
        helper.replies["power"] = json.dumps(state)
        self.open("power")
        helper.commands.clear()
        helper.held_commands.update(["power", "power-time", "power-lid"])
        self.window.powerTime("ac", "screen", 300)
        self.window.powerTime("ac", "screen", 900)
        self.window.powerAction("lid", 32)
        self.window.powerTime("ac", "screen", 1800)
        self.window.powerTime("battery", "sleep", 300)
        self.assertEqual(len(helper.pending_commands), 1)
        self.open("light")
        self.open("power")
        self.window.reloadPower()
        for _ in range(4):
            self.assertEqual(len(helper.pending_commands), 1)
            helper.complete(helper.pending_commands.pop(), '{"ok":true}')
        self.assertEqual([cmd[2:] for cmd in helper.commands if cmd[1] == "power-time"],
                         [["ac", "screen", "300"], ["ac", "screen", "1800"], ["battery", "sleep", "300"]])
        self.assertEqual(helper.commands.count(["helper", "power-lid", "32"]), 1)
        self.assertEqual(helper.commands.count(["helper", "power"]), 1)
        state["ac"]["screen"] = 1800
        state["battery"]["sleep"] = 300
        state["lidAction"] = 32
        helper.complete(helper.pending_commands.pop(), json.dumps(state))
        self.assertEqual(self.item("lidActionChoices").property("current"), 32)
        self.assertEqual(self.item("ac-screen").property("current"), 1800)
        self.assertEqual(self.item("battery-sleep").property("current"), 300)

    def test_screen_timer_keeps_keyboard_focus_after_a_save_and_refresh(self):
        state = dict(json.loads(self.helper.replies["power"]), hasBattery=True, ac=dict(screen=600))
        self.helper.replies["power"] = json.dumps(state)
        self.open("power")
        self.helper.held_commands.update(["power-time", "power"])
        control = self.item("ac-screen")
        flow = next(child for child in control.childItems() if len(child.childItems()) >= 5)
        choice = next(child for child in flow.childItems() if child.activeFocusOnTab())
        choice.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Space)
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true}')
        state["ac"]["screen"] = 300
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(state))
        QTest.qWait(120)
        self.assertIs(control, self.item("ac-screen"))
        self.assertTrue(choice.hasActiveFocus())
        self.assertEqual(control.property("current"), 300)

    def test_lock_switch_waits_for_confirmation_and_recovers_after_a_failed_write(self):
        helper = self.helper
        state = dict(json.loads(helper.replies["power"]), lockAfter=5, lockOnResume=False)
        helper.held_commands.update(["lock-resume", "power"])
        self.open("power#lock")
        row = self.item("lockOnResumeRow")
        self.assertFalse(row.property("checkable"))
        self.assertFalse(row.property("tappable"))
        helper.complete(helper.pending_commands.pop(), json.dumps(state))
        self.assertTrue(row.property("checkable"))
        self.assertFalse(row.property("checked"))
        QMetaObject.invokeMethod(row, "tapped")
        QMetaObject.invokeMethod(row, "tapped")
        self.assertFalse(row.property("checked"))
        self.assertFalse(row.property("tappable"))
        self.assertEqual(len(helper.pending_commands), 1)
        helper.complete(helper.pending_commands.pop(), '{"ok":false}', 1)
        helper.complete(helper.pending_commands.pop(), json.dumps(state))
        self.assertIn("Try again", row.property("detail"))
        self.assertFalse(row.property("checked"))
        QMetaObject.invokeMethod(row, "tapped")
        helper.complete(helper.pending_commands.pop(), '{"ok":true}')
        self.assertTrue(row.property("checked"))
        self.assertNotIn("Try again", row.property("detail"))

    def test_charging_limit_only_reports_what_the_battery_confirmed(self):
        helper = self.helper
        self.open("power#battery-limit")
        helper.held_commands.update(["battery-care", "battery-limit"])
        self.open("light")
        self.open("power#battery-limit")
        stale = helper.pending_commands.pop()
        row = self.item("search-battery-limit")
        self.assertTrue(row.property("checked"))
        QMetaObject.invokeMethod(row, "tapped")
        QMetaObject.invokeMethod(row, "tapped")
        self.assertFalse(row.property("tappable"))
        self.assertTrue(row.property("checked"))
        self.assertEqual(len(helper.pending_commands), 1)
        helper.complete(helper.pending_commands.pop(), '{"ok":false,"state":{"supported":true,"limit":80}}', 1)
        self.assertIn("Try again", row.property("detail"))
        self.assertTrue(row.property("checked"))
        self.assertTrue(row.property("tappable"))
        QMetaObject.invokeMethod(row, "tapped")
        helper.complete(helper.pending_commands.pop(), '{"ok":true,"state":{"supported":true,"limit":100}}')
        helper.complete(stale, helper.replies["battery-care"])
        self.assertFalse(row.property("checked"))
        self.assertNotIn("Try again", row.property("detail"))

    def test_limit_is_reachable_without_a_battery_percentage(self):
        self.helper.replies["status"] = "{}"
        self.open("power")
        self.assertFalse(self.item("batteryStatusRow").isVisible())
        charge = self.item("search-battery-limit")
        self.assertTrue(charge.isVisible())
        self.assertTrue(charge.property("tappable"))

    def test_late_search_jump_respects_a_new_keyboard_selection(self):
        self.helper.replies["power"] = json.dumps(dict(lockOnResume=True, lockAfter=5))
        self.open("power")
        self.window.open("power#lock")
        row = self.item("lockOnResumeRow")
        row.forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(240)
        self.assertTrue(row.hasActiveFocus())
        self.assertEqual(self.window.property("pendingAnchor"), "")

    def test_power_choices_fill_the_last_row_as_the_window_resizes(self):
        self.open("power")
        for width in (608, 1000, 608):
            self.engine.rootContext().setContextProperty("windowArea", dict(width=width+32, height=800))
            self.window.resize(width, 700)
            first, second, last = (self.item("powerMode-" + mode) for mode in
                                   ("power-saver", "balanced", "performance"))
            # The layout can take another frame after its column count changes.
            self.wait_for(lambda: self.window.width() == width
                          and last.parentItem().property("columns") == (2 if width == 608 else 3)
                          and (last.y() > first.y() if width == 608 else abs(last.y() - first.y()) <= 1))
            self.assertAlmostEqual(first.y(), second.y(), delta=1)
            if width == 608:
                self.assertGreater(last.y(), first.y())
                self.assertAlmostEqual(last.width(), last.parentItem().width(), delta=1)
            else:
                self.assertAlmostEqual(last.y(), first.y(), delta=1)
                self.assertAlmostEqual(last.width(), first.width(), delta=2)

    def test_power_choice_keeps_keyboard_focus_through_its_reply_and_refresh(self):
        self.open("power")
        choice = self.item("powerMode-power-saver"); choice.forceActiveFocus(Qt.TabFocusReason)
        self.helper.replies["power"] = json.dumps(dict(mode="power-saver", modes=["balanced", "power-saver", "performance"]))
        replies = QSignalSpy(self.helper.done)
        self.helper.commands.clear(); QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: replies.count() >= 2)
        self.assertEqual(self.helper.commands.count(["helper", "power-mode", "power-saver"]), 1)
        self.assertIs(self.item("powerMode-power-saver"), choice)
        self.assertTrue(choice.hasActiveFocus())
        before = replies.count()
        QMetaObject.invokeMethod(self.window, "reloadPower")
        self.wait_for(lambda: replies.count() > before)
        self.assertIs(self.item("powerMode-power-saver"), choice)
        self.assertTrue(choice.hasActiveFocus())

    def test_windows_graphics_preference_ignores_stale_reads_and_failed_saves(self):
        helper = self.helper
        helper.replies["program-graphics"] = '{"ok":false}'
        self.open("power")
        controls = self.item("windowsGraphicsOptions")
        self.assertFalse(controls.isVisible())
        helper.replies["program-graphics"] = '{"ok":true,"mode":"power-saver"}'
        self.open("light")
        self.open("power")
        controls = self.item("windowsGraphicsOptions")
        self.assertTrue(controls.isVisible())
        self.assertEqual(controls.property("current"), "power-saver")
        helper.held_commands.add("program-graphics")
        self.open("light")
        self.open("power")
        read = helper.pending_commands.pop()
        controls = self.item("windowsGraphicsOptions")
        def pick(value):
            buttons = [item for item in controls.childItems()[0].childItems() if item.property("modelData")]
            button = next(item for item in buttons if item.property("modelData")[0] == value)
            button.forceActiveFocus(Qt.TabFocusReason)
            QTest.keyClick(self.window, Qt.Key_Space)
            self.assertEqual(helper.commands[-1][1:], ["program-graphics", value])
            self.assertFalse(controls.isEnabled())
            return helper.pending_commands.pop()
        save = pick("on")
        self.open("light")
        self.open("power")
        self.assertFalse(helper.pending_commands)
        helper.complete(save, '{"ok":true,"mode":"on"}')
        helper.complete(read, '{"ok":true,"mode":"power-saver"}')
        controls = self.item("windowsGraphicsOptions")
        self.assertEqual(controls.property("current"), "on")
        helper.complete(pick("off"), '{"ok":false}', 1)
        failure = self.words.i18n("Could not save this setting. Try again.")
        self.assertEqual(failure, self.item("windowsGraphicsRow").property("detail"))
        self.assertEqual(controls.property("current"), "on")
        helper.complete(pick("off"), '{"ok":true,"mode":"off"}')
        self.assertEqual(controls.property("current"), "off")
        self.assertNotEqual(failure, self.item("windowsGraphicsRow").property("detail"))

    def test_automatic_battery_saver_is_available_from_the_keyboard(self):
        state = dict(mode="automatic", activeMode="balanced", modes=["automatic", "power-saver", "performance"],
                     hasBattery=True, batterySaverAuto=True, batterySaverThreshold=20, batteryCriticalLevel=5)
        self.helper.replies["power"] = json.dumps(state)
        self.open("power")
        self.assertTrue(self.item("powerMode-automatic").property("picked"))
        self.capture("automatic-battery-saver-on")
        row = self.item("automaticBatterySaver"); row.forceActiveFocus(Qt.TabFocusReason); QTest.qWait(30)
        state = dict(state, batterySaverAuto=False)
        self.helper.replies.update({"power": json.dumps(state), "battery-saver": json.dumps(dict(ok=True, state=state))})
        self.helper.commands.clear(); QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: not self.window.property("powerBusy"))
        self.assertIn(["helper", "battery-saver", "off"], self.helper.commands)
        self.assertEqual(self.window.property("powerProblem"), "")
        self.assertFalse(self.item("automaticBatterySaver").property("checked"))
        self.assertFalse(self.item("batterySaverSwitch").property("active"))
        QTest.qWait(250)
        self.capture("automatic-battery-saver")

    def test_bluetooth_sleep_switches_follow_saved_choices(self):
        self.helper.replies.update({"status": '{"bluetooth":true}', "bluetooth-sleep": '{"ok":true,"mode":"off"}'})
        self.open("bluetooth")
        sleep_row = self.item("bluetoothSleepRow")
        wake_row = self.item("bluetoothWakeRow")
        self.assertTrue(sleep_row.isVisible())
        self.assertFalse(wake_row.isVisible())
        self.helper.commands.clear()
        self.helper.replies["bluetooth-sleep"] = '{"ok":true,"mode":"restore"}'
        sleep_row.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Space)
        self.wait_for(lambda: wake_row.isVisible() and wake_row.property("checked"))
        self.helper.replies["bluetooth-sleep"] = '{"ok":true,"mode":"stay-off"}'
        wake_row.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: not wake_row.property("checked"))
        self.assertTrue(sleep_row.property("checked"))
        self.open("light")
        self.open("bluetooth")
        self.assertTrue(self.item("bluetoothSleepRow").property("checked"))
        self.assertFalse(self.item("bluetoothWakeRow").property("checked"))
        self.assertEqual([command[2] for command in self.helper.commands if command[1] == "bluetooth-sleep"],
                         ["restore", "stay-off", "status"])

    def test_failed_power_change_keeps_the_confirmed_mode_and_releases_controls(self):
        state = dict(mode="automatic", activeMode="balanced", modes=["automatic", "power-saver", "performance"],
                     hasBattery=True, batterySaverAuto=True, batterySaverThreshold=20)
        self.helper.replies["power"] = json.dumps(state); self.open("power")
        self.helper.held_commands.add("power-mode")
        choice = self.item("powerMode-performance"); choice.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.window.property("powerBusy"))
        self.assertTrue(self.item("powerMode-automatic").property("picked"))
        self.helper.done.emit(self.helper.pending_commands[-1], json.dumps(dict(ok=False, state=state)), 1, "")
        QTest.qWait(50)
        self.assertFalse(self.window.property("powerBusy"))
        self.assertNotEqual(self.window.property("powerProblem"), "")
        self.assertTrue(self.item("powerMode-automatic").property("picked"))

    def test_choice_reflow_keeps_focus_and_never_changes_a_preference(self):
        self.open("light")
        choice = self.item("seriesChoice-seasons"); choice.forceActiveFocus(Qt.TabFocusReason)
        self.helper.commands.clear()
        for width in (900, 760, 900):
            self.window.resize(width, 520); QTest.qWait(100)
            self.assertIs(self.item("seriesChoice-seasons"), choice)
            self.assertTrue(choice.hasActiveFocus())
            self.assert_visible_in(choice, self.item("settingsScroller"))
        self.assertFalse(any(c[1] in ("light", "series", "power-mode") for c in self.helper.commands))

    def test_storage_details_scan_is_on_demand_and_escape_closes_the_dialog(self):
        self.helper.replies['storage-details'] = json.dumps(dict(ok=True, unused=[], unusedKnown=True,
            oldDownloads=[], cacheSize=1024, cache='file:///private/cache', downloads='file:///private/Downloads'))
        self.open('storage')
        self.assertFalse(any(c[1] == 'storage-details' for c in self.helper.commands))
        button = self.item('moreStorageSettings'); button.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: any(c[1] == 'storage-details' for c in self.helper.commands))
        view = self.item('storageDetailsView')
        self.assertTrue(view.isVisible())
        self.assertFalse(self.item('storageIndexCleanup').isVisible())
        self.assertFalse(button.isEnabled())
        QTest.keyClick(self.window, Qt.Key_F, Qt.ControlModifier)
        self.assertFalse(self.item("settingsSearch").hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Escape); QTest.qWait(200)
        self.assertFalse(view.isVisible())
        self.assertTrue(button.isEnabled())
        self.assertTrue(button.hasActiveFocus())

    def test_storage_actions_work_before_slow_checks_and_retry_only_missing_sections(self):
        self.helper.held_commands.add("storage-details")
        self.open("storage")
        def press(name):
            self.item(name).forceActiveFocus(Qt.TabFocusReason)
            QTest.keyClick(self.window, Qt.Key_Space)
        press("moreStorageSettings")
        self.wait_for(lambda: len(self.helper.pending_commands) == 4)
        view = self.item("storageDetailsView")
        tickets = {self.helper.commands[t - 1][2]: t for t in self.helper.pending_commands}
        self.assertEqual(set(tickets), {"apps", "downloads", "cache", "index"})
        self.assertTrue(view.property("checking"))
        self.assertFalse(self.item("storageDetailsRefresh").isEnabled())
        index = dict(pending=False, token="f"*64, estimated=2**31)
        self.helper.complete(tickets["index"], json.dumps(dict(ok=True, searchIndex=index)))
        self.wait_for(lambda: self.item("storageIndexCleanup").isEnabled() and self.item("storageIndexCleanup").isVisible())
        self.helper.replies["storage-index"] = json.dumps(dict(ok=True, searchIndex=dict(pending=True)))
        press("storageIndexCleanup")
        self.wait_for(lambda: self.item("storageIndexCleanup").property("text") == self.words.i18n("Cancel cleanup"))
        self.helper.complete(tickets["apps"], json.dumps(dict(ok=True, unusedKnown=True, unused=[], searchIndex=index)))
        self.helper.complete(tickets["downloads"], '{"ok":true,"downloadsKnown":true,"oldDownloads":[]}')
        self.assertTrue(view.property("checking"))
        self.helper.complete(tickets["cache"], "", 1)
        self.wait_for(lambda: self.item("storageDetailsRetry").isVisible())
        press("storageDetailsRetry")
        self.wait_for(lambda: len(self.helper.pending_commands) == 5)
        retry = self.helper.pending_commands[-1]
        self.assertEqual(self.helper.commands[retry - 1], ["helper", "storage-details", "cache"])
        self.helper.complete(retry, '{"ok":true,"cacheSize":42}')
        self.wait_for(lambda: not view.property("checking"))
        result = view.property("info").toVariant()
        self.assertTrue(result["searchIndex"]["pending"])
        self.assertEqual(result["cacheSize"], 42)
        self.assertFalse(self.item("storageDetailsRetry").isVisible())
        self.assertEqual(len([c for c in self.helper.commands if c[1] == "storage-index"]), 1)

    def test_storage_reopening_or_refreshing_cannot_reuse_a_cleanup_confirmation(self):
        self.helper.replies["storage-details"] = json.dumps(dict(ok=True, unusedKnown=True, token="reviewed",
            unused=[dict(name="Old", size=1024)], searchIndex=dict(pending=False), cacheSize=0))
        self.open("storage")
        def press(name):
            self.item(name).forceActiveFocus(Qt.TabFocusReason)
            QTest.keyClick(self.window, Qt.Key_Space)
        press("moreStorageSettings")
        self.wait_for(lambda: self.item("storageUnusedReview").isVisible())
        press("storageUnusedReview")
        self.wait_for(lambda: self.item("storageUnusedConfirm").isVisible())
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: not self.item("storageDetailsView").isVisible())
        self.helper.held_commands.add("storage-details")
        press("moreStorageSettings")
        self.wait_for(lambda: len(self.helper.pending_commands) == 4)
        view = self.item("storageDetailsView")
        self.assertFalse(view.property("confirming"))
        self.assertFalse(self.item("storageUnusedConfirm").isVisible())
        for ticket in self.helper.pending_commands:
            self.helper.complete(ticket, "", 1)
        self.wait_for(lambda: not view.property("checking"))
        self.assertFalse(view.property("info").toVariant().get("token"))
        self.assertFalse(self.item("storageUnusedReview").isVisible())
        self.assertFalse(any(c[1] == "storage-unused-clean" for c in self.helper.commands))

    def test_storage_index_review_can_be_scheduled_and_cancelled(self):
        index = dict(pending=False, token='f'*64, estimated=2**31, skipped=True)
        self.helper.replies['storage-details'] = json.dumps(dict(ok=True, searchIndex=index))
        self.open('storage')
        self.item('moreStorageSettings').forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(200)
        action = self.item('storageIndexCleanup')
        self.assertTrue(action.isVisible())
        self.assertFalse(any(c[1] == 'storage-index' for c in self.helper.commands))
        self.helper.replies['storage-index'] = json.dumps(dict(ok=True, searchIndex=dict(pending=True)))
        action.forceActiveFocus(Qt.TabFocusReason); QTest.keyClick(self.window, Qt.Key_Space)
        self.wait_for(lambda: action.property('text') == self.words.i18n('Cancel cleanup'))
        self.helper.replies['storage-index'] = json.dumps(dict(ok=True, searchIndex=index))
        action.forceActiveFocus(Qt.TabFocusReason); QTest.keyClick(self.window, Qt.Key_Space)
        self.wait_for(lambda: action.property('text') == self.words.i18n('Reduce size at next sign-in'))
        self.assertEqual([c[2:] for c in self.helper.commands if c[1] == 'storage-index'],
                         [['schedule', index['token']], ['cancel']])

    def test_storage_trash_requires_a_separate_confirmation_and_waits_for_success(self):
        helper = self.helper
        helper.held_commands.add("empty-trash")
        capacity = dict(total=4096, free=1024, occupied=3072, measured=False)
        helper.replies["storage-capacity"] = json.dumps(capacity)
        self.open("storage")
        self.window.resize(960, 820)
        row, button = self.item("storageTrash"), self.item("emptyTrash")
        self.assertTrue(self.item("openTrash").isVisible())
        self.assertFalse(button.isVisible())
        info = dict(capacity, measured=True, trash=0, trashHasItems=True)
        self.window.setProperty("storageInfo", info)
        self.assertTrue(button.isVisible())
        self.assertNotEqual(row.property("detail"), self.words.i18n("Empty"))
        button.forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(350)
        pos = button.mapToScene(QPointF(button.width() - 12, button.height() / 2)).toPoint()
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
        self.assertIn(self.words.i18n("Items in Trash on connected drives will also be deleted."),
                      row.property("detail"))
        QTest.qWait(40)
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
        self.assertNotIn(["helper", "empty-trash"], helper.commands)
        self.assertEqual(button.property("text"), self.words.i18n("Empty for good"))
        viewport = self.item("settingsScroller")
        self.wait_for(lambda: row.mapToItem(viewport, QPointF()).y() >= 0
                      and row.mapToItem(viewport, QPointF(0, row.height())).y() <= viewport.height() + 1)
        self.capture("trash-review")
        button.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(row.property("detail"), self.words.i18n("Working…"))
        self.assertFalse(self.item("measureStorageButton").isEnabled())
        self.assertTrue(self.window.property("storageInfo")["trashHasItems"])
        self.window.emptyTrash()
        self.window.measureStorage()
        self.assertEqual(helper.commands.count(["helper", "empty-trash"]), 1)
        self.assertNotIn(["helper", "storage"], helper.commands)
        helper.complete(helper.pending_commands.pop(), '{"ok":true}')
        self.wait_for(lambda: self.window.property("storageLoaded"))
        self.assertEqual(row.property("detail"), self.words.i18n("Trash emptied."))
        self.assertFalse(button.isVisible())
        self.assertTrue(self.item("measureStorageButton").isEnabled())

    def test_storage_trash_failure_does_not_claim_success_or_retry(self):
        helper = self.helper
        helper.held_commands.add("empty-trash")
        capacity = dict(total=4096, free=1024, occupied=3072, measured=False)
        helper.replies["storage-capacity"] = json.dumps(capacity)
        self.open("storage")
        row, button = self.item("storageTrash"), self.item("emptyTrash")
        for count, (reply, code) in enumerate([('{"ok":false}', 0), ('{"ok":true}', 1),
                                               ('{"ok":"true"}', 0), ('invalid', 0)], 1):
            self.window.setProperty("storageInfo", dict(capacity, measured=True, trash=1024))
            button.forceActiveFocus(Qt.TabFocusReason)
            QTest.keyClick(self.window, Qt.Key_Return)
            QTest.keyClick(self.window, Qt.Key_Return)
            helper.complete(helper.pending_commands.pop(), reply, code)
            self.wait_for(lambda: self.window.property("storageLoaded"))
            self.assertEqual(row.property("detail"), self.words.i18n("Some items may still be in Trash."))
            self.assertTrue(self.item("openTrash").isVisible())
            self.assertFalse(button.isVisible())
            self.assertEqual(helper.commands.count(["helper", "empty-trash"]), count)
        self.assertNotIn(["helper", "storage"], helper.commands)

    def test_storage_picker_targets_the_selected_mount_and_discards_late_results(self):
        helper = self.helper
        first = dict(name="System drive", key="70", root="/var", total=874000000000, free=300000000000,
                     occupied=574000000000, used=559000000000, reserved=15000000000)
        second = dict(name="Studio", key="99", root="/mnt/Studio 1", total=200000000000, free=56000000000,
                      occupied=144000000000)
        helper.replies["storage-capacity"] = json.dumps(dict(first, measured=False, volumes=[first, second],
                                                              downloadsPath="/home/me/Incoming"))
        helper.held_commands.add("storage")
        self.open("storage")
        self.window.resize(1000, 780)
        picker = self.item("storageDrivePicker")
        self.assertEqual(picker.property("count"), 2)
        self.assertEqual(self.window.property("storageKey"), "70")
        self.assertIn("300", self.item("storageFreeSpace").property("text"))
        self.window.measureStorage()
        late = helper.pending_commands.pop()
        self.window.chooseVolume(1)
        self.assertIn("56", self.item("storageFreeSpace").property("text"))
        self.window.measureStorage()
        self.assertIn(["helper", "storage", "99"], helper.commands)
        helper.complete(late, json.dumps(dict(first, measured=True)))
        self.assertTrue(self.window.property("storageBusy"))
        folder = "/mnt/Studio 1/Films & photos"
        helper.complete(helper.pending_commands.pop(), json.dumps(dict(second, measured=True, rows=[
            dict(path=folder, size=53000000000, folder=True),
            dict(path="/mnt/Studio 1/Music", size=15000000000, folder=True)])))
        self.wait_for(lambda: not self.window.property("storageBusy"))
        QTest.qWait(450)
        self.capture("storage-volumes")
        QMetaObject.invokeMethod(self.item("storageItem-0"), "clicked")
        self.assertIn(["helper", "storage-map", "99", folder.encode().hex()], helper.commands)
        self.assertEqual(self.window.property("downloadsPath"), "/home/me/Incoming")
        self.window.chooseVolume(0)
        self.assertNotIn("rows", self.window.property("storageInfo").toVariant())

    def test_storage_balances_scan_and_updates_index_without_blocking_navigation(self):
        helper = self.helper
        gb = 10**9
        first = dict(name="System drive", key="70", root="/var", total=874*gb, free=292*gb,
                     occupied=582*gb, used=568*gb, reserved=14*gb)
        second = dict(name="USB", key="91", root="/mnt/USB", total=200*gb, free=90*gb,
                      occupied=110*gb, used=110*gb)
        scan = dict(first, measured=True, scanUsed=568*gb, versions=29, unreadable=True, checkIndex=True,
                    blocked=["/var/roothome"], systemFiles=34*gb, metadata=24*gb, referenced=277*gb, rows=[
                        dict(path="/var/home/me/.local", folder=True, size=121*gb),
                        dict(path="/var/home/me/Documents", folder=True, size=73*gb)])
        helper.replies["storage-capacity"] = json.dumps(dict(first, measured=False, volumes=[first, second]))
        helper.replies["storage"] = json.dumps(scan)
        helper.held_commands.add("storage-history")
        self.open("storage")
        self.assertNotIn(["helper", "storage-history", "70"], helper.commands)
        self.window.measureStorage()
        self.wait_for(lambda: helper.pending_commands)
        self.assertFalse(self.window.property("storageBusy"))
        balance = self.item("storageBreakdown")
        self.assertEqual(balance.property('listed'), 194*gb)
        self.assertEqual(balance.property('smaller'), 83*gb)
        self.assertEqual(balance.property('remaining'), 233*gb)
        self.assertAlmostEqual(self.item("storageItem-0").property("share"), 121 / 568)
        details = self.item("storageScanDetails")
        details.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Space)
        self.assertTrue(balance.property("detailsOpen"))
        reply = json.dumps(dict(key="70", savedIndex=148*gb, versions=29))
        helper.complete(helper.pending_commands.pop(), reply)
        self.wait_for(lambda: balance.property('remaining') == 85*gb)
        self.assertTrue(balance.property("detailsOpen"))
        self.assertEqual(balance.property('measured') + balance.property('remaining'), 568*gb)
        self.window.measureStorage()
        self.wait_for(lambda: helper.pending_commands)
        self.window.chooseVolume(1)
        helper.complete(helper.pending_commands.pop(), reply)
        self.assertNotIn('savedIndex', self.window.property('storageInfo').toVariant())
        self.assertFalse(balance.isVisible())

    def test_storage_other_details_keep_folder_estimates_separate_and_reuse_comparisons(self):
        helper = self.helper
        volume = dict(name="System drive", key="70", root="/var", total=8000, used=5000, free=2000,
                      occupied=6000, reserved=1000)
        date = '2026-12-28 01.15'
        helper.replies['storage-capacity'] = json.dumps(dict(volume, measured=False, volumes=[volume]))
        helper.replies['storage'] = json.dumps(dict(volume, measured=True, versions=1, checkIndex=True,
            snapshotDates=[date], protectedFolders=['/var/roothome'], held=dict(size=50, count=1,
            rows=[dict(path='/var/tmp/held', apps=['player'], size=50)]),
            rows=[dict(path='/var/lib/test', folder=True, size=3000)]))
        helper.held_commands.update(['storage-history', 'storage-protected', 'storage-snapshot'])
        self.open('storage')
        self.window.measureStorage()
        self.wait_for(lambda: helper.pending_commands)
        history = helper.pending_commands.pop()
        button = self.item('storageCategory-other')
        button.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Space)
        panel = self.item('storageOtherSpace')
        self.assertTrue(panel.isVisible())
        self.assertEqual(panel.property('unknown'), 1950)
        self.assertFalse(any(c[1] in ('storage-protected', 'storage-snapshot') for c in helper.commands))
        self.item('compareStorageSnapshot').clicked.emit()
        self.assertIn(['helper', 'storage-snapshot', '70', '202612280115'], helper.commands)
        ticket = helper.pending_commands.pop()
        helper.complete(history, json.dumps(dict(key='70', versions=1, savedIndex=1200,
            indexPath='/var/home/me/index', indexRows=[dict(date=date, size=1200, path='/var/old/index')])))
        self.wait_for(lambda: panel.property('unknown') == 750)
        self.assertTrue(panel.isVisible())
        helper.complete(ticket, json.dumps(dict(key='70', date=date, ok=True, count=1,
            rows=[dict(path='/var/old/file', original='/var/home/me/file', size=5000, missing=True)])))
        self.assertEqual(panel.property('unknown'), 750)
        self.window.inspectOtherSpace(date)
        self.assertEqual(sum(c[1] == 'storage-snapshot' for c in helper.commands), 1)
        self.item('storageIndexDates').clicked.emit()
        self.item('storageHeldFiles').clicked.emit()
        self.item('measureProtectedFolders').clicked.emit()
        helper.complete(helper.pending_commands.pop(), json.dumps(dict(key='70', date=None, ok=True,
            rows=[dict(path='/var/roothome', size=100)])))
        self.wait_for(lambda: panel.property('unknown') == 650)
        self.assertEqual(self.item('storageBreakdown').property('remaining'), 800)

    def test_storage_only_lists_existing_indexes_after_exclusion(self):
        helper = self.helper
        volume = dict(name='System drive', key='70', root='/var', total=8000, used=5000, free=2000,
                      occupied=6000, reserved=1000)
        dates = ['2026-12-29 01.00', '2026-12-28 22.00']
        helper.replies['storage-capacity'] = json.dumps(dict(volume, measured=False, volumes=[volume]))
        helper.replies['storage'] = json.dumps(dict(volume, measured=True, versions=2, checkIndex=True,
            indexExcluded=True, snapshotDates=dates, rows=[dict(path='/var/lib/test', folder=True, size=3000)]))
        helper.held_commands.add('storage-history')
        self.open('storage')
        self.window.measureStorage()
        self.wait_for(lambda: helper.pending_commands)
        self.item('storageCategory-indexes').clicked.emit()
        self.assertTrue(self.item('storageIndexExclusion').isVisible())
        self.assertFalse(self.item('storageIndexDates').isVisible())
        helper.complete(helper.pending_commands.pop(), json.dumps(dict(key='70', versions=2, savedIndex=1200,
            indexRows=[dict(date=dates[0], size=0, present=False, path='/var/new/index'),
                       dict(date=dates[1], size=1200, present=True, path='/var/old/index')])))
        self.wait_for(lambda: self.item('storageIndexDates').isVisible())
        panel = self.item('storageOtherSpace')
        self.assertEqual(len(panel.property('indexes').toVariant()), 1)
        self.assertEqual(panel.property('dates').toVariant(), dates)

    def test_storage_history_error_preserves_unmeasured_space_and_overlap_hides_chart(self):
        helper = self.helper
        volume = dict(name="System drive", key="70", root="/var", total=8000, used=5000, free=2000,
                      occupied=6000, reserved=1000)
        helper.replies["storage-capacity"] = json.dumps(dict(volume, measured=False, volumes=[volume]))
        helper.replies["storage"] = json.dumps(dict(volume, measured=True, versions=7, checkIndex=True,
            rows=[dict(path="/var/lib/test", folder=True, size=3000)]))
        helper.held_commands.add("storage-history")
        self.open("storage")
        self.window.measureStorage()
        self.wait_for(lambda: helper.pending_commands)
        helper.complete(helper.pending_commands.pop(), "{}", 1)
        balance = self.item("storageBreakdown")
        self.assertEqual(balance.property('remaining'), 2000)
        self.assertIsNone(self.window.property('storageInfo').toVariant()['savedIndex'])
        self.window.setProperty("storageInfo", dict(volume, measured=True,
            rows=[dict(path="/var/lib/test", folder=True, size=5700)]))
        self.assertEqual(balance.property('remaining'), -700)
        self.assertFalse(self.item('storageEstimateBar').isVisible())

    def test_storage_unmounted_selection_requires_review_and_targets_the_selected_volume(self):
        first = dict(name="System drive", key="70", root="/var", total=8000000000, free=4000000000, occupied=4000000000)
        helper = self.helper
        helper.replies["storage-capacity"] = json.dumps(dict(first, measured=False, volumes=[first]))
        part = dict(name="Windows", format="ntfs", size=5000000000, path="/dev/demo4", mounts=[], inspectable=True)
        drive = dict(path="/dev/demo", name="Demo", size=20000000000, system=True, locked=True, gaps=[],
                     table="gpt", token="reviewed", partitions=[part])
        helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[drive]))
        self.open("storage")
        picker = self.item("storageDrivePicker")
        self.wait_for(lambda: picker.property("count") == 2)
        self.assertTrue(QMetaObject.invokeMethod(picker, "activated", Q_ARG(int, 1)))
        dialog = self.window.findChild(QObject, "mountForScanDialog")
        self.wait_for(lambda: dialog.property("visible"))
        self.assertFalse(any("inspect" in cmd for cmd in helper.commands))
        helper.held_commands.add("storage-disks")
        self.assertTrue(QMetaObject.invokeMethod(dialog, "accept"))
        self.assertIn(["helper", "storage-disks", "inspect", "reviewed", part["path"].encode().hex(), "-", "0", "-"], helper.commands)
        root = "/run/media/me/Windows"
        mounted = dict(first, name="Windows", root=root, key="104")
        helper.replies["storage-capacity"] = json.dumps(dict(first, measured=False, volumes=[first, mounted]))
        helper.complete(helper.pending_commands.pop(), json.dumps(dict(ok=True, root=root)))
        self.wait_for(lambda: self.window.property("storageKey") == "104")

    def test_storage_capacity_retry_never_overrides_new_measurement_or_reuses_review(self):
        h = self.helper
        h.held_commands.update(["storage-capacity", "storage"])
        self.open("storage")
        h.complete(h.pending_commands.pop(), '{"total":10,"free":11,"measured":false}')
        h.complete(h.pending_commands.pop(), '{}', 1)
        self.assertEqual(h.commands.count(["helper", "storage-capacity"]), 2)
        retry = self.item("retryStorageCapacity")
        self.assertTrue(retry.isVisible())
        QMetaObject.invokeMethod(retry, "clicked")
        late = h.pending_commands.pop()
        self.assertNotIn(["helper", "storage"], h.commands)
        self.window.measureStorage()
        info = dict(total=4096, free=1024, occupied=3072, measured=True, trash=128)
        h.complete(h.pending_commands.pop(), json.dumps(info))
        h.complete(late, json.dumps(dict(info, measured=False, free=0)))
        self.assertEqual(self.window.property("storageInfo").toVariant(), info)
        button = self.item("emptyTrash")
        QMetaObject.invokeMethod(button, "clicked")
        self.assertEqual(button.property("text"), self.words.i18n("Empty for good"))
        self.window.measureStorage()
        self.assertFalse(button.isVisible())
        h.complete(h.pending_commands.pop(), json.dumps(info))
        self.assertEqual(button.property("text"), self.words.i18n("Empty Trash"))
        self.assertNotIn(["helper", "empty-trash"], h.commands)

    def test_storage_double_click_on_review_cannot_confirm_cleanup(self):
        self.helper.replies["storage-details"] = json.dumps(dict(ok=True, unusedKnown=True, token="reviewed",
            unused=[dict(name="Old", size=1024)], searchIndex=dict(pending=False), cacheSize=0))
        self.open("storage")
        self.window.resize(960, 820)
        self.item("moreStorageSettings").forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Space)
        review = self.item("storageUnusedReview")
        self.wait_for(review.isVisible)
        QTest.qWait(70)
        pos = review.mapToScene(QPointF(review.width() - 10, review.height() / 2)).toPoint()
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
        self.assertEqual(self.window.property("page"), "storage")
        confirm = self.item("storageUnusedConfirm")
        self.wait_for(confirm.isVisible)
        QTest.qWait(40)
        self.assertTrue(confirm.contains(confirm.mapFromScene(QPointF(pos))))
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
        self.assertFalse(any(c[1] == "storage-unused-clean" for c in self.helper.commands))
        self.assertTrue(confirm.isVisible())
        confirm.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Space)
        self.assertEqual(self.helper.commands.count(["helper", "storage-unused-clean", "reviewed"]), 1)

    def test_storage_cleanup_needs_review_and_failure_keeps_candidates(self):
        self.helper.replies['storage-details'] = json.dumps(dict(ok=True, unusedKnown=True, token='reviewed',
            unused=[dict(name='Old support files', ref='runtime/org.example.Platform/x86_64/1', size=1024)], oldDownloads=[]))
        self.helper.replies['storage-unused-clean'] = '{"ok":false}'
        self.open('storage')
        self.item('moreStorageSettings').forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(200)
        self.assertFalse(any(c[1] == 'storage-unused-clean' for c in self.helper.commands))
        review = self.item('storageUnusedReview')
        review.forceActiveFocus(Qt.TabFocusReason); QTest.keyClick(self.window, Qt.Key_Space); QTest.qWait(40)
        confirm = self.item('storageUnusedConfirm'); self.assertTrue(confirm.property('visible'))
        confirm.forceActiveFocus(Qt.TabFocusReason); QTest.keyClick(self.window, Qt.Key_Space)
        self.wait_for(lambda: ['helper','storage-unused-clean','reviewed'] in self.helper.commands)
        QTest.qWait(40)
        view = self.item('storageDetailsView')
        self.assertEqual(len(view.property('info').toVariant()['unused']), 1)
        self.assertNotEqual(view.property('message'), '')
