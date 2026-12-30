"""Download protection uses harmless local fixtures. Never download a live signature set."""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch, Mock
import zipfile

from linux.share.monet.monet_runtime import download_protection as dp
from tests.test_look import quick_helper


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
        with patch.object(dp, 'sandbox', direct_engine), \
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

    def test_sweep_skips_partial_files_links_and_unstable_files_but_checks_new_blocked_names(self):
        (self.downloads / 'browser.crdownload').write_bytes(b'partial')
        (self.downloads / 'other').symlink_to(self.root, target_is_directory=True)
        other = self.downloads / 'fresh.blocked'
        other.write_bytes(b'fixture')
        with patch.object(dp, 'verdicts', self.flagged), patch.object(dp.time, 'time_ns', return_value=0):
            self.guard.scan()
            self.assertEqual(self.guard.status()['pending'], 2)
        with patch.object(dp, 'verdicts', self.flagged):
            self.assertEqual(self.background(), 'detected')
        self.assertEqual(self.guard.status()['count'], 2)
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

    def test_settings_checks_both_timers_and_no_scans_run_as_root(self):
        q = quick_helper()
        guard = Mock()
        guard.status.side_effect = lambda: dict(state='active')
        with patch.object(q, 'download_guard', return_value=guard), patch.object(q, 'ok', side_effect=[True, False]):
            self.assertEqual(q.protection_status()['state'], 'disabled')
        linux = Path(__file__).resolve().parents[1] / 'linux'
        update = (linux / 'systemd/monet-signatures.service').read_text()
        self.assertIn('User=monet-av', update)
        self.assertIn('ProtectHome=yes', update)
        scan = (linux / 'systemd/user/monet-download-scan.service').read_text()
        self.assertIn('RestrictAddressFamilies=AF_UNIX', scan)
        self.assertIn('NoNewPrivileges=yes', scan)
        self.assertIn('ConditionUser=!@system', scan)
