"""Reproducible sample ordering, counter deltas and private historical timings."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest

from tools import bench_activity as activity


ROOT = Path(__file__).resolve().parents[1]
history = runpy.run_path(str(ROOT / 'tools/bench-session-history.py'))


class BenchSession(unittest.TestCase):
    def test_equal_leads_for_pairs_and_three_way_runs(self):
        for variants in [('release', 'candidate'), ('release', 'candidate', 'native')]:
            runs = [activity.run_order(variants, i) for i in range(6)]
            for name in variants:
                self.assertEqual(sum(run[0] == name for run in runs), 6 // len(variants))
                self.assertTrue(all(run.count(name) == 1 for run in runs))

    def test_idle_uses_ticks_and_storage_bytes_including_reaped_children(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            task = proc / '99'
            task.mkdir()
            fields = ['S'] + ['0'] * 10 + ['5', '7', '11', '13'] + ['0'] * 4 + ['123']
            (task / 'stat').write_text('99 (app ) title) ' + ' '.join(fields))
            (task / 'io').write_text('rchar: 8192\nwchar: 4096\nread_bytes: 0\nwrite_bytes: 512\n')
            self.assertEqual(activity.counters(99, proc)[1:], (123, 36, 0, 512))
        got = activity.interval((1, 123, 36, 0, 512), (3, 123, 86, 512, 512), 100)
        self.assertEqual(got, dict(seconds=2, cpu_percent=25, read_bytes=512, write_bytes=0))

    def test_idle_rejects_recycled_pids_clock_and_counters(self):
        first = (1, 100, 4, 20, 1)
        for last in [first, (2, 101, 5, 23, 1), (2, 100, 5, 1, 2)]:
            with self.assertRaises(ValueError):
                activity.interval(first, last, 100)

    def test_login_needs_unambiguous_ordered_markers_in_one_boot(self):
        start = dict(_BOOT_ID='a', __MONOTONIC_TIMESTAMP='100')
        end = dict(_BOOT_ID='a', __MONOTONIC_TIMESTAMP='2101')
        pair = history['session_delay']
        self.assertEqual(pair([start], [end]), dict(session_ms=2.001))
        self.assertIsNone(pair([start], [dict(end, _BOOT_ID='b')]))
        self.assertIsNone(pair([end], [start]))
        self.assertIsNone(pair([start], [end, end]))
        self.assertIsNone(pair([], [end]))

    def test_fusion_requires_all_completion_phases_and_ignores_start_messages(self):
        markers = [b'(total 7.3s diff 1.2s) PERF: initializeGUI2 1.2 END.',
                   b'(total 8.0s diff 0.7s) PERF: finishingSetup 0.7 END.',
                   b'(total 9.0s diff 1.0s) PERF: StartupCompleteTask 1 END.']
        parse = history['startup_times']
        self.assertEqual(parse([b'PERF: StartupCompleteTask START.', *markers])['StartupCompleteTask_ms'], 9000)
        self.assertIsNone(parse(markers[:2]))
        self.assertIsNone(parse(markers[::-1]))
        self.assertIsNone(parse([*markers[:2], markers[2].replace(b'9.0', b'6.0')]))

    def test_fusion_aliases_count_once_and_user_data_stays_out_of_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            logs = root / 'drive_c/users/user/AppData/Local/Autodesk/Autodesk Fusion 360/secret/logs'
            logs.mkdir(parents=True)
            (root / 'drive_c/users/alias').symlink_to(root / 'drive_c/users/user')
            (logs / 'private.log').write_text(''.join(
                f'private (total {i}.0s diff 1s) PERF: {phase} 1 END.\n'
                for i, phase in enumerate(history['PHASES'], 1)))
            result = history['summary'](history['fusion_history'](root, 5))
            self.assertEqual(result['count'], 1)
            self.assertNotIn('private', json.dumps(result))
            self.assertNotIn('secret', json.dumps(result))

    def test_staged_launchers_find_their_checked_modules(self):
        bench = runpy.run_path(str(ROOT / 'tools/bench-app-readiness.py'))
        with tempfile.TemporaryDirectory() as tmp:
            helpers = bench['stage'](Path(tmp) / 'candidate', installed_layout=True)
            for name in ('settings', 'store', 'games'):
                command = helpers / ('monet-' + name)
                self.assertEqual(command.read_bytes(), (ROOT / 'linux/launchers' / command.name).read_bytes())
                module = bench['app_source'](command)
                self.assertEqual(module, helpers / ('monet_' + name + '.py'))
                self.assertTrue(list((helpers / '__pycache__').glob(module.stem + '.*.pyc')))
