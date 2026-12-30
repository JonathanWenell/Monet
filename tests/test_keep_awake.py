"""Temporary inhibition preserves policy and releases owned cookies on every exit."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'linux/share/monet'))
from monet_runtime import awake_session
from monet_runtime.keep_awake import Controller, DesktopBackend, POWER, SCREEN, timer_session
from tests.test_look import quick_helper


class Backend:
    def __init__(self): self.held = 0; self.fail = False
    def acquire(self):
        if self.fail: raise RuntimeError('unavailable')
        self.held += 1
        return (self.held,)
    def release(self, cookies): self.held -= 1


class KeepAwake(unittest.TestCase):
    def test_explicit_activity_is_scoped_to_the_unlocked_display_owner(self):
        backend = DesktopBackend(None, None, None)
        cookies = [(POWER, ':1.23', 3), (SCREEN, ':1.24', 4)]
        for locked in (True, False, RuntimeError('unsupported')):
            with patch.object(backend, 'call', side_effect=[locked if isinstance(locked, Exception) else (locked,), ()]) as call:
                backend.manual_start(cookies)
                expected = ['GetActive'] if locked else ['GetActive', 'SimulateUserActivity']
                self.assertEqual([entry.args[1] for entry in call.call_args_list], expected)
                self.assertTrue(all(entry.args[0][0] == ':1.24' for entry in call.call_args_list))

    def test_confirm_display_and_repair_a_lost_battery_hold_without_changing_deadline(self):
        now = [100.]
        backend = Backend()
        backend.confirmation = Mock(return_value='waiting')
        c = Controller(backend, lambda: now[0])
        request = c.set_duration(1800)
        self.assertTrue(request['ok'])
        self.assertFalse(request['state']['active'])
        self.assertFalse(request['state']['display'])
        self.assertTrue(request['state']['pending'])
        now[0] += 5
        backend.confirmation.return_value = 'active'
        c.policy_changed()
        self.assertTrue(c.status()['display'])
        self.assertTrue(c.status()['active'])
        self.assertFalse(c.status()['pending'])
        first = c.cookies
        c.profile_changed()
        self.assertIs(c.cookies, first)
        backend.confirmation.return_value = 'waiting'
        c.profile_changed()
        self.assertIsNot(c.cookies, first)
        self.assertTrue(c.status()['pending'])
        self.assertEqual(backend.held, 1)
        backend.confirmation.return_value = 'active'
        c.policy_changed()
        self.assertEqual(c.end, 1900.)
        self.assertTrue(c.status()['display'])
        c.set_enabled(False)
        c.policy_changed()
        self.assertEqual(backend.held, 0)

    def test_respect_blocked_policy_and_bound_unconfirmed_retries(self):
        backend = Backend()
        backend.confirmation = Mock(return_value='waiting')
        c = Controller(backend)
        c.set_enabled(True)
        c.policy_changed(timeout=True)
        last = c.cookies
        c.policy_changed(timeout=True)
        self.assertFalse(c.status()['active'])
        self.assertTrue(c.status()['error'])
        c.policy_changed()
        self.assertIs(c.cookies, last)
        backend.confirmation.return_value = 'blocked'
        c.policy_changed()
        self.assertEqual(c.error, 'inhibition-blocked')
        c.profile_changed()
        self.assertIs(c.cookies, last)
        self.assertFalse(c.status()['active'])
        backend.confirmation.return_value = 'active'
        c.policy_changed()
        self.assertTrue(c.status()['active'])
        self.assertFalse(c.error)
        c.stop()

    def test_desktop_requires_our_combined_policy_not_an_unrelated_idle_hold(self):
        backend = DesktopBackend(None, None, None)
        ours = ('sleep:idle', 'Monet', 'Keep awake', 'block', 3)
        idle = ('idle', 'Monet', 'Keep awake', 'block', 3)
        other = ('sleep:idle', 'Player', 'Video', 'block', 3)
        cookies = [(None, ':1.23', 12)]
        for requested, active, expected in [([], [idle, other], 'waiting'),
                                            ([ours], [idle], 'blocked'), ([ours], [ours], 'active')]:
            props = dict(ActiveInhibitions=active, RequestedInhibitions=requested)
            with patch.object(backend, 'call', return_value=(props,)) as call:
                self.assertEqual(backend.confirmation(cookies, True), expected)
                self.assertEqual(call.call_args.args[0][0], ':1.23')
        with patch.object(backend, 'call', return_value=({},)):
            self.assertEqual(backend.confirmation(cookies, True), 'active')  # older desktop

    def test_manual_hold_survives_unplug_without_extending_a_timer_or_resuming_paused_rules(self):
        now = [100.]
        backend = Backend()
        c = Controller(backend, lambda: now[0])
        c.set_rules(['power'], True)
        c.set_duration(60)
        previous = c.cookies
        c.set_rules([], False)
        now[0] += 15
        c.profile_changed()
        self.assertTrue(c.status()['display'])
        self.assertEqual(c.status()['remaining'], 45)
        self.assertEqual(backend.held, 1)
        self.assertIs(c.cookies, previous)
        backend.fail = True
        c.backend_changed()
        self.assertTrue(c.status()['pending'])
        backend.fail = False
        c.profile_changed()
        self.assertEqual(c.status()['remaining'], 45)
        self.assertEqual(backend.held, 1)
        now[0] += 45
        c.profile_changed()
        self.assertEqual(backend.held, 0)
        c.set_rules(['power'], True)
        c.set_enabled(False)
        c.profile_changed()
        self.assertTrue(c.rules_paused)
        self.assertEqual(backend.held, 0)

    def test_explicit_off_releases_automatic_holds_until_the_condition_clears(self):
        backend = Backend(); c = Controller(backend)
        c.set_rules(['Music is playing'], True)
        self.assertTrue(c.status()['active'])
        self.assertTrue(c.set_enabled(False)['ok'])
        self.assertEqual(backend.held, 0)
        self.assertTrue(c.status()['rulesPaused'])
        self.assertFalse(c.status()['pending'])
        c.set_rules(['Music is playing'], True)
        c.backend_changed()
        self.assertEqual(backend.held, 0)
        c.set_rules([], False)
        c.set_rules(['Music is playing'], True)
        self.assertEqual(backend.held, 1)
        c.set_enabled(False)
        c.set_enabled(True)
        self.assertTrue(c.status()['indefinite'])
        self.assertFalse(c.status()['rulesPaused'])
        self.assertEqual(backend.held, 1)
        c.set_enabled(False)
        self.assertEqual(backend.held, 0)

    def test_toggle_failure_preserves_the_previous_hold_and_rule_state(self):
        backend = Backend(); c = Controller(backend)
        c.set_rules(['Music is playing'], True)
        c.remember = Mock(side_effect=OSError('storage unavailable'))
        result = c.set_enabled(False)
        self.assertFalse(result['ok'])
        self.assertTrue(result['state']['active'])
        self.assertFalse(result['state']['rulesPaused'])
        self.assertEqual(backend.held, 1)
        for value in (None, 0, 1, 'false'):
            self.assertFalse(c.set_enabled(value)['ok'])
        c.stop()

    def test_duration_replacement_expiry_and_indefinite_do_not_accumulate_cookies(self):
        now = [100.]
        backend = Backend(); c = Controller(backend, lambda: now[0])
        self.assertTrue(c.set_duration(1800)['ok'])
        self.assertEqual(c.status()['remaining'], 1800)
        now[0] += 30
        c.set_duration(3600)
        self.assertEqual(backend.held, 1)
        self.assertEqual(c.status()['remaining'], 3600)
        now[0] += 3601
        self.assertTrue(c.expired()); self.assertEqual(backend.held, 0)
        c.set_duration(-1); now[0] += 1e7
        self.assertFalse(c.expired()); self.assertTrue(c.status()['indefinite'])
        c.set_duration(0); self.assertEqual(backend.held, 0)

    def test_backend_restart_failure_and_retry_keep_the_original_deadline(self):
        now = [50.]; backend = Backend(); c = Controller(backend, lambda: now[0])
        c.set_duration(1800); end = c.end
        backend.fail = True; c.backend_changed()
        self.assertFalse(c.status()['active']); self.assertTrue(c.status()['pending'])
        self.assertEqual(backend.held, 0)
        now[0] += 80; backend.fail = False; c.backend_changed()
        self.assertTrue(c.status()['active']); self.assertEqual(c.end, end)
        self.assertEqual(c.status()['remaining'], 1720)
        c.stop(); self.assertEqual(backend.held, 0)

    def test_invalid_requests_preserve_an_existing_hold(self):
        backend = Backend(); c = Controller(backend)
        c.set_duration(-1)
        for value in (None, True, '30', -5, 86401):
            self.assertFalse(c.set_duration(value)['ok'])
            self.assertTrue(c.status()['active'])
            self.assertEqual(backend.held, 1)
        c.stop()

    def test_stale_timer_cannot_block_startup_or_restore_a_linked_record(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, XDG_RUNTIME_DIR=folder):
            timer = awake_session.timer_path()
            timer.parent.mkdir()
            linked = timer.with_name("other.json")
            linked.write_text(json.dumps(dict(session=["login"], duration=-1, end=0)))
            for kind in ("link", "fifo"):
                with self.subTest(kind=kind):
                    timer.unlink(missing_ok=True)
                    if kind == "link":
                        timer.symlink_to(linked)
                    else:
                        os.mkfifo(timer)
                    # The service reads this record while holding the startup
                    # lock. Bound the test in case opening a pipe blocks.
                    result = subprocess.run([sys.executable, "-B", "-c", """
from monet_runtime import awake_session
with awake_session.startup_lock():
    print(awake_session.saved_timer(["login"], 100))
"""], cwd=ROOT / "linux/share/monet", capture_output=True, text=True, timeout=3, check=True)
                    self.assertEqual(result.stdout.strip(), "None")
                    self.assertFalse(timer.exists())
                    self.assertTrue(linked.is_file())

    def test_record_is_private_atomic_and_bound_to_the_login_and_deadline(self):
        scope = ['test-bus', 'first-login']
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, XDG_RUNTIME_DIR=folder):
            path = awake_session.timer_path()
            awake_session.save_timer(scope, 60, 150.)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(awake_session.saved_timer(scope, 109.9), (60, 150.))
            with patch('os.replace', side_effect=OSError('no space')), self.assertRaises(OSError):
                awake_session.save_timer(scope, -1, 0.)
            self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(awake_session.saved_timer(scope, 110.), (60, 150.))
            self.assertIsNone(awake_session.saved_timer(scope, 150.))
            self.assertFalse(path.exists())
            for contents in ('{', '[]', 'x' * 3000,
                             json.dumps(dict(session=scope, duration=True, end=130)),
                             json.dumps(dict(session=scope, duration=-1, end=5.)),
                             json.dumps(dict(session=scope, duration=86401, end=200)),
                             json.dumps(dict(session=scope, duration=5, end=1000))):
                path.write_text(contents)
                self.assertIsNone(awake_session.saved_timer(scope, 120.))
                self.assertFalse(path.exists())
            for other in (['new-bus', 'first-login'], ['test-bus', 'second-login']):
                awake_session.save_timer(scope, -1, 0.)
                self.assertIsNone(awake_session.saved_timer(other, 100.))
                self.assertFalse(path.exists())

    def test_an_unidentified_desktop_cannot_reuse_a_previous_workers_hold(self):
        backend = Mock()
        backend.connection.get_guid.return_value = 'shared-bus'
        backend.connection.get_unique_name.side_effect = [':1.1', ':1.2']
        backend.owner.side_effect = RuntimeError('no compositor')
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, XDG_RUNTIME_DIR=folder,
                                                                  XDG_SESSION_ID='', RUNTIME_DIRECTORY=''):
            self.assertNotEqual(timer_session(backend), timer_session(backend))
            with patch.dict(os.environ, XDG_SESSION_ID='9'):
                self.assertEqual(timer_session(backend), ['shared-bus', 'login:9'])
            with patch.dict(os.environ, RUNTIME_DIRECTORY=str(awake_session.timer_path().parent)):
                self.assertEqual(timer_session(backend), ['shared-bus', 'managed'])

    def test_write_failure_preserves_the_last_choice_and_expiry_still_releases(self):
        now = [40.]
        backend = Backend()
        c = Controller(backend, lambda: now[0])
        c.set_duration(2)
        def fail(*_):
            raise OSError('storage unavailable')
        c.remember = fail
        self.assertFalse(c.set_duration(-1)['ok'])
        self.assertEqual(c.end, 42.)
        now[0] = 43.
        self.assertTrue(c.expired())
        self.assertEqual(backend.held, 0)

    def test_partial_acquire_rolls_back_against_the_exact_unique_owner(self):
        backend = DesktopBackend(None, None, None)
        with patch.object(backend, 'owner', return_value=':1.44'), \
             patch.object(backend, 'call', side_effect=[(7,), RuntimeError('screen failed'), ()]) as call:
            with self.assertRaises(RuntimeError): backend.acquire()
        self.assertEqual(call.call_args_list[-1].args[0][0], ':1.44')
        self.assertEqual(call.call_args_list[-1].args[1:], ('ReleaseInhibition', '(u)', (7,)))

    def test_malformed_timing_is_not_reported_as_an_active_hold(self):
        q = quick_helper()
        state = dict(active=True, duration=1800, remaining=1799, end=9000, indefinite=False, pending=False)
        for key, value in [('remaining', float('nan')), ('end', float('inf')),
                           ('duration', True), ('pending', None), ('indefinite', 0)]:
            broken = dict(state, **{key:value})
            result = q.awake_reply([json.dumps(broken)])
            self.assertFalse(result['ok']); self.assertFalse(result['state']['active'])

    def test_invalid_runtime_marker_never_blocks_or_queries_an_owner(self):
        q = quick_helper()
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, XDG_RUNTIME_DIR=folder), \
                patch.object(q, 'busjson') as bus:
            marker = q.awake_marker()
            marker.parent.mkdir()
            os.mkfifo(marker)
            # Keep the test bounded even if a future read drops O_NONBLOCK.
            result = subprocess.run([sys.executable, "-B", str(ROOT / "linux/libexec/monet-quick"),
                                     "keep-awake-status"], capture_output=True, timeout=5, check=True)
            self.assertEqual(json.loads(result.stdout)["error"], "unavailable")
            marker.unlink()
            marker.write_text('{"owner":":1.42"}' + " " * 2048)
            self.assertEqual(q.keep_awake_status()["error"], "unavailable")
            bus.assert_not_called()

    def test_off_reports_a_stale_lock_instead_of_waiting_for_a_pipe(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, XDG_RUNTIME_DIR=folder):
            lock = awake_session.marker_path().with_suffix(".lock")
            lock.parent.mkdir()
            os.mkfifo(lock)
            result = subprocess.run([sys.executable, "-B", str(ROOT / "linux/libexec/monet-quick"),
                                     "keep-awake", "off"], capture_output=True, timeout=3)
            self.assertEqual(json.loads(result.stdout)["error"], "timer-storage")

    def test_inactive_reads_do_not_start_a_process_or_activate_the_service(self):
        q = quick_helper()
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, XDG_RUNTIME_DIR=folder), \
             patch.object(q, 'busjson') as bus, patch.object(q, 'kwrite') as write:
            self.assertFalse(q.keep_awake_status()['active'])
            bus.assert_not_called(); write.assert_not_called()
            marker = q.awake_marker(); marker.parent.mkdir()
            marker.write_text('{"owner":":1.42"}')
            bus.return_value = None
            self.assertEqual(q.keep_awake_status()['error'], 'interrupted')
            awake_session.save_timer(['test-bus', 'login'], -1, 0.)
            self.assertFalse(q.set_keep_awake('off')['ok'])
            self.assertTrue(awake_session.timer_path().exists())
            bus.return_value = [False]
            self.assertTrue(q.set_keep_awake('off')['ok']); self.assertFalse(marker.exists())
            self.assertFalse(awake_session.timer_path().exists())
            write.assert_not_called()


@unittest.skipUnless(sys.platform == 'linux' and importlib.util.find_spec('gi') and importlib.util.find_spec('PySide6'), 'requires Linux GLib D-Bus and Qt')
class NativeKeepAwake(unittest.TestCase):
    def test_native_owned_inhibitions_expiry_backend_restart_and_crash(self):
        from tools.test import private_session
        with private_session() as env:
            env.update(MONET_KEEP_AWAKE_PRIVATE_BUS='1', XDG_SESSION_ID='test-keep-awake')
            result = subprocess.run([sys.executable, str(ROOT/'tests/fixtures/keep-awake-native.py'), 'exercise'],
                                    env=env, capture_output=True, text=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
