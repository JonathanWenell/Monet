"""Abrupt worker loss and real ENOSPC in a disposable, explicitly opted-in tmpfs."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from tests import test_settings_controls_backend as fixtures
restore, work = fixtures.restore, fixtures.work


class RecoveryFailures(unittest.TestCase):
    setUp = fixtures.Restore.setUp
    file = fixtures.Restore.file
    plan = fixtures.Restore.plan

    def wait(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            status = self.jobs.status()
            if status['state'] not in ('running', 'starting'):
                return status
            time.sleep(.02)
        self.jobs.cancel()
        self.fail('Restore worker did not finish')

    def test_killed_worker_keeps_committed_file_cleans_staging_and_retries(self):
        self.file('first.txt', b'first backup')
        self.file('second.txt', b'second backup')
        (self.home / 'first.txt').write_bytes(b'current original')
        plan = self.plan()
        plan['entries'].sort(key=lambda entry: entry['path'])
        work.atomic_json(self.jobs.root / 'request.json', plan)
        marker = self.root / 'ready'
        script = self.root / 'worker.py'
        # Pause at a real fsync boundary after writing the second staging file.
        # All copying, publication, status handling and retry use production code.
        script.write_text('''
import os, signal, stat, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import control_jobs
sync = os.fsync
def barrier(fd):
    sync(fd)
    if stat.S_ISREG(os.fstat(fd).st_mode) and Path('/proc/self/fd/' + str(fd)).resolve().name.startswith('.monet-restore-'):
        jobs = control_jobs.Jobs('restore', sys.argv[2])
        if jobs.status().get('completed') == 1:
            Path(sys.argv[4]).touch()
            signal.pause()
os.fsync = barrier
control_jobs.worker('restore', sys.argv[2], sys.argv[3])
''')
        lock = self.jobs.lock()
        self.jobs.update(state='starting')
        process = subprocess.Popen([sys.executable, str(script), str(Path(work.__file__).parent),
                                    str(self.jobs.root.parent), str(lock.fileno()), str(marker)],
                                   pass_fds=(lock.fileno(),), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        lock.close()
        try:
            deadline = time.monotonic() + 10
            while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(marker.exists(), 'Worker did not reach its second staging-file flush')
            self.assertEqual(self.jobs.status()['state'], 'running')
            process.kill(); process.wait(timeout=5)
            # Reopen as a new Settings process would after logout or a reboot.
            self.jobs = work.Jobs('restore', self.root / 'state')
            self.assertEqual(self.jobs.status()['state'], 'interrupted')
            self.assertFalse(list(self.home.glob('.monet-restore-*')))
            self.assertEqual((self.home / 'first.txt').read_bytes(), b'current original')
            self.assertEqual((self.home / 'first (restored 1).txt').read_bytes(), b'first backup')
            self.assertFalse((self.home / 'second.txt').exists())
            self.jobs.start(self.plan())
            status = self.wait()
            self.assertEqual(status['state'], 'done', status)
            self.assertEqual(status['unchanged'], 1)
            self.assertEqual(status['copied'], 1)
            self.assertEqual((self.home / 'second.txt').read_bytes(), b'second backup')
            self.assertEqual(len(list(self.home.iterdir())), 3)
        finally:
            if process.poll() is None: process.kill()
            process.communicate(timeout=5)

    @unittest.skipUnless(os.environ.get('MONET_TEST_ARCHIVE_TMPFS'), 'opt-in dedicated small container tmpfs')
    def test_real_disk_full_keeps_originals_and_completed_files_then_retries(self):
        root = Path(os.environ['MONET_TEST_ARCHIVE_TMPFS']).resolve(strict=True)
        self.assertEqual(root.stat().st_dev, Path('/dev/shm').stat().st_dev)
        self.assertNotEqual(root.stat().st_dev, Path('/tmp').stat().st_dev)
        fs = os.statvfs(root)
        self.assertLessEqual(fs.f_blocks * fs.f_frsize, 128 * 1024 * 1024)
        with tempfile.TemporaryDirectory(dir=root) as directory:
            target = Path(directory)
            self.home = target / 'home'; self.home.mkdir()
            self.file('first.txt', b'first backup')
            self.file('second.bin', b'x' * (512 * 1024))
            (self.home / 'first.txt').write_bytes(b'current original')
            plan = self.plan()
            plan['entries'].sort(key=lambda entry: entry['path'])
            filler = target / 'space-used-after-preview'
            available = os.statvfs(target).f_bavail * fs.f_frsize
            with filler.open('wb') as stream:
                stream.write(b'x' * (available - 128 * 1024))
            self.jobs.start(plan)
            status = self.wait()
            self.assertEqual(status['state'], 'failed', status)
            self.assertIn('No space left', status['message'])
            self.assertEqual(status['completed'], 1)
            self.assertEqual((self.home / 'first.txt').read_bytes(), b'current original')
            self.assertEqual((self.home / 'first (restored 1).txt').read_bytes(), b'first backup')
            self.assertFalse((self.home / 'second.bin').exists())
            self.assertFalse(list(self.home.glob('.monet-restore-*')))
            filler.unlink()
            self.jobs.start(self.plan())
            status = self.wait()
            self.assertEqual(status['state'], 'done', status)
            self.assertEqual(status['unchanged'], 1)
            self.assertEqual(status['copied'], 1)
            self.assertEqual((self.home / 'second.bin').read_bytes(), b'x' * (512 * 1024))
            self.assertEqual(len(list(self.home.iterdir())), 3)
