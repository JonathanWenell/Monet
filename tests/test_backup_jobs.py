"""Failed backups keep recovery data and never advance the last successful copy."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from datetime import datetime
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_look import keep_helper, quick_helper


class HourlySnapshots(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.keep = keep_helper()
        self.keep.HOME = self.root / 'home'; self.keep.HOME.mkdir()
        self.keep.SNAPSHOTS = self.root / 'snapshots'; self.keep.SNAPSHOTS.mkdir()
        self.keep.OFF = self.root / 'off'
        self.now = datetime(2026, 12, 4, 12)
        self.old = self.keep.SNAPSHOTS / '2026-01-01 12.00'; self.old.mkdir()
        self.fresh = self.keep.SNAPSHOTS / self.now.strftime(self.keep.STAMP)
        self.pending = self.root / 'keep-work/pending'
        self.addCleanup(patch.stopall)
        patch.object(self.keep, 'subvolume', return_value=True).start()
        self.lineage = patch.object(self.keep, 'home_snapshot', return_value=b'x' * 32).start()

    def test_creation_failure_keeps_every_old_version_and_reports_failure(self):
        with patch.object(self.keep, 'run', return_value=False) as run, \
                patch.object(self.keep, 'thin') as thin:
            with self.assertRaisesRegex(RuntimeError, 'could not be saved'):
                self.keep.snap(self.now)
        run.assert_called_once_with('btrfs', 'subvolume', 'snapshot', self.keep.HOME, self.pending)
        thin.assert_not_called()
        self.assertTrue(self.old.is_dir())

    def btrfs(self, *args):
        if args[2] == 'snapshot':
            if args[-1] == self.fresh:
                self.assertEqual(args[3:], ('-r', self.pending, self.fresh))
                self.assertTrue(self.old.is_dir())
                self.assertEqual(os.getxattr(self.pending, 'user.monet.cache-filtered'), b'x' * 32)
            else:
                self.assertEqual(args[3:], (self.keep.HOME, self.pending))
                self.assertEqual(self.pending.parent.stat().st_mode & 0o777, 0o700)
            shutil.copytree(args[-2], args[-1], symlinks=True)
        elif args[2] == 'delete':
            if args[-1] == self.old:
                self.assertTrue(self.fresh.is_dir())
                self.assertFalse(self.pending.exists())
            shutil.rmtree(args[-1])
        else:
            self.fail(args)
        return True

    def test_successful_snapshot_precedes_retention_and_repeat_does_not_duplicate_it(self):
        with patch.object(self.keep, 'run', side_effect=self.btrfs) as commands:
            self.keep.snap(self.now)
            self.keep.snap(self.now)
        self.assertEqual(len(commands.call_args_list), 4)
        self.assertFalse(self.old.exists())
        self.assertTrue(self.fresh.is_dir())

    def test_only_new_copy_skips_disposable_data_in_every_home(self):
        skip = ('.cache/tool/download', '.local/share/Trash/files/big',
                '.var/app/demo/cache/temp', '.local/share/baloo/index', '.local/share/baloo/index-lock',
                '.local/share/.monet-baloo-stage/index', '.local/share/baloo/.monet-prepare-a/baloo/index')
        keep = ('Documents/project/target/file', 'Documents/.cache/notes', '.local/share/baloo/notes',
                '.var/app/demo/data/doc', '.var/app/demo/config/settings', '.config/baloofilerc',
                '.local/share/containers/storage/data', '.local/share/Steam/steamapps/save')
        previous = self.keep.SNAPSHOTS / '2026-12-04 11.00'
        for user in ('person', 'second'):
            for name in skip + keep:
                path = self.keep.HOME / user / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(name)
        shutil.copytree(self.keep.HOME, previous)
        with patch.object(self.keep, 'run', side_effect=self.btrfs):
            self.keep.snap(self.now)
        for user in ('person', 'second'):
            for name in skip + keep:
                for root in (self.keep.HOME, previous):
                    self.assertEqual((root / user / name).read_text(), name)
                saved = self.fresh / user / name
                if name in skip:
                    self.assertFalse(saved.exists())
                else:
                    self.assertEqual(saved.read_text(), name)

    def test_no_links_followed_even_when_inside_cache_or_pointing_into_live_home(self):
        outside = self.root / 'outside'
        for name in ('.cache/a', 'share/Trash/files/b', 'index', 'cache/c'):
            dest = outside / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text('safe')
        for name in ('link', 'one/.local', 'one/.cache', 'two/.local/share/baloo/index',
                     'two/.cache/link', 'two/.var/app/flatpak', 'three/.var/app/flatpak/cache'):
            link = self.keep.HOME / name
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(outside / 'index' if name.endswith('index') else outside)
        with patch.object(self.keep, 'run', side_effect=self.btrfs):
            self.keep.snap(self.now)
        for name in ('.cache/a', 'share/Trash/files/b', 'index', 'cache/c'):
            self.assertEqual((outside / name).read_text(), 'safe')
        self.assertTrue((self.fresh / 'one/.cache').is_symlink())
        self.assertTrue((self.fresh / 'two/.local/share/baloo/index').is_symlink())
        self.assertFalse((self.fresh / 'two/.cache').exists())

    def test_only_discard_private_draft_on_filter_or_publication_failure(self):
        def fail_publish(*args):
            return False if args[-1] == self.fresh else self.btrfs(*args)
        for failure in (OSError('filter failed'), None):
            with self.subTest(failure=failure), patch.object(self.keep, 'run', side_effect=fail_publish), \
                    patch.object(self.keep, 'filter_snapshot', side_effect=failure), \
                    patch.object(self.keep, 'thin') as thin:
                with self.assertRaises((OSError, RuntimeError)):
                    self.keep.snap(self.now)
                thin.assert_not_called()
                self.assertFalse(self.pending.exists() or self.fresh.exists())
                self.assertTrue(self.old.is_dir())

    def test_unrelated_pending_and_unverified_existing_version_never_permit_pruning(self):
        self.lineage.return_value = None
        self.pending.mkdir(parents=True)
        self.pending.parent.chmod(0o700)
        with patch.object(self.keep, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                self.keep.snap(self.now)
            self.fresh.mkdir()
            with self.assertRaisesRegex(RuntimeError, 'missing'):
                self.keep.snap(self.now)
            run.assert_not_called()
        self.assertTrue(self.pending.exists() and self.old.exists())

    def test_interrupted_job_discards_only_verified_draft_and_never_uses_shared_workdir(self):
        self.pending.mkdir(parents=True)
        self.pending.parent.chmod(0o755)
        with patch.object(self.keep, 'run', side_effect=self.btrfs) as commands:
            with self.assertRaisesRegex(RuntimeError, 'private'):
                self.keep.snap(self.now)
            commands.assert_not_called()
            self.pending.parent.chmod(0o700)
            self.keep.snap(self.now)
            self.assertEqual(commands.call_args_list[0].args, ('btrfs', 'subvolume', 'delete', self.pending))
            self.assertTrue(self.fresh.is_dir())
            self.assertFalse(self.pending.exists())

    def test_timer_and_settings_cannot_operate_on_the_same_draft(self):
        with self.keep.locked(), patch.object(self.keep, 'run') as commands:
            with self.assertRaises(BlockingIOError):
                self.keep.snap(self.now)
            with self.assertRaises(BlockingIOError):
                self.keep.main(['off'])
            self.assertFalse(self.keep.OFF.exists())
            commands.assert_not_called()

    def test_filtered_backup_must_be_local_read_only_and_linked_to_both_generations(self):
        keep = keep_helper()
        home, draft, published = (b'h' * 16, b'd' * 16, b'p' * 16)
        source = [0] * 13
        source[6] = home
        version = [0] * 13
        version[6:9] = published, draft, bytes(16)
        flags = 2
        def info(path):
            return (source, 0) if path == keep.HOME else (version, flags)
        with patch.object(keep, 'subvolume', return_value=True), patch.object(keep, 'volume_info', side_effect=info), \
                patch.object(Path, 'stat', return_value=SimpleNamespace(st_uid=0)), \
                patch.object(keep.os, 'getxattr', return_value=home + draft) as lineage:
            self.assertEqual(keep.home_snapshot(self.fresh, sealed=True), home + published)
            for marker in (home + published, draft + home, bytes(32)):
                lineage.return_value = marker
                self.assertIsNone(keep.home_snapshot(self.fresh, sealed=True))
            lineage.return_value = home + draft
            flags = 0
            self.assertIsNone(keep.home_snapshot(self.fresh, sealed=True))
            self.assertIsNone(keep.home_snapshot(self.fresh, sealed=False))
            version[7] = home
            self.assertEqual(keep.home_snapshot(self.pending, sealed=False), home + published)
            version[8] = b'r' * 16
            self.assertIsNone(keep.home_snapshot(self.pending, sealed=False))

    def test_latest_backup_reports_exclusions_only_with_the_filter_marker(self):
        q = quick_helper()
        with patch.object(q, 'snapshot_names', self.keep.snapshots), patch.object(q, 'SNAPSHOTS', self.keep.SNAPSHOTS):
            self.assertFalse(q.earlier_state()['cacheFiltered'])
            with patch.object(self.keep, 'run', side_effect=self.btrfs):
                self.keep.snap(self.now)
            self.assertTrue(q.earlier_state()['cacheFiltered'])

    def test_failed_prune_stops_and_keeps_remaining_snapshots(self):
        self.fresh.mkdir()
        other = self.keep.SNAPSHOTS / '2026-02-01 12.00'; other.mkdir()
        with patch.object(self.keep, 'run', return_value=False) as run:
            with self.assertRaisesRegex(RuntimeError, 'could not be removed'):
                self.keep.snap(self.now)
        self.assertEqual(run.call_count, 1)
        self.assertTrue(all(p.exists() for p in (self.old, other, self.fresh)))

    def test_unreadable_snapshot_directory_is_not_an_empty_success(self):
        with patch.object(Path, 'iterdir', side_effect=PermissionError('fixture')):
            with self.assertRaises(PermissionError): self.keep.snapshots()
        self.keep.SNAPSHOTS = self.root / 'not-created-yet'
        self.assertEqual(self.keep.snapshots(), [])

    def test_disabled_snapshots_do_not_run_commands(self):
        self.keep.OFF.touch()
        with patch.object(self.keep, 'run') as run:
            self.keep.snap(self.now)
        run.assert_not_called()


class BackupInventory(unittest.TestCase):
    def setUp(self):
        self.q = quick_helper()
        self.volume = dict(type="part", uuid="1234-ABCD", fstype="vfat", size=2**32, label="Travel")

    def disk(self, *volumes, **options):
        return dict(type="disk", tran="usb", children=list(volumes or (self.volume,)), **options)

    def test_setup_media_and_system_drives_are_excluded_as_a_whole(self):
        for label in ("MONETLIVE", "Monet-0.8.4", "MONETEFI", "MONETSETUP", "WIN11", "monetlive "):
            issues = set()
            device = self.disk(self.volume, dict(self.volume, uuid="FFFF-0000", label=label))
            self.assertEqual(self.q.backup_drives([device], issues=issues), [])
            self.assertIn("setup", issues)
        for other in ({"mountpoints": ["/boot"]}, {"fstype": "iso9660"}, {"partlabel": "MONETEFI"}):
            self.assertEqual(self.q.backup_drives([self.disk(self.volume, other)]), [])

    def test_readonly_and_ambiguous_destinations_are_skipped(self):
        for device in (self.disk(ro=True), self.disk(dict(self.volume, ro="1"))):
            issues = set()
            self.assertEqual(self.q.backup_drives([device], issues=issues), [])
            self.assertIn("readonly", issues)
        clone = dict(self.volume, uuid="1234-abcd")
        for listing in ([self.disk(), self.disk(clone)], [self.disk(), clone],
                        [self.disk(dict(self.volume, mountpoints=["/mnt/a", "/mnt/b"]))]):
            issues = set()
            self.assertEqual(self.q.backup_drives(listing, issues=issues), [])
            self.assertIn("ambiguous", issues)
        self.assertEqual(self.q.backup_drives([self.disk()])[0]["uuid"], self.volume["uuid"])

    def test_inventory_errors_do_not_report_an_empty_list_as_success(self):
        for raw in (None, "bad", "{}", '{"blockdevices": null}', '{"blockdevices":[null]}'):
            with patch.object(self.q, "run", return_value=raw) as query:
                state = self.q.backup_state()
                self.assertFalse(state["ok"])
                self.assertIsInstance(state["versions"], bool)
                self.assertNotIn("drives", state)
                self.assertIn("--tree", query.call_args.args)
                self.assertIn("RO", query.call_args.args[-1].split(","))


class ScheduledCopies(unittest.TestCase):
    @unittest.skipUnless(shutil.which('systemd-analyze') and shutil.which('dbus-daemon'), 'requires user systemd')
    def test_timer_checks_the_current_account_config_on_every_tick(self):
        from tools.test import private_session
        source = Path(__file__).resolve().parents[1] / 'linux/systemd/user/monet-backup.service'
        with private_session() as env:
            home = Path(env['HOME'])
            env['SYSTEMD_UNIT_PATH'] = str(home)
            unit = home / source.name
            unit.write_text(source.read_text().replace('@LIBEXECDIR@', '/usr/libexec'))
            for custom in (False, True):
                with self.subTest(custom=custom):
                    config = home / ('custom settings' if custom else '.config')
                    if custom:
                        env['XDG_CONFIG_HOME'] = str(config)
                    else:
                        env.pop('XDG_CONFIG_HOME', None)
                    prefs = config / 'monet/backup.json'
                    prefs.parent.mkdir(parents=True)
                    for selected in (False, True, False):
                        if selected:
                            prefs.write_text('{"drive":"disconnected"}')
                        else:
                            prefs.unlink(missing_ok=True)
                        result = subprocess.run(['systemd-analyze', '--user', 'condition', '--unit=' + unit.name],
                                                env=env, timeout=5, capture_output=True, text=True)
                        self.assertEqual(result.returncode, 0 if selected else 1, result.stderr)


class ExternalCopies(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / 'person'; self.home.mkdir()
        self.drive = self.root / 'drive'; self.drive.mkdir()
        self.q = quick_helper(); self.q.HOME = self.home
        self.q.BACKUP = self.root / 'config' / 'backup.json'
        self.q.save_backup(drive='fixture', last=1234, label='Test drive')
        self.old = self.drive / 'Monet Backup' / 'person earlier' / '2020-01-01'
        self.old.mkdir(parents=True); (self.old / 'saved').write_text('precious earlier copy')
        self.addCleanup(patch.stopall)
        patch.object(Path, 'home', return_value=self.home).start()
        patch.object(self.q, 'backup_drives', return_value=[dict(uuid='fixture', mount=str(self.drive), fstype='ext4')]).start()
        patch.object(self.q, 'run', return_value=None).start()

    def copy_result(self, code):
        proc = SimpleNamespace(pid=987654, stdout=io.StringIO('100%\n'), wait=lambda: code)
        with patch.object(self.q.subprocess, 'Popen', return_value=proc):
            return self.q.backup_run()

    def test_partial_and_failed_transfers_keep_timestamp_and_recovery_files(self):
        for code in (23, 24, 11, 12, -15):
            with self.subTest(code=code):
                self.assertFalse(self.copy_result(code))
                state = self.q.backup_prefs()
                self.assertEqual(state['last'], 1234)
                self.assertIsNone(state['pid'])
                self.assertEqual(state['percent'], 0)
                self.assertTrue(state['error'])
                self.assertEqual((self.old / 'saved').read_text(), 'precious earlier copy')

    def test_complete_copy_updates_timestamp_and_retires_expired_recovery(self):
        self.assertTrue(self.copy_result(0))
        state = self.q.backup_prefs()
        self.assertGreater(state['last'], 1234)
        self.assertEqual(state['percent'], 100)
        self.assertEqual(state['error'], '')
        self.assertFalse(self.old.exists())

    def test_external_backups_also_exclude_interrupted_search_migrations(self):
        exclusions = {'/.cache/', '/.var/app/*/cache/', '/.local/share/Trash/',
                      '/.local/share/baloo/', '/.local/share/.monet-baloo-stage/'}
        self.assertTrue(exclusions.issubset(self.q.NOT_COPIED))

    def test_future_copy_retries_after_clock_correction_and_preserves_history(self):
        q = self.q
        future = int(q.time.time()) + 60 * 86400
        q.save_backup(last=future)
        failed = SimpleNamespace(stdout=io.StringIO(''), wait=lambda: 23)
        complete = SimpleNamespace(stdout=io.StringIO('100%\n'), wait=lambda: 0)
        with patch.object(q.subprocess, 'Popen', side_effect=[failed, complete]) as copy:
            self.assertFalse(q.backup_auto())
            self.assertEqual(q.backup_prefs()['last'], future)
            self.assertTrue(q.backup_auto())
            self.assertLess(q.backup_prefs()['last'], future)
            self.assertEqual((self.old / 'saved').read_text(), 'precious earlier copy')
            self.assertTrue(q.backup_auto())
            self.assertEqual(copy.call_count, 2)

    def test_large_clock_jump_during_copy_does_not_expire_recent_versions(self):
        q = self.q
        now = int(q.time.time())
        recent = self.old.parent / datetime.fromtimestamp(now - 86400).strftime('%Y-%m-%d')
        recent.mkdir()
        def finish():
            clock.return_value += 180 * 86400
            return 0
        proc = SimpleNamespace(stdout=io.StringIO(''), wait=finish)
        with patch.object(q.time, 'time', return_value=now) as clock, patch.object(q.subprocess, 'Popen', return_value=proc):
            self.assertTrue(q.backup_run())
        self.assertTrue(recent.exists())

    def test_reminder_in_the_future_does_not_silence_a_missing_drive_or_repeat(self):
        q = self.q
        now = int(q.time.time())
        q.save_backup(last=now - 8 * 86400, reminded=now + 30 * 86400)
        with patch.object(q, 'backup_drives', return_value=[]), patch.object(q.shutil, 'which', return_value='notify-send'), \
                patch.object(q, 'run') as notify:
            self.assertTrue(q.backup_auto())
            self.assertTrue(q.backup_auto())
            notify.assert_called_once()
            self.assertEqual(notify.call_args.args[0], 'notify-send')

    def test_backup_inventory_retains_app_source_branch_and_architecture(self):
        def run(*args, **kwargs):
            if args[:2] == ('flatpak', 'list'):
                return 'org.monet.Test\tTest App\tsystem\tflathub\tbeta\tx86_64\n'
            return None
        with patch.object(self.q, 'run', side_effect=run):
            self.assertTrue(self.copy_result(0))
        path = self.home / '.local/share/monet/backup-apps.json'
        self.assertEqual(json.loads(path.read_text()), dict(format=2, apps=[dict(id='org.monet.Test', name='Test App',
            installation='system', origin='flathub', branch='beta', arch='x86_64')]))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_launch_failure_keeps_previous_success(self):
        with patch.object(self.q.subprocess, 'Popen', side_effect=FileNotFoundError('fixture')):
            self.assertFalse(self.q.backup_run())
        self.assertEqual(self.q.backup_prefs()['last'], 1234)
        self.assertTrue(self.old.exists())

    def test_open_drive_before_and_after_first_copy_checks_the_selection(self):
        q = self.q
        folder = self.drive / "Monet Backup/person"
        with patch.object(q, "show_in_files") as show:
            self.assertFalse(q.open_backup_drive("previous"))
            show.assert_not_called()
            self.assertTrue(q.open_backup_drive("fixture"))
            show.assert_called_once_with(self.drive)
            folder.mkdir()
            self.assertTrue(q.open_backup_drive("fixture"))
            show.assert_called_with(folder)
            folder.rmdir()
            folder.symlink_to(self.home, target_is_directory=True)
            self.assertFalse(q.open_backup_drive("fixture"))
            with patch.object(q, "mounted_backup", side_effect=[{"mount": ""}, None]):
                self.assertFalse(q.open_backup_drive("fixture"))
            self.assertEqual(show.call_count, 2)

    def test_keep_reads_back_the_setting_even_if_authorization_or_cleanup_failed(self):
        q = self.q
        q.KEEP_OFF = self.root / "keep-off"
        with patch.object(q, "ok") as authorize, patch.object(q, "emit") as emit, \
                patch.object(q, "snapshot_names", return_value=[]), \
                patch.object(q, "backup_drives", side_effect=AssertionError("unexpected drive scan")):
            for enabled, success in ((True, False), (True, True), (False, False), (False, True)):
                if not enabled:
                    q.KEEP_OFF.touch()
                authorize.return_value = success
                q.main(["keep", "off"])
                state = emit.call_args.args[0]
                self.assertEqual(state["versions"], enabled)
                self.assertEqual(state["ok"], success and not enabled)

    def test_destination_cannot_change_during_a_copy_or_if_the_chosen_drive_disappeared(self):
        q = self.q
        before = q.BACKUP.read_bytes()
        self.assertFalse(q.choose_backup_drive("FFFF-EEEE"))
        with q.backup_status_module().writer(q.BACKUP):
            self.assertTrue(q.backup_state()["copying"])
            self.assertFalse(q.choose_backup_drive("none"))
            with patch.object(q.subprocess, "Popen") as launch:
                self.assertTrue(q.backup_run())
                self.assertTrue(q.backup_auto())
                launch.assert_not_called()
        self.assertEqual(q.BACKUP.read_bytes(), before)
        self.assertFalse(q.backup_state()["copying"])
        self.assertTrue(q.choose_backup_drive("none"))
        self.assertIsNone(q.backup_prefs()["drive"])

    def test_reused_pid_is_interrupted_and_progress_does_no_drive_scan(self):
        q = self.q
        q.save_backup(pid=os.getpid(), percent=72)
        with patch.object(q, "backup_drives", side_effect=AssertionError("unexpected drive read")):
            status = q.backup_status_module().progress(q.BACKUP)
        self.assertFalse(status["copying"])
        self.assertTrue(status["interrupted"])
        self.assertTrue(self.copy_result(0))
        self.assertFalse(q.backup_state()["interrupted"])

    def test_changes_during_mount_and_linked_destinations_never_start_rsync(self):
        q = self.q
        before = q.backup_drives()
        with patch.object(q, "backup_drives", side_effect=[before, []]), patch.object(q.subprocess, "Popen") as run:
            self.assertFalse(q.backup_run())
            run.assert_not_called()
        outside = self.root / "unrelated"
        outside.mkdir()
        for name in ("Monet Backup/person", "Monet Backup/person earlier/" + datetime.now().strftime("%Y-%m-%d")):
            folder = self.drive / name
            folder.symlink_to(outside, target_is_directory=True)
            with patch.object(q.subprocess, "Popen") as run:
                self.assertFalse(q.backup_run())
                run.assert_not_called()
            folder.unlink()
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(q.backup_prefs()["last"], 1234)
        self.assertTrue(self.old.exists())

    def test_localized_mount_reply_reads_the_confirmed_mountpoint_and_unmounts_on_error(self):
        q = self.q
        after = q.backup_drives()
        before = [dict(after[0], mount="")]
        with patch.object(q, "backup_drives", side_effect=[before, after, after, after]), \
                patch.object(q, "run", side_effect=["Enheten monterades.", None, ""]) as run, \
                patch.object(q.subprocess, "Popen", side_effect=OSError("test")):
            self.assertFalse(q.backup_run())
        self.assertEqual([call.args[:2] for call in run.call_args_list],
                         [("udisksctl", "mount"), ("flatpak", "list"), ("udisksctl", "unmount")])
        self.assertFalse(q.backup_state()["copying"])
        self.assertFalse(q.backup_state()["interrupted"])

    def test_rounded_current_timestamp_does_not_reread_every_identical_snapshot(self):
        source = self.home / "note"
        source.write_text("unchanged")
        stamp = 1780000000000000000
        os.utime(source, ns=(stamp, stamp + 500000000))
        snapshots = self.root / "snapshots"
        for hour in range(12):
            copy = snapshots / f"2026-10-23 {hour:02}.00/person/note"
            copy.parent.mkdir(parents=True)
            copy.write_text("unchanged")
            os.utime(copy, ns=(stamp, stamp))
        with patch.object(self.q.os, "open", wraps=os.open) as opened:
            self.assertEqual(self.q.versions(source, snapshots, self.root), [])
            self.assertEqual(opened.call_count, 2)

    @unittest.skipUnless(shutil.which("rsync"), "requires rsync")
    def test_equal_size_edit_in_same_second_is_copied_and_visible_in_earlier_versions(self):
        source = self.home / "note"
        older = self.drive / "Monet Backup/person/note"
        previous = self.root / "snapshots/2026-10-23 13.00/person/note"
        stamp = 1780000000000000000
        for path, data, when in ((source, "new", stamp + 500000000), (older, "old", stamp), (previous, "old", stamp)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(data)
            os.utime(path, ns=(when, when))
        versions = self.q.versions(source, self.root / "snapshots", self.root)
        self.assertEqual([v["path"] for v in versions], [str(previous)])
        self.assertTrue(self.q.backup_run())
        self.assertEqual(older.read_text(), "new")
        self.assertEqual(older.stat().st_mtime_ns, source.stat().st_mtime_ns)

    @unittest.skipUnless(shutil.which("rsync"), "requires rsync")
    def test_rsync_keeps_the_open_directories_when_the_mount_path_changes(self):
        q = self.q
        dest = self.drive / "Monet Backup/person"
        dest.mkdir()
        (dest / "document").write_text("previous contents")
        (self.home / "document").write_text("new")
        moved = self.root / "original"
        launch = q.subprocess.Popen
        def swap(*args, **kwargs):
            self.drive.rename(moved)
            dest.mkdir(parents=True)
            (dest / "untouched").write_text("keep")
            return launch(*args, **kwargs)
        with patch.object(q.subprocess, "Popen", side_effect=swap):
            self.assertTrue(q.backup_run())
        self.assertEqual([p.name for p in dest.iterdir()], ["untouched"])
        top = moved / "Monet Backup"
        self.assertEqual((top / "person/document").read_text(), "new")
        self.assertEqual((top / "person earlier" / datetime.now().strftime("%Y-%m-%d") / "document").read_text(),
                         "previous contents")

    def test_command_exit_status_reports_failed_manual_and_automatic_copies(self):
        for cmd in ('backup-run', 'backup-auto'):
            with self.subTest(cmd=cmd), patch.object(self.q, 'backup_run', return_value=False):
                self.assertEqual(self.q.main([cmd]), 1)
            with patch.object(self.q, 'backup_run', return_value=True):
                self.assertEqual(self.q.main([cmd]), 0)

    def test_incomplete_json_write_keeps_last_good_record(self):
        before = self.q.BACKUP.read_bytes()
        def fail(value, out):
            out.write('{"drive":')
            raise OSError('fixture: full disk')
        with patch.object(self.q.json, 'dump', side_effect=fail):
            with self.assertRaises(OSError): self.q.save_backup(percent=25)
        self.assertEqual(self.q.BACKUP.read_bytes(), before)
        self.assertEqual(list(self.q.BACKUP.parent.glob('.backup-*')), [])

    def test_atomic_publication_keeps_record_readable_and_private(self):
        replace = os.replace
        def publish(source, target):
            self.assertEqual(json.loads(target.read_text())['last'], 1234)
            self.assertEqual(json.loads(source.read_text())['percent'], 45)
            replace(source, target)
        with patch.object(self.q.os, 'replace', side_effect=publish):
            self.q.save_backup(percent=45)
        self.assertEqual(self.q.backup_prefs()['percent'], 45)
        self.assertEqual(self.q.BACKUP.stat().st_mode & 0o777, 0o600)

    def test_invalid_json_shape_cannot_crash_backup_settings(self):
        for value in ([], None, True, 3, 'broken'):
            self.q.BACKUP.write_text(json.dumps(value))
            self.assertEqual(self.q.backup_prefs(), {})
        self.q.BACKUP.write_text(json.dumps(dict(drive=[], error={}, pid="1", last="today", percent=False)))
        self.assertEqual(self.q.backup_prefs(), {})
        self.assertTrue(self.q.backup_auto())

    def test_not_due_skips_discovery_and_an_outdated_start_cannot_copy_to_the_new_selection(self):
        q = self.q
        q.save_backup(last=int(q.time.time()))
        with patch.object(q, "backup_drives", side_effect=AssertionError("unexpected drive read")):
            self.assertTrue(q.backup_auto())
            self.assertFalse(q.backup_run(expected="1234-ABCD"))

    @unittest.skipUnless(shutil.which('rsync') and os.geteuid() != 0, 'requires unprivileged rsync')
    def test_real_rsync_partial_copy_can_be_retried_without_losing_old_files(self):
        readable = self.home / 'document'; readable.write_text('new content')
        unreadable = self.home / 'private'; unreadable.write_text('must be copied too')
        unreadable.chmod(0)
        try:
            self.assertFalse(self.q.backup_run())
            self.assertEqual(self.q.backup_prefs()['last'], 1234)
            self.assertTrue(self.old.exists())
        finally:
            unreadable.chmod(0o600)
        self.assertTrue(self.q.backup_run())
        copied = self.drive / 'Monet Backup' / self.home.name
        self.assertEqual((copied / 'document').read_text(), 'new content')
        self.assertEqual((copied / 'private').read_text(), 'must be copied too')
        self.assertFalse(self.old.exists())


if __name__ == '__main__':
    unittest.main()
