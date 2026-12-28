"""The real shared helper resolves QML requests once, including immediate failures."""
from pathlib import Path
import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from tests.test_store_downloads import module

try:
    from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QProcess, Qt, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtTest import QTest
    QT = True
except ImportError:
    QT = False


@unittest.skipUnless(QT, "native Qt helper and QML callbacks")
class HelperCompletion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.games = module("completion_games", "monet-games")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="monet-helper-completion-")
        self.helper = self.games.Helper()
        self.results = []
        self.helper.done.connect(lambda *reply: self.results.append(reply))
        path = Path(self.tmp.name) / "Request.qml"
        path.write_text('''import QtQuick
import QtQml
QtObject {
    id: root
    property var waiting: ({})
    property bool busy: false
    property int callbacks: 0
    property int code: -1
    property Connections replies: Connections {
        target: helper
        function onDone(ticket, out, code, err) {
            const callback = root.waiting[ticket]
            delete root.waiting[ticket]
            if (callback) callback(out, code, err)
        }
    }
    function ask(command) {
        busy = true
        waiting[helper.run(command)] = function(out, result, err) {
            root.callbacks++
            root.code = result
            root.busy = false
        }
    }
    function rejected() { ask(["unsupported"]) }
    function missing() { ask(["helper"]) }
}
''', encoding="utf-8")
        self.engine = QQmlApplicationEngine()
        self.engine.rootContext().setContextProperty("helper", self.helper)
        self.engine.load(QUrl.fromLocalFile(str(path)))
        self.assertTrue(self.engine.rootObjects())
        self.root = self.engine.rootObjects()[0]

    def tearDown(self):
        for process in self.helper.findChildren(QProcess):
            if process.state() != QProcess.NotRunning:
                process.kill(); process.waitForFinished(2000)
        self.engine.deleteLater()
        self.helper.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.tmp.cleanup()

    def until(self, condition):
        deadline = time.monotonic() + 3
        while not condition() and time.monotonic() < deadline:
            # Pump Qt's events and explicitly yield the GIL to cold Python
            # workers. Repeated qWait alone can starve imports on PySide.
            QTest.qWait(5)
            time.sleep(.005)
        self.assertTrue(condition(), "helper request never completed")

    def test_deferred_requests_keep_tickets_and_stdin_until_resumed_once(self):
        helper = self.games.Helper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(self.games.PROGRAMS, {"echo": sys.executable}):
            first = helper.feed(["echo", "-c", "import sys; print(sys.stdin.read(), end='')"], "héllo")
            second = helper.run(["echo", "-c", "print('second', end='')"])
            QTest.qWait(30)
            self.assertEqual(replies, [])
            self.assertEqual(helper.findChildren(QProcess), [])
            helper.resume(); helper.resume()
            self.until(lambda: len(replies) == 2)
        self.assertEqual(sorted(replies), [(first, "héllo", 0, ""), (second, "second", 0, "")])
        QTest.qWait(30)
        self.assertEqual(len(replies), 2)

    def test_early_app_library_waits_for_its_request_and_is_never_reused_on_refresh(self):
        program = Path(self.tmp.name) / "reader"
        program.write_text('#!/bin/sh\necho "$1" >> "$0.calls"\necho "[]"; exit 0\n')
        program.chmod(0o700)
        with patch.dict(self.games.PROGRAMS, {"helper": str(program)}):
            self.helper.prepare_library(True)
            self.until(lambda: self.helper._early_reply is not None)
            unrelated = self.helper.run(["helper", "shared"])
            self.until(lambda: len(self.results) == 1)
            self.assertEqual(self.results[0][0], unrelated)
            initial = self.helper.run(["helper", "app-library"])
            self.assertEqual(len(self.results), 1)
            self.until(lambda: len(self.results) == 2)
            self.assertEqual(self.results[1], (initial, "[]\n", 0, ""))
            refresh = self.helper.run(["helper", "app-library"])
            self.until(lambda: len(self.results) == 3)
            self.assertNotEqual(initial, refresh)
            self.assertEqual(self.results[2][0], refresh)
        self.assertEqual(program.with_suffix(".calls").read_text().splitlines(),
                         ["app-library", "shared", "app-library"])

    def test_closed_windows_share_uses_the_current_report_without_starting_a_worker(self):
        from tests.test_look import quick_helper
        quick = quick_helper()
        report = Path(self.tmp.name) / "windows-drive.json"
        program = report.with_name("reader")
        program.write_text('#!/bin/sh\necho "$1" >> "$0.calls"\necho worker\n')
        program.chmod(0o700)
        helper = self.games.Helper(drive_report=report)
        self.addCleanup(helper.deleteLater)
        helper.done.connect(lambda *reply: self.results.append(reply))
        with patch.dict(self.games.PROGRAMS, {"helper": str(program)}), patch.object(quick, "SHARED_STATE", report):
            for record in ({"state": "no-windows"}, {"state": "locked", "unlocked": True, "handover": True}):
                report.write_text(json.dumps(record))
                before = len(self.results)
                ticket = helper.run(["helper", "shared"])
                self.assertEqual(len(self.results), before)
                self.assertFalse(helper.findChildren(QProcess))
                self.until(lambda: len(self.results) == before + 1)
                self.assertEqual(self.results[-1], (ticket, json.dumps(quick.shared_info()) + "\n", 0, ""))
            # A newly mounted share and a torn report both need the regular reader.
            for content in ('{"state":"open"}', '{"state":'):
                report.write_text(content)
                before = len(self.results)
                ticket = helper.run(["helper", "shared"])
                self.until(lambda: len(self.results) == before + 1)
                self.assertEqual(self.results[-1], (ticket, "worker\n", 0, ""))
        self.assertEqual(program.with_suffix(".calls").read_text(), "shared\nshared\n")

    def test_drive_shortcut_rejects_missing_invalid_or_unbounded_inputs(self):
        report = Path(self.tmp.name) / "windows-drive.json"
        self.assertIsNone(self.games.closed_share(report))
        for raw in (b'', b'[]', b'{}', b'{"state":1}', b'{"state":""}', b'\xff',
                    b'{"state":"locked"}' + b' ' * 4096, b'[' * 1800 + b']' * 1800):
            report.write_bytes(raw)
            self.assertIsNone(self.games.closed_share(report))
        report.write_text('{"state":"locked"}')
        alias = report.with_name("alias")
        alias.symlink_to(report)
        self.assertIsNone(self.games.closed_share(alias))
        report.unlink()
        os.mkfifo(report)
        self.assertIsNone(self.games.closed_share(report))

    def test_in_flight_library_is_claimed_once_and_start_failure_allows_retry(self):
        program = Path(self.tmp.name) / "reader"
        with patch.dict(self.games.PROGRAMS, {"helper": str(program)}):
            self.helper.prepare_library(False)
            self.until(lambda: self.helper._early_reply is not None)
            failed = self.helper.run(["helper", "library"])
            self.assertEqual(self.results, [])
            self.until(lambda: len(self.results) == 1)
            self.assertEqual(self.results[0][:3], (failed, "", 1))
            program.write_text('#!/bin/sh\necho "$1" >> "$0.calls"\necho "[]"\n')
            program.chmod(0o700)
            self.helper.prepare_library(False)
            first = self.helper.run(["helper", "library"])
            self.until(lambda: len(self.results) == 2)
            self.assertEqual(self.results[1], (first, "[]\n", 0, ""))
        self.assertEqual(program.with_suffix(".calls").read_text(), "library\n")

    def test_slow_game_inventory_finishes_once_and_actions_are_never_cut_short(self):
        program = Path(self.tmp.name) / "stand-in"
        program.write_text('#!/bin/sh\nif [ -f "$0.ready" ]; then echo "[]"; exit; fi\n'
                           'if [ "$1" = play ]; then exec sleep 0.6; fi\nexec sleep 20\n')
        program.chmod(0o700)
        with patch.dict(self.games.PROGRAMS, {"helper": str(program)}), \
                patch.object(self.games, "LIBRARY_TIMEOUT_MS", 200):
            self.helper.prepare_library(True)
            self.until(lambda: self.helper._early_reply is not None)
            reads = [self.helper.run(["helper", verb]) for verb in ("library", "shared", "faceit", "app-library")]
            play = self.helper.run(["helper", "play", "steam:730"])
            self.until(lambda: len(self.results) == 5)
            self.until(lambda: not self.helper.findChildren(QProcess))
            program.with_suffix(".ready").touch()
            retry = self.helper.run(["helper", "library"])
            self.until(lambda: len(self.results) == 6)
            self.until(lambda: not self.helper.findChildren(QProcess))
        codes = {ticket: code for ticket, out, code, error in self.results}
        self.assertEqual(len(self.results), 6)
        self.assertTrue(all(codes[ticket] != 0 for ticket in reads))
        self.assertEqual((codes[play], codes[retry]), (0, 0))
        self.assertEqual(self.results[-1][1].strip(), "[]")

    def test_expired_drive_check_does_not_wait_for_exit_or_stack_more_readers(self):
        program = Path(self.tmp.name) / "stalled"
        program.write_text("#!/bin/sh\nexec sleep 20\n")
        program.chmod(0o700)
        with patch.dict(self.games.PROGRAMS, {"helper": str(program)}), \
                patch.object(self.games, "LIBRARY_TIMEOUT_MS", 120), \
                patch.object(QProcess, "kill", autospec=True) as delayed:
            first = self.helper.run(["helper", "library"])
            self.until(lambda: len(self.results) == 1)
            again = self.helper.run(["helper", "library"])
            self.until(lambda: len(self.results) == 2)
            delayed.assert_called_once()
            readers = self.helper.findChildren(QProcess)
            self.assertEqual(len(readers), 1)
        readers[0].kill()
        self.until(lambda: not self.helper.findChildren(QProcess))
        self.assertEqual([(t, code) for t, _, code, _ in self.results], [(first, 1), (again, 1)])

    def settings_module(self):
        root = Path(__file__).resolve().parents[1] / "linux"
        host = Path(self.tmp.name) / "monet-settings"
        host.write_text((root / "libexec/monet-settings").read_text().replace("@LIBEXECDIR@", str(root / "libexec")))
        return module("progress_settings", host.name, host.parent)

    def test_local_settings_read_fresh_markers_without_starting_commands(self):
        share = Path(__file__).resolve().parents[1] / "linux/share/monet"
        settings = self.settings_module()
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        markers = Path(self.tmp.name) / "monet"
        markers.mkdir()
        light = markers / "light"
        with patch.object(sys, "path", [str(share), *sys.path]), \
                patch.dict(os.environ, XDG_CONFIG_HOME=self.tmp.name), \
                patch.object(settings.games.Helper, "start", autospec=True,
                             side_effect=settings.games.Helper.start) as start:
            tickets = [helper.run(["helper", *args]) for args in
                       (["status", "light"], ["ready"], ["battery-care"])]
            self.assertEqual(replies, [])
            light.write_text("smoke\n")
            (markers / "trip-apps-off").touch()
            start.reset_mock()
            helper.resume()
            self.until(lambda: len(replies) == 3)
            self.assertCountEqual(tickets, [ticket for ticket, _, _, _ in replies])
            self.assertTrue(all(code == 0 for _, _, code, _ in replies))
            found = {ticket: json.loads(data) for ticket, data, _, _ in replies}
            self.assertEqual(found[tickets[0]], {"light": "smoke"})
            self.assertFalse(found[tickets[1]]["apps"])
            self.assertIsInstance(found[tickets[2]]["supported"], bool)
            for content, mode in ((b"mist", "mist"), (b"\xff", "hours"), (b"mist" + b" " * 2048, "hours")):
                light.write_bytes(content)
                ticket = helper.run(["helper", "status", "light"])
                self.until(lambda: replies[-1][0] == ticket)
                self.assertEqual(json.loads(replies[-1][1]), {"light": mode})
            start.assert_not_called()
            start.side_effect = None
            for command in (["status", "updates"], ["power"], ["light", "mist"], ["ready-off"], ["battery-limit", "80"]):
                previous = start.call_count
                helper.run(["helper", *command])
                self.until(lambda: start.call_count > previous)
                self.assertEqual(start.call_args.args[3], command)

    def test_wallpaper_reads_share_workers_and_see_fresh_preferences_and_paint_progress(self):
        share = Path(__file__).resolve().parents[1] / "linux/share/monet"
        settings = self.settings_module()
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        root = Path(self.tmp.name)
        prefs = root / "monet/prefs.json"
        paintings = root / "monet/paintings"
        progress = paintings / "photo-new/progress"
        progress.parent.mkdir(parents=True)

        def result(ticket):
            self.until(lambda: any(r[0] == ticket for r in replies))
            (_, data, code, error), = (r for r in replies if r[0] == ticket)
            self.assertEqual((code, error), (0, ""))
            return json.loads(data)

        with patch.object(sys, "path", [str(share), *sys.path]), \
                patch.dict(os.environ, XDG_CONFIG_HOME=self.tmp.name, XDG_DATA_HOME=self.tmp.name), \
                patch.object(settings, "appearance_query", return_value="activating\n") as query, \
                patch.object(settings.games.Helper, "start", autospec=True,
                             side_effect=settings.games.Helper.start) as start:
            first = helper.run(["helper", "prefs"])
            second = helper.run(["helper", "paint-state"])
            query.assert_not_called()
            self.assertEqual(replies, [])
            prefs.write_text('{"series":"lilies","glass":false,"weather":false}')
            progress.write_text("37")
            start.reset_mock()
            helper.resume()
            self.assertEqual(result(second), {"state": "painting", "percent": 37, "failed": False})
            state = result(first)
            self.assertEqual((state["series"], state["glass"], state["weather"]), ("lilies", "solid", False))
            query.assert_called_once_with("systemctl", "--user", "is-active", "monet-paint.service")
            progress.write_text("82")
            self.assertEqual(result(helper.run(["helper", "paint-state"]))["percent"], 82)

            query.return_value = None
            preview = paintings / "photo/preview.png"
            preview.parent.mkdir()
            preview.touch()
            self.assertEqual(result(helper.run(["helper", "paint-state"]))["state"], "")
            (preview.parent / "night.jpg").touch()
            with patch.dict(sys.modules, {"urllib.request": None}):
                ready = result(helper.run(["helper", "paint-state"]))
            self.assertEqual(ready["state"], "ready")
            self.assertTrue(ready["preview"].startswith(preview.as_uri() + "?"))

            query.return_value = "Compositing Type: QPainter"
            for content in ("null", "[]", "{", " " * 65536 + '{"glass":"clear"}'):
                prefs.write_text(content)
                fallback = result(helper.run(["helper", "prefs"]))
                self.assertEqual((fallback["glass"], fallback["series"]), ("solid", "hours"))
            prefs.write_text('{"glass":"matte","series":"photo","titles":null,"snap":false}')
            fresh = result(helper.run(["helper", "prefs"]))
            self.assertEqual((fresh["glass"], fresh["series"]), ("matte", "photo"))
            self.assertIs(fresh["titles"], True)
            self.assertIs(fresh["snap"], False)
            start.assert_not_called()
            self.assertEqual(len(replies), 10)

    def test_power_poll_reads_fresh_telemetry_and_falls_back_without_starting_monet_quick(self):
        import subprocess
        share = Path(__file__).resolve().parents[1] / "linux/share/monet"
        settings = self.settings_module()
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        supplies = Path(self.tmp.name) / "power_supply"
        supplies.mkdir()
        charger = supplies / "AC"
        battery = supplies / "BAT0"
        charger.mkdir()
        battery.mkdir()
        (charger / "type").write_text("Mains")
        (charger / "online").write_text("0")
        for field, value in dict(type="Battery", capacity=84, status="Charging",
                                 energy_full=36000000, energy_full_design=40000000).items():
            (battery / field).write_text(str(value))
        props = dict(IsPresent=True, Type=2, State=2, Percentage=76.1, EnergyRate=9.6, TimeToEmpty=3600)
        response = json.dumps({"data": [{key: {"data": value} for key, value in props.items()}]}).encode()
        with patch.object(sys, "path", [str(share), *sys.path]):
            from monet_runtime import settings_reads
            read = settings_reads.power_snapshot
            # Exercise the compatibility path even on a desktop with dbus-python.
            with patch.dict(sys.modules, {"dbus": None}), \
                    patch.object(settings_reads, "power_snapshot", side_effect=lambda: read(supplies)), \
                    patch.object(settings.games.Helper, "start", autospec=True,
                                 side_effect=settings.games.Helper.start) as start, \
                    patch.object(subprocess, "check_output",
                                 side_effect=[response, response, b"{}", subprocess.TimeoutExpired("busctl", 5)]) as bus:
                first = helper.run(["helper", "status", "power"])
                bus.assert_not_called()
                start.reset_mock()
                helper.resume()
                self.until(lambda: len(replies) == 1)
                self.assertEqual(replies[0][0], first)
                data = json.loads(replies[0][1])
                self.assertEqual((data["battery"], data["batteryHealth"], data["minutes"], data["watts"]),
                                 (76, 90.0, 60, 9.6))
                (charger / "online").write_text("1")
                for percent in (76, 84, 84):
                    ticket = helper.run(["helper", "status", "power"])
                    self.until(lambda: replies[-1][0] == ticket)
                    data = json.loads(replies[-1][1])
                    self.assertEqual(data["battery"], percent)
                    self.assertTrue(data["plugged"])
                    self.assertIsNone(data.get("watts"))
                self.assertEqual(len(replies), 4)
                self.assertEqual(bus.call_count, 4)
                start.assert_not_called()

    def test_settings_keeps_deferred_desktop_fallback_and_regular_requests_separate(self):
        settings = self.settings_module()
        program = Path(self.tmp.name) / "helper"
        program.write_text('#!/bin/sh\necho "$*" >> "$0.log"\necho ready\n')
        program.chmod(0o755)
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        entry = b"monet-autodesk-fusion.desktop".hex()
        with patch.dict(settings.games.PROGRAMS, {"helper": str(program)}), \
                patch.object(settings.games, "desktop_request", return_value=None):
            first = helper.run(["helper", "storage-disks"])
            launch = helper.run(["helper", "menu-app-open", entry])
            self.until(lambda: len(helper._pending) == 2)
            self.assertEqual(helper.run(["helper", "menu-app-open", entry]), launch)
            self.assertFalse(replies)
            helper.resume()
            helper.resume()
            self.until(lambda: len(replies) == 2)
            self.until(lambda: not helper.findChildren(QProcess))
        self.assertCountEqual(program.with_suffix(".log").read_text().splitlines(),
                              ["storage-disks", "menu-app-open " + entry])
        self.assertCountEqual(replies, [(first, "ready\n", 0, ""), (launch, '{"ok":true}', 0, "")])
        self.assertFalse(helper._opening)

    def test_early_appearance_reads_keep_later_commands_queued(self):
        settings = self.settings_module()
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        self.assertFalse(helper.start_queued_appearance_reads())
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        share = Path(__file__).resolve().parents[1] / "linux/share/monet"
        with patch.object(sys, "path", [str(share), *sys.path]), \
                patch.dict(os.environ, XDG_CONFIG_HOME=self.tmp.name, XDG_DATA_HOME=self.tmp.name), \
                patch.object(settings, "appearance_query", return_value=""):
            tickets = [helper.run(["helper", *args]) for args in
                       (["status", "light"], ["prefs"], ["paint-state"])]
            self.assertTrue(helper.start_queued_appearance_reads())
            self.assertFalse(helper.start_queued_appearance_reads())
            later = helper.run(["helper", "status", "light"])
            self.until(lambda: len(replies) == 3)
            self.assertCountEqual([r[0] for r in replies], tickets)
            self.assertEqual([r[0] for r in helper._pending], [later])
            helper.resume()
            self.until(lambda: len(replies) == 4)
            self.assertEqual(replies[-1][0], later)
            self.assertTrue(all(r[2] == 0 for r in replies))

    def test_appearance_reads_never_pass_a_write_launch_or_other_page(self):
        settings = self.settings_module()
        for args, text, launch in ((["light", "mist"], None, False), (["prefs"], "input", False),
                                  (["paint-state"], None, True), (["status", "power"], None, False)):
            with self.subTest(args=args):
                helper = settings.SettingsHelper(defer_start=True)
                self.addCleanup(helper.deleteLater)
                helper.run(["helper", "prefs"])
                helper.start(2, settings.games.PROGRAMS["helper"], args, text, launch)
                pending = list(helper._pending)
                with patch.object(helper, "read_local") as read:
                    self.assertFalse(helper.start_queued_appearance_reads())
                    read.assert_not_called()
                self.assertEqual(helper._pending, pending)

    def test_early_power_reads_only_consume_the_requested_sections_once(self):
        settings = self.settings_module()
        program = Path(self.tmp.name) / "fixture"
        program.write_text("""#!/bin/sh
echo "$*" >> "$0.log"
if [ "$1" = power-overview ]; then
    echo '{"section":"power","hasBattery":false}'
    echo '{"section":"return-status","items":[]}'
fi
""")
        program.chmod(0o700)
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(settings.games.PROGRAMS, {"helper": str(program)}):
            reads = [helper.run(["helper", "power"]), helper.run(["helper", "return-status"])]
            local = helper.run(["helper", "status", "power"])
            self.assertTrue(helper.start_queued_power_reads())
            self.assertFalse(helper.start_queued_power_reads())
            change = helper.run(["helper", "keep-awake", "30"])
            self.until(lambda: len(replies) == 2)
            self.assertCountEqual([row[0] for row in replies], reads)
            self.assertEqual([row[0] for row in helper._pending], [local, change])
            helper.resume()
            self.until(lambda: len(replies) == 4)
            self.until(lambda: not helper.findChildren(QProcess))
        self.assertCountEqual([row[0] for row in replies], reads + [local, change])
        self.assertEqual(program.with_suffix(".log").read_text().splitlines(),
                         ["power-overview power return-status", "keep-awake 30"])

    def test_mixed_startup_queue_waits_for_the_page_before_power_reads(self):
        settings = self.settings_module()
        for args, text, launch in ((["program-graphics", "off"], None, False),
                                   (["power"], "input", False), (["power"], None, True),
                                   (["storage"], None, False)):
            with self.subTest(args=args, launch=launch):
                helper = settings.SettingsHelper(defer_start=True)
                self.addCleanup(helper.deleteLater)
                helper.run(["helper", "power"])
                helper.run(["helper", "return-status"])
                helper.start(3, settings.games.PROGRAMS["helper"], args, text, launch)
                pending = list(helper._pending)
                self.assertFalse(helper.start_queued_power_reads())
                self.assertEqual(helper._pending, pending)
                self.assertFalse(helper.section_reads)

    def test_update_reads_keep_original_payloads_and_deadline_off_changes(self):
        settings = self.settings_module()
        program = Path(self.tmp.name) / "fixture"
        program.write_text("""#!/bin/sh
echo "$*" >> "$0.log"
case "$1" in
    updates-overview)
        echo '{"section":"went-back"}'
        echo '{"section":"about-updates","monet":"test"}'
        echo '{"section":"reset-state","pending":false}'
        echo '{"section":"went-back","version":"stale"}'
        sleep 20 ;;
    reset|about) echo '{"ok":true}' ;;
    *) exit 2 ;;
esac
""")
        program.chmod(0o700)
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        helper.UPDATE_READ_SECONDS = 0.6
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(settings.games.PROGRAMS, {"helper": str(program)}):
            reads = [helper.run(["helper", *args]) for args in (
                ["update-history"], ["went-back"], ["about", "updates"], ["reset-state"], ["went-back"])]
            self.assertTrue(helper.start_queued_update_reads())
            self.assertFalse(helper.start_queued_update_reads())
            change = helper.run(["helper", "reset", "off"])
            self.until(lambda: len(replies) >= 4)
            self.assertCountEqual([row[0] for row in replies], reads[1:])
            helper.resume()
            self.until(lambda: len(replies) == 6)
            again = helper.run(["helper", "about", "updates"])
            self.until(lambda: len(replies) == 7)
            self.until(lambda: not helper.findChildren(QProcess))
        by_ticket = {row[0]: row for row in replies}
        self.assertEqual([by_ticket[t][2] for t in reads + [change, again]], [1, 0, 0, 0, 0, 0, 0])
        self.assertEqual([json.loads(by_ticket[t][1]) for t in reads[1:]],
                         [{}, {"monet": "test"}, {"pending": False}, {}])
        self.assertEqual(program.with_suffix(".log").read_text().splitlines(), [
            "updates-overview update-history went-back about-updates reset-state", "reset off", "about updates"])

    def test_mixed_startup_queue_never_advances_update_reads(self):
        settings = self.settings_module()
        for args, text, launch in ((["reset", "on"], None, False), (["rollback"], None, False),
                                   (["about"], None, False), (["whats-new", "headline"], None, False),
                                   (["went-back"], "input", False), (["reset-state"], None, True)):
            with self.subTest(args=args, launch=launch):
                helper = settings.SettingsHelper(defer_start=True)
                self.addCleanup(helper.deleteLater)
                helper.run(["helper", "update-history"])
                helper.run(["helper", "about", "updates"])
                helper.start(3, settings.games.PROGRAMS["helper"], args, text, launch)
                pending = list(helper._pending)
                self.assertFalse(helper.start_queued_update_reads())
                self.assertEqual(helper._pending, pending)
                self.assertFalse(helper.section_reads)

    def test_power_reads_stream_independently_and_never_combine_with_changes(self):
        settings = self.settings_module()
        program = Path(self.tmp.name) / "fixture"
        program.write_text("""#!/bin/sh
echo "$*" >> "$0.log"
case "$1" in
    power-overview)
        echo '{"section":"power","hasBattery":false}'
        echo '{"section":"power","hasBattery":true}'
        echo '{"section":"program-graphics","failed":true}'
        echo garbage
        sleep 20 ;;
    program-graphics|keep-awake) echo '{"ok":true}' ;;
    *) exit 2 ;;
esac
""")
        program.chmod(0o700)
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        helper.POWER_READ_SECONDS = 0.6
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(settings.games.PROGRAMS, {"helper": str(program)}):
            reads = [helper.run(["helper", key]) for key in
                     ("power", "program-graphics", "keep-awake-status", "return-status", "power")]
            self.assertFalse(replies)
            helper.resume()
            self.until(lambda: len(replies) >= 3)
            self.assertCountEqual([row[0] for row in replies], [reads[0], reads[1], reads[4]])
            changes = [helper.run(["helper", "program-graphics", "off"]),
                       helper.run(["helper", "keep-awake", "30"])]
            self.until(lambda: len(replies) == len(reads) + len(changes))
            self.until(lambda: not helper.findChildren(QProcess))
        self.assertCountEqual(program.with_suffix(".log").read_text().splitlines(), [
            "power-overview power program-graphics keep-awake-status return-status",
            "program-graphics off", "keep-awake 30"])
        self.assertCountEqual([row[0] for row in replies], reads + changes)
        by_ticket = {row[0]: row for row in replies}
        self.assertEqual([by_ticket[t][2] for t in reads + changes], [0, 1, 1, 1, 0, 0, 0])
        self.assertFalse(json.loads(by_ticket[reads[4]][1])["hasBattery"])

    def test_storage_startup_overlaps_reads_but_keeps_later_changes_deferred(self):
        settings = self.settings_module()
        program = Path(self.tmp.name) / "fixture"
        program.write_text("""#!/bin/sh
echo "$*" >> "$0.log"
case "$1" in
    storage-overview)
        echo '{"section":"storage-capacity","total":9876}'
        echo '{"section":"shared-files","available":false}'
        echo '{"section":"onedrive","connected":false}' ;;
    storage-disks) echo '{"ok":true,"disks":[]}' ;;
    empty-trash) echo '{"ok":true}' ;;
    *) exit 2 ;;
esac
""")
        program.chmod(0o700)
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(settings.games.PROGRAMS, {"helper": str(program)}):
            reads = [helper.run(["helper", key]) for key in
                     ("storage-disks", "storage-capacity", "onedrive", "shared-files")]
            self.assertTrue(helper.start_queued_storage_reads())
            self.assertFalse(helper.start_queued_storage_reads())
            change = helper.run(["helper", "empty-trash"])
            self.until(lambda: len(replies) == 4)
            self.assertCountEqual([row[0] for row in replies], reads)
            self.assertCountEqual(program.with_suffix(".log").read_text().splitlines(),
                                  ["storage-disks", "storage-overview storage-capacity onedrive shared-files"])
            helper.resume()
            self.until(lambda: len(replies) == 5)
            self.until(lambda: not helper.findChildren(QProcess))
        self.assertEqual(replies[-1][0], change)
        self.assertTrue(all(row[2] == 0 for row in replies))
        self.assertEqual(program.with_suffix(".log").read_text().splitlines()[-1], "empty-trash")

    def test_storage_startup_never_advances_a_mixed_queue(self):
        settings = self.settings_module()
        for args, text, launch in ((["storage-disks", "reset-usb", "token", "-", "fat", "0", "-"], None, False),
                                   (["storage"], None, False), (["setup-usb", "start"], None, False),
                                   (["empty-trash"], None, False), (["storage-capacity"], "", False),
                                   (["storage-disks"], None, True), (["about", "updates"], None, False)):
            with self.subTest(args=args, launch=launch):
                helper = settings.SettingsHelper(defer_start=True)
                self.addCleanup(helper.deleteLater)
                helper.run(["helper", "storage-disks"])
                helper.run(["helper", "storage-capacity"])
                helper.start(3, settings.games.PROGRAMS["helper"], args, text, launch)
                pending = list(helper._pending)
                self.assertFalse(helper.start_queued_storage_reads())
                self.assertEqual(helper._pending, pending)
                self.assertFalse(helper.section_reads)
                self.assertFalse(helper.findChildren(QProcess))

    def test_storage_overview_streams_before_cloud_and_keeps_writes_separate(self):
        settings = self.settings_module()
        program = Path(self.tmp.name) / "fixture"
        program.write_text("""#!/bin/sh
echo "$*" >> "$0.log"
case "$1" in
    storage-overview)
        echo '{"section":"storage-capacity","total":9876}'
        echo '{"section":"shared-files","failed":true}'
        sleep 20 ;;
    storage-details) echo '{"section":"index","ok":true}' ;;
    empty-trash) sleep 0.6; echo '{"ok":false}' ;;
    *) exit 2 ;;
esac
""")
        program.chmod(0o700)
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        helper.OVERVIEW_READ_SECONDS = 0.35
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(settings.games.PROGRAMS, {"helper": str(program)}):
            capacity = helper.run(["helper", "storage-capacity"])
            cloud = helper.run(["helper", "onedrive"])
            shared = helper.run(["helper", "shared-files"])
            details = helper.run(["helper", "storage-details", "index"])
            write = helper.run(["helper", "empty-trash"])
            helper.resume()
            self.until(lambda: len(replies) >= 3)
            self.assertEqual({r[0] for r in replies[:3]}, {capacity, shared, details})
            self.until(lambda: len(replies) >= 5)
            self.until(lambda: not helper.findChildren(QProcess))
        self.assertEqual(len(replies), 5)
        self.assertCountEqual(program.with_suffix(".log").read_text().splitlines(),
                              ["storage-overview storage-capacity onedrive shared-files",
                               "storage-details index", "empty-trash"])
        self.assertEqual({t: code for t, _, code, _ in replies},
                         {capacity: 0, shared: 1, details: 0, cloud: 1, write: 0})

    def test_storage_batch_keeps_early_results_times_out_once_and_excludes_cleanup(self):
        settings = self.settings_module()
        read = Path(self.tmp.name) / "read"
        read.write_text("""#!/bin/sh
if [ "$1" = storage-index ]; then sleep 0.5; echo reviewed; exit; fi
echo "$*" >> "$0.log"
echo invalid
echo '{"section":"unused"}'
printf '{"section":"index",'
sleep 0.03
echo '"ok":true}'
echo '{"section":"index","ok":false}'
sleep 20
""")
        read.chmod(0o755)
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        helper.STORAGE_READ_SECONDS = 0.35
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(settings.games.PROGRAMS, {"helper": str(read)}):
            first = helper.run(["helper", "storage-details", "index"])
            second = helper.run(["helper", "storage-details", "index"])
            slow = helper.run(["helper", "storage-details", "apps"])
            action = helper.run(["helper", "storage-index", "cancel"])
            QTest.qWait(20)
            self.assertFalse(helper.findChildren(QProcess))
            helper.resume()
            self.until(lambda: len(replies) >= 2)
            self.assertEqual([r[0] for r in replies], [first, second])
            self.assertTrue(all(json.loads(r[1])["ok"] and r[2] == 0 for r in replies))
            self.until(lambda: len(replies) == 4)
            self.until(lambda: not helper.findChildren(QProcess))
        self.assertEqual(read.with_suffix(".log").read_text().splitlines(), ["storage-details index apps"])
        self.assertEqual([(t, code) for t, _, code, _ in replies[2:]], [(slow, 1), (action, 0)])
        self.assertEqual(replies[-1][1].strip(), "reviewed")

    def test_storage_failed_read_worker_releases_all_tickets(self):
        settings = self.settings_module()
        helper = settings.SettingsHelper()
        self.addCleanup(helper.deleteLater)
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(settings.games.PROGRAMS, {"helper": str(Path(self.tmp.name)/"missing")}):
            tickets = [helper.run(["helper", "storage-details", key]) for key in ("downloads", "cache")]
            self.until(lambda: len(replies) == 2)
            self.until(lambda: not helper.findChildren(QProcess))
        self.assertEqual([r[0] for r in replies], tickets)
        self.assertTrue(all(r[2] != 0 for r in replies))

    def test_only_read_only_disk_inventory_times_out(self):
        settings = self.settings_module()
        program = Path(self.tmp.name) / "fixture"
        program.write_text("""#!/bin/sh
if [ "$#" = 1 ]; then exec sleep 15; fi
sleep .45
echo "$*"
""")
        program.chmod(0o755)
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        helper.DISK_READ_SECONDS = .2
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(settings.games.PROGRAMS, {"helper": str(program)}):
            check = helper.run(["helper", "storage-disks"])
            action = helper.run(["helper", "storage-disks", "unmount", "fixture", "disk", "-", "1", "-"])
            helper.resume()
            self.until(lambda: len(replies) == 2)
            self.until(lambda: not helper.findChildren(QProcess))
        self.assertEqual([r[0] for r in replies], [check, action])
        self.assertNotEqual(replies[0][2], 0)
        self.assertEqual(replies[1][1:3], ("storage-disks unmount fixture disk - 1 -\n", 0))

    def test_windows_page_timeouts_cover_status_and_library_but_never_setup(self):
        settings = self.settings_module()
        program = Path(self.tmp.name) / "windows"
        program.write_text("""#!/bin/sh
if [ "$1" = windows-setup-start ]; then sleep .45; echo started; exit; fi
exec sleep 15
""")
        program.chmod(0o755)
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        helper.DISK_READ_SECONDS = .2
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(settings.games.PROGRAMS, {"helper": str(program)}):
            reads = [helper.run(["helper", *args]) for args in (["about", "windows"], ["windows-setup-status"],
                                                               ["windows-library"])]
            start = helper.run(["helper", "windows-setup-start"])
            helper.resume()
            self.until(lambda: len(replies) == 4)
            self.until(lambda: not helper.findChildren(QProcess))
        self.assertCountEqual([ticket for ticket, _, code, _ in replies if code], reads)
        self.assertEqual([(t, out) for t, out, code, _ in replies if not code], [(start, "started\n")])

    def test_preference_watches_follow_replacements_and_release_the_hidden_page(self):
        from PySide6.QtCore import QObject

        config = Path(self.tmp.name)
        light = config / "monet/light"
        window = QObject()
        window.setProperty("page", "light")
        window.setProperty("pollingActive", True)
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(config)):
            listener = self.settings_module().PreferenceEvents(window)
        listener.observe()
        self.assertTrue(window.property("preferenceEvents"))
        self.assertEqual(listener.directories(), [str(config)])
        light.parent.mkdir()
        self.until(lambda: listener.directories() == [str(light.parent)])
        (light.parent / "other").touch()
        QTest.qWait(20)
        self.assertFalse(window.property("preferencePending"))
        light.write_text("smoke")
        self.until(lambda: window.property("preferencePending"))
        self.assertEqual(listener.files(), [str(light)])
        self.assertFalse(listener.directories())
        for action in ("replace", "edit", "remove"):
            window.setProperty("preferencePending", False)
            if action == "replace":
                tmp = light.with_suffix(".tmp")
                tmp.write_text("mist")
                tmp.replace(light)
            elif action == "edit":
                light.write_text("hours")
            else:
                light.unlink()
            self.until(lambda: window.property("preferencePending"))
        self.assertEqual(listener.directories(), [str(light.parent)])
        for page, file in (("notifications", "plasmanotifyrc"), ("display", "kwinrc")):
            path = config / file
            path.touch()
            window.setProperty("page", page)
            listener.observe()
            self.assertEqual(listener.files(), [str(path)])
        window.setProperty("pollingActive", False)
        listener.observe()
        self.assertFalse(listener.files() or listener.directories())
        self.assertFalse(window.property("preferenceEvents"))
        window.setProperty("pollingActive", True)
        with patch.object(listener, "addPath", return_value=False):
            listener.observe()
        self.assertFalse(window.property("preferenceEvents"))

    def test_connection_listeners_ignore_signal_strength_and_release_the_inactive_page(self):
        from PySide6.QtCore import QObject

        updates = []
        class Window(QObject):
            def refreshConnections(self):
                updates.append(self.property("page"))

        window = Window()
        window.setProperty("page", "wifi")
        window.setProperty("pollingActive", True)
        listener = self.settings_module().ConnectionEvents(window)
        with patch("PySide6.QtDBus.QDBusConnection") as dbus:
            bus = dbus.systemBus.return_value
            bus.connect.return_value = True
            listener.observe()
            listener.observe()
            bus.connect.assert_called_once()
            self.assertTrue(window.property("connectionEvents"))
            listener.changed(listener.NETWORK + ".AccessPoint", {"Strength": 50}, [])
            self.assertFalse(listener.isActive())
            for _ in range(5):
                listener.changed(listener.NETWORK + ".Device.Wired", {}, ["Carrier"])
            self.until(lambda: updates == ["wifi"])
            window.setProperty("page", "bluetooth")
            listener.observe()
            bus.disconnect.assert_called_once()
            listener.changed(listener.BLUEZ + ".Device1", {"RSSI": -42}, [])
            self.assertFalse(listener.isActive())
            listener.changed(listener.BLUEZ + ".Device1", {"Connected": True}, [])
            self.assertTrue(listener.isActive())
            window.setProperty("pollingActive", False)
            listener.observe()
            self.assertFalse(window.property("connectionEvents"))
            self.assertFalse(listener.isActive())
            self.assertEqual(bus.disconnect.call_count, bus.connect.call_count)
            bus.connect.return_value = False
            window.setProperty("pollingActive", True)
            listener.observe()
            self.assertFalse(window.property("connectionEvents"))

    def test_charger_events_coalesce_only_while_power_is_visible(self):
        from PySide6.QtCore import QObject

        updates = []
        class Window(QObject):
            def refreshConnections(self):
                updates.append(self.property("page"))

        window = Window()
        window.setProperty("page", "power")
        window.setProperty("pollingActive", True)
        listener = self.settings_module().ConnectionEvents(window)
        with patch("PySide6.QtDBus.QDBusConnection") as dbus:
            bus = dbus.systemBus.return_value
            bus.connect.return_value = True
            listener.observe()
            self.assertEqual(bus.connect.call_args.args[0], "org.freedesktop.UPower")
            listener.changed(listener.POWER + ".Device", {"EnergyRate": 8, "TimeToEmpty": 3600}, [])
            self.assertFalse(listener.isActive())
            listener.changed(listener.POWER, {"OnBattery": True}, [])
            listener.changed(listener.POWER + ".Device", {"Online": False}, [])
            self.until(lambda: updates == ["power"])
            listener.changed(listener.POWER + ".Device", {}, ["WarningLevel"])
            self.assertTrue(listener.isActive())
            window.setProperty("page", "about")
            listener.observe()
            self.assertFalse(listener.isActive())
            bus.disconnect.assert_called_once()

    def test_mount_changes_clear_the_unplug_message_and_coalesce_but_skip_disk_work(self):
        from PySide6.QtCore import QObject
        from unittest.mock import Mock
        settings = self.settings_module()
        window = QObject()
        window.setProperty("diskBusy", False)
        window.setProperty("setupUsbResultSequence", "17")
        window.setProperty("setupUsbMessage", "Verified")
        refresh = settings.DriveRefresh(window)
        iface = "org.freedesktop.UDisks2.Filesystem"
        with patch("PySide6.QtDBus.QDBusConnection", return_value=Mock()) as dbus:
            refresh.observe(True)
            refresh.observe(True)
            self.assertEqual(dbus.systemBus.return_value.connect.call_count, 3)
            refresh.changed(iface, {"Other": []}, [])
            self.assertFalse(refresh.isActive())
            calls = []
            refresh.timeout.connect(lambda: calls.append(1))
            refresh.changed(iface, {"MountPoints": []}, [])
            refresh.changed(iface, {}, ["MountPoints"])
            self.assertEqual(window.property("setupUsbMessage"), "")
            self.assertTrue(refresh.isActive())
            self.until(lambda: len(calls) == 1)
            self.assertFalse(refresh.isActive())
            window.setProperty("diskBusy", True)
            refresh.changed(iface, {"MountPoints": []}, [])
            self.assertFalse(refresh.isActive())
            refresh.observe(False)
            self.assertEqual(dbus.systemBus.return_value.disconnect.call_count, 3)
            window.setProperty("diskBusy", False)
            refresh.changed(iface, {"MountPoints": []}, [])
            self.assertFalse(refresh.isActive())

    def test_backup_drive_changes_wait_for_pending_read_and_ignore_other_pages(self):
        from PySide6.QtCore import QObject

        calls = []

        class Window(QObject):
            def loadBackup(self):
                calls.append(self.property("diskRefreshPending"))

        window = Window()
        window.setProperty("page", "backups")
        window.setProperty("backupLoading", True)
        refresh = self.settings_module().DriveRefresh(window)
        with patch("PySide6.QtDBus.QDBusConnection"):
            refresh.observe(True)
            for _ in range(5):
                refresh.changed(refresh.SERVICE + ".Block", {"ReadOnly": False}, [])
            self.until(lambda: not refresh.isActive())
            self.assertTrue(window.property("diskRefreshPending"))
            self.assertFalse(calls)
            window.setProperty("backupLoading", False)
            refresh.refresh()
            self.assertEqual(calls, [False])
            refresh.schedule()
            refresh.observe(False)
            refresh.refresh()
            self.assertFalse(window.property("diskRefreshPending"))
            self.assertEqual(calls, [False])

    def test_windows_setup_progress_requires_live_lock_and_a_complete_record(self):
        import fcntl
        import threading
        settings = self.settings_module()
        folder = Path(self.tmp.name)
        path = folder / "windows-progress"
        read = settings.windows_setup_progress
        self.assertIsNone(read(folder))
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        replies, readers = [], []
        main = threading.get_ident()
        helper.done.connect(lambda *reply: replies.append(reply))

        def observed():
            readers.append(threading.get_ident())
            return read(folder)

        with (folder / "windows-setup.lock").open("wb") as lock, \
                patch.object(settings, "windows_setup_progress", observed), \
                patch.object(settings.games, "QProcess", side_effect=AssertionError("unexpected child")):
            fcntl.flock(lock, fcntl.LOCK_EX)
            for record in ("", "10\tPartial", "10\t\n", "90\n", "0\tStopped\n", "100\tDone\n",
                           "50\tOne\n51\tTwo\n", "abc\tStep\n", "10\t" + "x" * 4096 + "\n"):
                path.write_text(record)
                self.assertIsNone(read(folder))
            path.write_text("47\tCopy %1 of %2\t3\t6\n")
            command = ["helper", "windows-setup-status", "--progress"]
            ticket = helper.run(command)
            self.assertFalse(readers)
            helper.resume()
            self.until(lambda: len(replies) == 1)
            self.assertEqual(len(readers), 1)
            self.assertNotEqual(readers[0], main)
            self.assertEqual(replies[0][0], ticket)
            self.assertEqual(json.loads(replies[0][1]), {"active": True, "status": "preparing",
                                                       "percent": 47, "message": "Copy 3 of 6"})
            fcntl.flock(lock, fcntl.LOCK_UN)
            helper.run(command)
            self.until(lambda: len(replies) == 2)
            self.assertIsNone(json.loads(replies[1][1]))

    def test_windows_usb_progress_uses_only_the_job_and_progress_file(self):
        settings = self.settings_module()
        share = Path(__file__).resolve().parents[1] / "linux/share/monet"
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        replies = []
        helper.done.connect(lambda *reply: replies.append(reply))
        with patch.object(sys, "path", [str(share), *sys.path]), \
                patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name}):
            from monet_runtime import windows_usb
            work = windows_usb.work_dir()
            work.mkdir(parents=True)
            (work / "progress").write_text("83\tChecking Windows Setup")
            with patch.object(windows_usb.subprocess, "run") as show:
                for response, expected in ((b"active", {"state": "working", "percent": 83}),
                                           (b"activating", {"state": "working", "percent": 83}),
                                           (b"inactive", {"state": "idle"}), (b"", None)):
                    show.return_value.stdout = response
                    ticket = helper.run(["helper", "windows-usb-progress"])
                    self.assertFalse(replies)
                    helper.resume()
                    self.until(lambda: replies)
                    result, body, code, _ = replies.pop()
                    self.assertEqual(ticket, result)
                    self.assertEqual(code, int(expected is None))
                    if expected:
                        self.assertEqual(json.loads(body), expected)
                    self.assertFalse(helper.findChildren(QProcess))
                self.assertIn(windows_usb.UNIT, show.call_args.args[0])
                self.assertEqual(show.call_args.kwargs["timeout"], 3)

    def test_backup_progress_uses_local_worker_without_starting_full_helper(self):
        settings = self.settings_module()
        share = Path(__file__).resolve().parents[1] / "linux/share/monet"
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        results = []
        helper.done.connect(lambda *reply: results.append(reply))
        with patch.object(sys, "path", [str(share), *sys.path]), \
                patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name}):
            from monet_runtime import backup_status
            config = Path(self.tmp.name) / "monet/backup.json"
            with backup_status.writer(config):
                config.write_text(json.dumps({"drive": "12AB", "percent": 31}))
                ticket = helper.run(["helper", "backup-progress"])
                self.assertFalse(results)
                helper.resume()
                self.until(lambda: results)
                self.assertFalse(helper.findChildren(QProcess))
                self.assertEqual((results[0][0], results[0][2]), (ticket, 0))
                state = json.loads(results[0][1])
                self.assertEqual((state["copying"], state["percent"]), (True, 31))

    def test_hidden_storage_invalidates_immediately_and_rescans_once_on_return(self):
        from PySide6.QtCore import QObject

        calls = []

        class Window(QObject):
            def loadDisks(self):
                calls.append(self.property("diskRefreshPending"))

        window = Window()
        window.setProperty("page", "storage")
        window.setProperty("pollingActive", False)
        window.setProperty("setupUsbResultSequence", "42")
        window.setProperty("setupUsbMessage", "Verified")
        refresh = self.settings_module().DriveRefresh(window)
        with patch("PySide6.QtDBus.QDBusConnection"):
            refresh.observe(True)
            for _ in range(5):
                refresh.changed(refresh.SERVICE + ".Filesystem", {"MountPoints": []}, [])
                self.assertTrue(window.property("diskRefreshPending"))
                self.assertFalse(refresh.isActive())
                refresh.refresh()  # A previous read or timer finishes in the background.
            self.assertEqual(window.property("setupUsbMessage"), "")
            self.assertEqual(calls, [])
            window.setProperty("pollingActive", True)
            refresh.storage_exposure()
            self.assertTrue(window.property("diskRefreshPending"))
            self.until(lambda: calls)
            self.assertEqual(calls, [False])
            self.assertFalse(refresh.isActive())

    def test_storage_visibility_during_a_read_only_rechecks_on_a_change(self):
        from PySide6.QtCore import QObject

        calls = []

        class Window(QObject):
            def loadDisks(self):
                calls.append("read")

        window = Window()
        window.setProperty("page", "storage")
        window.setProperty("disksLoading", True)
        refresh = self.settings_module().DriveRefresh(window)
        with patch("PySide6.QtDBus.QDBusConnection"):
            refresh.observe(True)
            for active in (False, True):
                window.setProperty("pollingActive", active)
                refresh.storage_exposure()
                self.assertFalse(refresh.isActive())
                self.assertFalse(window.property("diskRefreshPending"))
            refresh.schedule()
            self.assertTrue(refresh.isActive())
            window.setProperty("pollingActive", False)
            refresh.storage_exposure()
            self.assertFalse(refresh.isActive())
            window.setProperty("pollingActive", True)
            refresh.storage_exposure()
            self.until(lambda: not refresh.isActive())
            self.assertTrue(window.property("diskRefreshPending"))
            self.assertFalse(calls)
            window.setProperty("disksLoading", False)
            refresh.refresh()
            self.assertEqual(calls, ["read"])

    def test_disk_events_coalesce_across_sources_and_ignore_jobs_and_statistics(self):
        from PySide6.QtCore import QObject
        from PySide6.QtDBus import QDBusObjectPath

        calls = []

        class Window(QObject):
            def loadDisks(self):
                calls.append(self.property("diskRefreshPending"))

        window = Window()
        window.setProperty("page", "storage")
        refresh = self.settings_module().DriveRefresh(window)
        with patch("PySide6.QtDBus.QDBusConnection") as dbus:
            dbus.systemBus.return_value.connect.return_value = True
            refresh.observe(True)
            refresh.topology(QDBusObjectPath("/org/freedesktop/UDisks2/jobs/1"))
            refresh.changed(refresh.SERVICE + ".Drive", {"TimeDetected": 10}, [])
            self.assertFalse(refresh.isActive())
            refresh.topology(QDBusObjectPath("/org/freedesktop/UDisks2/block_devices/sdb"))
            self.assertTrue(window.property("diskRefreshPending"))
            refresh.changed(refresh.SERVICE + ".Block", {"IdLabel": "MONETLIVE"}, [])
            refresh.changed(refresh.SERVICE + ".PartitionTable", {}, ["Partitions"])
            refresh.schedule()
            self.until(lambda: calls)
            self.assertEqual(calls, [False])
            window.setProperty("disksLoading", True)
            refresh.schedule()
            self.until(lambda: not refresh.isActive())
            self.assertTrue(window.property("diskRefreshPending"))
            self.assertEqual(calls, [False])
            window.setProperty("disksLoading", False)
            refresh.refresh()
            self.assertEqual(calls, [False, False])
            refresh.changed(refresh.SERVICE + ".Block", {}, ["ReadOnly"])
            self.assertTrue(window.property("diskRefreshPending"))
            refresh.observe(False)
            self.assertFalse(refresh.isActive())
            self.assertFalse(window.property("diskRefreshPending"))
            refresh.schedule()
            self.assertFalse(refresh.isActive())

    def test_settings_usb_progress_runs_off_thread_after_resume_and_never_starts_a_writer(self):
        import threading
        root = Path(__file__).resolve().parents[1] / "linux"
        settings = self.settings_module()
        helper = settings.SettingsHelper(defer_start=True)
        self.addCleanup(helper.deleteLater)
        replies, readers = [], []
        main = threading.get_ident()
        helper.done.connect(lambda *reply: replies.append((threading.get_ident(), *reply)))
        with patch.object(sys, "path", [str(root / "share/monet"), *sys.path]), \
                patch.dict(os.environ, XDG_STATE_HOME=self.tmp.name):
            from monet_runtime.control_jobs import Jobs
            jobs = Jobs("setup-usb")
            jobs.update(state="running", message="Checking files")
            read = Jobs.status
            def observed(manager):
                readers.append(threading.get_ident())
                return read(manager)
            with jobs.lock(), patch.object(Jobs, "status", observed), \
                    patch.object(settings.games, "QProcess", side_effect=AssertionError("unexpected child")):
                ticket = helper.run(["helper", "setup-usb", "status"])
                QTest.qWait(20)
                self.assertFalse(readers)
                helper.resume()
                self.assertFalse(replies)
                self.until(lambda: len(replies) == 1)
                self.assertEqual(len(readers), 1)
                self.assertNotEqual(readers[0], main)
                self.assertEqual(replies[0][:2], (main, ticket))
                self.assertEqual(json.loads(replies[0][2])["message"], "Checking files")
                self.assertEqual(replies[0][3:], (0, ""))
            with patch.object(settings.games.Helper, "start") as dispatch:
                helper.run(["helper", "setup-usb", "repair", "test-token"])
                self.assertEqual(dispatch.call_args.args[2], ["setup-usb", "repair", "test-token"])

    def test_rejected_command_reaches_the_callback_registered_by_qml(self):
        self.assertTrue(QMetaObject.invokeMethod(self.root, "rejected", Qt.DirectConnection))
        self.until(lambda: not self.root.property("busy"))
        self.assertEqual(self.root.property("callbacks"), 1)
        self.assertEqual(self.root.property("code"), 1)
        self.assertEqual(len(self.results), 1)

    def test_missing_executable_unblocks_qml_and_does_not_accumulate_process_objects(self):
        with patch.dict(self.games.PROGRAMS, {"helper": str(Path(self.tmp.name) / "not-installed")}):
            for n in range(8):
                self.assertTrue(QMetaObject.invokeMethod(self.root, "missing", Qt.DirectConnection))
                self.until(lambda: not self.root.property("busy"))
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
                self.assertEqual(self.helper.findChildren(QProcess), [])
                self.assertEqual(self.root.property("callbacks"), n + 1)
        self.assertEqual([reply[2] for reply in self.results], [1] * 8)
        self.assertTrue(all(reply[3] for reply in self.results))

    def test_closing_the_owner_with_a_request_in_flight_discards_its_callback(self):
        owner = self.games.Helper()
        replies = []
        owner.done.connect(lambda *reply: replies.append(reply))
        with patch.dict(self.games.PROGRAMS, {"helper": sys.executable}):
            owner.run(["helper", "-c", "import time; time.sleep(10)"])
        child = owner.findChild(QProcess)
        self.assertTrue(child.waitForStarted(1000))
        with patch.object(sys, "excepthook") as errors:
            owner.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            QTest.qWait(20)
            errors.assert_not_called()
        self.assertEqual(replies, [])

    def test_a_crashed_process_completes_once_and_following_requests_still_work(self):
        with patch.dict(self.games.PROGRAMS, {"helper": sys.executable}):
            crashed = self.helper.run(["helper", "-c", "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"])
            self.until(lambda: len(self.results) == 1)
            normal = self.helper.feed(["helper", "-c", "import sys; print(sys.stdin.read(), end='')"], "héllo")
            self.until(lambda: len(self.results) == 2)
        QTest.qWait(40)
        self.assertEqual(len(self.results), 2)
        self.assertEqual(self.results[0][0], crashed)
        self.assertNotEqual(self.results[0][2], 0)
        self.assertEqual(self.results[1], (normal, "héllo", 0, ""))
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertEqual(self.helper.findChildren(QProcess), [])
