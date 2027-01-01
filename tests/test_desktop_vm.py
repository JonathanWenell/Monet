"""Offline checks for the disposable, Secure Boot desktop benchmark."""
import hashlib
import io
import json
from contextlib import chdir
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

TOOL = Path(__file__).resolve().parents[1] / 'tools' / 'desktop-vm'
with patch.object(sys, 'path', [str(TOOL), *sys.path]), patch.dict(sys.modules):
    import build
    import run as desktop
    import wake_report


class GuestDisk(unittest.TestCase):
    def test_only_graphical_login_owns_input(self):
        # A serial getty hangs up the observer's tty on startup.
        with tempfile.TemporaryDirectory() as temp, chdir(temp), patch.object(build, 'run'):
            build.esp()
            grub = Path('grub.cfg').read_text()
        self.assertIn('lockdown=integrity', grub)
        self.assertIn('enforcing=1', grub)
        self.assertIn('systemd.getty_auto=no', grub)
        self.assertNotIn('autologin', grub)

    def test_digest_checked_before_unpack(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / 'manifest.json').write_text('{"layers":[]}')
            with self.assertRaisesRegex(ValueError, 'manifest'):
                build.load(path, None, temp)

    def test_lower_entries_are_hidden(self):
        old = {}
        build.merge(old, [tarfile.TarInfo(key) for key in ('a', 'b', 'c/old', 'c/stay')], None)
        names = ('a', '.wh.a', '.wh.b', 'c/new', 'c/.wh..wh..opq')
        build.merge(old, [tarfile.TarInfo(key) for key in names], None)
        self.assertEqual(set(old), {'a', 'c/new'})

    def test_reject_escape_and_special_device(self):
        for name in ('/host', 'a/../host', 'dev/sda'):
            info = tarfile.TarInfo(name)
            if name == 'dev/sda':
                info.type = tarfile.BLKTYPE
            with self.assertRaises(ValueError):
                build.merge({}, [info], None)

    def test_links_and_contents_survive_flattening(self):
        files = {}
        regular = tarfile.TarInfo('boot')
        regular.size = 4
        link = tarfile.TarInfo('efi')
        link.type, link.linkname = tarfile.LNKTYPE, 'boot'
        build.merge(files, [link, regular], io.BytesIO(b'abcd'))
        self.assertEqual(build.resolve(files, files['efi']).read(), b'abcd')
        sink = io.BytesIO()
        build.populate(files, sink)
        sink.seek(0)
        with tarfile.open(fileobj=sink) as result:
            self.assertEqual(result.getnames(), ['boot', 'efi'])
            self.assertEqual(result.extractfile('efi').read(), b'abcd')

    def test_local_startup_files_have_recorded_hashes_and_preserve_modes(self):
        targets = {
            'usr/libexec/monet-login-brightness': ('libexec/monet-login-brightness', 0o755),
            'usr/share/plasma/shells/org.kde.plasma.desktop/contents/lockscreen/MonetLockScreen.qml':
                ('share/monet/lockscreen/MonetLockScreen.qml', 0o644),
        }
        targets.update({
            'usr/lib/systemd/system/monet-login-brightness.service':
                ('systemd/monet-login-brightness.service', 0o644),
            'usr/lib/tmpfiles.d/monet-greeter-power.conf': ('tmpfiles/monet-greeter-power.conf', 0o644),
            'usr/share/monet/greeter/powerdevilrc': ('share/monet/greeter/powerdevilrc', 0o644),
            'usr/share/monet/monet_runtime/panel_wake.py': ('share/monet/monet_runtime/panel_wake.py', 0o644),
            'usr/share/monet/monet_runtime/bluetooth_sleep.py': ('share/monet/monet_runtime/bluetooth_sleep.py', 0o644),
        })
        files = {}
        for dest, (_, mode) in targets.items():
            info = tarfile.TarInfo(dest)
            info.mode = mode
            files[dest] = build.Entry(info, io.BytesIO())
        hashes = build.stage_startup(files)
        self.assertEqual(set(files), set(targets))
        for dest, (relative, mode) in targets.items():
            source = (TOOL.parents[1] / 'linux' / relative).read_bytes()
            source = source.replace(b'@LIBEXECDIR@', b'/usr/libexec')
            self.assertEqual(files[dest].read(), source)
            self.assertEqual(files[dest].info.mode, mode)
            self.assertEqual(hashes[dest], hashlib.sha256(source).hexdigest())
        first = next(iter(files.values()))
        first.info.type = tarfile.SYMTYPE
        with self.assertRaises(ValueError):
            build.stage_startup(files)

    def test_unprivileged_account_no_login_bypass(self):
        files = {}
        for name in ('etc/group', 'etc/gshadow', 'etc/passwd', 'etc/shadow'):
            info = tarfile.TarInfo(name)
            info.size = 5
            files[name] = build.Entry(info, io.BytesIO(b'root\n'))
        build.provision(files, 'only-for-test')
        self.assertNotIn(b'only-for-test', files['etc/shadow'].read())
        self.assertIn(b'lab:$6$', files['etc/shadow'].read())
        self.assertNotIn(b'wheel', files['etc/group'].read())
        self.assertFalse(any('sudoers' in name or 'autologin' in name for name in files))
        self.assertFalse(any('zz-monet-lab' in name for name in files))
        self.assertEqual(files['var/home/lab'].info.mode, 0o700)


class WakeReport(unittest.TestCase):
    def test_guest_clock_is_measured_only_between_matching_kernel_markers(self):
        # A trace excerpt from the last six-cycle TCG run.
        lines = [
            '[ 1882.454571] PM: suspend entry (deep)',
            '[ 1882.789734] ACPI: PM: Low-level resume complete',
            '[ 1883.195278] PM: resume devices took 0.097 seconds',
            '[ 1883.250052] Restarting tasks: Starting',
            '[ 1883.377006] Restarting tasks: Done',
            '[ 1883.377225] efivarfs: resyncing variable state',
            '[ 1885.576629] efivarfs: finished resyncing variable state',
            '[ 1885.599665] PM: suspend exit',
        ]
        cycle, = wake_report.summarize(wake_report.serial_events(lines))
        self.assertTrue(cycle['exit_seen'])
        self.assertEqual(cycle['devices_ms'], 97)
        self.assertEqual(cycle['kernel_after_low_level_ms'], 2809.931)
        self.assertEqual(cycle['kernel_after_devices_ms'], 2404.387)
        self.assertEqual(cycle['task_restart_ms'], 126.954)
        self.assertEqual(cycle['efi_resync_ms'], 2199.404)
        self.assertIsNone(cycle['service_after_kernel_ms'])
        self.assertNotIn('wake_to_input_seconds', cycle)

    def test_incomplete_and_out_of_order_records_never_inherit_an_earlier_wake(self):
        lines = [
            '[ 1.0] PM: suspend exit',
            '[ 2.0] PM: suspend entry (deep)',
            '[ 2.1] ACPI: PM: Low-level resume complete',
            '[ 2.2] efivarfs: resyncing variable state',
            '[ 3.0] PM: suspend entry (s2idle)',
            '[ 3.1] efivarfs: finished resyncing variable state',
            '[ 3.3] PM: resume devices took 0.012 seconds',
            '[ 3.2] PM: suspend exit',
            '[ 3.4] PM: resume devices took 0.900 seconds',
        ]
        partial, later = wake_report.summarize(wake_report.serial_events(lines))
        self.assertFalse(partial['exit_seen'])
        self.assertEqual(later['mode'], 's2idle')
        self.assertEqual(later['devices_ms'], 12)
        for field in ('kernel_after_low_level_ms', 'kernel_after_devices_ms', 'efi_resync_ms'):
            self.assertIsNone(later[field])

    def test_current_boot_uses_kernel_source_time_and_only_successful_suspend_job(self):
        def kernel(stamp, message):
            return dict(_TRANSPORT='kernel', MESSAGE=message, _SOURCE_MONOTONIC_TIMESTAMP=stamp,
                        __MONOTONIC_TIMESTAMP='57000000')
        done = dict(_PID='1', UNIT='systemd-suspend.service', JOB_TYPE='start', JOB_RESULT='done',
                    __MONOTONIC_TIMESTAMP='5600000')
        entries = [
            kernel('1000000', 'PM: suspend entry (deep)'),
            kernel('2000000', 'ACPI: PM: Low-level resume complete'),
            kernel('2100000', 'usb 1-3: PM: usb_dev_resume returned 0 after 5070 usecs'),
            kernel('2200000', 'amdgpu 0000:03:00.0: PM: pci_pm_resume+0x3/0x90 returned 0 after 70000 usecs'),
            kernel('2500000', 'PM: suspend exit'),
            dict(done, JOB_RESULT='failed', __MONOTONIC_TIMESTAMP='2600000'),
            dict(done, UNIT='other.service', __MONOTONIC_TIMESTAMP='2700000'),
            done,
        ]
        with patch.object(wake_report.subprocess, 'run') as command:
            command.return_value.stdout = '\n'.join(map(json.dumps, entries))
            cycle, = wake_report.read_journal()
        self.assertIn('--boot', command.call_args.args[0])
        self.assertEqual(cycle['kernel_after_low_level_ms'], 500)
        self.assertEqual(cycle['service_after_kernel_ms'], 3100)
        self.assertEqual(cycle['slowest_reported_callback'], dict(family='graphics', ms=70))
        self.assertNotIn('0000:03', json.dumps(cycle))

    def test_missing_source_time_never_uses_journal_receipt_time_or_reports_raw_text(self):
        messages = ['PM: suspend entry (s2idle)', 'private-name: PM: net_resume returned 0 after 321 usecs',
                    'PM: resume devices took 0.314 seconds', 'PM: suspend exit']
        entries = [json.dumps(dict(_TRANSPORT='kernel', MESSAGE=msg, __MONOTONIC_TIMESTAMP=str(i)))
                   for i, msg in enumerate(messages)]
        cycle, = wake_report.summarize(wake_report.journal_events(entries))
        self.assertEqual(cycle['devices_ms'], 314)
        self.assertIsNone(cycle['kernel_after_devices_ms'])
        self.assertEqual(cycle['slowest_reported_callback']['family'], 'other')
        self.assertNotIn('private-name', json.dumps(cycle))


class DesktopRun(unittest.TestCase):
    def test_check_10s_runs_strictly_and_keeps_measurements_on_a_miss(self):
        def first(accel, password, output, result, *, automatic):
            self.assertTrue(automatic)
            Path('serial.log').write_text('[ 1.0] PM: suspend entry (deep)\n[ 2.0] PM: suspend exit\n')
            result.update(suspended=True, wake_lock_confirmed_seconds=2,
                          wake_prompt_verified_seconds=3, wake_to_input_seconds=10.2,
                          wake_reveal_presses=0, wake_input_attempts=1,
                          wake_mask_count=1, wake_probe_cleared=True)

        def repeat(output, accel, sample, *, automatic):
            first(accel, None, output, sample, automatic=automatic)
            sample['wake_to_input_seconds'] = 4

        def unlock(accel, password, output, result):
            result['same_session_unlocked'] = True

        with tempfile.TemporaryDirectory() as temp, chdir(temp):
            Path('firmware').touch()
            argv = ['run.py', 'run', '--code', 'firmware', '--vars', 'firmware', '--tcg', '--check-10s']
            with patch.object(sys, 'argv', argv), patch.object(sys, 'stdout', io.StringIO()), \
                    patch.object(desktop.os, 'geteuid', return_value=1000), patch.object(desktop.os, 'umask'), \
                    patch.object(desktop, 'build', return_value={}), patch.object(desktop, 'machine'), \
                    patch.object(desktop, 'measure', first), patch.object(desktop, 'repeat_wake', repeat), \
                    patch.object(desktop, 'verify_unlock', unlock):
                with self.assertRaisesRegex(SystemExit, 'missed'):
                    desktop.main()
                argv[1] = 'ten'
                argv.extend(['--repeat-wakes', '9'])
                with self.assertRaisesRegex(SystemExit, 'missed'):
                    desktop.main()
                ten = json.loads(Path('ten/result.json').read_text())
                self.assertEqual(len(ten['repeat_wakes']), 9)
                self.assertFalse(ten['wake_target_met'])
            result = json.loads(Path('run/result.json').read_text())
        self.assertEqual(len(result['repeat_wakes']), 5)
        self.assertTrue(result['guest_kernel_wakes'][0]['exit_seen'])
        self.assertTrue(result['complete'] and result['same_session_unlocked'])
        self.assertFalse(result['wake_target_met'])

    def test_ten_second_check_includes_first_wake_every_repeat_and_unlock(self):
        cycle = dict(suspended=True, wake_lock_confirmed_seconds=1.5,
                     wake_prompt_verified_seconds=3.0, wake_to_input_seconds=9.999,
                     wake_reveal_presses=0, wake_input_attempts=1,
                     wake_mask_count=1, wake_probe_cleared=True)
        clean = dict(cycle, repeat_wakes=[cycle, cycle], complete=True, same_session_unlocked=True)
        self.assertTrue(desktop.wake_target_met(clean, 2))
        self.assertFalse(desktop.wake_target_met(clean, 3))
        self.assertFalse(desktop.wake_target_met({}, 2))
        for field in ('complete', 'same_session_unlocked'):
            self.assertFalse(desktop.wake_target_met({**clean, field: False}, 2))
        for change in (dict(wake_to_input_seconds=10), dict(wake_to_input_seconds=1),
                       dict(wake_reveal_presses=1), dict(wake_input_attempts=2),
                       dict(wake_mask_count=2), dict(wake_probe_cleared=False),
                       dict(wake_input_timed_out=True)):
            with self.subTest(change=change):
                self.assertFalse(desktop.wake_target_met({**clean, **change}, 2))
                bad = dict(clean, repeat_wakes=[{**cycle, **change}, cycle])
                self.assertFalse(desktop.wake_target_met(bad, 2))

    def test_key_edges_are_paired_without_a_virtual_hold_timer(self):
        with patch.object(desktop, 'qmp') as qmp:
            desktop.key('meta_l', 'l')
            desktop.key('a')
            desktop.key('a')
        self.assertEqual(len(qmp.call_args_list), 3)
        for call, names in zip(qmp.call_args_list, [('meta_l', 'l'), ('a',), ('a',)]):
            events = [{'type': 'key', 'data': {'down': True, 'key': {'type': 'qcode', 'data': k}}}
                      for k in names]
            events += [{'type': 'key', 'data': {'down': False, 'key': {'type': 'qcode', 'data': k}}}
                       for k in reversed(names)]
            self.assertEqual(call, unittest.mock.call('input-send-event', events=events))

    def test_no_network_and_encrypted_overlay(self):
        args = desktop.command('/firmware', 'kvm', 42)
        self.assertEqual(args[args.index('-nic')+1], 'none')
        self.assertIn('secret,id=sec0,file=/proc/self/fd/42', args)
        self.assertIn('q35,accel=kvm,smm=on', args)
        self.assertTrue(any('encrypt.key-secret=' in arg for arg in args))
        self.assertFalse(any('/dev/' in arg or 'base.raw' in arg for arg in args))

    def test_gate_requires_independent_evidence(self):
        lines = ['Secure boot enabled', 'Kernel is locked down', 'MONET verified', 'MONET greeter']
        self.assertTrue(desktop.ready('\n'.join(lines)))
        for remove in lines:
            self.assertFalse(desktop.ready('\n'.join(x for x in lines if x != remove)))
        with self.assertRaises(RuntimeError):
            desktop.ready('\n'.join(lines + ['Key was rejected by service']))

    def test_shell_activation_and_blank_frames_are_not_desktop_readiness(self):
        frames = TOOL.parents[1] / 'docs' / 'benchmarks' / 'desktop-vm'
        with Image.open(frames / 'desktop.png') as desktop_frame, \
                Image.open(frames / 'login.png') as login:
            self.assertTrue(desktop.desktop_visible(desktop_frame))
            dock_only = desktop_frame.copy()
            dock_only.paste('black', (0, 0, 1280, 700))
            self.assertFalse(desktop.desktop_visible(dock_only))
            self.assertFalse(desktop.desktop_visible(login))
            self.assertFalse(desktop.desktop_visible(Image.new('RGB', (1280, 800))))

    def test_idle_clock_is_distinct_from_the_desktop_and_open_prompt(self):
        frames = TOOL.parents[1] / 'docs/benchmarks/desktop-vm'
        clocks = ('idle-lock', 'idle-lock-2002')
        for name in (*clocks, 'desktop', 'login', 'lock-input', 'unlocked',
                     'candidate-locked', 'candidate-unlocked'):
            with self.subTest(frame=name), Image.open(frames / (name + '.png')) as frame:
                self.assertEqual(desktop.idle_lock(frame), name in clocks)
        for color in ('black', 'white', '#13202e'):
            self.assertFalse(desktop.idle_lock(Image.new('RGB', (1280, 800), color)))

    def test_midday_placard_requires_all_three_text_rows(self):
        frame = Image.new('RGB', (1280, 800), '#e4dab8')
        for region in [(55, 440, 95, 445), (55, 480, 160, 484)]:
            frame.paste('#13202e', region)
            self.assertFalse(desktop.idle_lock(frame))
        frame.paste('#13202e', (60, 545, 290, 570))
        self.assertTrue(desktop.idle_lock(frame))

    def test_idle_lock_before_first_desktop_does_not_deadlock_or_fake_readiness(self):
        result = {}
        with patch.object(desktop, 'serial', return_value='MONET suspending\n'), \
                patch.object(desktop, 'shot') as shot, patch.object(desktop, 'key') as keys:
            desktop.wait_for_desktop_or_sleep(0, TOOL, result, 'tcg')
        self.assertIsNone(result['authentication_to_visible_desktop_seconds'])
        keys.assert_not_called()
        shot.assert_not_called()

    def test_visible_desktop_is_saved_before_requesting_the_lock(self):
        result = {}
        frame = unittest.mock.Mock()
        with patch.object(desktop, 'serial', side_effect=['', 'MONET suspending\n']), \
                patch.object(desktop, 'frame_when', return_value=frame), \
                patch.object(desktop, 'key') as keys:
            desktop.wait_for_desktop_or_sleep(0, TOOL, result, 'tcg')
        self.assertIsNotNone(result['authentication_to_visible_desktop_seconds'])
        frame.save.assert_called_once_with(TOOL / 'desktop.png')
        keys.assert_called_once_with('meta_l', 'l')

    def test_wait_for_real_login_controls_before_typing(self):
        fixtures = TOOL.parents[1] / 'tests' / 'fixtures'
        with Image.open(fixtures / 'boot-login-clock.png') as clock, \
                Image.open(fixtures / 'boot-login-controls.png') as controls, \
                patch.object(desktop, 'shot', side_effect=[clock, controls]), \
                patch.object(desktop, 'key') as key:
            self.assertFalse(desktop.empty_login(clock))
            self.assertFalse(desktop.empty_login(controls))
            controls.paste('#322f2b', (815, 449, 830, 464))
            self.assertTrue(desktop.empty_login(controls))
            self.assertIs(desktop.reveal_field(desktop.empty_login, 'focus', 2), controls)
            key.assert_called_once_with('shift_r')

    def test_resume_distinguishes_automatic_focus_from_shift_fallback(self):
        result = {}
        frame = object()
        for sequence in ([frame], [None, frame]):
            with patch.object(desktop, 'frame_when', side_effect=sequence), \
                    patch.object(desktop, 'key') as keys, patch.object(desktop.time, 'sleep'):
                self.assertIs(desktop.reveal_field(bool, 'focus', 2, result=result), frame)
                self.assertEqual(result['wake_reveal_presses'], len(sequence) - 1)
                self.assertEqual(keys.call_count, len(sequence) - 1)

    def test_visible_lock_input(self):
        frames = TOOL.parents[1] / 'docs' / 'benchmarks' / 'desktop-vm'
        with Image.open(frames / 'lock-input.png') as response:
            self.assertTrue(desktop.lock_bullet(response))
            self.assertEqual(desktop.lock_mask_count(response), 1)
        with Image.open(frames / 'candidate-locked.png') as response:
            self.assertEqual(desktop.lock_mask_count(response), 1)
            x, top, _, bottom = desktop.lock_field(response)
            y = (top + bottom) // 2
            dot = response.crop((x+6, y-6, x+19, y+7))
            for i in range(1, 15):
                response.paste(dot, (x + 6 + round(15.5*i), y-6))
                self.assertEqual(desktop.lock_mask_count(response), i+1)
        with Image.open(TOOL.parents[1] / 'tests/fixtures/monet-lock-empty.png') as empty:
            self.assertIsNotNone(desktop.lock_field(empty))
            self.assertFalse(desktop.lock_bullet(empty))
            self.assertEqual(desktop.lock_mask_count(empty), 0)

    def test_cursor_and_unfocused_frames_do_not_count(self):
        image = Image.new('RGB', (480, 320), 'white')
        self.assertIsNone(desktop.lock_field(image))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((70, 120, 330, 159), radius=12, outline='#4DB4A0', width=2)
        box = desktop.lock_field(image)
        self.assertIsNotNone(box)
        self.assertFalse(desktop.lock_bullet(image))
        x = box[0] + 10
        draw.rectangle((x, 130, x+1, 150), fill='black')
        self.assertFalse(desktop.lock_bullet(image))
        draw.ellipse((x-3, 135, x+6, 144), fill='black')
        self.assertTrue(desktop.lock_bullet(image))

    def test_fresh_lock_cannot_hide_transient_unlock(self):
        old = 'MONET locked\n'
        checkpoint = len(old)
        self.assertFalse(desktop.locked_since(old, 0, checkpoint))
        self.assertTrue(desktop.locked_since(old + old, 0, checkpoint))
        with self.assertRaises(RuntimeError):
            desktop.locked_since('MONET desktop 2 locked=no\n' + old, 0, checkpoint)

    def test_unlock_check_rejects_replaced_session_or_transient_unlock(self):
        login = 'MONET desktop 2 locked=no screensaver=b false\n'
        start = login + 'MONET suspending\n'
        locked = 'MONET desktop 2 locked=yes screensaver=b true\nMONET locked\n'
        checkpoint = len(start + locked)
        self.assertIsNone(desktop.locked_session(start + locked, checkpoint))
        self.assertEqual(desktop.locked_session(start + locked * 2, checkpoint), '2')
        for log in (login, 'MONET suspending\n' + locked,
                    start + login + locked, start + locked.replace('desktop 2', 'desktop 3')):
            with self.subTest(log=log), self.assertRaises(RuntimeError):
                desktop.locked_session(log, 0)

    def test_verify_unlock_requires_fresh_lock_and_masked_field_before_enter(self):
        login = 'MONET desktop c2 locked=no screensaver=b false\n'
        start = login + 'MONET suspending\n'
        locked = start + 'MONET desktop c2 locked=yes screensaver=b true\nMONET locked\n'
        result = {}
        image = unittest.mock.Mock()
        with patch.object(desktop, 'serial', side_effect=[start, locked, locked, locked, locked, locked + login]), \
                patch.object(desktop, 'reveal_field'), patch.object(desktop, 'key') as keys, \
                patch.object(desktop, 'shot'), patch.object(desktop, 'lock_mask_count', side_effect=[1, 2, 2]), \
                patch.object(desktop, 'frame_when', return_value=image) as frames, \
                patch.object(desktop.time, 'sleep'):
            desktop.verify_unlock('kvm', 'af', TOOL, result)
        self.assertEqual([call.args for call in keys.call_args_list], [('a',), ('f',), ('ret',)])
        frames.assert_called_once_with(desktop.desktop_visible)
        self.assertTrue(result['same_session_unlocked'])

    def test_unlock_stops_on_duplicate_key_or_changed_field_without_enter(self):
        start = 'MONET desktop 2 locked=no screensaver=b false\nMONET suspending\n'
        locked = start + 'MONET desktop 2 locked=yes screensaver=b true\nMONET locked\n'
        for counts, expected in (([2], ['a']), ([1, 2, 0], ['a', 'f'])):
            with self.subTest(counts=counts), \
                    patch.object(desktop, 'serial', side_effect=[start, locked, locked, locked]), \
                    patch.object(desktop, 'reveal_field'), patch.object(desktop, 'key') as keys, \
                    patch.object(desktop, 'shot'), patch.object(desktop.time, 'sleep'), \
                    patch.object(desktop, 'lock_mask_count', side_effect=counts):
                with self.assertRaisesRegex(RuntimeError, 'extra character|changed before submission'):
                    desktop.verify_unlock('tcg', 'af', TOOL, {})
                self.assertEqual([call.args[0] for call in keys.call_args_list], expected)

    def test_no_password_sent_if_session_unlocked_while_waiting_for_focus(self):
        login = 'MONET desktop c2 locked=no screensaver=b false\n'
        start = login + 'MONET suspending\n'
        locked = start + 'MONET desktop c2 locked=yes screensaver=b true\nMONET locked\n'
        with patch.object(desktop, 'serial', side_effect=[start, locked, locked + login]), \
                patch.object(desktop, 'reveal_field'), patch.object(desktop, 'key') as keys:
            with self.assertRaisesRegex(RuntimeError, 'Unlocked'):
                desktop.verify_unlock('tcg', 'af', TOOL, {})
            keys.assert_not_called()

    def test_automatic_prompt_never_sends_reveal_key_or_retries_input(self):
        log = 'MONET locked\n'
        sample = {}
        image = unittest.mock.Mock()
        with patch.object(desktop, 'serial', side_effect=['', log, log, log + log]), \
                patch.object(desktop, 'qmp'), patch.object(desktop, 'key') as keys, \
                patch.object(desktop, 'reveal_field', side_effect=AssertionError('unexpected Shift')), \
                patch.object(desktop, 'frame_when', side_effect=[None, image, image, image]), \
                patch.object(desktop, 'lock_mask_count', return_value=1), \
                patch.object(desktop.time, 'sleep'):
            desktop.wake(TOOL, sample, automatic=True)
        self.assertEqual([call.args for call in keys.call_args_list], [('a',), ('backspace',)])
        self.assertEqual(sample['wake_reveal_presses'], 0)
        self.assertEqual(sample['wake_input_attempts'], 1)
        self.assertTrue(sample['wake_probe_cleared'])
        self.assertGreaterEqual(sample['wake_to_input_seconds'], sample['wake_prompt_verified_seconds'])

    def test_duplicate_wake_probe_is_a_failure_even_if_masked(self):
        sample = {}
        frame = unittest.mock.Mock()
        with patch.object(desktop, 'serial', side_effect=['', 'MONET locked\n']), \
                patch.object(desktop, 'qmp'), patch.object(desktop, 'key') as keys, \
                patch.object(desktop, 'frame_when', return_value=frame), \
                patch.object(desktop, 'lock_mask_count', return_value=2):
            with self.assertRaisesRegex(RuntimeError, 'number of masked characters'):
                desktop.wake(TOOL, sample, automatic=True)
        keys.assert_called_once_with('a')
        self.assertEqual(sample['wake_mask_count'], 2)
        self.assertNotIn('wake_to_input_seconds', sample)

    def test_no_automatic_prompt_is_a_failure_without_input(self):
        with patch.object(desktop, 'serial', side_effect=['', 'MONET locked\n']), \
                patch.object(desktop, 'qmp'), patch.object(desktop, 'key') as keys, \
                patch.object(desktop, 'frame_when', return_value=None), \
                patch.object(desktop.time, 'sleep'), \
                patch.object(desktop.time, 'monotonic', side_effect=[0, 0, 0, 1, 1, 2, 65]):
            with self.assertRaisesRegex(TimeoutError, 'Automatic password prompt'):
                desktop.wake(TOOL, {}, automatic=True)
            keys.assert_not_called()

    def test_focused_but_unresponsive_prompt_keeps_evidence_and_fails(self):
        sample = {}
        before, timeout = unittest.mock.Mock(), unittest.mock.Mock()
        with patch.object(desktop, 'serial', return_value=''), \
                patch.object(desktop, 'qmp'), patch.object(desktop, 'key') as keys, \
                patch.object(desktop, 'shot', return_value=timeout), \
                patch.object(desktop, 'wait_for', side_effect=[
                    True, before, TimeoutError('Masked character'), TimeoutError('Late mask')]):
            with self.assertRaisesRegex(TimeoutError, 'Masked character'):
                desktop.wake(TOOL, sample, automatic=True)
        keys.assert_called_once_with('a')
        before.save.assert_called_once_with(TOOL / 'lock.png')
        timeout.save.assert_called_once_with(TOOL / 'probe-timeout.png')
        self.assertTrue(sample['wake_input_timed_out'])
        self.assertFalse(sample['wake_late_mask_seen'])
        self.assertNotIn('wake_to_input_seconds', sample)

    def test_late_mask_is_recorded_without_retrying_or_passing_the_probe(self):
        sample = {}
        before, late = unittest.mock.Mock(), unittest.mock.Mock()
        with patch.object(desktop, 'serial', side_effect=['', 'MONET locked\n']), \
                patch.object(desktop, 'qmp'), patch.object(desktop, 'key') as keys, \
                patch.object(desktop.time, 'monotonic', side_effect=[10, 12, 14, 33]), \
                patch.object(desktop, 'shot'), patch.object(desktop, 'lock_mask_count', return_value=1), \
                patch.object(desktop, 'wait_for', side_effect=[
                    True, before, TimeoutError('Masked character'), late]):
            with self.assertRaisesRegex(TimeoutError, 'Masked character'):
                desktop.wake(TOOL, sample, automatic=True)
        keys.assert_called_once_with('a')
        late.save.assert_called_once_with(TOOL / 'probe-late.png')
        self.assertTrue(sample['wake_input_timed_out'])
        self.assertTrue(sample['wake_late_mask_seen'])
        self.assertEqual(sample['wake_late_mask_count'], 1)
        self.assertEqual(sample['wake_late_mask_seconds'], 23)
        self.assertNotIn('wake_to_input_seconds', sample)

    def test_retry_keeps_original_wakeup_time_and_counts_attempts(self):
        first = 'MONET locked\n'
        sample = {}
        image = unittest.mock.Mock()
        with patch.object(desktop, 'serial', side_effect=['', first, first, first, first + first]), \
                patch.object(desktop, 'qmp'), patch.object(desktop, 'key') as keys, \
                patch.object(desktop, 'reveal_field', return_value=image), \
                patch.object(desktop, 'lock_bullet', return_value=False), \
                patch.object(desktop, 'lock_mask_count', return_value=1), \
                patch.object(desktop, 'frame_when', side_effect=[None, image, image]), \
                patch.object(desktop.time, 'sleep'), \
                patch.object(desktop.time, 'monotonic', side_effect=[
                    0, 0, 0, 1, 1, 1, 1, 17, 17, 17, 18, 18, 18, 18, 18]):
            desktop.wake(TOOL, sample)
        self.assertEqual(sample['wake_input_attempts'], 2)
        self.assertEqual(sample['wake_to_input_seconds'], 18)
        self.assertEqual([call.args[0] for call in keys.call_args_list],
                         ['a', 'a', 'backspace'])

    def test_unlock_is_never_a_successful_wake(self):
        log = 'MONET locked\n'
        with patch.object(desktop, 'serial', side_effect=[log, log + 'MONET desktop 4 locked=no']), \
                patch.object(desktop, 'qmp') as qmp:
            with self.assertRaisesRegex(RuntimeError, 'Unlocked'):
                desktop.wake(None, {})
            qmp.assert_called_once_with('system_wakeup')


if __name__ == '__main__':
    unittest.main()
