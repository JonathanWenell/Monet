"""A launcher screenshot cannot qualify Settings when another app has focus."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('vm_tour', ROOT / 'tools/vm-test.py')
vm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vm)


def activation(resource='monet-settings', **values):
    return 'kwin_wayland: js: MONET_VM_ACTIVE ' + json.dumps(dict(
        resource=resource, pid=42, minimized=False, width=900, height=700, **values))


def login_report(**changes):
    status = dict(timer='active', screenshot='active', presentation='monet-office.desktop',
                  automatic='on', personal='idle', conditionTime=0)
    return 'monet-vm-desktop-observer: MONET_VM_FIRST_LOGIN ' + json.dumps(status | changes)


class USBBoot(unittest.TestCase):
    def setUp(self):
        output = tempfile.TemporaryDirectory()
        self.addCleanup(output.cleanup)
        self.guest = Mock()
        self.guest.serial.return_value = ""
        self.stats = dict(rd_bytes=5448704, rd_operations=103, rd_total_time_ns=12556000000,
                          failed_rd_operations=0)
        self.guest.qmp.return_value = [{"return": [
            {"device": "hd", "stats": {}}, {"device": "usb", "stats": self.stats},
        ]}]
        self.guest.screen.return_value = vm.Image.new("RGB", (1920, 1080), "black")
        self.run = vm.Run(self.guest, output.name)

    def test_incomplete_grub_read_fails_even_when_disk_reports_no_errors(self):
        self.guest.serial.return_value = "!!!! X64 Exception Type - 06(#UD - Invalid Opcode) CPU Apic ID - 0 !!!!"
        with patch.object(vm.time, "sleep") as sleep:
            self.assertEqual(self.run.boot(), 2)
            sleep.assert_not_called()
        self.assertIn("5448704\t103\t12556\t0", (self.run.out / "usb-boot.tsv").read_text())
        self.assertTrue((self.run.out / "01-usb-boot-failed.png").is_file())
        self.assertEqual(self.guest.qmp.call_count, 1)

    def test_failed_or_unobservable_usb_is_never_a_pass(self):
        self.stats["failed_rd_operations"] = 1
        self.assertEqual(self.run.boot(), 2)
        self.guest.qmp.return_value = [{"return": [{"device": "hd"}]}]
        with self.assertRaisesRegex(RuntimeError, "USB disk statistics"):
            self.run.boot()

    def test_waits_for_confirmed_hello_and_never_clicks(self):
        hello = vm.Image.new("RGB", (1920, 1080), "#303030")
        hello.paste("#dadada", vm.SHEET)
        hello.paste("#ff5428", (135, 930, 169, 936))
        splash = self.guest.screen.return_value
        self.guest.screen.side_effect = [splash, hello, hello, hello]
        with patch.object(vm.time, "monotonic", side_effect=[0, .1, 8, 20]), \
                patch.object(vm.time, "sleep") as sleep:
            self.assertEqual(self.run.boot(), 0)
            self.assertEqual(sleep.call_args_list, [call(.25), call(.25), call(3)])
        self.assertTrue((self.run.out / "03-hello.png").is_file())
        self.guest.click.assert_not_called()
        self.guest.keys.assert_not_called()

    def test_plain_firmware_cannot_qualify_an_install(self):
        for flags in ([], ["--install"], ["--boot-only", "--install"]):
            with patch.object(vm, "VM") as guest, patch.object(vm.sys, "stderr"), self.assertRaises(SystemExit) as exc:
                vm.main(["stick.img", str(self.run.out), "--plain-uefi", *flags])
            self.assertEqual(exc.exception.code, 2)
            guest.assert_not_called()


class DesktopTour(unittest.TestCase):
    def test_account_flow_enters_the_same_password_twice_without_fixed_positions(self):
        guest = Mock()
        vm.fill_account(guest)
        self.assertEqual(guest.method_calls, [
            call.type('Test Player'), call.keys('ret'), call.type(vm.PASSWORD),
            call.keys('ret'), call.type(vm.PASSWORD),
        ])

    def test_stalled_account_page_cannot_pass_as_apps_or_drive_review(self):
        frame = vm.Image.new('RGB', (1920, 1080), '#dadada')
        # Account page marker in the 1920 x 1080 Setup guest.
        frame.paste('#ff5428', (173, 930, 207, 936))
        self.assertEqual([step for step in range(5) if vm.setup_step(frame, step)], [2])
        with tempfile.TemporaryDirectory() as folder:
            guest = Mock()
            guest.screen.return_value = frame
            run = vm.Run(guest, folder)
            run.setup_page('person', 2)
            with patch.object(run, 'wait', return_value=None), self.assertRaises(RuntimeError):
                run.setup_page('apps', 3)
            self.assertFalse(list(Path(folder).glob('*-apps.png')))
            guest.keys.assert_not_called()
            guest.click.assert_not_called()

    def test_fresh_user_timer_and_presentation_handler_are_required(self):
        for change in (dict(timer='inactive'), dict(screenshot='failed'), dict(presentation='monet-archive.desktop'),
                       dict(presentation=''), dict(automatic='unknown'), dict(personal='unavailable'),
                       dict(personal='skipped'), dict(personal='done'), dict(conditionTime=False)):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                vm.require_first_login(login_report(**change))
        for invalid in ('', 'MONET_VM_FIRST_LOGIN broken', 'MONET_VM_FIRST_LOGIN null',
                        login_report() + '\nMONET_VM_FIRST_LOGIN {}'):
            with self.assertRaises(RuntimeError):
                vm.require_first_login(invalid)
        for change in (dict(automatic='off'), dict(presentation='libreoffice-impress.desktop'),
                       dict(conditionTime=321, personal='skipped'), dict(conditionTime=456, personal='done')):
            self.assertTrue(vm.require_first_login(login_report(**change))['verified'])

    def test_login_observer_queries_the_signed_in_user_without_starting_an_update(self):
        spec = importlib.util.spec_from_file_location('desktop_observer', ROOT / 'tools/vm-desktop-observer.py')
        observer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(observer)
        run = Mock(side_effect=[Mock(stdout=value) for value in (
            'active\n', 'active\n', 'monet-office.desktop\n', '{"automatic":"off","personal":"idle"}', '0\n')])
        prefix = ['runuser', '-u', 'test', '--']
        report = observer.first_login(prefix, run)
        self.assertEqual(report, vm.require_first_login(login_report(automatic='off'))['status'])
        for call in run.call_args_list:
            self.assertEqual(call.args[0][:len(prefix)], prefix)
            self.assertTrue(call.kwargs['check'])
        self.assertEqual([call.args[0][len(prefix):] for call in run.call_args_list], [
            ['systemctl', '--user', 'is-active', 'monet-user-update.timer'],
            ['systemctl', '--user', 'show', 'app-org.kde.spectacle.service', '--property=ActiveState', '--value'],
            ['xdg-mime', 'query', 'default', 'application/vnd.openxmlformats-officedocument.presentationml.presentation'],
            ['/usr/libexec/monet-quick', 'update-history'],
            ['systemctl', '--user', 'show', 'monet-user-update.service', '--property=ConditionTimestampMonotonic', '--value'],
        ])

    def test_a_quiet_desktop_before_welcome_is_not_ready_for_commands(self):
        guest, run = Mock(), Mock()
        guest.serial.return_value = activation('plasmashell')
        with patch.object(vm.time, 'monotonic', side_effect=[0, 0, 241]), \
                patch.object(vm.time, 'sleep'), self.assertRaises(RuntimeError):
            vm.signed_in_tour(guest, run)
        guest.keys.assert_not_called()
        guest.type.assert_not_called()
        run.checked_shot.assert_not_called()

    def test_lock_requires_a_new_transition_and_rejects_later_read_failures(self):
        machine = Mock()
        previous = 'MONET_VM_LOCKED false\n'
        machine.serial.return_value = previous
        with self.assertRaises(RuntimeError): vm.require_lock(machine, False, len(previous), seconds=0)
        machine.serial.return_value = previous + 'MONET_VM_LOCKED true\n'
        vm.require_lock(machine, True, len(previous), seconds=0)
        machine.serial.return_value += 'MONET_VM_LOCKED unknown\n'
        with self.assertRaises(RuntimeError): vm.require_lock(machine, True, len(previous), seconds=0)
        mark = len(machine.serial.return_value)
        machine.serial.return_value += 'MONET_VM_LOCKED false\n'
        vm.require_lock(machine, False, mark, seconds=0)

    def test_guest_observer_treats_failed_or_malformed_lock_reads_as_unknown(self):
        import subprocess
        spec = importlib.util.spec_from_file_location('desktop_observer', ROOT / 'tools/vm-desktop-observer.py')
        observer = importlib.util.module_from_spec(spec); spec.loader.exec_module(observer)
        for output, code, expected in [('b true\n', 0, 'true'), ('b false\n', 0, 'false'),
                                        ('b true\n', 1, 'unknown'), ('', 0, 'unknown')]:
            invoke = Mock(return_value=subprocess.CompletedProcess([], code, output))
            self.assertEqual(observer.lock_state(['busctl', '--user', 'call'], invoke), expected)
            self.assertEqual(invoke.call_args.args[0][-1], 'GetActive')

    def test_incomplete_or_interrupted_tour_blocks_the_release(self):
        with tempfile.TemporaryDirectory() as folder:
            run = vm.Run(Mock(), folder)
            with patch.object(vm, 'tour', return_value=True):
                self.assertEqual(run.desktop_tour(), 10)  # unlock alone is insufficient
            run.tour_checks = {name: {'verified': True} for name in ('first-login', 'terminal', 'app-menu', 'files', 'settings', 'lock', 'unlock')}
            with patch.object(vm, 'tour', return_value=False):
                self.assertEqual(run.desktop_tour(), 10)
            with patch.object(vm, 'tour', side_effect=RuntimeError('Steam stole focus')):
                self.assertEqual(run.desktop_tour(), 10)
            with patch.object(vm, 'tour', return_value=True):
                self.assertEqual(run.desktop_tour(), 0)

    def test_only_latest_verified_app_identity_counts(self):
        self.assertEqual(vm.active_window(activation())['resource'], 'monet-settings')
        for later in ('{}', 'null', 'broken', '{"resource":"monet-settings"}'):
            self.assertEqual(vm.active_window(activation() + '\njs: MONET_VM_ACTIVE ' + later), {})
        self.assertEqual(vm.active_window(activation() + '\n' + activation('steam'))['resource'], 'steam')
        self.assertEqual(vm.active_window('screenshot 39-settings\nSteam: Monet Settings'), {})

    def test_wrong_window_receives_no_query_or_command(self):
        machine = Mock()
        machine.serial.return_value = activation('steam')
        with patch.object(vm.time, 'monotonic', side_effect=[0, 20]):
            with self.assertRaisesRegex(RuntimeError, 'observed steam'):
                vm.type_in(machine, vm.RUNNER_WINDOWS, 'monet-settings')
        machine.type.assert_not_called()
        machine.keys.assert_not_called()

    def test_focus_stolen_while_typing_never_reaches_enter(self):
        machine = Mock()
        machine.serial.side_effect = [activation('krunner'), activation('steam')]
        with self.assertRaisesRegex(RuntimeError, 'observed steam'):
            vm.type_in(machine, vm.RUNNER_WINDOWS, 'monet-settings')
        machine.type.assert_called_once_with('monet-settings')
        machine.keys.assert_not_called()

    def test_interrupted_launch_retries_but_stops_after_three_attempts(self):
        machine = Mock()
        with patch.object(vm, 'require_focus', side_effect=[RuntimeError('steam'), {'resource': 'krunner'}]):
            self.assertEqual(vm.open_shortcut(machine, 'meta_l-r', vm.RUNNER_WINDOWS)['resource'], 'krunner')
        self.assertEqual([call.args for call in machine.keys.call_args_list], [('meta_l-r',), ('esc',), ('meta_l-r',)])
        machine.reset_mock()
        with patch.object(vm, 'require_focus', side_effect=RuntimeError('steam')):
            with self.assertRaises(RuntimeError): vm.open_shortcut(machine, 'meta_l-r', vm.RUNNER_WINDOWS)
        self.assertEqual(len(machine.keys.call_args_list), 5)
        machine.type.assert_not_called()

    def test_screenshot_is_verified_on_both_sides_of_capture(self):
        with tempfile.TemporaryDirectory() as folder:
            machine = Mock()
            machine.serial.side_effect = [activation(), activation('steam')]
            run = vm.Run(machine, folder)
            with self.assertRaises(RuntimeError):
                run.checked_shot('settings', vm.SETTINGS_WINDOWS)
            self.assertEqual(run.tour_checks, {})
            run.tour_result(unlocked=True)
            result = json.loads((Path(folder) / 'desktop-tour.json').read_text())
            self.assertFalse(result['complete'])
            machine.serial.side_effect = None
            for name, resources in (('files', vm.FILES_WINDOWS), ('settings', vm.SETTINGS_WINDOWS),
                                    ('terminal', vm.TERMINAL_WINDOWS), ('app-menu', {'plasmashell'})):
                machine.serial.return_value = activation(sorted(resources)[0])
                run.checked_shot(name, resources)
            run.tour_checks.update(lock={'verified': True}, unlock={'verified': True})
            self.assertFalse(run.tour_result(unlocked=True))
            run.tour_checks['first-login'] = vm.require_first_login(login_report())
            run.tour_result(unlocked=True)
            self.assertTrue(json.loads((Path(folder) / 'desktop-tour.json').read_text())['complete'])
            run.tour_result(unlocked=True, error='Lock test interrupted')
            self.assertFalse(json.loads((Path(folder) / 'desktop-tour.json').read_text())['complete'])
