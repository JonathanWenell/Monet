"""Real filesystem events keep the Store quiet without losing worker recovery."""
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from tests.test_store_downloads import APP, jobs

try:
    from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
    from PySide6.QtGui import QGuiApplication
    QT = True
except ImportError:
    QT = False


@unittest.skipUnless(QT and os.name != "nt", "native Qt/Linux queue observer")
class QueueObserver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    @staticmethod
    def wait(ms):
        # Let Python queue readers run during the actual Qt event loop.
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="monet-store-observer-")
        self.queue = jobs.Queue(Path(self.tmp.name) / "store")
        self.observer = jobs.watch_queue(self.queue)
        self.changes, self.problems = [], []
        self.observer.changed.connect(self.changes.append)
        self.observer.problem.connect(self.problems.append)
        self.wait(180)

    def tearDown(self):
        self.observer.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.tmp.cleanup()

    def test_an_idle_store_does_not_keep_reading_or_locking_its_queue(self):
        self.assertFalse(self.observer.timer.isActive())
        self.assertIn(str(self.queue.folder), self.observer.watcher.directories())
        with patch.object(self.queue, "recover", wraps=self.queue.recover) as recover, \
                patch.object(self.queue, "read", wraps=self.queue.read) as read:
            self.wait(1700)
            (self.queue.folder.parent / "unrelated-state").write_text("changed")
            self.wait(180)
            recover.assert_not_called()
            read.assert_not_called()
        self.assertEqual(self.problems, [])

    def test_slow_read_is_off_thread_and_a_submission_during_it_is_not_lost(self):
        release = threading.Event()
        reader, beats = [], []
        original = self.queue.recover

        def delayed():
            snapshot = original()
            reader.append(threading.get_ident())
            if len(reader) == 1:
                release.wait(2)
            return snapshot

        timer = QTimer(self.observer)
        timer.timeout.connect(lambda: beats.append(True))
        timer.start(10)
        with patch.object(self.queue, "recover", side_effect=delayed):
            try:
                self.observer.poll()
                self.wait(120)
                self.assertEqual(len(reader), 1)
                self.assertNotEqual(reader[0], threading.get_ident())
                self.assertGreater(len(beats), 2)
                job = self.queue.submit(APP, "install")
                for _ in range(10):
                    self.observer.poll()
                self.wait(100)
                self.assertEqual(len(reader), 1)
            finally:
                release.set()
            self.wait(220)
        self.assertEqual(self.observer.items, [job])
        self.assertEqual(len(reader), 2)

    def test_external_atomic_updates_wake_it_without_multiplying_active_polls(self):
        with self.queue.lock("worker"):
            job = self.queue.submit(APP, "install")
            self.wait(180)
            self.assertEqual(self.observer.items[0]["state"], "queued")
            self.assertEqual(self.observer.timer.interval(), 750)
            self.assertTrue(self.observer.timer.isActive())
            with patch.object(self.queue, "recover", wraps=self.queue.recover) as recover:
                for n in range(15):
                    self.queue.update(job["token"], state="running", progress=n / 20)
                self.wait(850)
                self.assertLessEqual(recover.call_count, 2)
                self.assertEqual(self.observer.items[0]["progress"], .7)
            self.queue.update(job["token"], state="done", progress=1)
            self.wait(850)
        self.assertEqual(self.observer.items[0]["state"], "done")
        self.assertFalse(self.observer.timer.isActive())
        self.assertEqual(sum(rows[0]["state"] == "done" for rows in self.changes), 1)

    def test_worker_lock_loss_is_detected_without_a_new_file_event(self):
        with self.queue.lock("worker"):
            job = self.queue.submit(APP, "install")
            self.queue.update(job["token"], state="running")
            self.wait(1000)
            self.assertEqual(self.observer.items[0]["state"], "running")
        # Releasing the native flock is all that happens when the worker dies.
        self.wait(900)
        self.assertEqual(self.observer.items[0]["state"], "interrupted")
        self.assertFalse(self.observer.timer.isActive())

    def test_a_removed_directory_is_rewatched_before_future_submissions(self):
        self.queue.folder.rename(Path(self.tmp.name) / "old-store")
        self.wait(220)
        self.assertTrue(self.queue.folder.is_dir())
        self.assertIn(str(self.queue.folder), self.observer.watcher.directories())
        self.queue.submit(APP, "install")
        self.wait(180)
        self.assertEqual(self.observer.items[0]["id"], APP["id"])

    def test_watch_failure_falls_back_and_returns_to_event_driven_idle(self):
        self.observer.watcher.removePaths(self.observer.watcher.directories())
        with patch.object(self.observer.watcher, "addPath", return_value=False):
            self.observer.poll()
            self.wait(120)
            self.assertTrue(self.observer.timer.isActive())
            self.assertEqual(self.observer.timer.interval(), 30000)
        self.observer.poll()
        self.wait(120)
        self.assertFalse(self.observer.timer.isActive())
        self.assertIn(str(self.queue.folder), self.observer.watcher.directories())

    def test_one_transient_read_failure_does_not_interrupt_browsing(self):
        with patch.object(self.queue, "recover", side_effect=[OSError("temporarily unavailable"), []]) as recover:
            self.observer.poll()
            self.wait(250)
        self.assertEqual(recover.call_count, 2)
        self.assertEqual(self.problems, [])
        self.assertFalse(self.observer.timer.isActive())

    def test_unreadable_active_queue_keeps_last_snapshot_and_backs_off_until_repaired(self):
        job = self.queue.submit(APP, "install")
        self.wait(200)
        self.assertEqual(self.observer.items, [job])
        self.queue.path.write_text("{broken")
        self.observer.poll()
        self.wait(250)
        self.assertEqual(self.observer.timer.interval(), 30000)
        self.assertEqual(self.observer.items, [job])
        self.assertEqual(self.problems, ["storage"])
        self.queue.write([dict(job, state="done")])
        self.wait(220)
        self.assertEqual(self.observer.items[0]["state"], "done")
        self.assertFalse(self.observer.timer.isActive())
        self.assertEqual(self.problems, ["storage", ""])

    def test_unreadable_queue_stays_intact_and_can_recover(self):
        self.queue.path.write_text("{broken")
        self.wait(300)
        self.assertEqual(self.problems, ["storage"])
        self.observer.recheck()
        self.wait(120)
        self.assertEqual(self.problems, ["storage"])
        self.assertEqual(self.queue.path.read_text(), "{broken")
        self.assertEqual(self.observer.timer.interval(), 30000)
        self.queue.write([])
        self.wait(180)
        self.assertFalse(self.observer.failed)
        self.assertEqual(self.problems, ["storage", ""])
        self.assertFalse(self.observer.timer.isActive())

    def test_submission_during_initial_watch_is_not_missed(self):
        self.observer.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.observer = jobs.watch_queue(self.queue)
        original = self.observer.watcher.addPath

        def add_and_submit(path):
            watched = original(path)
            self.queue.submit(APP, "install")
            return watched

        with patch.object(self.observer.watcher, "addPath", side_effect=add_and_submit):
            self.wait(180)
        self.assertEqual(self.observer.items[0]["state"], "queued")
        self.assertTrue(self.observer.timer.isActive())
