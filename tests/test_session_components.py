"""Private greeter and click benchmark validation without a graphical session."""
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parents[1] / 'tools'
components = runpy.run_path(str(TOOLS / 'bench-session-components.py'))
launch = runpy.run_path(str(TOOLS / 'report-launch-load.py'))


class Components(unittest.TestCase):
    def test_control_requires_both_focus_edges_and_action_at_the_reference_size(self):
        class Frame:
            size = (1280, 800)
            lost = None

            def getpixel(self, position):
                return (27, 24, 21) if position in (self.lost, (920, 457)) else (219, 81, 44)

        check = runpy.run_path(str(TOOLS / 'bench-boot.py'))['focused_controls']
        frame = Frame()
        self.assertTrue(check(frame))
        for frame.lost in [(1065, 441), (920, 434), (1010, 481)]:
            self.assertFalse(check(frame))
        frame.lost = None
        frame.size = (1024, 768)
        self.assertFalse(check(frame))

    def test_compare_balances_position_and_reports_worst_and_failed_restores(self):
        with patch.object(components['activity'], 'power_state', return_value={'AC_online': '1'}):
            report = components['compare'](('A', 'B'), 6, lambda n, i: dict(
                first_clip_ms=5+i, restored=n == 'B' or i != 3))
        self.assertEqual([r['variant'] for r in report['samples'] if r['position'] == 0], list('ABABAB'))
        self.assertEqual(report['summary']['A']['first_clip_ms'], dict(median_ms=7.5, max_ms=10))
        self.assertEqual(report['summary']['A']['restore_failures'], 1)
        self.assertEqual(report['summary']['B']['restore_failures'], 0)


class Clicks(unittest.TestCase):
    def setUp(self):
        power = {'AC_online': '1'}
        self.rows = []
        self.events = []
        for pid, name in enumerate(('dock', 'menu'), 42):
            self.events.append(dict(event='start', pid=pid))
            for action in ('start', 'activate'):
                self.rows.append(dict(pair=0, entry=name, action=action, power=power, ok=True,
                                      processes=1, windows=1, activations=1, elapsed_ms=120, click=len(self.rows)))
                self.events.append(dict(event='active', pid=pid))
        self.data = dict(events=self.events, samples=self.rows, power_before=power, power_after=power)

    def test_requires_matching_pid_and_no_late_duplicate(self):
        review = launch['review']
        self.assertTrue(review(self.data, 1)['ok'])
        self.events[2]['pid'] = 99
        self.assertFalse(review(self.data, 1)['ok'])
        self.events[2]['pid'] = 42
        self.events.append(dict(event='start', pid=100))
        self.assertFalse(review(self.data, 1)['ok'])

    def test_counts_misses_and_duplicates_separately_and_rejects_missing_attempts(self):
        self.rows[0].update(windows=0, activations=0, ok=False)
        self.rows[-1].update(processes=2, windows=2, ok=False)
        result = launch['review'](self.data, 1)
        self.assertFalse(result['ok'])
        self.assertEqual(result['entries']['dock']['missed'], 1)
        self.assertEqual(result['entries']['menu']['duplicate'], 1)
        self.rows.pop()
        self.assertFalse(launch['review'](self.data, 1)['complete'])

    def test_power_transition_invalidates_series(self):
        self.rows[1]['power'] = {'AC_online': '0'}
        with self.assertRaises(ValueError):
            launch['review'](self.data, 1)

    def test_slow_launch_is_reported_separately_from_missing_activation(self):
        self.rows[0]['elapsed_ms'] = 6001
        self.rows[1]['elapsed_ms'] = 6000
        self.rows[2].update(elapsed_ms=None, activations=0, ok=False)
        report = launch['review'](self.data, 1)['entries']
        self.assertEqual((report['dock']['over_6s'], report['dock']['missed']), (1, 0))
        self.assertEqual((report['menu']['over_6s'], report['menu']['missed']), (0, 1))

    def test_load_must_progress_through_last_activation(self):
        records = [dict(time=i, count=i*50, cpu=i*.1) for i in range(4)]
        check = launch['coverage']
        self.assertEqual(check(records, .5, 2.9), dict(per_second=50, cpu_percent=10))
        for start, end in [(-.1, 2.5), (.5, 3.1)]:
            with self.assertRaises(ValueError):
                check(records, start, end)
        records[2]['count'] = records[1]['count']
        with self.assertRaises(ValueError):
            check(records, .5, 2.9)
