"""The real top panel, including theme padding, must deliver compact button clicks."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
NATIVE=(shutil.which('kwin_wayland') and shutil.which('plasmashell')
        and importlib.util.find_spec('PySide6'))


@unittest.skipUnless(NATIVE, 'requires the native Qt/Plasma test runtime')
class CompactPanel(unittest.TestCase):
    def exercise(self, scale, height, hover, overlap=False, quick=False, dismiss=False, side_controls=False, temporary_hide=False):
        with tempfile.TemporaryDirectory(prefix='monet-compact-panel-') as folder:
            args=[sys.executable,str(ROOT/'tests/fixtures/notch-compact-wayland.py'),folder,
                  '--scale',str(scale),'--height',str(height)]
            if hover:args.append('--hover')
            if overlap:args.extend(['--overlap','--steady','--edge'])
            if quick:args.append('--quick')
            if dismiss:args.append('--dismiss')
            if side_controls:args.append('--side-controls')
            if temporary_hide:args.append('--temporary-hide')
            result=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=100 if side_controls or temporary_hide else 70)
            if os.environ.get('MONET_NOTCH_PANEL_EVIDENCE'):
                shutil.copytree(folder,Path(os.environ['MONET_NOTCH_PANEL_EVIDENCE'])/self._testMethodName,dirs_exist_ok=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_theme_padding_and_repeated_tooltip_clicks(self):
        self.exercise(1,25,False,dismiss=True)

    def test_fractional_scale_tall_panel_and_hover_opening(self):
        self.exercise(1.5,64,True,dismiss=True)

    def test_quick_clicks_over_a_window_after_notch_growth(self):
        self.exercise(1.5,44,False,overlap=True,quick=True)

    def test_hover_title_bars_leave_resized_controls_clickable(self):
        self.exercise(1,44,False,overlap=True)

    def test_user_display_scale_keeps_maximized_apps_edge_to_edge(self):
        self.exercise(1.9,44,False,overlap=True,quick=True)

    def test_title_controls_work_on_both_sides_of_the_notch(self):
        self.exercise(1,44,False,overlap=True,quick=True,side_controls=True)

    def test_title_controls_at_user_display_scale(self):
        self.exercise(1.9,44,False,overlap=True,quick=True,side_controls=True)

    def test_temporary_hide_unmaps_restores_and_keeps_apps_full_height(self):
        self.exercise(1,44,False,overlap=True,dismiss=True,temporary_hide=True)
