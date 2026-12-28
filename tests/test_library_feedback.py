"""Apps and Games keep a usable library when a refresh fails or arrives late."""
import contextlib
import importlib.machinery
import importlib.util
import gettext
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from tests.test_games_library import game
from tests.test_look import quick_helper

ROOT = Path(__file__).resolve().parents[1]
try:
    from PySide6.QtCore import QObject, QLocale, QMetaObject, QPoint, QPointF, QTimer, QUrl, Signal, Slot, Qt, Q_ARG
    from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QImage, QWheelEvent
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
    from PySide6.QtTest import QSignalSpy, QTest
    QT = True
except ImportError:
    QT = False


if QT:
    class LibraryHelper(QObject):
        done = Signal(int, str, int, str)
        wanted = Signal(str)

        def __init__(self):
            super().__init__()
            self.ticket, self.calls, self.pending = 0, [], []

        @Slot("QVariantList", result=int)
        def run(self, command):
            self.ticket += 1
            ticket = self.ticket
            self.calls.append(list(command))
            verb = command[1] if len(command) > 1 else ""
            if verb in ("library", "app-library"):
                self.pending.append(ticket)
            else:
                out = '{"steam":false,"hint":false}' if verb == "owned-refresh" else "{}"
                QTimer.singleShot(1, lambda: self.done.emit(ticket, out, 0, ""))
            return ticket

        def reply(self, value, code=0):
            self.done.emit(self.pending.pop(0), value, code, "")


@unittest.skipUnless(QT, "requires PySide6 and Kirigami")
class LibraryFeedback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setOrganizationName("monet-library-feedback-tests")
        cls.app.setOrganizationDomain("tests.invalid")
        cls.app.setApplicationName("libraries")
        cls.old_font, cls.old_locale, cls.old_direction = cls.app.font(), QLocale(), cls.app.layoutDirection()
        cls.app.setFont(QFont("Inter", int(os.environ.get("MONET_TEST_FONT_SIZE", "10"))))
        cls.fonts = [QFontDatabase.addApplicationFont(str(p))
                     for p in (ROOT / "linux/share/fonts/monet").glob("*.ttf")]
        if os.environ.get("MONET_SETTINGS_TEST_LOCALE"):
            locale = QLocale(os.environ["MONET_SETTINGS_TEST_LOCALE"])
            QLocale.setDefault(locale)
            cls.app.setLayoutDirection(locale.textDirection())
        loader = importlib.machinery.SourceFileLoader("library_feedback_host", str(ROOT / "linux/libexec/monet-games"))
        cls.host = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cls.host)
        language = os.environ.get("MONET_SETTINGS_TEST_LANGUAGE")
        if language:
            cls.host.WORDS = gettext.translation("monet", localedir=str(ROOT / "linux/share/locale"),
                                                languages=[language], fallback=language == "en")

    @classmethod
    def tearDownClass(cls):
        cls.app.setFont(cls.old_font)
        QLocale.setDefault(cls.old_locale)
        cls.app.setLayoutDirection(cls.old_direction)
        for font in cls.fonts:
            QFontDatabase.removeApplicationFont(font)

    def capture(self, name):
        folder = os.environ.get("MONET_LIBRARY_CAPTURE") or os.environ.get("MONET_NAV_CAPTURE")
        if folder:
            self.window.grabWindow().save(str(Path(folder) / (name + ".png")))

    def open(self, kind, activity=None):
        self.kind = kind
        self.model = "games" if kind == "Games" else "apps"
        self.engine = QQmlApplicationEngine()
        self.errors = []
        self.engine.warnings.connect(lambda values: self.errors.extend(v.toString() for v in values))
        self.helper, self.words = LibraryHelper(), self.host.Words()
        context = self.engine.rootContext()
        context.setContextObject(self.words)
        if activity is not None:
            context.setContextProperty("windowActivity", activity)
        for name, value in {"helper": self.helper, "blurBehind": False,
                            "art": (ROOT / "linux/share/monet/settings").as_uri() + "/",
                            "brush": (ROOT / "linux/share/monet/textures/brush.png").as_uri()}.items():
            context.setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "linux/share/monet/games" / (kind + ".qml"))))
        self.assertTrue(self.engine.rootObjects(), self.errors)
        self.window = self.engine.rootObjects()[0]
        self.window.resize(1140, 760)
        self.addCleanup(self.close)
        self.window.requestActivate()
        self.wait_for(self.window.isActive)
        self.wait_for(lambda: self.helper.pending)

    def close(self):
        self.window.close()
        self.engine.deleteLater()
        QTest.qWait(5)
        self.assertFalse([e for e in self.errors if "QSettings" not in e], "\n".join(self.errors))

    def wait_for(self, condition):
        until = time.monotonic() + 3
        while not condition() and time.monotonic() < until:
            QTest.qWait(10)
        self.assertTrue(condition())

    def item(self, name):
        # Walking childItems() through unrelated KDE controls can abort
        # Shiboken while it constructs their private Python wrappers.
        found = self.window.findChild(QObject, name)
        if found is not None:
            return found
        # Grid delegates are visual children, not always QObject descendants.
        grid = self.window.findChild(QObject, self.kind.lower() + "Grid")
        if grid is not None:
            for tile in grid.property("contentItem").childItems():
                for child in tile.childItems():
                    if child.objectName() == name:
                        return child
        self.fail("Missing " + name)

    def refresh(self):
        self.assertTrue(QMetaObject.invokeMethod(self.window, "refresh"))

    def fast_first_read(self, kind):
        self.open(kind)
        opening = self.window.findChild(QObject, "libraryOpening")
        self.assertFalse(opening.property("running"))
        # Replay the other delivery order, with the result arriving before focus.
        self.assertTrue(QMetaObject.invokeMethod(opening, "start"))
        self.helper.reply(json.dumps(self.library()))
        self.assertTrue(self.window.property("loaded"))
        first = self.helper.calls.copy()
        self.window.activeChanged.emit()
        self.assertFalse(opening.property("running"))
        self.assertEqual(self.helper.calls, first)
        # Even a quick trip back from another app must still refresh.
        self.window.activeChanged.emit()
        self.assertEqual(len(self.helper.pending), 1)
        if kind == "Games":
            self.assertEqual(sum(call[1:] == ["owned-refresh"] for call in self.helper.calls), 2)
        self.helper.reply(json.dumps(self.library(2)))

    def test_apps_use_one_read_on_open_and_refresh_on_return(self):
        self.fast_first_read("Apps")

    def test_apps_paint_only_local_monet_art_and_follow_theme_changes(self):
        activity = self.host.WindowActivity()
        with patch.object(self.host, "QIcon") as icons:
            icons.themeName.return_value = "Monet"
            self.open("Apps", activity)
            apps = self.library(100)
            art = ROOT / "linux/share/icons/Monet/apps/scalable/ark.svg"
            apps[0]["monetIcon"] = art.as_uri()
            apps[1]["monetIcon"] = "https://example.invalid/icon.svg"
            packed = ROOT / "linux/share/monet/settings/swatch-apps.png"
            apps[4]["monetIcon"] = packed.as_uri()
            apps[5]["monetIcon"] = "https://example.invalid/icon.png"
            with tempfile.TemporaryDirectory() as folder:
                missing = Path(folder) / "removed.svg"
                missing.touch()
                apps[3]["monetIcon"] = missing.as_uri()
            self.helper.reply(json.dumps(apps))
            grid = self.item("appsGrid")

            def tile_at(index):
                return next(t for t in grid.property("contentItem").childItems()
                            if t.property("index") == index and t.isEnabled())

            def state(index):
                tile = tile_at(index)
                painting = tile.findChild(QObject, "appTilePainting")
                fallback = tile.findChild(QObject, "appTileFallback")
                return painting.property("source"), painting.isVisible(), fallback.property("active")

            ready = QUrl.fromLocalFile(str(art)), True, False
            themed = QUrl(), False, True
            self.wait_for(lambda: state(0) == ready)
            self.assertEqual(state(1), themed)
            self.assertEqual(state(2), themed)
            packed_ready = QUrl.fromLocalFile(str(packed)), True, False
            self.wait_for(lambda: state(4) == packed_ready)
            packed_tile = tile_at(4)
            painting = packed_tile.findChild(QObject, "appTilePainting")
            self.assertEqual(painting.width(), 48)
            self.assertEqual(painting.property("sourceSize").width(),
                             round(48 * self.window.devicePixelRatio()))
            self.assertEqual(state(5), themed)
            self.wait_for(lambda: state(3) == (QUrl.fromLocalFile(str(missing)), False, True))
            icons.themeName.return_value = "breeze"
            activity.themeChanged.emit()
            self.wait_for(lambda: state(0) == themed)
            self.wait_for(lambda: state(4) == themed)
            icons.themeName.return_value = "Monet"
            activity.themeChanged.emit()
            self.wait_for(lambda: state(0) == ready)
            self.wait_for(lambda: state(4) == packed_ready)
            grid.setProperty("contentY", grid.property("contentHeight") - grid.height())
            QTest.qWait(50)
            self.assertEqual(state(99), themed)
            grid.setProperty("contentY", 0)
            QTest.qWait(50)
            self.wait_for(lambda: state(0) == ready)
            self.wait_for(lambda: state(3)[2])
            # A theme change or a recycled delegate can retry the missing file.
            self.errors[:] = [e for e in self.errors if not e.endswith("Cannot open: " + missing.as_uri())]

    def test_games_use_one_read_on_open_and_refresh_on_return(self):
        self.fast_first_read("Games")

    def library(self, count=1):
        if self.kind == "Games":
            return [game("local:" + str(i), "Game %03d" % i, "ready", launcher="", here="local:" + str(i))
                    for i in range(count)]
        return [dict(id="app-%d.desktop" % i, name="App %03d" % i, detail="A useful app", icon="applications-other",
                     source="system", store="", group="utilities", last=0, removable=False) for i in range(count)]

    def initial_failure(self, kind):
        self.open(kind)
        self.assertFalse(self.window.property("loaded"))
        self.helper.reply("null")
        self.wait_for(lambda: self.window.property("libraryProblem"))
        self.assertFalse(self.window.property("loaded"))
        self.window.resize(760, 520)
        QTest.qWait(100)
        self.capture(kind.lower() + "-library-retry")
        retry = self.item("libraryRetry")
        self.assertTrue(retry.isVisible())
        retry.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.helper.pending)
        self.assertFalse(retry.property("enabled"))
        self.helper.reply("[]")
        self.wait_for(lambda: self.window.property("loaded"))
        self.assertFalse(self.window.property("libraryProblem"))
        self.assertFalse(retry.isVisible())
        self.wait_for(lambda: self.item("gamesGrid" if kind == "Games" else "appsGrid").hasActiveFocus())

    def test_apps_initial_failure_has_a_keyboard_retry(self):
        self.initial_failure("Apps")

    def test_games_initial_failure_has_a_keyboard_retry(self):
        self.initial_failure("Games")

    def invalid_refresh(self, kind):
        self.open(kind)
        library = self.library()
        self.helper.reply(json.dumps(library))
        self.wait_for(lambda: self.window.property("loaded"))
        self.window.setProperty("pageId", library[0]["id"])
        invalid = [("null", 0), ("{}", 0), ("[null]", 0), ("broken", 0),
                   (json.dumps(library), 1), (json.dumps(library * 2), 0),
                   (json.dumps([dict(library[0], name=42)]), 0)]
        for reply, code in invalid:
            with self.subTest(reply=reply, code=code):
                self.refresh()
                self.helper.reply(reply, code)
                QTest.qWait(10)
                self.assertTrue(self.window.property("libraryProblem"))
                self.assertEqual(self.window.property(self.model).toVariant(), library)
                self.assertEqual(self.window.property("pageId"), library[0]["id"])
                self.assertTrue(self.window.property("loaded"))
        self.refresh()
        self.helper.reply(json.dumps(library))
        self.wait_for(lambda: not self.window.property("libraryProblem"))

    def test_apps_failed_refresh_keeps_the_library_and_open_page(self):
        self.invalid_refresh("Apps")

    def test_apps_keep_recent_order_while_history_is_busy_and_respect_clearing_it(self):
        self.open("Apps")
        a, b, c = self.library(3)
        a["last"], b["last"] = 20, 40
        self.helper.reply(json.dumps([a, b]))
        self.window.setProperty("section", "recent")
        self.assertEqual(self.shown_ids(), [b["id"], a["id"]])
        self.refresh()
        self.helper.reply(json.dumps([dict(app, last=None) for app in (b, a, c)]))
        self.assertEqual(self.shown_ids(), [b["id"], a["id"]])
        self.assertEqual(len(self.window.property("apps").toVariant()), 3)
        self.refresh()
        self.helper.reply(json.dumps([dict(app, last=0) for app in (a, b, c)]))
        self.assertEqual(self.shown_ids(), [])

    def test_games_failed_refresh_keeps_the_library_and_open_page(self):
        self.invalid_refresh("Games")

    def check_library_ids(self, kind):
        self.open(kind)
        ids = ["__proto__", "constructor", "toString", "hasOwnProperty", "1", "01", "game", "Game"]
        rows = [dict(row, id=key) for row, key in zip(self.library(len(ids)), ids)]
        self.helper.reply(json.dumps(rows))
        self.wait_for(lambda: self.window.property("loaded"))
        self.assertCountEqual(self.shown_ids(), ids)
        for duplicate in rows:
            with self.subTest(key=duplicate["id"]):
                self.refresh()
                self.helper.reply(json.dumps(rows + [dict(duplicate, name="Another title")]))
                self.assertTrue(self.window.property("libraryProblem"))
                self.assertCountEqual(self.shown_ids(), ids)
        self.refresh()
        self.helper.reply(json.dumps(rows[1:]))
        self.assertFalse(self.window.property("libraryProblem"))
        self.assertCountEqual(self.shown_ids(), ids[1:])

    def test_apps_id_validation_keeps_exact_strings_and_rejects_duplicates(self):
        self.check_library_ids("Apps")

    def test_games_id_validation_keeps_exact_strings_and_rejects_duplicates(self):
        self.check_library_ids("Games")

    def encoded_library(self, rows):
        if not hasattr(self, "quick"):
            self.quick = quick_helper()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.quick.emit_library(rows)
        text = out.getvalue()
        self.assertEqual(text.count("\n"), 1)
        self.assertEqual(json.loads(text), rows)
        return text

    def test_games_refresh_reuses_only_verified_blocks_and_drops_optimistic_edits(self):
        self.open("Games")
        games = self.library(135)
        games[63]["name"] = 'Tab,\t quotes " and a line\nnew'
        games[64].update(state="downloading", progress=5)
        start = self.encoded_library(games)
        self.assertEqual(len(start.split(",\t")), 3)
        self.helper.reply(start)
        self.wait_for(lambda: self.window.property("loaded"))
        first = self.window.property("games").property(0)
        self.assertEqual(first.property("id").toString(), games[0]["id"])

        def refresh(text):
            self.refresh()
            self.helper.reply(text)
            return self.window.property("games")

        games[64]["progress"] = 25
        good = self.encoded_library(games)
        updated = refresh(good)
        self.assertTrue(first.strictlyEquals(updated.property(0)))
        self.assertEqual(updated.property(64).property("progress").toInt(), 25)
        duplicate = list(games)
        duplicate[-1] = dict(games[-1], id=games[0]["id"])
        for bad in (self.encoded_library(duplicate), good[:-3] + "]\n", good + "junk"):
            self.assertTrue(updated.strictlyEquals(refresh(bad)))
            self.assertTrue(self.window.property("libraryProblem"))
        self.assertTrue(updated.strictlyEquals(refresh(good)))
        self.assertFalse(self.window.property("libraryProblem"))
        self.window.setFavorite(games[0], True)
        self.assertTrue(self.window.property("games").property(0).property("favorite").toBool())
        games[-1]["size"] = 200
        self.assertFalse(refresh(self.encoded_library(games)).property(0).property("favorite").toBool())
        self.assertEqual(refresh(self.encoded_library(games[:65])).toVariant(), games[:65])
        self.assertEqual(refresh(json.dumps(games)).toVariant(), games)
        self.assertEqual(refresh(self.encoded_library([])).toVariant(), [])

    def test_apps_refresh_keeps_idle_tiles_and_selects_by_id_after_sorting(self):
        self.open("Apps")
        apps = self.library(131)
        apps[0]["last"], apps[65]["last"] = 100, 110
        self.helper.reply(self.encoded_library(apps))
        grid = self.item("appsGrid")
        QTest.qWait(150)
        grid.setProperty("currentIndex", 0)
        tile = grid.property("currentItem")
        point = tile.mapToScene(QPointF(tile.width() / 2, tile.height() / 2)).toPoint()
        changes = QSignalSpy(grid.modelChanged)
        QTest.mousePress(self.window, Qt.LeftButton, Qt.NoModifier, point)
        self.assertEqual(grid.property("pressedId"), apps[0]["id"])
        apps[65]["name"] = "A new first entry"
        self.refresh()
        self.helper.reply(self.encoded_library(apps))
        self.assertFalse(grid.property("pressedId"))
        QTest.mouseRelease(self.window, Qt.LeftButton, Qt.NoModifier, point)
        self.assertEqual(self.window.property("pageId"), "")
        self.assertEqual(changes.count(), 0)
        self.assertEqual(self.shown_ids()[grid.property("currentIndex")], apps[0]["id"])
        self.assertEqual(tile.property("modelData").property("id").toString(), apps[65]["id"])
        # A locked history can span multiple refreshes, including a change
        # outside the first block while the first block is reused.
        for app in apps:
            app["last"] = None
        for name in ("Busy", "Still busy"):
            apps[65]["name"] = name
            self.refresh()
            self.helper.reply(self.encoded_library(apps))
            found = self.window.property("apps").toVariant()
            self.assertEqual((found[0]["last"], found[65]["last"]), (100, 110))
        self.window.setProperty("query", "nothing matches here")
        self.assertEqual(grid.property("count"), 0)
        self.assertEqual(grid.property("currentIndex"), -1)

    def refreshes(self, kind):
        self.open(kind)
        for _ in range(3):
            self.refresh()
        self.assertEqual(len(self.helper.pending), 1)
        self.helper.reply(json.dumps(self.library()))
        self.wait_for(lambda: self.helper.pending)
        newer = self.library(60)
        self.helper.reply(json.dumps(newer))
        self.wait_for(lambda: not self.window.property("libraryBusy"))
        self.assertEqual(self.window.property(self.model).toVariant(), newer)
        self.assertEqual(len([c for c in self.helper.calls if c[-1] in ("library", "app-library")]), 2)

        grid = self.item("gamesGrid" if kind == "Games" else "appsGrid")
        grid.setProperty("currentIndex", 20)
        grid.setProperty("contentY", 180)
        grid.forceActiveFocus()
        QTest.qWait(100)
        before = grid.property("contentY")
        changed = QSignalSpy(getattr(self.window, self.model + "Changed"))
        self.refresh()
        self.helper.reply(json.dumps(newer, indent=2))
        QTest.qWait(100)
        self.assertEqual(changed.count(), 0)
        self.assertAlmostEqual(grid.property("contentY"), before)
        self.assertEqual(grid.property("currentIndex"), 20)
        self.assertTrue(grid.hasActiveFocus())

    def test_apps_refreshes_wait_their_turn_and_keep_scroll_and_focus(self):
        self.refreshes("Apps")

    def test_games_refreshes_wait_their_turn_and_keep_scroll_and_focus(self):
        self.refreshes("Games")

    def shown_ids(self):
        return [item["id"] for item in self.window.property("shown").toVariant()]

    def changed_library(self, kind):
        self.open(kind)
        items = self.library(100)
        self.helper.reply(json.dumps(items))
        grid = self.item("gamesGrid" if kind == "Games" else "appsGrid")
        QTest.qWait(120)
        # Scroll independently of the selection. The recent shelf grows and
        # shrinks above the visible rows when an item's history changes.
        grid.forceActiveFocus()
        grid.setProperty("currentIndex", 50)
        selected = self.shown_ids()[50]
        if kind == "Games":
            self.window.setProperty("keyed", selected)
        grid.setProperty("contentY", 810)
        QTest.qWait(120)
        for last in (100, 0):
            items[-1]["last"] = last
            self.refresh()
            self.helper.reply(json.dumps(items))
            QTest.qWait(150)
            self.assertTrue(grid.hasActiveFocus())
            self.assertAlmostEqual(grid.property("contentY"), 810)
            self.assertEqual(self.shown_ids()[grid.property("currentIndex")], selected)
        remaining = [row for row in items if row["id"] != selected]
        self.refresh()
        self.helper.reply(json.dumps(remaining))
        QTest.qWait(100)
        self.assertEqual(grid.property("currentIndex"), -1)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.window.property("pageId"), "")

    def test_apps_keep_the_scroll_offset_and_selection_after_a_history_change(self):
        self.changed_library("Apps")

    def test_games_keep_the_scroll_offset_and_selection_when_the_shelf_changes(self):
        self.changed_library("Games")

    def resize_library(self, kind):
        self.open(kind)
        grid = self.item(kind.lower() + "Grid")
        items = self.library(500)
        items[0]["last"] = 100
        self.helper.reply(json.dumps(items))
        QTest.qWait(120)

        def resize(width, height=760):
            self.window.resize(width, height)
            QTest.qWait(80)

        def top_row():
            y = grid.property("contentY")
            return {tile.property("index") for tile in grid.property("contentItem").childItems()
                    if tile.isVisible() and tile.isEnabled() and tile.property("index") is not None
                    and tile.y() <= y < tile.y() + tile.height()}

        # On the shelf, and at the opposite end of the library, stay pinned.
        resize(830)
        self.assertTrue(grid.property("atYBeginning"))
        resize(1140)
        grid.setProperty("contentY", grid.property("cellHeight") * 20 + 31)
        QTest.qWait(80)
        first = min(top_row())
        for width in (830, 1580, 980, 1140):
            resize(width)
            self.assertIn(first, top_row())
        self.assertEqual(min(top_row()), first)

        # A fresh scroll replaces the anchor. Resizing must not pull the
        # old row back into view or trigger a held tile on mouse release.
        grid.setProperty("contentY", grid.property("contentY") + 12 * grid.property("cellHeight"))
        QTest.qWait(80)
        later = min(top_row())
        self.assertGreater(later, first)
        tile = next(t for t in grid.property("contentItem").childItems() if t.property("index") == later)
        point = tile.mapToScene(QPointF(tile.width() / 2, tile.height() / 2)).toPoint()
        QTest.mousePress(self.window, Qt.LeftButton, Qt.NoModifier, point)
        self.assertTrue(grid.property("pressedId"))
        resize(1150)
        self.assertEqual(grid.property("pressedId"), "")
        QTest.mouseRelease(self.window, Qt.LeftButton, Qt.NoModifier, point)
        self.assertEqual(self.window.property("pageId"), "")
        resize(810)
        self.assertIn(later, top_row())
        QMetaObject.invokeMethod(grid, "positionViewAtEnd")
        QTest.qWait(80)
        for width in (1140, 1580, 830):
            resize(width)
            self.assertTrue(grid.property("atYEnd"))
        self.window.setProperty("query", "001")
        self.wait_for(lambda: grid.property("count") == 1)
        resize(1140)
        self.assertTrue(grid.property("atYBeginning"))

    def test_apps_resize_keeps_the_same_item_in_the_top_row(self):
        self.resize_library("Apps")

    def test_games_resize_keeps_the_same_row_below_the_recent_shelf(self):
        self.resize_library("Games")

    def resize_selection(self, kind):
        self.open(kind)
        grid = self.item(kind.lower() + "Grid")
        self.helper.reply(json.dumps(self.library(500)))
        QTest.qWait(100)
        grid.forceActiveFocus()
        selected = 22 * grid.property("columns") - 1
        grid.setProperty("currentIndex", selected)
        if kind == "Games":
            self.window.setProperty("keys", True)
            self.window.setProperty("keyed", self.shown_ids()[selected])
        grid.setProperty("contentY", grid.property("cellHeight") * 20 + 31)
        QTest.qWait(80)
        for width, height in ((1140, 760), (770, 520), (1400, 780), (1140, 760)):
            self.window.resize(width, height)
            QTest.qWait(80)
            self.assertTrue(grid.hasActiveFocus())
            self.assertEqual(grid.property("currentIndex"), selected)
            tile = grid.property("currentItem")
            y = tile.y() - grid.property("contentY")
            self.assertGreaterEqual(y, 0)
            self.assertLessEqual(y + tile.height(), max(tile.height(), grid.height()))
        QTest.keyClick(self.window, Qt.Key_Down)
        self.assertEqual(grid.property("currentIndex"), selected + grid.property("columns"))

    def test_apps_resize_keeps_the_keyboard_selection_in_view(self):
        self.resize_selection("Apps")

    def test_games_resize_keeps_the_keyboard_selection_in_view(self):
        self.resize_selection("Games")

    def scroll_while_pressed(self, kind):
        self.open(kind)
        grid = self.item("gamesGrid" if kind == "Games" else "appsGrid")
        library = self.library(300)
        self.helper.reply(json.dumps(library))
        QTest.qWait(150)
        row = grid.property("cellHeight")
        def first_tile():
            return next(tile for tile in grid.property("contentItem").childItems()
                        if tile.property("index") == round(grid.property("contentY") / row) * grid.property("columns")
                        and tile.isEnabled() and tile.isVisible())
        def center(tile):
            return tile.mapToScene(QPointF(tile.width() / 2, tile.height() / 2)).toPoint()

        point = center(first_tile())
        QTest.mousePress(self.window, Qt.LeftButton, Qt.NoModifier, point)
        for at in (7, 14, 21):
            grid.setProperty("contentY", at * row)
            QTest.qWait(100)
        QTest.mouseRelease(self.window, Qt.LeftButton, Qt.NoModifier, point)
        self.assertEqual(self.window.property("pageId"), "")
        self.assertFalse(any(len(c) > 1 and c[1] in ("play", "install", "favorite") for c in self.helper.calls))
        tile = first_tile()
        expected = library[tile.property("index")]
        if kind == "Games":
            cover = self.item("gameCover-" + expected["id"])
            self.assertEqual(cover.property("name"), expected["name"])
            self.assertEqual(cover.parentItem(), tile)
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, center(tile))
        self.wait_for(lambda: self.window.property("pageId") == expected["id"])

    def test_scrolling_apps_cancels_a_held_click_and_rebinds_the_tile(self):
        self.scroll_while_pressed("Apps")

    def test_scrolling_games_cancels_a_held_click_and_rebinds_the_cover(self):
        self.scroll_while_pressed("Games")

    def test_games_sort_and_download_refresh_reuse_tiles_and_cancel_held_actions(self):
        self.open("Games")
        games = self.library(200)
        games[1].update(state="downloading", progress=22)
        grid = self.item("gamesGrid")
        self.helper.reply(json.dumps(games))
        QTest.qWait(120)
        cover = self.item("gameCover-local:1")  # Downloads come before installed games.
        self.assertEqual(cover.parentItem().property("index"), 0)
        changed = QSignalSpy(grid.modelChanged)
        point = cover.mapToScene(QPointF(cover.width() / 2, cover.height() / 2)).toPoint()
        QTest.mousePress(self.window, Qt.LeftButton, Qt.NoModifier, point)
        self.assertEqual(grid.property("pressedId"), games[1]["id"])
        self.window.setProperty("sort", "name")
        self.assertEqual(grid.property("pressedId"), "")
        QTest.mouseRelease(self.window, Qt.LeftButton, Qt.NoModifier, point)
        self.assertEqual(self.window.property("pageId"), "")
        self.assertEqual(changed.count(), 0)
        self.assertEqual(self.item("gameCover-local:0"), cover)
        self.assertEqual(cover.property("name"), games[0]["name"])
        self.assertEqual(cover.property("progress"), -1)
        games[1]["progress"] = 48
        self.refresh()
        self.helper.reply(json.dumps(games))
        self.assertEqual(changed.count(), 0)
        self.assertEqual(self.item("gameCover-local:1").property("progress"), 48)
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, point)
        self.wait_for(lambda: self.window.property("pageId") == games[0]["id"])

    def test_games_default_order_groups_downloads_but_recent_section_uses_history(self):
        self.open("Games")
        games = self.library(6)
        for item, state, last in zip(games, ("owned", "ready", "waiting", "downloading", "paused", "ready"),
                                     (80, 60, 30, 40, 30, 70)):
            item.update(state=state, last=last)
        self.helper.reply(json.dumps(games[::-1]))
        self.assertEqual(self.shown_ids(), [games[i]["id"] for i in (3, 2, 4, 5, 1, 0)])
        self.window.setProperty("show", "installed")
        self.assertEqual(self.shown_ids(), [games[i]["id"] for i in (3, 2, 4, 5, 1)])
        self.window.setProperty("section", "recent")
        self.assertEqual(self.shown_ids(), [games[i]["id"] for i in (5, 1, 3, 2, 4)])

    def test_scrolling_cancels_play_and_favorite_but_a_fresh_click_works(self):
        self.open("Games")
        games = self.library(200)
        grid = self.item("gamesGrid")
        self.helper.reply(json.dumps(games))
        QTest.qWait(170)
        row = grid.property("cellHeight")
        columns = grid.property("columns")
        def action(at, play):
            cover = self.item("gameCover-" + games[at * columns]["id"])
            margin = 31 if play else 23
            x = margin if self.app.layoutDirection() == Qt.RightToLeft else cover.width() - margin
            return cover.mapToScene(QPointF(x, cover.height() - margin if play else margin)).toPoint()

        for i, play in enumerate((True, False)):
            point = action(i * 7, play)
            QTest.mousePress(self.window, Qt.LeftButton, Qt.NoModifier, point)
            self.assertEqual(self.window.property("pageId"), "")
            self.assertEqual(grid.property("pressedId"), games[i * 7 * columns]["id"])
            grid.setProperty("contentY", (i + 1) * 7 * row)
            QTest.qWait(120)
            QTest.mouseRelease(self.window, Qt.LeftButton, Qt.NoModifier, point)
        self.assertFalse(any(len(c) > 1 and c[1] in ("play", "favorite") for c in self.helper.calls))
        ident = games[14 * columns]["id"]
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, action(14, False))
        self.wait_for(lambda: ["helper", "favorite", ident, "on"] in self.helper.calls)
        self.assertAlmostEqual(grid.property("contentY"), 14 * row)
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, action(14, True))
        self.wait_for(lambda: ["helper", "play", ident] in self.helper.calls)

    def test_apps_search_details_and_names_follow_filter_sort_and_refresh(self):
        self.open("Apps")
        a, b, c = self.library(3)
        a.update(name="Alpine", detail="Étretat", source="mine", group="office", last=1)
        b.update(name="Étretat", last=5)
        c.update(name="Other", source="mine")
        self.helper.reply(json.dumps([c, b, a]))
        for query in ("etr", "ÉTRETAT", "etretat"):
            self.window.setProperty("query", query)
            self.assertEqual(self.shown_ids(), [a["id"], b["id"]])
        self.window.setProperty("sort", "recent")
        self.assertEqual(self.shown_ids(), [b["id"], a["id"]])
        for section in ("mine", "kind:office"):
            self.window.setProperty("section", section)
            self.assertEqual(self.shown_ids(), [a["id"]])
        a["detail"] = "Updated description"
        self.refresh()
        self.helper.reply(json.dumps([c, b, a]))
        self.assertEqual(self.shown_ids(), [])
        self.window.setProperty("query", "updated")
        self.assertEqual(self.shown_ids(), [a["id"]])

    def test_apps_find_a_product_alias_until_the_shortcut_changes(self):
        self.open("Apps")
        app, other = self.library(2)
        app.update(name="Autodesk Fusion", aliases="fusion 360")
        self.helper.reply(json.dumps([app, other]))
        for query in ("Fusion", "Fusion 360", "FUSION360"):
            self.window.setProperty("query", query)
            self.assertEqual(self.shown_ids(), [app["id"]])
        del app["aliases"]
        self.refresh()
        self.helper.reply(json.dumps([app, other]))
        self.assertEqual(self.shown_ids(), [])

    def test_games_search_order_filters_and_favorites_follow_the_current_library(self):
        self.open("Games")
        a, b, c = self.library(3)
        a.update(name="Écho B", minutes=4, size=1, store="steam")
        b.update(name="Echo A", minutes=1, size=5, store="steam", plays="windows", state="owned")
        c.update(name="Other", favorite=True)
        raw = json.dumps([c, a, b])
        self.helper.reply(raw)
        self.window.setProperty("query", "ECHO")
        for sort, expected in [("name", [b, a]), ("playtime", [a, b]), ("size", [b, a]), ("recent", [a, b])]:
            self.window.setProperty("sort", sort)
            self.assertEqual(self.shown_ids(), [row["id"] for row in expected])
        self.window.setProperty("section", "store:steam")
        self.window.setProperty("show", "installed")
        self.assertEqual(self.shown_ids(), [a["id"]])
        self.window.setProperty("show", "all")
        self.window.setProperty("section", "windows")
        self.assertEqual(self.shown_ids(), [b["id"]])
        self.window.setProperty("section", "favorites")
        self.assertEqual(self.shown_ids(), [])
        self.window.setFavorite(a, True)
        self.assertEqual(self.shown_ids(), [a["id"]])
        # An unchanged on-disk reply can no longer be reused after a local edit.
        self.refresh()
        self.helper.reply(raw)
        self.assertEqual(self.shown_ids(), [])

    def test_failed_games_read_retries_once_and_a_manual_refresh_cancels_the_wait(self):
        self.open("Games")
        timer = self.window.findChild(QObject, "libraryRetryTimer")
        timer.setProperty("interval", 100)
        self.helper.reply("", 1)
        self.wait_for(lambda: self.helper.pending)
        self.helper.reply("", 1)
        QTest.qWait(250)
        self.assertFalse(self.helper.pending)
        self.assertTrue(self.window.property("libraryProblem"))
        self.refresh()
        self.helper.reply("", 1)
        self.assertTrue(timer.property("running"))
        self.refresh()
        self.helper.reply(json.dumps(self.library()))
        QTest.qWait(200)
        self.assertFalse(self.window.property("libraryProblem"))
        self.assertFalse(self.helper.pending)

    def test_download_progress_waits_for_slow_reads_and_skips_unrelated_checks(self):
        self.open("Games")
        timer = self.window.findChild(QObject, "downloadPoll")
        paused = game("steam:730", "Counter-Strike 2", "paused", progress=42)
        self.helper.reply(json.dumps([paused]))
        self.wait_for(lambda: timer.property("running"))
        self.assertEqual(timer.property("interval"), 30000)
        self.window.setProperty("pageId", paused["id"])
        self.refresh()
        self.helper.reply(json.dumps([dict(paused, state="downloading")]))
        self.assertEqual(timer.property("interval"), 5000)
        self.helper.calls.clear()
        self.assertTrue(QMetaObject.invokeMethod(timer, "triggered"))
        self.assertFalse(timer.property("running"))
        self.assertTrue(QMetaObject.invokeMethod(timer, "triggered"))
        self.helper.reply(json.dumps([dict(paused, state="ready", progress=None)]))
        self.assertEqual(self.helper.calls, [["helper", "library"]])
        self.assertFalse(timer.property("running"))
        self.assertEqual(self.window.property("pageId"), paused["id"])

    def test_games_heading_and_controls_fit_a_narrow_window(self):
        self.open("Games")
        self.helper.reply(json.dumps(self.library(5)))
        self.window.resize(760, 520)
        QTest.qWait(100)
        heading, sorts, add = [self.item(name) for name in ("gameLibraryHeading", "gameSorts", "gameAdd")]
        self.assertGreaterEqual(heading.width(), 120)
        self.assertTrue(sorts.isVisible())
        self.assertGreaterEqual(sorts.y(), add.y() + add.height())
        self.assertLessEqual(sorts.width(), sorts.parentItem().width())
        grid = self.item("gamesGrid")
        self.assertGreater(grid.height(), 150)
        self.assertEqual(grid.property("count"), 5)
        self.capture("games-narrow")

    def test_games_software_rendering_keeps_covers_and_the_hero_visible(self):
        self.open("Games")
        library = self.library(5)
        self.helper.reply(json.dumps(library))
        QTest.qWait(100)
        expected = QSGRendererInterface.GraphicsApi.OpenGL if os.environ.get("QSG_RHI_BACKEND") == "opengl" else QSGRendererInterface.GraphicsApi.Software
        self.assertEqual(self.window.rendererInterface().graphicsApi(), expected)
        for name in ("gameCover-local:0", "gameHero"):
            if name == "gameHero":
                self.assertTrue(QMetaObject.invokeMethod(self.window, "openPage", Q_ARG("QVariant", library[0])))
                QTest.qWait(100)
            item = self.item(name)
            at = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
            picture = self.window.grabWindow()
            scale = picture.width() / self.window.width()
            color = picture.pixelColor(round(at.x() * scale), round(at.y() * scale))
            self.assertGreater(max(color.red(), color.green(), color.blue()) - min(color.red(), color.green(), color.blue()),
                               30, "The painted cover must be visible: " + name + " rendered as " + color.name())
        self.capture("game-page-rendered")

    def artwork(self, color):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(folder) / "image.png"
        image = QImage(100, 100, QImage.Format_RGB32)
        image.fill(QColor(color))
        self.assertTrue(image.save(str(path)))
        return path.as_uri()

    def expect_artwork(self, name, fraction, color):
        item = self.item(name)
        def shown():
            point = item.mapToScene(QPointF(item.width() / 2, item.height() * fraction))
            shot = self.window.grabWindow()
            scale = shot.width() / self.window.width()
            pixel = shot.pixelColor(round(point.x() * scale), round(point.y() * scale))
            return all(abs(a - b) < 5 for a, b in zip(pixel.getRgb(), QColor(color).getRgb()))
        self.wait_for(shown)

    def test_games_dont_read_the_banner_under_a_working_cover_or_hero(self):
        self.open("Games")
        games = self.library()
        # Loading either unused file would produce a QML warning and fail close().
        games[0].update(tall=self.artwork("#c54277"), hero=self.artwork("#159a47"),
                        art="file:///missing-banner.png", localArt="file:///missing-header.jpg")
        self.helper.reply(json.dumps(games))
        self.wait_for(lambda: self.window.property("loaded"))
        self.expect_artwork("gameCover-local:0", .5, "#c54277")
        self.assertTrue(QMetaObject.invokeMethod(self.window, "openPage", Q_ARG("QVariant", games[0])))
        self.expect_artwork("gameHero", .2, "#159a47")

    def test_games_banner_uses_the_local_copy_and_recovers_if_it_disappears(self):
        self.open("Games")
        games = self.library(2)
        for game_row in games:
            game_row.update(art=self.artwork("#2876bb"), localArt=self.artwork("#bc3869"))
        games[1]["localArt"] = "file:///Steam%20Library/missing-steam-header.jpg"
        self.helper.reply(json.dumps(games))
        self.wait_for(lambda: self.window.property("loaded"))
        self.expect_artwork("gameCover-local:0", .35, "#bc3869")
        self.expect_artwork("gameCover-local:1", .35, "#2876bb")
        # The same page switches between games. One failed copy must not
        # suppress a later game's valid file, or leave stale artwork behind.
        for row, color in ((games[1], "#2876bb"), (games[0], "#bc3869")):
            self.window.setProperty("pageId", row["id"])
            self.expect_artwork("gameHero", .2, color)
        self.errors[:] = [e for e in self.errors if "missing-steam-header.jpg" not in e]

    def details(self, kind):
        self.open(kind)
        first, second = self.library(2)
        self.helper.reply(json.dumps([first, second]))
        self.wait_for(lambda: self.window.property("loaded"))
        detail = "appPage" if kind == "Apps" else "gameHero"
        self.assertIsNone(self.window.findChild(QObject, detail))

        def open_page(row):
            self.assertTrue(QMetaObject.invokeMethod(self.window, "openPage", Q_ARG("QVariant", row)))

        # Back before the queued focus request must not target a vanished page.
        open_page(first)
        self.assertTrue(self.item(detail).isVisible())
        self.assertTrue(QMetaObject.invokeMethod(self.window, "goBack"))
        grid = self.item("appsGrid" if kind == "Apps" else "gamesGrid")
        self.wait_for(grid.hasActiveFocus)
        self.wait_for(lambda: self.window.findChild(QObject, detail) is None)

        open_page(second)
        QTest.qWait(50)
        self.assertTrue(self.item(detail).isVisible())
        if kind == "Apps":
            self.assertTrue(self.item("appOpen").hasActiveFocus())
            command = ["helper", "menu-app-open", second["id"].encode().hex()]
        else:
            command = ["helper", "play", second["id"]]
        self.assertNotIn(command, self.helper.calls)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: command in self.helper.calls)
        self.assertEqual(self.helper.calls.count(command), 1)

    def test_apps_load_details_only_when_opened_and_keep_keyboard_launch(self):
        self.details("Apps")

    def test_games_load_details_only_when_opened_and_keep_keyboard_launch(self):
        self.details("Games")

    def test_late_removal_review_does_not_follow_the_user_to_a_different_app(self):
        self.open("Apps")
        first, second = self.library(2)
        self.helper.reply(json.dumps([first, second]))
        self.wait_for(lambda: self.window.property("loaded"))
        for action, row in (("openPage", first), ("reviewRemoval", first), ("closePage", None), ("openPage", second)):
            args = [Q_ARG("QVariant", row)] if row else []
            self.assertTrue(QMetaObject.invokeMethod(self.window, action, *args))
        self.wait_for(lambda: not self.window.property("removalBusy"))
        self.assertEqual(self.window.property("pageId"), second["id"])
        self.assertFalse(self.window.property("confirmRemove"))

    def back(self, kind):
        self.open(kind)
        library = self.library(60)
        if kind == "Apps":
            library[20].update(removable=True, source="mine")
        self.helper.reply(json.dumps(library))
        self.wait_for(lambda: self.window.property("loaded"))
        grid = self.item("gamesGrid" if kind == "Games" else "appsGrid")
        grid.setProperty("currentIndex", 20)
        if kind == "Games":
            self.window.setProperty("keyed", library[20]["id"])
        grid.setProperty("contentY", 180)
        QTest.qWait(100)
        before = grid.property("contentY")
        for mouse in (False, True):
            self.assertTrue(QMetaObject.invokeMethod(self.window, "openPage", Q_ARG("QVariant", library[20])))
            QTest.qWait(50)
            if mouse:
                QTest.mouseClick(self.window, Qt.BackButton, Qt.NoModifier, QPoint(450, 250))
            else:
                QTest.keyClick(self.window, Qt.Key_Left, Qt.AltModifier)
            self.wait_for(lambda: self.window.property("pageId") == "")
            self.wait_for(grid.hasActiveFocus)
            self.assertAlmostEqual(grid.property("contentY"), before)
        if kind == "Apps":
            self.assertTrue(QMetaObject.invokeMethod(self.window, "openPage", Q_ARG("QVariant", library[20])))
            self.window.setProperty("confirmRemove", True)
            QTest.keyClick(self.window, Qt.Key_Escape)
            self.wait_for(lambda: not self.window.property("confirmRemove"))
            self.assertEqual(self.window.property("pageId"), library[20]["id"])
            self.assertFalse(any(c[1:2] == ["app-remove"] for c in self.helper.calls))
        else:
            self.assertTrue(QMetaObject.invokeMethod(self.window, "openPage", Q_ARG("QVariant", library[20])))
            for dialog in ("keyOpen", "sheetOpen"):
                self.window.setProperty(dialog, True)
                QTest.qWait(100)
                QTest.keyClick(self.window, Qt.Key_Left, Qt.AltModifier)
                self.wait_for(lambda: not self.window.property(dialog))
                self.assertEqual(self.window.property("pageId"), library[20]["id"])

    def test_apps_back_keys_and_mouse_preserve_the_place_and_cancel_first(self):
        self.back("Apps")

    def test_apps_removal_details_still_scroll_under_the_back_button_handler(self):
        self.open('Apps'); library = self.library()
        self.helper.reply(json.dumps(library)); self.wait_for(lambda: self.window.property('loaded'))
        QMetaObject.invokeMethod(self.window, 'openPage', Q_ARG('QVariant', library[0]))
        self.window.resize(760, 520)
        self.window.setProperty('removalPlan', dict(kind='flatpak', eraseSupported=True, token='review',
            data=['/private/app-data/folder-%d' % i for i in range(30)]))
        self.window.setProperty('confirmRemove', True); QTest.qWait(100)
        scroll = self.item('appPageScroll'); flick = scroll.property('contentItem')
        self.assertGreater(flick.property('contentHeight'), flick.height())
        point = scroll.mapToScene(QPointF(scroll.width()/2, scroll.height()/2)).toPoint()
        event = QWheelEvent(QPointF(point), QPointF(self.window.mapToGlobal(point)), QPoint(), QPoint(0,-360),
                            Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        self.app.sendEvent(self.window, event)
        self.wait_for(lambda: flick.property('contentY') > 0)
        QTest.mouseClick(self.window, Qt.BackButton, Qt.NoModifier, point)
        self.wait_for(lambda: not self.window.property('confirmRemove'))
        self.assertEqual(self.window.property('pageId'), library[0]['id'])
        self.assertFalse(any(c[1:2] == ['app-uninstall'] for c in self.helper.calls))

    def test_games_back_keys_and_mouse_preserve_the_place(self):
        self.back("Games")


if __name__ == "__main__":
    unittest.main()
