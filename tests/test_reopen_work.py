"""Your work after a restart: kept fresh while you work, reopened once at the next sign-in,
never twice, on the same screens; trips to Windows keep their own checkpoint."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
from tests.settings_support import settings_source
from tests.settings_support import select_settings_page
import unittest
from unittest.mock import Mock, patch

from tests.test_resume import r
from tests.test_look import quick_helper

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader("monet_work_test", str(ROOT / "linux/libexec/monet-work"))
w = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(w)

KATE, FILES, ZEN = "org.kde.kate.desktop", r.FILES, r.BROWSER


def qt_app():
    """One Qt application for the whole module: the Settings window needs a GUI one."""
    from PySide6.QtCore import QCoreApplication
    try:
        from PySide6.QtGui import QGuiApplication
    except ImportError:
        return QCoreApplication.instance() or QCoreApplication([])
    return QCoreApplication.instance() or QGuiApplication([])


@unittest.skipUnless(os.name == "posix", "Monet desktop")
class WineWindowIdentity(unittest.TestCase):
    def test_only_the_executable_can_trigger_the_fusion_check(self):
        with tempfile.TemporaryDirectory() as folder:
            proc = Path(folder)
            pid = proc / "123"
            pid.mkdir()
            name = pid / "cmdline"
            name.write_bytes(b"C:\\Game\\game.exe\0C:\\Example\\Fusion360.exe\0")
            self.assertFalse(w.possible_fusion("123", proc))
            name.write_bytes(b"C:\\Example\\FUSION360.EXE\0")
            self.assertTrue(w.possible_fusion("123", proc))
            for value in ("123/.", "0123", "0", "234", "-123", "123\n", "１２３"):
                self.assertFalse(w.possible_fusion(value, proc))


class WhenToLook(unittest.TestCase):
    """monet-work's timing, with a pretend clock: no busy polling, nothing while it shouldn't."""

    def setUp(self):
        self.watch = w.Watch(0)

    def due(self, now, **kwargs):
        return self.watch.due(now, kwargs.get("settled", True), kwargs.get("departing", False))

    def test_first_look_of_a_sign_in_waits_for_its_reopening(self):
        self.assertIsNone(self.due(1, settled=False))
        self.assertEqual(self.watch.wait(1), w.SETTLE - 1)  # One timer, not a poll.
        self.assertEqual(self.due(2, settled=True), "picture")
        self.assertEqual(w.Watch(0).due(w.SETTLE, False, False), "picture")  # Never forever.

    def test_changes_settle_before_a_picture_and_a_stream_of_them_is_bounded(self):
        self.watch.pictured(0, self.watch.taken(), [])
        self.watch.changed(10)
        self.assertIsNone(self.due(11))
        self.assertAlmostEqual(self.watch.wait(11), w.QUIET - 1)
        self.assertEqual(self.due(10 + w.QUIET), "picture")
        self.watch.pictured(13, self.watch.taken(), [])
        for second in range(20, 20 + w.LONGEST):
            self.watch.changed(second)  # A window dragged around for half a minute.
            self.assertIsNone(self.due(second + 0.5))
        self.assertEqual(self.due(20 + w.LONGEST), "picture")

    def test_nothing_changes_nothing_is_written_except_documents_now_and_then(self):
        self.watch.pictured(0, self.watch.taken(), ["org.kde.konsole.desktop"])
        self.assertIsNone(self.due(10000))
        self.assertIsNone(self.watch.wait(10000))
        self.watch.pictured(0, self.watch.taken(), [KATE])
        self.assertIsNone(self.due(w.REFRESH - 1))
        self.assertEqual(self.due(w.REFRESH), "picture")

    def test_nothing_while_the_screen_is_locked(self):
        self.watch.pictured(0, self.watch.taken(), [KATE])
        self.watch.lock(True)
        self.watch.changed(5)
        self.assertIsNone(self.due(w.REFRESH * 3))
        self.assertIsNone(self.watch.wait(w.REFRESH * 3))
        self.watch.lock(False)
        self.assertEqual(self.due(w.REFRESH * 3), "picture")

    def test_closes_before_a_restart_are_taken_out_and_the_logouts_own_are_not(self):
        self.watch.pictured(0, self.watch.taken(), [])
        self.watch.window_closed("{closed-by-you}", 10)
        self.watch.leave("logout")
        self.watch.window_closed("{closed-by-the-logout}", 10.5)
        self.assertEqual(self.watch.wait(10.5), 0.2)
        self.assertEqual(self.due(10.5), "trim")
        self.assertEqual(self.watch.closed, {"{closed-by-you}"})
        self.watch.trimmed({"{closed-by-you}"})
        for later in (11, 100, 10000):
            self.assertIsNone(self.due(later))
        self.assertIsNone(self.watch.wait(10000))

    def test_a_cancelled_sign_out_looks_again_after_a_while(self):
        self.watch.pictured(0, self.watch.taken(), [])
        self.watch.leave("logout")
        self.watch.stay("logout", 50)
        self.assertIsNone(self.due(50 + w.THAW - 1))
        self.assertAlmostEqual(self.watch.wait(50 + w.THAW - 1), 1)
        self.assertIsNone(self.due(50 + w.THAW))  # Changed then, so a quiet moment first.
        self.assertEqual(self.due(50 + w.THAW + w.QUIET), "picture")

    def test_a_shutdown_and_a_logout_both_have_to_end(self):
        self.watch.pictured(0, self.watch.taken(), [])
        self.watch.leave("logout")
        self.watch.leave("shutdown")
        self.watch.stay("logout", 10)
        self.watch.changed(11)
        self.assertIsNone(self.due(10 + w.THAW + w.QUIET))
        self.assertTrue(self.watch.leaving)

    def test_a_switch_to_windows_keeps_its_own_checkpoint(self):
        self.watch.pictured(0, self.watch.taken(), [])
        self.watch.changed(5)
        self.assertIsNone(self.due(10, departing=True))
        self.assertEqual(self.watch.wait(10), 30)
        self.assertEqual(self.due(40, departing=False), "picture")

    def test_a_compositor_that_doesnt_answer_is_asked_less_and_less_often(self):
        self.watch.pictured(0, self.watch.taken(), [])
        self.watch.changed(10)
        delays, now = [], 10 + w.QUIET
        for _ in range(7):
            self.assertEqual(self.due(now), "picture")
            self.watch.failed(now)
            delay = self.watch.wait(now)
            self.assertIsNone(self.due(now + delay - 0.1))
            delays.append(round(delay))
            now += delay
        self.assertEqual(delays, [6, 12, 24, 48, 96, 96, 96])
        self.watch.pictured(now, self.watch.taken(), [])
        self.assertEqual(self.watch.failures, 0)

    def test_a_change_during_a_picture_is_not_lost(self):
        self.watch.changed(1)
        taken = self.watch.taken()
        self.watch.changed(2)  # Arrived while KWin was asked.
        self.watch.window_closed("{late}", 2)
        self.watch.pictured(3, taken, [])
        self.assertIsNotNone(self.watch.dirty_since)
        self.assertEqual(self.watch.closed, {"{late}"})
        self.assertEqual(self.due(2 + w.QUIET), "picture")

    def test_a_busy_checkpoint_uses_bounded_timer_retries_during_logout(self):
        quick = Mock()
        quick.trim_work.side_effect = BlockingIOError
        self.watch.pictured(0, self.watch.taken(), [])
        self.watch.window_closed("gone", 1)
        self.watch.leave("logout")
        with patch.object(w.time, "sleep", side_effect=AssertionError("blocked desktop notifications")):
            for attempt in range(5):
                self.assertEqual(self.watch.wait(2), 0.2)
                self.assertEqual(self.due(2), "trim")
                w.trim(quick, self.watch, "session")
                self.assertEqual(quick.trim_work.call_count, attempt + 1)
                self.watch.window_closed("closed-by-logout", 2)
        self.assertIsNone(self.watch.wait(2))
        self.assertEqual(self.watch.closed, {"gone"})
        self.watch.stay("logout", 3)
        self.assertIsNone(self.due(3 + w.THAW))
        self.assertEqual(self.due(3 + w.THAW + w.QUIET), "picture")


class WhileAGameRuns(unittest.TestCase):
    """A picture loads a script into KWin, on the thread that draws the game: none after every
    Alt+Tab, only once the game has quit, or now and then in a long session."""

    def setUp(self):
        self.watch = w.Watch(0)
        self.watch.pictured(0, self.watch.taken(), [])
        self.playing = True
        self.asked = 0

    def game(self):
        self.asked += 1
        return self.playing

    def due(self, now):
        return self.watch.due(now, True, False, self.game)

    def test_alt_tab_in_and_out_waits_for_the_game_to_quit(self):
        self.watch.changed(10)  # Out of the game,
        self.assertIsNone(self.due(10 + w.QUIET))
        self.assertEqual(self.watch.wait(10 + w.QUIET), w.GAME_LOOK)  # Not a busy poll.
        self.watch.changed(20)  # and back in.
        self.assertAlmostEqual(self.watch.wait(20), w.QUIET)
        self.assertIsNone(self.due(20 + w.QUIET))
        self.assertIsNone(self.due(20 + w.QUIET + w.GAME_LOOK))
        self.playing = False  # Quit (its window closing would also say so).
        self.assertEqual(self.due(20 + w.QUIET + 2 * w.GAME_LOOK), "picture")
        self.watch.pictured(60, self.watch.taken(), [])
        self.assertIsNone(self.watch.wait(60))
        self.assertFalse(self.watch.gaming)

    def test_the_game_is_asked_only_when_a_picture_would_be_taken(self):
        self.watch.changed(10)
        self.assertIsNone(self.due(11))  # Not quiet yet.
        self.watch.lock(True)
        self.assertIsNone(self.due(10 + w.QUIET))
        self.watch.lock(False)
        self.assertIsNone(self.watch.due(10 + w.QUIET, True, True, self.game))  # A switch to Windows.
        self.assertIsNone(self.watch.due(10 + w.QUIET, False, False, self.game))  # Still reopening.
        self.assertEqual(self.asked, 0)
        self.assertIsNone(self.due(10 + w.QUIET))
        self.assertEqual(self.asked, 1)
        # Nothing changed and no documents open: not asked at all.
        quiet = w.Watch(0)
        quiet.pictured(0, quiet.taken(), [])
        self.assertIsNone(quiet.due(10000, True, False, lambda: self.fail("asked")))

    def test_a_long_session_still_gets_a_picture_every_few_minutes(self):
        self.watch.changed(10)
        now = 10 + w.QUIET
        while self.due(now) is None:
            self.assertLessEqual(self.watch.wait(now), w.GAME_LOOK)
            now += self.watch.wait(now)
        self.assertEqual(now, w.GAMING)  # Exactly then, not a moment before.
        self.watch.pictured(now, self.watch.taken(), [])
        self.watch.changed(now + 1)
        self.assertIsNone(self.due(now + 1 + w.QUIET))  # The next one waits as long again.
        # Documents and tabs in Kate or Files change unseen: their five minutes stand.
        kate = w.Watch(0)
        kate.pictured(0, kate.taken(), [KATE])
        self.assertIsNone(kate.due(w.REFRESH - 1, True, False, self.game))
        self.assertEqual(kate.due(w.REFRESH, True, False, self.game), "picture")

    def test_a_window_closed_during_a_game_stays_closed(self):
        self.watch.window_closed("{kate}", 10)
        self.assertIsNone(self.due(11))
        # Taken out of the last picture (a file, not KWin) as soon as things settle,
        self.assertEqual(self.due(10 + w.QUIET), "trim")
        self.watch.trimmed({"{kate}"})
        self.assertIsNone(self.due(10 + w.QUIET + w.GAME_LOOK))
        self.assertEqual(self.watch.wait(10 + w.QUIET + w.GAME_LOOK), w.GAME_LOOK)
        # and still a picture once the game quits.
        self.playing = False
        self.assertEqual(self.due(10 + w.QUIET + 2 * w.GAME_LOOK), "picture")

    def test_a_close_right_before_a_restart_is_still_taken_out_at_once(self):
        self.watch.changed(10)
        self.assertIsNone(self.due(10 + w.QUIET))  # Holding for the game.
        self.watch.window_closed("{closed-by-you}", 20)
        self.watch.leave("logout")
        self.watch.window_closed("{closed-by-the-logout}", 20.5)
        self.assertEqual(self.watch.wait(20.5), 0.2)
        self.assertEqual(self.due(20.5), "trim")
        self.assertEqual(self.watch.closed, {"{closed-by-you}"})
        self.watch.trimmed({"{closed-by-you}"})
        self.playing = False
        for later in (21, 100, 10000):
            self.assertIsNone(self.due(later))  # Nothing more is written.

    def test_application_bottles_allow_quiet_saves_even_with_games_installed(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(Path, "home", return_value=Path(folder)):
            prefix = Path(folder) / ".var/app/com.usebottles.bottles/data/bottles/bottles/Autodesk-Fusion-360"
            prefix.mkdir(parents=True)
            (prefix / "bottle.yml").write_text("Environment: Application\n")
            proc = Path(folder) / "proc"
            server = proc / "123"
            server.mkdir(parents=True)
            (server / "comm").write_text("wineserver\n")
            (server / "environ").write_bytes(b"BOTTLE=Autodesk-Fusion-360\0WINEPREFIX=" + os.fsencode(prefix) + b"\0")
            steam = proc / "321"
            steam.mkdir()
            (steam / "comm").write_text("steam\n")
            (steam / "environ").write_bytes(b"SteamAppId=0\0")
            running = w.game_test()
            self.watch.changed(10)
            self.assertEqual(self.watch.due(10 + w.QUIET, game=lambda: running(proc=proc)), "picture")
            self.watch.pictured(14, self.watch.taken(), [])
            (steam / "environ").write_bytes(b"SteamAppId=730\0")
            self.watch.changed(20)
            self.assertIsNone(self.watch.due(20 + w.QUIET, game=lambda: running(proc=proc)))
            self.assertEqual(self.watch.wait(20 + w.QUIET), w.GAME_LOOK)
            (steam / "environ").write_bytes(b"")
            self.assertEqual(self.watch.due(20 + w.QUIET + w.GAME_LOOK, game=lambda: running(proc=proc)), "picture")

    def test_the_test_is_monet_rests(self):
        test = w.game_test()
        self.assertEqual((test.func.__module__, test.func.__name__), ("monet_rest", "game_running"))
        with tempfile.TemporaryDirectory() as folder:
            proc = Path(folder)
            (proc / "4242").mkdir()
            (proc / "4242/comm").write_text("wineserver\n")
            self.assertTrue(w.game_test()(proc=proc))
            (proc / "4242/comm").write_text("kate\n")
            (proc / "4242/environ").write_bytes(b"HOME=/home/me\0")
            self.assertFalse(w.game_test()(proc=proc))
        with patch.object(w, "load", side_effect=FileNotFoundError):
            self.assertFalse(w.game_test()())  # Not installed beside it: pictures as before.


def frame(app, ident, pid=7, **extra):
    return dict({"app": app, "id": ident, "pid": pid, "rect": {"x": 10, "y": 20, "width": 800, "height": 600},
                 "area": {"x": 0, "y": 0, "width": 1920, "height": 1080}, "screen": "DP-1"}, **extra)


class WorkCheckpoint(unittest.TestCase):
    def picture(self, watch, now, windows, groups):
        quick = Mock()
        quick.capture_work.return_value = {"apps": [ZEN], "windows": windows, "groups": {ZEN: groups}}
        with patch.object(w.time, "monotonic", return_value=now), patch.object(w.time, "sleep", side_effect=AssertionError):
            w.picture(quick, watch, "boot:1", now)
        quick.save_work.assert_called_once_with(quick.capture_work.return_value)

    def test_one_delayed_zen_save_gets_one_followup_without_another_desktop_event(self):
        windows = [frame(ZEN, "one")]
        for groups in ([], [{"browser": {"mode": "native", "windows": 2}, "windows": windows}]):
            with self.subTest(groups=groups):
                watch = w.Watch(0)
                self.picture(watch, 3, windows, groups)
                self.assertEqual(watch.wait(3), 16)
                self.assertIsNone(watch.due(18.9))
                self.assertEqual(watch.due(19), "picture")
                self.picture(watch, 19, windows, groups)  # Still unavailable.
                self.assertIsNone(watch.wait(19))
                watch.changed(22)
                self.picture(watch, 25, windows, groups)
                self.assertIsNone(watch.wait(25))  # No retry loop on each new focus.
                self.picture(watch, 28, [frame(ZEN, "other")], [])
                self.assertEqual(watch.wait(28), 16)

    def test_unwritten_second_zen_profile_settles_without_polling_private_or_ready_profiles(self):
        home, work = frame(ZEN, "home", 7), frame(ZEN, "work", 8)
        complete = {"browser": {"mode": "native", "windows": 1}, "windows": [home]}
        unknown = {"browser": {"mode": "skip"}, "windows": [work]}
        watch = w.Watch(0)
        self.picture(watch, 3, [home, work], [complete, unknown])
        self.assertEqual(watch.wait(3), 16)
        self.picture(watch, 9, [work, home], [unknown, complete])
        self.assertEqual(watch.wait(9), 10)  # A focus change cannot postpone verification.
        self.picture(watch, 12, [home, work], [complete, dict(complete, windows=[work])])
        self.assertIsNone(watch.wait(12))
        self.picture(watch, 15, [work], [dict(unknown, browser={"mode": "skip", "private": True})])
        self.assertIsNone(watch.wait(15))

    def test_zen_followup_respects_lock_gaming_logout_and_disabling_reopen(self):
        watch = w.Watch(0)
        self.picture(watch, 3, [frame(ZEN, "one")], [])
        watch.lock(True)
        self.assertIsNone(watch.due(20))
        self.assertIsNone(watch.wait(20))
        watch.lock(False)
        self.assertIsNone(watch.due(21, game=lambda: True))
        self.assertEqual(watch.wait(21), w.GAME_LOOK)
        self.assertEqual(watch.due(21 + w.GAME_LOOK), "picture")
        watch.leave("logout")
        self.assertIsNone(watch.due(40))
        self.assertIsNone(watch.wait(40))
        watch = w.Watch(0)
        self.picture(watch, 3, [frame(ZEN, "one")], [])
        self.assertIsNone(watch.due(19, enabled=False))
        self.assertIsNone(watch.wait(19))
        self.assertIsNone(watch.due(20))

    def test_slow_desktop_reply_does_not_consume_followup_or_stop_document_refreshes(self):
        windows = [frame(ZEN, "one")]
        quick = Mock()
        quick.capture_work.return_value = {"apps": [ZEN, KATE], "windows": windows}
        watch = w.Watch(0)
        with patch.object(w.time, "monotonic", side_effect=[3, 20, 21]):
            w.picture(quick, watch, "boot:1", 3)
            self.assertEqual(watch.wait(3), 16)
            watch.changed(15)
            w.picture(quick, watch, "boot:1", 18)  # Started before and finished after the deadline.
            self.assertEqual(watch.due(20), "picture")
            w.picture(quick, watch, "boot:1", 20)
        self.assertEqual(watch.wait(21), w.REFRESH)
        self.assertEqual(watch.due(21 + w.REFRESH), "picture")

    def test_a_real_checkpoint_lock_keeps_later_closes_while_waiting_for_a_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "work.json"
            saved = dict(version=4, session="boot:2", apps=[KATE],
                         windows=[frame(KATE, ident) for ident in ("one", "two", "three")])
            r.atomic_write(path, saved)
            quick = Mock()
            quick.trim_work.side_effect = lambda closed, session: r.trim_work(path, closed, session)
            watch = w.Watch(0)
            watch.pictured(0, watch.taken(), [KATE])
            watch.window_closed("one", 1)
            self.assertEqual(watch.due(5, game=lambda: True), "trim")
            with r.restore_lock(path):
                w.trim(quick, watch, "boot:2")
                self.assertEqual(watch.wait(5), 0.2)
                self.assertEqual(r.read_state(path), saved)
                watch.window_closed("two", 5.1)
                watch.leave("shutdown")
                watch.window_closed("three", 5.12)
            self.assertEqual(watch.due(5.3), "trim")
            w.trim(quick, watch, "boot:2")
            self.assertFalse(watch.closed)
            self.assertIsNone(watch.wait(5.3))
            self.assertEqual(r.read_state(path)["windows"], [frame(KATE, "three")])

    def test_a_picture_never_waits_for_apps_and_names_its_sign_in(self):
        with patch.object(r.time, "sleep") as sleep, patch.object(r, "editor_documents", return_value=[]), \
                patch.object(r.editor_helper(), "capture", return_value=None):
            saved = r.work_checkpoint([KATE, "a.desktop"], [frame(KATE, "k"), frame("a.desktop", "a")],
                                      {"desktop": {"id": "d"}}, "boot:3")
        sleep.assert_not_called()
        self.assertEqual((saved["version"], saved["kind"], saved["session"]), (4, "work", "boot:3"))
        self.assertEqual([f["id"] for f in saved["windows"]], ["k", "a"])
        self.assertFalse(r.usable(saved, time.time(), "boot", 1))  # Not this sign-in's to reopen.

    def test_a_browser_without_its_own_session_yet_opens_as_from_the_menu(self):
        browser = r.browser_helper()
        with patch.object(browser, "capture", return_value={"mode": "skip"}), \
                patch.object(r, "browser_private", return_value=False):
            saved = r.work_checkpoint([ZEN], [frame(ZEN, "z")], None, "s")
        self.assertNotIn(ZEN, saved.get("groups", {}))
        self.assertNotIn("browser", saved)
        with patch.object(browser, "capture", return_value={"mode": "skip"}), \
                patch.object(r, "browser_private", return_value=True):
            saved = r.work_checkpoint([ZEN], [frame(ZEN, "z")], None, "s")
        self.assertEqual(saved["groups"][ZEN][0]["browser"], {"mode": "skip", "private": True})

    def test_windows_closed_just_before_a_restart_stay_closed(self):
        saved = {"version": 4, "apps": [KATE, FILES, "tray.desktop", "a.desktop"],
                 "windows": [frame(KATE, "k1"), frame(KATE, "k2"), frame(FILES, "f"), frame("a.desktop", "a")],
                 "documents": {"a.desktop": ["/x"]},
                 "groups": {KATE: [{"editor_windows": [{"id": "k1", "editor": None}, {"id": "k2", "editor": None}],
                                    "windows": [frame(KATE, "k1"), frame(KATE, "k2")]}],
                            FILES: [{"files": {"tabs": []}, "windows": [frame(FILES, "f")]}]}}
        self.assertFalse(r.trim_closed(saved, {"never-saved"}))
        self.assertTrue(r.trim_closed(saved, {"k2", "f", "a"}))
        self.assertEqual(saved["apps"], [KATE, "tray.desktop"])
        self.assertEqual([f["id"] for f in saved["windows"]], ["k1"])
        self.assertEqual(saved["groups"][KATE][0]["editor_windows"], [{"id": "k1", "editor": None}])
        self.assertNotIn(FILES, saved["groups"])
        self.assertEqual(saved["documents"], {})

    def test_browser_close_only_counts_known_normal_windows(self):
        windows = [frame(ZEN, ident) for ident in ("one", "two", "three")]
        for expected in (2, 3, 4):
            with self.subTest(normal_windows=expected):
                group = {"windows": windows, "browser": {"mode": "native", "windows": expected}}
                saved = {"version": 4, "apps": [ZEN], "windows": windows, "groups": {ZEN: [group]}}
                self.assertTrue(r.trim_closed(saved, {"three"}))
                self.assertFalse(r.trim_closed(saved, {"three"}))
                self.assertEqual(group["browser"]["windows"], 2 if expected == 3 else expected)
                self.assertTrue(r.trim_closed(saved, {"two"}))
                self.assertEqual(group["browser"]["windows"], 1 if expected == 3 else expected)

    def test_the_off_switch_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            live, back, off = Path(tmp) / "work.json", Path(tmp) / "work-return.json", Path(tmp) / "off"
            off.touch()
            self.assertFalse(r.save_work(live, back, {"version": 4, "session": "s", "apps": []}, off))
            self.assertFalse(live.exists())

    def test_logout_updates_exact_windows_without_losing_missing_windows_or_documents(self):
        with tempfile.TemporaryDirectory() as tmp:
            live, off = Path(tmp) / "work.json", Path(tmp) / "off"
            one, two = frame(KATE, "1"), frame(KATE, "2")
            group = {"windows": [one, two], "editor": {"documents": ["/test.txt"]}}
            r.atomic_write(live, {"version": 4, "session": "s", "windows": [one, two],
                                  "groups": {KATE: [group]}})
            moved = dict(one, fullscreen=True, rect={"x": 0, "y": 0, "width": 1920, "height": 1080})
            r.refresh_work_frames(live, "s", [moved, frame(FILES, "3")], off)
            saved = r.read_state(live)
            self.assertEqual(saved["windows"], [moved, two])
            self.assertEqual(saved["groups"][KATE], [dict(group, windows=[moved, two])])


@unittest.skipIf(os.name == "nt", "Linux advisory lock")
class OncePerSignIn(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        self.live, self.back, self.off = folder / "work.json", folder / "work-return.json", folder / "off"
        self.saved = {"version": 4, "kind": "work", "id": "a" * 32, "time": 100, "boot": "old", "session": "old:2",
                      "apps": ["a.desktop", "b.desktop"], "windows": [frame("a.desktop", "old-a")], "done": []}
        for owner, name, value in ((r, "boot_id", "new"), (r, "window_snapshot", []),
                                   (r.time, "time", 200), (r.time, "sleep", None)):
            p = patch.object(owner, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_the_next_sign_in_takes_the_work_once(self):
        r.atomic_write(self.live, self.saved)
        self.assertFalse(r.hand_over(self.live, self.back, "old:2"))  # Still this sign-in's own.
        self.assertTrue(self.live.exists())
        self.assertTrue(r.hand_over(self.live, self.back, "new:3"))
        self.assertFalse(self.live.exists())
        handed = r.read_state(self.back)
        self.assertEqual(handed["handed"]["session"], "new:3")
        self.assertTrue(r.usable(handed, 300, "new", 1))
        self.assertFalse(r.hand_over(self.live, self.back, "new:3"))

    def test_a_sign_out_on_the_same_boot_also_hands_over(self):
        r.atomic_write(self.live, dict(self.saved, boot="new", session="new:2"))
        self.assertTrue(r.hand_over(self.live, self.back, "new:4"))
        status = r.return_status(self.back, self.off)
        self.assertTrue(status["available"])  # Not mistaken for a cancelled switch.

    def test_interrupted_handoff_does_not_replay_a_started_or_manual_return(self):
        pending = dict(self.saved, handed={"session": "new:3", "time": 110})
        for update in ({"automatic": True}, {"done": ["a.desktop"]}, {"handed": {"session": ":3"}},
                       {"return": r.initial_return(pending)}, {"kind": "other"}):
            with self.subTest(field=next(iter(update))):
                previous = dict(pending, **update)
                r.atomic_write(self.back, previous)
                self.assertFalse(r.hand_over(self.live, self.back, "next:4"))
                self.assertEqual(r.read_state(self.back), previous)
        r.atomic_write(self.back, pending)
        self.assertFalse(r.hand_over(self.live, self.back, "new:4"))  # Other session may still be active.
        r.atomic_write(r.return_path(self.back), r.initial_return(pending))
        self.assertFalse(r.hand_over(self.live, self.back, "next:4"))
        r.return_path(self.back).unlink()
        self.live.write_text("{")  # An unreadable current picture is not an absent one.
        self.assertFalse(r.hand_over(self.live, self.back, "next:4"))
        self.assertEqual(r.read_state(self.back), pending)

    def test_failed_publication_leaves_a_single_retryable_picture(self):
        r.atomic_write(self.live, self.saved)
        replace = os.replace

        def interrupted(source, target):
            if target == self.back:
                raise OSError("sign-in interrupted")
            return replace(source, target)
        with patch.object(os, "replace", interrupted), self.assertRaises(OSError):
            r.hand_over(self.live, self.back, "new:3")
        self.assertFalse(self.back.exists())
        self.assertEqual(r.read_state(self.live)["apps"], self.saved["apps"])
        self.assertTrue(r.hand_over(self.live, self.back, "new:3"))
        self.assertFalse(self.live.exists())
        self.assertEqual(r.read_state(self.back)["apps"], self.saved["apps"])
        self.assertFalse(r.hand_over(self.live, self.back, "new:3"))

    def test_interruption_after_publication_leaves_no_duplicate_to_replay(self):
        r.atomic_write(self.live, self.saved)
        replace = os.replace

        def interrupted(source, target):
            replace(source, target)
            if target == self.back:
                raise OSError("sign-in interrupted")

        with patch.object(os, "replace", interrupted), self.assertRaises(OSError):
            r.hand_over(self.live, self.back, "new:3")
        self.assertEqual(r.read_state(self.back)["apps"], self.saved["apps"])
        self.assertFalse(self.live.exists())
        self.assertFalse(r.hand_over(self.live, self.back, "new:3"))

    def test_a_new_picture_never_replaces_unreopened_work(self):
        r.atomic_write(self.live, self.saved)
        mine = dict(self.saved, session="new:3", apps=["c.desktop"], id="b" * 32)
        self.assertTrue(r.save_work(self.live, self.back, mine, self.off))
        self.assertEqual(r.read_state(self.back)["apps"], ["a.desktop", "b.desktop"])
        self.assertEqual(r.read_state(self.live)["apps"], ["c.desktop"])
        self.assertFalse(r.save_work(self.live, self.back, dict(mine, id="c" * 32, time=999), self.off))  # Same picture.

    def test_reopens_once_and_not_an_app_that_started_anyway(self):
        r.atomic_write(self.back, dict(self.saved, handed={"session": "new:3"}))
        r.window_snapshot.side_effect = [[{"app": "b.desktop", "id": "b-already"}],
                                         [{"app": "b.desktop", "id": "b-already"}, frame("a.desktop", "new-a")],
                                         [{"app": "b.desktop", "id": "b-already"}, frame("a.desktop", "new-a")]] + [[]] * 200
        launch = Mock()
        with patch.object(r, "place_windows", return_value=[]) as place:
            started = r.restore(self.back, self.off, lambda: ["b.desktop"], lambda _: True, launch)
        self.assertEqual(started, ["a.desktop"])
        self.assertEqual([c.args[0] for c in launch.call_args_list], ["a.desktop"])
        place.assert_called()
        self.assertFalse(self.back.exists())
        r.window_snapshot.side_effect = None
        self.assertEqual(r.restore(self.back, self.off, lambda: [], lambda _: True, launch), [])
        launch.assert_called_once()

    def test_slow_apps_after_a_start_still_get_their_place(self):
        r.atomic_write(self.back, dict(self.saved, apps=["a.desktop"], handed={"session": "new:3"}))
        clock = [0.0]
        def sleep(seconds):
            clock[0] += seconds
        def snapshot():
            return [frame("a.desktop", "new-a")] if clock[0] > 20 else []
        r.window_snapshot.side_effect = snapshot
        with patch.object(r.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(r.time, "sleep", side_effect=sleep), \
                patch.object(r, "place_windows", return_value=[]) as place:
            self.assertEqual(r.restore(self.back, self.off, lambda: [], lambda _: True, Mock()), ["a.desktop"])
        place.assert_called()

    def test_a_browser_whose_session_cant_be_confirmed_opens_normally(self):
        state = {"mode": "native", "profile": "work", "session": 1, "updated": 1, "windows": 2, "tabs": 4}
        r.atomic_write(self.back, dict(self.saved, apps=[ZEN], windows=[frame(ZEN, "z")], handed={"session": "new:3"},
                                       groups={ZEN: [{"browser": state, "windows": [frame(ZEN, "z")]}]}))
        browser = r.browser_helper()
        r.window_snapshot.side_effect = [[], [frame(ZEN, "new-z")], [frame(ZEN, "new-z")]] + [[]] * 200
        launch = Mock()
        with patch.object(browser, "valid", return_value=True), patch.object(browser, "prepare", return_value=None), \
                patch.object(r, "place_windows", return_value=[]):
            self.assertEqual(r.restore(self.back, self.off, lambda: [], lambda _: True, launch), [ZEN])
        launch.assert_called_once_with(ZEN)
        self.assertEqual(r.read_return(self.back)["items"][ZEN]["status"], "opened")

    def test_closing_one_zen_window_before_logout_keeps_both_profiles_on_return(self):
        browser = r.browser_helper()
        root = Path(self.temp.name) / "profiles"
        windows = [frame(ZEN, name, pid) for name, pid in (("work", 10), ("closed", 10), ("home", 20))]
        groups = []
        for name, pid in (("work", 10), ("home", 20)):
            own = [w for w in windows if w["pid"] == pid]
            state = {"mode": "native", "profile": name, "session": pid, "updated": 10,
                     "windows": len(own), "tabs": len(own)}
            groups.append({"browser": state, "windows": own})
            folder = root / name
            (folder / "sessionstore-backups").mkdir(parents=True)
            (folder / "sessionstore.jsonlz4").touch()
            (folder / "sessionstore-backups/recovery.jsonlz4").touch()
        r.atomic_write(self.live, dict(self.saved, apps=[ZEN], windows=windows, groups={ZEN: groups}))
        self.assertTrue(r.trim_work(self.live, {"closed"}, "old:2"))
        self.assertTrue(r.hand_over(self.live, self.back, "new:1"))
        owners = {}
        def session(path):
            name = path.relative_to(root).parts[0]
            return {"session": {"startTime": 10 if name == "work" else 20, "lastUpdate": 11},
                    "windows": [{"tabs": [{"entries": [{"url": "about:blank#" + name}]}]}]}
        def start(state):
            name = state["profile"]
            owners[name] = 50 + len(owners)
            return owners[name]
        r.window_snapshot.side_effect = lambda: [frame(ZEN, name, pid) for name, pid in owners.items()]
        launch = Mock()
        with patch.object(browser, "root", return_value=root), patch.object(browser, "owner", side_effect=owners.get), \
                patch.object(browser, "read_session", side_effect=session), patch.object(browser, "process_start", return_value=200), \
                patch.object(browser, "launch", side_effect=start) as native, patch.object(r, "place_windows", return_value=[]):
            self.assertEqual(r.restore(self.back, self.off, lambda: [], lambda _: True, launch), [ZEN])
            self.assertEqual([call.args[0]["profile"] for call in native.call_args_list], ["work", "home"])
            self.assertEqual(r.read_return(self.back)["items"][ZEN]["status"], "browser-restored")
            launch.assert_not_called()

    def test_closing_the_last_normal_profile_cannot_reopen_a_skipped_private_profile(self):
        browser = r.browser_helper()
        normal, private = frame(ZEN, "normal", 10), frame(ZEN, "private", 20)
        regular = {"mode": "native", "profile": "work", "session": 1, "updated": 1, "windows": 1, "tabs": 1}
        with patch.object(browser, "capture", side_effect=[regular, {"mode": "skip"}]), \
                patch.object(browser, "valid", side_effect=lambda state: state.get("mode") == "native"):
            saved = r.work_checkpoint([ZEN], [normal, private], None, "old:2")
            r.atomic_write(self.live, saved)
            self.assertTrue(r.trim_work(self.live, {"normal"}, "old:2"))
            self.assertTrue(r.hand_over(self.live, self.back, "new:1"))
            launch = Mock(return_value=False)
            r.restore(self.back, self.off, lambda: [], lambda _: True, launch)
            launch.assert_not_called()
            self.assertEqual(r.read_return(self.back)["items"][ZEN]["status"], "browser-skipped")

    def test_one_frame_left_in_mixed_zen_profile_cannot_supply_a_private_placement(self):
        browser = r.browser_helper()
        frames = [frame(ZEN, "one"), frame(ZEN, "two", minimized=True)]
        state = {"mode": "native", "profile": "work", "session": 1, "updated": 1, "windows": 1, "tabs": 1}
        for expected in ({"windows": 1, "digest": "saved"}, None):
            with self.subTest(native=bool(expected)):
                r.atomic_write(self.live, dict(self.saved, apps=[ZEN], windows=frames,
                                               groups={ZEN: [{"browser": state, "windows": frames}]}))
                self.assertTrue(r.trim_work(self.live, {"one"}, "old:2"))
                self.assertTrue(r.hand_over(self.live, self.back, "new:1"))
                r.window_snapshot.side_effect = [[], *[[frame(ZEN, "new", 42)]] * 4]
                with patch.object(browser, "valid", return_value=True), patch.object(browser, "owner", return_value=None), \
                        patch.object(browser, "prepare", return_value=expected), patch.object(browser, "launch", return_value=42), \
                        patch.object(browser, "profile_path", return_value=Path(self.temp.name)), \
                        patch.object(browser, "process_start", return_value=200), patch.object(browser, "ready", return_value=(42, True)), \
                        patch.object(r, "place_windows", return_value=[]) as place:
                    self.assertEqual(r.restore(self.back, self.off, lambda: [], lambda _: True, Mock()), [ZEN])
                    place.assert_not_called()

    def test_retry_uses_the_running_browser_receipt_when_zen_consumed_its_startup_file(self):
        state = {"mode": "native", "profile": "work", "session": 1, "updated": 1, "windows": 2, "tabs": 4}
        receipt = {"boot": "new", "started": 180, "expected": {"windows": 2, "digest": "expected"}}
        group = {"browser": state, "browser_launch": receipt, "status": "unconfirmed"}
        saved = dict(self.saved, apps=[ZEN], handed={"session": "new:3"}, groups={ZEN: [group]})
        r.atomic_write(self.back, saved)
        browser = r.browser_helper()
        r.window_snapshot.return_value = [dict(frame(ZEN, "one"), pid=42)]
        launch = Mock()
        with patch.object(browser, "valid", return_value=True), patch.object(browser, "prepare", return_value=None), \
                patch.object(browser, "owner", return_value=42), patch.object(browser, "launch") as start, \
                patch.object(browser, "ready", return_value=(42, True)), patch.object(browser, "native_enabled", return_value=True), \
                patch.object(browser, "profile_path", return_value=Path(self.temp.name)):
            self.assertEqual(r.restore(self.back, self.off, lambda: [ZEN], lambda _: True, launch, selected=ZEN), [])
            self.assertEqual(r.read_return(self.back)["items"][ZEN]["status"], "unconfirmed")
            r.window_snapshot.return_value.append(dict(frame(ZEN, "two"), pid=42))
            self.assertEqual(r.restore(self.back, self.off, lambda: [ZEN], lambda _: True, launch, selected=ZEN), [ZEN])
            self.assertEqual(r.read_return(self.back)["items"][ZEN]["status"], "browser-restored")
            launch.assert_not_called()
            start.assert_not_called()

    def test_private_browsing_stays_closed(self):
        r.atomic_write(self.back, dict(self.saved, apps=[ZEN], windows=[frame(ZEN, "z")], handed={"session": "new:3"},
                                       groups={ZEN: [{"browser": {"mode": "skip", "private": True},
                                                      "windows": [frame(ZEN, "z")]}]}))
        launch = Mock()
        r.restore(self.back, self.off, lambda: [], lambda _: True, launch)
        launch.assert_not_called()
        self.assertEqual(r.read_return(self.back)["items"][ZEN]["status"], "browser-skipped")

    def test_a_trip_that_ended_the_session_owns_its_return(self):
        trip = {"version": 3, "boot": "old", "time": 100}
        self.assertTrue(r.trip_owns_return(trip, {"boot": "old", "time": 150}))
        for work, owner in (({"boot": "other", "time": 150}, trip), ({"boot": "old", "time": 1000}, trip),
                            ({"boot": "old", "time": 150}, dict(trip, cancelled_boot="old")),
                            ({"boot": "old", "time": 150}, dict(trip, version=2))):
            self.assertFalse(r.trip_owns_return(owner, work))


class ScreensAcrossChanges(unittest.TestCase):
    """A window goes back to its monitor even on another port, and stays reachable without it."""
    LEFT = {"x": 0, "y": 0, "width": 1920, "height": 1080}
    RIGHT = {"x": 1920, "y": 0, "width": 2560, "height": 1440}

    def output(self, port, model, serial, area):
        return {"name": port, "area": area, "display": {"name": port, "maker": "Dell", "model": model, "serial": serial}}

    def test_the_same_monitor_on_another_port_wins_over_the_old_port(self):
        saved = {"screen": "DP-1", "display": {"name": "DP-1", "maker": "Dell", "model": "U2723", "serial": "A1"}}
        outputs = [self.output("DP-1", "P2419", "B2", self.LEFT), self.output("HDMI-A-1", "U2723", "A1", self.RIGHT)]
        self.assertEqual(r.matching_output(saved, outputs)["name"], "HDMI-A-1")

    def test_two_identical_monitors_without_serials_go_by_port(self):
        saved = {"screen": "DP-2", "display": {"maker": "Dell", "model": "P2419", "serial": ""}}
        outputs = [self.output("DP-1", "P2419", "", self.LEFT), self.output("DP-2", "P2419", "", self.RIGHT)]
        self.assertEqual(r.matching_output(saved, outputs)["name"], "DP-2")
        self.assertEqual(r.matching_output(dict(saved, screen="DP-9"), outputs), {})

    def test_an_unplugged_monitor_leaves_the_window_where_it_opened(self):
        saved = {"screen": "DP-3", "display": {"maker": "LG", "model": "27GL", "serial": "Z"}}
        self.assertEqual(r.matching_output(saved, [self.output("DP-3", "U2723", "A1", self.LEFT)]), {})

    def test_same_model_on_the_old_port_cannot_override_a_conflicting_serial(self):
        saved = {"screen": "DP-1", "display": {"maker": "Dell", "model": "U2723", "serial": "A1"}}
        other = self.output("DP-1", "U2723", "B2", self.RIGHT)
        self.assertEqual(r.matching_output(saved, [other]), {})
        self.assertEqual(r.matching_output(saved, [dict(other, name="DP-2")]), {})
        unknown = self.output("DP-1", "U2723", "", self.RIGHT)
        self.assertEqual(r.matching_output(saved, [unknown]), unknown)

    def test_checkpoints_from_before_monitor_names_still_go_by_port(self):
        self.assertEqual(r.matching_output({"screen": "DP-1"}, [self.output("DP-1", "U2723", "A1", self.RIGHT)])["area"],
                         self.RIGHT)

    def test_placement_uses_the_moved_monitors_area(self):
        saved = frame("a.desktop", "old", rect={"x": 2020, "y": 100, "width": 800, "height": 600}, area=self.RIGHT,
                      screen="DP-1", display={"maker": "Dell", "model": "U2723", "serial": "A1"})
        outputs = [self.output("DP-1", "P2419", "B2", self.LEFT),
                   self.output("HDMI-A-1", "U2723", "A1", {"x": 1920, "y": 40, "width": 2560, "height": 1400})]
        current = [{"app": "a.desktop", "id": "new", "area": self.LEFT, "outputs": outputs}]
        with patch.object(r, "kwin_script", return_value=["new"]) as script:
            r.place_windows([saved], current, set())
        places = json.loads(script.call_args.args[0].split(";", 1)[0].removeprefix("const places = "))
        self.assertEqual(places[0]["rect"], {"x": 2020, "y": 140, "width": 800, "height": 600})


class KWinScripts(unittest.TestCase):
    """The capture and placement JavaScript itself, in Qt's engine with a pretend KWin."""

    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtCore import QCoreApplication
            from PySide6.QtQml import QJSEngine
        except ImportError:
            raise unittest.SkipTest("Qt JavaScript engine required")
        cls.app = qt_app()
        cls.Engine = QJSEngine

    def setUp(self):
        self.engine = self.Engine()
        self.evaluate(r"""
        var KWin = {MaximizeArea: 2};
        var desks = [{id:"work", name:"Work"}, {id:"play", name:"Play"}];
        var screens = [
            {name:"DP-1", manufacturer:"Dell", model:"P2419", serialNumber:"B2", area:{x:0,y:0,width:1920,height:1080}},
            {name:"HDMI-A-1", manufacturer:"Dell", model:"U2723", serialNumber:"A1", area:{x:1920,y:0,width:2560,height:1440}}];
        var frames = [{internalId:"{one}", desktopFileName:"org.kde.kate", normalWindow:true, skipTaskbar:false,
            transient:false, pid:5, windowRole:"", output:screens[1], desktops:[desks[1]], onAllDesktops:false,
            keepAbove:false, keepBelow:false, minimized:false, fullScreen:false, active:true, stackingOrder:3,
            frameGeometry:{x:2000,y:50,width:900,height:700}, setMaximize:function(h,v){this.maximized=h&&v;}}];
        var workspace = {desktops:desks, currentDesktop:desks[0], currentActivity:"main", cursorPos:{x:1,y:2},
            screens:screens, windowList:()=>frames,
            clientArea:(kind, o) => (o.output || o).area};
        var result; function reply(v) { result = v; }
        """ + r.WINDOWS_JS)

    def evaluate(self, code):
        result = self.engine.evaluate(code)
        self.assertFalse(result.isError(), result.toString())
        return result

    def value(self, expression):
        return json.loads(self.evaluate("JSON.stringify(" + expression + ")").toString())

    def test_fusion_prefers_this_desktop_even_when_xwayland_has_one_desktop(self):
        quick = Mock()
        def run(script):
            self.evaluate("workspace.activeWindow=null; result=null; (function() {" + script + "})()")
            return self.value("result")

        quick.resume_helper.return_value.kwin_script.side_effect = run
        self.evaluate("""
        function design(name, desktop) {
            return {name, pid:123, normalWindow:true, resourceClass:"steam_proton",
                    desktopFileName:"monet-autodesk-fusion", desktops:[desktop]};
        }
        var local=design("A",desks[0]), near=design("B",desks[0]), far=design("C",desks[1]);
        var game=design("game",desks[0]), popup=design("popup",desks[0]);
        var other=design("other",desks[0]);
        game.pid=456; popup.transient=true; other.desktopFileName="custom";
        near.minimized=true;
        workspace.stackingOrder=[local,near,far,game,popup,other];
        """)
        with patch.object(w, "possible_fusion", return_value=True):
            self.assertEqual(w.activate_fusion(quick, "123"), 1)
            self.assertEqual(self.value("workspace.activeWindow.name"), "A")
            self.evaluate("near.pid=789; near.minimized=false")
            self.assertEqual(w.activate_fusion(quick, "123 789"), 1)
            self.assertEqual(self.value("workspace.activeWindow.name"), "B")
            self.evaluate("near.pid=123; near.minimized=true")
            self.evaluate("local.minimized=true")
            self.assertEqual(w.activate_fusion(quick, "123"), 1)
            self.assertEqual(self.value("[workspace.activeWindow.name,near.minimized]"), ["B", False])
            self.evaluate("workspace.currentDesktop={id:'third'}")
            self.assertEqual(w.activate_fusion(quick, "123"), -1)
            self.assertIsNone(self.value("workspace.activeWindow"))
            self.evaluate("far.deleted=true")
            self.assertEqual(w.activate_fusion(quick, "123"), 1)
            self.assertEqual(self.value("workspace.activeWindow.name"), "B")
            self.evaluate("near.deleted=local.deleted=true")
            self.assertEqual(w.activate_fusion(quick, "123"), 0)
            self.assertIsNone(self.value("workspace.activeWindow"))

    def test_capture_names_the_monitor_and_nothing_a_window_shows(self):
        self.evaluate("reply(windows().map(capture));")
        captured = self.value("result")[0]
        self.assertEqual(captured["display"], {"name": "HDMI-A-1", "maker": "Dell", "model": "U2723", "serial": "A1"})
        self.assertEqual([o["display"]["model"] for o in captured["outputs"]], ["P2419", "U2723"])
        self.assertEqual(captured["desktops"], [{"id": "play", "name": "Play"}])
        for private in ("caption", "title", "resourceClass"):
            self.assertNotIn(private, json.dumps(captured))

    def test_spotify_preview_is_captured_under_the_normal_launcher_identity(self):
        for identity in ('org.monet.SpotifyPreview', 'org.monet.SpotifyPreview.desktop', 'com.spotify.Client'):
            self.assertEqual(self.value('appId({desktopFileName:' + json.dumps(identity) + '})'), 'com.spotify.Client.desktop')

    def test_the_captured_window_goes_back_to_its_monitor_on_a_new_port(self):
        self.evaluate("reply(windows().map(capture));")
        old = self.value("result")[0]
        # Next start: the monitors swapped ports; a new Kate window opened on the first screen.
        self.evaluate("""screens[0].name = "HDMI-A-1"; screens[1].name = "DP-1";
            frames[0] = Object.assign({}, frames[0], {internalId:"{two}", output:screens[0], desktops:[desks[0]],
                frameGeometry:{x:100,y:100,width:640,height:480}});""")
        self.evaluate("reply(windows().map(capture));")
        current = self.value("result")
        def script(body):
            self.evaluate(body)
            return self.value("result")
        with patch.object(r, "kwin_script", side_effect=script):
            mapped = r.place_windows([old], current, set())
        self.assertEqual(mapped, [{"old": "{one}", "new": "{two}", "app": KATE}])
        self.assertEqual(self.value("frames[0].frameGeometry"), {"x": 2000, "y": 50, "width": 900, "height": 700})
        self.assertEqual(self.value("frames[0].desktops.map(d => d.id)"), ["play"])


# A stand-in for the parts of KWin's scripting API the Monet Work script uses, as KWin 6.8 has them.
FAKE_KWIN = {
    "qmldir": "module org.kde.kwin\nsingleton Workspace 1.0 Workspace.qml\nDBusCall 1.0 DBusCall.qml\n",
    "Workspace.qml": """pragma Singleton
import QtQml
QtObject {
    property var stackingOrder: []
    property var activeWindow: null
    property var currentDesktop: "one"
    property var calls: []
    property bool listening: true
    property bool workReady: true
    signal windowAdded(var window)
    signal windowRemoved(var window)
    signal windowActivated(var window)
    signal screensChanged()
    signal virtualScreenGeometryChanged()
}
""",
    "DBusCall.qml": """import QtQml
QtObject {
    id: dbus
    property string service
    property string path
    property string dbusInterface
    property string method
    property var arguments: []
    signal finished(var returnValue)
    signal failed()
    function call() {
        if (!Workspace.listening && service === "org.monet.Priority") failed()
        else if (!Workspace.workReady && method === "Identify") failed()
        else Workspace.calls = Workspace.calls.concat([[service, method].concat(dbus.arguments)])
    }
}
""",
}

SCENE = """import QtQuick
import org.kde.kwin

Item {
    id: scene
    property var work: workLoader.item
    property var dp1: ({name: "DP-1"})
    property var dp2: ({name: "DP-2"})
    component FakeWindow: QtObject {
        property int pid: 0
        property string resourceClass: ""
        property string internalId: "{" + pid + "}"
        property string desktopFileName: ""
        property bool normalWindow: true
        property bool managed: false
        property bool dialog: false
        property bool modal: false
        property bool active: false
        signal interactiveMoveResizeFinished()
        signal interactiveMoveResizeStarted()
        signal maximizedAboutToChange(int mode)
        property rect clientGeometry: frameGeometry
        property bool skipTaskbar: false
        property bool deleted: false
        property bool minimized: false
        property bool fullScreen: false
        property bool keepAbove: false
        property bool keepBelow: false
        property bool onAllDesktops: true
        property var desktops: []
        property var output: scene.dp1
        property rect frameGeometry: Qt.rect(0, 0, 800, 600)
        signal maximizedChanged()
    }
    property var zen: FakeWindow { pid: 30; desktopFileName: "app.zen_browser.zen" }
    property var game: FakeWindow { pid: 42; fullScreen: true }
    property var panel: FakeWindow { pid: 7; normalWindow: false }
    Loader {
        id: workLoader
        source: "WORK"
    }
}
"""


@unittest.skipUnless(os.name != "nt", "Qt Quick")
class FrontInKWin(unittest.TestCase):
    """The Monet Work script says which windows are in front (for games first, monet-priority),
    as it changes and only when it has: run as it is, against a stand-in for KWin."""

    def setUp(self):
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtQml import QQmlApplicationEngine
        except ImportError:
            self.skipTest("Qt Quick required")
        qt_app()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        kwin = folder / "imports/org/kde/kwin"
        kwin.mkdir(parents=True)
        for name, text in FAKE_KWIN.items():
            (kwin / name).write_text(text, encoding="utf-8")
        script = ROOT / "linux/share/kwin/scripts/monet-work/contents/ui/main.qml"
        scene = folder / "scene.qml"
        scene.write_text(SCENE.replace("WORK", QUrl.fromLocalFile(str(script)).toString()), encoding="utf-8")
        self.engine = QQmlApplicationEngine()
        self.addCleanup(self.engine.deleteLater)
        self.engine.addImportPath(str(folder / "imports"))
        errors = []
        self.engine.warnings.connect(lambda warnings: errors.extend(w.toString() for w in warnings))
        self.engine.load(QUrl.fromLocalFile(str(scene)))
        self.assertTrue(self.engine.rootObjects(), "\n".join(errors))
        self.scene = self.engine.rootObjects()[0]
        self.assertIsNotNone(self.scene.property("work"), "\n".join(errors))
        self.errors = errors

    def js(self, expression):
        from PySide6.QtQml import QJSValue, QQmlExpression
        expr = QQmlExpression(self.engine.contextForObject(self.scene), self.scene, expression)
        value, _ = expr.evaluate()
        self.assertFalse(expr.hasError(), expr.error().toString())
        return value.toVariant() if isinstance(value, QJSValue) else value

    def said(self, wait=400):
        from PySide6.QtTest import QTest
        QTest.qWait(wait)
        calls = self.js("Workspace.calls")
        self.js("Workspace.calls = []")
        return [json.loads(c[2]) for c in calls if c[:2] == ["org.monet.Priority", "Front"]]

    def test_window_placement_can_use_chatgpts_class_without_a_desktop_id(self):
        self.assertEqual(self.js('scene.work.children[0].key({normalWindow: true, managed: true,'
                                 ' desktopFileName: "", resourceClass: "Chatgpt"})'),
                         "classes/chatgpt")

    def test_only_covered_fusion_tools_follow_stacking_desktops_and_late_identity(self):
        from PySide6.QtTest import QTest

        def updates():
            QTest.qWait(40)
            calls = self.js("Workspace.calls")
            self.js("Workspace.calls = []")
            return [json.loads(c[2].split(" ", 1)[1])[1][0][2] if c[2] else "release" for c in calls
                    if c[:2] == ["org.monet.Work", "FusionPanels"]]

        self.js('''
            scene.zen.managed = true; scene.game.managed = true;
            scene.game.resourceClass = "steam_proton"; scene.game.frameGeometry = Qt.rect(0,40,800,560);
            scene.panel.managed = false; scene.panel.dialog = true;
            scene.panel.internalId = "{tool}"; scene.panel.pid = 42; scene.panel.resourceClass = "steam_proton";
            scene.panel.frameGeometry = Qt.rect(0,80,180,360);
            Workspace.stackingOrder = [scene.game,scene.zen,scene.panel];
            Workspace.stackingOrder.forEach(w=>Workspace.windowAdded(w))''')
        self.assertEqual(updates(), [])  # Proton games have the same class.
        self.js('scene.game.desktopFileName = "monet-autodesk-fusion"')
        self.assertEqual(updates(), [[[0, -40, 800, 600]]])
        self.js('scene.zen.frameGeometry = Qt.rect(100,50,360,360)')
        self.assertEqual(updates(), [[[100, 10, 360, 360]]])
        self.js('scene.zen.frameGeometry = Qt.rect(200,50,360,360)')
        self.assertEqual(updates(), [[]])
        self.js('Workspace.stackingOrder = [scene.zen,scene.game,scene.panel];'
                'scene.zen.frameGeometry = Qt.rect(0,0,800,600); Workspace.windowActivated(scene.game)')
        self.assertEqual(updates(), [])
        self.js('scene.game.onAllDesktops = false; scene.game.desktops = ["two"]')
        self.assertEqual(updates(), [None])
        self.js('Workspace.currentDesktop = "two"')
        self.assertEqual(updates(), [[]])
        self.js('scene.game.minimized = true')
        self.assertEqual(updates(), [None])
        self.js('scene.panel.deleted = true; Workspace.stackingOrder = [scene.zen,scene.game];'
                'Workspace.windowRemoved(scene.panel)')
        self.assertEqual(updates(), ["release"])
        self.assertFalse(self.errors, self.errors)

    def test_fusion_clips_each_design_independently_for_one_or_two_processes(self):
        from PySide6.QtTest import QTest

        def layouts():
            QTest.qWait(40)
            calls = [c[2] for c in self.js("Workspace.calls") if c[1] == "FusionPanels"]
            self.js("Workspace.calls = []")
            return {line.split()[0]: [r[2] for r in json.loads(line.partition(" ")[2])[1]]
                    for line in calls[-1].splitlines()}

        self.js('''
            scene.game.managed = true; scene.zen.managed = true;
            scene.zen.internalId = "{second}"; scene.zen.pid = scene.game.pid;
            scene.zen.desktopFileName = scene.game.desktopFileName = "monet-autodesk-fusion";
            scene.panel.dialog = true; scene.panel.internalId = "{tool}";
            scene.panel.pid = 42; scene.panel.resourceClass = "steam_proton";
            Workspace.stackingOrder = [scene.game,scene.zen,scene.panel];
            Workspace.stackingOrder.forEach(w=>Workspace.windowAdded(w))''')
        self.assertEqual(layouts(), {"42": [[[0, 0, 800, 600]], []]})
        self.js('scene.zen.minimized = true')
        self.assertEqual(layouts(), {"42": [[], None]})
        self.js('scene.zen.pid = 50; scene.zen.minimized = false; Workspace.windowActivated(scene.zen)')
        self.assertEqual(layouts(), {"42": [[[0, 0, 800, 600]]]})
        self.assertFalse(self.errors, self.errors)

    def test_only_unnamed_wine_windows_are_rechecked_when_work_starts_late(self):
        from PySide6.QtTest import QTest
        self.js('Workspace.workReady = false; scene.game.resourceClass = "steam_proton";'
                'Workspace.stackingOrder = [scene.game]; Workspace.windowAdded(scene.game)')
        self.js('Workspace.workReady = true; scene.zen.resourceClass = "steam_proton";'
                'scene.panel.resourceClass = "steam_proton";'
                'Workspace.stackingOrder = [scene.game,scene.zen,scene.panel]')
        QTest.qWait(640)
        requests = [c for c in self.js("Workspace.calls") if c[1] == "Identify"]
        self.assertEqual(requests, [["org.monet.Work", "Identify", "42"]])
        self.assertFalse(self.errors, self.errors)

    def test_only_a_minimized_fusion_window_can_request_quieter_timers(self):
        from PySide6.QtTest import QTest
        self.js('scene.game.resourceClass = "steam_proton"; scene.game.minimized = true;'
                'Workspace.stackingOrder = [scene.game]; Workspace.windowAdded(scene.game)')
        self.assertFalse(self.js("scene.work.isFusion(scene.game)"))
        self.js('scene.game.desktopFileName = "monet-autodesk-fusion.desktop"')
        self.assertTrue(self.js("scene.work.isFusion(scene.game)"))
        self.js("scene.game.minimized = false")
        QTest.qWait(120)
        self.assertFalse(self.js("scene.work.fusionRequested"))
        self.js("scene.game.minimized = true")
        QTest.qWait(5250)
        self.assertTrue(self.js("scene.work.fusionRequested"))
        self.js('scene.zen.desktopFileName = "monet-autodesk-fusion";'
                'Workspace.stackingOrder = [scene.game,scene.zen]; Workspace.windowAdded(scene.zen)')
        def requests():
            return [c[2] for c in self.js("Workspace.calls") if c[1] == "FusionIdle"]
        self.assertEqual(requests(), ["42", ""])
        # A close does not emit another minimizedChanged for the first window.
        self.js('scene.zen.deleted = true; Workspace.stackingOrder = [scene.game];'
                'Workspace.windowRemoved(scene.zen)')
        self.assertFalse(self.js("scene.work.fusionRequested"))
        QTest.qWait(5250)
        self.assertEqual(requests(), ["42", "", "42"])
        self.js('scene.zen.deleted = false; scene.zen.minimized = true; scene.zen.internalId = "{second}"; scene.zen.pid = scene.game.pid;'
                'Workspace.stackingOrder = [scene.game,scene.zen]; Workspace.windowAdded(scene.zen)')
        self.assertEqual(requests(), ["42", "", "42", ""])
        QTest.qWait(5250)
        self.assertEqual(requests()[-1], "42")
        self.js("scene.zen.minimized = false")
        self.assertEqual(requests()[-1], "")
        self.js("scene.zen.pid = 77; scene.zen.minimized = true")
        QTest.qWait(5250)
        self.assertEqual(requests()[-1], "42 77")
        self.js("scene.game.minimized = false")
        self.assertEqual(requests()[-1], "")
        self.assertFalse(self.errors, self.errors)

    def test_idle_request_ends_when_the_window_loses_its_fusion_identity(self):
        from PySide6.QtTest import QTest
        self.js('scene.game.desktopFileName = "monet-autodesk-fusion"; scene.game.minimized = true;'
                'Workspace.stackingOrder = [scene.game]; Workspace.windowAdded(scene.game)')
        QTest.qWait(5250)
        self.js('scene.game.desktopFileName = "other.desktop"; scene.game.minimized = false;'
                'Workspace.windowRemoved(scene.game)')
        self.assertEqual([c[2] for c in self.js("Workspace.calls") if c[1] == "FusionIdle"], ["42", ""])
        self.assertFalse(self.errors, self.errors)

    def test_wine_games_and_fusion_never_share_window_sizes_or_fullscreen(self):
        for desktop, resource, expected in [
                ("", "steam_proton", ""), ("steam_proton.desktop", "STEAM_PROTON", ""),
                ("monet-autodesk-fusion.desktop", "steam_proton", "apps/monet-autodesk-fusion"),
                ("", "Fusion360.exe", "classes/fusion360.exe"),
                ("", "steam_app_730", "classes/steam_app_730")]:
            window = dict(normalWindow=True, managed=True, resourceClass=resource, desktopFileName=desktop)
            self.assertEqual(self.js('scene.work.children[0].key(' + json.dumps(window) + ')'), expected)

    def test_spotify_preview_and_normal_launch_share_window_preferences(self):
        for identity in ('org.monet.SpotifyPreview', 'org.monet.SpotifyPreview.desktop', 'com.spotify.Client'):
            self.assertEqual(self.js('scene.work.children[0].key({normalWindow:true,managed:true,'
                                    'desktopFileName:' + json.dumps(identity) + '})'), 'apps/com.spotify.Client')

    def test_spotify_reuses_preview_geometry_until_a_normal_preference_is_saved(self):
        from PySide6.QtCore import QSettings, QStandardPaths
        path = Path(QStandardPaths.writableLocation(QStandardPaths.ConfigLocation)) / 'monet/window-placements.conf'
        history = QSettings(str(path), QSettings.IniFormat)
        keys = ('apps/org.monet.SpotifyPreview', 'apps/com.spotify.Client')
        original = {key: history.value(key) for key in keys}
        def restore_history():
            for key, value in original.items():
                history.remove(key) if value is None else history.setValue(key, value)
            history.sync()
        self.addCleanup(restore_history)
        record = {'screen': {'name': 'eDP-1'}, 'x': 40, 'y': 60, 'width': 900, 'height': 700}
        history.remove(keys[1])
        history.setValue(keys[0], json.dumps(record))
        history.sync()
        self.assertEqual(self.js('scene.work.children[0].saved("apps/com.spotify.Client")'), record)
        record['width'] = 950
        history.setValue(keys[1], json.dumps(record))
        history.sync()
        self.assertEqual(self.js('scene.work.children[0].saved("apps/com.spotify.Client")'), record)

    def test_whats_in_front_as_it_changes(self):
        self.assertEqual(self.said(), [{"active": 0, "full": []}])  # As it starts.
        self.js("Workspace.windowAdded(scene.panel)")
        self.assertEqual(self.said(), [])  # Nothing changed in front: not said again.
        # The game, full screen, in front.
        self.js("Workspace.stackingOrder = [scene.panel, scene.zen, scene.game]")
        self.js("Workspace.activeWindow = scene.game; Workspace.windowActivated(scene.game)")
        self.assertEqual(self.said(), [{"active": 42, "full": []}])
        # Alt+Tab: the game minimizes itself, Zen in front.
        self.js("Workspace.windowAdded(scene.game); Workspace.windowAdded(scene.zen)")
        self.said()
        self.js("scene.game.minimized = true; Workspace.activeWindow = scene.zen; Workspace.windowActivated(scene.zen)")
        self.assertEqual(self.said(), [{"active": 30, "full": []}])
        # Back, then the game on a screen of its own while Zen is used on the other one.
        self.js("scene.game.minimized = false; scene.game.output = scene.dp2")
        self.assertEqual(self.said(), [{"active": 30, "full": [42]}])
        # Behind Zen on the same screen, it isn't in front.
        self.js("scene.game.output = scene.dp1")
        self.assertEqual(self.said(), [{"active": 30, "full": []}])
        # On another desktop it isn't either; the panel never is.
        self.js("scene.game.output = scene.dp2; scene.game.onAllDesktops = false; scene.game.desktops = ['two']")
        self.assertEqual(self.said(), [])
        self.js("Workspace.activeWindow = scene.panel; Workspace.windowActivated(scene.panel)")
        self.assertEqual(self.said(), [{"active": 0, "full": []}])
        self.assertEqual(self.errors, [])

    def test_said_again_when_games_first_wasnt_listening(self):
        self.said()
        self.js("Workspace.listening = false")  # monet-priority not started yet: KWin's call fails.
        self.js("Workspace.stackingOrder = [scene.game]; Workspace.activeWindow = scene.game; Workspace.windowActivated(scene.game)")
        self.assertEqual(self.said(), [])
        self.js("Workspace.listening = true; Workspace.windowActivated(scene.game)")
        self.assertEqual(self.said(), [{"active": 42, "full": []}])
        self.js("Workspace.windowActivated(scene.game)")
        self.assertEqual(self.said(), [])


@unittest.skipIf(os.name == "nt", "Linux restore lock")
class DesktopReady(unittest.TestCase):
    def test_an_already_ready_desktop_has_no_extra_sleep(self):
        q = quick_helper(); resume = Mock()
        with patch.object(q, "run", return_value="b true\n"), patch.object(q.time, "sleep") as sleep:
            self.assertTrue(q.wait_for_desktop(resume))
        resume.window_snapshot.assert_called_once_with()
        sleep.assert_not_called()

    def test_shell_registration_and_compositor_readiness_both_matter(self):
        q = quick_helper(); resume = Mock()
        resume.window_snapshot.side_effect = [OSError("KWin is starting"), []]
        with patch.object(q, "run", side_effect=["b false", "b true", "b true"]), patch.object(q.time, "sleep") as sleep:
            self.assertTrue(q.wait_for_desktop(resume, tries=3))
        self.assertEqual(resume.window_snapshot.call_count, 2)
        self.assertEqual(sleep.call_count, 2)

    def test_missing_shell_never_starts_compositor_queries_or_reports_ready(self):
        q = quick_helper(); resume = Mock()
        with patch.object(q, "run", return_value=None), patch.object(q.time, "sleep"):
            self.assertFalse(q.wait_for_desktop(resume, tries=2))
        resume.window_snapshot.assert_not_called()


class SignIn(unittest.TestCase):
    """monet-quick trip-apps-again at every sign-in: the trip first, then the last session's work."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        self.q = q = quick_helper()
        state = folder / "state/monet"
        q.TRIP_APPS, q.WORK, q.WORK_RETURN, q.WORK_AGAIN = (state / name for name in (
            "trip-apps.json", "work.json", "work-return.json", "work-again.json"))
        q.TRIP_APPS_OFF, q.CONFIG = folder / "config/monet/trip-apps-off", folder / "config"
        self.launched = []
        for owner, name, value in ((q, "resume_helper", r), (q, "session_key", "new:3"), (q, "running_apps", []),
                                   (q, "entry_by_id", {"Type": "Application"}), (q, "starts_anyway", False),
                                   (q, "run", None), (q, "ok", True), (q, "wait_for_desktop", True),
                                   (r, "boot_id", "new"), (r, "kwin_script", None), (r.time, "sleep", None)):
            p = patch.object(owner, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(q, "launch", side_effect=self.launched.append)
        p.start()
        self.addCleanup(p.stop)
        self.windows = []
        p = patch.object(r, "window_snapshot", side_effect=lambda: [frame(app, "new-" + app) for app in self.launched])
        p.start()
        self.addCleanup(p.stop)
        self.work = {"version": 4, "kind": "work", "id": "a" * 32, "time": int(time.time()), "boot": "old",
                     "session": "old:2", "apps": ["a.desktop", "b.desktop"], "windows": [], "done": []}

    def test_fusion_shortcuts_checked_before_reopening_without_waking_unrelated_accounts(self):
        q = self.q
        q.HOME = Path(self.temp.name)
        q.DATA_HOME = q.HOME / "data"
        script = q.HOME / "fusion.py"
        script.write_text('def repair_shortcuts(home, apps):\n    (apps / "checked").write_text(str(home))\n')
        q.FUSION_HELPER = str(script)
        apps = q.DATA_HOME / "applications"
        apps.mkdir(parents=True)
        checked = apps / "checked"
        with patch.object(q, "reopen_work") as reopen:
            with patch.object(importlib.util, "spec_from_file_location", side_effect=AssertionError):
                q.main(["trip-apps-again"])
                (apps / "monet-autodesk-fusion.desktop").write_text(
                    f'[Desktop Entry]\nExec=/usr/bin/python3 -I "{script}" --open\n')
                q.main(["trip-apps-again"])
            self.assertFalse(checked.exists())
            (apps / "monet-autodesk-identity.desktop").touch()
            reopen.side_effect = lambda: self.assertEqual(checked.read_text(), str(q.HOME))
            q.main(["trip-apps-again"])
            checked.unlink()
            reopen.side_effect = None
            script.unlink()
            q.main(["trip-apps-again"])
            script.write_text("# Older Store without shortcut repair\n")
            q.main(["trip-apps-again"])
            self.assertFalse(checked.exists())
            self.assertEqual(reopen.call_count, 5)

    def test_after_a_restart_the_last_sessions_apps_reopen_once(self):
        r.atomic_write(self.q.WORK, self.work)
        self.assertEqual(self.q.reopen_work(), ["a.desktop", "b.desktop"])
        self.assertEqual(self.q.reopen_work(), [])
        self.assertEqual(self.launched, ["a.desktop", "b.desktop"])
        self.assertTrue(self.q.work_settled("new:3"))
        # Everything back: no summary left behind, no notice.
        self.assertFalse(self.q.WORK_RETURN.exists())
        self.assertFalse(r.return_path(self.q.WORK_RETURN).exists())
        self.q.ok.assert_not_called()

    def test_late_desktop_keeps_work_retryable_before_any_launch(self):
        r.atomic_write(self.q.WORK, self.work)
        self.q.wait_for_desktop.return_value = False
        self.assertEqual(self.q.reopen_work(), [])
        self.assertEqual(self.launched, [])
        pending = r.read_state(self.q.WORK_RETURN)
        self.assertEqual(pending["apps"], self.work["apps"])
        self.assertFalse(pending.get("automatic", False))
        self.q.wait_for_desktop.return_value = True
        self.assertEqual(self.q.reopen_work(), ["a.desktop", "b.desktop"])

    def test_one_missed_desktop_reply_does_not_consume_the_sign_in(self):
        # Plasma was ready, but KWin missed the fuller snapshot just before launch.
        first, second = self.work["apps"]
        r.atomic_write(self.q.WORK, dict(self.work, scene={"activity": "old"}))
        desktop = {"windows": [frame(first, "opened-while-waiting")], "scene": {"activity": "current"}}
        with patch.object(r, "desktop_snapshot", side_effect=[OSError("busy"), desktop]) as capture, \
                patch.object(r, "finish_desktop") as finish:
            self.assertEqual(self.q.reopen_work(), [second])
            self.assertEqual(self.q.reopen_work(), [])
        self.assertEqual(capture.call_count, 2)
        self.assertEqual(self.launched, [second])
        self.assertEqual(finish.call_args.args[1:], (desktop["windows"], desktop["scene"]))
        self.assertFalse(self.q.WORK_RETURN.exists())
        self.q.ok.assert_not_called()

    def test_second_boot_before_desktop_ready_recovers_both_zen_windows_once(self):
        q = self.q
        frames = [frame(ZEN, ident, browserIdentity=ident * 64) for ident in ("a", "b")]
        state = dict(mode="native", profile="work", session=1, updated=1, windows=2, tabs=4)
        r.atomic_write(q.WORK, dict(self.work, apps=[ZEN], windows=frames,
                                    groups={ZEN: [dict(browser=state, windows=frames)]}))
        q.wait_for_desktop.return_value = False
        self.assertEqual(q.reopen_work(), [])
        self.assertFalse(q.WORK.exists())
        self.assertNotIn("automatic", r.read_state(q.WORK_RETURN))
        # A power cut before the desktop came up left no newer live picture.
        r.boot_id.return_value = "next"
        q.session_key.return_value = "next:4"
        q.wait_for_desktop.return_value = True
        fresh = [dict(w, id="new-" + w["id"], pid=42) for w in reversed(frames)]
        browser = Mock()
        browser.launching.return_value = False
        browser.owner.return_value = None
        browser.prepare.return_value = {"windows": 2, "tabs": 4}
        browser.launch.return_value = 42
        browser.process_start.return_value = 1
        browser.readiness.return_value = iter([(42, True), (42, True)])
        r.window_snapshot.side_effect = lambda: fresh if browser.launch.called else []
        with patch.object(r, "browser_helper", return_value=browser), \
                patch.object(r, "place_windows", return_value=[]) as place:
            self.assertEqual(q.reopen_work(), [ZEN])
            self.assertEqual(q.reopen_work(), [])
        browser.launch.assert_called_once_with(state)
        place.assert_called_once_with(frames, fresh, set(), {"a": "new-a", "b": "new-b"})
        self.assertFalse(q.WORK_RETURN.exists())
        self.assertEqual(self.launched, [])

    def test_trip_waits_for_the_desktop_before_launching(self):
        trip = {"version": 2, "id": "b" * 32, "time": int(time.time()), "boot": "old", "apps": ["t.desktop"], "done": []}
        r.atomic_write(self.q.TRIP_APPS, trip)
        self.q.wait_for_desktop.return_value = False
        self.assertEqual(self.q.reopen_work(), [])
        self.assertEqual(self.launched, [])
        self.assertTrue(self.q.TRIP_APPS.exists())
        self.q.wait_for_desktop.return_value = True
        self.assertEqual(self.q.reopen_work(), ["t.desktop"])

    def test_an_app_that_now_starts_by_itself_is_not_opened_twice(self):
        r.atomic_write(self.q.WORK, self.work)
        self.q.starts_anyway.side_effect = lambda app: app == "b.desktop"
        self.assertEqual(self.q.reopen_work(), ["a.desktop"])
        self.assertEqual(self.launched, ["a.desktop"])

    def test_off_means_starting_fresh(self):
        r.atomic_write(self.q.WORK, self.work)
        self.q.set_trip_apps(False)
        self.assertFalse(self.q.WORK.exists())
        self.assertEqual(self.q.reopen_work(), [])
        self.assertEqual(self.launched, [])
        self.assertIsNone(self.q.capture_work("new:3"))
        self.q.set_trip_apps(True)
        self.assertTrue(self.q.ready_state()["apps"])

    def test_kdes_own_restore_chosen_in_kdes_settings_keeps_restarts(self):
        r.atomic_write(self.q.WORK, self.work)
        rc = self.q.CONFIG / "ksmserverrc"
        rc.parent.mkdir(parents=True, exist_ok=True)
        rc.write_text("[General]\nconfirmLogout=false\nloginMode=restorePreviousLogout\n")
        self.assertTrue(self.q.kde_restores())
        self.assertEqual(self.q.reopen_work(), [])
        self.assertEqual(self.launched, [])
        rc.write_text("[General]\nloginMode=emptySession\n")
        self.assertFalse(self.q.kde_restores())

    def test_a_trip_reopens_its_own_apps_and_the_sessions_checkpoint_steps_aside(self):
        r.atomic_write(self.q.WORK, dict(self.work, time=105))
        r.atomic_write(self.q.TRIP_APPS, {"version": 3, "id": "b" * 32, "time": 100, "boot": "old",
                                          "apps": ["a.desktop"], "windows": [], "done": []})
        receipt = Path(self.temp.name) / "trip-return.json"
        r.atomic_write(receipt, {"id": "b" * 32, "boot": "old", "returned_boot": "new"})
        with patch.object(r, "TRIP_RETURN", receipt):
            self.assertEqual(self.q.reopen_work(), ["a.desktop"])
        self.assertEqual(self.launched, ["a.desktop"])
        self.assertFalse(self.q.WORK_RETURN.exists())

    def test_what_couldnt_reopen_is_summarized_with_retry_and_a_word(self):
        r.atomic_write(self.q.WORK, self.work)
        self.q.entry_by_id.side_effect = lambda app: None if app == "b.desktop" else {"Type": "Application"}
        self.q.reopen_work()
        state = self.q.return_status()
        self.assertEqual(state["kind"], "restart")
        items = {item["app"]: item for item in state["items"]}
        self.assertEqual(items["b.desktop"]["status"], "missing-app")
        self.assertTrue(items["b.desktop"]["needsAttention"] and items["b.desktop"]["retry"])
        self.assertFalse(items["a.desktop"]["needsAttention"])
        self.q.ok.assert_called_once()
        self.assertIn("return-notice", self.q.ok.call_args.args)
        # Retry and dismiss find the restart's own checkpoint by its id.
        self.assertEqual(self.q.return_source(state["id"]), self.q.WORK_RETURN)
        self.q.entry_by_id.side_effect = None
        with patch.object(self.q, "return_worker_active", return_value=False):
            self.assertTrue(self.q.retry_return(state["id"], "b.desktop"))
        self.assertTrue(r.clear_return(self.q.return_source(state["id"]), self.q.TRIP_APPS_OFF, state["id"]))

    def test_the_restart_notice_opens_power_and_sleep(self):
        state = {"id": "a" * 32, "available": True, "kind": "restart", "items": [{"needsAttention": True}]}
        with patch.object(self.q, "return_status", return_value=state), \
                patch.object(self.q, "open_settings") as opened:
            self.q.run.return_value = "open"
            self.q.show_return_notice("a" * 32)
        self.assertIn("Some apps didn't reopen", self.q.run.call_args.args)
        opened.assert_called_once_with("power#return")

    def test_restart_notice_rechecks_only_zen_and_honors_a_newer_result(self):
        zen = {"app": ZEN, "status": "unconfirmed", "needsAttention": True}
        state = {"id": "a" * 32, "available": True, "kind": "restart", "items": [zen]}
        with patch.object(self.q, "return_status") as status, patch.object(r, "confirm_browser_return") as confirm:
            status.side_effect = [state, dict(state, available=False)]
            self.q.show_return_notice(state["id"])
            confirm.assert_called_once_with(self.q.WORK_RETURN, self.q.TRIP_APPS_OFF, state["id"], "new:3")
            self.q.run.assert_not_called()
            status.side_effect = [dict(state, items=[zen, {"app": "other.desktop", "needsAttention": True}])]
            self.q.show_return_notice(state["id"])
            self.assertEqual(confirm.call_count, 1)
            self.assertIn("notify-send", self.q.run.call_args.args)

    def test_the_latest_return_is_shown_and_a_trips_id_still_finds_the_trip(self):
        trip = {"version": 3, "id": "b" * 32, "time": 100, "boot": "old", "apps": ["t.desktop"], "done": []}
        r.save_return(self.q.TRIP_APPS, trip, r.initial_return(trip))
        work = dict(self.work, handed={"session": "new:3"})
        later = r.initial_return(work)
        r.save_return(self.q.WORK_RETURN, work, later)
        with patch.object(self.q, "return_worker_active", return_value=False):
            self.assertEqual(self.q.return_status()["id"], "a" * 32)
            self.assertEqual(self.q.return_status("b" * 32)["kind"], "trip")

    def test_the_first_sign_in_with_monets_reopening_brings_back_what_kde_saved(self):
        kde = self.q.TRIP_APPS.parent.parent / "plasmasessionrestorerc"
        kde.parent.mkdir(parents=True, exist_ok=True)
        kde.write_text("[1]\nappId=org.kde.dolphin.desktop\n\n[2]\nappId=steam.desktop\n\n[3]\nappId=bad;id\n")
        self.assertEqual(self.q.reopen_work(), ["org.kde.dolphin.desktop"])
        self.assertEqual(self.q.reopen_work(), [])  # Once only.
        self.assertEqual(self.launched, ["org.kde.dolphin.desktop"])

    def test_a_picture_keeps_monets_rules_for_which_apps_reopen(self):
        snapshot = {"windows": [frame("steam.desktop", "s"), frame("a.desktop", "a"), frame("auto.desktop", "x")],
                    "scene": {"desktop": {"id": "d"}}}
        self.q.starts_anyway.side_effect = lambda app: app == "auto.desktop"
        with patch.object(r, "desktop_snapshot", return_value=snapshot):
            saved = self.q.capture_work("new:3")
        self.assertEqual(saved["apps"], ["a.desktop"])
        self.assertEqual(saved["session"], "new:3")
        self.assertTrue(self.q.save_work(saved))
        self.assertEqual(r.read_state(self.q.WORK)["apps"], ["a.desktop"])
        saved["windows"] = saved["windows"] + [frame("a.desktop", "a2")]
        self.assertTrue(self.q.save_work(saved))
        self.assertTrue(self.q.trim_work({"a2"}, "new:3"))
        self.assertEqual([f["id"] for f in r.read_state(self.q.WORK)["windows"]], ["a"])
        self.assertFalse(self.q.trim_work({"a"}, "another:9"))

    def test_departing_is_only_a_live_switch_on_this_boot(self):
        trip = {"version": 3, "time": time.time(), "boot": "new", "apps": []}
        r.atomic_write(self.q.TRIP_APPS, trip)
        self.assertTrue(self.q.departing())
        for other in (dict(trip, cancelled_boot="new"), dict(trip, boot="old"), dict(trip, time=time.time() - 7200)):
            r.atomic_write(self.q.TRIP_APPS, other)
            self.assertFalse(self.q.departing())


class Packaging(unittest.TestCase):
    def test_the_kwin_script_service_and_switch_are_installed_and_on(self):
        meta = json.loads((ROOT / "linux/share/kwin/scripts/monet-work/metadata.json").read_text())
        self.assertEqual((meta["KPlugin"]["Id"], meta["X-Plasma-API"], meta["X-Plasma-MainScript"], meta["KPlugin"]["EnabledByDefault"]),
                         ("monet-work", "declarativescript", "ui/main.qml", True))
        script = (ROOT / "linux/share/kwin/scripts/monet-work/contents/ui/main.qml").read_text()
        for word in ('service: "org.monet.Work"', 'method: "Changed"', 'method: "Closed"', "onWindowRemoved"):
            self.assertIn(word, script)
        for private in ("caption", ".title"):
            self.assertNotIn(private, script)
        install, uninstall = (ROOT / "linux/install.sh").read_text(), (ROOT / "linux/uninstall.sh").read_text()
        self.assertIn('tree "$SRC/share/kwin/scripts/monet-work" "$DATADIR/kwin/scripts/monet-work"', install)
        self.assertIn('put 644 "$SRC/systemd/user/monet-work.service"', install)
        self.assertEqual(install.count("systemctl --global enable monet-work.service"), 2)
        self.assertIn("monet-resume monet-work monet-leave", install)
        self.assertIn("--file /etc/xdg/ksmserverrc --group General --key loginMode emptySession", install)
        self.assertIn('"$PREFIX/share/kwin/scripts/monet-work"', uninstall)
        self.assertIn("/etc/systemd/user/monet-work.service", uninstall)
        look = (ROOT / "linux/libexec/monet-look").read_text()
        self.assertIn("look --file kwinrc --group Plugins --key monet-workEnabled true", look)
        self.assertIn("kw_default ksmserverrc General loginMode emptySession", look)
        unit = (ROOT / "linux/systemd/user/monet-work.service").read_text()
        for line in ("PartOf=graphical-session.target", "ExecStart=@LIBEXECDIR@/monet-work", "WantedBy=graphical-session.target"):
            self.assertIn(line, unit)
        session = (ROOT / "linux/libexec/monet-session").read_text()
        restore = '"$LIBEXECDIR/monet-quick" trip-apps-again'
        self.assertIn(restore, session)
        self.assertEqual(session.count(restore), 1)
        self.assertIn('if [ -z "$GUEST" ] && [ "${1:-}" != --later ]; then', session)
        self.assertLess(session.index(restore), session.index('"$LIBEXECDIR/monet-quick" steam-share'))

    def test_settings_offers_one_switch_on_power_and_windows_and_a_restart_summary(self):
        qml = settings_source()
        self.assertEqual(qml.count('title: i18n("Reopen your work")'), 2)
        self.assertEqual(qml.count("onTapped: sheet.setReopenWork(sheet.ready.apps === false)"), 2)
        self.assertIn('objectName: "search-reopen"', qml)
        self.assertEqual(qml.count("sourceComponent: returnSummary"), 2)
        self.assertIn('i18n("After your last restart")', qml)
        q = quick_helper()
        self.assertEqual(q.everyday_search("reopen apps after restart")[0]["target"], "power#reopen")


from tests import test_return_summary as summary_tests


@unittest.skipUnless(summary_tests.QT, "Qt/Kirigami runtime")
class PowerAndSleep(summary_tests.ReturnWindowFixture):
    """The switch and what didn't reopen after a restart, on Power & Sleep, by keyboard."""

    def setUp(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtQml import QQmlApplicationEngine
        self.engine = QQmlApplicationEngine()
        self.helper = Helper()
        self.words = self.games.Words()
        self.errors = []
        self.engine.warnings.connect(lambda values: self.errors.extend(v.toString() for v in values))
        context = self.engine.rootContext()
        context.setContextObject(self.words)
        for name, value in {"helper": self.helper, "firstPage": "power#reopen", "blurBehind": False,
                            "pictures": (ROOT / "linux/share/monet/settings").as_uri() + "/",
                            "brush": (ROOT / "linux/share/monet/textures/brush.png").as_uri()}.items():
            context.setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "linux/share/monet/settings-app/MonetSettings.qml")))
        self.assertTrue(self.engine.rootObjects(), self.errors)
        self.window = self.engine.rootObjects()[0]
        select_settings_page(self.window, self.window.property("page"))
        self.wait_for(lambda: not self.window.property("pendingAnchor") and not self.window.property("returnLoading")
                      and self.window.property("returnInfo").toVariant()["available"])

    def test_the_switch_is_reached_and_turned_off_from_the_keyboard(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.assertTrue(self.item("search-reopen").hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Space)
        self.wait_for(lambda: ["trip-apps", "off"] in self.helper.asked)
        self.assertFalse(self.window.property("ready").toVariant()["apps"])

    def test_what_didnt_reopen_after_a_restart_is_listed_with_retry(self):
        card = self.item("search-return")
        found = []
        todo = [card]
        while todo:
            item = todo.pop()
            todo.extend(item.childItems())
            found.append(item.property("text") or item.property("title") or "")
        self.assertIn("After your last restart", found)
        self.press("returnRetry-a.desktop")
        self.wait_for(lambda: ["return-retry", "a" * 32, "a.desktop"] in self.helper.asked)


if summary_tests.QT:
    from PySide6.QtCore import Slot

    class Helper(summary_tests.ReturnHelper):
        def __init__(self):
            super().__init__()
            self.asked = []
            self.state = dict(self.state, kind="restart")
            for item in self.state["items"]:
                item["needsAttention"] = True

        @Slot("QVariantList", result=int)
        def run(self, command):
            self.asked.append(list(command[1:]))
            if command[1:2] == ["trip-apps"]:
                self.ticket += 1
                ticket, out = self.ticket, json.dumps({"on": False, "apps": command[2:] != ["off"]})
                from PySide6.QtCore import QTimer
                QTimer.singleShot(1, lambda: self.done.emit(ticket, out, 0, ""))
                return ticket
            return super().run(command)


@unittest.skipIf(os.name == "nt" or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"), "a private session bus")
class OnTheBus(unittest.TestCase):
    """monet-work's own loop on the private test bus: KWin's words in, pictures out, and a
    sign-out (org.kde.Shutdown appearing) stopping them."""

    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtCore import QCoreApplication
            from PySide6.QtDBus import QDBusConnection
        except ImportError:
            raise unittest.SkipTest("Qt D-Bus required")
        cls.app = qt_app()
        cls.Bus = QDBusConnection

    def wait(self, condition, seconds=5):
        from PySide6.QtCore import QCoreApplication, QEventLoop
        deadline = time.monotonic() + seconds
        while not condition() and time.monotonic() < deadline:
            QCoreApplication.processEvents(QEventLoop.AllEvents, 50)
            time.sleep(0.01)
        return condition()

    def quick(self, session):
        quick = Mock()
        quick.TRIP_APPS_OFF.exists.return_value = False
        quick.session_key.return_value = session
        quick.work_settled.return_value = True
        quick.departing.return_value = False
        quick.capture_work.side_effect = lambda session: {"version": 4, "session": session, "apps": ["a.desktop"]}
        return quick

    def connect(self, *names):
        buses = [self.Bus.connectToBus(os.environ["DBUS_SESSION_BUS_ADDRESS"], name) for name in names]
        self.addCleanup(lambda: [self.Bus.disconnectFromBus(name) for name in names])
        return buses

    def tell(self, kwin, method, *args):
        from PySide6.QtDBus import QDBusMessage
        message = QDBusMessage.createMethodCall(w.NAME, w.PATH, w.NAME, method)
        message.setArguments(list(args))
        pending = kwin.asyncCall(message, 2000)  # Answered by this same process's loop.
        self.assertTrue(self.wait(pending.isFinished))
        self.assertFalse(pending.isError(), pending.error().message())

    def test_only_kwin_can_start_and_update_the_fusion_palette_worker(self):
        from PySide6.QtCore import QProcess
        bus, kwin, other = self.connect("monet-work-tools", "kwin-tools", "other-tools")
        # Never claim the compositor name outside the isolated test bus.
        if not os.environ.get("MONET_PASSWORDS_PRIVATE_BUS") or not kwin.registerService("org.kde.KWin"):
            self.skipTest("Needs a private compositor name")
        self.addCleanup(kwin.unregisterService, "org.kde.KWin")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fusion_panels.py"
            result = path.with_suffix(".123")
            path.write_text("import sys, pathlib\npathlib.Path(__file__).with_suffix('.' + sys.argv[1]).write_text(sys.stdin.read())\n")
            alive = w.serve(self.quick("boot:1"), bus=bus, system=bus, game=lambda: False)
            service = alive["service"]
            with patch.object(w, "possible_fusion", return_value=True), patch.object(w, "FUSION_HELPER", str(path)):
                self.tell(other, "FusionPanels", "123 [1,[[800,600,null]]]")
                self.assertEqual(service.panel_jobs, {})
                self.tell(kwin, "FusionPanels", "123 [1,[[800,600,null]]]\n456 [1,[[900,600,[]]]]")
                self.assertEqual(set(service.panel_jobs), {"123", "456"})
                job = service.panel_jobs["123"]
                self.assertIsNotNone(job)
                self.tell(kwin, "FusionPanels", "123 [1,[[800,600,[]]]]")
                self.assertEqual(set(service.panel_jobs), {"123"})
                self.tell(other, "FusionPanels", "")
                self.assertIs(service.panel_jobs["123"], job)
                self.tell(kwin, "FusionPanels", "")
                self.assertTrue(self.wait(lambda: not service.findChildren(QProcess)))
                self.assertEqual(path.with_suffix(".456").read_text(), "[1,[[900,600,[]]]]\n")
                self.assertEqual(result.read_text(), "[1,[[800,600,null]]]\n[1,[[800,600,[]]]]\n")

    def test_fusion_focus_stays_out_of_logout_and_does_not_nest_checkpoints(self):
        bus, kwin = self.connect("monet-work-activation", "kwin-activation")
        quick = self.quick("boot:1")
        alive = w.serve(quick, bus=bus, system=bus, game=lambda: False)
        service = alive["service"]

        def script(_):
            self.assertEqual(service.ActivateFusion("123"), -1)
            return 1

        run = quick.resume_helper.return_value.kwin_script
        run.side_effect = script
        # Release the nested call's reference to the Qt object before the
        # private connection gets torn down on Qt's D-Bus thread.
        self.addCleanup(bus.unregisterService, w.NAME)
        self.addCleanup(bus.unregisterObject, w.PATH)
        self.addCleanup(setattr, run, "side_effect", None)
        self.addCleanup(alive["timer"].stop)
        with patch.object(w, "possible_fusion", side_effect=lambda pid: pid == "123"):
            self.tell(kwin, "ActivateFusion", "234")
            run.assert_not_called()
            self.tell(kwin, "ActivateFusion", "123")
            alive["watch"].lock(True)
            self.assertEqual(service.ActivateFusion("123"), -1)
            alive["watch"].lock(False)
            alive["watch"].leave("logout")
            self.assertEqual(service.ActivateFusion("123"), -1)
            self.assertEqual(run.call_count, 1)

    def test_identification_only_forwards_a_matched_pid_and_is_disabled_during_logout(self):
        from PySide6.QtCore import QProcess
        quick = self.quick("boot:1")
        bus, kwin = self.connect("monet-work-identity", "kwin-identity")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "check.py"
            result = path.with_suffix(".out")
            path.write_text("import sys, pathlib\npathlib.Path(__file__).with_suffix('.out').write_text(repr(sys.argv[1:]))\n")
            alive = w.serve(quick, bus=bus, system=bus, game=lambda: False)
            with patch.object(w, "possible_fusion", side_effect=lambda pid: pid == "123"), \
                    patch.object(w, "FUSION_HELPER", str(path)):
                self.tell(kwin, "Identify", "234")
                self.assertFalse(alive["service"].findChildren(QProcess))
                self.tell(kwin, "Identify", "123")
                self.assertTrue(self.wait(lambda: not alive["service"].findChildren(QProcess)))
                self.assertEqual(result.read_text(), "['--identify', '123']")
                alive["watch"].leave("logout")
                self.tell(kwin, "Identify", "123")
                self.assertFalse(alive["service"].findChildren(QProcess))

    def test_fusion_window_burst_waits_for_one_scan_then_checks_late_windows_once(self):
        from PySide6.QtCore import QProcess
        bus, kwin = self.connect("monet-work-burst", "kwin-burst")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "identify.py"
            result = path.with_suffix(".out")
            release = path.with_suffix(".ready")
            path.write_text("import sys, pathlib, time\n"
                            "path = pathlib.Path(__file__)\n"
                            "with path.with_suffix('.out').open('a') as f: print(*sys.argv[1:], file=f)\n"
                            "while not path.with_suffix('.ready').exists(): time.sleep(.01)\n"
                            "print(1 if sys.argv[-1] == '123' else 1 + len(sys.stdin.buffer.read(1)))\n")
            alive = w.serve(self.quick("boot:1"), bus=bus, system=bus, game=lambda: False)
            service = alive["service"]
            with patch.object(w, "possible_fusion", return_value=True), patch.object(w, "FUSION_HELPER", str(path)):
                self.tell(kwin, "Identify", "123")
                self.assertTrue(self.wait(result.exists))
                try:
                    for _ in range(8):
                        service.Identify("123")
                    service.Identify("456")  # Another process must not be held up.
                    service.Identify("456")  # Both arrive before its snapshot.
                    active = len(service.findChildren(QProcess))
                finally:
                    release.touch()
                    self.assertTrue(self.wait(lambda: not service.findChildren(QProcess)))
                self.assertEqual(active, 2)
                self.assertCountEqual(result.read_text().splitlines(),
                                      ["--identify 123", "--identify 123", "--identify 456"])
                self.tell(kwin, "Identify", "123")
                self.assertTrue(self.wait(lambda: not service.findChildren(QProcess)))
                self.assertEqual(result.read_text().splitlines().count("--identify 123"), 3)

    def test_identification_rechecks_owner_after_an_unreported_scan(self):
        from PySide6.QtCore import QProcess
        bus, _ = self.connect("monet-work-owner", "kwin-owner")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "identify.py"
            path.write_text("pass\n")  # Older helper with no notification count.
            alive = w.serve(self.quick("boot:1"), bus=bus, system=bus, game=lambda: False)
            service = alive["service"]
            with patch.object(w, "possible_fusion", side_effect=[True, False]) as check, \
                    patch.object(w, "FUSION_HELPER", str(path)):
                service.Identify("123")
                service.Identify("123")
                self.assertEqual(check.call_count, 1)
                self.assertTrue(self.wait(lambda: not service.findChildren(QProcess)))
                self.assertEqual(check.call_count, 2)
                self.assertFalse(service.identifying)

    def test_idle_helper_is_unique_and_a_visible_window_closes_its_pipe(self):
        from PySide6.QtCore import QProcess
        bus, kwin = self.connect("monet-work-idle", "kwin-idle")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "idle.py"
            result = path.with_suffix(".out")
            path.write_text("import sys, pathlib\n"
                            "with pathlib.Path(__file__).with_suffix('.out').open('a') as f:\n"
                            "    print(*sys.argv[1:], file=f)\n"
                            "sys.stdin.read()\n")
            alive = w.serve(self.quick("boot:1"), bus=bus, system=bus, game=lambda: False)
            with patch.object(w, "possible_fusion", side_effect=lambda pid: pid in ("123", "789")), \
                    patch.object(w, "FUSION_HELPER", str(path)):
                self.tell(kwin, "FusionIdle", "456")
                self.tell(kwin, "FusionIdle", "123 456")
                self.tell(kwin, "FusionIdle", "123 123")
                self.assertIsNone(alive["service"].idle_job)
                self.tell(kwin, "FusionIdle", "123")
                self.tell(kwin, "FusionIdle", "123")
                job = alive["service"].idle_job
                self.assertTrue(self.wait(result.exists))
                self.tell(kwin, "FusionIdle", "")
                self.assertTrue(self.wait(lambda: job.state() == QProcess.NotRunning))
                self.assertEqual(result.read_text().splitlines(), ["--idle 123"])
                self.tell(kwin, "FusionIdle", "789 123")
                self.assertTrue(self.wait(lambda: "--idle 789 123" in result.read_text()))
                self.tell(kwin, "FusionIdle", "")
                self.assertTrue(self.wait(lambda: job.state() == QProcess.NotRunning))
                alive["watch"].leave("logout")
                self.tell(kwin, "FusionIdle", "123")
                self.assertEqual(job.state(), QProcess.NotRunning)

    def test_kwins_words_become_pictures_until_a_sign_out_begins(self):
        quick = self.quick("boot:1")
        bus, kwin = self.connect("monet-work-under-test", "pretend-kwin")
        with patch.object(w, "QUIET", 0.5), patch.object(w, "THAW", 0.5):
            alive = w.serve(quick, bus=bus, system=bus, game=lambda: False)
            self.assertIsNotNone(alive)
            self.assertTrue(self.wait(lambda: quick.save_work.call_count == 1))  # The sign-in's first look.
            say = lambda *words: self.tell(kwin, *words)
            say("Changed")
            self.assertTrue(self.wait(lambda: quick.save_work.call_count == 2))
            say("Closed", "{closed-by-you}")
            self.assertTrue(kwin.registerService("org.kde.Shutdown"))  # A restart begins.
            self.assertTrue(self.wait(lambda: quick.trim_work.called))
            self.assertEqual(quick.trim_work.call_args.args, ({"{closed-by-you}"}, "boot:1"))
            quick.refresh_work_frames.assert_called_once_with("boot:1")
            say("Closed", "{closed-by-the-logout}")
            say("Changed")
            self.wait(lambda: False, 0.8)
            self.assertEqual(quick.save_work.call_count, 2)
            self.assertEqual(quick.trim_work.call_count, 1)
            kwin.unregisterService("org.kde.Shutdown")  # Cancelled after all.
            self.assertTrue(self.wait(lambda: quick.save_work.call_count == 3))
            again, = self.connect("second-monet-work")
            self.assertIsNone(w.serve(quick, bus=again, system=again))  # One per sign-in.

    def test_disabling_reopen_stops_process_checks_and_pending_retries(self):
        quick = self.quick("boot:3")
        game = Mock(return_value=True)
        bus, kwin = self.connect("monet-work-off", "pretend-kwin-off")
        with patch.object(w, "QUIET", 0.3), patch.object(w, "GAME_LOOK", 0.5):
            alive = w.serve(quick, bus=bus, system=bus, game=game)
            self.assertTrue(self.wait(lambda: quick.save_work.called))
            self.tell(kwin, "Changed")
            self.assertTrue(self.wait(lambda: game.called))
            quick.TRIP_APPS_OFF.exists.return_value = True
            self.tell(kwin, "Closed", "{early}")
            self.assertTrue(self.wait(lambda: not alive["timer"].isActive(), 2))
            self.assertEqual(game.call_count, 1)
            quick.trim_work.assert_not_called()
            self.assertFalse(alive["watch"].closed)
            self.assertEqual(quick.capture_work.call_count, 1)
            quick.TRIP_APPS_OFF.exists.return_value = False
            game.return_value = False
            self.tell(kwin, "Changed")
            self.assertTrue(self.wait(lambda: quick.save_work.call_count == 2))

    def test_idle_zen_window_is_recaptured_once_after_its_first_native_save(self):
        quick = self.quick("boot:1")
        window = frame(ZEN, "one")
        first = {"apps": [ZEN], "windows": [window]}
        ready = dict(first, groups={ZEN: [{"browser": {"mode": "native", "windows": 1}, "windows": [window]}]})
        quick.capture_work.side_effect = [first, ready]
        bus, = self.connect("monet-work-zen")
        with patch.object(w, "ZEN_SETTLE", 0.3, create=True):
            alive = w.serve(quick, bus=bus, system=bus, game=lambda: False)
            self.assertTrue(self.wait(lambda: quick.save_work.call_count == 2, 2))
            self.assertEqual([call.args[0] for call in quick.save_work.call_args_list], [first, ready])
            self.assertFalse(alive["timer"].isActive())

    def test_a_game_holds_pictures_until_it_quits(self):
        quick = self.quick("boot:2")
        game = Mock(return_value=False)
        bus, kwin = self.connect("monet-work-gaming", "pretend-kwin-gaming")
        with patch.object(w, "QUIET", 0.3), patch.object(w, "GAME_LOOK", 0.5):
            alive = w.serve(quick, bus=bus, system=bus, game=game)
            self.assertIsNotNone(alive)
            self.assertTrue(self.wait(lambda: quick.save_work.call_count == 1))
            game.return_value = True
            self.tell(kwin, "Changed")  # Alt+Tab, in and out of the game.
            self.tell(kwin, "Changed")
            self.assertTrue(self.wait(lambda: game.called))
            self.tell(kwin, "Closed", "{kate}")
            self.assertTrue(self.wait(lambda: quick.trim_work.called))  # Stays closed meanwhile.
            self.assertEqual(quick.trim_work.call_args.args, ({"{kate}"}, "boot:2"))
            self.wait(lambda: False, 1.2)  # Two looks for the game.
            self.assertEqual(quick.save_work.call_count, 1)
            self.assertEqual(quick.capture_work.call_count, 1)  # KWin never asked.
            game.return_value = False  # Quit.
            self.assertTrue(self.wait(lambda: quick.save_work.call_count == 2, 2))
            self.assertEqual(quick.trim_work.call_count, 1)


if __name__ == "__main__":
    unittest.main()
