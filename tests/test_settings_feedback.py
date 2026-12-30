"""The appearance repair reports real failures and keeps its result visible."""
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

ROOT = Path(__file__).resolve().parents[1]
try:
    from PySide6.QtCore import QEvent, QObject, QMetaObject, QPointF, QTimer, QUrl, Signal, Slot, Q_ARG, Qt
    from PySide6.QtGui import QGuiApplication, QKeyEvent, QWindow
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtTest import QTest
    QT = True
except ImportError:
    QT = False


class LookRepair(unittest.TestCase):
    def test_profile_transport_rejects_invalid_requests_and_failed_responses(self):
        import subprocess
        q = quick_helper()
        with patch.object(q.subprocess, 'run') as run:
            self.assertFalse(q.profile_recovery(['../../file', 'x'])['ok'])
            run.assert_not_called()
        for response, code in (('{}', 0), ('{"ok":true}', 1), ('bad', 0)):
            with patch.object(q.subprocess, 'run', return_value=subprocess.CompletedProcess([], code, response, '')):
                self.assertFalse(q.profile_recovery([])['ok'])
        with patch.object(q.subprocess, 'run', side_effect=subprocess.TimeoutExpired('profile', 120)):
            self.assertEqual(q.profile_recovery([])['state'], 'unavailable')

    def test_failed_commands_cannot_report_success(self):
        q = quick_helper()
        with patch.object(q, "run", return_value="") as run, patch.object(q, "set_dodge", return_value=True) as dodge, \
                patch.object(q, "set_snap", return_value=True), patch.object(q, "prefs", return_value={"dodge": True, "snap": True}):
            self.assertEqual(q.look_reset(), {"done": True})
            run.side_effect = [None, ""]
            self.assertEqual(q.look_reset(), {"done": False})
            run.side_effect = ["", None]
            self.assertEqual(q.look_reset(), {"done": False})
            run.side_effect = None; dodge.return_value = False
            self.assertEqual(q.look_reset(), {"done": False})

    def test_snap_reports_a_failed_write_or_reconfigure(self):
        q = quick_helper()
        with patch.object(q, "kwrite", side_effect=[True, False, True]), patch.object(q, "busctl", return_value=""):
            self.assertFalse(q.set_snap(True))
        with patch.object(q, "kwrite", return_value=True), patch.object(q, "busctl", return_value=None):
            self.assertFalse(q.set_snap(True))


if QT:
    class FakeHelper(QObject):
        done = Signal(int, str, int, str)
        wanted = Signal(str)
        def __init__(self):
            super().__init__(); self.ticket = 0; self.reply = ('{"done":true}', 0); self.resets = 0
            self.commands = []; self.hold_status = False; self.pending_status = []; self.scale_ticket = None
            self.hold_history = False; self.pending_history = []
            self.replies = {"previous": '{"ok":true,"previous":{}}'}; self.held_commands = set(); self.pending_commands = []
            self.methods = {}; self.staged = False

        def history(self, value=None):
            """One coherent fake deployment snapshot, as the real helper returns."""
            data = dict(ok=True, items=[], state="idle", staged=self.staged) if value is None else value
            if not isinstance(data, dict): return json.dumps(data)
            saved = json.loads(self.replies['previous'])
            previous = saved.get('previous') if isinstance(saved, dict) and saved.get('ok') else None
            if value is None and isinstance(previous, dict) and previous.get('pending'): data['staged'] = True
            if 'builds' not in data and type(data.get('staged')) is bool:
                current = dict(version='0.9.9-1', beta=1, build='aaaaaaaa', localBuild=False)
                data['builds'] = dict(ok=True, current=current, next=dict(current, build='bbbbbbbb') if data['staged'] else None,
                                      staged=data['staged'], previous=previous)
            elif isinstance(data.get('builds'), dict) and data['builds'].get('ok'):
                data['builds'].setdefault('previous', previous)
            return json.dumps(data)

        def complete(self, ticket, out, code=0, error=''):
            method = self.methods.get(ticket)
            try: value = json.loads(out)
            except ValueError: value = None
            if code == 0 and isinstance(value, dict):
                if method in ('update', 'install-beta') and type(value.get('staged')) is bool:
                    self.staged = value['staged']
                    saved = json.loads(self.replies['previous'])
                    if value.get('ok') and saved.get('previous'): saved['previous']['pending'] = False
                    self.replies['previous'] = json.dumps(saved)
                elif method == 'rollback' and value.get('ok') and isinstance(value.get('previous'), dict):
                    self.replies['previous'] = json.dumps(dict(ok=True, previous=value['previous']))
                    self.staged = value['previous'].get('pending', False)
                elif method == 'update-history': out = self.history(value)
            self.done.emit(ticket, out, code, error)

        @Slot("QVariantList", result=int)
        def run(self, command):
            self.ticket += 1
            ticket = self.ticket
            self.commands.append(list(command))
            self.methods[ticket] = command[1]
            if command[1] in self.held_commands:
                self.pending_commands.append(ticket)
                return ticket
            if command[1] == "update-history" and self.hold_history:
                self.pending_history.append(ticket)
                return ticket
            if command[1] == "access-scale":
                self.scale_ticket = ticket
                return ticket
            if command[1] == "status" and self.hold_status:
                self.pending_status.append(ticket)
                return ticket
            if len(command) > 1 and command[1] == "look-reset":
                self.resets += 1
                out, code = self.reply
                QTimer.singleShot(60, lambda: self.complete(ticket, out, code, ""))
            else:
                out = self.replies.get(command[1], self.history() if command[1] == 'update-history' else "{}")
                QTimer.singleShot(1, lambda: self.complete(ticket, out, 0, ""))
            return ticket


@unittest.skipUnless(QT, "requires PySide6 and Kirigami")
class LookFeedback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        loader = importlib.machinery.SourceFileLoader("feedback_games", str(ROOT / "linux/libexec/monet-games"))
        cls.games = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cls.games)

    def setUp(self):
        if os.environ.get('MONET_SETTINGS_TEST_LANGUAGE'):
            words = gettext.translation('monet', localedir=str(ROOT / 'linux/share/locale'),
                                        languages=[os.environ['MONET_SETTINGS_TEST_LANGUAGE']])
            language = patch.object(self.games, 'WORDS', words); language.start(); self.addCleanup(language.stop)
        self.engine = QQmlApplicationEngine(); self.words = self.games.Words(); self.helper = FakeHelper()
        self.activity = self.games.WindowActivity()
        self.clock = self.games.BootClock()
        context = self.engine.rootContext(); context.setContextObject(self.words)
        for name, value in {"helper": self.helper, "windowActivity": self.activity, "bootClock": self.clock, "firstPage": "light", "blurBehind": False,
                            "pictures": QUrl.fromLocalFile(str(ROOT / "linux/share/monet/settings") + "/").toString(),
                            "brush": QUrl.fromLocalFile(str(ROOT / "linux/share/monet/textures/brush.png")).toString()}.items():
            context.setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "linux/share/monet/settings-app/MonetSettings.qml")))
        self.assertTrue(self.engine.rootObjects())
        self.window = self.engine.rootObjects()[0]
        select_settings_page(self.window, self.window.property("page"))
        self.activity.watch(self.window); QTest.qWait(100)

    def tearDown(self):
        self.window.close(); self.engine.deleteLater(); QTest.qWait(1)

    def wait_for(self, condition):
        """Wait for a reply, without assuming a loaded renderer meets a short sleep."""
        deadline = time.monotonic() + 2
        while not condition() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(condition(), 'The asynchronous reply did not arrive')

    def test_reset_waits_for_a_confirmed_state_and_ignores_earlier_replies(self):
        self.helper.held_commands.update(("reset-state", "reset"))
        select_settings_page(self.window, "updates")
        self.wait_for(lambda: self.helper.pending_commands)
        early = self.helper.pending_commands.pop()
        reset, cancel = self.item("resetPc"), self.item("cancelResetPc")
        reset.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertFalse(self.helper.pending_commands)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.helper.pending_commands)
        self.assertEqual(self.helper.commands[-1], ["helper", "reset", "on"])
        self.assertFalse(reset.isEnabled())
        self.helper.complete(self.helper.pending_commands.pop(), '{"pending":true}')
        self.wait_for(cancel.isVisible)
        self.helper.complete(early, '{"pending":false}')
        self.assertTrue(cancel.isVisible())
        cancel.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.helper.pending_commands)
        self.assertEqual(self.helper.commands[-1], ["helper", "reset", "off"])
        self.assertFalse(cancel.isEnabled())
        self.helper.complete(self.helper.pending_commands.pop(), '{"pending":"false"}')
        self.wait_for(lambda: self.helper.pending_commands)
        self.assertTrue(cancel.isVisible())
        self.assertEqual(self.helper.commands[-1], ["helper", "reset-state"])
        self.helper.complete(self.helper.pending_commands.pop(), '{"pending":false}')
        self.wait_for(reset.isVisible)
        self.assertTrue(reset.isEnabled())
        self.assertEqual(sum(cmd[1] == "reset" for cmd in self.helper.commands), 2)

    def test_automatic_update_choice_waits_for_confirmation_and_ignores_old_status(self):
        history = dict(ok=True, items=[], state="idle", automatic="on")
        self.helper.replies["update-history"] = json.dumps(history)
        select_settings_page(self.window, "updates")
        self.wait_for(lambda: self.window.property("autoUpdatesState") == "on")
        row, switch = self.item("autoUpdatesRow"), self.item("autoUpdatesSwitch")
        self.helper.hold_history = True
        QMetaObject.invokeMethod(self.window, "loadUpdateHistory")
        self.wait_for(lambda: self.helper.pending_history)
        self.helper.held_commands.add("auto-updates")
        row.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("autoUpdatesBusy"))
        self.assertTrue(switch.property("active"), "Keep the confirmed setting while saving")
        self.assertFalse(row.property("tappable"))
        QMetaObject.invokeMethod(self.window, "flipAutoUpdates")
        self.assertEqual(self.helper.commands.count(["helper", "auto-updates", "off"]), 1)
        self.helper.complete(self.helper.pending_commands.pop(),
            '{"ok":false,"state":"on","message":"Authorization cancelled"}', 0, "")
        self.wait_for(lambda: not self.window.property("autoUpdatesBusy"))
        self.assertIn("Authorization cancelled", row.property("detail"))
        self.helper.complete(self.helper.pending_history.pop(), json.dumps(dict(history, automatic="off")), 0, "")
        self.wait_for(lambda: self.helper.pending_history)
        self.assertTrue(switch.property("active"), "An earlier read must not undo newer confirmation")
        self.helper.complete(self.helper.pending_history.pop(), json.dumps(history), 0, "")
        self.wait_for(lambda: not self.window.property("updateHistoryBusy"))
        self.assertIn("Authorization cancelled", row.property("detail"))
        self.helper.hold_history = False
        self.helper.replies["update-history"] = json.dumps(dict(history, automatic="off"))
        row.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.helper.pending_commands)
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true,"state":"off"}', 0, "")
        self.wait_for(lambda: not self.window.property("autoUpdatesBusy"))
        self.assertFalse(switch.property("active"))
        self.assertFalse(self.window.property("autoUpdatesProblem"))

    def test_unknown_automatic_update_status_can_refresh_without_changing_the_choice(self):
        self.helper.replies["about"] = '{"monet":"0.9.9-1","autoUpdates":true}'
        self.helper.replies["update-history"] = '{"ok":false,"items":[],"state":"unknown","automatic":"unknown"}'
        select_settings_page(self.window, "updates")
        self.wait_for(lambda: not self.window.property("updateHistoryBusy"))
        row = self.item("autoUpdatesRow")
        self.assertFalse(row.property("tappable"))
        self.assertFalse(self.item("autoUpdatesSwitch").property("visible"))
        self.assertIn("Couldn't read", row.property("detail"))
        QMetaObject.invokeMethod(self.window, "flipAutoUpdates")
        self.assertFalse(any(c[1] == "auto-updates" for c in self.helper.commands))
        self.helper.replies["update-history"] = '{"ok":true,"items":[],"state":"idle","automatic":"off"}'
        retry = self.item("refreshAutoUpdates")
        retry.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("autoUpdatesState") == "off")
        self.assertTrue(row.property("tappable"))
        self.assertFalse(self.item("autoUpdatesSwitch").property("active"))

    def test_failed_or_malformed_automatic_update_replies_never_confirm_a_change(self):
        self.helper.replies["update-history"] = '{"ok":true,"items":[],"state":"idle","automatic":"off"}'
        self.helper.held_commands.add("auto-updates")
        select_settings_page(self.window, "updates")
        self.wait_for(lambda: self.window.property("autoUpdatesState") == "off")
        for reply, code in (("null", 0), ('{"ok":true,"state":"on"}', 1), ('{"ok":true,"state":"off"}', 0)):
            QMetaObject.invokeMethod(self.window, "flipAutoUpdates")
            self.wait_for(lambda: self.helper.pending_commands)
            self.helper.complete(self.helper.pending_commands.pop(), reply, code, "")
            self.wait_for(lambda: not self.window.property("autoUpdatesBusy"))
            self.assertTrue(self.window.property("autoUpdatesProblem"))
            self.assertFalse(self.item("autoUpdatesSwitch").property("active"))

    def test_updates_names_the_running_and_next_system_and_keeps_unknown_status_honest(self):
        current = dict(version="0.9.9-1", beta=1, build="aaaaaaaa", localBuild=False)
        pending = dict(current, beta=2, build="bbbbbbbb")
        history = dict(ok=True, items=[], state="idle", staged=True,
                       builds=dict(ok=True, current=current, next=pending, staged=True))
        self.helper.replies["update-history"] = json.dumps(history)
        select_settings_page(self.window, "updates")
        self.wait_for(lambda: not self.window.property("updateHistoryBusy"))
        now, after = self.item("runningBuildRow"), self.item("nextBuildRow")
        self.assertEqual(now.property("detail"), "Monet 0.9.9-1 beta 1 · Build aaaaaaaa")
        self.assertEqual(after.property("detail"), "Monet 0.9.9-1 beta 2 · Build bbbbbbbb")
        self.assertFalse(any(c[1] in ("update-check", "update", "rollback") for c in self.helper.commands))
        self.helper.replies["update-history"] = json.dumps(dict(history, builds={"ok": False}, staged=None))
        QMetaObject.invokeMethod(self.item("refreshSystemBuilds"), "clicked")
        self.wait_for(lambda: not self.window.property("updateHistoryBusy"))
        self.assertIn("Couldn't read", now.property("detail"))
        self.assertFalse(after.property("visible"))
        self.assertTrue(self.window.property("updateStaged"), "An unknown read cannot hide a confirmed restart")

    def test_updater_and_rollback_share_one_read_and_keep_only_the_selected_restart(self):
        saved = dict(version='0.9.8-9', date='2026-11-24', build='cccccccc', pending=True)
        self.helper.replies['previous'] = json.dumps(dict(ok=True, previous=saved))
        select_settings_page(self.window, 'updates')
        self.wait_for(lambda: self.window.property('previousCheckState') == 'ready')
        self.assertEqual(self.helper.commands.count(['helper', 'update-history']), 1)
        self.assertNotIn(['helper', 'previous'], self.helper.commands)
        self.assertTrue(self.item('rollbackRestart').property('enabledPill'))
        self.assertFalse(self.item('stagedUpdateRestart').property('visible'))
        self.helper.replies['update'] = json.dumps(dict(ok=False, staged=True, message='Restart before installing another update.'))
        QMetaObject.invokeMethod(self.window, 'installUpdates')
        self.wait_for(lambda: self.window.property('updateState') == 'failed' and self.window.property('previousCheckState') == 'ready')
        self.assertTrue(self.window.property('previous').toVariant()['pending'])
        self.assertTrue(self.item('rollbackRestart').property('enabledPill'))
        self.assertFalse(self.window.property('updateRestartReady'))
        self.assertFalse(self.item('stagedUpdateRestart').property('visible'))

        # A later externally selected update replaces the pending rollback in
        # both displays together. Reopening the page cannot revive the old one.
        self.helper.replies['previous'] = json.dumps(dict(ok=True, previous=dict(saved, pending=False)))
        self.helper.staged = True
        self.window.setProperty('page', 'light'); select_settings_page(self.window, 'updates')
        self.wait_for(lambda: self.window.property('previousCheckState') == 'ready')
        self.assertFalse(self.item('rollbackRestart').property('visible'))
        self.assertTrue(self.window.property('updateRestartReady'))

    def test_an_old_snapshot_during_install_cannot_change_recovery_or_enable_restart(self):
        saved = dict(version='0.9.8-9', date='2026-11-24', pending=False)
        self.helper.replies['previous'] = json.dumps(dict(ok=True, previous=saved))
        select_settings_page(self.window, 'updates')
        self.wait_for(lambda: self.window.property('previousCheckState') == 'ready')
        self.helper.hold_history = True
        QMetaObject.invokeMethod(self.window, 'loadUpdateHistory')
        old = self.helper.pending_history.pop()
        self.helper.held_commands.add('update')
        QMetaObject.invokeMethod(self.window, 'installUpdates')
        self.helper.complete(old, self.helper.history(dict(ok=True, items=[], state='idle', staged=False)), 0, '')
        QTest.qWait(20)
        self.assertEqual(self.window.property('previousCheckState'), 'loading')
        self.assertFalse(self.item('rollbackPc').property('enabledPill'))
        self.assertFalse(self.window.property('updateRestartReady'))
        self.helper.hold_history = False
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true,"staged":true}', 0, '')
        self.wait_for(lambda: self.window.property('updateRestartReady'))
        self.assertFalse(self.window.property('previous').toVariant()['pending'])

    def test_automatic_work_blocks_conflicting_actions_and_refresh_restores_them(self):
        saved = dict(version='0.9.8-9', date='2026-11-24', pending=False)
        self.helper.replies['previous'] = json.dumps(dict(ok=True, previous=saved))
        self.helper.replies['update-history'] = self.helper.history(dict(ok=True, items=[], state='running', staged=False))
        select_settings_page(self.window, 'updates')
        self.wait_for(lambda: self.window.property('systemChangeBusy'))
        self.assertFalse(self.item('rollbackPc').property('enabledPill'))
        self.assertFalse(self.item('updateAction').property('enabledPill'))
        self.assertEqual(self.item('updateAction').property('text'), 'Installing…')
        for action in ('goBack', 'installUpdates', 'checkUpdates'): QMetaObject.invokeMethod(self.window, action)
        self.assertFalse(any(c[1] in ('rollback','update','update-check') for c in self.helper.commands))
        self.helper.replies['update-history'] = self.helper.history(dict(ok=True, items=[], state='idle', staged=True))
        QMetaObject.invokeMethod(self.window, 'loadUpdateHistory')
        self.wait_for(lambda: not self.window.property('systemChangeBusy'))
        self.assertTrue(self.item('stagedUpdateRestart').property('enabledPill'))

    def test_beta_lookup_failure_has_retry_and_only_a_successful_empty_result_says_none(self):
        self.helper.replies["update-check"] = '{"ok":true,"system":false,"apps":0,"beta":null,"betaMessage":"Registry unavailable"}'
        select_settings_page(self.window, "updates")
        self.window.setProperty("showBetas", False)
        QMetaObject.invokeMethod(self.window, "flipBetas")
        self.wait_for(lambda: self.window.property("betaCheckState") == "failed")
        row, retry = self.item("betaRow"), self.item("betaCheckRetry")
        self.assertEqual(row.property("title"), self.words.i18n("Couldn't check beta versions"))
        self.assertEqual(row.property("detail"), "Registry unavailable")
        self.assertFalse(self.item("betaInstall").property("visible"))
        self.window.setProperty("betaState", "failed")
        self.window.setProperty("betaMessage", "An earlier installation failed")
        self.helper.replies["update-check"] = '{"ok":true,"system":false,"apps":0,"beta":null,"betaMessage":null}'
        retry.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("betaCheckState") == "ready")
        self.assertEqual(row.property("title"), self.words.i18n("No newer beta right now"))
        self.assertEqual(row.property("detail"), self.words.i18n("When there's one, it shows here."))
        self.assertFalse(retry.property("visible"))
        self.window.setProperty("showBetas", False)

    def test_enabling_betas_during_a_check_follows_up_without_parallel_transactions(self):
        self.helper.held_commands.add("update-check")
        select_settings_page(self.window, "updates")
        self.window.setProperty("showBetas", False)
        QMetaObject.invokeMethod(self.window, "checkUpdates")
        self.wait_for(lambda: self.helper.pending_commands)
        QMetaObject.invokeMethod(self.window, "flipBetas")
        for method in ("checkUpdates", "installUpdates", "installBeta", "goBack"):
            QMetaObject.invokeMethod(self.window, method)
        self.assertEqual(len([c for c in self.helper.commands if c[1] == "update-check"]), 1)
        self.assertFalse(any(c[1] in ("update", "install-beta", "rollback") for c in self.helper.commands))
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true,"system":false,"apps":0}', 0, "")
        self.wait_for(lambda: self.helper.pending_commands)
        self.assertIn(["helper", "update-check", "beta"], self.helper.commands)
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true,"system":false,"apps":0,"beta":null}', 0, "")
        self.wait_for(lambda: self.window.property("betaCheckState") == "ready")
        self.window.setProperty("showBetas", False)

    def test_old_beta_choice_cannot_revive_an_offer_and_new_offer_clears_old_install_result(self):
        self.helper.held_commands.add("update-check")
        select_settings_page(self.window, "updates")
        self.window.setProperty("showBetas", False)
        QMetaObject.invokeMethod(self.window, "flipBetas")
        self.wait_for(lambda: self.helper.pending_commands)
        QMetaObject.invokeMethod(self.window, "flipBetas")
        QMetaObject.invokeMethod(self.window, "flipBetas")
        def result(number):
            return json.dumps(dict(ok=True, system=False, apps=0,
                beta=dict(version="0.9.9-1", number=number, tag=f"0.9.9-1-beta.{number}")))
        self.helper.complete(self.helper.pending_commands.pop(), result(2), 0, "")
        self.wait_for(lambda: self.helper.pending_commands)
        self.assertIsNone(self.window.property("betaFound"))
        self.helper.complete(self.helper.pending_commands.pop(), result(3), 0, "")
        self.wait_for(lambda: self.window.property("betaCheckState") == "ready")
        self.assertIn("beta 3", self.item("betaRow").property("title"))
        self.window.setProperty("betaState", "done")
        self.window.setProperty("betaStaged", True)
        QMetaObject.invokeMethod(self.window, "checkUpdates")
        self.wait_for(lambda: self.helper.pending_commands)
        self.helper.complete(self.helper.pending_commands.pop(), result(4), 0, "")
        self.wait_for(lambda: self.window.property("betaCheckState") == "ready")
        self.assertIn("beta 4", self.item("betaRow").property("title"))
        self.assertTrue(self.item("betaInstall").property("visible"))
        self.assertEqual(self.window.property("betaState"), "")
        self.assertFalse(any(c[1] == "install-beta" for c in self.helper.commands))
        self.window.setProperty("showBetas", False)

    def test_notification_audio_can_retry_adjust_volume_and_play(self):
        self.helper.replies["notification-audio"] = '{"ok":false}'
        select_settings_page(self.window, "sound")
        self.wait_for(lambda: self.window.property("notificationAudio").toVariant().get("ok") is False)
        row = next(item for item in self.window.findChildren(QObject)
                   if item.property("title") == self.words.i18n("Preview notification sound"))
        button = next(item for item in row.findChildren(QObject)
                      if item.metaObject().indexOfProperty("enabledPill") >= 0)
        slider_row = next(item for item in self.window.findChildren(QObject)
                          if item.property("title") == self.words.i18n("Notification volume"))
        slider = next(item for item in slider_row.findChildren(QObject)
                      if item.metaObject().indexOfProperty("pressed") >= 0 and item.metaObject().indexOfProperty("from") >= 0)
        self.assertFalse(slider.property("enabled"))
        self.assertTrue(button.property("enabled"))
        self.assertEqual(button.property("text"), self.words.i18n("Try again"))
        self.helper.replies["notification-audio"] = '{"ok":true,"volume":35}'
        button.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: slider.property("enabled") and slider.property("value") == 35)

        self.helper.replies["notification-audio"] = '{"ok":true,"volume":36}'
        slider.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Right)
        self.wait_for(lambda: ["helper", "notification-audio", "36"] in self.helper.commands)
        self.wait_for(lambda: button.property("enabled"))
        self.assertEqual(button.property("text"), self.words.i18n("Play test"))
        self.helper.replies["notification-audio-test"] = '{"ok":true}'
        button.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertIn(["helper", "notification-audio-test"], self.helper.commands)

    def test_reopening_updates_shows_restart_for_a_downloaded_update_without_a_network_check(self):
        self.helper.replies["update-history"] = '{"ok":false,"items":[],"state":"idle","staged":true}'
        select_settings_page(self.window, "updates")
        action = self.window.findChild(QObject, "stagedUpdateRestart")
        check = self.window.findChild(QObject, "updateAction")
        self.assertIsNotNone(action)
        self.assertIsNotNone(check)
        self.wait_for(lambda: action.property("visible"))
        self.assertEqual(action.property("text"), self.words.i18n("Restart now"))
        self.assertEqual(check.property("text"), self.words.i18n("Check for updates"))
        self.assertNotIn(["helper", "update-check"], self.helper.commands)
        self.assertNotIn(["helper", "update"], self.helper.commands)

        self.assertTrue(QMetaObject.invokeMethod(action, "clicked"))
        self.assertIn(["helper", "restart"], self.helper.commands)

        self.helper.replies["update-history"] = '{"ok":true,"items":[],"state":"idle","staged":false}'
        self.assertTrue(QMetaObject.invokeMethod(self.window, "loadUpdateHistory"))
        self.wait_for(lambda: not action.property("visible"))

    def test_failed_restart_reports_failure_and_successful_retry_clears_it(self):
        self.helper.replies["update-history"] = '{"ok":true,"items":[],"staged":true}'
        self.helper.replies["restart"] = '{"ok":false}'
        select_settings_page(self.window, "updates")
        action = self.window.findChild(QObject, "stagedUpdateRestart")
        feedback = self.window.findChild(QObject, "restartFeedback")
        self.wait_for(lambda: action.property("visible"))
        QMetaObject.invokeMethod(action, "clicked")
        self.wait_for(lambda: bool(self.window.property("restartProblem")))
        self.assertTrue(feedback.property("visible"))
        self.assertEqual(feedback.property("title"), self.words.i18n("Couldn’t open the restart confirmation. Try again."))
        self.assertTrue(self.window.property("updateStaged"))
        self.helper.replies["restart"] = '{"ok":true}'
        retry = next(item for item in feedback.findChildren(QObject) if item.property("text") == self.words.i18n("Try again"))
        QMetaObject.invokeMethod(retry, "clicked")
        self.wait_for(lambda: not self.window.property("restartProblem"))
        self.assertEqual(self.helper.commands.count(["helper", "restart"]), 2)

    def test_a_status_reply_started_before_install_cannot_hide_restart(self):
        self.helper.hold_history = True
        self.helper.replies["update-check"] = '{"ok":true,"system":true,"version":"0.9.8-8"}'
        self.helper.replies["update"] = '{"ok":true,"staged":true}'
        select_settings_page(self.window, "updates")
        action = self.window.findChild(QObject, "updateAction")
        self.assertIsNotNone(action)
        self.wait_for(lambda: self.helper.pending_history)
        self.assertTrue(QMetaObject.invokeMethod(action, "clicked"))
        self.wait_for(lambda: self.window.property("updateState") == "available")
        self.assertTrue(QMetaObject.invokeMethod(action, "clicked"))
        self.wait_for(lambda: self.window.property("updateState") == "done")
        self.assertTrue(self.window.property("updateStaged"))
        self.assertFalse(action.property("restartReady"), "Wait for the coherent post-install read")
        self.helper.complete(self.helper.pending_history.pop(), '{"ok":true,"items":[],"state":"idle","staged":false}', 0, "")
        self.wait_for(lambda: self.helper.pending_history)
        self.assertTrue(self.window.property("updateStaged"))
        self.assertFalse(action.property("restartReady"))
        self.helper.complete(self.helper.pending_history.pop(), '{"ok":true,"items":[],"state":"idle","staged":true}', 0, "")
        self.wait_for(lambda: not self.window.property("updateHistoryBusy"))
        self.assertTrue(action.property("restartReady"))

    def test_restart_follows_the_staged_update_even_if_an_app_update_fails(self):
        select_settings_page(self.window, "updates")
        action = self.window.findChild(QObject, "updateAction")
        self.assertIsNotNone(action)
        self.helper.replies["update-check"] = '{"ok":true,"system":true,"version":"0.9.8-5"}'
        for reply, state, restart_ready in (
            ({"ok": True, "staged": False}, "done", False),
            ({"ok": False, "staged": True, "message": "App update failed"}, "failed", True),
        ):
            with self.subTest(reply=reply):
                self.window.setProperty("updateState", "idle")
                self.helper.replies["update"] = json.dumps(reply)
                action.forceActiveFocus()
                QTest.keyClick(self.window, Qt.Key_Return)
                self.wait_for(lambda: self.window.property("updateState") == "available")
                self.assertEqual(action.property("text"), self.words.i18n("Install"))
                QTest.keyClick(self.window, Qt.Key_Return)
                self.wait_for(lambda: self.window.property("updateState") == state)
                self.wait_for(lambda: self.window.property("previousCheckState") == "ready")
                self.assertEqual(action.property("restartReady"), restart_ready)

    def test_app_remote_failure_keeps_the_system_install_button_available(self):
        select_settings_page(self.window, "updates")
        action = self.window.findChild(QObject, "updateAction")
        message = "App updates couldn't be checked. Remote unavailable."
        self.helper.replies["update-check"] = json.dumps(dict(ok=True, system=True,
            version="0.9.8-5", apps=0, message=message))
        action.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("updateState") == "available")
        self.assertEqual(action.property("text"), self.words.i18n("Install"))
        self.assertEqual(self.window.property("updateMessage"), message)
        self.helper.replies["update"] = '{"ok":true,"staged":true}'
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("updateState") == "done")
        self.wait_for(lambda: self.window.property("previousCheckState") == "ready")
        self.assertTrue(action.property("restartReady"))

    def test_personal_automatic_updates_keep_controls_and_feedback_consistent(self):
        select_settings_page(self.window, "updates")
        action = self.window.findChild(QObject, "updateAction")
        detail = self.window.findChild(QObject, "personalUpdateStatus")
        self.assertIsNotNone(detail)
        for state in ('running', 'retry', 'failed', 'skipped', 'done', 'idle', 'unavailable'):
            with self.subTest(state=state):
                self.helper.replies['update-history'] = json.dumps(dict(ok=True, items=[], state='idle', staged=False, personal=state))
                self.assertTrue(QMetaObject.invokeMethod(self.window, 'loadUpdateHistory'))
                self.wait_for(lambda: self.window.property('personalUpdateState') == state)
                self.assertTrue(detail.property('text'))
                self.assertEqual(self.window.property('systemChangeBusy'), state == 'running')
                self.assertEqual(action.property('enabled'), state != 'running')
                if state == 'running': self.assertEqual(action.property('text'), self.words.i18n('Installing…'))
                poll = self.window.findChild(QObject, 'updateHistoryPoll')
                self.assertEqual(poll.property('running'), state in ('running', 'retry'))
                self.assertEqual(poll.property('interval'), 30000 if state == 'retry' else 3000)

    def test_personal_only_offer_installs_and_failed_personal_apps_keep_restart(self):
        select_settings_page(self.window, 'updates')
        action = self.window.findChild(QObject, 'updateAction')
        self.helper.replies['update-check'] = json.dumps(dict(ok=True, system=False, apps=2, userApps=2))
        self.helper.replies['update'] = json.dumps(dict(ok=False, staged=True, message="Your personal apps couldn't update. Try again."))
        action.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property('updateState') == 'available')
        self.assertEqual(action.property('text'), self.words.i18n('Install'))
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property('updateState') == 'failed')
        self.wait_for(lambda: action.property('restartReady'))
        self.assertIn('personal apps', self.window.property('updateMessage'))

    def test_unreadable_update_check_recovers_without_losing_a_pending_restart(self):
        self.helper.held_commands = {"update-check"}
        self.helper.replies["update-history"] = '{"ok":true,"items":[],"state":"idle","staged":true}'
        select_settings_page(self.window, "updates")
        action = self.window.findChild(QObject, "updateAction")
        restart = self.window.findChild(QObject, "stagedUpdateRestart")
        self.wait_for(lambda: restart.property("visible"))
        for response, code in (("null", 0), ('{"ok":true}', 0),
                               ('{"ok":true,"system":false,"apps":0}', 1)):
            with self.subTest(response=response, code=code):
                QMetaObject.invokeMethod(action, "clicked")
                self.wait_for(lambda: self.helper.pending_commands)
                self.helper.complete(self.helper.pending_commands.pop(), response, code, "")
                self.wait_for(lambda: self.window.property("updateState") == "failed")
                self.assertTrue(action.property("enabled"))
                self.wait_for(lambda: action.property("restartReady"))
                self.window.setProperty("updateState", "")
        self.helper.held_commands.clear()
        self.helper.replies["update-check"] = '{"ok":true,"system":false,"apps":0}'
        QMetaObject.invokeMethod(action, "clicked")
        self.wait_for(lambda: self.window.property("updateState") == "none")
        self.assertTrue(restart.property("visible"))

    def test_interrupted_install_reply_returns_controls_for_retry(self):
        self.helper.held_commands = {"update"}
        select_settings_page(self.window, "updates")
        action = self.window.findChild(QObject, "updateAction")
        for response, code in (("null", 0), ('{"ok":true,"staged":false}', 1)):
            with self.subTest(response=response, code=code):
                self.window.setProperty("updateState", "available")
                QMetaObject.invokeMethod(action, "clicked")
                self.wait_for(lambda: self.helper.pending_commands)
                self.helper.complete(self.helper.pending_commands.pop(), response, code, "")
                self.wait_for(lambda: self.window.property("updateState") == "failed")
                self.assertEqual(action.property("text"), self.words.i18n("Try again"))
                self.assertTrue(action.property("enabled"))

    def test_beta_failure_recovers_and_a_disabled_beta_offer_stays_hidden(self):
        beta = {"version": "0.9.8-8", "number": 1, "tag": "0.9.8-8-beta.1"}
        self.helper.held_commands = {"update-check", "install-beta"}
        select_settings_page(self.window, "updates")
        self.window.setProperty("showBetas", True)
        self.window.setProperty("betaFound", beta)
        self.window.setProperty("betaChecked", True)
        install = self.window.findChild(QObject, "betaInstall")
        self.wait_for(lambda: not self.window.property("updateHistoryBusy"))
        self.helper.replies["update-history"] = '{"ok":true,"items":[],"state":"idle","staged":true}'
        QMetaObject.invokeMethod(install, "clicked")
        self.wait_for(lambda: self.helper.pending_commands)
        self.helper.complete(self.helper.pending_commands.pop(), "null", 0, "")
        self.wait_for(lambda: self.window.property("betaState") == "failed")
        self.assertTrue(install.property("enabled"))
        self.wait_for(lambda: self.window.property("updateStaged"))

        action = self.window.findChild(QObject, "updateAction")
        QMetaObject.invokeMethod(action, "clicked")
        self.wait_for(lambda: self.helper.pending_commands)
        QMetaObject.invokeMethod(self.window, "flipBetas")
        self.assertFalse(self.window.property("showBetas"))
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(dict(ok=True, system=False,
                              apps=0, beta=beta)), 0, "")
        self.wait_for(lambda: self.window.property("updateState") == "none")
        self.assertFalse(self.window.property("betaChecked"))
        self.assertIsNone(self.window.property("betaFound"))

    def test_betas_show_only_when_asked_and_install_only_from_their_own_button(self):
        beta = {"version": "0.9.8-7", "number": 1, "tag": "0.9.8-7-beta.1",
                "notes": "https://github.com/HappyHamster135/Monet/releases/tag/v0.9.8-7-beta.1"}
        # The choice is kept (QtCore's Settings): each test starts and ends with it off.
        self.window.setProperty("showBetas", False)
        self.helper.replies["about"] = json.dumps({"monet": "0.9.8-6", "beta": 0})
        self.helper.replies["update-check"] = json.dumps(dict(ok=True, system=False, apps=0, beta=beta, betaMessage=None))
        select_settings_page(self.window, "updates")
        self.wait_for(lambda: self.item("updateTitle").property("text") == "Monet 0.9.8-6")
        switch, row, action = self.item("betaSwitch"), self.item("betaRow"), self.item("updateAction")
        self.assertFalse(self.window.property("showBetas"))
        self.assertFalse(row.property("visible"))

        # Off, the normal check never asks for a beta.
        action.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("updateState") == "none")
        self.assertIn(["helper", "update-check"], self.helper.commands)
        self.assertFalse(row.property("visible"))

        # Turned on, it looks at once and shows the beta, with its notes; nothing installs.
        switch.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("betaCheckState") == "ready")
        self.assertIn(["helper", "update-check", "beta"], self.helper.commands)
        self.assertEqual(row.property("title"), "Monet 0.9.8-7 beta 1")
        self.assertIn("Not fully tested yet", row.property("detail"))
        self.assertTrue(self.item("betaNotes").property("visible"))
        install = self.item("betaInstall")
        self.assertEqual(install.property("text"), self.words.i18n("Install beta"))
        self.assertFalse(any(command[1] in ("update", "install-beta") for command in self.helper.commands))

        # Install beta: exactly the one shown, then a restart.
        self.helper.replies["install-beta"] = '{"ok":true,"staged":true,"message":"Done. Restart your PC to use the beta."}'
        install.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("betaState") == "done")
        self.assertIn(["helper", "install-beta", "0.9.8-7-beta.1"], self.helper.commands)
        self.assertFalse(any(command[1] == "update" for command in self.helper.commands))
        self.wait_for(lambda: self.item("betaRestart").property("visible"))
        self.assertFalse(install.property("visible"))

        # Turned off: no beta shown, and the check is the release's again.
        switch.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: not row.property("visible"))
        count = self.helper.commands.count(["helper", "update-check"])
        action.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.helper.commands.count(["helper", "update-check"]) == count + 1)

    def test_a_beta_says_so_and_its_release_is_not_called_fixes(self):
        self.window.setProperty("showBetas", False)
        self.helper.replies["about"] = json.dumps({"monet": "0.9.8-7", "beta": 2})
        select_settings_page(self.window, "updates")
        self.wait_for(lambda: self.item("updateTitle").property("text") == "Monet 0.9.8-7 beta 2")
        self.helper.replies["update-check"] = '{"ok":true,"system":true,"apps":0,"version":"0.9.8-7"}'
        action = self.item("updateAction")
        action.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("updateState") == "available")
        self.assertEqual(self.item("updateTitle").property("text"), "Monet 0.9.8-7 is ready")
        # No beta found, or none could be looked for: said plainly, with nothing to install.
        self.helper.replies["update-check"] = json.dumps(dict(ok=True, system=False, apps=0, beta=None,
                                                              betaMessage="Monet couldn't look for a new version."))
        self.window.setProperty("updateState", "")
        self.item("betaSwitch").forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        row = self.item("betaRow")
        self.wait_for(lambda: self.window.property("betaCheckState") == "failed")
        self.assertEqual(row.property("title"), "Couldn't check beta versions")
        self.assertEqual(row.property("detail"), "Monet couldn't look for a new version.")
        self.assertFalse(self.item("betaInstall").property("visible"))
        self.window.setProperty("showBetas", False)

    def test_saved_system_checks_distinguish_failure_from_none_and_keep_confirmed_restart(self):
        self.helper.held_commands.add("update-history")
        select_settings_page(self.window, "updates")
        row = self.item("previousStatusRow")
        refresh = self.item("previousRefresh")
        self.wait_for(lambda: self.window.property("previousCheckState") == "loading")
        self.assertIn("Checking", row.property("detail"))
        self.assertFalse(refresh.property("enabledPill"))
        QMetaObject.invokeMethod(self.window, "loadPrevious")
        self.assertEqual(self.helper.commands.count(["helper", "update-history"]), 1)
        for response, code in (("null", 0), ("[]", 0), ('{"ok":true,"previous":[]}', 0),
                               ('{"ok":true,"previous":{"pending":true}}', 0),
                               ('{"ok":true,"previous":{}}', 1)):
            ticket = self.helper.pending_commands.pop()
            self.helper.complete(ticket, response, code, "")
            self.wait_for(lambda: self.window.property("previousCheckState") == "failed")
            self.assertIn("Couldn't check", row.property("detail"))
            self.assertTrue(refresh.property("enabledPill"))
            QMetaObject.invokeMethod(self.window, "goBack")
            QMetaObject.invokeMethod(refresh, "clicked")
        ticket = self.helper.pending_commands.pop()
        self.helper.complete(ticket, self.helper.history(), 0, "")
        self.wait_for(lambda: self.window.property("previousCheckState") == "ready")
        self.assertIn("no previous system", row.property("detail"))
        self.assertFalse(self.item("rollbackPc").property("visible"))
        # A failed refresh must not erase a boot selection already confirmed by the helper.
        saved = dict(version="0.9.9-1", date="2026-11-24", pending=True)
        self.window.setProperty("previous", saved)
        QMetaObject.invokeMethod(self.window, "loadPrevious")
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":false,"previous":{}}', 0, "")
        self.wait_for(lambda: self.window.property("previousCheckState") == "failed")
        self.assertTrue(self.item("rollbackRestart").property("visible"))
        self.assertEqual(self.window.property("previous"), saved)
        self.assertFalse(any(c[1] in ("rollback", "restart") for c in self.helper.commands))

    def test_failed_rollback_never_promises_a_restart_and_allows_retry(self):
        saved = dict(version="0.9.8-9", date="2026-11-24", pending=False)
        self.helper.replies["previous"] = json.dumps(dict(ok=True, previous=saved))
        self.helper.held_commands.add("rollback")
        select_settings_page(self.window, "updates")
        row, button = self.item("previousBuildRow"), self.item("rollbackPc")
        restart = self.item("rollbackRestart")
        self.wait_for(lambda: "0.9.8-9" in row.property("title"))
        self.helper.held_commands.add("update-history")
        QMetaObject.invokeMethod(self.window, "loadPrevious")
        old_read = self.helper.pending_commands.pop()
        QMetaObject.invokeMethod(self.window, "goBack")
        self.assertNotIn(["helper", "rollback"], self.helper.commands)
        self.helper.held_commands.discard("update-history")
        self.helper.complete(old_read, self.helper.history(), 0, "")
        self.wait_for(lambda: self.window.property("previousCheckState") == "ready")
        QMetaObject.invokeMethod(button, "clicked")
        QMetaObject.invokeMethod(button, "clicked")
        self.assertTrue(self.window.property("rollbackBusy"))
        self.assertFalse(button.property("enabledPill"))
        self.assertFalse(restart.property("visible"))
        self.assertNotIn("next restart", row.property("title"))
        QMetaObject.invokeMethod(self.window, "goBack")
        self.assertEqual(self.helper.commands.count(["helper", "rollback"]), 1)
        ticket = self.helper.pending_commands.pop()
        self.helper.complete(ticket, '{"ok":false,"message":"Read-only file system"}', 0, "")
        self.wait_for(lambda: not self.window.property("rollbackBusy"))
        self.wait_for(lambda: self.window.property("previousCheckState") == "ready")
        self.assertEqual(row.property("detail"), "Read-only file system")
        self.assertTrue(button.property("enabledPill"))
        self.assertFalse(restart.property("visible"))

        # A retry changes the message only after the backend confirms the boot selection.
        QMetaObject.invokeMethod(self.window, "goBack")
        ticket = self.helper.pending_commands.pop()
        self.helper.complete(ticket, json.dumps(dict(ok=True, previous=dict(saved, pending=True))), 0, "")
        self.wait_for(lambda: restart.property("visible"))
        self.assertIn("next restart", row.property("title"))
        self.assertFalse(self.window.property("rollbackProblem"))
        self.helper.complete(old_read, json.dumps(saved), 0, "")
        QTest.qWait(20)
        self.assertTrue(restart.property("visible"), "An older status read must not undo the confirmed rollback")
        self.assertNotIn(["helper", "restart"], self.helper.commands)
        QMetaObject.invokeMethod(self.window, "goBack")
        self.assertEqual(self.helper.commands.count(["helper", "rollback"]), 2)

    def test_malformed_or_failed_rollback_response_never_sets_pending(self):
        saved = dict(version="0.9.8-9", date="2026-11-24", pending=False)
        self.helper.replies["previous"] = json.dumps(dict(ok=True, previous=saved))
        self.helper.held_commands.add("rollback")
        select_settings_page(self.window, "updates")
        self.wait_for(lambda: self.window.property("previous").toVariant().get("version") == "0.9.8-9")
        for response, code in (("bad", 0), ("null", 0), ('{"ok":true}', 0),
                               (json.dumps(dict(ok=True, previous=dict(saved, pending=True))), 1)):
            QMetaObject.invokeMethod(self.window, "goBack")
            ticket = self.helper.pending_commands.pop()
            self.helper.complete(ticket, response, code, "")
            self.wait_for(lambda: bool(self.window.property("rollbackProblem")))
            self.wait_for(lambda: self.window.property("previousCheckState") == "ready")
            self.assertFalse(self.window.property("previous").toVariant()["pending"])
            self.assertFalse(self.item("rollbackRestart").property("visible"))

    def test_rollback_labels_distinguish_betas_rebuilds_and_local_test_systems(self):
        self.helper.replies["about"] = json.dumps({"monet": "0.9.8-9", "beta": 3})
        self.helper.replies["previous"] = json.dumps(dict(ok=True, previous=dict(version="0.9.8-9", beta=2, date="2026-11-24", build="abc12345", pending=False)))
        select_settings_page(self.window, "updates")
        row = self.item("previousBuildRow")
        self.wait_for(lambda: row.property("title") == "Go back to Monet 0.9.8-9 beta 2")
        self.assertIn("Build abc12345", row.property("detail"))
        self.assertIn("Built on 2026-11-24", row.property("detail"))
        self.window.setProperty("previous", dict(version="0.9.8-9", beta=3, sameVersion=True, date="2026-11-24"))
        self.assertEqual(row.property("title"), "Go back to the previous build of Monet 0.9.8-9 beta 3")
        self.assertIn("same version number", row.property("detail"))
        self.window.setProperty("previous", dict(version="0.9.8-9", beta=0, localBuild=True,
                                               sameVersion=True, pending=True, date="2026-11-24"))
        self.assertIn("previous build of Monet 0.9.8-9 (local build)", row.property("title"))
        self.assertIn("starts at your next restart", row.property("title"))
        self.assertFalse(self.item("rollbackPc").property("visible"))
        self.assertFalse(any(c[1] in ("rollback", "restart") for c in self.helper.commands))

    def test_updates_identifies_the_running_local_build(self):
        self.helper.replies["about"] = json.dumps({"monet": "0.9.8-9", "beta": 0, "localBuild": True})
        select_settings_page(self.window, "updates")
        self.wait_for(lambda: self.item("updateTitle").property("text") == "Monet 0.9.8-9 (local build)")

    def test_update_action_moves_below_readable_text_in_narrow_windows(self):
        self.engine.rootContext().setContextProperty('windowArea', dict(width=1280, height=960))
        select_settings_page(self.window, 'updates')
        self.window.resize(760, 600)
        grid, description, button = self.item('updateSummary'), self.item('updateDescription'), self.item('updateAction')
        self.wait_for(lambda: grid.property('compact') and button.y() >= description.y() + description.height())
        self.assertGreaterEqual(description.width(), 230)
        self.window.resize(1000, 780)
        self.wait_for(lambda: not grid.property('compact') and button.x() > description.x() + description.width())
        self.assertGreaterEqual(description.width(), 230)

    def test_download_review_requires_confirmation_and_scan_has_its_own_status(self):
        key = 'b' * 32
        downloads = dict(state="active", checked=1000, count=1, events=[
            dict(id=key, name="<b>sample</b>.exe", signature="Monet.Test", time=1000, result="quarantined")])
        state = dict(secureBoot="on", encrypted=True, encryptionSetup="complete", downloads=downloads,
                     firewall="on", selinux="enforcing", autoUpdates="on",
                     updateWaiting=False, network={"complete": True, "devices": []})
        self.helper.replies["security"] = json.dumps(state)
        self.helper.replies["firmware-check"] = '{"ok":true,"updates":[]}'
        self.helper.replies["download-protection"] = '{"ok":true}'
        self.helper.replies["download-status"] = json.dumps(dict(downloads, checked=2000))
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        self.assertEqual(self.item("security-overview").property("title"), "Review download protection.")
        self.assertEqual(self.item("security-detection-" + key).property("title"), "<b>sample</b>.exe")
        QMetaObject.invokeMethod(self.item("security-delete-" + key), "clicked")
        self.assertIn("Permanently", self.item("security-detection-" + key).property("detail"))
        QMetaObject.invokeMethod(self.item("security-restore-" + key), "clicked")  # Cancel
        QMetaObject.invokeMethod(self.item("security-restore-" + key), "clicked")
        self.assertIn(".blocked", self.item("security-detection-" + key).property("detail"))
        self.assertFalse(any(c[1] == "download-protection" for c in self.helper.commands))
        QMetaObject.invokeMethod(self.item("security-confirm-" + key), "clicked")
        self.wait_for(lambda: not self.window.property("securityFixing"))
        self.assertIn(["helper", "download-protection", "restore", key], self.helper.commands)
        scan = self.item("security-download-scan")
        QMetaObject.invokeMethod(scan, "clicked")
        self.assertEqual(scan.property("text"), "Checking…")
        self.assertIn(["helper", "download-protection", "scan"], self.helper.commands)
        QTest.qWait(3100)
        self.wait_for(lambda: scan.property("text") == "Scan now")
        self.assertIn(["helper", "download-status"], self.helper.commands)

    def test_security_shows_unknown_and_pending_checks_in_the_overview(self):
        state = dict(secureBoot="on", encrypted=True, encryptionSetup="complete",
                     firewall="unavailable", selinux="enforcing", autoUpdates="on",
                     updateWaiting=False, network={"known": True, "devices": []})
        self.helper.replies["security"] = json.dumps(state)
        self.helper.replies["firmware-check"] = '{"ok":true,"updates":[]}'
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        overview = self.window.findChild(QObject, "security-overview")
        self.assertIn("couldn’t be completed", overview.property("title"))

        self.helper.replies["security"] = json.dumps(dict(state, firewall="on", encryptionSetup="pending"))
        QMetaObject.invokeMethod(self.window, "loadSecurity", Q_ARG("QVariant", False))
        self.wait_for(lambda: overview.property("title") == "Finishing disk encryption.")
        action = self.window.findChild(QObject, "security-overview-action")
        action.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.findChild(QObject, "search-security-device").hasActiveFocus())

    def test_security_waits_for_the_first_result_before_showing_errors(self):
        self.helper.held_commands.add("security")
        select_settings_page(self.window, "security")
        self.wait_for(lambda: bool(self.helper.pending_commands))
        self.assertFalse(self.window.property("securityChecked"))
        self.assertEqual(self.item("security-overview").property("title"), "Checking this PC…")
        titles = {"Secure Boot", "Encryption", "App isolation", "Firewall",
                  "Ports for nearby devices", "Automatic updates", "Recent activity"}
        rows = {row.property("title"): row for row in self.window.findChildren(QObject)
                if row.metaObject().indexOfProperty("detail") >= 0 and row.property("title") in titles}
        self.assertEqual(rows.keys(), titles)
        for row in rows.values():
            self.assertEqual(row.property("detail"), "")

        self.helper.complete(self.helper.pending_commands.pop(), "{}", 1, "")
        self.wait_for(lambda: self.window.property("securityChecked"))
        for row in rows.values():
            self.assertIn("couldn’t", row.property("detail").lower())

    def test_security_does_not_turn_a_failed_firewall_action_into_success(self):
        self.helper.replies["security"] = '{"secureBoot":"on","firewall":"off"}'
        self.helper.held_commands.add("firewall-on")
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        action = self.window.findChild(QObject, "security-overview-action")
        action.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: self.window.property("securityFixing") == "firewall-on")
        self.helper.complete(self.helper.pending_commands.pop(), "{}", 1, "")
        self.wait_for(lambda: bool(self.window.property("securityProblem"))
                      and not self.window.property("securityChecking"))
        self.assertEqual(self.window.findChild(QObject, "security-overview").property("title"), "The firewall is off.")

    def test_security_ignores_a_firewall_snapshot_started_before_a_change(self):
        network = dict(known=True, complete=True, sharingAsDefault=False, devices=[],
                       sharing={"apps": [], "ports": []},
                       appPorts=dict.fromkeys(("games", "localsend", "syncthing", "sunshine", "deskflow"), []))
        state = dict(secureBoot="on", firewall="on", networkActions=True, network=network)
        self.helper.replies.update(security=json.dumps(state), **{"firewall-sharing": '{"ok":true}'})
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        games = self.item("security-sharing-app-games")
        self.assertFalse(games.property("checked"))

        self.helper.held_commands.add("security")
        QMetaObject.invokeMethod(self.window, "loadSecurity", Q_ARG("QVariant", False))
        old = self.helper.pending_commands.pop()
        games.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Space)
        self.wait_for(lambda: bool(self.helper.pending_commands))
        new = self.helper.pending_commands.pop()
        self.assertIn(["helper", "firewall-sharing", "games", "on"], self.helper.commands)
        self.assertFalse(games.property("tappable"))

        updated = dict(state, network=dict(network, sharing={"apps": ["games"], "ports": []}))
        self.helper.complete(new, json.dumps(updated), 0, "")
        self.wait_for(lambda: games.property("checked") and games.property("tappable"))
        self.helper.complete(old, json.dumps(state), 0, "")
        self.assertTrue(games.property("checked"))
        self.assertFalse(self.window.property("securityChecking"))
        self.assertTrue(games.hasActiveFocus())
        for key, text in ((Qt.Key_Space, " "), (Qt.Key_Return, "\r"), (Qt.Key_Enter, "\r")):
            with self.subTest(repeated_key=key):
                repeat = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, text, True)
                self.app.sendEvent(self.window, repeat)
                self.assertNotIn(["helper", "firewall-sharing", "games", "off"], self.helper.commands)

    def test_security_network_controls_can_be_tabbed_and_activated(self):
        profile = dict(interface="eth0", uuid="6ac182e3-476f-4074-9600-c591f288c71c", name="Wired",
                       zone="monet", changeable=True)
        network = dict(known=True, complete=True, sharingAsDefault=False, devices=[profile],
                       sharing={"apps": [], "ports": [{"name": "Test", "port": "tcp/8765"}]},
                       appPorts=dict.fromkeys(("games", "localsend", "syncthing", "sunshine", "deskflow"), []))
        state = dict(secureBoot="on", firewall="on", firewallStrict=True, networkActions=True, network=network)
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        self.item("search-security-network").forceActiveFocus(Qt.TabFocusReason)
        view = self.item("settingsScroller")
        actions = (
            ("security-default-firewall", Qt.Key_Return, ["firewall-strict", "off"]),
            ("security-sharing-profile-eth0", Qt.Key_Enter, ["firewall-network", profile["uuid"], "on"]),
            ("security-sharing-app-games", Qt.Key_Space, ["firewall-sharing", "games", "on"]),
            ("security-sharing-port-tcp/8765", Qt.Key_Return, ["firewall-remove-port", "tcp/8765"]),
        )
        for name, _, _ in actions:
            control = self.item(name)
            for _ in range(8):
                QTest.keyClick(self.window, Qt.Key_Tab)
                if control.hasActiveFocus():
                    break
            self.assertTrue(control.hasActiveFocus(), name)
            self.wait_for(lambda: 0 <= control.mapToItem(view, QPointF()).y() <= view.height() - control.height())

        for name, key, command in actions:
            with self.subTest(control=name):
                self.helper.replies[command[0]] = '{"ok":true}'
                self.item(name).forceActiveFocus(Qt.TabFocusReason)
                QTest.keyClick(self.window, key)
                self.wait_for(lambda: not self.window.property("securityFixing"))
                self.assertEqual(self.helper.commands.count(["helper", *command]), 1)

    def test_security_firmware_and_legacy_rules_review_focuses_cancel(self):
        self.helper.replies["security"] = json.dumps(dict(
            secureBoot="off", keyTrusted=True, firmwareRestartAvailable=True, encrypted=False, firewall="on", networkActions=True,
            network=dict(known=True, devices=[], legacy=True, legacyPorts=[{"port": "7777"}]),
        ))
        self.helper.replies["firewall-clear-legacy"] = '{"ok":false}'
        self.helper.replies["firmware-setup"] = '{"ok":false}'
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))

        for name, command in (("firmware", "firmware-setup"), ("legacy", "firewall-clear-legacy")):
            with self.subTest(action=name):
                review = self.item(f"security-{name}-review")
                review.forceActiveFocus(Qt.TabFocusReason)
                QTest.keyClick(self.window, Qt.Key_Return)
                cancel = self.item(f"security-{name}-cancel")
                self.assertTrue(cancel.hasActiveFocus())
                repeat = QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier, "\r", True)
                self.app.sendEvent(self.window, repeat)
                self.assertTrue(cancel.hasActiveFocus())
                self.assertNotIn(["helper", command], self.helper.commands)
                QTest.keyClick(self.window, Qt.Key_Escape)
                self.assertTrue(self.window.isVisible())
                self.assertTrue(review.hasActiveFocus())
                confirm = self.item(f"security-{name}-confirm")
                self.assertFalse(confirm.isVisible())

                QTest.keyClick(self.window, Qt.Key_Space)
                self.assertTrue(cancel.hasActiveFocus())
                QTest.keyClick(self.window, Qt.Key_Enter)
                self.assertTrue(review.hasActiveFocus())
                self.assertNotIn(["helper", command], self.helper.commands)

                QTest.keyClick(self.window, Qt.Key_Enter)
                QTest.keyClick(self.window, Qt.Key_Tab)
                self.assertTrue(confirm.hasActiveFocus())
                QTest.keyClick(self.window, Qt.Key_Return)
                self.wait_for(lambda: bool(self.window.property("securityProblem")))
                self.assertEqual(self.helper.commands.count(["helper", command]), 1)
                self.assertFalse(confirm.isVisible())
                self.wait_for(lambda: not self.window.property("securityChecking"))

    def test_security_hides_firmware_restart_without_the_session_method(self):
        state = dict(secureBoot="off", keyTrusted=True, firmwareRestartAvailable=False, encrypted=False)
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        review = self.item("security-firmware-review")
        self.assertFalse(review.isVisible())
        self.assertIn("at startup", self.item("search-security-device").property("detail"))

        self.helper.replies["security"] = json.dumps(dict(state, firmwareRestartAvailable=True))
        QMetaObject.invokeMethod(self.window, "loadSecurity", Q_ARG("QVariant", False))
        self.wait_for(review.isVisible)
        review.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertTrue(self.item("security-firmware-confirm").isVisible())

        self.helper.replies["security"] = json.dumps(state)
        QMetaObject.invokeMethod(self.window, "loadSecurity", Q_ARG("QVariant", False))
        self.wait_for(lambda: self.window.property("securityConfirmation") == "")
        self.assertFalse(review.isVisible())
        self.assertNotIn(["helper", "firmware-setup"], self.helper.commands)

    def test_failed_boot_checks_do_not_offer_the_bios_as_a_shortcut(self):
        state = dict(secureBoot="off", keyTrusted=True, firmwareRestartAvailable=True, encrypted=True,
                     encryptionSetup="complete", thinkPad=True, thirdPartyCA=False, secureBootStage="check-boot")
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        row = self.item("search-security-device")
        retry = self.item("security-boot-recheck")
        for text, next_stage in [("signed kernel", "check-firmware"), ("administrator", "check-recovery"),
                                 ("disk recovery", "check-update"), ("pending OS update", "update")]:
            self.assertIn(text, row.property("detail"))
            self.assertTrue(retry.isVisible())
            self.assertEqual(retry.property("text"), "Check again")
            for name in ("firmware-review", "firmware-confirm", "boot-review", "boot-confirm", "recovery-saved"):
                self.assertFalse(self.item("security-" + name).isVisible(), name)
            state.update(secureBootStage=next_stage, updateWaiting=next_stage == "update")
            self.helper.replies["security"] = json.dumps(state)
            QMetaObject.invokeMethod(retry, "clicked")
            self.wait_for(lambda: not self.window.property("securityChecking"))
        self.assertIn("restart normally", row.property("detail"))
        self.assertEqual(retry.property("text"), "View update")
        QMetaObject.invokeMethod(retry, "clicked")
        self.wait_for(lambda: self.item("settingsScroller").property("contentY") > 100)
        self.assertFalse(self.item("security-firmware-review").isVisible())
        self.assertEqual(self.helper.commands.count(["helper", "security"]), 5)
        self.assertFalse({"restart", "secure-boot-apply", "firmware-setup", "trust-key"}
                         & {command[1] for command in self.helper.commands})

    def test_secure_boot_can_retry_failed_readings_without_entering_the_bios(self):
        self.window.resize(760, 730)
        state = dict(secureBoot="unknown", keyTrusted=True, firmwareRestartAvailable=True, encrypted=True,
                     encryptionSetup="complete", thinkPad=True, thirdPartyCA=False, secureBootStage="")
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        row = self.item("search-security-device")
        retry = self.item("security-boot-recheck")
        view = self.item("settingsScroller")
        for detail, next_state in [
                ("check Secure Boot", dict(secureBoot="off", keyTrusted=None)),
                ("kernel key", dict(keyTrusted=True, secureBootStage="check-controls")),
                ("read the Secure Boot settings", dict(secureBootStage="check-certificate")),
                ("third-party UEFI certificate", dict(secureBootStage="requesting")),
                ("request is in progress", dict(secureBootStage="certificate"))]:
            self.assertIn(detail, row.property("detail"))
            self.assertTrue(retry.isVisible())
            self.assertTrue(retry.isEnabled())
            for name in ("firmware-review", "firmware-confirm", "boot-review", "boot-confirm", "recovery-saved"):
                self.assertFalse(self.item("security-" + name).isVisible(), name)
            state.update(next_state)
            self.helper.replies["security"] = json.dumps(state)
            retry.forceActiveFocus(Qt.TabFocusReason)
            if detail == "kernel key":
                view.setProperty("contentY", view.property("contentY") + row.mapToItem(view, QPointF()).y() + 46)
            QTest.keyClick(self.window, Qt.Key_Return)
            self.wait_for(lambda: not self.window.property("securityChecking"))
            QTest.qWait(100)
            self.wait_for(lambda: 0 <= row.mapToItem(view, QPointF()).y() <= view.height() - row.height())
            if retry.isVisible():
                self.wait_for(retry.hasActiveFocus)
        self.assertFalse(retry.isVisible())
        self.assertTrue(self.item("security-boot-review").isVisible())
        self.assertEqual(self.helper.commands.count(["helper", "security"]), 6)
        self.assertFalse({"restart", "secure-boot-apply", "firmware-setup", "trust-key"}
                         & {command[1] for command in self.helper.commands})

    def test_slow_secure_boot_retry_leaves_focus_where_the_user_moved_it(self):
        state = dict(secureBoot="off", keyTrusted=True, encrypted=True, encryptionSetup="complete",
                     canCheckRecovery=True, canAddRecovery=True, secureBootStage="check-controls")
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        self.helper.held_commands.add("security")
        retry = self.item("security-boot-recheck")
        retry.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: bool(self.helper.pending_commands))
        elsewhere = self.item("settingsSearch")
        elsewhere.forceActiveFocus(Qt.TabFocusReason)
        self.assertTrue(elsewhere.hasActiveFocus())
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(state), 0, "")
        self.wait_for(lambda: not self.window.property("securityChecking"))
        QTest.qWait(50)
        self.assertTrue(elsewhere.hasActiveFocus())

    def test_small_screen_keeps_boot_review_and_recovery_check_together(self):
        self.engine.rootContext().setContextProperty('windowArea', dict(width=640, height=450))
        self.window.resize(608, 402)
        self.helper.replies["security"] = json.dumps(dict(
            secureBoot="off", keyTrusted=True, firmwareRestartAvailable=True, thinkPad=True,
            thirdPartyCA=False, encrypted=True, encryptionSetup="complete", secureBootStage="certificate"))
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        review = self.item("security-boot-review")
        QMetaObject.invokeMethod(review, "clicked")
        cancel = self.item("security-firmware-cancel")
        confirm = self.item("security-boot-confirm")
        ack = self.item("security-recovery-saved")
        warning = self.item("search-security-device")
        scroller = self.item("settingsScroller")

        def in_view(item):
            pos = item.mapToItem(scroller, QPointF(0, 0))
            return (item.isVisible() and 0 <= pos.x() <= scroller.width() - item.width()
                    and 0 <= pos.y() <= scroller.height() - item.height())

        loader = self.item("settingsPageLoader")
        self.wait_for(lambda: not loader.property("shift") and cancel.hasActiveFocus()
                      and all(map(in_view, [warning, cancel, confirm, ack]))
                      and ack.mapToItem(scroller, QPointF(0, ack.height())).y()
                      <= confirm.mapToItem(scroller, QPointF()).y())
        # With the controls below the warning, both text insets should match.
        text = next(c for c in warning.childItems() if c.objectName() == "settingRowText")
        self.assertAlmostEqual(text.x(), warning.width() - text.width() - text.x(), delta=1)
        self.assertFalse(confirm.isEnabled())
        QTest.keyClick(self.window, Qt.Key_Tab)
        self.wait_for(ack.hasActiveFocus)
        self.assertFalse(confirm.isEnabled())
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(review.hasActiveFocus)
        self.assertFalse(ack.isVisible())
        self.assertFalse({"restart", "secure-boot-apply", "firmware-setup", "trust-key"}
                         & {command[1] for command in self.helper.commands})

    def test_tab_after_disk_acknowledgement_reaches_confirmation_and_can_leave(self):
        state = dict(secureBoot="off", keyTrusted=True, firmwareRestartAvailable=True,
                     encrypted=True, encryptionSetup="complete", canCheckRecovery=True)
        select_settings_page(self.window, "security")
        for stage in ("certificate", "enable", ""):
            with self.subTest(stage=stage):
                self.helper.replies["security"] = json.dumps(dict(state, secureBootStage=stage))
                self.window.loadSecurity(False)
                self.wait_for(lambda: not self.window.property("securityChecking"))
                prefix = "security-boot-" if stage else "security-firmware-"
                review = self.item(prefix + "review")
                confirm = self.item(prefix + "confirm")
                cancel = self.item("security-firmware-cancel")
                ack = self.item("security-recovery-saved")
                review.forceActiveFocus(Qt.TabFocusReason)
                def press(key, target):
                    QTest.keyClick(self.window, key)
                    self.wait_for(target.hasActiveFocus)
                press(Qt.Key_Return, cancel)
                press(Qt.Key_Tab, ack)
                self.assertFalse(confirm.isEnabled())
                press(Qt.Key_Space, ack)
                self.assertTrue(confirm.isEnabled())
                press(Qt.Key_Tab, confirm)
                press(Qt.Key_Tab, self.item("security-check-recovery"))
                press(Qt.Key_Backtab, confirm)
                press(Qt.Key_Backtab, ack)
                press(Qt.Key_Space, ack)
                self.assertFalse(confirm.isEnabled())
                press(Qt.Key_Tab, self.item("security-check-recovery"))
                press(Qt.Key_Backtab, ack)
                press(Qt.Key_Backtab, cancel)
                press(Qt.Key_Escape, review)
        self.assertFalse({"secure-boot-apply", "firmware-setup", "trust-key", "restart",
                          "disk-recovery-check"} & {command[1] for command in self.helper.commands})

    def test_boot_certificate_and_enable_are_separate_from_each_other_and_restart(self):
        state = dict(secureBoot="off", keyTrusted=True, firmwareRestartAvailable=True, thinkPad=True,
                     thirdPartyCA=False, encrypted=True, encryptionSetup="complete", secureBootStage="certificate")
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        review, confirm, ack = [self.item("security-" + name) for name in
                                ("boot-review", "boot-confirm", "recovery-saved")]
        self.assertTrue(review.isVisible())
        self.assertTrue(self.item("security-firmware-review").isVisible())
        view = self.item("settingsScroller")
        warning = self.item("search-security-device")
        view.setProperty("contentY", warning.mapToItem(view, QPointF()).y() + 60)
        QMetaObject.invokeMethod(review, "clicked")
        self.wait_for(lambda: 0 <= warning.mapToItem(view, QPointF()).y() <= view.height() - warning.height())
        self.assertTrue(self.item("security-firmware-cancel").hasActiveFocus())
        self.assertFalse(self.item("security-firmware-confirm").isVisible())
        self.assertTrue(ack.isVisible())
        self.assertFalse(confirm.isEnabled())
        QMetaObject.invokeMethod(confirm, "clicked")
        QMetaObject.invokeMethod(ack, "tapped")
        self.assertTrue(confirm.isEnabled())
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.assertTrue(review.hasActiveFocus())
        self.assertFalse(ack.isVisible())
        self.assertNotIn("secure-boot-apply", [c[1] for c in self.helper.commands])
        self.helper.replies["secure-boot-apply"] = '{"ok":true}'
        for stage in ("certificate", "enable"):
            if stage == "enable":
                state.update(thirdPartyCA=True, secureBootStage=stage)
                self.helper.replies["security"] = json.dumps(state)
                self.window.loadSecurity(False)
                self.wait_for(lambda: not self.window.property("securityChecking"))
            QMetaObject.invokeMethod(review, "clicked")
            self.assertTrue(confirm.isVisible())
            self.assertFalse(confirm.isEnabled())
            QMetaObject.invokeMethod(ack, "tapped")
            state.update(secureBootStage="pending")
            self.helper.replies["security"] = json.dumps(state)
            QMetaObject.invokeMethod(confirm, "clicked")
            self.wait_for(lambda: not self.window.property("securityFixing"))
            self.assertEqual(self.helper.commands.count(["helper", "secure-boot-apply", stage, "recovery-confirmed"]), 1)
            self.assertFalse(confirm.isVisible())
            self.assertFalse(self.item("security-firmware-review").isVisible())
            self.assertTrue(review.isVisible())
            self.assertNotIn(["helper", "restart"], self.helper.commands)
            self.assertNotIn(["helper", "firmware-setup"], self.helper.commands)
        QMetaObject.invokeMethod(review, "clicked")
        self.assertEqual(self.helper.commands.count(["helper", "restart"]), 1)

    def test_secure_boot_overview_tracks_the_request_without_assuming_activation(self):
        self.window.resize(760, 730)
        state = dict(secureBoot="off", keyTrusted=True, firmwareRestartAvailable=True, encrypted=True,
                     encryptionSetup="complete", firewall="on")
        for stage, requested, title, detail in [
                ("certificate", "", "two restarts", "First allow"),
                ("requesting", "", "setup is in progress", "request is in progress"),
                ("pending", "certificate", "waiting for restart", "Certificate requested"),
                ("enable", "", "Secure Boot is off", "enable Secure Boot here"),
                ("pending", "enable", "waiting for restart", "Secure Boot requested"),
                ("pending", "", "waiting for restart", "A firmware change is pending")]:
            self.helper.replies["security"] = json.dumps(dict(state, secureBootStage=stage,
                                                              secureBootRequested=requested))
            if stage == "certificate":
                select_settings_page(self.window, "security")
            else:
                self.window.loadSecurity(False)
            self.wait_for(lambda: self.window.property("securityChecked") and not self.window.property("securityChecking"))
            self.assertIn(title, self.item("security-overview").property("title"))
            label = self.item("security-overview").findChild(QObject, "settingRowTitle")
            self.wait_for(lambda: label.property("text") and not label.property("truncated"))
            self.assertIn(detail, self.item("search-security-device").property("detail"))
            QMetaObject.invokeMethod(self.item("security-overview-action"), "clicked")
            self.assertFalse(self.item("security-boot-confirm").isVisible())
            if stage == "pending":
                self.assertFalse(self.item("security-firmware-review").isVisible())
        self.assertFalse({"restart", "secure-boot-apply", "firmware-setup", "trust-key"}
                         & {command[1] for command in self.helper.commands})

    def test_boot_progress_waits_for_status_and_offers_retry_if_unreadable(self):
        self.window.resize(760, 730)
        state = dict(secureBoot="off", keyTrusted=True, firmwareRestartAvailable=True,
                     encrypted=False, secureBootStage="enable")
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        row = self.item("search-security-device")
        review = self.item("security-boot-review")
        self.helper.held_commands.update(["secure-boot-apply", "security"])
        QMetaObject.invokeMethod(review, "clicked")
        self.item("security-boot-confirm").forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: len(self.helper.pending_commands) == 1)
        view = self.item("settingsScroller")
        QTest.qWait(150)
        self.assertTrue(row.hasActiveFocus())
        self.wait_for(lambda: 0 <= row.mapToItem(view, QPointF()).y() <= view.height() - row.height())
        self.assertIn("permission to enable", row.property("detail"))
        self.assertFalse(review.isVisible())
        self.assertFalse(self.item("security-firmware-review").isVisible())
        self.window.loadSecurity(False)
        self.assertEqual(len(self.helper.pending_commands), 1)
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true}')
        self.wait_for(lambda: self.window.property("securityChecking"))
        self.assertIn("Checking the firmware response", row.property("detail"))
        elsewhere = self.item("settingsSearch")
        elsewhere.forceActiveFocus(Qt.TabFocusReason)
        self.helper.complete(self.helper.pending_commands.pop(), 'invalid')
        self.wait_for(lambda: not self.window.property("securityFixing"))
        self.assertTrue(elsewhere.hasActiveFocus())
        self.assertFalse(review.isVisible())
        self.assertIn("Couldn’t check Secure Boot", row.property("detail"))
        self.helper.held_commands.clear()
        state.update(secureBootStage="pending", secureBootRequested="enable")
        self.helper.replies["security"] = json.dumps(state)
        QMetaObject.invokeMethod(self.item("security-boot-recheck"), "clicked")
        self.wait_for(lambda: not self.window.property("securityChecking"))
        self.assertIn("Secure Boot requested", row.property("detail"))
        self.assertEqual(sum(cmd[1] == "secure-boot-apply" for cmd in self.helper.commands), 1)
        self.assertNotIn("restart", [cmd[1] for cmd in self.helper.commands])

    def test_boot_review_expires_on_refresh_and_falls_back_after_refusal(self):
        state = dict(secureBoot="off", keyTrusted=True, firmwareRestartAvailable=False,
                     encrypted=False, secureBootStage="enable")
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        review = self.item("security-boot-review")
        confirm = self.item("security-boot-confirm")
        self.assertTrue(review.isVisible())
        QMetaObject.invokeMethod(review, "clicked")
        self.assertTrue(confirm.isEnabled())
        self.window.loadSecurity(False)
        self.wait_for(lambda: not self.window.property("securityChecking"))
        self.assertFalse(confirm.isVisible())
        QMetaObject.invokeMethod(confirm, "clicked")
        self.assertNotIn("secure-boot-apply", [c[1] for c in self.helper.commands])
        self.helper.replies["secure-boot-apply"] = '{"ok":false}'
        state.update(firmwareRestartAvailable=True, secureBootStage="")
        self.helper.replies["security"] = json.dumps(state)
        QMetaObject.invokeMethod(review, "clicked")
        QMetaObject.invokeMethod(confirm, "clicked")
        self.wait_for(lambda: not self.window.property("securityFixing"))
        self.assertIn(["helper", "secure-boot-apply", "enable", "unencrypted"], self.helper.commands)
        self.assertTrue(self.window.property("securityProblem"))
        self.assertIn(self.window.property("securityProblem"), self.item("search-security-device").property("detail"))
        self.assertFalse(review.isVisible())
        self.assertTrue(self.item("security-firmware-review").isVisible())
        self.window.loadSecurity(False)
        self.wait_for(lambda: not self.window.property("securityChecking"))
        self.assertFalse(self.window.property("securityProblem"))
        self.assertNotIn(["helper", "restart"], self.helper.commands)

    def test_manual_firmware_instructions_wait_for_linux_boot_trust(self):
        state = dict(secureBoot="off", keyTrusted=True, firmwareRestartAvailable=True,
                     thirdPartyCA=False, encrypted=False, secureBootStage="")
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        row = self.item("search-security-device")
        review = self.item("security-firmware-review")
        for thinkpad in (False, True):
            with self.subTest(thinkpad=thinkpad):
                self.helper.replies["security"] = json.dumps(dict(state, thinkPad=thinkpad))
                QMetaObject.invokeMethod(self.window, "loadSecurity", Q_ARG("QVariant", False))
                self.wait_for(lambda: not self.window.property("securityChecking"))
                self.assertIn("Leave Secure Boot off", row.property("detail"))
                QMetaObject.invokeMethod(review, "clicked")
                text = row.property("detail")
                self.assertIn("Leave Secure Boot off", text)
                self.assertIn("Allow Microsoft 3rd Party UEFI CA" if thinkpad else "third-party UEFI", text)
                self.assertIn("return to Security", text)
                self.assertNotIn("turn it on", text)
                QMetaObject.invokeMethod(self.item("security-firmware-cancel"), "clicked")
        self.helper.replies["security"] = json.dumps(dict(state, thirdPartyCA=True))
        QMetaObject.invokeMethod(self.window, "loadSecurity", Q_ARG("QVariant", False))
        self.wait_for(lambda: not self.window.property("securityChecking"))
        QMetaObject.invokeMethod(review, "clicked")
        self.assertIn("turn it on", row.property("detail"))
        self.assertNotIn(["helper", "firmware-setup"], self.helper.commands)

    def test_secure_boot_review_separates_firmware_trust_and_disk_recovery(self):
        state = dict(secureBoot="off", keyTrusted=True, firmwareRestartAvailable=True, thinkPad=True,
                     thirdPartyCA=False, encrypted=True, encryptionSetup="complete", canAddRecovery=True, canCheckRecovery=True)
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        row = self.item("search-security-device")
        self.assertIn("Allow Microsoft 3rd Party UEFI CA", row.property("detail"))
        self.assertIn("missing", row.property("detail"))
        review = self.item("security-firmware-review")
        ack = self.item("security-recovery-saved")
        confirm = self.item("security-firmware-confirm")
        add = self.item("security-add-recovery")
        check = self.item("security-check-recovery")
        self.assertTrue(check.isVisible())
        self.assertTrue(add.isVisible())
        self.assertFalse(ack.isVisible())
        QMetaObject.invokeMethod(review, "clicked")
        self.assertTrue(ack.isVisible())
        self.assertFalse(confirm.isEnabled())
        QMetaObject.invokeMethod(confirm, "clicked")
        self.assertNotIn(["helper", "firmware-setup"], self.helper.commands)
        QMetaObject.invokeMethod(ack, "tapped")
        self.assertTrue(confirm.isEnabled())
        QMetaObject.invokeMethod(self.item("security-firmware-cancel"), "clicked")
        QMetaObject.invokeMethod(review, "clicked")
        self.assertFalse(confirm.isEnabled())
        self.helper.replies["disk-recovery"] = '{"ok":true}'
        QMetaObject.invokeMethod(add, "clicked")
        self.wait_for(lambda: not self.window.property("securityFixing"))
        self.assertFalse(confirm.isVisible())
        self.assertEqual(self.helper.commands.count(["helper", "disk-recovery"]), 1)
        self.assertNotIn(["helper", "firmware-setup"], self.helper.commands)
        self.helper.replies["disk-recovery-check"] = '{"ok":true}'
        QMetaObject.invokeMethod(check, "clicked")
        self.wait_for(lambda: not self.window.property("securityFixing"))
        self.assertEqual(self.helper.commands.count(["helper", "disk-recovery-check"]), 1)
        self.assertNotIn(["helper", "firmware-setup"], self.helper.commands)
        QMetaObject.invokeMethod(review, "clicked")
        self.assertFalse(confirm.isEnabled())
        QMetaObject.invokeMethod(ack, "tapped")
        QMetaObject.invokeMethod(confirm, "clicked")
        self.assertEqual(self.helper.commands.count(["helper", "firmware-setup"]), 1)
        self.assertNotIn(["helper", "trust-key"], self.helper.commands)

    def test_unverified_disk_or_kernel_key_does_not_allow_a_firmware_restart(self):
        state = dict(secureBoot="off", keyTrusted=True, firmwareRestartAvailable=True, encrypted=None)
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        QMetaObject.invokeMethod(self.item("security-firmware-review"), "clicked")
        self.assertFalse(self.item("security-firmware-confirm").isEnabled())
        self.assertFalse(self.item("security-add-recovery").isVisible())
        self.helper.replies["security"] = json.dumps(dict(state, keyTrusted=None, encrypted=False))
        QMetaObject.invokeMethod(self.window, "loadSecurity", Q_ARG("QVariant", False))
        self.wait_for(lambda: not self.window.property("securityChecking"))
        self.assertFalse(self.item("security-firmware-review").isVisible())
        self.assertFalse(self.item("security-firmware-confirm").isVisible())
        self.assertNotIn(["helper", "trust-key"], self.helper.commands)
        self.assertNotIn(["helper", "firmware-setup"], self.helper.commands)

    def test_security_key_enrollment_waits_for_a_separate_restart(self):
        self.helper.replies["security"] = '{"secureBoot":"off","keyTrusted":false,"encrypted":false}'
        self.helper.replies["trust-key"] = '{"ok":true}'
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        action = self.item("security-firmware-review")
        self.assertEqual(action.property("text"), "Trust Monet…")
        action.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Enter)
        self.wait_for(lambda: action.property("text") == "Restart")
        self.assertEqual(self.helper.commands.count(["helper", "trust-key"]), 1)
        self.assertNotIn(["helper", "restart"], self.helper.commands)
        action.forceActiveFocus(Qt.TabFocusReason)
        repeat = QKeyEvent(QEvent.KeyPress, Qt.Key_Enter, Qt.NoModifier, "\r", True)
        self.app.sendEvent(self.window, repeat)
        self.assertNotIn(["helper", "restart"], self.helper.commands)
        QTest.keyClick(self.window, Qt.Key_Enter)
        self.assertEqual(self.helper.commands.count(["helper", "restart"]), 1)

    def test_security_keeps_restart_available_with_automatic_updates_off(self):
        state = dict(secureBoot="on", encrypted=False, firewall="on", autoUpdates="off", updateWaiting=True)
        self.helper.replies["security"] = json.dumps(state)
        self.helper.replies["restart"] = '{"ok":false}'
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))
        self.assertEqual(self.item("security-overview").property("title"), "Device security needs a look.")
        self.assertIn("An update is ready", self.item("search-security-updates").property("detail"))
        action = self.item("security-update-action")
        self.assertEqual(action.property("text"), "Restart")
        action.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertIn(["helper", "restart"], self.helper.commands)
        self.assertNotIn(["helper", "auto-updates", "on"], self.helper.commands)
        self.wait_for(lambda: "restart confirmation" in self.window.property("securityProblem"))
        self.assertEqual(action.property("text"), "Restart")
        self.helper.replies["restart"] = '{"ok":true}'
        action.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.wait_for(lambda: not self.window.property("securityFixing"))
        self.assertEqual(self.window.property("securityProblem"), "")

        self.helper.replies["security"] = json.dumps(dict(state, updateWaiting=False, lastUpdateFailed=True))
        QMetaObject.invokeMethod(self.window, "loadSecurity", Q_ARG("QVariant", False))
        self.wait_for(lambda: action.property("text") == "Open Updates")
        self.assertEqual(self.item("search-security-updates").property("detail"), "The last automatic update failed.")
        action.forceActiveFocus(Qt.TabFocusReason)
        QTest.keyClick(self.window, Qt.Key_Return)
        self.assertEqual(self.window.property("page"), "updates")
        self.wait_for(lambda: self.item("search-update-history").hasActiveFocus())

    def test_security_does_not_mark_an_unknown_check_as_healthy(self):
        network = {"known": True, "complete": True, "devices": [], "sharingAsDefault": False,
                   "sharing": {"apps": [], "ports": []}}
        state = dict(secureBoot="on", encrypted=True, encryptionSetup="complete", firewall="on",
                     selinux="enforcing", autoUpdates="on", updateWaiting=False,
                     network=network)
        available = '{"ok":true,"updates":[]}'
        self.helper.replies.update(security=json.dumps(state), **{"firmware-check": available})
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked") and self.window.property("firmwareState") == "none")
        overview = self.item("security-overview")
        self.assertEqual(overview.property("title"), "The main checks look good.")
        for changes, firmware, firmware_state in (
            ({"secureBoot": "unavailable"}, available, "none"),
            ({"secureBoot": "unknown"}, available, "none"),
            ({"encrypted": None}, available, "none"),
            ({"firewall": "unavailable"}, available, "none"),
            ({"firewall": "unknown"}, available, "none"),
            ({"network": dict(network, complete=False, sharingAsDefault=None)}, available, "none"),
            ({"updateWaiting": None}, available, "none"),
            ({}, '{"ok":false,"unavailable":true}', "unavailable"),
            ({}, '{"ok":false}', "failed"),
        ):
            with self.subTest(changes=changes, firmware=firmware_state):
                self.helper.replies.update(security=json.dumps(dict(state, **changes)), **{"firmware-check": firmware})
                QMetaObject.invokeMethod(self.window, "loadSecurity", Q_ARG("QVariant", False))
                QMetaObject.invokeMethod(self.window, "checkFirmware")
                self.wait_for(lambda: not self.window.property("securityChecking")
                              and self.window.property("firmwareState") == firmware_state)
                self.assertIn("couldn’t be completed", overview.property("title"))
                if "network" in changes:
                    self.assertIn("couldn’t check all firewall rules",
                                  self.item("search-security-network").property("detail"))
                if "updateWaiting" in changes:
                    mark = self.item("security-update-mark")
                    self.assertFalse(mark.property("known"))
                    self.assertFalse(mark.property("good"))

    def test_security_keeps_removal_controls_available_when_the_default_zone_is_unknown(self):
        network = dict(known=True, complete=False, sharingAsDefault=None,
                       devices=[dict(interface="eth0", zone="monet", changeable=True),
                                dict(interface="eth1", zone="monet-shared", changeable=True)],
                       sharing={"apps": ["localsend"], "ports": []},
                       appPorts=dict.fromkeys(("games", "localsend", "syncthing", "sunshine", "deskflow"), []))
        state = dict(secureBoot="on", firewall="on", networkActions=True, network=network)
        self.helper.replies["security"] = json.dumps(state)
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked"))

        self.assertFalse(self.item("security-sharing-profile-eth0").property("enabledPill"))
        self.assertTrue(self.item("security-sharing-profile-eth1").property("enabledPill"))
        self.assertFalse(self.item("security-sharing-app-games").property("tappable"))
        self.assertTrue(self.item("security-sharing-app-localsend").property("tappable"))

        self.helper.replies["security"] = json.dumps(dict(state, network=dict(network, complete=True, sharingAsDefault=False)))
        QMetaObject.invokeMethod(self.window, "loadSecurity", Q_ARG("QVariant", False))
        self.wait_for(lambda: not self.window.property("securityChecking"))
        self.assertTrue(self.item("security-sharing-profile-eth0").property("enabledPill"))
        self.assertTrue(self.item("security-sharing-app-games").property("tappable"))

    def test_security_keeps_an_in_progress_firmware_update_visible(self):
        state = dict(secureBoot="on", encrypted=True, encryptionSetup="complete", firewall="on",
                     selinux="enforcing", autoUpdates="on", updateWaiting=False,
                     network={"known": True, "complete": True, "devices": [], "sharing": {"apps": [], "ports": []}})
        self.helper.replies.update(security=json.dumps(state), **{
            "firmware-check": '{"ok":true,"updates":[{"device":"Dock","version":"2","restart":true}]}'
        })
        self.helper.held_commands.add("firmware-update")
        select_settings_page(self.window, "security")
        self.wait_for(lambda: self.window.property("securityChecked")
                      and self.window.property("firmwareState") == "available")
        overview = self.item("security-overview")
        QMetaObject.invokeMethod(self.window, "installFirmware")
        self.assertEqual(overview.property("title"), "Updating firmware…")
        checks = self.helper.commands.count(["helper", "firmware-check"])
        QMetaObject.invokeMethod(self.window, "checkFirmware")
        self.assertEqual(self.helper.commands.count(["helper", "firmware-check"]), checks)
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true}', 0, "")
        self.wait_for(lambda: self.window.property("firmwareState") == "done")
        self.assertTrue(self.window.property("firmwareRestart"))
        self.assertEqual(overview.property("title"), "Updates need a look.")
        QMetaObject.invokeMethod(self.window, "checkFirmware")
        self.assertEqual(self.helper.commands.count(["helper", "firmware-check"]), checks)
        self.assertEqual(self.window.property("firmwareState"), "done")

    def test_retained_install_review_consent_busy_and_failed_cleanup(self):
        item = dict(id='previous-install-'+'a'*16, token='b'*64, time=1793782800000, homes=1, bytes=None)
        select_settings_page(self.window, 'storage'); QTest.qWait(80)
        self.assertFalse(any(c[1] == 'storage-recovery' for c in self.helper.commands))
        self.helper.replies['storage-recovery'] = json.dumps(dict(ok=True, items=[item]))
        QMetaObject.invokeMethod(self.item('scanRetained'), 'clicked'); QTest.qWait(60)
        self.helper.replies['storage-recovery'] = json.dumps(dict(ok=True, item=item))
        QMetaObject.invokeMethod(self.item('reviewRetained-'+item['id']), 'clicked'); QTest.qWait(80)
        self.assertFalse(self.item('deleteRetained').property('enabledPill'))
        # The function itself also checks consent; invoking a signal cannot bypass it.
        QMetaObject.invokeMethod(self.item('deleteRetained'), 'clicked'); QTest.qWait(20)
        self.assertFalse(any(c[1:3] == ['storage-recovery', 'delete'] for c in self.helper.commands))
        self.window.setProperty('retainedConsent', True)
        self.helper.held_commands.add('storage-recovery')
        QMetaObject.invokeMethod(self.item('deleteRetained'), 'clicked')
        QMetaObject.invokeMethod(self.item('deleteRetained'), 'clicked')
        self.assertEqual(sum(c[1:3] == ['storage-recovery', 'delete'] for c in self.helper.commands), 1)
        self.assertTrue(self.window.property('retainedBusy'))
        self.helper.complete(self.helper.pending_commands[-1], '{"ok":false,"state":"changed"}', 1, '')
        QTest.qWait(40)
        self.assertFalse(self.window.property('retainedBusy'))
        self.assertIsNone(self.window.property('retainedReview'))
        self.assertIn('changed or is in use', self.window.property('retainedMessage'))

    def test_recovery_diagnostics_are_explicit_coalesced_and_previewed(self):
        select_settings_page(self.window, 'recovery'); QTest.qWait(80)
        self.assertFalse(any(c[1] == 'troubleshooting' for c in self.helper.commands))
        self.helper.held_commands.add('troubleshooting')
        for _ in range(3): QMetaObject.invokeMethod(self.item('checkRecoveryHealth'), 'clicked')
        self.assertEqual(sum(c[1] == 'troubleshooting' for c in self.helper.commands), 1)
        data = dict(ok=True, low=True, rollback=True, services=[], report='Monet recovery check\nLow disk space: yes')
        self.helper.complete(self.helper.pending_commands[-1], json.dumps(data), 0, '')
        QTest.qWait(60)
        self.assertEqual(self.item('recoveryReport').property('text'), data['report'])
        self.assertFalse(self.window.property('healthBusy'))
        self.assertFalse(any(c[1] in ('rollback', 'restart', 'update') for c in self.helper.commands))

    def test_health_compares_one_volume_and_opens_only_the_chosen_detail(self):
        select_settings_page(self.window, 'recovery')
        self.helper.held_commands.add('troubleshooting')
        self.helper.commands.clear()
        data = dict(ok=True, low=False, total=100_000_000_000, free=30_000_000_000,
                    volume="12", checked=int(time.time()*1000)-5000, rollback=None, services=[],
                    backup=dict(state="overdue", last=1700000000000),
                    updates=dict(state="stale", last=1700000000000),
                    apps=dict(state="repeated", count=3), pressure=dict(state="memory", cpu=1, memory=14),
                    report="Monet Health")

        def finish():
            QMetaObject.invokeMethod(self.item("checkRecoveryHealth"), "clicked")
            self.helper.complete(self.helper.pending_commands.pop(), json.dumps(data))
            self.wait_for(lambda: not self.window.property("healthBusy"))
            QTest.qWait(20)

        finish()
        self.assertIn("Check again", self.item("healthStorage").property("detail"))
        self.assertIn("past day", self.item("healthBackups").property("detail"))
        self.assertIn("week old", self.item("healthUpdates").property("detail"))
        self.assertIn("3 failures", self.item("healthApps").property("detail"))
        self.assertIn("14%", self.item("healthPressure").property("detail"))
        data.update(free=28_000_000_000, checked=data["checked"]+1000)
        finish()
        self.assertIn("grew by 2.0 GB", self.item("healthStorage").property("detail"))
        self.assertIn("2000000000", self.item("recoveryReport").property("text"))
        data.update(volume="13", checked=data["checked"]+1000)
        finish()
        self.assertIn("Check again", self.item("healthStorage").property("detail"))
        self.assertNotIn("2000000000", self.item("recoveryReport").property("text"))
        data.update(pressure=dict(state="normal", cpu=None, memory="14"), report="Invalid")
        finish()
        self.assertTrue(self.window.property("healthError"))
        self.assertEqual(self.item("recoveryReport").property("text"), "Monet Health")
        self.assertEqual({c[1] for c in self.helper.commands}, {"troubleshooting"})
        QMetaObject.invokeMethod(self.item("healthTaskManager"), "clicked")
        self.assertIn(["helper", "search-open", "system-monitor"], self.helper.commands)
        QMetaObject.invokeMethod(self.item("healthOpenUpdates"), "clicked")
        self.assertEqual(self.window.property("page"), "updates")
        self.assertEqual(self.window.property("currentAnchor"), "update-history")
        self.assertFalse(any(c[1] in ("rollback", "update", "backup-now", "restart") for c in self.helper.commands))

    def test_failed_or_incomplete_health_reply_keeps_the_previous_report_and_allows_retry(self):
        select_settings_page(self.window, 'recovery')
        self.window.setProperty('health', dict(ok=True, low=False, rollback=None, services=[], report='Previously checked'))
        self.helper.held_commands.add('troubleshooting')
        for result, code in (('null', 0), ('[]', 0), ('{"ok":true}', 0),
                             ('{"ok":true,"services":[],"report":"New"}', 1)):
            QMetaObject.invokeMethod(self.window, 'checkHealth')
            self.helper.complete(self.helper.pending_commands.pop(), result, code, '')
            self.wait_for(lambda: not self.window.property('healthBusy'))
            self.assertTrue(self.window.property('healthError'))
            self.assertEqual(self.window.property('health')['report'], 'Previously checked')
        QMetaObject.invokeMethod(self.window, 'checkHealth')
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true,"low":false,"rollback":null,"services":[],"report":"New"}', 0, '')
        self.wait_for(lambda: not self.window.property('healthBusy'))
        self.assertFalse(self.window.property('healthError'))
        self.assertEqual(self.window.property('health').toVariant()['report'], 'New')

    def test_earlier_copy_keeps_selection_coalesces_clicks_and_reports_failure(self):
        item = dict(name='2026-11-04 09.00', time=1793782800000, size=12, folder=False)
        self.window.setProperty('earlier', dict(file='/home/test/letter.txt', name='letter.txt', versions=[item]))
        self.helper.held_commands.add('put-back')
        for _ in range(2):
            self.assertTrue(QMetaObject.invokeMethod(self.window, 'useEarlier',
                            Q_ARG('QVariant', 'put-back'), Q_ARG('QVariant', item)))
        actions = [c for c in self.helper.commands if c[1] == 'put-back']
        self.assertEqual(actions, [['helper', 'put-back', '/home/test/letter.txt'.encode().hex(), item['name'].encode().hex()]])
        self.assertTrue(self.window.property('earlierBusy'))
        self.helper.complete(self.helper.pending_commands[-1], '{"ok":false,"state":"failed"}', 0, '')
        QTest.qWait(30)
        self.assertFalse(self.window.property('earlierBusy'))
        self.assertIn('free space', self.window.property('earlierMessage'))
        self.helper.held_commands.clear()
        self.helper.replies['put-back'] = '{"ok":true,"state":"restored"}'
        QMetaObject.invokeMethod(self.window, 'useEarlier', Q_ARG('QVariant', 'put-back'), Q_ARG('QVariant', item))
        self.wait_for(lambda: not self.window.property('earlierBusy'))
        self.assertIn('beside your file', self.window.property('earlierMessage'))

    def profile_fixture(self):
        item = dict(id='1'*32, fingerprint='a'*64, time=1793782800000, status='done',
                    settings=4, shortcuts=1, remaining=5, areas=['appearance', 'shortcuts'])
        self.helper.replies['profile-recovery'] = json.dumps(dict(ok=True, state='ready', items=[item]))
        select_settings_page(self.window, 'recovery'); QTest.qWait(80)
        return item

    def test_profile_undo_requires_review_and_protects_against_double_submission(self):
        item = self.profile_fixture()
        QMetaObject.invokeMethod(self.window, 'undoProfile')
        self.assertFalse(any(len(c) > 2 and c[1] == 'profile-recovery' for c in self.helper.commands))
        review = self.item('reviewProfile-'+item['id'])
        self.assertIsNotNone(review); QMetaObject.invokeMethod(review, 'clicked'); QTest.qWait(20)
        self.assertIsNotNone(self.window.property('profileReview'))
        cancel = self.item('cancelProfileUndo-'+item['id'])
        QMetaObject.invokeMethod(cancel, 'clicked'); QTest.qWait(10)
        self.assertIsNone(self.window.property('profileReview'))
        QMetaObject.invokeMethod(review, 'clicked')
        self.helper.held_commands.add('profile-recovery')
        confirm = self.item('confirmProfileUndo-'+item['id'])
        QMetaObject.invokeMethod(confirm, 'clicked'); QMetaObject.invokeMethod(confirm, 'clicked')
        actions = [c for c in self.helper.commands if c[1] == 'profile-recovery' and len(c) == 4]
        self.assertEqual(actions, [['helper', 'profile-recovery', item['id'], item['fingerprint']]])
        self.assertTrue(self.window.property('profileRestoring'))
        self.helper.held_commands.clear()
        self.helper.complete(self.helper.pending_commands[-1], '{"ok":false,"state":"conflicts","restored":4,"kept":1}', 0, '')
        QTest.qWait(80)
        self.assertFalse(self.window.property('profileRestoring'))
        self.assertIn('Newer choices', self.window.property('profileMessage'))
        self.assertFalse(any(c[1] in ('restart', 'rollback', 'look-reset') for c in self.helper.commands))

    def test_escape_dismisses_a_review_and_keeps_an_in_progress_undo_open(self):
        item = self.profile_fixture()
        review = self.item('reviewProfile-' + item['id'])
        QMetaObject.invokeMethod(review, 'clicked')
        QTest.qWait(20)
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.assertTrue(self.window.isVisible())
        self.assertIsNone(self.window.property('profileReview'))
        self.assertTrue(review.hasActiveFocus())
        QMetaObject.invokeMethod(review, 'clicked')
        QTest.qWait(20)
        self.helper.held_commands.add('profile-recovery')
        QMetaObject.invokeMethod(self.item('confirmProfileUndo-' + item['id']), 'clicked')
        self.assertTrue(self.window.property('profileRestoring'))
        before = list(self.helper.commands)
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.assertTrue(self.window.isVisible())
        self.assertIsNotNone(self.window.property('profileReview'))
        self.assertEqual(self.helper.commands, before)

    def test_profile_history_failure_is_distinct_from_empty_and_does_not_poll(self):
        self.helper.replies['profile-recovery'] = '{"ok":false,"state":"unavailable"}'
        select_settings_page(self.window, 'recovery'); QTest.qWait(80)
        self.assertEqual(self.window.property('profileState'), 'unavailable')
        status = self.window.findChild(QObject, 'profileHistoryStatus')
        self.assertIn('could not be read', status.property('text'))
        self.helper.commands.clear()
        for _ in range(4): QMetaObject.invokeMethod(self.window, 'refresh')
        self.assertEqual(self.helper.commands, [])
        self.helper.replies['profile-recovery'] = '{"ok":true,"state":"ready","items":[]}'
        QMetaObject.invokeMethod(self.window, 'loadProfileHistory'); QTest.qWait(80)
        self.assertEqual(status.property('text'), 'No saved desktop changes yet.')

    def test_profile_keyboard_review_starts_on_cancel_and_reports_verified_success(self):
        item = self.profile_fixture()
        self.window.setWidth(760); self.window.setHeight(520)
        review = self.item('reviewProfile-'+item['id'])
        review.forceActiveFocus(); QTest.qWait(30)
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(30)
        cancel = self.item('cancelProfileUndo-'+item['id'])
        self.assertTrue(cancel.hasActiveFocus())
        # Reflow the open review without changing focus: the confirmation must
        # remain reachable after the explanatory text grows onto more lines.
        self.window.setWidth(1000); QTest.qWait(80)
        self.window.setWidth(760); QTest.qWait(120)
        point = cancel.mapToScene(cancel.boundingRect().bottomRight())
        self.assertGreater(point.y(), 0); self.assertLess(point.y(), self.window.height())
        selected = self.item('settingsPage-recovery')
        nav_point = selected.mapToScene(selected.boundingRect().center())
        self.assertGreater(nav_point.y(), 155)
        self.assertLess(nav_point.y(), self.window.height()-35)
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(30)
        self.assertIsNone(self.window.property('profileReview'))
        self.assertTrue(review.hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(30)
        QTest.keyClick(self.window, Qt.Key_Tab); QTest.qWait(30)
        self.assertTrue(self.item('confirmProfileUndo-'+item['id']).hasActiveFocus())
        self.helper.held_commands.add('profile-recovery')
        QTest.keyClick(self.window, Qt.Key_Return); QTest.qWait(10)
        self.assertTrue(self.window.property('profileRestoring'))
        self.helper.held_commands.clear()
        item.update(status='rolled-back', remaining=0)
        self.helper.replies['profile-recovery'] = json.dumps(dict(ok=True, state='ready', items=[item]))
        self.helper.complete(self.helper.pending_commands[-1], '{"ok":true,"state":"done","restored":5,"kept":0}', 0, '')
        QTest.qWait(80)
        self.assertIn('Desktop changes undone', self.window.property('profileMessage'))
        self.assertFalse(self.item('reviewProfile-'+item['id']).isVisible())
        self.assertFalse(any(c[1] in ('restart', 'rollback', 'look-reset') for c in self.helper.commands))

    def test_profile_false_success_keeps_a_retryable_result(self):
        for response, code in (('{"ok":true,"state":"done"}', 1), ('{}', 0), ('not json', 0)):
            item = self.profile_fixture()
            QMetaObject.invokeMethod(self.item('reviewProfile-'+item['id']), 'clicked')
            self.helper.held_commands.add('profile-recovery')
            QMetaObject.invokeMethod(self.window, 'undoProfile')
            self.helper.held_commands.clear()
            self.helper.complete(self.helper.pending_commands[-1], response, code, '')
            QTest.qWait(80)
            self.assertIn('could not finish', self.window.property('profileMessage'))

    def test_scale_selection_waits_for_feedback_and_keeps_other_monitor_unchanged(self):
        screens = [dict(name="eDP-1",scale=200,width=3840,height=2400,highDensity=True),
                   dict(name="DP-1",scale=100,width=1920,height=1080,highDensity=False)]
        self.window.setProperty("displaySizes", screens)
        def change():
            QMetaObject.invokeMethod(self.window, "changeScreenSize", Q_ARG("QVariant", "DP-1"), Q_ARG("QVariant", 125))
        change();change()
        commands = [c for c in self.helper.commands if c[1] == "access-scale"]
        self.assertEqual(commands, [["helper", "access-scale", "125", "DP-1".encode().hex()]])
        self.assertTrue(self.window.property("scaleBusy"))
        self.helper.complete(self.helper.scale_ticket, json.dumps({"ok":False,"displays":screens,"error":"Display disconnected"}), 0, "")
        QTest.qWait(10)
        self.assertFalse(self.window.property("scaleBusy"));self.assertEqual(self.window.property("scaleProblem"), "Display disconnected")
        change();screens[1]["scale"] = 125
        self.helper.complete(self.helper.scale_ticket, json.dumps({"ok":True,"displays":screens}), 0, "")
        QTest.qWait(10)
        self.assertEqual(self.window.property("scaleProblem"), "")
        state=self.window.property("displaySizes").toVariant()
        self.assertEqual([screen["scale"] for screen in state], [200,125])

    def test_keep_awake_preserves_policy_coalesces_clicks_and_ignores_old_reads(self):
        self.helper.held_commands |= {'keep-awake-status', 'keep-awake'}
        QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'power'))
        select_settings_page(self.window, self.window.property("page"))
        self.wait_for(lambda: bool(self.helper.pending_commands))
        old_read = self.helper.pending_commands[-1]
        for _ in range(2):
            QMetaObject.invokeMethod(self.window, 'changeKeepAwake', Q_ARG('QVariant', 1800))
        self.assertEqual(self.helper.commands.count(['helper', 'keep-awake', '30']), 1)
        pending = self.helper.pending_commands[-1]
        self.helper.complete(old_read, '{"active":false,"duration":0}', 0, '')
        self.assertTrue(self.window.property('keepAwakeBusy'))
        state = dict(active=True, duration=1800, end=self.clock.now()+1800, remaining=1800,
                     indefinite=False, pending=False, error='')
        self.helper.complete(pending, json.dumps(dict(ok=True, state=state)), 0, '')
        self.wait_for(lambda: not self.window.property('keepAwakeBusy'))
        self.assertGreater(self.window.property('keepAwakeLeft'), 1790)
        self.assertEqual(self.item('keepAwakeDuration').property('current'), 1800)
        self.assertFalse(any(c[1] in ('power-time','lock-after','lock-resume') for c in self.helper.commands))

    def test_keep_awake_backend_recovery_replaces_the_unavailable_message(self):
        state = dict(active=False, duration=1800, end=self.clock.now()+1800, remaining=1800,
                     indefinite=False, pending=True, error='backend-unavailable')
        self.helper.replies['keep-awake'] = json.dumps(dict(ok=False,state=state))
        QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'power'))
        select_settings_page(self.window, self.window.property("page"))
        QTest.qWait(60)
        QMetaObject.invokeMethod(self.window, 'changeKeepAwake', Q_ARG('QVariant', 1800))
        self.wait_for(lambda: 'unavailable' in self.item('search-keep-awake').property('detail'))
        state.update(active=True,pending=False,error='')
        self.helper.replies['keep-awake-status'] = json.dumps(state)
        QMetaObject.invokeMethod(self.window, 'loadKeepAwake')
        self.wait_for(lambda: 'remaining' in self.item('search-keep-awake').property('detail'))
        self.assertEqual(self.item('keepAwakeDuration').property('current'),1800)

    def test_keep_awake_countdown_resyncs_and_hidden_views_do_no_reads(self):
        state = dict(active=True, duration=1800, end=self.clock.now()+65, remaining=65,
                     indefinite=False, pending=False, error='')
        self.helper.replies['keep-awake-status'] = json.dumps(state)
        QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'power#keep-awake'))
        select_settings_page(self.window, self.window.property("page"))
        self.wait_for(lambda: 'remaining' in self.item('search-keep-awake').property('detail'))
        before = self.window.property('keepAwakeLeft')
        self.assertTrue(self.window.property('pollingActive'))
        # Native timer delivery and ceiling the remaining seconds need not
        # coincide with one fixed test sleep, especially in the full suite.
        self.wait_for(lambda: self.window.property('keepAwakeLeft') < before)
        self.window.setVisibility(QWindow.Minimized); QTest.qWait(40)
        self.helper.commands.clear()
        QMetaObject.invokeMethod(self.window, 'loadKeepAwake')
        self.assertNotIn(['helper','keep-awake-status'], self.helper.commands)
        self.window.showNormal()
        self.wait_for(lambda: ['helper','keep-awake-status'] in self.helper.commands)

    def test_keep_awake_keyboard_choices_keep_focus_and_fit_the_window(self):
        from PySide6.QtCore import QPointF
        self.window.resize(760, 520)
        QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'power#keep-awake'))
        select_settings_page(self.window, self.window.property("page"))
        self.wait_for(lambda: self.window.property('pendingAnchor') == '')
        segments = self.item('keepAwakeDuration')
        choices = {}
        for item in segments.childItems()[0].childItems():
            value = item.property('modelData')
            if hasattr(value, 'toVariant'): value = value.toVariant()
            if isinstance(value, list) and len(value) == 2:
                choices[value[0]] = item
        self.assertEqual(set(choices), {0, 1800, 3600, 7200, -1})
        for duration, key, mode in ((1800, Qt.Key_Return, '30'), (3600, Qt.Key_Enter, '60'),
                                    (7200, Qt.Key_Enter, '120'),
                                    (-1, Qt.Key_Space, 'on'), (0, Qt.Key_Return, 'off')):
            state = dict(active=duration != 0, duration=duration, end=self.clock.now()+duration if duration > 0 else 0,
                         remaining=max(0,duration), indefinite=duration == -1, pending=False, error='')
            self.helper.replies['keep-awake'] = json.dumps(dict(ok=True, state=state))
            choice = choices[duration]; choice.forceActiveFocus(Qt.TabFocusReason)
            QTest.keyClick(self.window, key)
            self.wait_for(lambda: not self.window.property('keepAwakeBusy'))
            self.assertEqual(self.helper.commands.count(['helper', 'keep-awake', mode]), 1)
            self.assertTrue(choice.hasActiveFocus())
            self.assertEqual(segments.property('current'), duration)
        left = segments.mapToItem(self.window.contentItem(), QPointF()).x()
        self.assertGreaterEqual(left, 0)
        self.assertLessEqual(left + segments.width(), self.window.width())
        if os.environ.get('MONET_SCALE_CAPTURE'):
            output = Path(os.environ['MONET_SCALE_CAPTURE']); output.mkdir(parents=True, exist_ok=True)
            self.assertTrue(self.window.grabWindow().save(str(output / 'keep-awake.png')))

    def test_direct_start_loads_only_the_requested_page(self):
        # Record the asynchronous Loader's actual requests. Checking just the
        # final page misses a default page started and immediately discarded.
        folder = ROOT / "linux/share/monet/settings-app"
        source = (folder / "MonetSettings.qml").read_text().replace(
            "id: pageLoader", """id: pageLoader
                    property var requests: []
                    onSourceChanged: if (source.toString())
                        requests.push(source.toString().split("/").pop())""")
        for requested, page in (("wifi", "wifi"), ("power#reopen", "power"), ("about", "about"),
                                ("privacy#passwords", "passwords"), ("missing#page", "light")):
            with self.subTest(requested=requested):
                engine = QQmlApplicationEngine()
                helper = FakeHelper()
                context = engine.rootContext()
                context.setContextObject(self.words)
                for key in ("windowActivity", "bootClock", "pictures", "brush", "blurBehind"):
                    context.setContextProperty(key, self.engine.rootContext().contextProperty(key))
                context.setContextProperty("firstPage", requested)
                context.setContextProperty("helper", helper)
                engine.loadData(source.encode(), QUrl.fromLocalFile(str(folder / "DirectLaunch.qml")))
                self.assertTrue(engine.rootObjects())
                window = engine.rootObjects()[0]
                try:
                    self.assertEqual(window.property("page"), page)
                    select_settings_page(window, page)
                    QTest.qWait(50)
                    # The Loader can notify for the same URL on completion.
                    loader = window.findChild(QObject, "settingsPageLoader")
                    pages = loader.property("requests").toVariant()
                    self.assertEqual(set(pages), {"Settings" + page.capitalize() + ".qml"})
                    if page == "about":
                        nav = visual_item(window, "settingsNavigation")
                        self.assertGreater(nav.property("contentY"), 0)
                        image = visual_item(window, "settingsSwatch-about")
                        self.assertIsNotNone(image)
                        self.assertEqual(image.property("source").fileName(), "swatch-about.png")
                        self.assertIsNone(visual_item(window, "settingsSwatch-light"))
                    if page == "wifi":
                        reads = [c for c in helper.commands if c[1] == "wifi-list"]
                        self.assertTrue(reads)
                        self.assertEqual(reads[0], ["helper", "wifi-list", "cached"])
                finally:
                    window.close()
                    engine.deleteLater()
                    QTest.qWait(10)

    def test_slow_initial_preferences_keep_new_choices_and_load_other_fields(self):
        self.helper.held_commands.update({"prefs", "glass", "series"})
        self.window.load()
        read = self.helper.pending_commands.pop()
        self.window.chooseGlass("matte")
        self.window.chooseSeries("lilies")
        self.helper.complete(read, '{"glass":"clear","series":"hours","snap":false}')
        prefs = self.window.property("prefs").toVariant()
        self.assertEqual((prefs["glass"], prefs["series"], prefs["snap"]), ("matte", "lilies", False))
        # A second read can start while those changes are being saved.
        self.window.load()
        read = self.helper.pending_commands.pop()
        for ticket in self.helper.pending_commands:
            self.helper.complete(ticket, '{}')
        self.helper.complete(read, '{"glass":"clear","series":"hours","snap":true}')
        prefs = self.window.property("prefs").toVariant()
        self.assertEqual((prefs["glass"], prefs["series"], prefs["snap"]), ("matte", "lilies", True))
        self.window.load()
        self.helper.complete(self.helper.pending_commands.pop(), '{"glass":"frosted","series":"magpie"}')
        self.assertEqual(self.window.property("prefs").toVariant()["glass"], "frosted")

    def test_delayed_light_status_cannot_undo_a_choice_while_saving(self):
        self.helper.hold_status = True
        self.helper.held_commands.add("light")
        self.window.refresh()
        self.assertEqual(len(self.helper.pending_status), 1)
        self.window.chooseLight("smoke")
        self.helper.complete(self.helper.pending_status.pop(), '{"light":"mist"}')
        self.assertEqual(self.window.property("info").toVariant()["light"], "smoke")
        self.assertFalse(self.helper.pending_status)
        self.helper.complete(self.helper.pending_commands.pop(), '{}')
        self.assertEqual(len(self.helper.pending_status), 1)
        self.helper.complete(self.helper.pending_status.pop(), '{"light":"smoke"}')
        self.assertEqual(self.window.property("info").toVariant()["light"], "smoke")

    def test_old_paint_status_cannot_stop_new_wallpaper_progress(self):
        self.helper.held_commands.update({"paint-state", "paint-photo"})
        self.window.loadPhotoState()
        read = self.helper.pending_commands.pop()
        self.window.paintPhoto("file:///tmp/fixture.jpg")
        submit = self.helper.pending_commands.pop()
        self.helper.complete(submit, '{"ok":true,"state":"painting","percent":24}')
        self.helper.complete(read, '{"state":"ready","preview":"old"}')
        self.assertEqual(self.window.property("photoInfo").toVariant()["state"], "painting")
        self.window.loadPhotoState()
        self.helper.complete(self.helper.pending_commands.pop(), '{"state":"ready"}')
        self.assertEqual(self.window.property("photoInfo").toVariant()["state"], "ready")
        self.assertFalse(self.window.property("photoLoading"))

    def test_open_loads_each_page_snapshot_once(self):
        self.helper.commands.clear()
        QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'power'))
        select_settings_page(self.window, self.window.property("page"))
        QTest.qWait(80)
        self.assertEqual(self.helper.commands.count(['helper', 'power']), 1)
        self.assertEqual(self.helper.commands.count(['helper', 'battery-care']), 1)

    def test_power_and_download_search_targets_are_focused_and_highlighted(self):
        self.helper.replies['battery-care'] = '{"supported":true,"limit":80}'
        self.helper.replies['status'] = '{"battery":100,"charging":false,"plugged":true}'
        self.window.resize(760, 520)
        if os.environ.get('QT_SCALE_FACTOR'):
            self.assertAlmostEqual(self.window.devicePixelRatio(), float(os.environ['QT_SCALE_FACTOR']), places=2)
        for route, target in [('power#lock', 'search-lock'), ('storage#downloads', 'search-downloads'),
                              ('power#battery-limit', 'search-battery-limit')]:
            with self.subTest(route=route):
                QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', route))
                select_settings_page(self.window, self.window.property("page"))
                self.wait_for(lambda: self.window.property('pendingAnchor') == '')
                item = self.item(target)
                self.assertTrue(item.property('activeFocus'))
                self.assertEqual(self.window.property('highlightedItem'), item)
                self.assertTrue(self.item('searchHighlightOutline').isVisible())
                scroller = self.item('settingsScroller')
                from PySide6.QtCore import QPointF
                top = item.mapToItem(scroller, QPointF()).y()
                self.assertGreaterEqual(top, -2)
                self.assertLess(top, scroller.height())
                if os.environ.get('MONET_SCALE_CAPTURE'):
                    QTest.qWait(350)
                    output = Path(os.environ['MONET_SCALE_CAPTURE']); output.mkdir(parents=True, exist_ok=True)
                    self.assertTrue(self.window.grabWindow().save(str(output / (target + '.png'))))
        self.assertFalse(any(c[1] in ('lock-after', 'battery-limit') for c in self.helper.commands))

    def test_battery_limit_search_explains_unsupported_hardware(self):
        self.helper.replies['battery-care'] = '{"supported":false,"limit":100}'
        QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'power#battery-limit'))
        select_settings_page(self.window, self.window.property("page"))
        self.wait_for(lambda: self.window.property('pendingAnchor') == '')
        item = self.item('search-battery-limit')
        self.wait_for(lambda: 'support' in item.property('detail'))
        self.assertFalse(item.property('tappable'))
        self.assertTrue(item.isVisible())
        self.assertTrue(item.property('activeFocus'))

    def test_battery_limit_search_survives_slow_hardware_reply(self):
        self.helper.held_commands.add('battery-care')
        QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'power#battery-limit'))
        select_settings_page(self.window, self.window.property("page"))
        self.wait_for(lambda: self.window.property('pendingAnchor') == '')
        item = self.item('search-battery-limit')
        self.assertIn('Checking', item.property('detail'))
        QTest.qWait(1200)
        self.helper.complete(self.helper.pending_commands[-1], '{"supported":true,"limit":80}', 0, '')
        self.wait_for(lambda: item.property('tappable'))
        self.assertTrue(item.property('activeFocus'))
        self.assertIn('Stops charging', item.property('detail'))
        self.assertEqual(self.helper.commands.count(['helper', 'battery-care']), 1)

    def test_battery_description_distinguishes_paused_full_and_unplugged(self):
        self.helper.replies['battery-care'] = '{"supported":true,"limit":80}'
        for state, expected in [({'battery':100,'charging':False,'plugged':True}, '80% limit'),
                                ({'battery':70,'charging':False,'plugged':True}, 'not charging'),
                                ({'battery':100,'charging':False,'plugged':False}, 'On battery'),
                                ({'battery':70,'charging':True,'plugged':True}, 'Charging')]:
            self.helper.replies['status'] = json.dumps(state)
            QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'power'))
            select_settings_page(self.window, self.window.property("page"))
            select_settings_page(self.window, 'power')
            self.wait_for(lambda: expected in self.item('batteryStatusRow').property('detail'))
        self.helper.replies['battery-care'] = '{"supported":true,"limit":100}'
        self.helper.replies['status'] = '{"battery":100,"charging":false,"plugged":true}'
        QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'power'))
        select_settings_page(self.window, self.window.property("page"))
        self.wait_for(lambda: 'fully charged' in self.item('batteryStatusRow').property('detail'))

    def item(self, name):
        select_settings_page(self.window, self.window.property("page"))
        # Do not wrap every private Kirigami child just to locate a named control.
        from PySide6.QtQuick import QQuickItem
        named = self.window.findChild(QQuickItem, name)
        if named is not None:
            return named
        named = visual_item(self.window, name)
        if named is not None:
            return named
        self.fail("Missing visible control: " + name)

    def button(self):
        return self.item("restoreLookButton")

    def test_success_stays_visible_and_double_click_does_not_repeat(self):
        QMetaObject.invokeMethod(self.window, "restoreLook")
        self.assertTrue(self.window.property("restoring"))
        self.assertEqual(self.button().property("text"), "Putting it back…")
        QMetaObject.invokeMethod(self.window, "restoreLook")
        self.assertEqual(self.helper.resets, 1)
        QTest.qWait(4300)
        self.assertTrue(self.window.property("restored"))
        self.assertEqual(self.button().property("text"), "Put back again")

    def test_failure_and_malformed_success_remain_retryable(self):
        for reply in (('{"done":false}', 1), ('{}', 0), ('{"done":true}', 1)):
            self.helper.reply = reply
            QMetaObject.invokeMethod(self.window, "restoreLook")
            self.wait_for(lambda: not self.window.property("restoring"))
            self.assertFalse(self.window.property("restored"))
            self.assertTrue(self.window.property("restoreFailed"))
            self.assertEqual(self.button().property("text"), "Try again")
        self.helper.reply = ('{"done":true}', 0)
        QMetaObject.invokeMethod(self.window, "restoreLook")
        self.wait_for(lambda: not self.window.property("restoring"))
        self.assertTrue(self.window.property("restored"))
        self.assertFalse(self.window.property("restoreFailed"))

    def sound_row(self, title):
        pending = [self.window.contentItem()]
        while pending:
            item = pending.pop()
            if item.property("title") == title and item.metaObject().indexOfProperty("tappable") >= 0:
                return item
            pending.extend(item.childItems())
        return None

    def retry(self, row):
        pending = list(row.childItems())
        while pending:
            item = pending.pop()
            if item.metaObject().indexOfProperty("enabledPill") >= 0 and item.property("text") == "Try again":
                return item
            pending.extend(item.childItems())
        self.fail("No Try again beside " + row.property("title"))

    def test_sound_output_waits_for_the_switch_and_tries_the_same_device_again(self):
        speakers = dict(id=65, name="Speakers", default=True, none=False, key="73706b")
        phones = dict(id=73, name="Headphones", default=False, none=False, key="686470")
        self.helper.replies["outputs"] = json.dumps([speakers, phones])
        self.helper.held_commands.add("output")
        select_settings_page(self.window, "sound")
        self.wait_for(lambda: self.sound_row("Headphones") is not None)
        row = self.sound_row("Headphones")
        QMetaObject.invokeMethod(row, "tapped")
        self.wait_for(lambda: bool(self.helper.pending_commands))
        self.assertEqual(self.helper.commands[-1], ["helper", "output", "73", "686470"])
        self.assertEqual(row.property("detail"), "Changing…")
        QMetaObject.invokeMethod(self.sound_row("Speakers"), "tapped")  # one change at a time
        QTest.qWait(20)
        self.assertEqual([cmd for cmd in self.helper.commands if cmd[1] == "output"], [["helper", "output", "73", "686470"]])

        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(
            dict(ok=False, problem="unchanged", outputs=[speakers, phones])), 0, "")
        problem = self.item("outputProblem")
        self.wait_for(lambda: problem.property("visible"))
        self.assertEqual(problem.property("title"), "Sound didn't switch to Headphones. Try again.")
        self.assertEqual(row.property("detail"), "")
        # WirePlumber has numbered the headphones 91 since: Try again still asks for them by name.
        QMetaObject.invokeMethod(self.retry(problem), "clicked")
        self.wait_for(lambda: bool(self.helper.pending_commands))
        self.assertEqual(self.helper.commands[-1], ["helper", "output", "73", "686470"])
        self.assertFalse(problem.property("visible"))
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(
            dict(ok=True, outputs=[dict(speakers, default=False), dict(phones, id=91, default=True)])), 0, "")
        self.wait_for(lambda: self.window.property("outputBusy") is False)
        self.assertFalse(problem.property("visible"))
        self.assertEqual([o["id"] for o in self.window.property("outputs").toVariant() if o["default"]], [91])

    def test_sound_device_reads_do_not_undo_a_confirmed_switch(self):
        for devices, change in (("outputs", "output"), ("microphones", "input")):
            with self.subTest(devices=devices):
                label = "USB " + change
                old = [dict(id=10, name="Built in", default=True, none=False),
                       dict(id=14, name=label, default=False, none=False)]
                self.helper.replies.update(microphones="[]", outputs="[]")
                self.helper.replies[devices] = json.dumps(old)
                select_settings_page(self.window, "sound")
                self.wait_for(lambda: self.sound_row(label) is not None)
                select_settings_page(self.window, "about")
                self.helper.held_commands = {devices, change}
                select_settings_page(self.window, "sound")
                self.wait_for(lambda: bool(self.helper.pending_commands))
                read = self.helper.pending_commands.pop(0)
                QMetaObject.invokeMethod(self.sound_row(label), "tapped")
                self.assertEqual(self.helper.commands[-1][1], change)
                new = [dict(old[0], default=False), dict(old[1], default=True)]
                self.helper.complete(self.helper.pending_commands.pop(), json.dumps(
                    dict(ok=True, outputs=new, sound=dict(inputs=new))))
                self.helper.complete(read, json.dumps(old))
                self.assertEqual(self.window.property(devices).toVariant(), new)
                self.assertEqual(self.helper.pending_commands, [])
                self.helper.held_commands.clear()
                select_settings_page(self.window, "about")

    def test_sound_loads_devices_once_and_refreshes_their_names_after_renaming(self):
        self.helper.commands.clear()
        speaker = dict(id=14, key="757362", default=True, name="USB speaker", none=False)
        self.helper.replies.update(microphones="[]", outputs=json.dumps([speaker]))
        select_settings_page(self.window, "sound")
        self.wait_for(lambda: self.sound_row("USB speaker") is not None)
        QTest.qWait(200)
        for command in ("outputs", "microphones"):
            self.assertEqual(self.helper.commands.count(["helper", command]), 1, self.helper.commands)
        if self.window.findChild(QObject, "appMixerModel"):
            self.assertNotIn(["helper", "apps-sound"], self.helper.commands)
        QMetaObject.invokeMethod(self.item("renameOutput-14"), "clicked")
        self.item("audioDeviceName").setProperty("text", "Desk")
        self.helper.replies["audio-name"] = json.dumps(dict(ok=True))
        self.helper.replies["outputs"] = json.dumps([dict(speaker, name="Desk")])
        QMetaObject.invokeMethod(self.item("saveAudioDeviceName"), "clicked")
        self.wait_for(lambda: self.sound_row("Desk") is not None)
        self.assertIn(["helper", "audio-name", speaker["key"], b"Desk".hex()], self.helper.commands)

    def test_sound_coalesces_device_changes_and_keeps_last_good_list_on_error(self):
        self.helper.held_commands = {"outputs"}
        self.helper.replies["microphones"] = "[]"
        select_settings_page(self.window, "sound")
        self.wait_for(lambda: bool(self.helper.pending_commands))
        speaker = dict(id=14, default=True, name="Desk", none=False)
        def request(changed):
            QMetaObject.invokeMethod(self.window, "loadOutputs", Q_ARG("QVariant", changed))

        # A regular poll racing a slow request must still allow it to finish.
        request(False)
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps([speaker]))
        self.assertEqual(self.window.property("outputs").toVariant(), [speaker])
        self.assertFalse(self.helper.pending_commands)
        # An actual device change should supersede the list being read.
        for _ in range(6):
            request(True)
        self.assertEqual(len(self.helper.pending_commands), 1)
        self.helper.complete(self.helper.pending_commands.pop(), "[]")
        self.assertEqual(self.window.property("outputs").toVariant(), [speaker])
        self.assertEqual(len(self.helper.pending_commands), 1)
        self.helper.complete(self.helper.pending_commands.pop(), '{"error":true}')
        self.assertEqual(self.window.property("outputs").toVariant(), [speaker])
        self.assertFalse(self.helper.pending_commands)

    def test_microphone_choice_says_when_it_has_gone_and_keeps_try_again(self):
        built_in = dict(id=57, name="Built-in Microphone", default=True, key="6d6963")
        scarlett = dict(id=74, name="Focusrite Scarlett 2i2 USB · Input 1", default=False, key="736331")
        self.helper.replies.update(microphones=json.dumps([built_in, scarlett]), outputs="[]")
        self.helper.held_commands.add("input")
        select_settings_page(self.window, "sound")
        self.wait_for(lambda: self.sound_row(scarlett["name"]) is not None)
        QMetaObject.invokeMethod(self.sound_row(scarlett["name"]), "tapped")
        self.wait_for(lambda: bool(self.helper.pending_commands))
        self.assertEqual(self.helper.commands[-1], ["helper", "input", "74", "736331"])
        # Unplugged meanwhile: said so, and the card stays to say it though one microphone is left.
        self.helper.replies["microphones"] = json.dumps([built_in])
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(
            dict(ok=False, problem="gone", sound=dict(inputs=[built_in]))), 0, "")
        problem = self.item("microphoneProblem")
        self.wait_for(lambda: problem.property("visible"))
        self.assertEqual(problem.property("title"),
                         "Focusrite Scarlett 2i2 USB · Input 1 isn't connected now. Connect it and try again.")
        self.assertTrue(self.item("search-microphone-choice").property("visible"))
        QMetaObject.invokeMethod(self.window, "loadMicrophones"); QTest.qWait(20)
        self.assertTrue(problem.property("visible"))
        # Plugged in again: Try again finds it by name, and once it's in use the message goes.
        QMetaObject.invokeMethod(self.retry(problem), "clicked")
        self.wait_for(lambda: bool(self.helper.pending_commands))
        self.assertEqual(self.helper.commands[-1], ["helper", "input", "74", "736331"])
        chosen = [dict(built_in, default=False), dict(scarlett, id=80, default=True)]
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(dict(ok=True, sound=dict(inputs=chosen))), 0, "")
        self.wait_for(lambda: not self.window.property("microphoneBusy"))
        self.assertFalse(problem.property("visible"))
        self.assertEqual(self.window.property("microphoneProblem"), "")

    def test_polling_is_scoped_coalesced_and_stops_when_minimized(self):
        select_settings_page(self.window, "about"); QTest.qWait(20)
        self.helper.commands.clear()
        QMetaObject.invokeMethod(self.window, "refresh")
        self.assertEqual(self.helper.commands, [])
        self.helper.hold_status = True
        select_settings_page(self.window, "sound"); QTest.qWait(20)
        for _ in range(8): QMetaObject.invokeMethod(self.window, "refresh")
        select_settings_page(self.window, "power"); QTest.qWait(20)
        status = [cmd for cmd in self.helper.commands if cmd[1] == "status"]
        self.assertEqual(status, [["helper", "status", "sound"]])
        self.helper.hold_status = False
        self.helper.complete(self.helper.pending_status.pop(), '{"volume":42}', 0, "")
        QTest.qWait(20)
        status = [cmd for cmd in self.helper.commands if cmd[1] == "status"]
        self.assertEqual(status[-1], ["helper", "status", "power"])
        self.window.setVisibility(QWindow.Minimized); QTest.qWait(20)
        self.helper.commands.clear()
        QMetaObject.invokeMethod(self.window, "refresh")
        self.assertEqual(self.helper.commands, [])
        self.window.showNormal(); QTest.qWait(20)
        self.assertIn(["helper", "status", "power"], self.helper.commands)

    def test_storage_capacity_loads_without_starting_a_folder_scan(self):
        self.helper.commands.clear()
        select_settings_page(self.window, "storage"); QTest.qWait(30)
        self.assertIn(["helper", "storage-capacity"], self.helper.commands)
        self.assertNotIn(["helper", "storage"], self.helper.commands)
        QMetaObject.invokeMethod(self.window, "measureStorage")
        QMetaObject.invokeMethod(self.window, "measureStorage")
        self.assertEqual(self.helper.commands.count(["helper", "storage"]), 1)
        self.wait_for(lambda: not self.window.property("storageBusy"))
        self.assertTrue(self.window.property("storageProblem"))  # malformed worker response is retryable

    def open_setup_drive(self):
        drive = dict(name="Test stick", path="/dev/demo", sequence="17", size=16 << 30,
                     token="d" * 64, table="gpt", format="", mounts=[], partitions=[], gaps=[],
                     system=False, locked=False, removable=True, usb=True, setupUsb=True)
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[drive]))
        select_settings_page(self.window, "storage")
        self.wait_for(lambda: self.window.property("disksLoaded"))
        self.helper.commands.clear()
        return drive

    def test_storage_routes_a_protected_drive_to_backups_instead_of_erase(self):
        drive = self.open_setup_drive()
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[
            dict(drive, backup=True, locked=True, setupUsb=False, token="e" * 64)]))
        QMetaObject.invokeMethod(self.window, "loadDisks")
        self.wait_for(lambda: not self.window.property("disksLoading"))
        self.assertFalse(self.item("setupUsb-/dev/demo").isVisible())
        self.assertFalse(self.item("resetUsb-/dev/demo").isVisible())
        button = self.item("manageBackup-/dev/demo")
        self.assertTrue(button.isVisible())
        QMetaObject.invokeMethod(button, "clicked")
        self.wait_for(lambda: self.window.property("page") == "backups")
        self.assertFalse(any(c[:2] == ["helper", "setup-usb"] for c in self.helper.commands))

    def test_storage_inventory_retries_once_keeps_review_and_never_resends_a_write(self):
        drive = self.open_setup_drive()
        self.window.resize(768, 720)
        QMetaObject.invokeMethod(self.item("setupUsb-/dev/demo"), "clicked")
        dialog = self.window.findChild(QObject, "diskChangeDialog")
        self.wait_for(lambda: dialog.property("opened"))
        confirm = self.item("confirmDiskChange")
        cancel = self.item("cancelDiskChange")
        self.assertEqual(cancel.property("text"), self.words.i18n("Cancel"))
        start = cancel.mapToScene(QPointF())
        self.helper.held_commands.add("storage-disks")
        QMetaObject.invokeMethod(self.window, "loadDisks")
        self.helper.complete(self.helper.pending_commands.pop(), "{}", 1)
        self.assertTrue(self.window.property("disksLoading"))
        self.assertFalse(confirm.isEnabled())
        self.assertEqual(dialog.property("title"), self.words.i18n("Checking connected drives…"))
        self.assertEqual(self.window.property("disks").toVariant(), [drive])
        self.wait_for(lambda: self.helper.pending_commands)
        self.assertEqual(cancel.mapToScene(QPointF()), start)
        other = dict(drive, path="/dev/other", sequence="20", token="a" * 64)
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(dict(ok=True, disks=[other, drive])))
        self.assertTrue(confirm.isEnabled())
        self.assertTrue(dialog.property("visible"))
        self.assertFalse(self.window.property("diskReadFailed"))
        QMetaObject.invokeMethod(dialog, "reject")
        self.assertEqual([cmd[1:] for cmd in self.helper.commands if cmd[1] in ("setup-usb", "storage-disks")],
                         [["storage-disks"], ["storage-disks"]])

    def test_storage_persistent_failure_unlocks_refresh_and_success_clears_the_error(self):
        drive = self.open_setup_drive()
        self.window.resize(768, 720)
        original = self.helper.replies["storage-disks"]
        refresh = self.item("refreshDisks")
        self.helper.replies["storage-disks"] = '{"ok":true,"disks":[null]}'
        QMetaObject.invokeMethod(refresh, "clicked")
        self.wait_for(lambda: self.window.property("diskReadFailed"))
        self.assertFalse(self.window.property("disksLoaded"))
        self.assertTrue(refresh.isEnabled())
        self.assertEqual(self.helper.commands.count(["helper", "storage-disks"]), 2)
        self.assertEqual(self.item("diskStatus").property("detail"),
                         self.words.i18n("Couldn't read the drives. Try refreshing."))
        capacity = self.item("storageFreeSpace")
        self.assertLessEqual(capacity.mapToScene(QPointF(capacity.property("paintedWidth"), 0)).x(),
                             self.window.width())
        self.helper.replies["storage-disks"] = original
        QMetaObject.invokeMethod(refresh, "clicked")
        self.wait_for(lambda: self.window.property("disksReady"))
        self.assertFalse(self.window.property("diskReadFailed"))
        self.assertEqual(self.item("diskStatus").property("detail"), "")
        self.assertEqual(self.window.property("disks").toVariant(), [drive])
        self.assertEqual(self.helper.commands.count(["helper", "storage-disks"]), 3)

    def test_storage_replacement_dismisses_review_and_cannot_inherit_confirmation(self):
        drive = self.open_setup_drive()
        QMetaObject.invokeMethod(self.item("setupUsb-/dev/demo"), "clicked")
        dialog = self.window.findChild(QObject, "diskChangeDialog")
        self.wait_for(lambda: dialog.property("opened"))
        confirm = self.item("confirmDiskChange")
        self.helper.held_commands.add("storage-disks")
        QMetaObject.invokeMethod(self.window, "loadDisks")
        self.window.setProperty("diskRefreshPending", True)
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(dict(
            ok=True, disks=[drive], setupJob=dict(state="done", sequence="17", message="Ready"))))
        self.assertFalse(confirm.isEnabled())
        self.assertEqual(self.window.property("setupUsbMessage"), "")
        self.window.setProperty("diskRefreshPending", False)
        QMetaObject.invokeMethod(self.window, "loadDisks")
        replacement = dict(drive, name="New stick", sequence="18", token="e" * 64, setupUsb=False)
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(dict(ok=True, disks=[replacement])))
        # A queued activation during the exit animation must also be harmless.
        QMetaObject.invokeMethod(dialog, "accept")
        self.wait_for(lambda: not dialog.property("visible"))
        self.assertEqual(self.item("diskStatus").property("detail"),
                         self.words.i18n("The drive changed. Choose it again to continue."))
        self.assertFalse(any(c[1] == "setup-usb" or (c[1] == "storage-disks" and len(c) > 2)
                             for c in self.helper.commands))
        QMetaObject.invokeMethod(self.item("setupUsb-/dev/demo"), "clicked")
        self.assertEqual(dialog.property("action"), "reset-usb")
        self.assertEqual(dialog.property("drive")["token"], replacement["token"])
        QMetaObject.invokeMethod(dialog, "reject")

    def test_installer_usb_reset_needs_its_own_confirmation(self):
        drive = dict(name="Test stick", path="/dev/demo", size=16 << 30, token="d" * 64, table="gpt",
                     format="iso9660", mounts=[], partitions=[], gaps=[], system=False, locked=False,
                     removable=True, usb=True, installer=True)
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[drive]))
        select_settings_page(self.window, "storage")
        self.wait_for(lambda: self.window.property("disksLoaded"))
        QMetaObject.invokeMethod(self.item("diskDetails-/dev/demo"), "clicked")
        reset = self.item("resetUsb-/dev/demo")
        self.assertTrue(reset.isVisible())
        dialog = self.window.findChild(QObject, "diskChangeDialog")
        command = ["helper", "setup-usb", "make", drive["token"]]
        QMetaObject.invokeMethod(reset, "clicked")
        self.assertTrue(dialog.property("visible"))
        purpose = self.item("usbPurpose")
        self.assertTrue(purpose.isEnabled())
        self.assertFalse(reset.isEnabled())
        self.assertEqual(purpose.property("currentIndex"), 1)
        purpose.setProperty("currentIndex", 0)
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait_for(lambda: not dialog.property("visible"))
        self.assertTrue(reset.isEnabled())
        self.assertFalse(any(c[:4] == command for c in self.helper.commands))
        self.assertFalse(any(c[:3] == ["helper", "storage-disks", "reset-usb"] for c in self.helper.commands))
        QMetaObject.invokeMethod(reset, "clicked")
        QMetaObject.invokeMethod(dialog, "accept")
        self.assertIn(command, self.helper.commands)
        self.assertFalse(any(c[:3] == ["helper", "storage-disks", "reset-usb"] for c in self.helper.commands))

    def test_setup_usb_repair_never_sends_an_erase_and_displays_verification_result(self):
        drive = dict(name="Test stick", path="/dev/demo", sequence="17", size=16 << 30, token="d" * 64, table="gpt",
                     format="", mounts=[], partitions=[], gaps=[], system=False, locked=False,
                     removable=True, usb=True, installer=False, setupUsb=True)
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[drive]))
        self.helper.replies["setup-usb"] = json.dumps(dict(ok=True, state="running", message="Checking files"))
        select_settings_page(self.window, "storage")
        self.wait_for(lambda: self.window.property("disksLoaded"))
        button = self.item("setupUsb-/dev/demo")
        self.assertTrue(button.isVisible())
        dialog = self.window.findChild(QObject, "diskChangeDialog")
        QMetaObject.invokeMethod(button, "clicked")
        self.assertEqual(dialog.property("action"), "repair-usb")
        QMetaObject.invokeMethod(dialog, "reject")
        self.assertFalse(any(c[1] == "setup-usb" for c in self.helper.commands))
        QMetaObject.invokeMethod(button, "clicked")
        QMetaObject.invokeMethod(dialog, "accept")
        self.wait_for(lambda: self.window.property("setupUsbMessage") == "Checking files")
        self.assertFalse(button.property("enabledPill"))
        self.assertIn(["helper", "setup-usb", "repair", drive["token"]], self.helper.commands)
        self.helper.replies["setup-usb"] = "incomplete status"
        self.wait_for(lambda: self.window.property("setupUsbMisses") == 1)
        self.assertTrue(self.window.property("diskBusy"))
        self.assertFalse(button.property("enabledPill"))
        job = dict(ok=True, state="done", sequence="17", message="All seven files verified.")
        self.helper.replies["setup-usb"] = json.dumps(job)
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[drive], setupJob=job))
        self.wait_for(lambda: not self.window.property("diskBusy"))
        self.wait_for(lambda: not self.window.property("disksLoading"))
        self.assertEqual(self.window.property("setupUsbMessage"), "All seven files verified.")
        self.assertEqual([cmd[2] for cmd in self.helper.commands if cmd[1] == "setup-usb"],
                         ["repair", "status", "status"])
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[dict(drive, sequence="18")]))
        QMetaObject.invokeMethod(self.window, "loadDisks")
        self.wait_for(lambda: not self.window.property("disksLoading"))
        self.assertEqual(self.window.property("setupUsbMessage"), "")
        self.assertFalse(any(c[1] == "storage-disks" and len(c) > 2 for c in self.helper.commands))

    def test_setup_usb_reopens_on_verified_result_then_drops_it_after_changes(self):
        drive = dict(name="Test stick", path="/dev/demo", sequence="17", size=16 << 30, token="d" * 64, table="gpt",
                     format="", mounts=[], partitions=[], gaps=[], system=False, locked=False,
                     removable=True, usb=True, installer=False, setupUsb=True)
        job = dict(ok=True, state="done", sequence="17", message="All seven files verified.")
        def answer(result):
            self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[drive], setupJob=result))
        answer(job)
        select_settings_page(self.window, "storage")
        self.wait_for(lambda: self.window.property("disksLoaded"))
        self.assertEqual(self.window.property("setupUsbMessage"), job["message"])
        for result, message in [(dict(state="idle"), ""),
                                (dict(job, sequence="18"), ""),
                                (dict(job, state="failed", message="Try repair"), "Try repair"),
                                (dict(job, state="interrupted", message="Interrupted"), "Interrupted")]:
            answer(result)
            QMetaObject.invokeMethod(self.window, "loadDisks")
            self.wait_for(lambda: not self.window.property("disksLoading"))
            self.assertEqual(self.window.property("setupUsbMessage"), message)
            self.assertFalse(self.window.property("diskBusy"))
        self.assertFalse(any(c[1] == "setup-usb" for c in self.helper.commands))

    def test_setup_usb_failure_cannot_follow_a_replacement_at_the_same_path(self):
        drive = dict(name="Test stick", path="/dev/demo", sequence="17", size=16 << 30, token="d" * 64, table="gpt",
                     format="", mounts=[], partitions=[], gaps=[], system=False, locked=False,
                     removable=True, usb=True, installer=False, setupUsb=True)
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[drive]))
        select_settings_page(self.window, "storage")
        self.wait_for(lambda: self.window.property("disksLoaded"))
        QMetaObject.invokeMethod(self.item("setupUsb-/dev/demo"), "clicked")
        job = dict(ok=True, state="failed", sequence="17", message="Retry this download")
        replacement = dict(drive, sequence="18", token="e" * 64, setupUsb=False)
        self.helper.replies["setup-usb"] = json.dumps(job)
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[replacement], setupJob=dict(state="idle")))
        QMetaObject.invokeMethod(self.window.findChild(QObject, "diskChangeDialog"), "accept")
        self.wait_for(lambda: not self.window.property("diskBusy") and not self.window.property("disksLoading"))
        self.assertEqual(self.window.property("setupUsbMessage"), "")
        self.assertEqual([cmd[2] for cmd in self.helper.commands if cmd[1] == "setup-usb"], ["repair"])

    def test_setup_usb_retry_message_identifies_the_right_stick_and_requires_review(self):
        drive = dict(name="Test stick", path="/dev/demo", sequence="17", size=16 << 30, token="d" * 64, table="gpt",
                     format="", mounts=[], partitions=[], gaps=[], system=False, locked=False,
                     removable=True, usb=True, installer=False, setupUsb=True)
        other = dict(drive, path="/dev/other", sequence="18", token="e" * 64)
        job = dict(ok=True, state="failed", sequence="17", message="Download interrupted at 75%. Try again to resume.")
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[other, drive], setupJob=job))
        select_settings_page(self.window, "storage")
        self.wait_for(lambda: self.window.property("disksLoaded"))
        self.assertEqual(self.item("setupInfo-/dev/demo").property("detail"), job["message"])
        self.assertNotEqual(self.item("setupInfo-/dev/other").property("detail"), job["message"])
        QMetaObject.invokeMethod(self.item("setupUsb-/dev/demo"), "clicked")
        dialog = self.window.findChild(QObject, "diskChangeDialog")
        self.assertEqual(dialog.property("action"), "repair-usb")
        QMetaObject.invokeMethod(dialog, "reject")
        self.assertFalse(any(c[1] == "setup-usb" for c in self.helper.commands))

    def test_setup_usb_missing_progress_keeps_controls_locked_while_worker_owns_drive(self):
        drive = dict(name="Test stick", path="/dev/demo", sequence="17", size=16 << 30, token="d" * 64, table="gpt",
                     format="", mounts=[], partitions=[], gaps=[], system=False, locked=False,
                     removable=True, usb=True, installer=False, setupUsb=True)
        job = dict(ok=True, state="running")
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[drive], setupJob=job))
        self.helper.replies["setup-usb"] = json.dumps(job)
        select_settings_page(self.window, "storage")
        self.wait_for(lambda: self.window.property("disksLoaded"))
        self.wait_for(lambda: ["helper", "setup-usb", "status"] in self.helper.commands)
        self.assertTrue(self.window.property("diskBusy"))
        self.assertTrue(self.window.property("setupUsbMessage"))
        self.assertFalse(self.item("setupUsb-/dev/demo").property("enabledPill"))
        self.assertFalse(any(c[1] == "setup-usb" and c[2] != "status" for c in self.helper.commands))

    def test_setup_usb_without_drive_counters_only_shows_live_verification_once(self):
        drive = dict(name="Test stick", path="/dev/demo", sequence="17", size=16 << 30, token="d" * 64, table="gpt",
                     format="", mounts=[], partitions=[dict(mounts=[], busy=False, path="/dev/demo1", size=15 << 30)],
                     gaps=[], system=False, locked=False, removable=True, usb=True, setupUsb=True, setupReady=True)
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[drive], setupJob=dict(state="idle")))
        self.helper.replies["setup-usb"] = json.dumps(dict(state="done", sequence="17", message="Verified now"))
        select_settings_page(self.window, "storage")
        self.wait_for(lambda: self.window.property("disksLoaded"))
        QMetaObject.invokeMethod(self.item("setupUsb-/dev/demo"), "clicked")
        QMetaObject.invokeMethod(self.window.findChild(QObject, "diskChangeDialog"), "accept")
        self.wait_for(lambda: self.window.property("setupUsbMessage") == "Verified now")
        QMetaObject.invokeMethod(self.window, "loadDisks")
        self.wait_for(lambda: not self.window.property("disksLoading"))
        self.assertEqual(self.window.property("setupUsbMessage"), "")

    def test_storage_shows_drives_and_requires_confirmation_before_resetting_gpt(self):
        drive = dict(name="Test drive", path="/dev/fixture", size=4 * 1024**3, token="a" * 64,
                     table="gpt", format="", mounts=[], partitions=[], gaps=[],
                     system=False, locked=False, removable=True)
        self.helper.replies["storage-disks"] = json.dumps(dict(ok=True, disks=[drive]))
        select_settings_page(self.window, "storage")
        self.wait_for(lambda: self.window.property("disksLoaded"))
        details = self.item("diskDetails-/dev/fixture")
        QMetaObject.invokeMethod(details, "clicked")
        erase = self.item("diskErase-/dev/fixture")
        QMetaObject.invokeMethod(erase, "clicked")
        dialog = self.window.findChild(QObject, "diskChangeDialog")
        self.assertTrue(dialog.property("visible"))
        self.assertFalse(any(cmd[:3] == ["helper", "storage-disks", "erase"] for cmd in self.helper.commands))
        QMetaObject.invokeMethod(dialog, "reject")
        self.assertFalse(any(cmd[:3] == ["helper", "storage-disks", "erase"] for cmd in self.helper.commands))
        QMetaObject.invokeMethod(erase, "clicked")
        QMetaObject.invokeMethod(dialog, "accept")
        self.assertTrue(any(cmd[:4] == ["helper", "storage-disks", "erase", drive["token"]]
                            for cmd in self.helper.commands))

    def open_wifi_network(self):
        self.helper.replies.update(status='{"wifi":true}', lan='{"available":true,"devices":[]}')
        self.helper.replies["wifi-list"] = json.dumps([
            dict(name="Studio", active=False, secure=True, known=False, enterprise=False, signal=80)])
        select_settings_page(self.window, "wifi")
        self.wait_for(lambda: self.window.property("netsLoaded") and not self.window.property("statusBusy"))
        return self.item("wifiNetwork-" + b"Studio".hex())

    def test_preference_events_wait_for_busy_reads_and_keep_quick_error_recovery(self):
        timer = self.window.findChild(QObject, "settingsStatusRefresh")
        self.window.setProperty("preferenceEvents", True)
        self.helper.hold_status = True
        QMetaObject.invokeMethod(self.window, "refresh")
        self.wait_for(lambda: bool(self.helper.pending_status))
        for _ in range(3):
            self.window.setProperty("preferencePending", True)
        self.helper.complete(self.helper.pending_status.pop(), '{"light":"mist"}')
        self.assertEqual(timer.property("interval"), 30000)
        self.wait_for(lambda: bool(self.helper.pending_status))
        self.helper.complete(self.helper.pending_status.pop(), "bad reply", 1)
        self.assertEqual(timer.property("interval"), 4000)
        self.assertEqual(self.window.property("info").toVariant()["light"], "mist")

        self.helper.held_commands.add("notify")
        select_settings_page(self.window, "notifications")
        self.wait_for(lambda: bool(self.helper.pending_commands))
        for _ in range(3):
            self.window.setProperty("preferencePending", True)
        self.helper.complete(self.helper.pending_commands.pop(), '{"apps":[],"quiet":false}')
        self.assertEqual(timer.property("interval"), 30000)
        self.wait_for(lambda: bool(self.helper.pending_commands))
        self.assertEqual(self.helper.commands.count(["helper", "notify"]), 2)
        timed = json.dumps(dict(apps=[], quiet=True, quietUntil=time.time()+180))
        self.helper.complete(self.helper.pending_commands.pop(), timed)
        self.assertEqual(timer.property("interval"), 4000)
        self.window.setVisibility(QWindow.Minimized)
        self.wait_for(lambda: not timer.property("running"))
        self.window.showNormal()
        self.wait_for(lambda: bool(self.helper.pending_commands))
        # A read started before hiding can miss a change while unwatched.
        self.window.setVisibility(QWindow.Minimized)
        self.wait_for(lambda: not timer.property("running"))
        self.window.showNormal()
        self.wait_for(lambda: self.window.property("preferencePending"))
        self.helper.complete(self.helper.pending_commands.pop(), timed)
        self.wait_for(lambda: bool(self.helper.pending_commands))
        self.helper.complete(self.helper.pending_commands.pop(), '{"apps":[],"quiet":false}')
        self.assertEqual(timer.property("interval"), 30000)
        self.window.setProperty("preferenceEvents", False)
        self.assertEqual(timer.property("interval"), 4000)

    def test_wifi_cached_list_appears_before_refresh_and_empty_cache_is_not_final(self):
        self.helper.held_commands.add("wifi-list")
        self.helper.replies["status"] = '{"wifi":true}'
        select_settings_page(self.window, "wifi")
        self.wait_for(lambda: bool(self.helper.pending_commands))
        self.assertIn(["helper", "wifi-list", "cached"], self.helper.commands)
        self.helper.complete(self.helper.pending_commands.pop(), "[]")
        self.assertFalse(self.window.property("netsLoaded"))
        self.wait_for(lambda: bool(self.helper.pending_commands))
        self.assertIn(["helper", "wifi-list"], self.helper.commands)
        self.helper.complete(self.helper.pending_commands.pop(), "[]")
        self.assertTrue(self.window.property("netsLoaded"))
        self.assertFalse(self.window.property("netsFailed"))

    def test_bluetooth_exposure_coalesces_but_a_device_change_rechecks_after_loading(self):
        self.helper.hold_status = True
        self.helper.commands.clear()
        select_settings_page(self.window, "bluetooth")
        self.wait_for(lambda: bool(self.helper.pending_status))
        for _ in range(3):
            QMetaObject.invokeMethod(self.window, "refreshExposedConnections")
        self.assertFalse(self.window.property("connectionPending"))
        for _ in range(3):
            QMetaObject.invokeMethod(self.window, "refreshConnections")
        self.assertTrue(self.window.property("connectionPending"))
        self.helper.complete(self.helper.pending_status.pop(), '{"bluetooth":false,"devices":[]}')
        self.wait_for(lambda: bool(self.helper.pending_status))
        self.helper.complete(self.helper.pending_status.pop(), '{"bluetooth":true,"devices":[]}')
        self.assertTrue(self.item("bluetoothPower").property("checked"))
        self.assertEqual(self.helper.commands.count(["helper", "status", "bluetooth"]), 2)

    def test_wifi_late_scan_keeps_the_password_editor_and_join_is_single_flight(self):
        row = self.open_wifi_network()
        self.helper.held_commands.update(["wifi-list", "wifi-join"])
        QMetaObject.invokeMethod(self.window, "loadNetworks")
        for _ in range(5):
            QMetaObject.invokeMethod(self.window, "loadNetworks")
        self.assertEqual(len(self.helper.pending_commands), 1)
        row.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key_Return)
        field = self.item("wifiPassword-" + b"Studio".hex())
        self.wait_for(field.hasActiveFocus)
        for letter in "sample":
            QTest.keyClick(self.window, letter)
        self.helper.complete(self.helper.pending_commands.pop(), "[]")
        QTest.qWait(20)
        self.assertEqual(field.property("text"), "sample")
        self.assertTrue(field.hasActiveFocus())
        self.assertFalse(self.helper.pending_commands)
        for _ in range(2):
            QMetaObject.invokeMethod(field, "accepted")
        self.assertEqual(len(self.helper.pending_commands), 1)
        self.assertEqual(self.helper.commands[-1][1], "wifi-join")
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":false}')
        self.wait_for(lambda: self.window.property("joinState") == "failed")
        self.assertEqual(field.property("text"), "")
        self.assertTrue(field.hasActiveFocus())
        self.assertFalse(self.helper.pending_commands)
        for letter in "retry":
            QTest.keyClick(self.window, letter)
        QMetaObject.invokeMethod(field, "accepted")
        self.helper.held_commands.clear()
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true}')
        self.wait_for(lambda: not self.window.property("joining"))
        self.assertEqual(field.property("text"), "")

    def test_wifi_scan_failure_keeps_rows_and_retry_recovers(self):
        row = self.open_wifi_network()
        self.helper.held_commands.add("wifi-list")
        QMetaObject.invokeMethod(self.window, "loadNetworks")
        self.helper.complete(self.helper.pending_commands.pop(), "", 1)
        self.assertTrue(row.isVisible())
        retry = self.item("wifiScanStatus")
        self.assertTrue(retry.property("tappable"))
        self.helper.held_commands.clear()
        QMetaObject.invokeMethod(retry, "tapped")
        self.wait_for(lambda: not self.window.property("netsFailed"))
        self.assertFalse(retry.isVisible())
        self.assertTrue(row.isVisible())

    def test_bluetooth_one_snapshot_ignores_stale_status_and_recovers_after_failure(self):
        address = "AA:BB:CC:DD:EE:FF"
        device = dict(name="Headphones", connected=False, address=address, icon="audio-headset")
        snapshot = json.dumps(dict(bluetooth=True, devices=[device]))
        self.helper.replies.update(status=snapshot)
        select_settings_page(self.window, "bluetooth")
        self.wait_for(lambda: self.window.property("info").toVariant().get("bluetooth") is True)
        self.assertFalse(any(c[1] == "bt-list" for c in self.helper.commands))
        button = self.item("bluetoothConnect-" + address)
        self.helper.hold_status = True
        QMetaObject.invokeMethod(self.window, "refresh")
        self.helper.held_commands.add("quick-options")
        for _ in range(2):
            QMetaObject.invokeMethod(button, "clicked")
        self.assertEqual(len(self.helper.pending_commands), 1)
        self.assertEqual(self.helper.commands[-1][2:], ["bluetooth-device", "connect", address])
        self.helper.complete(self.helper.pending_status.pop(), '{"bluetooth":false,"devices":[]}')
        self.assertTrue(button.isVisible())
        self.assertFalse(button.property("enabledPill"))
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":false}', 1)
        self.assertEqual(self.window.property("deviceFailed"), address)
        self.helper.complete(self.helper.pending_status.pop(), '{}', 1)
        self.assertTrue(self.window.property("connectionUnavailable"))
        self.assertTrue(button.isVisible())
        power = self.item("bluetoothPower")
        QMetaObject.invokeMethod(power, "tapped")
        self.helper.complete(self.helper.pending_status.pop(), snapshot)
        self.assertFalse(self.window.property("connectionUnavailable"))
        self.assertTrue(button.property("enabledPill"))
        QMetaObject.invokeMethod(button, "clicked")
        self.helper.complete(self.helper.pending_commands.pop(), json.dumps(dict(ok=True, devices=[dict(device, connected=True)])))
        self.assertEqual(self.window.property("deviceFailed"), "")
        self.assertTrue(self.window.property("devices").toVariant()[0]["connected"])

    def test_wifi_switch_waits_for_verified_state_and_drops_stale_scans(self):
        self.open_wifi_network()
        self.helper.held_commands.update(("quick-options", "wifi-list"))
        QMetaObject.invokeMethod(self.window, "loadNetworks")
        power = self.item("wifiPower")
        QMetaObject.invokeMethod(power, "tapped")
        self.assertTrue(power.property("checked"))
        self.assertFalse(power.property("tappable"))
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":false,"enabled":true}', 1)
        self.assertTrue(power.property("checked"))
        self.assertEqual(self.window.property("radioFailed"), "wifi")
        self.helper.complete(self.helper.pending_commands.pop(0), "[]")
        self.assertTrue(self.item("wifiNetwork-" + b"Studio".hex()).isVisible())
        QMetaObject.invokeMethod(power, "tapped")
        self.helper.replies["status"] = '{"wifi":false}'
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":true,"enabled":false}')
        self.wait_for(lambda: not power.property("checked"))
        self.assertEqual(self.window.property("radioFailed"), "")

    def test_internet_shows_wired_details_and_keeps_wifi_controls(self):
        self.helper.replies["status"] = json.dumps(dict(wifi=True, network="Office Wi-Fi", lanConnected=True))
        self.helper.replies["lan"] = json.dumps(dict(available=True, devices=[
            dict(device="enp1s0", profile="Office Ethernet", state="connected", ipv4=["192.0.2.2/24"],
                 ipv6=["2001:db8::2/64"], gateways=["192.0.2.1"], dns=["192.0.2.53"]),
            dict(device="enp2s0", profile="", state="unplugged")]))
        self.helper.replies["wifi-list"] = "[]"
        QMetaObject.invokeMethod(self.window, "open", Q_ARG("QVariant", "wifi#lan"))
        select_settings_page(self.window, self.window.property("page"))

        def texts(item):
            return [item.property("text")] + [text for child in item.childItems() for text in texts(child)]

        content = self.window.contentItem()
        self.wait_for(lambda: "2001:db8::2/64" in texts(content) and "Office Wi-Fi" in texts(content))
        labels = texts(content)
        tr = self.words.i18n
        for label in (tr("Internet"), tr("LAN (Ethernet)"), tr("Connected to LAN"), "Office Ethernet", tr("Cable unplugged"),
                      "192.0.2.53", tr("Manage wired connections…"), tr("Wi-Fi"), "Office Wi-Fi"):
            self.assertIn(label, labels)
        self.assertEqual(self.window.property("page"), "wifi")
        self.assertIn(["helper", "lan"], self.helper.commands)
        self.wait_for(lambda: self.window.property("pendingAnchor") == "")
        self.helper.replies["lan"] = json.dumps(dict(available=True, devices=[
            dict(device="enp1s0", profile="", state="unplugged")]))
        QMetaObject.invokeMethod(self.window, "loadWiredNetwork")
        self.wait_for(lambda: tr("Connected to %1", "Office Wi-Fi") in texts(content))
        self.assertNotIn("192.0.2.53", texts(content))
        # A failed look says so rather than "no adapter".
        self.helper.replies["lan"] = "not json"
        QMetaObject.invokeMethod(self.window, "loadWiredNetwork")
        self.wait_for(lambda: tr("Wired connection details unavailable") in texts(content))
        self.assertNotIn(tr("No Ethernet adapter detected"), texts(content))

    def test_wallet_policy_waits_for_confirmation_and_does_not_poll(self):
        state = dict(enabled=True, policy="session", unlocked=True, manager=True, automaticLogin=True)
        self.helper.replies['wallet-status'] = json.dumps(state)
        select_settings_page(self.window, 'privacy'); QTest.qWait(40)
        QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'privacy#passwords'))
        select_settings_page(self.window, self.window.property("page"))
        QTest.qWait(200)
        self.assertEqual(self.window.property('page'), 'passwords')
        self.assertEqual(self.window.property('pendingAnchor'), '')
        self.assertEqual(self.window.property('walletInfo').toVariant()['policy'], 'session')
        self.helper.held_commands.add('wallet-policy')
        QMetaObject.invokeMethod(self.window, 'walletAction', Q_ARG('QVariant', 'policy'), Q_ARG('QVariant', '10'))
        QMetaObject.invokeMethod(self.window, 'walletAction', Q_ARG('QVariant', 'policy'), Q_ARG('QVariant', '30'))
        self.assertTrue(self.window.property('walletBusy'))
        self.assertEqual(self.window.property('walletInfo').toVariant()['policy'], 'session')
        self.assertEqual(sum(c[1] == 'wallet-policy' for c in self.helper.commands), 1)
        ticket = self.helper.pending_commands.pop()
        self.helper.complete(ticket, '{"ok":false}', 0, ''); QTest.qWait(10)
        self.assertFalse(self.window.property('walletBusy'))
        self.assertTrue(self.window.property('walletProblem'))
        self.assertFalse(self.window.property('walletChanged'))
        self.helper.held_commands.clear()
        self.helper.replies['wallet-policy'] = json.dumps(dict(ok=True, state=dict(state, policy='10')))
        QMetaObject.invokeMethod(self.window, 'walletAction', Q_ARG('QVariant', 'policy'), Q_ARG('QVariant', '10'))
        QTest.qWait(40)
        self.assertEqual(self.window.property('walletInfo').toVariant()['policy'], '10')
        self.assertTrue(self.window.property('walletChanged'))
        self.helper.commands.clear(); QTest.qWait(2200)
        self.assertFalse(any(c[1].startswith('wallet-') for c in self.helper.commands))

    def test_wallet_restore_and_app_badges_have_independent_switches(self):
        wallet = {"enabled": True, "restorePromptControl": True, "restoredWalletPrompts": True}
        self.helper.replies["wallet-status"] = json.dumps(wallet)
        select_settings_page(self.window, "passwords")
        row = self.item("restoredWalletPrompts")
        self.wait_for(lambda: row.property("tappable"))
        self.assertTrue(row.property("checked"))
        self.helper.replies["wallet-restore-prompts"] = json.dumps(
            {"ok": True, "state": dict(wallet, restoredWalletPrompts=False)})
        QMetaObject.invokeMethod(row, "tapped")
        self.wait_for(lambda: not row.property("checked"))
        self.assertIn(["helper", "wallet-restore-prompts", "off"], self.helper.commands)

        app = {"id": "chatgpt", "name": "ChatGPT", "icon": "chatgpt", "popups": True, "badges": True}
        state = {"quiet": False, "apps": [app]}
        self.helper.replies["notify"] = json.dumps(state)
        select_settings_page(self.window, "notifications")
        self.wait_for(lambda: bool(self.window.property("notifyInfo").toVariant().get("apps")))
        row = self.item("taskbarBadge-chatgpt")
        self.assertTrue(row.property("checked"))
        app["badges"] = False
        self.helper.replies["notify"] = json.dumps(state)
        self.helper.replies["notify-badge"] = json.dumps({"ok": True, "state": state})
        QMetaObject.invokeMethod(row, "tapped")
        self.wait_for(lambda: not self.window.property("notifyInfo").toVariant()["apps"][0]["badges"])
        self.assertIn(["helper", "notify-badge", "chatgpt".encode().hex(), "off"], self.helper.commands)
        self.assertTrue(self.window.property("notifyInfo").toVariant()["apps"][0]["popups"])

    def test_app_login_switch_waits_for_service_result(self):
        state = dict(enabled=True, appOffers=False, appOffersAvailable=True, appOffersRunning=False)
        self.helper.replies['wallet-status'] = json.dumps(state)
        select_settings_page(self.window, 'passwords')
        row = self.item('appLoginOffersRow')
        self.wait_for(lambda: row.property('tappable') and not self.window.property('walletBusy'))
        self.assertTrue(row.property('tappable'))
        self.helper.held_commands.add('wallet-app-offers')
        QMetaObject.invokeMethod(row, 'tapped')
        self.assertTrue(self.window.property('walletBusy'))
        self.assertFalse(self.window.property('walletInfo').toVariant()['appOffers'])
        self.assertEqual(self.helper.commands[-1][1:], ['wallet-app-offers', 'on'])
        ticket = self.helper.pending_commands.pop()
        self.helper.complete(ticket, json.dumps(dict(ok=False, state=state)), 0, '')
        self.wait_for(lambda: not self.window.property('walletBusy') and bool(self.window.property('walletProblem')))
        self.assertFalse(self.window.property('walletInfo').toVariant()['appOffers'])
        self.assertTrue(self.window.property('walletProblem'))
        self.helper.held_commands.clear()
        self.helper.replies['wallet-app-offers'] = json.dumps(dict(ok=True, state=dict(state, appOffers=True, appOffersRunning=True)))
        QMetaObject.invokeMethod(row, 'tapped')
        self.wait_for(lambda: not self.window.property('walletBusy')
                      and self.window.property('walletInfo').toVariant().get('appOffers') is True)
        self.assertTrue(self.window.property('walletInfo').toVariant()['appOffers'])
        self.assertFalse(self.window.property('walletChanged'))  # unrelated unlock policy

    def test_passwords_page_opens_native_managers_without_reading_entries(self):
        state = dict(enabled=True, policy='session', unlocked=False, manager=True, preferences=True, browser=True)
        self.helper.replies['wallet-status'] = json.dumps(state)
        QMetaObject.invokeMethod(self.window, 'open', Q_ARG('QVariant', 'passwords'))
        select_settings_page(self.window, self.window.property("page"))
        self.wait_for(lambda: self.window.property('walletInfo').toVariant().get('manager') is True
                      and not self.window.property('walletBusy'))
        pending = [self.window.contentItem()]; buttons = {}
        while pending:
            item = pending.pop()
            if item.objectName().startswith('wallet') and item.objectName().endswith('Button'):
                buttons[item.objectName()] = item
            pending.extend(item.childItems())
        for name, action in (('walletManageButton','manage'), ('walletAccessButton','access'), ('walletBrowserButton','browser'), ('walletZenButton','zen')):
            self.assertTrue(buttons[name].property('enabled'), name)
            self.helper.replies['wallet-' + action] = '{"ok":true}'
            self.assertTrue(QMetaObject.invokeMethod(buttons[name], 'clicked'))
            self.wait_for(lambda: not self.window.property('walletBusy'))
            self.assertEqual(self.helper.commands[-1][1], 'wallet-' + action)
        support = self.item('appLoginSupportButton')
        self.helper.replies['wallet-app-support'] = '{"ok":true}'
        self.assertTrue(QMetaObject.invokeMethod(support, 'clicked'))
        self.wait_for(lambda: not self.window.property('walletBusy'))
        self.assertEqual(self.helper.commands[-1][1], 'wallet-app-support')
        self.assertFalse(any(any(word in str(command) for word in ('readPassword', 'readEntry', 'folderList')) for command in self.helper.commands))

    def test_update_history_loads_on_demand_coalesces_and_recovers(self):
        self.helper.hold_history = True
        select_settings_page(self.window, "updates"); QTest.qWait(30)
        for _ in range(6):
            QMetaObject.invokeMethod(self.window, "loadUpdateHistory")
            QMetaObject.invokeMethod(self.window, "refresh")
        self.assertEqual(self.helper.commands.count(["helper", "update-history"]), 1)
        self.assertNotIn(["helper", "status", "updates"], self.helper.commands)
        self.assertTrue(self.window.property("updateHistoryBusy"))
        ticket = self.helper.pending_history.pop()
        self.helper.complete(ticket, '{"ok":true,"items":[{"time":1793352638000,"result":"failed"}],"state":"idle"}', 0, "")
        QTest.qWait(30)
        state = self.window.property("updateHistory").toVariant()
        self.assertEqual(state["items"][0]["result"], "failed")
        self.assertFalse(self.window.property("updateHistoryBusy"))
        QTest.qWait(2100)
        self.assertEqual(self.helper.commands.count(["helper", "update-history"]), 1)
        for response, code, expected in (("{}", 0, False),
                                          ('{"ok":true,"items":[null],"state":"idle"}', 0, False),
                                          ('{"ok":true,"items":[{"time":1,"result":"unknown"}],"state":"idle"}', 0, False),
                                          ('{"ok":true,"items":[{"time":"today","result":"done"}],"state":"idle"}', 0, False),
                                          ('{"ok":true,"items":[],"state":"idle"}', 1, False),
                                          ('{"ok":true,"items":[],"state":"idle"}', 0, True)):
            QMetaObject.invokeMethod(self.window, "loadUpdateHistory")
            self.helper.complete(self.helper.pending_history.pop(), response, code, "")
            QTest.qWait(20)
            self.assertEqual(self.window.property("updateHistory").toVariant()["ok"], expected)

    def test_backups_confirm_snapshot_deletion_and_read_back_after_denial(self):
        state = dict(ok=True, drives=[], drive="ABCD-1234", label="Travel", versions=True, kept=8)
        self.helper.replies["backup"] = json.dumps(state)
        self.helper.held_commands.add("keep")
        select_settings_page(self.window, "backups")
        self.wait_for(lambda: self.window.property("backup").toVariant().get("versions"))
        row = self.item("keepVersions")
        dialog = self.window.findChild(QObject, "stopVersionsDialog")
        QMetaObject.invokeMethod(row, "tapped")
        self.wait_for(lambda: dialog.property("opened"))
        self.assertTrue(self.item("cancelStopVersions").hasActiveFocus())
        self.assertEqual(self.item("confirmStopVersions").property("text"), self.words.i18n("Turn off and delete"))
        QTest.keyClick(self.window, Qt.Key_Space)
        self.wait_for(lambda: not dialog.property("visible"))
        self.assertFalse(self.helper.pending_commands)
        self.assertTrue(row.property("checked"))
        QMetaObject.invokeMethod(row, "tapped")
        self.wait_for(lambda: dialog.property("opened"))
        QMetaObject.invokeMethod(dialog, "accept")
        self.wait_for(lambda: self.helper.pending_commands)
        self.assertTrue(row.property("checked"))
        self.assertFalse(row.property("tappable"))
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":false,"versions":true,"kept":8}')
        self.wait_for(lambda: self.window.property("keepMessage"))
        self.assertTrue(row.property("checked"))
        self.assertTrue(row.property("tappable"))
        self.assertEqual(self.window.property("backup").toVariant()["drive"], "ABCD-1234")
        self.assertEqual(self.helper.commands.count(["helper", "keep", "off"]), 1)

    def test_backups_report_exclusions_only_on_filtered_versions(self):
        state = dict(ok=True, drives=[], versions=True, kept=1, cacheFiltered=True)
        self.helper.replies["backup"] = json.dumps(state)
        select_settings_page(self.window, "backups")
        self.wait_for(lambda: self.window.property("backup").toVariant().get("cacheFiltered"))
        row = self.item("backupCoverage")
        self.assertEqual(row.property("detail"), self.words.i18n(
            "The latest backup skipped the search index, app caches and Trash."))
        self.window.setProperty("backup", dict(state, cacheFiltered=False))
        self.wait_for(lambda: row.property("detail") == self.words.i18n("Opens in Files: copy back what you need."))

    def test_backups_local_versions_remain_available_when_drive_scan_fails(self):
        self.helper.replies["backup"] = '{"ok":false,"versions":false,"kept":0,"lookBack":{}}'
        select_settings_page(self.window, "backups")
        self.wait_for(lambda: self.window.property("backupProblem"))
        row = self.item("keepVersions")
        self.assertTrue(row.property("tappable"))
        self.assertFalse(row.property("checked"))
        self.helper.replies["keep"] = '{"ok":true,"versions":true,"kept":1,"lookBack":{}}'
        QMetaObject.invokeMethod(row, "tapped")
        self.wait_for(lambda: row.property("checked"))
        self.assertTrue(self.window.property("backupProblem"))
        self.assertEqual(self.helper.commands.count(["helper", "keep", "on"]), 1)

    def test_backups_open_uses_reviewed_drive_and_reports_a_failed_launch(self):
        self.helper.replies["backup"] = json.dumps(dict(ok=True, drives=[], drive="ABCD-1234", plugged=True))
        self.helper.held_commands.add("backup-open-drive")
        select_settings_page(self.window, "backups")
        self.wait_for(lambda: self.window.property("backup").toVariant().get("plugged"))
        for _ in range(3):
            QMetaObject.invokeMethod(self.item("backupOpen"), "clicked")
        self.assertEqual(self.helper.commands.count(["helper", "backup-open-drive", "ABCD-1234"]), 1)
        self.helper.complete(self.helper.pending_commands.pop(), '{"ok":false}')
        self.wait_for(lambda: self.window.property("backupMessage"))
        self.assertTrue(self.item("backupOpen").property("enabledPill"))

    def test_backups_retry_only_inventory_and_keep_existing_drive_on_failure(self):
        state = dict(ok=True, drives=[], drive="ABCD-1234", label="Travel", copying=False, plugged=True)
        self.helper.replies["backup"] = json.dumps(state)
        select_settings_page(self.window, "backups")
        self.wait_for(lambda: self.window.property("backup").toVariant().get("plugged"))
        self.helper.commands.clear()
        self.helper.replies["backup"] = "broken"
        QMetaObject.invokeMethod(self.window, "loadBackup")
        self.wait_for(lambda: self.window.property("backupProblem"))
        self.assertEqual(self.window.property("backup").toVariant(), state)
        self.assertFalse(self.item("backupCopy").property("enabledPill"))
        self.assertTrue(self.item("backupRefresh").isVisible())
        self.helper.replies["backup"] = json.dumps(state)
        self.wait_for(lambda: not self.window.property("backupProblem"))
        self.assertEqual([cmd for cmd in self.helper.commands if cmd[1].startswith("backup")],
                         [["helper", "backup"]] * 2)
        self.window.setProperty("diskRefreshPending", True)
        self.assertFalse(self.item("backupCopy").property("enabledPill"))
        self.window.setProperty("diskRefreshPending", False)
        self.assertTrue(self.item("backupCopy").property("enabledPill"))

    def test_backups_report_failed_launch_and_do_not_repeat_it(self):
        self.helper.replies.update({"backup": json.dumps(dict(drive="ABCD-1234", drives=[], plugged=True)),
                                    "backup-now": '{"ok":false}'})
        select_settings_page(self.window, "backups")
        self.wait_for(lambda: self.window.property("backup").toVariant().get("plugged"))
        for _ in range(3):
            QMetaObject.invokeMethod(self.window, "copyBackup")
        self.wait_for(lambda: self.window.property("backupMessage"))
        self.assertFalse(self.window.property("backup").toVariant().get("copying"))
        self.assertTrue(self.item("backupCopy").property("enabledPill"))
        self.assertEqual(self.helper.commands.count(["helper", "backup-now", "ABCD-1234"]), 1)

    def test_backups_poll_only_progress_until_completion(self):
        state = dict(ok=True, drives=[], drive="ABCD-1234", label="Travel", copying=True, plugged=True)
        self.helper.replies["backup"] = json.dumps(state)
        self.helper.replies["backup-progress"] = json.dumps(dict(state, percent=35))
        select_settings_page(self.window, "backups")
        self.wait_for(lambda: self.window.property("backup").toVariant().get("copying"))
        self.assertFalse(self.item("backupStop").property("enabledPill"))
        self.helper.commands.clear()
        QMetaObject.invokeMethod(self.window, "backupProgress")
        self.wait_for(lambda: self.window.property("backup").toVariant().get("percent") == 35)
        self.assertNotIn(["helper", "backup"], self.helper.commands)
        self.helper.replies["backup-progress"] = '{"copying":false}'
        self.helper.replies["backup"] = json.dumps(dict(state, copying=False, last=1234))
        QMetaObject.invokeMethod(self.window, "backupProgress")
        self.wait_for(lambda: self.window.property("backup").toVariant().get("last") == 1234)
        self.assertTrue(self.item("backupStop").property("enabledPill"))
        self.assertEqual(self.helper.commands.count(["helper", "backup"]), 1)

    def test_backups_explain_why_connected_media_are_unavailable(self):
        self.helper.replies["backup"] = '{"ok":true,"drives":[],"issues":["setup"]}'
        select_settings_page(self.window, "backups")
        self.wait_for(lambda: self.window.property("backup").toVariant().get("ok"))
        hint = self.item("backupDriveHint")
        self.assertTrue(hint.isVisible())
        self.assertIn("Windows", hint.property("detail"))
        self.helper.replies["backup"] = json.dumps(
            dict(ok=True, drives=[dict(uuid="AAAA-AAAA", label="Backup", size=2**32)]))
        QMetaObject.invokeMethod(self.window, "loadBackup")
        self.wait_for(lambda: not self.window.property("backupLoading"))
        self.assertFalse(hint.isVisible())
        self.assertTrue(self.item("backupChoose-AAAA-AAAA").property("enabledPill"))

    def test_detail_reads_coalesce_until_the_previous_reply_finishes(self):
        select_settings_page(self.window, "about"); QTest.qWait(20)
        for method, command, response in (("loadAppsSound", "apps-sound", "[]"),
                                           ("loadBackup", "backup", "{}"),
                                           ("loadPhotoState", "paint-state", '{"state":"ready"}')):
            with self.subTest(command=command):
                self.helper.commands.clear(); self.helper.held_commands = {command}
                for _ in range(8): QMetaObject.invokeMethod(self.window, method)
                self.assertEqual(self.helper.commands, [["helper", command]])
                self.helper.complete(self.helper.pending_commands.pop(), response, 0, "")
                QTest.qWait(10)
                QMetaObject.invokeMethod(self.window, method)
                self.assertEqual(self.helper.commands, [["helper", command]] * 2)
                self.helper.complete(self.helper.pending_commands.pop(), response, 0, "")
                self.helper.held_commands.clear(); QTest.qWait(10)

    def test_detail_timers_pause_when_minimized_and_refresh_on_restore(self):
        self.helper.replies.update({"phones": "[]", "apps-sound": "[]",
            "backup": '{"copying":true,"drives":[]}', "paint-state": '{"state":"painting"}',
            "return-status": '{"items":[],"busy":false,"available":false}'})
        # A connecting audio service has a 240 ms grace period. Wait for
        # the initial read, with a deadline below the 3 s periodic fallback.
        def expect_refresh(command):
            self.wait_for(lambda: ["helper", command] in self.helper.commands)

        for page, command in (("sound", "microphones"), ("phone", "phones"),
                               ("windows", "return-status"), ("light", "paint-state"), ("backups", "backup")):
            with self.subTest(page=page):
                self.helper.commands.clear()
                select_settings_page(self.window, page)
                expect_refresh(command)
                self.window.setVisibility(QWindow.Minimized); QTest.qWait(20)
                self.helper.commands.clear()
                QTest.qWait(4200)  # Beyond the longest detail refresh interval.
                self.assertEqual(self.helper.commands, [])
                self.window.showNormal()
                expect_refresh(command)
        # A painting can continue in the background without polling its progress
        # from unrelated Settings pages.
        select_settings_page(self.window, "about"); QTest.qWait(50)
        self.helper.commands.clear(); QTest.qWait(1600)
        self.assertEqual(self.helper.commands, [])
