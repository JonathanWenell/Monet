"""Personal app updates obey the shared choice and report real service outcomes."""
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.test_look import quick_helper

ROOT = Path(__file__).resolve().parents[1]


class PersonalUpdates(unittest.TestCase):
    def setUp(self):
        self.q = quick_helper()

    def test_only_enabled_updates_on_a_known_unmetered_connection_are_allowed(self):
        for choice in ('on', 'off', 'unknown', 'unavailable'):
            for network in ('u 0', 'u 1', 'u 2', 'u 3', 'u 4', 'bad', None):
                with self.subTest(choice=choice, network=network), \
                        patch.object(self.q, 'automatic_updates', return_value=choice), \
                        patch.object(self.q, 'run', return_value=network) as run:
                    self.assertEqual(self.q.user_update_ready(), choice == 'on' and network in ('u 2', 'u 4'))
                    if choice != 'on': run.assert_not_called()

    def test_an_unreadable_master_preference_cannot_enable_personal_updates(self):
        with patch.object(self.q.Path, 'stat', side_effect=PermissionError('private state')), \
                patch.object(self.q, 'run') as run:
            self.assertFalse(self.q.user_update_ready())
            run.assert_not_called()

    def status(self, **values):
        properties = dict(LoadState='loaded', ActiveState='inactive', SubState='dead',
                          Result='success', ConditionResult='yes', ExecMainExitTimestampMonotonic='0')
        properties.update(values)
        with patch.object(self.q, 'run', return_value='\n'.join(f'{k}={v}' for k, v in properties.items())) as read:
            result = self.q.user_update_status()
        command = read.call_args.args
        self.assertEqual(command[:4], ('systemctl', '--user', 'show', 'monet-user-update.service'))
        self.assertIn('ConditionTimestampMonotonic', command[4].split(','))
        return result

    def test_first_sign_in_is_idle_until_the_manager_evaluates_conditions(self):
        self.assertEqual(self.status(ConditionResult='no', ConditionTimestampMonotonic='0'), 'idle')
        self.assertEqual(self.status(ConditionResult='no', ConditionTimestampMonotonic='115088794'), 'skipped')
        self.assertEqual(self.status(ConditionResult='no', ConditionTimestampMonotonic='0',
                                     Result='exec-condition'), 'skipped')
        self.assertEqual(self.status(ConditionResult='no', ConditionTimestampMonotonic='0',
                                     ActiveState='failed', Result='start-limit-hit'), 'failed')

    def test_never_run_skipped_and_failed_attempts_do_not_look_successful(self):
        self.assertEqual(self.status(), 'idle')
        self.assertEqual(self.status(ExecMainExitTimestampMonotonic='100'), 'done')
        for change in (dict(Result='exec-condition'), dict(ConditionResult='no')):
            self.assertEqual(self.status(ExecMainExitTimestampMonotonic='100', **change), 'skipped')
        self.assertEqual(self.status(ActiveState='failed', Result='exit-code'), 'failed')
        self.assertEqual(self.status(ExecMainExitTimestampMonotonic='invalid'), 'idle')
        self.assertEqual(self.status(LoadState='not-found'), 'unavailable')
        with patch.object(self.q, 'run', return_value=None):
            self.assertEqual(self.q.user_update_status(), 'unavailable')

    def test_running_and_waiting_for_retry_are_distinct(self):
        self.assertEqual(self.status(ActiveState='activating', SubState='start'), 'running')
        self.assertEqual(self.status(ActiveState='activating', SubState='auto-restart', Result='exit-code'), 'retry')
        self.assertEqual(self.status(ActiveState='activating', SubState='auto-restart-queued'), 'retry')

    def test_the_shipped_timer_covers_personal_apps_and_rechecks_policy_before_retries(self):
        unit = (ROOT / 'linux/systemd/user/monet-user-update.service').read_text()
        timer = (ROOT / 'linux/systemd/user/monet-user-update.timer').read_text()
        install = (ROOT / 'linux/install.sh').read_text()
        self.assertIn('ConditionUser=!@system', unit)
        self.assertIn('ExecCondition=@LIBEXECDIR@/monet-quick user-update-ready', unit)
        self.assertIn('ExecCondition=@LIBEXECDIR@/monet-on-power', unit)
        self.assertIn('ExecStart=@BINDIR@/monet update --user-apps', unit)
        for expected in ('Restart=on-failure', 'RestartSec=30min', 'StartLimitBurst=3'):
            self.assertIn(expected, unit)
        self.assertIn('Persistent=true', timer)
        self.assertIn('OnStartupSec=20min', timer)
        self.assertEqual(install.count('monet-rest.timer monet-user-update.timer'), 2)


if __name__ == '__main__':
    unittest.main()
