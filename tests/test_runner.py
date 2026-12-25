"""Cancelled Linux checks must leave neither a worker nor a private desktop."""
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import unittest


if sys.platform == "linux":
    class RunnerCleanup(unittest.TestCase):
        def test_termination_reaps_worker_and_private_session(self):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                runner = root / "tools/test.py"
                runner.parent.mkdir()
                shutil.copyfile(Path(__file__).resolve().parents[1] / "tools/test.py", runner)
                (root / "waiting.py").write_text("""
import os, time, unittest
class Busy(unittest.TestCase):
    def test_wait(self):
        print(os.getpid(), os.environ['HOME'], flush=True)
        time.sleep(20)
""")
                with subprocess.Popen([sys.executable, str(runner), "waiting"], env=dict(os.environ, TMPDIR=folder),
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as job:
                    try:
                        self.assertTrue(select.select([job.stdout], [], [], 10)[0])
                        line = job.stdout.readline()
                        self.assertTrue(line, "Worker failed to start")
                        pid, home = line.strip().split(" ", 1)
                        profile = Path(home).parent
                        self.assertTrue((profile / "runtime/bus").is_socket())
                        job.terminate()
                        self.assertEqual(job.wait(timeout=10), 143)
                        self.assertFalse(Path("/proc", pid).exists())
                        self.assertFalse(profile.exists())
                        self.assertFalse(list(root.glob("monet-results-*")))
                    finally:
                        if job.poll() is None:
                            job.terminate()
