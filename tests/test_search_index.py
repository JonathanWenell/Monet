"""Only disposable caches and state files. Never touch the desktop index."""
from contextlib import nullcontext
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from linux.share.monet.monet_runtime import search_index as search


@unittest.skipUnless(hasattr(os, 'pidfd_open'), "needs Linux process descriptors")
class CopyWatch(unittest.TestCase):
    def test_change_during_copy_stops_and_reaps_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            index = Path(tmp) / 'index'
            request = Path(tmp) / 'request'
            staged = Path(tmp) / 'staged'
            writer = Path(tmp) / 'writer.py'
            # Truncation alone wakes inotify. Use one same-size write so the
            # watcher cannot kill the fixture between truncation and the edit.
            writer.write_text(
                "import os, pathlib, sys, time\n"
                "pathlib.Path(sys.argv[3]).write_text(str(os.getpid()))\n"
                "with open(sys.argv[2], 'r+b', buffering=0) as f:\n"
                "    f.write(b'changed')\n"
                "time.sleep(3)\n")
            index.write_bytes(b'initial')
            request.touch()
            with search.watch_changes(index, request) as events, patch.object(search, '__file__', str(writer)):
                if events is None:
                    self.skipTest("inotify unavailable")
                self.assertFalse(search.compact_copy(index, staged, background=True, events=events))
            self.assertEqual(index.read_bytes(), b'changed')
            with self.assertRaises(ChildProcessError):
                os.waitpid(int(staged.read_text()), os.WNOHANG)


class SearchIndex(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(home / 'data'),
                                     XDG_STATE_HOME=str(home / 'state')))
        self.index, self.request = search.paths()
        self.index.parent.mkdir(parents=True)
        self.original = b'x' * 32768
        self.index.write_bytes(self.original)
        self.lock = self.index.with_name('index-lock')
        self.lock.touch()
        self.enterContext(patch.object(search, 'MIN_SAVING', 8192))
        self.control = self.enterContext(patch.object(search, 'preparation_service'))
        self.ready = self.enterContext(patch.object(search, 'ready'))
        self.measure = self.enterContext(patch.object(search, 'measure', return_value=(4096, 'all tables')))
        self.copy = self.enterContext(patch.object(search, 'compact_copy',
                                     side_effect=lambda _, staged, **kw: staged.write_bytes(b'copy')))

    def offer(self):
        info = search.review()
        self.assertFalse(info['pending'])
        self.assertGreater(info['estimated'], 8192)
        return ['schedule', info['token']]

    def stage(self):
        stage = self.index.parent.with_name(".monet-baloo-stage")
        stage.mkdir(mode=0o700)
        magic = b"\xde\xc0\xef\xbe"
        self.index.write_bytes(bytes(16) + magic + self.original)
        self.lock.write_bytes(magic + bytes(8192))
        # CI may run on tmpfs where FICLONE is unavailable.
        def clone(out, _, fd):
            os.write(out.fileno(), os.pread(fd, os.fstat(fd).st_size, 0))
        self.enterContext(patch.object(search.fcntl, "ioctl", side_effect=clone))
        return stage

    def test_isolation_swaps_verified_cache_and_keeps_search_data(self):
        stage = self.stage()
        original = self.index.read_bytes(), self.lock.read_bytes()
        with search.idle(self.index, both=True) as handles:
            search.migrate_cache(self.index.parent, stage, handles)
        self.assertEqual((self.index.read_bytes(), self.lock.read_bytes()), original)
        self.assertFalse(stage.exists())

    def test_isolation_failure_keeps_originals(self):
        stage = self.stage()
        original = self.index.read_bytes(), self.lock.read_bytes()
        with patch.object(search, "exchange", side_effect=OSError), search.idle(self.index, both=True) as handles:
            with self.assertRaises(OSError):
                search.migrate_cache(self.index.parent, stage, handles)
        self.assertEqual((self.index.read_bytes(), self.lock.read_bytes()), original)
        self.assertEqual(list(stage.iterdir()), [])

    def test_isolation_aborts_on_extra_files_or_unexpected_database(self):
        stage = self.stage()
        extra = self.index.with_name('notes')
        extra.write_bytes(b'keep')
        with search.idle(self.index, both=True) as handles:
            with self.assertRaises(OSError):
                search.migrate_cache(self.index.parent, stage, handles)
        self.assertEqual(extra.read_bytes(), b'keep')
        self.assertEqual(list(stage.iterdir()), [])
        extra.unlink()
        self.lock.write_bytes(b'unknown')
        with search.idle(self.index, both=True) as handles:
            with self.assertRaises(ValueError):
                search.migrate_cache(self.index.parent, stage, handles)
        self.assertEqual(self.lock.read_bytes(), b'unknown')
        self.assertEqual(list(stage.iterdir()), [])

    def schedule(self):
        result = search.change(self.offer())
        self.assertTrue(result['ok'])
        self.assertTrue(result['searchIndex']['pending'])

    def test_no_work_without_request_or_after_cancellation(self):
        search.run()
        self.ready.assert_called_once_with()
        self.control.assert_not_called()
        self.measure.assert_not_called()
        self.schedule()
        self.assertTrue(search.change(['cancel'])['ok'])
        search.run()
        self.copy.assert_not_called()
        self.assertEqual(self.index.read_bytes(), self.original)

    def prepare(self):
        self.schedule()
        folder = search.preparation(self.index, self.request.stat())
        search.prepare()
        self.assertEqual(self.index.read_bytes(), self.original)
        self.assertTrue(self.request.is_file())
        self.assertTrue((folder / "snapshot").is_file())
        return folder

    def test_prepared_snapshot_is_published_before_search_starts(self):
        folder = self.prepare()
        marker = self.request.stat().st_ino
        self.assertTrue(search.change(['schedule', self.request.read_text()])['ok'])
        self.assertEqual(marker, self.request.stat().st_ino)
        self.control.assert_called_once_with('restart')
        def verify():
            self.assertEqual(self.index.read_bytes(), b'copy')
            self.assertFalse(self.request.exists())
            with search.idle(self.index):
                pass  # The data and lock file are already available.
        self.ready.side_effect = verify
        with patch.object(search.shutil, 'disk_usage') as disk:
            disk.return_value.free = 1024  # No need to reserve the same space twice.
            search.run()
        self.ready.assert_called_once_with()
        self.assertFalse(folder.exists())
        self.copy.assert_called_once()

    def test_cancel_discards_only_its_own_snapshot(self):
        folder = self.prepare()
        other = self.index.parent / '.monet-prepare-other'
        other.mkdir()
        self.assertTrue(search.change(['cancel'])['ok'])
        self.control.assert_called_with('stop')
        self.assertFalse(folder.exists())
        self.assertTrue(other.is_dir())
        search.run()
        self.assertEqual(self.index.read_bytes(), self.original)

    def test_cancel_during_preparation_cannot_leave_a_pending_copy(self):
        self.schedule()
        def cancel(_, staged, **kwargs):
            staged.write_bytes(b'copy')
            self.assertTrue(search.change(['cancel'])['ok'])
        self.copy.side_effect = cancel
        search.main(search.prepare)
        self.assertFalse(self.request.exists())
        self.assertEqual(self.index.read_bytes(), self.original)
        self.assertFalse(list(self.index.parent.glob('.monet-*')))

    def test_new_index_contents_or_changed_copy_require_fresh_snapshot(self):
        for damage in ('source', 'snapshot', 'receipt'):
            with self.subTest(damage=damage):
                self.index.write_bytes(self.original)
                self.copy.side_effect = lambda _, dest, **kw: dest.write_bytes(b'old')
                folder = self.prepare()
                if damage == 'source':
                    self.index.write_bytes(b'y' * len(self.original))
                elif damage == 'snapshot':
                    (folder / 'baloo/index').write_bytes(b'bad')
                else:
                    (folder / 'snapshot').write_bytes(b'incomplete')
                self.copy.side_effect = lambda _, dest: dest.write_bytes(b'new')
                search.run()
                self.assertEqual(self.index.read_bytes(), b'new')
                self.assertFalse(folder.exists())

    def test_preparation_abandons_a_moving_source_and_keeps_offline_request(self):
        self.schedule()
        def changing(src, dest, **kwargs):
            dest.write_bytes(b'old')
            src.write_bytes(b'y' * len(self.original))
        self.copy.side_effect = changing
        search.prepare()
        self.assertTrue(self.request.exists())
        self.assertFalse(list(self.index.parent.glob('.monet-*')))
        self.assertEqual(self.index.read_bytes(), b'y' * len(self.original))

    def watch(self, edit):
        self.enterContext(patch.object(search, 'watch_changes', side_effect=lambda *_: nullcontext(5)))
        self.enterContext(patch.object(search, 'wait_for_change', side_effect=edit))
        return self.enterContext(patch.object(search.time, 'sleep'))

    def test_change_after_preparation_refreshes_once_and_coalesces_followup_edits(self):
        self.schedule()
        folder = search.preparation(self.index, self.request.stat())
        def edit(_):
            self.assertTrue((folder / 'snapshot').is_file())
            self.index.write_bytes(b'y' * len(self.original))
        delay = self.watch(edit)
        def burst(_):
            self.assertFalse(folder.exists())
            if delay.call_count == 1:
                self.index.write_bytes(b'z' * len(self.original))
        delay.side_effect = burst
        self.copy.side_effect = lambda src, dest, **kw: dest.write_bytes(src.read_bytes()[:8])
        search.prepare(refresh=True)
        self.assertEqual(delay.call_count, 2)
        self.assertEqual(self.copy.call_count, 2)
        self.assertEqual(self.index.read_bytes(), b'z' * len(self.original))
        search.run()
        self.assertEqual(self.index.read_bytes(), b'z' * 8)
        self.assertEqual(self.copy.call_count, 2)
        self.assertFalse(folder.exists())

    def test_edits_during_both_copies_stop_after_one_retry(self):
        self.schedule()
        delay = self.watch(lambda _: self.fail("no usable copy to wait on"))
        def edit(src, dest, **kw):
            dest.write_bytes(b'partial')
            src.write_bytes(bytes([self.copy.call_count]) * len(self.original))
            return False
        self.copy.side_effect = edit
        search.prepare(refresh=True)
        delay.assert_called_once_with(search.QUIET_SECONDS)
        self.assertEqual(self.copy.call_count, 2)
        self.assertTrue(self.request.is_file())
        self.assertFalse(list(self.index.parent.glob('.monet-*')))

    def test_continuous_writes_stop_the_refresh_without_losing_the_request(self):
        self.schedule()
        delay = self.watch(lambda _: self.index.write_bytes(b'y' * len(self.original)))
        delay.side_effect = lambda _: self.index.write_bytes(bytes([delay.call_count]) * len(self.original))
        search.prepare(refresh=True)
        self.assertEqual(delay.call_count, 6)
        self.copy.assert_called_once()
        self.assertTrue(self.request.is_file())
        self.assertFalse(list(self.index.parent.glob('.monet-*')))

    def test_cancellation_and_reschedule_during_quiet_period_cannot_revive_old_work(self):
        self.schedule()
        delay = self.watch(lambda _: self.index.write_bytes(b'y' * len(self.original)))
        def replace(_):
            self.assertTrue(search.change(['cancel'])['ok'])
            self.schedule()
        delay.side_effect = replace
        search.prepare(refresh=True)
        self.copy.assert_called_once()
        self.assertTrue(self.request.is_file())
        self.assertFalse(list(self.index.parent.glob('.monet-*')))

    def test_watch_unavailable_still_prepares_once(self):
        self.schedule()
        with patch.object(search, 'watch_changes', return_value=nullcontext(None)):
            search.prepare(refresh=True)
        search.run()
        self.copy.assert_called_once()
        self.assertEqual(self.index.read_bytes(), b'copy')

    def test_prepared_lock_link_is_rejected_before_another_baloo_probe(self):
        folder = self.prepare()
        other = self.index.parent / 'other'
        other.write_bytes(b'keep')
        (folder / 'baloo/index-lock').symlink_to(other)
        self.measure.reset_mock()
        self.copy.side_effect = lambda _, dest: dest.write_bytes(b'new')
        search.run()
        self.assertEqual(other.read_bytes(), b'keep')
        self.assertFalse(any(folder in call.args[0].parents for call in self.measure.call_args_list))
        self.assertEqual(self.index.read_bytes(), b'new')

    def test_busy_or_rebuilt_index_cannot_be_replaced_by_a_prepared_copy(self):
        for mode in ('busy', 'rebuilt'):
            with self.subTest(mode=mode):
                folder = self.prepare()
                if mode == 'rebuilt':
                    new = self.index.with_name('new')
                    new.write_bytes(self.original)
                    new.replace(self.index)
                    search.run()
                else:
                    with self.lock.open('rb'):
                        search.main()
                self.assertEqual(self.index.read_bytes(), self.original)
                self.assertFalse(folder.exists())
                self.assertFalse(self.request.exists())

    def test_timed_out_offline_copy_leaves_no_partial_file(self):
        self.schedule()
        def slow(src, dest):
            dest.write_bytes(b'partial')
            raise subprocess.TimeoutExpired('copy', 15)
        self.copy.side_effect = slow
        search.main()
        self.ready.assert_called_once_with()
        self.assertTrue(search.review()['skipped'])
        self.assertFalse(list(self.index.parent.glob('.monet-*')))
        self.assertEqual(self.index.read_bytes(), self.original)

    def test_small_sparse_and_already_compact_indexes_are_skipped(self):
        self.measure.return_value = (31000, 'all tables')
        self.assertNotIn('token', search.review())
        self.measure.reset_mock()
        self.index.write_bytes(b'x')
        with self.index.open('ab') as out:
            out.truncate(1024**3)
        self.assertNotIn('token', search.review())
        self.measure.assert_not_called()

    def test_space_is_rechecked_before_writing(self):
        self.schedule()
        with patch.object(search.shutil, 'disk_usage') as disk:
            disk.return_value.free = 1024
            search.main()
            self.assertNotIn('token', search.review())
        self.copy.assert_not_called()
        self.assertTrue(search.review()['skipped'])

    def test_rebuilt_index_requires_another_review(self):
        command = self.offer()
        for scheduled in (False, True):
            if scheduled:
                self.schedule()
            new = self.index.with_name('rebuilt')
            new.write_bytes(self.original)
            new.replace(self.index)
            if scheduled:
                search.run()
                self.copy.assert_not_called()
            else:
                self.assertFalse(search.change(command)['ok'])
                self.assertFalse(self.request.exists())

    def test_symlinks_and_multiple_links_cannot_be_scheduled(self):
        for path in (self.index, self.lock):
            other = path.with_suffix('.other')
            path.rename(other)
            path.symlink_to(other)
            self.assertNotIn('token', search.review())
            path.unlink()
            path.hardlink_to(other)
            self.assertNotIn('token', search.review())
            other.unlink()

    def test_open_index_or_lock_refuses_swap_and_consumes_request(self):
        for target in (self.index, self.lock):
            self.schedule()
            with target.open('rb'):
                search.main()
            search.run()
            self.assertTrue(search.review()['skipped'])
            self.assertEqual(self.index.read_bytes(), self.original)
        self.copy.assert_not_called()

    def test_failed_or_changed_copy_never_publishes(self):
        for damage in ('changed', 'tables', 'oversize', 'full', 'reader'):
            with self.subTest(damage=damage):
                self.index.write_bytes(self.original)
                self.measure.return_value = (4096, 'all tables')
                self.schedule()
                def copy(src, dest):
                    dest.write_bytes(self.original if damage == 'oversize' else b'compact')
                    if damage == 'changed':
                        src.write_bytes(b'updated')
                    if damage == 'tables':
                        self.measure.return_value = (4096, 'incomplete')
                    if damage == 'full':
                        raise OSError('disk full')
                    if damage == 'reader':
                        self.enterContext(src.open('rb'))
                self.copy.side_effect = copy
                search.main()
                self.assertEqual(self.index.read_bytes(), b'updated' if damage == 'changed' else self.original)
                self.assertFalse(self.request.exists())
                self.assertEqual(list(self.index.parent.glob('.monet-*')), [])
        self.assertEqual(self.copy.call_count, 5)

    def test_validated_copy_is_installed_once_and_lock_is_kept(self):
        self.schedule()
        lock_id = self.lock.stat().st_ino
        search.run()
        search.run()
        self.copy.assert_called_once()
        self.assertEqual(self.index.read_bytes(), b'copy')
        self.assertEqual(self.lock.stat().st_ino, lock_id)
        self.assertFalse(self.request.exists())
        self.assertFalse(self.request.with_suffix('.skipped').exists())


class Measurement(unittest.TestCase):
    def test_preparation_never_blocks_settings_on_the_service(self):
        with patch.object(search.subprocess, 'run', side_effect=subprocess.TimeoutExpired('systemctl', 1)) as command:
            for action in ('restart', 'stop'):
                search.preparation_service(action)
                self.assertEqual(command.call_args.args[0], ['systemctl', '--user', '--no-block', action,
                                                            'monet-search-prepare.service'])
                self.assertLessEqual(command.call_args.kwargs['timeout'], 1)

    def test_requires_known_tables_and_c_locale(self):
        index = Path('/sandbox/data/baloo/index')
        tables = 'PostingDB: 123 MiB\nIdTree: 1 MiB\nIdFileName: 25 MiB\nDocTerms: 48 MiB\n'
        with patch.object(search.subprocess, 'run') as command:
            command.return_value.stdout = 'File Size: 9 GiB\nUsed:      1.25 GiB\n\n' + tables
            used, signature = search.measure(index)
            self.assertEqual(used, 1280 * 1024**2)
            self.assertIn(tables, signature)
            env = command.call_args.kwargs['env']
            self.assertEqual(env['XDG_DATA_HOME'], '/sandbox/data')
            self.assertEqual(env['LC_ALL'], 'C')
            self.assertEqual(env['DBUS_SESSION_BUS_ADDRESS'], 'unix:path=/nonexistent')
            command.return_value.stdout = 'Used: 1 MiB\n'
            with self.assertRaises(ValueError):
                search.measure(index)
            command.side_effect = subprocess.TimeoutExpired('balooctl6', 3)
            with self.assertRaises(subprocess.TimeoutExpired):
                search.measure(index)
