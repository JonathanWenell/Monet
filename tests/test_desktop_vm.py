"""Offline checks for the disposable, Secure Boot desktop benchmark."""
import io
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


class DesktopRun(unittest.TestCase):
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

    def test_cursor_and_stale_frames_do_not_count(self):
        image = Image.new('RGB', (480, 320), 'white')
        self.assertIsNone(desktop.lock_field(image))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((70, 120, 330, 159), radius=12, outline='#4DB4A0', width=2)
        box = desktop.lock_field(image)
        self.assertIsNotNone(box)
        before = image.copy()
        self.assertFalse(desktop.input_changed(before, image, box))
        draw.rectangle((83, 130, 84, 150), fill='black')
        self.assertFalse(desktop.input_changed(before, image, box))
        draw.rectangle((90, 130, 142, 150), fill='#777777')
        self.assertTrue(desktop.input_changed(before, image, box))

    def test_unlock_is_never_a_successful_wake(self):
        log = 'MONET locked\n'
        with patch.object(desktop, 'serial', side_effect=[log, log + 'MONET desktop 4 locked=no']), \
                patch.object(desktop, 'qmp') as qmp:
            with self.assertRaisesRegex(RuntimeError, 'Unlocked'):
                desktop.wake(None, {})
            qmp.assert_called_once_with('system_wakeup')


if __name__ == '__main__':
    unittest.main()
