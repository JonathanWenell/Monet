"""Download protection uses harmless local fixtures. Never download a live signature set."""
from contextlib import closing, contextmanager
import fcntl
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch, Mock
import zipfile

from linux.share.monet.monet_runtime import download_protection as dp
from tests.test_look import quick_helper

try:
    from linux.share.monet.monet_runtime import download_watch as dw
except ImportError:
    dw = None


class Downloads(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.downloads = self.root / 'Downloads'
        self.db = self.root / 'signatures'
        self.db.mkdir()
        self.downloads.mkdir()
        self.path = self.downloads / 'photo.jpg'
        self.path.write_bytes(b'Benign test')
        self.path.chmod(0o755)
        self.guard = dp.Protection(self.downloads, self.root / 'private', Path('/bin/true'), self.db)
        (self.db / 'main.cvd').touch()
        self.daily()

    def daily(self, age=0):
        epoch = int(time.time()) - age
        header = f'ClamAV-VDB:date:1:2:3:a:b:builder:{epoch}'
        (self.db / 'daily.cld').write_bytes(header.encode().ljust(512))

    def background(self):
        with patch.object(dp.time, 'time_ns', return_value=time.time_ns() + 4_000_000_000):
            return self.guard.scan()

    @staticmethod
    def flagged(scanner, database, batch):
        return {fd: ('blocked', 'Monet.Test') for fd in batch}

    @staticmethod
    def clean(scanner, database, batch):
        return {fd: ('clean', '') for fd in batch}

    @contextmanager
    def scanning(self):
        with (self.guard.state / 'scan.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield lock

    def isolate(self):
        with patch.object(dp, 'verdicts', self.flagged):
            self.assertEqual(self.guard.scan(self.path), 'quarantined')
        self.assertFalse(self.path.exists())
        event, = self.guard.status()['events']
        return event['id']

    @unittest.skipUnless(shutil.which('clamscan'), 'requires ClamAV')
    def test_real_engine_scans_open_files_including_zip_members(self):
        fixture = b'Monet harmless test fixture'
        folder = self.root / 'fixtures'
        folder.mkdir()
        (folder / 'test.ndb').write_text('Monet.Test:0:*:' + fixture.hex() + '\n')
        guard = dp.Protection(self.downloads, self.guard.state, Path(shutil.which('clamscan')), folder)
        direct = self.downloads / '--file with spaces\n<unsafe>.txt'
        direct.write_bytes(fixture)
        with zipfile.ZipFile(self.downloads / 'picture.zip', 'w') as archive:
            archive.writestr('nested/file.txt', fixture)
        # Test containers can disallow user namespaces. Keep the engine and real fds.
        def direct_engine(scanner, database, fds):
            return [str(scanner), '--database=' + str(database)], {f'/proc/self/fd/{fd}': fd for fd in fds}
        engine = dp.sandbox if os.environ.get('MONET_TEST_DOWNLOAD_SANDBOX') == '1' else direct_engine
        with patch.object(dp, 'sandbox', engine), \
                patch.object(dp, 'definitions', return_value=('current', 1, 'local')), \
                patch.object(dp.time, 'time_ns', return_value=time.time_ns() + 4_000_000_000):
            self.assertEqual(guard.scan(), 'detected')
            status = guard.status()
            self.assertEqual(status['count'], 2)
            self.assertEqual(status['incomplete'], 0)
            self.assertTrue(all('Monet.Test' in item['signature'] and '\n' not in item['name']
                                for item in status['events']))
            self.assertEqual(list(self.downloads.iterdir()), [self.path])
            self.assertEqual(guard.scan(self.path), 'clean')

    def test_parser_is_offline_and_receives_only_read_only_sample_descriptors(self):
        command, names = dp.sandbox('/usr/bin/clamscan', self.db, [8, 12])
        self.assertEqual(names, {'/samples/8': 8, '/samples/12': 12})
        self.assertEqual(command[0], '/usr/bin/bwrap')
        self.assertIn('--clearenv', command)
        self.assertIn('--unshare-net', command)
        self.assertIn('--disable-userns', command)
        self.assertEqual(command.count('--ro-bind-fd'), 2)
        self.assertNotIn(str(Path.home()), command)
        self.assertNotIn('--bind', command)

    def test_definition_age_and_engine_health_are_explicit(self):
        self.assertEqual(self.guard.status()['state'], 'inactive')
        self.daily(dp.MAX_AGE + 2)
        self.assertEqual(self.guard.status()['state'], 'stale')
        self.daily(-7200)
        self.assertEqual(self.guard.scan(self.path), 'error')
        (self.db / 'daily.cld').write_bytes(b'invalid')
        self.assertEqual(self.guard.scan(self.path), 'error')
        (self.db / 'daily.cld').unlink()
        self.assertEqual(self.guard.scan(self.path), 'waiting')
        self.guard.scanner = self.root / 'absent'
        self.assertEqual(self.guard.status()['state'], 'missing')

    def test_cache_expires_on_content_or_definitions_change(self):
        with patch.object(dp, 'verdicts', side_effect=lambda s, d, batch: {fd: ('clean', '') for fd in batch}) as scan:
            self.assertEqual(self.guard.scan(self.path), 'clean')
            self.assertEqual(self.guard.scan(self.path), 'clean')
            self.assertEqual(scan.call_count, 1)
            self.path.write_bytes(b'Something else')
            self.assertEqual(self.guard.scan(self.path), 'clean')
            self.daily(5)
            self.assertEqual(self.guard.scan(self.path), 'clean')
            self.daily(dp.MAX_AGE + 10)
            self.assertEqual(self.guard.scan(self.path), 'stale')
            self.assertEqual(scan.call_count, 4)

    def test_cached_launch_during_sweep_rechecks_age_without_loading_another_engine(self):
        with patch.object(dp, 'verdicts', self.clean):
            self.assertEqual(self.guard.scan(self.path), 'clean')
        with self.scanning(), patch.object(dp.time, 'sleep', side_effect=AssertionError), \
                patch.object(dp, 'verdicts', side_effect=AssertionError):
            self.assertEqual(self.guard.scan(), 'busy')
            self.assertEqual(self.guard.scan(self.path), 'clean')
            with patch.object(dp.time, 'time', return_value=time.time() + dp.MAX_AGE + 1):
                self.assertEqual(self.guard.scan(self.path), 'stale')
            with patch.object(dp, 'revision', side_effect=[dp.revision(self.path), None]):
                self.assertEqual(self.guard.scan(self.path), 'changed')
            self.assertEqual(self.guard.scan(self.guard.state / 'checks.sqlite'), 'blocked')
            link = self.root / 'alias'
            link.symlink_to(self.path)
            self.assertEqual(self.guard.scan(link), 'changed')

    def test_cache_misses_stay_serialized_and_recheck_after_waiting(self):
        with patch.object(dp, 'verdicts', self.clean):
            self.assertEqual(self.guard.scan(self.path), 'clean')

        def unlock(delay):
            fcntl.flock(lock, fcntl.LOCK_UN)

        with patch.object(dp, 'verdicts', side_effect=self.clean) as engine:
            self.path.write_bytes(b'changed')
            with self.scanning() as lock, patch.object(dp.time, 'sleep', side_effect=unlock) as wait:
                self.assertEqual(self.guard.scan(self.path), 'clean')
                wait.assert_called_once()
            self.daily(5)
            with self.scanning() as lock, patch.object(dp.time, 'sleep', side_effect=unlock) as wait:
                self.assertEqual(self.guard.scan(self.path), 'clean')
                wait.assert_called_once()
            self.assertEqual(engine.call_count, 2)
            first = dp.definitions(self.db, self.guard.scanner)
            with self.scanning() as lock, patch.object(dp.time, 'sleep', side_effect=unlock) as wait, \
                    patch.object(dp, 'definitions', side_effect=[first, ('waiting', 0, ''), ('waiting', 0, '')]):
                self.assertEqual(self.guard.scan(self.path), 'waiting')
                wait.assert_called_once()
            self.assertEqual(engine.call_count, 2)

    def test_busy_cache_cannot_override_a_denial_or_incomplete_result(self):
        with patch.object(dp, 'verdicts', self.clean):
            self.assertEqual(self.guard.scan(self.path), 'clean')
        with closing(self.guard.connect()) as db:
            db.execute('INSERT INTO denied VALUES(?)', (repr(dp.revision(self.path)),))
            for expected in ('blocked', 'incomplete'):
                with self.scanning() as lock, patch.object(dp.time, 'sleep', side_effect=lambda _: lock.close()) as wait:
                    self.assertEqual(self.guard.scan(self.path), expected)
                    wait.assert_called_once()
                db.execute('DELETE FROM denied')
                db.execute("UPDATE checks SET result='incomplete'")

    def test_failed_cache_commit_cannot_clear_a_previous_detection(self):
        outside = self.root / 'app'
        outside.write_bytes(b'fixture')
        with patch.object(dp, 'verdicts', self.flagged):
            self.assertEqual(self.guard.scan(outside), 'blocked')
        self.daily(10)
        with closing(self.guard.connect()) as db:
            db.execute("""CREATE TRIGGER stop_delete BEFORE DELETE ON denied
                          BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
            with patch.object(dp, 'verdicts', self.clean), self.assertRaises(sqlite3.IntegrityError):
                self.guard.scan(outside)
            self.assertEqual(db.execute('SELECT result FROM checks').fetchall(), [('blocked',)])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM denied').fetchone()[0], 1)
        self.guard.scanner = self.root / 'absent'
        self.assertEqual(self.guard.scan(outside), 'blocked')

    def test_sweep_keeps_batch_limits_and_partial_results_across_cache_pages(self):
        for i in range(260):
            (self.downloads / str(i)).write_text('sample')
        with patch.object(dp, 'verdicts', side_effect=self.clean) as engine:
            for pending in (197, 133, 69, 5, 0):
                self.assertEqual(self.background(), 'current')
                self.assertEqual(self.guard.status()['pending'], pending)
            with closing(self.guard.connect()) as db:
                db.execute("UPDATE checks SET result='incomplete' WHERE rowid IN (1,261)")
            self.assertEqual(self.background(), 'current')
            self.assertEqual(self.guard.status()['incomplete'], 2)
            self.assertEqual(engine.call_count, 5)

    def test_no_false_success_after_timeout_engine_error_encryption_or_size_limit(self):
        for result in (subprocess.CompletedProcess([], 2, b'/samples/8: OK\n'),
                       subprocess.CompletedProcess([], 1, b'/samples/8: OK\n'),
                       subprocess.CompletedProcess([], 0, b''),
                       subprocess.TimeoutExpired('clamscan', 1, output=b'/samples/8: OK\n')):
            with patch.object(subprocess, 'run', side_effect=[result]):
                self.assertEqual(dp.verdicts('scanner', self.db, [8]), {})
        for reason in ('Heuristics.Encrypted.Zip', 'Heuristics.Limits.Exceeded.MaxScanSize'):
            output = f'/samples/8: {reason} FOUND\n'.encode()
            with patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, output)):
                self.assertEqual(dp.verdicts('scanner', self.db, [8])[8][0], 'incomplete')
        with self.path.open('wb') as stream:
            stream.truncate(dp.LIMIT + 1)
        self.assertEqual(self.guard.scan(self.path), 'incomplete')
        self.background()
        self.assertEqual(self.guard.status()['incomplete'], 1)

    def test_quarantine_is_private_and_restore_neither_runs_nor_overwrites(self):
        key = self.isolate()
        payload = self.guard.state / key / 'payload'
        self.assertEqual(stat.S_IMODE(payload.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.guard.state.stat().st_mode), 0o700)
        target = self.downloads / f'{self.path.name}.{key[:8]}.blocked'
        target.write_bytes(b'Existing download')
        with self.assertRaises(FileExistsError):
            self.guard.manage('restore', key)
        self.assertEqual(target.read_bytes(), b'Existing download')
        self.assertTrue(payload.exists())
        target.unlink()
        self.assertTrue(self.guard.manage('restore', key))
        self.assertEqual(target.read_bytes(), b'Benign test')
        self.assertFalse(os.access(target, os.X_OK))
        self.assertEqual(self.guard.status()['count'], 0)
        self.assertFalse(self.guard.manage('delete', key))
        with patch.object(dp, 'verdicts', self.flagged):
            self.assertEqual(self.background(), 'current')
            self.assertTrue(target.exists())
            target.write_bytes(b'Replaced after restore')
            self.assertEqual(self.background(), 'detected')
            self.assertFalse(target.exists())

    def test_delete_requires_a_quarantine_record_and_valid_id(self):
        key = self.isolate()
        for other in ('../payload', key.upper(), '0' * 32):
            self.assertFalse(self.guard.manage('delete', other))
        self.assertTrue(self.guard.manage('delete', key))
        self.assertFalse((self.guard.state / key).exists())
        self.assertFalse(self.guard.manage('restore', key))

    def test_refuses_links_outside_files_cross_device_moves_and_changes_during_check(self):
        linked = self.downloads / 'link'
        linked.symlink_to(self.path)
        self.assertEqual(self.guard.scan(linked), 'changed')
        external = self.root / 'external'
        external.write_bytes(b'external')
        with patch.object(dp, 'verdicts', self.flagged):
            self.assertEqual(self.guard.scan(external), 'blocked')
            self.assertTrue(external.exists())
            os.link(self.path, self.downloads / 'second')
            self.assertEqual(self.guard.scan(self.path), 'blocked')
            self.assertTrue(self.path.exists())
            (self.downloads / 'second').unlink()
            with patch.object(os, 'rename', side_effect=OSError('different volumes')):
                self.assertEqual(self.guard.scan(self.path), 'blocked')
            self.assertTrue(self.path.exists())

        def replace(*args):
            external.replace(self.path)
            return self.flagged(*args)
        self.path.write_bytes(b'new')
        with patch.object(dp, 'verdicts', replace):
            self.assertEqual(self.guard.scan(self.path), 'changed')
        self.assertEqual(self.path.read_bytes(), b'external')
        self.assertEqual(self.guard.status()['count'], 0)

    def test_previous_detection_stays_blocked_during_outage_or_failed_rescan(self):
        other = self.root / 'outside.exe'
        other.write_bytes(b'fixture')
        with patch.object(dp, 'verdicts', self.flagged):
            self.assertEqual(self.guard.scan(other), 'blocked')
        (self.db / 'daily.cld').unlink()
        self.assertEqual(self.guard.scan(other), 'blocked')
        self.daily(3)
        with patch.object(dp, 'verdicts', return_value={}):
            self.assertEqual(self.guard.scan(other), 'blocked')
        with patch.object(dp, 'verdicts', side_effect=lambda s, d, batch: {fd: ('clean', '') for fd in batch}):
            self.assertEqual(self.guard.scan(other), 'clean')
        self.assertEqual(self.guard.scan(other), 'clean')

    def test_sweep_skips_partial_files_links_and_unstable_files_but_checks_new_blocked_names(self):
        (self.downloads / 'browser.crdownload').write_bytes(b'partial')
        (self.downloads / 'other').symlink_to(self.root, target_is_directory=True)
        other = self.downloads / 'fresh.blocked'
        other.write_bytes(b'fixture')
        (self.downloads / '.hidden').write_bytes(b'fixture')
        with patch.object(dp, 'verdicts', self.flagged), patch.object(dp.time, 'time_ns', return_value=0):
            self.guard.scan()
            self.assertEqual(self.guard.status()['pending'], 3)
        with patch.object(dp, 'verdicts', self.flagged):
            self.assertEqual(self.background(), 'detected')
        self.assertEqual(self.guard.status()['count'], 3)
        self.assertTrue((self.downloads / 'browser.crdownload').exists())
        for unsafe in (Path('/'), Path.home(), self.downloads / 'other'):
            with self.assertRaises(ValueError):
                dp.candidates(unsafe)

    def test_prelaunch_requires_consent_for_unchecked_files_and_never_overrides_detections(self):
        q = quick_helper()
        guard = Mock()
        with patch.object(q, 'download_guard', return_value=guard), patch.object(q, 'run') as message, \
                patch.object(q, 'ok', return_value=False) as consent:
            for outcome in ('blocked', 'quarantined', 'changed', 'busy'):
                guard.scan.return_value = outcome
                self.assertFalse(q.check_download(self.path))
            self.assertEqual(message.call_count, 4)
            consent.assert_not_called()
            for outcome in ('waiting', 'stale', 'missing', 'error', 'incomplete'):
                guard.scan.return_value = outcome
                self.assertFalse(q.check_download(self.path))
            self.assertEqual(consent.call_count, 5)
            consent.return_value = True
            self.assertTrue(q.check_download(self.path))
            consent.side_effect = lambda *a, **kw: self.path.write_bytes(b'Replaced during confirmation')
            self.assertFalse(q.check_download(self.path))

    def test_flatpak_handoff_checks_the_reviewed_revision_before_and_after_scanning(self):
        q = quick_helper()
        path = self.downloads / 'local.flatpak'
        path.write_bytes(b'local bundle')
        revision = q.program_revision(path)
        with patch.object(q, 'check_download', return_value=False) as gate, patch.object(subprocess, 'Popen') as launch:
            self.assertFalse(q.review_flatpak(path, revision))
            gate.side_effect = lambda path: path.write_bytes(b'changed')
            self.assertFalse(q.review_flatpak(path, revision))
            gate.side_effect = None
            gate.return_value = True
            self.assertFalse(q.review_flatpak(path, revision))
            launch.assert_not_called()
            self.assertTrue(q.review_flatpak(path, q.program_revision(path)))
            launch.assert_called_once_with(['/usr/bin/bazaar-daemon', path.as_uri()], start_new_session=True)

    def test_image_blocks_archive_before_extraction_or_queue_submission(self):
        from tests.test_files_tools import files_tools
        tool = files_tools()
        marker = self.root / 'monet/security/freshclam.conf'
        marker.parent.mkdir(parents=True)
        marker.touch()
        target = self.root / 'extracted'
        guard = Mock()
        guard.check_download.return_value = False
        with patch.object(tool, 'DATADIR', str(self.root)), patch.object(tool, 'quick_helper', return_value=guard), \
                patch.object(tool, 'file_jobs_module') as queue, patch.object(subprocess, 'run') as launch:
            for background in (True, False):
                request = dict(action='extract', source=str(self.path), destination=str(target), background=background)
                with self.assertRaises(ValueError):
                    tool.extraction_task(request, Mock())
            self.assertEqual(guard.check_download.call_count, 2)
            self.assertFalse(target.exists())
            queue.assert_not_called()
            launch.assert_not_called()

    def test_detection_stops_proton_before_the_program_starts(self):
        q = quick_helper()
        setup = self.downloads / 'setup.exe'
        setup.write_bytes(b'MZ')
        with patch.object(q, 'check_download', return_value=False) as gate, patch.object(q, 'program_notice'), \
                patch.object(q, 'program_environment', return_value={}), patch.object(q, 'program_graphics', return_value={}), \
                patch.object(q, 'PROGRAMS_PREFIX', self.root / 'proton'), patch.object(shutil, 'which', return_value='umu-run'), \
                patch.object(subprocess, 'run') as launch:
            self.assertEqual(q.program_proton(setup, q.program_revision(setup)), 1)
            gate.assert_called_once_with(setup)
            launch.assert_not_called()

    def test_native_and_windows_handoff_stop_before_execution_or_copy(self):
        q = quick_helper()
        shared = self.root / 'shared'
        shared.mkdir()
        setup = self.downloads / 'setup.exe'
        setup.write_bytes(b'MZ')
        self.path.write_bytes(b'#!/bin/sh\nexit 0')
        with patch.object(q, 'check_download', return_value=False) as gate, patch.object(subprocess, 'Popen') as launch:
            self.assertFalse(q.native_run(str(self.path).encode().hex()))
            self.assertIsNone(q.program_windows(setup, files=shared))
            self.assertEqual(gate.call_count, 2)
            launch.assert_not_called()
            self.assertEqual(list(shared.iterdir()), [])

    @unittest.skipUnless(dw, 'requires desktop GIO bindings')
    def test_browser_renames_wake_one_scan_and_follow_a_changed_download_location(self):
        requests = []
        config = self.root / 'user-dirs.dirs'
        config.touch()
        destination = self.root / 'Hämtade filer'
        destination.mkdir()
        context = dw.GLib.MainContext.default()

        def wait(predicate):
            deadline = time.monotonic() + 3
            while not predicate() and time.monotonic() < deadline:
                context.iteration(False)
                time.sleep(.005)
            self.assertTrue(predicate())

        with patch.object(dw.GLib, 'get_user_config_dir', return_value=str(self.root)), \
                patch.object(dw.GLib, 'get_user_special_dir', return_value=str(self.downloads)) as get_dir:
            watch = dw.Watch(lambda: requests.append('scan'), delay_ms=200)
            self.addCleanup(watch.close)
            partial = self.downloads / 'file.part'
            partial.write_bytes(b'fixture')
            partial.rename(self.downloads / 'finished')
            wait(lambda: requests)
            get_dir.return_value = str(destination)
            old = watch.folder
            replacement = self.root / 'config.tmp'
            replacement.write_text('XDG_DOWNLOAD_DIR="' + str(destination) + '"\n')
            replacement.replace(config)
            wait(old.is_cancelled)
            (self.root / 'moved.tmp').write_bytes(b'fixture')
            (self.root / 'moved.tmp').rename(destination / 'new file')
            wait(lambda: len(requests) == 2)
            self.assertEqual(requests, ['scan', 'scan'])

    def test_settings_checks_both_timers_and_no_scans_run_as_root(self):
        q = quick_helper()
        guard = Mock()
        guard.status.side_effect = lambda: dict(state='active')
        with patch.object(q, 'download_guard', return_value=guard), patch.object(q, 'ok', side_effect=[True, False]):
            self.assertEqual(q.protection_status()['state'], 'disabled')
        with patch.object(q, 'download_guard', return_value=guard), patch.object(q, 'ok', side_effect=[True, True, False]):
            self.assertEqual(q.protection_status()['state'], 'periodic')
        linux = Path(__file__).resolve().parents[1] / 'linux'
        update = (linux / 'systemd/monet-signatures.service').read_text()
        self.assertIn('User=monet-av', update)
        self.assertIn('ProtectHome=yes', update)
        scan = (linux / 'systemd/user/monet-download-scan.service').read_text()
        self.assertIn('RestrictAddressFamilies=AF_UNIX', scan)
        self.assertIn('NoNewPrivileges=yes', scan)
        self.assertIn('ConditionUser=!@system', scan)
