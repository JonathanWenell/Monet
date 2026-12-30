"""Drive selection and app shutdown tested only on synthetic mounts and disposable apps."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'linux/share/monet'))
from monet_files import drives, removal, saved_index, storage_other, usage


class Volumes(unittest.TestCase):
    def test_system_and_data_partitions_have_distinct_mount_ids(self):
        table = {Path('/'): ('1', 'composefs', 'overlay'), Path('/var'): ('2', '/dev/dm-0', 'btrfs'),
                 Path('/etc'): ('3', '/dev/dm-0', 'btrfs'), Path('/boot'): ('4', '/dev/sda1', 'ext4'),
                 Path('/run/media/guest/Media 1'): ('5', '/dev/sdb1', 'exfat'),
                 Path('/mnt/Games'): ('6', '/dev/sdb2', 'ext4'), Path('/tmp'): ('7', 'tmpfs', 'tmpfs')}
        with patch.object(Path, 'exists', return_value=True):
            rows = drives.volumes(table)
        self.assertEqual([v.key for v in rows], ['2', '6', '5'])
        self.assertTrue(rows[0].system)
        self.assertEqual(drives.containing(Path('/mnt/Games/Mods'), rows), rows[1])
        self.assertEqual(drives.containing(Path('/var/home/me'), rows), rows[0])
        self.assertEqual(drives.unescape(r'/mnt/Storage\0401'), '/mnt/Storage 1')

    def test_explicit_scan_honors_mount_boundaries_links_and_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            other = root / 'folder' / 'nested [volume]'
            other.mkdir(parents=True)
            (other / 'foreign').write_bytes(b'z' * 1000000)
            home = root / 'users' / 'guest'
            home.mkdir(parents=True)
            sample = home / 'one\n#1.txt'
            sample.write_bytes(b'a' * 100000)
            (root / 'shortcut').symlink_to(other)
            table = {Path('/'): ('1', 'composefs', 'overlay'), root: ('9', '/dev/test', 'ext4'),
                     other: ('11', '/dev/test2', 'ext4')}
            with patch.object(drives, 'mounts', return_value=table):
                volume = drives.selected('9')
                info = drives.breakdown(volume, home, home / 'Trash')
                self.assertEqual(info['rows'][0]['path'], str(sample))
                self.assertTrue(info['includesTrash'])
                self.assertLess(info['referenced'], (other / 'foreign').stat().st_blocks * 512)
                self.assertFalse(info['limited'])
                self.assertTrue(drives.breakdown(volume, home, home / 'Trash', seconds=0)['limited'])
                table[root] = ('19', '/dev/swapped', 'ext4')
                with self.assertRaises(ValueError):
                    drives.breakdown(volume, home, home / 'Trash')

    def test_external_trash_is_limited_to_personal_items_on_a_displayed_mount(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            external = root / 'usb'
            external.mkdir()
            (external / 'sample').touch()
            item = usage.scan(external, root, root, root).items[0]
            volume = drives.Volume('123', external, 'USB', '/dev/demo')
            with patch.object(drives, 'volumes', return_value=[volume]):
                self.assertFalse(usage.can_trash(item, root / 'me', root / 'trash'))
                with patch.object(usage, 'personal_volume', return_value=True):
                    self.assertTrue(usage.can_trash(item, root / 'me', root / 'trash'))
                    self.assertFalse(usage.can_trash(item, root / 'me', root / 'trash', {item.path}))

    def test_snapshot_history_is_counted_once_and_excluded_from_both_walks(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            saved = root / 'history' / '2026-12-24 22.01'
            saved.mkdir(parents=True)
            (saved / 'deleted').write_bytes(b'z' * 1000000)
            (root / 'present').write_bytes(b'a' * 10000)
            table = {Path('/'): ('1', '/dev/system', 'ext4'), root: ('9', '/dev/test', 'btrfs')}
            with patch.object(drives, 'mounts', return_value=table), patch.object(drives, 'SNAPSHOTS', saved.parent):
                overview = drives.breakdown(drives.selected('9'), root, root / 'Trash')
                scan = usage.scan(root, root, root, root)
                self.assertEqual(overview['versions'], 1)
                self.assertEqual(scan.versions, 1)
                self.assertEqual(scan.size, overview['referenced'])
                self.assertEqual([item.path.name for item in scan.items], ['present'])
                self.assertEqual(usage.scan(saved, root, root, root).items[0].path.name, 'deleted')

    def test_reflink_totals_can_exceed_drive_capacity(self):
        with patch.object(drives.subprocess, 'run', return_value=subprocess.CompletedProcess(
                [], 0, stdout=b'Total Exclusive Set shared Filename\n924000 7 7000 /mnt/test\n')):
            self.assertEqual(drives.shared_size('/mnt/test'), (7007, 7000))

    def test_system_data_is_separate_and_smaller_items_are_in_the_scan_total(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'data'
            root.mkdir()
            for i in range(15):
                (root / str(i)).write_bytes(b'x' * (4096 * (i + 1)))
            repo = root.parent / 'repo'
            deploy = root.parent / 'deploy'
            repo.mkdir()
            deploy.mkdir()
            obj = repo / 'package'
            obj.write_bytes(b'y' * 8192)
            (deploy / 'package').hardlink_to(obj)
            table = {Path('/'): ('1', '/dev/system', 'ext4'), root: ('9', '/dev/test', 'ext4')}
            with patch.object(drives, 'mounts', return_value=table), \
                    patch.object(drives, '_system_paths', return_value=[repo, deploy]):
                scan = drives.breakdown(drives.selected('9'), root, root / 'Trash')
            self.assertEqual(len(scan['rows']), 12)
            self.assertEqual(scan['referenced'], sum(p.stat().st_blocks * 512 for p in root.iterdir()))
            self.assertGreater(scan['referenced'], sum(r['size'] for r in scan['rows']))
            self.assertEqual(scan['systemFiles'], sum(p.stat().st_blocks * 512 for p in (obj, repo, deploy)))
            self.assertEqual(scan['scanUsed'], scan['used'])
            self.assertFalse(scan['checkIndex'])

    def test_metadata_uses_physical_copies_and_never_adds_reserve(self):
        raw = (b'Data, single: total=900, used=80\nSystem, DUP: total=100, used=2\n'
               b'Metadata, DUP: total=200, used=40\nGlobalReserve, single: total=20, used=5\n')
        with patch.object(drives.subprocess, 'run') as command:
            command.return_value = subprocess.CompletedProcess([], 0, stdout=raw)
            self.assertEqual(drives.metadata_size('/var'), 84)
            command.return_value = subprocess.CompletedProcess([], 0, stdout=raw.replace(b'DUP', b'RAID5'))
            self.assertIsNone(drives.metadata_size('/var'))
            command.side_effect = subprocess.TimeoutExpired('btrfs', 2)
            self.assertIsNone(drives.metadata_size('/var'))

    def test_history_does_not_cross_mounts(self):
        home = Path('/var/home/me')
        volume = drives.Volume('70', Path('/var'), 'System', '/dev/one', True)
        table = {volume.root: ('70', volume.device, 'btrfs')}
        snapshot = drives.SNAPSHOTS / '2026-01-02 12.30'
        with patch.object(drives, '_snapshots', return_value=[snapshot]) as inventory:
            paths = drives._index_paths(volume, home, home / '.local/share', table)
            self.assertEqual(paths[1], [snapshot / 'me/.local/share/baloo/index'])
            self.assertEqual(paths, drives._index_paths(volume, home, home / '.local/share', table,
                                                        versions=[snapshot]))
            self.assertIsNone(drives._index_paths(volume, home, home / '.local/share', table, versions=[]))
            inventory.assert_called_once_with(volume.root)
            table[home] = ('72', '/dev/two', 'btrfs')
            self.assertIsNone(drives._index_paths(volume, home, home / '.local/share', table))


class SavedIndex(unittest.TestCase):
    def test_upgraded_account_reports_backup_filter_while_live_index_is_busy(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            home = root / 'home/person'
            live = home / '.local/share/baloo'
            live.mkdir(parents=True)
            (live / 'index').write_bytes(b'busy')
            latest = root / 'snapshots/2026-12-29 01.00'
            saved = latest / home.name / '.local/share/baloo/index'
            saved.parent.mkdir(parents=True)
            self.assertFalse(drives._index_excluded(home, live, latest))
            for value in (b'old', bytes(32), b'a'*16 + bytes(16)):
                os.setxattr(latest, 'user.monet.cache-filtered', value)
                self.assertFalse(drives._index_excluded(home, live, latest))
            os.setxattr(latest, 'user.monet.cache-filtered', b'h'*16 + b'd'*16)
            self.assertTrue(drives._index_excluded(home, live, latest))
            self.assertFalse(drives._index_excluded(home, home / 'custom/baloo', latest))
            saved.touch()
            self.assertFalse(drives._index_excluded(home, live, latest))
            saved.unlink()
            saved.parent.rmdir()
            saved.parent.symlink_to(root / 'missing')
            self.assertFalse(drives._index_excluded(home, live, latest))
            self.assertEqual((live / 'index').read_bytes(), b'busy')

    def test_isolated_cache_preserves_history_dates_and_skips_empty_scans(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            live = root / 'current'
            live.touch()
            old = root / '2026-12-28 22.00/index'
            old.parent.mkdir()
            old.touch()
            new = root / '2026-12-29 01.00/index'
            with patch.object(drives, 'SNAPSHOTS', root), patch.object(drives, 'selected', return_value='disk'), \
                    patch.object(drives, 'mounts', return_value={}), \
                    patch.object(drives, '_index_paths', return_value=(live, [old, new])), \
                    patch.object(saved_index, 'measure') as measure:
                def read(current, saved, contributions):
                    self.assertEqual(current, live)
                    self.assertEqual(saved, [old])
                    contributions.append(1024)
                    return 1024
                measure.side_effect = read
                result = drives.saved_index_size('disk', root, root)
                self.assertEqual(result['versions'], 2)
                self.assertEqual([(r['present'], r['size']) for r in result['indexRows']],
                                 [(False, 0), (True, 1024)])
                old.unlink()
                self.assertEqual(drives.saved_index_size('disk', root, root)['savedIndex'], 0)
                measure.assert_called_once()
                old.symlink_to(live)
                with self.assertRaises(ValueError):
                    drives.saved_index_size('disk', root, root)

    def test_shared_ranges_are_counted_once_across_versions_and_pages(self):
        with tempfile.TemporaryDirectory() as folder:
            live = Path(folder) / 'current'
            old = Path(folder) / 'snapshot'
            live.touch()
            old.touch()
            maps = iter([(4095, 2, False), (20, 2, True), (4094, 4, True), (4093, 5, True)])

            def ioctl(fd, request, buf):
                self.assertEqual(request, saved_index.FS_IOC_FIEMAP)
                offset, length, flags, _, count, _ = saved_index.HEADER.unpack_from(buf)
                address, blocks, last = next(maps)
                saved_index.HEADER.pack_into(buf, 0, offset, length, flags, 1, count, 0)
                saved_index.EXTENT.pack_into(buf, saved_index.HEADER.size, offset, address * 4096,
                                             blocks * 4096, saved_index.LAST if last else 0)
            with patch.object(saved_index.fcntl, 'ioctl', side_effect=ioctl):
                parts = []
                self.assertEqual(saved_index.measure(live, [old, old, old.parent / 'missing'],
                                                     contributions=parts), 3 * 4096)
                self.assertEqual(parts, [2 * 4096, 4096, 0])

    def test_missing_access_and_timeout_do_not_report_zero(self):
        with tempfile.TemporaryDirectory() as folder:
            live = Path(folder) / 'current'
            link = Path(folder) / 'link'
            live.touch()
            link.symlink_to(live)
            with self.assertRaises(TimeoutError):
                saved_index.measure(live, [], seconds=0)
            with self.assertRaises(ValueError):
                saved_index.measure(link, [])
            with patch.object(saved_index.fcntl, 'ioctl', side_effect=PermissionError()):
                with self.assertRaises(PermissionError):
                    saved_index.measure(live, [])


class OtherSpace(unittest.TestCase):
    def test_unlinked_open_files_count_once_and_only_on_the_selected_mount(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile() as f:
            f.write(b'x' * 32768)
            f.flush()
            root = Path(folder)
            for pid, mount in [('100', '90'), ('101', '90'), ('102', '42')]:
                base = root / pid
                (base / 'fd').mkdir(parents=True)
                (base / 'fdinfo').mkdir()
                (base / 'comm').write_text('app' + pid)
                (base / 'fdinfo/3').write_text('mnt_id:\t' + mount + '\n')
                (base / 'fd/3').symlink_to('/proc/self/fd/' + str(f.fileno()))
            with patch.object(storage_other.os, 'readlink', return_value='/tmp/big (deleted)'):
                data = storage_other.open_deleted({'90'}, proc=root)
            self.assertEqual(data['size'], os.fstat(f.fileno()).st_blocks * 512)
            self.assertEqual(data['count'], 1)
            self.assertEqual(sorted(data['rows'][0]['apps']), ['app100', 'app101'])

    def test_comparison_omits_links_mounts_unchanged_files_and_the_index(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            home, snapshot = root / 'today', root / 'yesterday'
            home.mkdir()
            snapshot.mkdir()
            for name in ('deleted', 'changed', 'unchanged', 'index', 'linked'):
                (snapshot / name).write_bytes(b'x' * 32768)
            (home / 'changed').write_bytes(b'new')
            (home / 'unchanged').hardlink_to(snapshot / 'unchanged')
            (home / 'linked').symlink_to(home / 'changed')
            (snapshot / 'shortcut').symlink_to(home)
            mounted = snapshot / 'external'
            mounted.mkdir()
            (mounted / 'file').write_bytes(b'z' * 65000)
            with patch.object(saved_index, 'measure', return_value=4096):
                result = storage_other.compare_snapshot(snapshot, home, {mounted}, home / 'index', threshold=1)
            rows = {Path(r['original']).name: r for r in result['rows']}
            self.assertEqual(set(rows), {'changed', 'deleted'})
            self.assertTrue(rows['deleted']['missing'])
            self.assertIsNone(rows['deleted']['extra'])
            self.assertEqual(rows['changed']['extra'], 4096)
            self.assertTrue(storage_other.compare_snapshot(snapshot, home, {}, home / 'index', seconds=0)['limited'])

    def test_explicit_protected_check_reads_only_requested_totals_and_handles_cancellation(self):
        paths = [Path('/var/roothome'), Path('/var/lib/containers/cache')]
        with patch.object(storage_other.subprocess, 'run') as command:
            command.return_value = subprocess.CompletedProcess([], 0, stdout=(
                b'800\t/var/roothome\0' b'2048\t/var/lib/containers/cache\0' b'1024\t/other\0'))
            totals = storage_other.measure_protected(paths)
            self.assertEqual([r['size'] for r in totals], [2048, 800])
            self.assertEqual(command.call_args.args[0][-3:], ['--', *map(str, paths)])
            command.return_value = subprocess.CompletedProcess([], 126)
            with self.assertRaises(ValueError):
                storage_other.measure_protected(paths)


class Removal(unittest.TestCase):
    def test_writer_without_lock_blocks_removal_but_readers_and_symlinks_do_not(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'Notes'
            path.write_text('Draft')
            link = path.with_suffix('.link')
            link.symlink_to(path)
            script = ('import sys,time; f=open(sys.argv[1],sys.argv[2]); '
                      'print("open",flush=True); time.sleep(20)')
            with (subprocess.Popen([sys.executable, '-c', script, path, 'r+'], stdout=subprocess.PIPE) as writer,
                  subprocess.Popen([sys.executable, '-c', script, path, 'r'], stdout=subprocess.PIPE) as reader):
                try:
                    for child in (writer, reader):
                        self.assertEqual(child.stdout.readline(), b'open\n')
                    self.assertEqual(set(removal.running([path], writers=True)), {writer.pid})
                    self.assertFalse(removal.running([link], writers=True))
                    self.assertFalse(removal.review_removal([path], lambda *_: 'cancel', lambda pid: None))
                    self.assertIsNone(writer.poll())
                    self.assertEqual(path.read_text(), 'Draft')
                finally:
                    writer.terminate()
                    reader.terminate()

    def test_retry_rechecks_the_owner_without_sending_a_second_close(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'Notes'
            path.touch()
            owners = {301: ('11', (1, 2), 'Editor', path)}
            window = Mock(return_value='editor-id')
            review = Mock(side_effect=['close', 'retry', 'retry'])
            with (patch.object(removal, 'running', side_effect=[owners, owners, owners, {}]),
                  patch.object(removal.signal, 'pidfd_send_signal') as send):
                self.assertTrue(removal.review_removal([path], review, window))
            self.assertEqual(window.call_args_list, [call(301), call(301, 'editor-id')])
            self.assertEqual(review.call_args_list, [call(owners, True), call(owners, False), call(owners, False)])
            send.assert_not_called()

    def test_busy_file_replacement_or_pid_reuse_aborts_close_and_removal(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'Notes'
            path.touch()
            owners = {300: ('1', (1, 2), 'Editor', path)}
            window = Mock(return_value='editor-id')
            with patch.object(removal, 'running', side_effect=[owners, {300: ('2', (1, 2), 'Editor', path)}]):
                self.assertFalse(removal.review_removal([path], lambda *_: 'close', window))
            window.assert_called_once_with(300)
            window.reset_mock()

            def replace(*_):
                path.rename(path.with_suffix('.old'))
                path.write_text('Another file')
                return 'close'

            with patch.object(removal, 'running', return_value=owners):
                self.assertFalse(removal.review_removal([path], replace, window))
            window.assert_called_once_with(300)
            self.assertEqual(path.read_text(), 'Another file')

    def test_multiple_owners_require_manual_close(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'Notes'
            path.touch()
            owners = {pid: ('1', (1, 2), 'Editor', path) for pid in (111, 222)}
            review, window = Mock(return_value='retry'), Mock()
            with patch.object(removal, 'running', side_effect=[owners, {}]):
                self.assertTrue(removal.review_removal([path], review, window))
            review.assert_called_once_with(owners, False)
            window.assert_not_called()

    def test_closes_only_the_reviewed_executable_with_a_stable_pid(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'sample'
            shutil.copyfile(shutil.which('sleep'), path)
            path.chmod(0o700)
            if not os.access(path, os.X_OK):
                self.skipTest('The temporary directory does not allow executable programs.')
            with subprocess.Popen([path, '20']) as app, subprocess.Popen(['sleep', '20']) as neighbor:
                try:
                    self.assertEqual(list(removal.running([path])), [app.pid])
                    self.assertFalse(removal.close_programs([path], lambda *_: False))
                    self.assertIsNone(app.poll())
                    self.assertTrue(removal.close_programs([path], lambda *_: True))
                    app.wait(timeout=2)
                    self.assertIsNone(neighbor.poll())
                    self.assertTrue(path.exists())  # Caller retains ownership of Trash/undo.
                finally:
                    app.terminate()
                    neighbor.terminate()

    def test_replacement_during_review_cannot_inherit_close(self):
        with patch.object(removal, 'running', side_effect=[{300: ('1',)}, {300: ('2',)}]), \
                patch.object(os, 'pidfd_open', return_value=333), patch.object(os, 'close'), \
                patch.object(removal.signal, 'pidfd_send_signal') as signal:
            self.assertFalse(removal.close_programs(['/tmp/app'], lambda *_: True))
            signal.assert_not_called()
