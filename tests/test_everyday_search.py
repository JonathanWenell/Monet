"""Everyday phrases, safe navigation, and the actual Settings search controls."""
import importlib.machinery
import importlib.util
import gettext
import json
import os
import re
from pathlib import Path
import tempfile
import time
from tests.settings_support import select_settings_page
import unittest
from unittest.mock import patch

from tests.test_look import quick_helper

ROOT = Path(__file__).resolve().parents[1]


class EverydaySearch(unittest.TestCase):
    def setUp(self):
        self.q = quick_helper()

    def test_everyday_phrases_reach_the_intended_destinations(self):
        for query, target in (("make text bigger", "accessibility#size"),
                              ("Monet Health", "recovery#health"), ("missed backups", "recovery#health"),
                              ("install Windows", "windows"), ("jump to Windows", "windows"),
                              ("download Windows 11", "windows"),
                              ("install Fortnite", "games#eac"), ("Proton runtime", "games#eac"),
                              ("Discord lag", "games#downloads"),
                              ("game GPU", "games#performance"), ("last game", "games#performance"), ("low FPS", "games#performance"),
                              ("headphones", "sound#output"), ("volume mixer", "sound#mixer"),
                              ("mute app", "notifications#apps"), ("taskbar badge", "notifications#apps"),
                              ("do not disturb", "notifications#quiet"), ("notification sound", "notifications#sounds"),
                              ("notification volume", "sound#notification-volume"),
                              ("secure boot", "security#security-device"),
                              ("secureboot", "security#security-device"),
                              ("BIOS", "security#security-device"),
                              ("BIOS settings", "security#security-device"),
                              ("enable secure boot", "security#security-device"),
                              ("how do I turn on Secure Boot?", "security#security-device"),
                              ("boot certificate", "security#security-device"),
                              ("disk recovery key", "security#security-recovery"),
                              ("where is my recovery key?", "security#security-recovery"),
                              ("check key", "security#security-recovery"),
                              ("disk unlock", "security#security-recovery"),
                              ("spare key", "security#security-recovery"),
                              ("LUKS", "security#security-recovery"),
                              ("speaker limit", "sound#output-order"), ("birthday", "calendar"),
                              ("Windows files", "storage#shared-files"),
                              ("how can I make bigger text?", "accessibility#size"),
                              ("pair headphones", "bluetooth"), ("Wi-Fi", "wifi"),
                              ("restore browser tabs", "windows#return"),
                              ("undo desktop changes", "recovery"), ("restore settings", "recovery")):
            with self.subTest(query=query):
                self.assertEqual(self.q.everyday_search(query)[0]["target"], target)

    def test_power_and_download_phrases_navigate_without_changing_preferences(self):
        with patch.object(self.q, "open_settings") as settings, patch.object(self.q, "kwrite") as write:
            for query, target in (("stop screen locking", "power#lock"),
                                  ("screen keeps locking", "power#lock"),
                                  ("download folder", "storage#downloads"),
                                  ("where downloads go", "storage#downloads"),
                                  ("battery limit", "power#battery-limit"),
                                  ("keep awake", "power#keep-awake"),
                                  ("keep screen on", "power#keep-awake")):
                result = self.q.everyday_search(query)[0]
                self.assertEqual(result["target"], target)
                self.assertTrue(self.q.open_search_result(result["id"]))
                self.assertEqual(settings.call_args.args, (target,))
            write.assert_not_called()

    def test_office_search_and_defaults_use_the_document_type(self):
        for query, row, mime in (('.pptx', 'slides', 'presentationml.presentation'),
                                 ('open excel files', 'sheets', 'spreadsheetml.sheet'),
                                 ('word processor', 'documents', 'wordprocessingml.document')):
            with self.subTest(query=query):
                self.assertEqual(self.q.everyday_search(query)[0]['target'], 'apps#' + row)
                primary = 'application/vnd.openxmlformats-officedocument.' + mime
                entry = dict(Type='Application', Name='Editor', MimeType=primary + ';')
                apps = self.q.takers([('editor.desktop', entry), ('archive.desktop', dict(entry, MimeType='application/zip;'))], row)
                self.assertEqual([app['types'] for app in apps], [[primary]])

    def test_default_preserves_other_associations_and_confirms_desktop_choice(self):
        primary = self.q.DEFAULT_KINDS['slides'][0]
        entries = [('editor.desktop', dict(Type='Application', Name='Slides', MimeType=primary + ';'))]
        with tempfile.TemporaryDirectory() as folder, patch.object(self.q, 'menu_entries', return_value=entries), \
                patch.object(self.q, 'store_entry', return_value=''), patch.object(self.q, 'run') as run, \
                patch.object(self.q, 'MIMEAPPS', Path(folder) / 'mimeapps.list'):
            prefs = Path(folder) / 'mine'
            prefs.write_text('[Default Applications]\ntext/plain=keep.desktop;\n')
            prefs.chmod(0o640)
            self.q.MIMEAPPS.symlink_to(prefs)
            run.return_value = 'editor.desktop\n'
            self.assertTrue(self.q.set_default('slides', 'editor.desktop'))
            self.assertTrue(self.q.MIMEAPPS.is_symlink())
            self.assertEqual(prefs.stat().st_mode & 0o777, 0o640)
            self.assertEqual(prefs.read_text(), f'[Default Applications]\ntext/plain=keep.desktop;\n{primary}=editor.desktop;\n')
            row = next(item for item in self.q.defaults_state() if item['id'] == 'slides')
            self.assertEqual(row['apps'][0]['formats'], ['PPTX'])
            run.return_value = 'another.desktop\n'
            self.assertFalse(self.q.set_default('slides', 'editor.desktop'))
            self.assertFalse(self.q.set_default('slides', 'removed.desktop'))
            run.return_value = None
            self.assertEqual(self.q.defaults_state(), [])

    def test_default_does_not_replace_unreadable_or_concurrently_modified_files(self):
        entries = [('editor.desktop', dict(Type='Application', Name='Editor', MimeType='text/plain;'))]
        with tempfile.TemporaryDirectory() as folder, patch.object(self.q, 'menu_entries', return_value=entries), \
                patch.object(self.q, 'MIMEAPPS', Path(folder) / 'mimeapps.list'), patch.object(self.q, 'run') as run:
            path = self.q.MIMEAPPS
            path.write_bytes(b'\xff')
            self.assertFalse(self.q.set_default('text', 'editor.desktop'))
            self.assertEqual(path.read_bytes(), b'\xff')
            path.write_text('old')
            def edit(text, chosen):
                path.write_text('newer')
                return 'stale'
            with patch.object(self.q, 'with_defaults', side_effect=edit):
                self.assertFalse(self.q.set_default('text', 'editor.desktop'))
            self.assertEqual(path.read_text(), 'newer')
            self.assertEqual(list(path.parent.iterdir()), [path])
            run.assert_not_called()

    def test_password_queries_open_the_dedicated_page(self):
        for query in ('wallet', 'password', 'passwords', 'password manager', 'autofill'):
            self.assertEqual(self.q.everyday_search(query)[0]['target'], 'monet-passwords.desktop')

    def test_translated_aliases_accent_folding_and_english_fallback(self):
        alias = next(e["terms"] for e in self.q.search_catalog() if e["id"] == "text-size")
        with patch.object(self.q, "_", side_effect=lambda s: "gör text större; större text" if s == alias else s):
            for query in ("GÖR TEXT STÖRRE", "gor text storre", "make text bigger"):
                self.assertEqual(self.q.everyday_search(query)[0]["id"], "text-size")

    def test_shipped_swedish_power_and_download_aliases_use_the_same_routes(self):
        words = gettext.translation('monet', localedir=str(ROOT / 'linux/share/locale'), languages=['sv'])
        with patch.object(self.q, '_', words.gettext), patch.object(self.q, 'kwrite') as write:
            for query, target in (('sluta låsa skärmen', 'power#lock'),
                                  ('nedladdningsmapp', 'storage#downloads'),
                                  ('undanta mappar', 'privacy#search-locations'),
                                  ('senaste spelet', 'games#performance'),
                                  ('aktivera säker start', 'security#security-device'),
                                  ('slå på secure boot', 'security#security-device'),
                                  ('bios-inställningar', 'security#security-device'),
                                  ('diskens återställningsnyckel', 'security#security-recovery'),
                                  ('aterstallningsnyckel', 'security#security-recovery'),
                                  ('lås upp disk', 'security#security-recovery'),
                                  ('reservnyckel', 'security#security-recovery'),
                                  ('laddningsgräns', 'power#battery-limit'),
                                  ('tysta app', 'notifications#apps'),
                                  ('notisvolym', 'sound#notification-volume'),
                                  ('håll skärmen på', 'power#keep-awake')):
                self.assertEqual(self.q.everyday_search(query)[0]['target'], target)
            write.assert_not_called()

    def test_queries_do_not_execute_commands_or_return_unrelated_actions(self):
        with patch.object(self.q.subprocess, "Popen") as popen:
            for query in ("", "i", "how can i", "banana", "'; reboot; $(touch x)"):
                self.assertEqual(self.q.everyday_search(query), [])
            for ident in ("headphones; reboot", "$(touch x)", "not-a-result"):
                self.assertFalse(self.q.open_search_result(ident))
            popen.assert_not_called()

    def test_open_uses_only_known_routes_and_calendar_widget(self):
        with patch.object(self.q, "open_settings") as settings, patch.object(self.q.subprocess, "Popen") as popen:
            self.assertTrue(self.q.open_search_result("text-size"))
            settings.assert_called_once_with("accessibility#size")
            self.assertTrue(self.q.open_search_result("disk-key"))
            settings.assert_called_with("security#security-recovery")
            popen.assert_not_called()
            self.assertTrue(self.q.open_search_result("calendar"))
            self.assertEqual(popen.call_args.args[0], ["plasmawindowed", "org.monet.calendar"])

    def test_search_locations_opens_the_file_indexing_module(self):
        with patch.object(self.q.subprocess, 'Popen') as launch:
            self.assertEqual(self.q.main(['kde', 'filesearch']), 0)
            command = launch.call_args.args[0]
            self.assertEqual((command[0], command[-1]), ('systemsettings', 'kcm_baloofile'))

    def test_find_files_starts_the_local_search_without_forwarding_query_text(self):
        self.assertEqual(self.q.everyday_search("search by name")[0]["id"], "find-files")
        with patch.object(self.q.subprocess, "Popen") as start:
            self.assertTrue(self.q.open_search_result("find-files"))
            self.assertEqual(start.call_args.args[0], ["@BINDIR@/monet-files", "find"])
        match = dict(id="app-" + b"monet-find-files.desktop".hex(), name="Find files")
        with patch.object(self.q, "installed_app_matches", return_value=[match]), \
                patch.object(self.q, "downloaded_apps", return_value=[]), patch.object(self.q, "emit") as emit:
            self.q.main(["menu-search", b"find files".hex()])
            self.assertEqual([row for row in emit.call_args.args[0]["results"] if row["name"] == "Find files"], [match])

    def test_clock_and_security_actions_still_reach_their_command_helper(self):
        with patch.object(self.q, "ok", return_value=True) as execute, patch.object(self.q, "emit"):
            self.q.main(["ntp", "on"])
            execute.assert_called_once_with("timedatectl", "set-ntp", "true", timeout=120)
            for action, args, timeout in (("firewall-on", [], 300), ("trust-key", [], 300),
                                          ("firewall-strict", ["on"], 120),
                                          ("firewall-sharing", ["localsend", "on"], 120)):
                execute.reset_mock()
                self.q.main([action, *args])
                execute.assert_called_once_with("pkexec", f"{self.q.LIBEXECDIR}/monet-secure", action, *args, timeout=timeout)

    def test_familiar_names_reach_installed_apps_and_settings(self):
        with patch.object(self.q, "entry_by_id", return_value={"Type": "Application", "Exec": "fixture"}):
            for query, target in (("Finder", "org.kde.dolphin.desktop"),
                                  ("where is the file explorer", "org.kde.dolphin.desktop"),
                                  ("Nautilus", "org.kde.dolphin.desktop"),
                                  ("open Notepad", "org.kde.kate.desktop"),
                                  ("Activity Monitor", "org.kde.plasma-systemmonitor.desktop"),
                                  ("Task Manager", "org.kde.plasma-systemmonitor.desktop"),
                                  ("Snipping Tool", "org.kde.spectacle.desktop"),
                                  ("Archive Utility", "org.kde.ark.desktop"),
                                  ("Evince", "org.kde.okular.desktop"),
                                  ("GNOME Software", "monet-store.desktop"),
                                  ("System Preferences", "welcome"),
                                  ("File History", "backups")):
                with self.subTest(query=query):
                    self.assertEqual(self.q.everyday_search(query)[0]["target"], target)

    def test_hidden_removed_and_unavailable_apps_are_not_offered_or_opened(self):
        with tempfile.TemporaryDirectory() as temporary:
            local, system = Path(temporary) / "local", Path(temporary) / "system"
            local.mkdir(); system.mkdir()
            desktop = "[Desktop Entry]\nType=Application\nName=Files\nExec=dolphin\n"
            (system / "org.kde.dolphin.desktop").write_text(desktop)
            with patch.object(self.q, "app_dirs", return_value=(local, system)), patch.object(self.q, "launch") as launch:
                self.assertEqual(self.q.everyday_search("Finder")[0]["id"], "files")
                for override in ("Hidden=true", "NoDisplay=true", "Type=Link", "TryExec=nonexistent-fixture-app"):
                    (local / "org.kde.dolphin.desktop").write_text("[Desktop Entry]\n" + override + "\nType=Application\nExec=dolphin\n")
                    self.assertEqual(self.q.everyday_search("Finder"), [])
                    self.assertFalse(self.q.open_search_result("files"))
                (local / "org.kde.dolphin.desktop").unlink()
                (system / "org.kde.dolphin.desktop").unlink()
                self.assertEqual(self.q.everyday_search("Finder"), [])
                launch.assert_not_called()

    def test_app_result_launches_its_known_entry_and_reports_failure(self):
        with patch.object(self.q, "entry_by_id", return_value={"Type": "Application", "Exec": "fixture"}), \
                patch.object(self.q, "launch", return_value=True) as launch, patch.object(self.q, "open_settings") as settings:
            self.assertTrue(self.q.open_search_result("files"))
            launch.assert_called_once_with("org.kde.dolphin.desktop")
            settings.assert_not_called()
            launch.return_value = False
            self.assertFalse(self.q.open_search_result("files"))

    def test_unavailable_windows_files_never_get_a_fake_open_path(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(self.q, "FILES", Path(temporary)), \
                patch.object(self.q.os, "access", return_value=True):
            for state in ("", "bitlocker", "asleep", "unclean", "failed"):
                with patch.object(self.q, "shared_state", return_value={"state": state}):
                    result = self.q.shared_files_status()
                    self.assertFalse(result["available"])
                    self.assertEqual(result["path"], "")
            with patch.object(self.q, "shared_state", return_value={"state": "open"}):
                self.assertEqual(self.q.shared_files_status()["path"], temporary)
                with patch.object(self.q.os, "access", return_value=False):
                    self.assertFalse(self.q.shared_files_status()["available"])


try:
    from PySide6.QtCore import QAbstractListModel, QModelIndex, Property, QObject, QSettings, QStandardPaths, QTimer, QUrl, Qt, Signal, Slot
    from PySide6.QtGui import QAccessible, QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtTest import QTest
    QT = True
except ImportError:
    QT = False


if QT:
    class SearchHelper(QObject):
        done = Signal(int, str, int, str)
        wanted = Signal(str)
        def __init__(self):
            super().__init__()
            self.ticket = 0; self.q = quick_helper(); self.actions = []; self.delays = {}; self.fail = False

        @Slot("QVariantList", result=int)
        def run(self, command):
            self.ticket += 1; ticket = self.ticket
            verb = command[1]; delay = 5; code = 0
            if verb == "search":
                query = bytes.fromhex(command[2]).decode()
                result = {"results": self.q.everyday_search(query)}
                delay = self.delays.get(query, 30)
                if self.fail: result = {}; code = 1
            elif verb == "output-order" and hasattr(self, "order"):
                if command[2] == "save":
                    values = json.loads(bytes.fromhex(command[3]))
                    assert values["revision"] == self.order["revision"]
                    self.order.update(enabled=values["enabled"], devices=values["devices"], revision="second")
                result = self.order
            elif verb == "defaults" and hasattr(self, "choices"):
                result = self.choices
            elif verb == "default":
                self.actions.append(command)
                result = {"ok": not self.fail}
                delay = 100
            elif verb == "kde":
                self.actions.append(list(command)); result = {"ok": True}
            elif verb == "search-open":
                self.actions.append(command[2]); result = {"ok": not self.fail}
                code = 1 if self.fail else 0
            else:
                result = {"access": {"scale": 125, "cursor": 24, "reduced": False},
                    "display-sizes": [{"name": "eDP-1", "scale": 125, "width": 1920, "height": 1080, "highDensity": False}],
                    "status": {"volume": 50, "mic": 80}, "outputs": [{"name": "Speakers", "id": "1", "default": True}],
                    "shared-files": {"state": "asleep", "available": False, "path": ""},
                    "apps-sound": [], "bt-list": [], "wifi-list": [], "defaults": []}.get(verb, {})
            output = json.dumps(result)
            QTimer.singleShot(delay, lambda: self.done.emit(ticket, output, code, ""))
            return ticket


@unittest.skipUnless(QT, "Qt/Kirigami runtime")
class SettingsSearchUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.identity = (cls.app.organizationName(), cls.app.organizationDomain(), cls.app.applicationName())
        cls.config = tempfile.TemporaryDirectory()
        cls.app.setOrganizationName("monet-search-tests"); cls.app.setOrganizationDomain("tests.invalid")
        cls.app.setApplicationName("settings")
        QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, cls.config.name)
        loader = importlib.machinery.SourceFileLoader("search_games", str(ROOT / "linux/libexec/monet-games"))
        cls.games = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cls.games)

    @classmethod
    def tearDownClass(cls):
        QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, QStandardPaths.writableLocation(QStandardPaths.GenericConfigLocation))
        cls.app.setOrganizationName(cls.identity[0]); cls.app.setOrganizationDomain(cls.identity[1]); cls.app.setApplicationName(cls.identity[2])
        cls.config.cleanup()

    def setUp(self):
        self.engine = QQmlApplicationEngine(); self.helper = SearchHelper(); self.words = self.games.Words()
        self.errors = []
        self.engine.warnings.connect(lambda values: self.errors.extend(v.toString() for v in values))
        context = self.engine.rootContext(); context.setContextObject(self.words)
        for name, value in {"helper": self.helper, "firstPage": "light", "blurBehind": False,
            "pictures": (ROOT / "linux/share/monet/settings").as_uri() + "/",
            "brush": (ROOT / "linux/share/monet/textures/brush.png").as_uri()}.items():
            context.setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "linux/share/monet/settings-app/MonetSettings.qml")))
        self.assertTrue(self.engine.rootObjects(), self.errors)
        self.window = self.engine.rootObjects()[0]; QTest.qWait(80)
        select_settings_page(self.window, self.window.property("page"))
        self.search = self.item("settingsSearch")

    def tearDown(self):
        self.window.close(); self.engine.deleteLater(); QTest.qWait(5)
        self.assertEqual(self.errors, [])

    def item(self, name):
        todo = [self.window.contentItem()]
        while todo:
            current = todo.pop()
            if current.objectName() == name: return current
            todo.extend(current.childItems())
        self.fail(name + " missing")

    def type_query(self, text):
        self.search.setProperty("text", text)
        self.search.forceActiveFocus()

    def activate_result(self, target):
        QTest.keyClick(self.window, Qt.Key_Return)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            focused = self.window.activeFocusItem()
            if focused and focused.objectName() == target:
                return focused
            QTest.qWait(10)
        self.fail(f"Settings search result {target} did not receive keyboard focus")

    def test_default_is_confirmed_only_when_the_desktop_reports_the_new_choice(self):
        apps = [dict(id=name + ".desktop", name=name, icon="x-office-presentation", formats=["PPTX"])
                for name in ("First", "Second")]
        self.helper.choices = [dict(id="slides", apps=apps, current=apps[0]["id"], store="")]
        select_settings_page(self.window, "apps")
        QTest.qWait(50)
        def choose():
            return self.window.setDefault("slides", self.engine.toScriptValue(apps[1]))
        choose()
        choose()
        self.assertEqual(self.window.property("savingDefault"), "slides")
        self.assertEqual(self.item("search-slides").property("current")["id"], "First.desktop")
        QTest.qWait(200)
        self.assertEqual(len(self.helper.actions), 1)
        self.assertEqual(self.window.property("failedDefault"), "slides")
        self.assertEqual(self.item("search-slides").property("current")["id"], "First.desktop")
        choose()
        self.helper.choices[0]["current"] = "Second.desktop"
        QTest.qWait(200)
        self.assertEqual(self.window.property("savingDefault"), "")
        self.assertEqual(self.window.property("failedDefault"), "")
        self.assertEqual(self.item("search-slides").property("current")["id"], "Second.desktop")

    def test_output_order_editor_keeps_disconnected_devices_and_accepts_single_clicks(self):
        from PySide6.QtCore import QPointF
        def device(name):
            return {"name": name, "key": name.encode().hex(), "port": ""}
        speakers, headset = device("Speakers"), device("USB Headset")
        self.helper.order = dict(ok=True, devices=[], enabled=False, connected=[speakers, headset], revision="first")
        select_settings_page(self.window, "sound")
        card = self.item("search-output-order")
        def button(name):
            queue = [card]
            while queue:
                item = queue.pop()
                if item.isVisible() and item.isEnabled() and item.activeFocusOnTab():
                    iface = QAccessible.queryAccessibleInterface(item)
                    if iface and iface.text(QAccessible.Text.Name) == name:
                        return item
                queue.extend(item.childItems())
            self.fail("Missing output-order button: " + name)
        def click(name):
            item = button(name)
            parent = item.parentItem()
            while parent and parent.metaObject().indexOfProperty("contentY") < 0:
                parent = parent.parentItem()
            self.assertIsNotNone(parent)
            center = QPointF(item.width()/2, item.height()/2)
            y = item.mapToItem(parent, center).y() + parent.property("contentY")
            parent.setProperty("contentY", max(0, min(y-parent.height()/2, parent.property("contentHeight")-parent.height())))
            QTest.qWait(30)
            pos = item.mapToScene(center).toPoint()
            self.assertTrue(self.window.geometry().size().width() > pos.x() >= 0)
            self.assertTrue(self.window.height() > pos.y() >= 0)
            QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
            QTest.qWait(80)
        click("Manage preferred sound outputs")
        self.window.setWidth(760)
        QTest.qWait(60)
        title = "Lower speakers when headphones disconnect"
        row = button(title)
        text_box = next(item for item in row.childItems() if item.objectName() == "settingRowText")
        rendered = next(label for label in text_box.childItems() if label.property("text") == title)
        self.assertFalse(rendered.property("truncated"))
        self.assertGreater(rendered.height(), 0)
        click("Add Speakers to the order")
        click("Add USB Headset to the order")
        click("Move USB Headset up")
        click("Apply")
        self.assertEqual(self.helper.order["devices"], [headset, speakers])
        self.assertTrue(self.helper.order["enabled"])
        self.helper.order["connected"] = [speakers]
        click("Manage preferred sound outputs")
        click("Remove USB Headset from the order")
        click("Cancel")
        self.assertEqual(self.helper.order["devices"], [headset, speakers])
        self.assertFalse(card.property("editing"))

    def test_enter_before_results_arrive_opens_and_focuses_the_correct_control(self):
        self.type_query("make text bigger")
        self.activate_result("search-size")
        self.assertEqual(self.window.property("page"), "accessibility")

    def test_exclude_folders_reaches_the_file_search_picker(self):
        self.type_query("exclude folders")
        self.activate_result("search-search-locations")
        self.assertEqual(self.window.property("page"), "privacy")
        button = self.item("fileSearchSettings")
        button.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        QTest.qWait(20)
        self.assertEqual(self.helper.actions, [["helper", "kde", "filesearch"]])

    def test_old_search_response_cannot_replace_a_newer_query(self):
        self.helper.delays = {"birthday": 450, "headphones": 20}
        self.type_query("birthday"); QTest.qWait(180)
        self.type_query("headphones"); QTest.qWait(600)
        self.assertEqual(self.window.property("searchResults").toVariant()[0]["id"], "headphones")
        QTest.keyClick(self.window, Qt.Key_Down)
        self.assertTrue(self.item("searchResult-headphones").hasActiveFocus())
        self.activate_result("search-output")
        self.assertEqual(self.window.property("page"), "sound")

    def test_calendar_opens_without_saving_or_changing_any_notes(self):
        self.type_query("birthday")
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(100)
        self.assertEqual(self.helper.actions, ["calendar"])
        self.assertEqual(self.window.property("page"), "light")

    def test_windows_files_shows_unavailable_state_and_the_access_control(self):
        self.type_query("Windows files")
        row = self.activate_result("search-shared-files")
        self.assertEqual(self.window.property("page"), "storage")
        self.assertIn("Shut down Windows completely", row.property("detail"))

    def test_size_controls_do_not_squeeze_or_overlap_text_in_a_narrow_window(self):
        self.window.setWidth(760)
        self.type_query("make text bigger")
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(250)
        row = self.item("screenSizeRow-eDP-1")
        help_text = self.item("displaySizeHelp")
        self.assertGreater(help_text.property("lineCount"), 1)
        self.assertLessEqual(help_text.width(), row.width())
        parts = {child.objectName(): child for child in row.childItems()}
        label, controls = parts["settingRowText"], parts["settingRowControls"]
        self.assertGreater(label.width(), 250)
        self.assertGreaterEqual(controls.y(), label.y() + label.height())
        self.assertGreaterEqual(controls.x(), 0)
        self.assertLessEqual(controls.x() + controls.width(), row.width())
        self.assertLessEqual(controls.y() + controls.height(), row.height() - 10)
        # Growing and shrinking the window must clear the previous alignment.
        for width in (1100, 760, 1100):
            self.window.setWidth(width); QTest.qWait(50)
            self.assertGreaterEqual(label.y(), 10)
            self.assertGreaterEqual(controls.y(), 10)
            self.assertLessEqual(label.y() + label.height(), row.height() - 10)
            self.assertLessEqual(controls.y() + controls.height(), row.height() - 10)

    def test_short_controls_remain_centered_and_inside_the_row(self):
        self.window.setWidth(760)
        self.type_query("Windows files")
        row = self.activate_result("search-shared-files")
        self.assertFalse(row.property("stacked"))
        parts = {child.objectName(): child for child in row.childItems()}
        for name in ("settingRowText", "settingRowControls"):
            child = parts[name]
            self.assertAlmostEqual(child.y() + child.height()/2, row.height()/2, delta=1)

    def test_volume_mixer_search_opens_the_sound_controls(self):
        self.type_query("volume mixer")
        self.activate_result("search-mixer")
        self.assertEqual(self.window.property("page"), "sound")

    def test_absent_audio_hardware_still_has_a_visible_search_destination(self):
        self.type_query("headphones")
        self.activate_result("search-output")
        self.window.setProperty("outputs", [])
        self.window.setProperty("info", {})
        QTest.qWait(50)
        for name in ("search-output", "search-microphone"):
            row = self.item(name)
            deadline = time.monotonic() + 3
            while row.height() <= 30 and time.monotonic() < deadline:
                QTest.qWait(10)
            self.assertTrue(row.isVisible(), name)
            self.assertGreater(row.height(), 30, name)

    def test_failed_search_can_be_retried_and_escape_clears_results(self):
        self.helper.fail = True
        self.type_query("headphones")
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(80)
        self.assertTrue(self.window.property("searchProblem"))
        self.helper.fail = False
        # Enter retries the same query after failure.
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(180)
        self.assertFalse(self.window.property("searchProblem"))
        self.assertEqual(self.window.property("page"), "sound")
        self.type_query("headphone")
        # The debounce and the reply run on different event-loop turns.
        # Wait for this query's reply, including on a busy software renderer.
        deadline = time.monotonic() + 2
        while self.window.property("searchBusy") and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertEqual(self.window.property("searchReady"), "headphone")
        self.assertTrue(self.window.property("searchResults").toVariant())
        self.assertTrue(self.search.hasActiveFocus(), self.window.activeFocusItem().objectName())
        QTest.keyClick(self.window, Qt.Key_Escape); QTest.qWait(180)
        self.assertEqual(self.search.property("text"), "")
        self.assertEqual(self.window.property("searchResults").toVariant(), [])

    def test_app_result_uses_launcher_and_failed_launch_stays_visible(self):
        with patch.object(self.helper.q, "entry_by_id", return_value={"Type": "Application", "Exec": "fixture"}):
            self.type_query("Finder")
            QTest.qWait(250)
            previous = self.window.property("page")
            self.helper.fail = True
            QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(100)
            self.assertEqual(self.helper.actions, ["files"])
            self.assertEqual(self.window.property("page"), previous)
            self.assertTrue(self.window.property("searchProblem"))
            self.helper.fail = False
            QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(100)
            self.assertEqual(self.helper.actions, ["files", "files"])
            self.assertFalse(self.window.property("searchProblem"))


@unittest.skipUnless(QT, "Qt/Plasma runtime")
class MenuSearchUI(unittest.TestCase):
    """The real menu representation, with inert app models and a controllable helper.

    Search/list keyboard handlers and layout are loaded unchanged. Only external
    services are replaced, so testing Enter can never launch a real application.
    """
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        directory = ROOT / "linux/share/plasma/plasmoids/org.monet.menu/contents/ui"
        source = (directory / "main.qml").read_text()
        imports = source[source.index("import QtQuick"):source.index("PlasmoidItem {")]
        representation = source.split("    fullRepresentation: ", 1)[1].rsplit("\n}", 1)[0]
        # Keep window/application metadata inert while exercising the real
        # priority code and source-row activation.
        representation = re.sub(r'readonly property TaskManager.TasksModel runningTasks: TaskManager.TasksModel \{.*?\n        }', '''readonly property var runningTasks: QtObject {
            property int count: 3
            property var reads: ({titles: 0, apps: 0})
            property string chatTitle: "ChatGPT"
            signal dataChanged()
            onChatTitleChanged: dataChanged()
            function index(row, column) { return row }
            function data(row, role) {
                if (role === Qt.DisplayRole) ++reads.titles
                else ++reads.apps
                const titles = ["chatgpt — Files", "chatgpt.x86_64.rpm — Archives", chatTitle, "ChatGPT"]
                const apps = ["Files", "Archives", "ChatGPT", "Browser"]
                if (row >= titles.length) return role === Qt.DisplayRole ? "Document " + row : "Editor"
                return role === Qt.DisplayRole ? titles[row] : apps[row]
            }
        }''', representation, flags=re.S)
        functions = source[source.index("    property var everydayResults:"):source.index("    readonly property Kicker.RootModel apps:")]
        receiver = re.search(r"onNewData: (\(source, data\) => \{.*?\n        })", source, re.S).group(1)
        # All apps is the real menu's model without the games launchers add, launched by source row.
        without_games = re.search(r"(    property var launcherGames: .*?\n    function launchFromAllApps\(row\) \{.*?\n    })",
                                  source, re.S).group(1)
        # Exercise the shared controller without connecting to Plasma or
        # sending requests to an actual app. Keep the helper-only case too.
        controller = (ROOT / 'linux/share/monet/widgets/LaunchController.qml').read_text()
        controller = controller[controller.index("Item {"):controller.index("    Component.onCompleted:")]
        controller = controller.replace("id: controller", "id: appLauncher") + "}"
        qml = imports + '''
import QtQuick.Window
Window {
    id: window; width: 560; height: 420; visible: true
    Item {
        id: root; anchors.fill: parent
        property real speed: 0
        property rect usableScreen: Qt.rect(0, 0, Screen.width, Screen.height)
        property string firstName: "Test"
        property bool expanded: true
        property string launched: ""
        property string requestedMenu: ""
        property var sent: []
        property var cancelled: []
        property var suppliedResults: null
        property var appendResult: function(row) { nativeResults.append(row) }
        property var updateResult: function(row, key, value) { nativeResults.setProperty(row, key, value) }
        function i18n(text, a, b) {
            if (typeof fixtureWords === "undefined") return text;
            if (arguments.length > 2) return fixtureWords.i18n(text, a, b);
            if (arguments.length > 1) return fixtureWords.i18n(text, a);
            return fixtureWords.i18n(text);
        }
        function i18nc(context, text) { return typeof fixtureWords === "undefined" ? text : fixtureWords.i18nc(context, text) }
        function i18nd(domain, text, argument) { return text.replace("%1", argument) }
        function launch(model, index) { launched = "native-" + index }
        property string startingApp: ""
        function isStarting(id) { return startingApp !== "" && startingApp === id }
        property bool nativeLauncher: false
        property bool acceptApp: true
        property var nativeRequests: []
        onNativeLauncherChanged: appLauncher.backend = nativeLauncher ? launcherStub : null
        QtObject {
            id: launcherStub
            property var states: ({})
            function canOpenNewWindow(id) { return false }
            function key(id) { return id.endsWith(".desktop") ? id : "" }
            function open(id, source, newWindow) {
                root.nativeRequests = root.nativeRequests.concat([[id, source === root, newWindow]])
                return root.acceptApp
            }
        }
        CONTROLLER
        function showAppMenu(item, id) { requestedMenu = id }
        property var everyApp: empty
        WITHOUT_GAMES
        property var recent: empty
        property var apps: QtObject {
            property var favoritesModel: empty
            function refresh() {}
        }
        property var finder: QtObject {
            objectName: "testFinder"
            property string query: ""
            property int count: 1
            property bool querying: false
            signal queryFinished()
            function modelForRow(row) { return root.suppliedResults || nativeResults }
        }
        ListModel { id: empty }
        ListModel { id: nativeResults
            objectName: "testNativeResults"
            Component.onCompleted: {
                for (let i = 0; i < 20; i++) append({display: "Native result " + i, description: "Folder", decoration: "folder", favoriteId: "", url: "file:///Downloads/native-" + i})
            }
        }
        QtObject { id: user; property string fullName: "Test"; property string loginName: "test"; property string faceIconUrl: "" }
        QtObject { id: sessions; property bool canLock: false }
        QtObject {
            id: helper
            function connectSource(source) { root.sent = root.sent.concat([source]) }
            function disconnectSource(source) { root.cancelled = root.cancelled.concat([source]) }
        }
        function disconnectSource(source) {}
        property var complete: RECEIVER
        FUNCTIONS
        REPRESENTATION
    }
}
'''.replace("RECEIVER", receiver).replace("FUNCTIONS", functions).replace("WITHOUT_GAMES", without_games).replace("REPRESENTATION", representation)
        qml = qml.replace("CONTROLLER", controller)
        if getattr(self, "native_runner", False):
            qml = re.sub(r'property var finder: QtObject \{.*?\n        }',
                         'property var finder: Kicker.RunnerModel { mergeResults: true }', qml, count=1, flags=re.S)
        # Give the real representation the same available area as the shell.
        qml = qml.replace("id: page", 'id: page; objectName: "testPage"; anchors.fill: parent')
        qml = qml.replace("id: root;", 'id: root; objectName: "testRoot";')
        qml = qml.replace("id: results", 'id: results; objectName: "testResults"')
        qml = qml.replace("id: priorityDelay", 'id: priorityDelay; objectName: "testPriorityDelay"')
        self.engine = QQmlApplicationEngine(); self.errors = []
        if hasattr(self, "words"): self.engine.rootContext().setContextProperty("fixtureWords", self.words)
        self.engine.warnings.connect(lambda values: self.errors.extend(v.toString() for v in values))
        # loadData holds Python's GIL while the QML loader thread initializes
        # Kirigami on some PySide builds. Loading a saved fixture avoids that.
        self.fixture = tempfile.TemporaryDirectory()
        path = Path(self.fixture.name) / "SearchTest.qml"
        path.write_text('import "' + directory.as_uri() + '"\nimport "' +
                        (ROOT / 'linux/share/monet/widgets').as_uri() + '"\n' + qml)
        self.engine.load(QUrl.fromLocalFile(str(path)))
        self.assertTrue(self.engine.rootObjects(), self.errors)
        self.window = self.engine.rootObjects()[0]; QTest.qWait(100)
        self.root = self.item("testRoot"); self.search = self.item("menuSearch")
        self.page = self.item("testPage"); self.results = self.item("testResults")
        self.native = self.root.findChild(QObject, "testNativeResults")
        self.finder = self.root.findChild(QObject, "testFinder")

    def tearDown(self):
        self.window.close(); self.engine.deleteLater(); QTest.qWait(5)
        self.fixture.cleanup()
        self.assertEqual(self.errors, [])

    item = SettingsSearchUI.item

    def deliver(self, source, results=None, code=0, more=False):
        payload = {"stdout": json.dumps({"results": results or [], "more": more}), "exit code": code}
        result = self.root.property("complete").call([self.engine.toScriptValue(source), self.engine.toScriptValue(payload)])
        self.assertFalse(result.isError(), result.toString())
        QTest.qWait(30)

    def query(self, text="headphones"):
        self.search.setProperty("text", text); self.search.forceActiveFocus()
        # The debounce runs on the Qt event loop. A fixed wait can expire
        # before its first frame on a busy image builder, returning an empty
        # request and discarding the synthetic response as stale.
        for _ in range(200):
            source = self.root.property("everydaySource")
            if source and self.root.property("everydayQuery") == text:
                return source
            QTest.qWait(10)
        self.fail("Search request did not start for " + text)

    def test_downloaded_exe_without_index_entry_opens_through_the_file_handler(self):
        source = self.query("chatgpt")
        self.assertIn(" menu-search ", source)
        token = "/tmp/Downloads/ChatGPT Setup.exe".encode().hex()
        entry = dict(id="download-" + token, name="ChatGPT Setup.exe", detail="Windows installer · Downloads", icon="application-x-executable")
        self.deliver(source, [entry])
        row = self.item("menuSearchResult-" + entry['id'])
        row.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(30)
        self.assertTrue(self.root.property("openingResult").endswith(" download-open " + token))

    def wait_for_deep(self):
        for _ in range(150):
            source = self.root.property("deepSource")
            if source:
                return source
            QTest.qWait(10)
        self.fail("Deferred download search did not start")

    def test_deep_results_append_without_duplicates_or_moving_the_first_choice(self):
        quick = self.query("installer")
        self.assertIn(" menu-search quick ", quick)
        row = dict(id="download-01", name="Installer", detail="Downloads", icon="package")
        second = dict(row, id="download-02", name="Other Installer")
        self.deliver(quick, [row], more=True)
        self.assertFalse(self.root.property("everydayPending"))
        deep = self.wait_for_deep()
        self.assertEqual(deep, "nice -n 15 " + quick.replace(" menu-search quick ", " menu-search "))
        self.deliver(deep, [second, row])
        self.assertEqual(self.root.property("everydayResults").toVariant(), [row, second])
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.root.property("openingResult").endswith(" download-open 01"))

    def test_background_scan_does_not_hold_up_a_new_query_or_route_enter_to_the_old_one(self):
        self.deliver(self.query("oldquery"), [], more=True)
        deep = self.wait_for_deep()
        current = self.query("headphones")
        self.assertEqual(self.root.property("cancelled").toVariant(), [deep])
        suggestions = quick_helper().everyday_search("headphones")
        self.deliver(current, suggestions, more=True)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.root.property("openingResult").endswith("search-open headphones"))
        self.deliver(deep, [dict(id="download-01", name="old", detail="", icon="package")])
        self.assertEqual(self.root.property("everydayResults").toVariant(), suggestions)

    def test_change_and_close_cancel_inflight_scans_even_without_a_reply(self):
        self.deliver(self.query("missing"), [], more=True)
        first = self.wait_for_deep()
        self.deliver(self.query("tools"), [], more=True)
        second = self.wait_for_deep()
        self.assertNotEqual(first, second)
        self.deliver(first, [dict(id="download-01", name="stale")])
        self.assertEqual(self.root.property("deepSource"), second)
        self.root.setProperty("expanded", False)
        self.assertEqual(self.root.property("cancelled").toVariant(), [first, second])
        self.assertEqual(self.root.property("deepSource"), "")
        self.assertFalse(self.root.property("everydayPending"))
        self.deliver(second, [dict(id="download-02", name="stale")])
        self.assertEqual(self.root.property("everydayResults").toVariant(), [])

    def test_empty_first_pass_waits_for_nested_installer_before_opening_a_folder(self):
        self.deliver(self.query("nested"), [], more=True)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.root.property("deepSource"))
        self.assertEqual(self.root.property("launched"), "")
        self.deliver(self.wait_for_deep(), [dict(id="download-01", name="nested", detail="", icon="package")])
        self.assertTrue(self.root.property("openingResult").endswith(" download-open 01"))

    def test_installed_app_fallback_opens_before_native_runner_finds_it(self):
        quick = quick_helper()
        desktop = "chatgpt.desktop"
        with patch.object(quick, "menu_entries", return_value=[(desktop, {"Type": "Application", "Name": "ChatGPT"})]):
            matches = quick.installed_app_matches("chat gpt")
        token = desktop.encode().hex()
        self.assertEqual([item["id"] for item in matches], ["app-" + token])
        self.deliver(self.query("chatgpt"), matches)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.root.property("openingResult").endswith(" menu-app-open " + token))
        self.assertEqual(self.root.property("launched"), "")

    def test_installed_search_uses_local_launcher_once_and_preserves_utf8(self):
        self.root.setProperty("nativeLauncher", True)
        desktop = "org.example.Résumé.desktop"
        row = dict(id="app-" + desktop.encode().hex(), name="Résumé", detail="", icon="application")
        self.deliver(self.query("resume"), [row])
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.root.property("nativeRequests").toVariant(), [[desktop, True, False]])
        self.assertFalse(self.root.property("expanded"))
        self.assertFalse(self.root.property("openingResult"))

    def test_builtin_app_shortcuts_match_the_current_catalog_and_launch_once(self):
        helper = quick_helper()
        with patch.object(helper, "entry_by_id", return_value={"Type": "Application", "Exec": "fixture"}):
            apps = [row for row in helper.search_catalog() if row["target"].endswith(".desktop")]
        self.assertIn("system-monitor", {row["id"] for row in apps})
        self.root.setProperty("nativeLauncher", True)
        expected = []
        for row in apps:
            with self.subTest(row=row["id"]):
                self.root.setProperty("expanded", True)
                self.root.launchEveryday(row)
                expected.append([row["target"], True, False])
                self.assertEqual(self.root.property("nativeRequests").toVariant(), expected)
                self.assertFalse(self.root.property("expanded"))
                self.assertFalse(self.root.property("openingResult"))

    def test_alias_rejection_does_not_send_another_request(self):
        self.root.setProperty("nativeLauncher", True)
        self.root.setProperty("acceptApp", False)
        self.root.launchEveryday(dict(id="files", target="org.kde.dolphin.desktop"))
        self.assertEqual(self.root.property("nativeRequests").toVariant(), [["org.kde.dolphin.desktop", True, False]])
        self.assertTrue(self.root.property("expanded"))
        self.assertTrue(self.root.property("everydayError"))
        self.assertFalse(self.root.property("openingResult"))

    def test_only_matching_shortcut_pairs_can_skip_search_open(self):
        self.root.launchEveryday(dict(id="files", target="org.kde.dolphin.desktop"))
        self.assertTrue(self.root.property("openingResult").endswith(" search-open files"))
        self.root.setProperty("nativeLauncher", True)
        for ident, target in [("store", "org.kde.ark.desktop"), ("store", "file:///tmp/untrusted.desktop"),
                              ("headphones", "org.kde.dolphin.desktop"), ("files", None),
                              ("download-01", "monet-store.desktop")]:
            self.root.setProperty("openingResult", "")
            self.root.launchEveryday(dict(id=ident, target=target))
            self.assertFalse(self.root.property("nativeRequests").toVariant())
            command = "download-open 01" if ident == "download-01" else "search-open " + ident
            self.assertTrue(self.root.property("openingResult").endswith(" " + command))

    def test_rejected_application_stays_open_without_fallback_and_allows_retry(self):
        self.root.setProperty("nativeLauncher", True)
        self.root.setProperty("acceptApp", False)
        desktop = "example.desktop"
        row = dict(id="app-" + desktop.encode().hex(), name="Example", detail="", icon="application")
        self.deliver(self.query("example"), [row])
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.root.property("expanded"))
        self.assertTrue(self.root.property("everydayError"))
        self.assertFalse(self.root.property("openingResult"))
        self.assertEqual(self.root.property("nativeRequests").toVariant(), [[desktop, True, False]])
        self.root.setProperty("acceptApp", True)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(len(self.root.property("nativeRequests").toVariant()), 2)
        self.assertFalse(self.root.property("expanded"))

    def test_apps_button_uses_native_launcher_without_starting_search_helper(self):
        self.root.setProperty("nativeLauncher", True)
        self.page.setProperty("everything", True)
        self.item("menuAppLibrary").go()
        self.assertEqual(self.root.property("nativeRequests").toVariant(), [["monet-apps.desktop", True, False]])
        self.assertFalse(self.root.property("expanded"))
        self.assertFalse(any(" launch " in cmd for cmd in self.root.property("sent").toVariant()))

    def test_apps_button_still_opens_the_library_without_the_native_module(self):
        self.page.setProperty("everything", True)
        self.item("menuAppLibrary").go()
        command = " launch " + b"monet-apps.desktop".hex()
        self.assertEqual(sum(cmd.endswith(command) for cmd in self.root.property("sent").toVariant()), 1)
        self.assertFalse(self.root.property("expanded"))

    def test_malformed_app_tokens_cannot_launch_paths_or_urls(self):
        self.root.setProperty("nativeLauncher", True)
        invalid = ["", "aa-", "ff", "aa" * 256, "1"]
        invalid += [name.encode().hex() for name in (
            "file:///tmp/test.desktop", "../test.desktop", "applications:test.desktop",
            "a\\test.desktop", "test\x00.desktop", "test", "two words.desktop")]
        for token in invalid:
            self.root.setProperty("everydayError", "")
            self.root.launchEveryday({"id": "app-" + token})
            self.assertFalse(self.root.property("openingResult"), token)
            self.assertTrue(self.root.property("everydayError"), token)
        self.assertFalse(self.root.property("nativeRequests").toVariant())
        self.assertTrue(self.root.property("expanded"))
        self.root.launchEveryday({"id": "download-01"})
        self.assertTrue(self.root.property("openingResult").endswith(" download-open 01"))

    def test_enter_on_a_product_alias_does_not_wait_for_installers(self):
        quick = quick_helper()
        entry = dict(Type="Application", Name="Autodesk Fusion", Keywords="Fusion 360;CAD;")
        with patch.object(quick, "menu_entries", return_value=[("fusion.desktop", entry)]):
            matches = quick.installed_app_matches("Fusion 360")
        self.deliver(self.query("Fusion 360"), matches, more=True)
        self.assertFalse(self.root.property("everydayPending"))
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.root.property("openingResult").endswith(" menu-app-open " + b"fusion.desktop".hex()))
        self.assertEqual(self.root.property("deepSource"), "")

    def test_unpacked_application_is_the_first_result_ahead_of_documents(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder) / "chatgpt.x86_64/usr/lib/chatgpt/ChatGPT"
            app.parent.mkdir(parents=True)
            app.write_bytes(b"\x7fELFfixture")
            app.chmod(0o700)
            found = quick_helper().downloaded_apps("chatgpt", roots=[Path(folder)])
        self.assertEqual([row["name"] for row in found], ["ChatGPT"])
        source = self.query("chatgpt")
        self.deliver(source, found)
        row = self.item("menuSearchResult-" + found[0]["id"])
        y = row.mapToItem(self.results, 0, 0).y()
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(y + row.height(), self.results.height())
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.root.property("openingResult").endswith(" download-open " + found[0]["id"][9:]))
        self.assertEqual(self.root.property("launched"), "")

    def test_delayed_suggestions_are_visible_without_moving_keyboard_focus(self):
        for query in ("headphones", "birthday", "headphones"):
            source = self.query(query)
            suggestions = quick_helper().everyday_search(query)
            self.deliver(source, suggestions)
            row = self.item("menuSearchResult-" + suggestions[0]["id"])
            y = row.mapToItem(self.results, 0, 0).y()
            self.assertGreaterEqual(y, 0)
            self.assertLessEqual(y + row.height(), self.results.height())
            self.assertTrue(self.search.hasActiveFocus())

    def test_focus_returns_to_visible_suggestions_after_scrolling_native_results(self):
        source = self.query()
        suggestions = quick_helper().everyday_search("headphones")
        self.deliver(source, suggestions)
        self.assertEqual(suggestions[0]["id"], "headphones")
        self.assertIn("bluetooth", [s["id"] for s in suggestions])
        for suggestion in suggestions:
            QTest.keyClick(self.window, Qt.Key_Down)
            self.assertTrue(self.item("menuSearchResult-" + suggestion["id"]).hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Down)
        self.assertTrue(self.results.hasActiveFocus())
        for _ in range(12): QTest.keyClick(self.window, Qt.Key_Down)
        self.assertEqual(self.results.property("currentIndex"), 12,
                         (self.results.property("count"), self.window.activeFocusItem().objectName()))
        steps = []
        for _ in range(13):
            QTest.keyClick(self.window, Qt.Key_Up)
            steps.append((self.results.property("currentIndex"), self.window.activeFocusItem().objectName()))
        QTest.qWait(30)
        for suggestion in reversed(suggestions):
            row = self.item("menuSearchResult-" + suggestion["id"])
            self.assertTrue(row.hasActiveFocus(), steps)
            y = row.mapToItem(self.results, 0, 0).y()
            self.assertGreaterEqual(y, 0)
            self.assertLessEqual(y + row.height(), self.results.height())
            if suggestion is not suggestions[0]:
                QTest.keyClick(self.window, Qt.Key_Up)
                QTest.qWait(30)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.root.property("openingResult").endswith("search-open headphones"))

    def test_enter_waits_for_suggestions_and_stale_responses_cannot_launch(self):
        old = self.query("birthday")
        QTest.keyClick(self.window, Qt.Key_Return)
        new = self.query("headphones")
        self.assertEqual(self.root.property("cancelled").toVariant(), [old])
        self.deliver(old, quick_helper().everyday_search("birthday"))
        self.assertEqual(self.root.property("everydaySource"), new)
        self.assertFalse(self.page.property("launchWhenFound"))
        self.assertTrue(new.endswith("headphones".encode().hex()))
        self.assertEqual(self.root.property("everydayResults").toVariant(), [])
        self.assertEqual(self.root.property("openingResult"), "")
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.root.property("launched"), "")
        self.deliver(new, quick_helper().everyday_search("headphones"))
        self.assertTrue(self.root.property("openingResult").endswith("search-open headphones"))

    def test_failed_suggestions_do_not_launch_an_unrelated_native_result(self):
        source = self.query()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.deliver(source, code=1)
        self.assertTrue(self.root.property("everydayError"))
        self.assertEqual(self.root.property("launched"), "")
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(170)
        self.assertTrue(self.root.property("everydayPending"))
        self.deliver(self.root.property("everydaySource"), quick_helper().everyday_search("headphones"))
        self.assertTrue(self.root.property("openingResult").endswith("search-open headphones"))

    def test_retry_click_refreshes_without_opening_a_result(self):
        source = self.query()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.deliver(source, code=1)
        button = self.item("menuRetrySuggestions")
        self.assertTrue(button.isVisible())
        pos = button.mapToScene(button.boundingRect().center()).toPoint()
        self.assertTrue(self.window.contentItem().boundingRect().contains(pos))
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
        self.assertEqual(self.root.property("everydaySource"), source)
        self.assertEqual(self.root.property("sent").toVariant(), [source, source])
        self.assertTrue(self.search.hasActiveFocus())
        self.deliver(source, quick_helper().everyday_search("headphones"))
        self.assertFalse(button.isVisible())
        self.assertTrue(self.item("menuSearchResult-headphones").isVisible())
        self.assertEqual(self.root.property("openingResult"), "")
        self.assertEqual(self.root.property("launched"), "")

    def test_keypad_enter_submits_short_name_and_empty_pass_without_extra_waits(self):
        self.search.setProperty("text", "zen")
        self.search.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Enter)
        self.assertEqual(self.finder.property("query"), "zen")
        source = self.root.property("everydaySource")
        self.assertTrue(source.endswith(" quick " + b"zen".hex()))
        self.deliver(source, more=True)
        self.assertTrue(self.root.property("deepSource"))
        self.assertEqual(self.root.property("launched"), "")
        self.root.setProperty("expanded", False)
        self.assertFalse(self.page.property("launchWhenFound"))

    def test_stalled_query_can_be_retried_and_closing_detaches_the_retry(self):
        source = self.query()
        QTest.keyClick(self.window, Qt.Key_Return)
        deadline = self.root.findChild(QObject, "menuSearchTimeout")
        self.assertIsNotNone(deadline)
        deadline.setProperty("interval", 10)
        QTest.qWait(100)
        self.assertEqual(self.root.property("cancelled").toVariant(), [source])
        self.assertTrue(self.root.property("everydayError"))
        self.assertFalse(self.root.property("everydayPending"))
        self.assertFalse(self.page.property("launchWhenFound"))
        self.assertEqual(self.root.property("launched"), "")
        QTest.keyClick(self.window, Qt.Key_Return)
        retry = self.root.property("everydaySource")
        self.assertTrue(retry)
        self.root.setProperty("expanded", False)
        self.assertEqual(self.root.property("cancelled").toVariant(), [source, retry])
        self.assertFalse(deadline.property("running"))
        self.deliver(retry, quick_helper().everyday_search("headphones"))
        self.assertEqual(self.root.property("openingResult"), "")
        self.assertEqual(self.root.property("everydayResults").toVariant(), [])

    def test_old_application_cannot_be_activated_while_typing_a_different_name(self):
        self.query("chatgpt")
        self.add_app()
        row = self.item("menuApplicationResult-0")
        self.assertTrue(row.property("enabled"))
        self.search.setProperty("text", "zen")
        self.assertFalse(row.property("enabled"))
        QTest.keyClick(self.window, Qt.Key_Down)
        self.assertTrue(self.search.hasActiveFocus())
        self.assertEqual(self.root.property("launched"), "")

    def test_paste_cut_in_the_middle_of_an_emoji_still_runs_search(self):
        prefix = "a" * 255
        # TextField truncates the paste at 256 UTF-16 code units.
        self.search.setProperty("text", prefix + "🔎")
        self.search.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        source = self.root.property("everydaySource")
        self.assertTrue(source.endswith(" quick " + prefix.encode().hex()))

    def test_optional_scan_timeout_preserves_first_choice(self):
        rows = quick_helper().everyday_search("headphones")
        self.deliver(self.query(), rows, more=True)
        deep = self.wait_for_deep()
        deadline = self.root.findChild(QObject, "menuSearchTimeout")
        deadline.setProperty("interval", 10)
        QTest.qWait(100)
        self.assertEqual(self.root.property("cancelled").toVariant(), [deep])
        self.assertFalse(self.root.property("everydayError"))
        self.assertEqual(self.root.property("everydayResults").toVariant(), rows)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.root.property("openingResult").endswith("search-open headphones"))

    def test_suggestion_failure_does_not_cancel_pending_native_application(self):
        self.finder.setProperty("querying", True)
        self.search.setProperty("text", "chatgpt")
        self.search.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.deliver(self.root.property("everydaySource"), code=1)
        self.assertEqual(self.root.property("launched"), "")
        self.add_app()
        self.finder.setProperty("querying", False)
        self.finder.queryFinished.emit()
        QTest.qWait(30)
        self.assertEqual(self.root.property("launched"), "native-20")
        self.assertEqual(len(self.root.property("sent").toVariant()), 1)

    def add_app(self, name="ChatGPT", ident="applications:chatgpt.desktop"):
        # The folder deliberately ranks ahead of the application in KRunner.
        row = {"display": name, "description": "Application", "decoration": "system-run", "favoriteId": ident, "url": ""}
        self.root.property("appendResult").call([self.engine.toScriptValue(row)])
        QTest.qWait(20)

    def wait_for_native_query(self, query):
        for _ in range(100):
            if self.finder.property("query") == query:
                return
            QTest.qWait(10)
        self.fail("Native query did not start for " + query)

    def test_short_prefixes_are_coalesced_but_a_short_app_name_is_still_searched(self):
        queries = []
        self.finder.queryChanged.connect(lambda: queries.append(self.finder.property("query")))
        for text in ("z", "ze", "zen"):
            self.search.setProperty("text", text)
            QTest.qWait(135)
        self.assertEqual(queries, [])
        self.wait_for_native_query("zen")
        self.assertEqual(queries, ["zen"])

    def test_cold_application_metadata_promotes_without_a_running_window_change(self):
        tasks = self.page.property("runningTasks")
        if hasattr(tasks, "toQObject"): tasks = tasks.toQObject()
        tasks.setProperty("count", 0)
        self.query("zen")
        self.wait_for_native_query("zen")
        row = dict(display="Zen Browser", description="Web Browser", decoration="zen", favoriteId="", url="")
        self.root.property("appendResult").call([self.engine.toScriptValue(row)])
        QTest.qWait(20)
        self.root.property("updateResult").call([20,"favoriteId","applications:app.zen_browser.zen.desktop"])
        QTest.qWait(30)
        self.assertEqual(self.item("menuApplicationResult-0").property("name"), "Zen Browser")
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.root.property("launched"), "native-20")
        self.assertEqual(tasks.property("count"), 0)
        self.assertFalse(self.errors, self.errors)

    def test_ranking_never_resolves_file_urls_and_handles_metadata_bursts(self):
        class Metadata(QAbstractListModel):
            count = Property(int, lambda self: 3, constant=True)
            url_reads = 0
            def rowCount(self, parent=QModelIndex()): return 0 if parent.isValid() else 3
            def roleNames(self):
                return {0:b'display',1:b'decoration',257:b'description',258:b'favoriteId',259:b'url'}
            def data(self, index, role=Qt.DisplayRole):
                if not index.isValid(): return None
                row=index.row()
                if role == 259:
                    self.url_reads += 1
                    return 'file:///unavailable-drive/ChatGPT.exe'
                return {0:['chatgpt folder','ChatGPT','ChatGPT.exe'],
                        1:['folder','chatgpt','application-x-executable'],
                        257:['Downloads','Application','Downloads'],
                        258:['','applications:chatgpt.desktop','']}.get(role,['','',''])[row]
        model=Metadata(self.root)
        self.root.setProperty('suppliedResults',model)
        self.query('ch');self.wait_for_native_query('ch');QTest.qWait(50)
        self.assertEqual(self.item('menuApplicationResult-0').property('name'),'ChatGPT')
        self.assertEqual(self.item('menuApplicationResult-1').property('name'),'ChatGPT.exe')
        self.assertEqual(self.results.property('count'),1)
        for _ in range(100):model.dataChanged.emit(model.index(0,0),model.index(2,0),[257,258])
        QTest.qWait(50)
        self.assertEqual(model.url_reads,0)
        QTest.keyClick(self.window,Qt.Key_Return)
        self.assertEqual(self.root.property('launched'),'native-1')

    def test_fast_typing_coalesces_queries_and_enter_uses_the_latest_text(self):
        queries=[];self.finder.queryChanged.connect(lambda:queries.append(self.finder.property('query')))
        self.add_app()
        self.search.forceActiveFocus()
        for char in 'chatgpt':
            QTest.keyClick(self.window,Qt.Key(ord(char.upper())));QTest.qWait(15)
        self.assertEqual(queries, [])
        self.finder.setProperty("querying", True)
        QTest.keyClick(self.window,Qt.Key_Return)
        self.assertEqual(queries,['chatgpt'])
        self.assertTrue(self.root.property("everydaySource").endswith(" quick " + b"chatgpt".hex()))
        self.assertEqual(self.root.property('launched'),'')
        self.finder.setProperty("querying", False)
        self.finder.queryFinished.emit()
        QTest.qWait(200)
        self.assertEqual(queries,['chatgpt'])
        self.assertEqual(len(self.root.property("sent").toVariant()), 1)
        self.assertEqual(self.root.property('launched'),'native-20')

    def test_application_precedes_same_name_folder_and_launches_source_row(self):
        self.query("chatgpt")
        self.add_app()
        self.assertEqual(self.results.property("count"), 20)  # no duplicate app among files
        app = self.item("menuApplicationResult-0")
        self.assertEqual(app.property("name"), "ChatGPT")
        self.assertTrue(app.property("current"))
        self.assertGreaterEqual(app.mapToItem(self.results, 0, 0).y(), 0)
        # An app can open without waiting for the unrelated suggestions helper.
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.root.property("launched"), "native-20")
        self.assertEqual(self.root.property("openingResult"), "")

    def test_ready_application_skips_waiting_download_scan(self):
        source = self.query("chatgpt")
        self.add_app()
        self.deliver(source, more=True)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.root.property("launched"), "native-20")
        self.assertEqual(self.root.property("sent").toVariant(), [source])

    def test_down_can_reach_current_shortcuts_while_native_results_are_pending(self):
        self.finder.setProperty("querying", True)
        self.add_app()
        self.deliver(self.query(), quick_helper().everyday_search("headphones"))
        QTest.keyClick(self.window, Qt.Key_Down)
        self.assertTrue(self.item("menuSearchResult-headphones").hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.root.property("openingResult").endswith("search-open headphones"))
        self.assertEqual(self.root.property("launched"), "")

    def test_windows_apps_and_keyboard_cross_all_sections(self):
        source = self.query("chatgpt")
        self.add_app("ChatGPT.exe", "applications:wine-chatgpt.desktop")
        self.add_app("ChatGPT tools")
        self.deliver(source, quick_helper().everyday_search("headphones"))
        QTest.keyClick(self.window, Qt.Key_Down)
        self.assertTrue(self.item("menuApplicationResult-0").hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Down)
        self.assertTrue(self.item("menuApplicationResult-1").hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Down)
        self.assertTrue(self.item("menuSearchResult-headphones").hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Up)
        self.assertTrue(self.item("menuApplicationResult-1").hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.root.property("launched"), "native-21")

    def test_early_enter_waits_for_app_query_and_changed_query_cancels_launch(self):
        self.query("chatgpt")
        self.add_app()
        self.finder.setProperty("querying", True)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.root.property("launched"), "")
        self.search.setProperty("text", "different")
        QTest.qWait(180)
        self.finder.setProperty("querying", False)
        self.finder.queryFinished.emit()
        QTest.qWait(30)
        self.assertEqual(self.root.property("launched"), "")
        self.finder.setProperty("querying", True)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.finder.setProperty("querying", False)
        self.finder.queryFinished.emit()
        QTest.qWait(20)
        self.assertEqual(self.root.property("launched"), "native-20")

    def test_no_application_keeps_folder_launch_mapping(self):
        source = self.query("folder")
        self.deliver(source)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.root.property("launched"), "native-0")

    def test_running_and_portable_apps_precede_packages_and_folder_windows(self):
        self.query("chatgpt")
        rows = [
            dict(display="chatgpt.x86_64.rpm", description="~/Downloads", decoration="package-x-generic", url="file:///Downloads/chatgpt.x86_64.rpm"),
            dict(display="chatgpt — Files", description="Activate running window on Desktop 1", decoration="folder", url=""),
            dict(display="chatgpt.x86_64.rpm — Archives", description="Activate running window on Desktop 1", decoration="ark", url=""),
            dict(display="ChatGPT", description="Activate running window on Desktop 1", decoration="chatgpt", url=""),
            dict(display="ChatGPT.exe", description="~/Downloads", decoration="application-x-ms-dos-executable", url="file:///Downloads/ChatGPT.exe"),
            dict(display="ChatGPT.AppImage", description="~/Downloads", decoration="application-x-executable", url="file:///Downloads/ChatGPT.AppImage"),
            dict(display="ChatGPT.exe.zip", description="~/Downloads", decoration="application-zip", url="file:///Downloads/ChatGPT.exe.zip"),
        ]
        for row in rows:
            self.root.property("appendResult").call([self.engine.toScriptValue(dict(row, favoriteId=""))])
        QTest.qWait(30)
        self.assertEqual(self.item("menuApplicationResult-0").property("name"), "ChatGPT")
        self.assertEqual(self.item("menuApplicationResult-1").property("name"), "ChatGPT.exe")
        self.assertEqual(self.item("menuApplicationResult-2").property("name"), "ChatGPT.AppImage")
        self.assertEqual(self.results.property("count"), 24)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.root.property("launched"), "native-23")
        self.assertFalse(self.errors, self.errors)

    def test_window_changes_only_rerank_an_open_search(self):
        tasks = self.page.property("runningTasks")
        if hasattr(tasks, "toQObject"): tasks = tasks.toQObject()
        passes = []
        timer = self.page.findChild(QObject, "testPriorityDelay")
        timer.triggered.connect(lambda: passes.append(True))

        def idle_change(count):
            QTest.qWait(70)
            passes.clear()
            tasks.setProperty("count", count)
            self.root.property("updateResult").call([0, "description", f"Changed {count}"])
            QTest.qWait(70)
            self.assertEqual(passes, [])

        idle_change(0)  # Open menu, empty search.
        self.query("chatgpt")
        self.wait_for_native_query("chatgpt")
        row = dict(display="ChatGPT", description="Activate running window on Desktop 1",
                   decoration="chatgpt", favoriteId="", url="")
        self.root.property("appendResult").call([self.engine.toScriptValue(row)])
        QTest.qWait(50)
        self.assertEqual(self.results.property("count"), 21)
        self.root.setProperty("expanded", False)
        idle_change(3)  # The query text persists until the popup reopens.
        self.root.setProperty("expanded", True)
        self.query("chatgpt")
        self.wait_for_native_query("chatgpt")
        QTest.qWait(50)
        self.assertEqual(self.results.property("count"), 20)
        self.assertEqual(self.item("menuApplicationResult-0").property("name"), "ChatGPT")
        tasks.setProperty("count", 0)
        QTest.qWait(50)
        self.assertEqual(self.results.property("count"), 21)

    def test_only_window_candidates_require_task_updates(self):
        tasks = self.page.property("runningTasks")
        if hasattr(tasks, "toQObject"): tasks = tasks.toQObject()
        passes = []
        self.page.findChild(QObject, "testPriorityDelay").triggered.connect(lambda: passes.append(True))
        self.query("chatgpt")
        self.wait_for_native_query("chatgpt")
        row = dict(display="ChatGPT", description="File", decoration="chatgpt", favoriteId="", url="")
        self.root.property("appendResult").call([self.engine.toScriptValue(row)])
        QTest.qWait(70)
        passes.clear()
        tasks.setProperty("count", 0)
        QTest.qWait(70)
        self.assertEqual(passes, [])
        # A candidate can precede both the task and its app metadata.
        self.root.property("updateResult").call([20, "description", "Activate running window on Desktop 1"])
        QTest.qWait(70)
        self.assertEqual(self.results.property("count"), 21)
        tasks.setProperty("count", 3)
        QTest.qWait(70)
        self.assertEqual(self.results.property("count"), 20)
        self.root.property("updateResult").call([20, "description", "File"])
        QTest.qWait(70)
        self.assertEqual(self.results.property("count"), 21)
        passes.clear()
        tasks.setProperty("count", 1)
        QTest.qWait(70)
        self.assertEqual(passes, [])

    def test_window_titles_are_read_once_per_refresh_and_duplicate_titles_keep_the_app(self):
        tasks = self.page.property("runningTasks")
        if hasattr(tasks, "toQObject"): tasks = tasks.toQObject()
        self.deliver(self.query("chatgpt"))
        self.wait_for_native_query("chatgpt")
        before = tasks.property("reads").toVariant()
        for label in ["ChatGPT", "Document 9", "Document 5", "Missing"]:
            row = dict(display=label, description="Activate running window on Desktop 1",
                       decoration="app", favoriteId="", url="")
            self.root.property("appendResult").call([self.engine.toScriptValue(row)])
        self.assertLessEqual(tasks.property("reads").toVariant()["titles"] - before["titles"], 3)
        QTest.qWait(70)
        before = tasks.property("reads").toVariant()
        tasks.setProperty("count", 50)
        QTest.qWait(70)
        after = tasks.property("reads").toVariant()
        self.assertEqual(after["titles"] - before["titles"], 50)
        self.assertLessEqual(after["apps"] - before["apps"], 6)
        self.assertEqual(self.results.property("count"), 23)
        tasks.setProperty("count", 2)
        QTest.qWait(70)
        self.assertEqual(self.results.property("count"), 24)
        tasks.setProperty("count", 4)
        # Enter in the same event turn must wait for the new top result.
        QTest.keyClick(self.window, Qt.Key_Return)
        QTest.qWait(70)
        self.assertEqual(self.root.property("launched"), "native-20")

    def test_title_change_during_insertion_preserves_the_new_window_match(self):
        tasks = self.page.property("runningTasks")
        if hasattr(tasks, "toQObject"): tasks = tasks.toQObject()
        self.deliver(self.query("chatgpt"))
        self.wait_for_native_query("chatgpt")
        window = dict(display="ChatGPT", description="Activate running window on Desktop 1",
                      decoration="chatgpt", favoriteId="", url="")
        self.root.property("appendResult").call([self.engine.toScriptValue(window)])
        tasks.setProperty("chatTitle", "New chat")
        self.root.property("appendResult").call([self.engine.toScriptValue(dict(window, display="New chat"))])
        QTest.qWait(70)
        self.assertEqual(self.results.property("count"), 21)
        self.assertEqual(self.item("menuApplicationResult-0").property("name"), "New chat")
        tasks.setProperty("chatTitle", "ChatGPT")
        QTest.keyClick(self.window, Qt.Key_Return)
        QTest.qWait(70)
        self.assertEqual(self.root.property("launched"), "native-20")

    def test_enter_as_a_window_closes_uses_the_remaining_application(self):
        tasks = self.page.property("runningTasks")
        if hasattr(tasks, "toQObject"): tasks = tasks.toQObject()
        self.deliver(self.query("chatgpt"))
        self.wait_for_native_query("chatgpt")
        window = dict(display="ChatGPT", description="Activate running window on Desktop 1",
                      decoration="chatgpt", favoriteId="", url="")
        app = dict(window, display="ChatGPT installed", description="Application", favoriteId="applications:chatgpt.desktop")
        for row in (window, app):
            self.root.property("appendResult").call([self.engine.toScriptValue(row)])
        QTest.qWait(70)
        self.assertEqual(self.item("menuApplicationResult-0").property("name"), "ChatGPT")
        tasks.setProperty("count", 0)
        QTest.keyClick(self.window, Qt.Key_Return)
        QTest.qWait(70)
        self.assertEqual(self.root.property("launched"), "native-21")

    def test_late_running_application_metadata_updates_priority(self):
        tasks = self.page.property("runningTasks")
        if hasattr(tasks, "toQObject"): tasks = tasks.toQObject()
        tasks.setProperty("count", 0)
        self.query("chatgpt")
        row = dict(display="ChatGPT", description="Activate running window on Desktop 1", decoration="chatgpt", favoriteId="", url="")
        self.root.property("appendResult").call([self.engine.toScriptValue(row)])
        QTest.qWait(30); self.assertEqual(self.results.property("count"), 21)
        tasks.setProperty("count", 3)
        QTest.qWait(30); self.assertEqual(self.results.property("count"), 20)
        self.assertEqual(self.item("menuApplicationResult-0").property("name"), "ChatGPT")
        self.assertFalse(self.errors, self.errors)
