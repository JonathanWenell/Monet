"""Use only synthetic snapshots. Never mount or change a real backup in unit tests."""
from contextlib import ExitStack
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = spec_from_file_location('clean_saved_search', Path(__file__).parents[1] / 'tools/clean-saved-search.py')
clean = module_from_spec(spec)
spec.loader.exec_module(clean)


class SavedSearchCleanup(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.account = SimpleNamespace(pw_name='tester', pw_uid=os.getuid())
        self.home = root / self.account.pw_name
        self.cache = self.home / '.local/share/baloo'
        self.cache.mkdir(parents=True)
        self.index = self.cache / 'index'
        self.lock = self.cache / 'index-lock'
        self.index.write_bytes(bytes(16) + bytes.fromhex('dec0efbe01000000'))
        self.lock.write_bytes(bytes.fromhex('dec0efbe01000100'))
        self.note = self.cache / 'keep'
        self.note.write_text('other file')
        self.snapshot = clean.directory(stack, root, os.getuid())
        self.state = clean.READ_ONLY
        self.changes = []
        self.enterContext(patch.object(clean.fcntl, 'ioctl', side_effect=self.ioctl))

    def ioctl(self, fd, op, data):
        self.assertEqual(self.snapshot, fd)
        if op == clean.GET_FLAGS:
            return struct.pack('=Q', self.state)
        self.assertEqual(clean.SET_FLAGS, op)
        self.state, = struct.unpack('=Q', data)
        self.changes.append(self.state)

    def plan(self):
        return clean.cache_files(self.enterContext(ExitStack()), self.snapshot, self.account, self.home.stat().st_ino)

    def test_preview_then_remove_just_index_and_lock(self):
        folder, files = self.plan()
        self.assertEqual(self.changes, [])
        self.assertTrue(self.index.is_file() and self.lock.is_file())
        clean.remove(self.snapshot, folder, files)
        self.assertEqual(self.changes, [0, clean.READ_ONLY])
        self.assertEqual(list(self.cache.iterdir()), [self.note])
        self.assertEqual(self.note.read_text(), 'other file')
        self.assertEqual(self.plan()[1], {})

    def test_failed_unlink_restores_read_only(self):
        folder, files = self.plan()
        with patch.object(clean.os, 'unlink', side_effect=OSError), self.assertRaises(OSError):
            clean.remove(self.snapshot, folder, files)
        self.assertEqual(self.changes, [0, clean.READ_ONLY])
        self.assertTrue(self.index.is_file() and self.lock.is_file())

    def test_different_file_after_preview_is_never_unlinked(self):
        folder, files = self.plan()
        self.note.replace(self.index)
        with self.assertRaises(ValueError):
            clean.remove(self.snapshot, folder, files)
        self.assertEqual(self.index.read_text(), 'other file')
        self.assertEqual(self.state, clean.READ_ONLY)

    def test_rejects_bad_signatures_links_and_unexpected_parents(self):
        self.lock.write_bytes(b'other')
        with self.assertRaises(ValueError):
            self.plan()
        self.lock.unlink()
        self.lock.symlink_to(self.note)
        with self.assertRaises(ValueError):
            self.plan()
        self.lock.unlink()
        self.lock.hardlink_to(self.note)
        with self.assertRaises(ValueError):
            self.plan()
        other = self.cache.with_name('renamed')
        self.cache.rename(other)
        self.cache.symlink_to(other)
        with self.assertRaises(OSError):
            self.plan()
        self.assertEqual(self.changes, [])

    def test_skip_read_write_snapshots_and_unrelated_or_received_volumes(self):
        label = '2026-12-28 15.01'
        home = b'h' * 16
        parent = os.fstat(self.snapshot).st_ino
        data = [1, label.encode(), 1, parent, 12, 1, b's' * 16, home, bytes(16), 11, 11, 0, 0]
        with patch.object(clean, 'volume', return_value=data):
            def check():
                return clean.local_snapshot(self.snapshot, label, self.snapshot, home)
            self.assertEqual(check(), (b's' * 16, True))
            for field, value in ((1, b'wrong name'), (3, parent+1), (7, b'z'*16),
                                 (8, b'r'*16), (11, 5), (12, 6)):
                old, data[field] = data[field], value
                with self.assertRaises(ValueError):
                    check()
                data[field] = old
            self.state = 0
            with self.assertRaises(ValueError):
                check()
        self.assertEqual(self.changes, [])

    def test_filtered_backup_is_recognized_but_never_eligible_for_writes(self):
        label = '2026-12-28 15.01'
        home, draft = b'h' * 16, b'd' * 16
        data = [1, label.encode(), 1, 123, 12, 1, b's' * 16, draft, bytes(16), 11, 11, 0, 0]
        root = SimpleNamespace(st_uid=0, st_ino=123)
        with patch.object(clean, 'volume', return_value=data), patch.object(clean.os, 'fstat', return_value=root), \
                patch.object(clean.os, 'getxattr', return_value=home + draft) as lineage:
            def check():
                return clean.local_snapshot(self.snapshot, label, self.snapshot, home)
            self.assertEqual(check(), (b's' * 16, False))
            root.st_uid = 1000
            with self.assertRaises(ValueError):
                check()
            root.st_uid = 0
            lineage.return_value = home + b'other'
            with self.assertRaises(ValueError):
                check()
        self.assertEqual(self.changes, [])
