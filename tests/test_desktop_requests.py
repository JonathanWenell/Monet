"""One checked launch per click sequence, even across a lost launcher reply."""
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

try:
    from PySide6.QtCore import QEvent, QEventLoop, QTimer
    from PySide6.QtGui import QGuiApplication
    QT = True
except ImportError:
    QT = False


@unittest.skipUnless(QT and sys.platform == "linux", "native Apps, Games and Store host")
class DesktopRequests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests.test_store_downloads import module
        cls.games = module("launch_games", "monet-games")
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(self.home),
                                     XDG_DATA_DIRS=str(self.home), XDG_ACTIVATION_TOKEN="activate"))
        apps = self.home / "applications"
        apps.mkdir()
        (apps / "paint.desktop").touch()
        self.helper = self.games.Helper()
        self.replies = []
        self.helper.done.connect(lambda ticket, out, code, err: self.replies.append((ticket, code)))

    def tearDown(self):
        self.helper.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def until(self, condition):
        end = time.monotonic() + 3
        while not condition() and time.monotonic() < end:
            loop = QEventLoop()
            QTimer.singleShot(10, loop.quit)
            loop.exec()
        self.assertTrue(condition())

    def request(self, name="paint.desktop"):
        return self.helper.run(["helper", "menu-app-open", name.encode().hex()])

    def test_owner_is_pinned_and_only_discovery_failure_allows_fallback(self):
        class Error(Exception):
            pass

        for calls, expected in (([Error()], None), ([":1.12", Error()], 2), ([":1.12", {}], 2),
                                ([":1.12", {"accepted": "yes"}], 2), ([":1.12", {"accepted": False}], 1),
                                ([":1.12", {"accepted": True}], 0),
                                ([":1.12", {"accepted": True, "state": "starting"}], 0),
                                ([":1.12", {"accepted": True, "state": "activating"}], 0),
                                ([":1.12", {"accepted": True, "state": "running"}], 0),
                                ([":1.12", {"accepted": True, "state": "unconfirmed"}], 2),
                                ([":1.12", {"accepted": True, "state": None}], 2)):
            with self.subTest(reply=calls[-1], expected=expected):
                bus = Mock()
                bus.call_blocking.side_effect = calls
                dbus = SimpleNamespace(SessionBus=Mock(return_value=bus), DBusException=Error, Boolean=bool)
                with patch.dict(sys.modules, dbus=dbus):
                    result = self.games.desktop_request("paint.desktop", time.monotonic() + 3)
                self.assertEqual(result, expected)
                dbus.SessionBus.assert_called_once_with(private=True)
                bus.close.assert_called_once()
                self.assertEqual(bus.call_blocking.call_count, len(calls))
                if expected is not None:
                    bus.call_blocking.assert_called_with(":1.12", "/Launcher", "org.monet.Launcher1",
                                                         "Open", "sbs", ["paint.desktop", False, "activate"],
                                                         timeout=3)

    def test_missing_and_invalid_ids_never_reach_a_launcher(self):
        bus = Mock()
        with patch.dict(sys.modules, dbus=bus), patch.object(self.helper, "start") as fallback:
            tickets = [self.request(name) for name in ("missing.desktop", "../paint.desktop", "paint", "")]
            tickets.extend(self.helper.run(["helper", "menu-app-open", value]) for value in ("xy", "ff", "00"*256))
            self.until(lambda: len(self.replies) == len(tickets))
            self.assertCountEqual(self.replies, [(ticket, 1) for ticket in tickets])
            bus.SessionBus.assert_not_called()
            fallback.assert_not_called()

    def test_slow_launch_shares_a_ticket_without_holding_up_another_app(self):
        release = threading.Event()

        def dispatch(entry, deadline):
            if entry == "paint.desktop":
                release.wait(3)
                return 2
            return 0

        with patch.object(self.games, "desktop_request", side_effect=dispatch) as send, \
                patch.object(self.helper, "start") as fallback:
            first = self.request()
            try:
                self.assertEqual({self.request() for _ in range(5)}, {first})
                other = self.request("other.desktop")
                self.until(lambda: bool(self.replies))
                self.assertEqual(self.replies, [(other, 0)])
            finally:
                release.set()
            self.until(lambda: len(self.replies) == 2)
            self.assertEqual(self.replies[-1], (first, 2))
            self.assertEqual(send.call_count, 2)
            fallback.assert_not_called()

    def test_expired_lookup_cannot_start_fallback_or_consume_newer_reply(self):
        release = threading.Event()
        observed = []
        self.helper.desktopReply.connect(lambda ticket, result: observed.append(ticket))
        with patch.object(self.games, "OPEN_TIMEOUT_MS", 60), \
                patch.object(self.games, "desktop_request", side_effect=lambda *a: release.wait(3) and None), \
                patch.object(self.helper, "start") as fallback:
            old = self.request()
            try:
                self.until(lambda: bool(self.replies))
            finally:
                release.set()
            new = self.request()
            self.until(lambda: len(observed) == 2)
            fallback.assert_called_once_with(new, self.games.PROGRAMS["helper"],
                                             ["menu-app-open", b"paint.desktop".hex()], None, launch=True)
            self.helper.desktop_reply(new, 0)
            self.assertEqual(self.replies, [(old, 2), (new, 0)])

    def test_no_owner_uses_checked_helper_and_handles_refusal_or_timeout_once(self):
        program = self.home / "helper"
        program.write_text('#!/bin/sh\necho "$@" >> "$XDG_DATA_HOME/requests"\nexit 1\n')
        program.chmod(0o700)
        with patch.dict(self.games.PROGRAMS, helper=str(program)), \
                patch.object(self.games, "desktop_request", return_value=None):
            first = self.request()
            self.until(lambda: bool(self.replies))
            self.assertEqual(self.replies, [(first, 1)])
            self.assertEqual((self.home / "requests").read_text(), "menu-app-open " + b"paint.desktop".hex() + "\n")
            program.write_text("#!/bin/sh\nexec sleep 8\n")
            with patch.object(self.games, "OPEN_TIMEOUT_MS", 250):
                second = self.request()
                self.until(lambda: len(self.replies) >= 2)
                self.until(lambda: not self.helper.findChildren(self.games.QProcess))
                self.assertEqual(self.replies, [(first, 1), (second, 2)])
