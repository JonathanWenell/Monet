"""Private clocks, process fixtures and disposable X11 windows for Fusion launch timing."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from tests import test_fusion_panels


tool = Path(__file__).resolve().parents[1] / 'tools/bench-fusion-startup.py'
spec = importlib.util.spec_from_file_location('fusion_startup', tool)
obs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(obs)


class Session(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.trial = Path(folder.name) / 'synthetic'
        self.fakes = {
            'bottle': Mock(return_value=Path(folder.name)),
            'wine_session': Mock(return_value=None),
            'fusion_clients': Mock(return_value={}),
        }
        self.enterContext(patch.dict(obs.fusion, self.fakes))
        self.owners = self.enterContext(patch.object(obs, 'owners', return_value=set()))
        self.view = self.enterContext(patch.object(obs, 'view', return_value={91}))
        self.power = self.enterContext(patch.object(obs, 'power', return_value={'ac': '1'}))
        self.wait = self.enterContext(patch.object(obs.time, 'sleep'))
        self.t = 1_000_000_000
        self.enterContext(patch.object(obs, 'clock', side_effect=lambda: self.t))
        self.enterContext(patch.object(obs.os, 'sysconf', return_value=100))

    def test_existing_editor_or_launcher_cannot_be_sampled(self):
        self.owners.return_value = {(54321, 100)}
        with self.assertRaisesRegex(ValueError, 'already exists'):
            obs.watch(self.trial, None)
        self.owners.return_value = set()
        self.fakes['fusion_clients'].return_value = {1: b'launcher'}
        with self.assertRaisesRegex(ValueError, 'already exists'):
            obs.watch(self.trial, None)
        self.assertFalse(self.trial.exists())

    def test_trial_and_marker_do_not_overwrite(self):
        self.trial.mkdir()
        (self.trial / 'armed').touch()
        with self.assertRaises(FileExistsError):
            obs.watch(self.trial, None)
        with self.assertRaises(ValueError):
            obs.mark(self.trial, 'responded')
        obs.mark(self.trial, 'start')
        with self.assertRaises(FileExistsError):
            obs.mark(self.trial, 'start')
        self.assertEqual(obs.stamps(self.trial), {'start': self.t})

    def test_order_and_authentication(self):
        marks = {'start': 1, 'responded': 7}
        self.assertEqual(obs.summarize(marks, 2, 3)['authentication'], 'unobserved')
        self.assertIsNone(obs.summarize({**marks, 'no-prompt': 5}, 2, 3)['prompt_to_return_ms'])
        for extra in ({'returned': 6}, {'prompt': 3}, {'prompt': 6, 'returned': 4},
                      {'no-prompt': 2, 'returned': 6, 'prompt': 4}, {'responded': 2}):
            with self.assertRaises(ValueError):
                obs.summarize({**marks, **extra}, 2, 3)

    def simulate(self, steps):
        def step(_):
            self.t += 200_000_000
            pids, marker = next(steps)
            self.owners.return_value = pids
            if marker:
                obs.mark(self.trial, marker)

        self.wait.side_effect = step
        try:
            return obs.watch(self.trial, None)
        finally:
            self.assertFalse((self.trial / 'armed').exists())

    def test_operator_time_and_separate_auth_with_no_identifiers(self):
        self.fakes['wine_session'].return_value = 'wineserver-id'
        session = {(54321, 140)}
        self.view.side_effect = [set(), {91}, {91}]
        self.power.side_effect = [{'ac': '1'}] * 3 + [{'ac': '0'}] * 2
        data = self.simulate(iter([(set(), 'start'), (session, 'prompt'), (session, 'returned'), (session, 'responded')]))
        self.assertEqual(data['first_process_seen_ms'], 200)
        self.assertEqual(data['first_visible_ms'], 400)
        self.assertEqual(data['operator_response_ms'], 600)
        self.assertEqual(data['prompt_to_return_ms'], 200)
        self.assertTrue(data['wine_server_before_launch'])
        self.assertFalse(data['power_unchanged'])
        self.assertNotIn('54321', json.dumps(data))
        self.assertNotIn('wineserver-id', json.dumps(data))

    def test_old_editor_reused_pid_and_multiple_instances(self):
        for i, bad in enumerate([{(19, 100)}, {(19, 140), (20, 140)}, {(19, 150)}, set()]):
            self.trial = self.trial.parent / str(i)
            self.t = 1_000_000_000
            self.owners.return_value = set()
            with self.assertRaises(ValueError):
                self.simulate(iter([(set(), 'start'), ({(19, 140)}, None), (bad, 'responded')]))

    def test_stale_process_is_excluded(self):
        with self.assertRaisesRegex(ValueError, 'predates'):
            self.simulate(iter([(set(), 'start'), ({(19, 1)}, None)]))

    def test_cannot_confirm_without_visible_window(self):
        self.view.return_value = set()
        with self.assertRaisesRegex(ValueError, 'visible'):
            self.simulate(iter([(set(), 'start'), ({(19, 140)}, 'responded')]))

    def test_splash_overlap_cannot_confirm_two_visible_windows(self):
        self.view.return_value = {91, 92}
        with self.assertRaisesRegex(ValueError, 'exactly one'):
            self.simulate(iter([(set(), 'start'), ({(19, 140)}, 'responded')]))

    def test_lost_editor_preserves_the_last_observation_outside_successful_timings(self):
        for windows, stage, mapped in (({91}, 'mapped-window', 200), (set(), 'process', None)):
            self.trial = self.trial.parent / stage
            self.t = 1_000_000_000
            self.view.return_value = windows
            with self.assertRaisesRegex(ValueError, 'editor exit'):
                self.simulate(iter([(set(), 'start'), ({(54321, 140)}, None), (set(), None)]))
            self.assertFalse((self.trial / 'result.json').exists())
            self.assertEqual(json.loads((self.trial / 'failure.json').read_text()), {
                'outcome': 'editor-disappeared', 'last_observation': stage,
                'first_process_seen_ms': 200, 'first_visible_ms': mapped, 'first_missing_ms': 400,
            })

    def test_ambiguous_second_editor_is_not_reported_as_an_exit(self):
        with self.assertRaises(ValueError):
            self.simulate(iter([(set(), 'start'), ({(19, 140)}, None), ({(20, 160)}, None)]))
        self.assertFalse((self.trial / 'failure.json').exists())

    def test_splash_handoff_and_temporary_hold(self):
        normal = {'ac': '1'}
        boost = {'ac': '1', 'platform': 'performance'}
        self.power.side_effect = [normal, normal, boost, boost, normal]
        self.view.side_effect = [{91}, {91, 92}, {92}]
        main = {(19, 140)}
        data = self.simulate(iter([(set(), 'start'), (main, None), (main, None),
                                   (main, 'responded')]))
        self.assertEqual(data['first_visible_ms'], 200)
        self.assertEqual(data['operator_response_ms'], 600)
        self.assertEqual(data['power_changes'], [{'at_ms': 200, 'state': boost},
                                                 {'at_ms': 600, 'state': normal}])
        self.assertFalse(data['power_unchanged'])

    def test_early_abort_disarms(self):
        with self.assertRaisesRegex(ValueError, 'Stopped'):
            self.simulate(iter([(set(), 'abort')]))
        with self.assertRaises(ValueError):
            obs.mark(self.trial, 'start')

    def test_short_lived_child_is_never_timed_as_an_editor(self):
        main = {(19, 140)}
        both = main | {(31, 160)}
        with patch.object(obs, 'transient_children', return_value=True) as check:
            data = self.simulate(iter([(set(), 'start'), (main, None), (both, None),
                                       (main, 'responded')]))
        check.assert_called_once_with(None, main, both)
        self.assertEqual(data['transient_samples'], 1)
        self.assertEqual(data['max_poll_gap_ms'], 400)
        self.assertEqual(data['operator_response_ms'], 600)

    def test_persistent_child_or_lost_parent_disqualifies_launch(self):
        main = {(19, 140)}
        both = main | {(31, 160)}
        for i, end in enumerate([[(both, None)] * 12, [({(31, 160)}, None)], [(both, 'responded')]]):
            self.trial = self.trial.parent / str(i)
            self.t = 1_000_000_000
            self.owners.return_value = set()
            with patch.object(obs, 'transient_children', return_value=True), self.assertRaises(ValueError):
                self.simulate(iter([(set(), 'start'), (main, None), (both, None)] + end))

    def test_child_requires_same_parent_birth_time_and_no_window(self):
        identity = {(19, 140)}
        current = identity | {(31, 160)}
        windows = Mock(return_value=[])
        with patch.dict(obs.fusion, fusion_windows=windows), patch.object(Path, 'read_bytes') as read:
            for parent, born in [(19, 160), (10, 160), (19, 161)]:
                read.return_value = f'31 (name) R {parent} '.encode() + b'0 ' * 17 + str(born).encode()
                self.assertEqual(obs.transient_children(None, identity, current), (parent, born) == (19, 160))
            read.side_effect = ProcessLookupError
            windows.return_value = [(Mock(), 31, True)]
            self.assertFalse(obs.transient_children(None, identity, current))
            match = windows.call_args.args[1]
            self.assertIsNone(match(19))
            self.assertEqual(match(31), 31)


class Display(unittest.TestCase):
    def setUp(self):
        fixture = test_fusion_panels.EditorPalettes
        if getattr(fixture, '__unittest_skip__', False):
            self.skipTest(fixture.__unittest_skip_why__)
        self.fixture = fx = fixture()
        from Xlib import Xatom
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        self.connection = fx.d
        self.owner = {(os.getpid(), 1)}
        atom = fx.d.intern_atom
        fx.root.change_property(atom('_NET_CLIENT_LIST'), Xatom.WINDOW, 32, [fx.design.id])
        fx.design.change_property(atom('_NET_WM_WINDOW_TYPE'), Xatom.ATOM, 32, [atom('_NET_WM_WINDOW_TYPE_NORMAL')])
        fx.design.change_property(atom('_KDE_NET_WM_DESKTOP_FILE'), atom('UTF8_STRING'), 8, b'monet-autodesk-fusion')
        fx.d.sync()

    def test_owner_identity_and_minimize(self):
        fx = self.fixture
        self.assertEqual(obs.view(fx.d, self.owner), {fx.design.id})
        self.assertEqual(obs.view(fx.d, {(1, 1)}), set())
        fx.design.unmap()
        fx.d.sync()
        self.assertEqual(obs.view(fx.d, self.owner), set())
        fx.design.map()
        fx.design.delete_property(fx.d.intern_atom('_KDE_NET_WM_DESKTOP_FILE'))
        fx.d.sync()
        self.assertEqual(obs.view(fx.d, self.owner), set())

    def test_splash_destroyed_between_identification_and_visibility_check(self):
        fx = self.fixture
        identified = obs.fusion['design_windows'](fx.d, {os.getpid()})
        self.assertEqual({window.id for window in identified}, {fx.design.id})
        fx.design.destroy()
        fx.d.sync()
        with patch.dict(obs.fusion, design_windows=Mock(return_value=identified)):
            self.assertEqual(obs.view(fx.d, self.owner), set())

    def test_real_clock_and_window_with_synthetic_events(self):
        wait = obs.time.sleep
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / 'trial'
            visible = set()
            phases = iter(('start', 'no-prompt', 'responded'))

            def event(delay):
                wait(delay)
                marker = next(phases)
                obs.mark(directory, marker)
                if marker == 'start':
                    ticks = obs.clock() * os.sysconf('SC_CLK_TCK') // 1_000_000_000
                    visible.add((os.getpid(), ticks))
            with (patch.dict(obs.fusion, {'wine_session': lambda prefix: None, 'fusion_clients': lambda *args: {}}),
                  patch.object(obs, 'owners', side_effect=lambda: set(visible)),
                  patch.object(obs.time, 'sleep', side_effect=event)):
                data = obs.watch(directory, self.connection)
            self.assertEqual(data['authentication'], 'no prompt observed')
            self.assertGreater(data['operator_response_ms'], data['first_visible_ms'])
            self.assertGreaterEqual(data['samples'], 3)
            self.assertFalse((directory / 'armed').exists())
