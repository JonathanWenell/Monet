"""Private X11 rendering fixtures and interrupted Fusion observations."""
import importlib.util
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from tests import test_fusion_startup_benchmark


tool = Path(__file__).resolve().parents[1] / 'tools/bench-fusion-repaint.py'
spec = importlib.util.spec_from_file_location('fusion_repaint', tool)
obs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(obs)


class Timeline(unittest.TestCase):
    def row(self, ms, state, width=1000):
        return dict(ms=ms, state=state, width=width, height=800)

    def test_isolated_and_repeated_dark_samples_are_separate(self):
        rows = [self.row(t * 50, v) for t, v in enumerate(
            ('lit', 'canvas_dark', 'canvas_dark', 'lit', 'both_dark', 'lit', 'canvas_dark'))]
        result = obs.summarize(rows)
        self.assertEqual(result['counts'], dict(lit=3, canvas_dark=3, both_dark=1))
        self.assertEqual(result['max_gap_ms'], 50)
        self.assertEqual(result['spans'], [
            dict(state='canvas_dark', samples=2, start_ms=50, last_ms=100, next_lit_ms=150),
            dict(state='both_dark', samples=1, start_ms=200, last_ms=200, next_lit_ms=250),
            dict(state='canvas_dark', samples=1, start_ms=300, last_ms=300, next_lit_ms=None),
        ])

    def test_never_infer_recovery_through_gaps_resize_or_mixed_samples(self):
        for other in (self.row(500, 'lit'), self.row(100, 'lit', 900), self.row(100, 'mixed'),
                      self.row(100, 'both_dark'), dict(ms=100, state='background')):
            with self.subTest(other=other):
                result = obs.summarize([self.row(0, 'canvas_dark'), other, self.row(550, 'lit')])
                self.assertIsNone(result['spans'][0]['next_lit_ms'])


@unittest.skipUnless(importlib.util.find_spec('PIL'), 'Requires Pillow')
class Display(unittest.TestCase):
    def setUp(self):
        case = test_fusion_startup_benchmark.Display()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.d = case.connection
        self.window = case.fixture.design
        self.root = case.fixture.root
        self.identities = self.enterContext(patch.dict(obs.startup, owners=lambda: case.owner))
        self.active(self.window)
        process, w = obs.identify(self.d)
        self.expected = process, w.id

    def active(self, window):
        from Xlib import Xatom
        self.root.change_property(self.d.intern_atom('_NET_ACTIVE_WINDOW'), Xatom.WINDOW, 32, [window.id])
        self.d.sync()

    def fill(self, colour, top=0, height=800):
        gc = self.window.create_gc(foreground=colour)
        self.window.fill_rectangle(gc, 0, top, 1000, height)
        gc.free()
        self.d.sync()

    def read(self):
        return obs.sample(self.d, self.expected)['state']

    def test_real_window_toolbar_canvas_full_and_partial(self):
        self.fill(0xffffff)
        self.assertEqual(self.read(), 'lit')
        self.fill(0, 130)
        self.assertEqual(self.read(), 'canvas_dark')
        self.fill(0x0000fe, 330, 200)
        self.assertEqual(self.read(), 'mixed')
        self.fill(0x0f0f0f)
        self.assertEqual(self.read(), 'both_dark')
        self.fill(0x100000)
        self.assertEqual(self.read(), 'lit')

    def test_no_pixel_requests_while_hidden_clipped_or_in_background(self):
        with patch.object(obs, 'bands', side_effect=AssertionError):
            self.active(self.root)
            self.assertEqual(self.read(), 'background')
            self.active(self.window)
            self.window.configure(x=-10)
            self.assertEqual(self.read(), 'clipped')
            self.window.unmap()
            self.assertEqual(self.read(), 'hidden')

    def test_reject_changed_process_unverified_window_or_multiple_editors(self):
        with patch.object(obs, 'bands', side_effect=AssertionError):
            for processes in (set(), {(os.getpid(), 2)}, {(1, 1)}, {(os.getpid(), 1), (12, 1)}):
                with patch.dict(obs.startup, owners=lambda: processes), self.assertRaises(ValueError):
                    self.read()
            self.window.delete_property(self.d.intern_atom('_KDE_NET_WM_DESKTOP_FILE'))
            with self.assertRaises(ValueError):
                self.read()

    def test_mid_sample_changes_are_unknown(self):
        def changed(*args):
            self.window.configure(width=870)
            return 'both_dark'

        with patch.object(obs, 'bands', side_effect=changed):
            self.assertEqual(self.read(), 'changed')
        with patch.object(obs, 'bands', side_effect=lambda *a: self.window.destroy()):
            self.assertEqual(self.read(), 'changed')

    def test_report_contains_only_timings_dimensions_and_categories(self):
        self.window.set_wm_name('private title')
        self.fill(0)
        stream = io.StringIO()
        with patch.object(obs.time, 'clock_gettime', side_effect=[0, .1, .2, 1]):
            result = obs.observe(self.d, 1, stream)
        self.assertEqual(json.loads(stream.getvalue()),
                         dict(state='both_dark', width=1000, height=800, ms=200, read_ms=100))
        self.assertEqual(result['counts'], {'both_dark': 1})
        self.assertNotIn('private', json.dumps(result))
        self.assertNotIn(str(self.window.id), json.dumps(result))

    def test_all_ineligible_is_not_a_pass(self):
        self.window.unmap()
        with (patch.object(obs.time, 'clock_gettime', side_effect=[0, .1, .2, 1]),
              self.assertRaisesRegex(ValueError, 'No eligible')):
            obs.observe(self.d, 1, io.StringIO())

    def test_comparison_distinguishes_two_lit_views_without_recording_pixels(self):
        self.window.set_wm_name('private title')
        self.fill(0x82c884)
        reference = obs.CanvasReference()
        def capture():
            return obs.sample(self.d, self.expected, reference)
        self.assertEqual(capture()['canvas'], 'reference')
        self.fill(0, 130)
        self.assertEqual(capture()['canvas'], 'different')
        self.fill(0xffffff, 130)
        self.assertEqual(capture(), dict(state='lit', width=1000, height=800, canvas='different'))
        self.fill(0x82c884)
        self.fill(0xabcdef, 32, 30)  # Only the toolbar changed.
        self.assertEqual(capture(), dict(state='lit', width=1000, height=800, canvas='same'))
        stream = io.StringIO()
        with patch.object(obs.time, 'clock_gettime', side_effect=[0, .1, .2, .4, .45, 1]):
            result = obs.observe(self.d, 1, stream, compare_canvas=True)
        self.assertEqual(result['canvas_counts'], {'reference': 1, 'same': 1})
        for line in stream.getvalue().splitlines():
            self.assertEqual(set(json.loads(line)), {'state', 'width', 'height', 'ms', 'read_ms', 'canvas'})
        self.assertNotIn('private', stream.getvalue() + json.dumps(result))

    def test_reference_requires_a_lit_verified_view_and_the_same_size(self):
        reference = obs.CanvasReference()
        def capture():
            return obs.sample(self.d, self.expected, reference)
        self.fill(0)
        self.assertNotIn('canvas', capture())
        self.fill(0xffffff)
        self.active(self.root)
        self.assertEqual(capture(), {'state': 'background'})
        self.active(self.window)
        with patch.object(obs, 'surface', side_effect=[(1000, 800, 0, 0), 'hidden']):
            self.assertEqual(capture(), {'state': 'changed'})
        self.assertEqual(capture()['canvas'], 'reference')
        self.window.configure(width=870)
        self.fill(0xffffff)
        self.assertEqual(capture()['canvas'], 'other_size')
        self.window.configure(width=1000)
        self.fill(0xffffff)
        self.assertEqual(capture()['canvas'], 'same')

    def test_dark_only_comparison_retains_trace_without_a_reference(self):
        self.fill(0)
        stream = io.StringIO()
        with (patch.object(obs.time, 'clock_gettime', side_effect=[0, .1, .2, 1]),
              self.assertRaisesRegex(ValueError, 'No lit')):
            obs.observe(self.d, 1, stream, compare_canvas=True)
        self.assertEqual(json.loads(stream.getvalue())['state'], 'both_dark')
