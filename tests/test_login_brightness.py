"""The greeter borrows only the last internal brightness, never a display layout."""
import shutil
import subprocess
import builtins
import json
from types import SimpleNamespace
from unittest.mock import patch
import importlib.machinery
import importlib.util
import unittest
import os
import tempfile
import configparser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('login_brightness',str(ROOT/'linux/libexec/monet-login-brightness'))
b = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name,loader));loader.exec_module(b)


class LoginBrightness(unittest.TestCase):
    def test_greeter_power_does_not_add_new_idle_or_profile_brightness_resets(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'powerdevilrc'
            path.write_text('[AC][Performance]\nPowerProfile=balanced\n')
            b.greeter_power(path,os.getuid(),os.getgid())
            parser=configparser.ConfigParser();parser.read(path)
            self.assertEqual(parser['AC][Performance']['PowerProfile'],'balanced')
            for profile in ['AC','Battery','LowBattery']:
                self.assertEqual(parser[profile+'][Display']['UseProfileSpecificDisplayBrightness'],'false')
                self.assertEqual(parser[profile+'][Display']['TurnOffDisplayWhenIdle'],'false')
                self.assertEqual(parser[profile+'][SuspendAndShutdown']['AutoSuspendAction'],'0')
            self.assertEqual(path.stat().st_mode & 0o777,0o600)

    def test_internal_identity_and_last_level_preserve_login_and_external_settings(self):
        profile=[dict(name='outputs',data=[dict(connectorName='eDP-1',edidHash='panel',brightness=.2,scale=2,highDynamicRange=True),dict(connectorName='DP-1',edidHash='monitor',brightness=.8)])]
        screen=dict(connectorName='eDP-2',edidHash='panel',brightness=1,scale=1.5,highDynamicRange=False)
        monitor=dict(connectorName='DP-1',edidHash='monitor',brightness=.7)
        saved=[dict(name='outputs',data=[screen,monitor]),dict(name='setups',data=['keep'])]
        self.assertTrue(b.seed(profile,saved,.2))
        self.assertEqual(screen,dict(connectorName='eDP-2',edidHash='panel',brightness=.2,scale=1.5,highDynamicRange=False))
        self.assertEqual(monitor['brightness'],.7)
        self.assertEqual(saved[1]['data'],['keep'])
        self.assertFalse(b.seed(profile,saved,.2))

    def test_first_greeter_config_contains_only_display_identity_and_brightness(self):
        saved=[]
        profile=[dict(name='outputs',data=[dict(connectorName='eDP-1',edidHash='panel',uuid='id',brightness=.3,scale=2,mode={'unexpected':True})])]
        self.assertTrue(b.seed(profile,saved,.3))
        self.assertEqual(saved,[dict(name='outputs',data=[dict(connectorName='eDP-1',edidHash='panel',uuid='id',brightness=.3)])])
        for value in [True,None,-1,2,float('nan'),float('inf')]:
            self.assertFalse(b.seed(profile,saved,value))


    def test_external_output_with_the_same_edid_is_never_modified(self):
        external = {'connectorName': 'DP-1', 'edidHash': 'same', 'brightness': .8}
        saved = [dict(name='outputs', data=[external])]
        profile = [None, dict(name='outputs', data=[
            None, dict(connectorName='eDP-2', edidHash='same', uuid={'unexpected': 1})])]
        self.assertTrue(b.seed(profile, saved, .25))
        self.assertEqual(external['brightness'], .8)
        self.assertEqual(saved[0]['data'][1], dict(connectorName='eDP-2', edidHash='same', brightness=.25))


@unittest.skipUnless(hasattr(os, 'O_PATH'), 'Linux sign-in helper')
class BootBrightness(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        greeter = self.account('greeter')
        self.config = Path(greeter.pw_dir) / '.config'
        self.users = [self.account('user')]
        for name, result in [('getpwnam', greeter), ('getpwall', self.users)]:
            mock = patch.object(b.pwd, name, return_value=result)
            mock.start()
            self.addCleanup(mock.stop)

    def account(self, name):
        return SimpleNamespace(pw_dir=str(self.home / name), pw_uid=os.getuid(), pw_gid=os.getgid())

    def test_no_saved_level_skips_parsers_and_repeat_write(self):
        real_import = builtins.__import__

        def guard(name, *args, **kwargs):
            self.assertNotIn(name, ('configparser', 'json'))
            return real_import(name, *args, **kwargs)

        with patch.object(builtins, '__import__', guard):
            self.assertEqual(b.main(), 0)
            with patch.object(b, 'atomic_text') as write:
                self.assertEqual(b.main(), 0)
                write.assert_not_called()
        self.assertFalse((self.config / 'kwinoutputconfig.json').exists())
        policy = configparser.ConfigParser()
        policy.read(self.config / 'powerdevilrc')
        for profile in ('AC', 'Battery', 'LowBattery'):
            self.assertFalse(policy.getboolean(profile + '][Display', 'DimDisplayWhenIdle'))
            self.assertEqual(policy.getint(profile + '][SuspendAndShutdown', 'AutoSuspendAction'), 0)

    def test_invalid_config_sources_are_rejected_before_reading(self):
        regular = self.home / 'file'
        regular.write_bytes(b'12345')
        link = self.home / 'link'
        link.symlink_to(regular)
        pipe = self.home / 'pipe'
        os.mkfifo(pipe)
        with patch.object(builtins, 'open', side_effect=AssertionError('unexpected read')):
            for path, limit, uid in [(regular, 4, os.getuid()), (regular, 5, os.getuid()+1),
                                     (link, 5, os.getuid()), (pipe, 5, os.getuid())]:
                with self.subTest(path=path, limit=limit), self.assertRaises(ValueError):
                    b.read_config(path, limit, uid)
        self.assertEqual(b.read_config(regular, 5, os.getuid())[0], b'12345')

    def test_symlinked_greeter_directory_and_policy_are_refused(self):
        target = self.home / 'untouched'
        target.mkdir()
        self.config.parent.mkdir()
        self.config.symlink_to(target)
        self.assertEqual(b.main(), 1)
        self.assertEqual(list(target.iterdir()), [])
        self.config.unlink()
        self.config.mkdir()
        path = target / 'settings'
        path.write_text('unchanged')
        (self.config / 'powerdevilrc').symlink_to(path)
        self.assertEqual(b.main(), 1)
        self.assertEqual(path.read_text(), 'unchanged')

    @unittest.skipUnless(1000 <= os.getuid() < 60000, 'ordinary local user')
    def test_latest_valid_user_wins_even_with_a_newer_broken_profile(self):
        self.users.extend([self.account('second'), self.account('third')])
        for index, user in enumerate(self.users, 1):
            state = Path(user.pw_dir) / '.local/state/monet/brightness.json'
            state.parent.mkdir(parents=True)
            state.write_text(json.dumps(dict(version=1, internal=index / 10)))
            os.utime(state, (index, index))
            profile = Path(user.pw_dir) / '.config/kwinoutputconfig.json'
            profile.parent.mkdir()
            screen = dict(connectorName='eDP-1', highDynamicRange=True, scale=2)
            profile.write_text(json.dumps([dict(name='outputs', data=[screen] if index < 3 else [None])]))
        self.assertEqual(b.main(), 0)
        target = self.config / 'kwinoutputconfig.json'
        self.assertEqual(json.loads(target.read_text()),
                         [dict(name='outputs', data=[dict(connectorName='eDP-1', brightness=.2)])])
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        with patch.object(b, 'atomic_text') as write:
            self.assertEqual(b.main(), 0)
            write.assert_not_called()


class ImageGreeter(unittest.TestCase):
    @unittest.skipUnless(shutil.which('systemd-tmpfiles'), 'systemd-tmpfiles required')
    def test_seed_on_first_boot_without_overwriting_an_upgrade(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rules = root / 'usr/lib/tmpfiles.d'
            rules.mkdir(parents=True)
            template = root / 'usr/share/monet/greeter/powerdevilrc'
            template.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / 'linux/share/monet/greeter/powerdevilrc', template)
            greeter = root / 'var/lib/plasmalogin/.config'
            greeter.mkdir(parents=True)
            rule = ROOT / 'linux/tmpfiles/monet-greeter-power.conf'
            # Map only the two account fields to the unprivileged test user.
            contents = rule.read_text().replace(' plasmalogin plasmalogin ',
                                                 f' {os.geteuid()} {os.getegid()} ')
            (rules / rule.name).write_text(contents)
            command = ['systemd-tmpfiles', '--root', folder, '--boot', '--create', rule.name]
            subprocess.run(command, check=True, timeout=10)
            target = greeter / 'powerdevilrc'
            self.assertEqual(target.read_bytes(), template.read_bytes())
            self.assertFalse(target.is_symlink())
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            target.write_text('[AC][Performance]\nPowerProfile=balanced\n')
            subprocess.run(command, check=True, timeout=10)
            self.assertEqual(target.read_text(), '[AC][Performance]\nPowerProfile=balanced\n')

    @unittest.skipUnless(shutil.which('systemd-analyze'), 'systemd-analyze required')
    def test_only_skip_after_policy_seed_and_external_display_discovery(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            unit = ROOT / 'linux/systemd/monet-login-brightness.service'
            conditions = [line.replace('!/', f'!{folder}/').replace('|/', f'|{folder}/')
                          for line in unit.read_text().splitlines() if line.startswith('Condition')]

            def should_run():
                status = subprocess.run(['systemd-analyze', '--user', 'condition', *conditions],
                                        env=dict(os.environ, XDG_RUNTIME_DIR=folder, LC_ALL='C'),
                                        capture_output=True, timeout=10)
                self.assertIn(b'Conditions ', status.stderr, status.stderr)
                return status.returncode == 0

            def create(name):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
                return path

            rule = create('usr/lib/tmpfiles.d/monet-greeter-power.conf')
            create('var/lib/plasmalogin/.config/powerdevilrc')
            self.assertTrue(should_run())  # DRM enumeration has not begun.
            create('sys/class/drm/card0-HDMI-A-1/status')
            self.assertFalse(should_run())
            for connector in ('eDP-1', 'LVDS-1', 'DSI-2'):
                panel = root / 'sys/class/drm' / ('card1-' + connector)
                panel.mkdir()
                self.assertTrue(should_run())
                panel.rmdir()
            backlight = create('sys/class/backlight/intel_backlight')
            self.assertTrue(should_run())
            backlight.unlink()
            rule.unlink()
            self.assertTrue(should_run())  # Standalone installation.
            rule.touch()
            (root / 'var/lib/plasmalogin/.config/powerdevilrc').unlink()
            self.assertTrue(should_run())  # Failed seeding.
