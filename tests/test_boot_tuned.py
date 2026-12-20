"""Exercise the image fix without opening devices or changing a power plan."""
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
prepare = runpy.run_path(str(ROOT / 'image/boot/prepare.py'))
INVENTORY = '''
class Inventory:
    def __init__(self, udev_monitor_cls):
        self._subscriptions = {}
        self._udev_context = None
        self._udev_monitor = udev_monitor_cls.from_netlink(self._udev_context)

    def subscribe(self, subsystem, callback_data):
        if subsystem in self._subscriptions:
            self._subscriptions[subsystem].append(callback_data)
        else:
            self._subscriptions[subsystem] = [callback_data, ]
            self._udev_monitor.filter_by(subsystem)
            self._udev_monitor.start()
'''.replace('    ', '\t')

CONTROLLER = '''
PLATFORM_PROFILE_MAPPING = {name: name for name in ('performance', 'power-saver', 'balanced')}

class ProfileHoldManager:
    def __init__(self, owner):
        self._holds = {}

    def _effective_hold_profile(self):
        return 'power-saver' if 'power-saver' in self._holds.values() else 'performance'

    def clear(self):
        self._holds.clear()

class Controller:
    def __init__(self):
        self._profile_holds = ProfileHoldManager(self)
        self._base_profile = 'balanced'

    def check_platform_profile(self):
        platform_profile = self.firmware
        new_profile = PLATFORM_PROFILE_MAPPING[platform_profile]
        self._profile_holds.clear()
        self.switch_profile(new_profile)
        self._base_profile = new_profile
        self._save_base_profile(new_profile)
'''


class TuneD(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / 'usr/lib/python3.15/site-packages/tuned/hardware/inventory.py'
        self.path.parent.mkdir(parents=True)
        self.path.write_text(INVENTORY)

    def test_repeated_game_boost_cycles_keep_callbacks_but_reuse_device_filters(self):
        cache = self.path.parent / '__pycache__'
        cache.mkdir()
        old = cache / 'inventory.cpython-315.pyc'
        other = cache / 'device_matcher.cpython-315.pyc'
        old.touch()
        other.touch()
        prepare['prepare_tuned'](self.root)
        self.assertFalse(old.exists())
        self.assertTrue(other.is_file())
        once = self.path.read_text()
        prepare['prepare_tuned'](self.root)
        self.assertEqual(self.path.read_text(), once)
        cls = runpy.run_path(str(self.path))['Inventory']
        for _ in range(2):
            factory = Mock()
            monitor = factory.from_netlink.return_value
            inventory = cls(factory)
            for n in range(1000):
                inventory.subscribe('net', n)
                inventory.subscribe('net', 'second')
                inventory.subscribe('scsi', n)
                self.assertEqual(inventory._subscriptions, {'net': [n, 'second'], 'scsi': [n]})
                inventory._subscriptions.clear()
            self.assertEqual([c.args for c in monitor.filter_by.call_args_list], [('net',), ('scsi',)])

    def test_failed_registration_is_retryable(self):
        prepare['prepare_tuned'](self.root)
        factory = Mock()
        factory.from_netlink.return_value.filter_by.side_effect = [OSError(), None]
        inventory = runpy.run_path(str(self.path))['Inventory'](factory)
        with self.assertRaises(OSError):
            inventory.subscribe('net', 'failed')
        inventory.subscribe('net', 'ok')
        self.assertEqual(inventory._subscriptions, {'net': ['ok']})
        self.assertEqual(factory.from_netlink.return_value.filter_by.call_count, 2)

    def test_platform_echo_never_saves_a_temporary_game_or_saver_hold(self):
        path = self.path.parents[1] / 'ppd/controller.py'
        path.parent.mkdir()
        path.write_text(CONTROLLER)
        cache = path.parent / '__pycache__/controller.cpython-315.pyc'
        cache.parent.mkdir()
        cache.touch()
        prepare['prepare_tuned'](self.root)
        self.assertFalse(cache.exists())
        once = path.read_text()
        prepare['prepare_tuned'](self.root)
        self.assertEqual(path.read_text(), once)
        control = runpy.run_path(str(path))['Controller']()
        control.switch_profile, control._save_base_profile = Mock(), Mock()
        holds = control._profile_holds._holds
        for profile in ('performance', 'power-saver'):
            holds[len(holds)] = control.firmware = profile
            control.check_platform_profile()
            self.assertIn(profile, holds.values())
            self.assertEqual(control._base_profile, 'balanced')
            control.switch_profile.assert_not_called()
            control._save_base_profile.assert_not_called()
        # A real firmware change while the saver has precedence still wins.
        control.firmware = 'performance'
        control.check_platform_profile()
        self.assertFalse(holds)
        control._save_base_profile.assert_called_once_with('performance')
        control.firmware = 'balanced'
        control.check_platform_profile()
        control._save_base_profile.assert_called_with('balanced')
        self.assertEqual(control._base_profile, 'balanced')

    def test_unknown_profile_manager_is_untouched(self):
        for change in ('_effective_hold_profile', 'check_platform_profile', 'self._holds = {}',
                       'self._profile_holds.clear()'):
            other = CONTROLLER.replace(change, 'changed')
            self.assertEqual(prepare['tuned_profile_holds'](other), other)

    def test_skip_missing_or_changed_upstream_implementation(self):
        for text in ('# different vendor implementation', INVENTORY + '\n# monitor.remove_filter()\n'):
            self.path.write_text(text)
            prepare['prepare_tuned'](self.root)
            self.assertEqual(self.path.read_text(), text)
        self.path.unlink()
        prepare['prepare_tuned'](self.root)
        self.assertFalse(self.path.exists())
