"""Window controls remain reachable without reserving the whole top edge."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('kwin_wayland') and shutil.which('plasmashell')
                    and importlib.util.find_spec('PySide6'),'requires native Qt/Plasma runtime')
class NotchSafeArea(unittest.TestCase):
    def exercise(self,scale,height,x11=False):
        with tempfile.TemporaryDirectory(prefix='monet-notch-safe-') as folder:
            result=subprocess.run([sys.executable,str(ROOT/'tests/fixtures/notch-compact-wayland.py'),
                folder,'--scale',str(scale),'--height',str(height),'--safe-area']+(['--x11'] if x11 else []),
                cwd=ROOT,capture_output=True,text=True,timeout=75)
            if os.environ.get('MONET_NOTCH_SAFE_EVIDENCE'):
                shutil.copytree(folder,Path(os.environ['MONET_NOTCH_SAFE_EVIDENCE'])/self._testMethodName,dirs_exist_ok=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_native_placement_and_app_controls(self):
        self.exercise(1,25)

    def test_mixed_scaling_and_transparent_panel_margins(self):
        self.exercise(1.5,64)

    def test_xwayland_controls_and_maximize_restore(self):
        self.exercise(1,32,x11=True)
