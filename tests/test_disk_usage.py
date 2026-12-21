"""Disk Usage never needs to scan or trash the tester's personal data."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'linux/share/monet'))
from monet_files.usage import can_trash, scan


class DiskUsageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.downloads, self.cache, self.trash = [self.root / name for name in ('Downloads', '.cache', 'Trash')]
        for p in (self.downloads, self.cache, self.trash):
            p.mkdir()

    def read(self, **kwargs):
        return scan(self.root, self.downloads, self.cache, self.trash, **kwargs)

    def test_sizes_are_allocated_not_apparent_and_links_never_double_count(self):
        folder = self.root / 'Videos'
        folder.mkdir()
        big = folder / 'film'
        big.write_bytes(b'a' * 262144)
        (folder / 'again').hardlink_to(big)
        (folder / 'link').symlink_to(self.root)
        with (folder / 'sparse').open('wb') as stream:
            stream.truncate(10**10)
        result = self.read()
        self.assertEqual(result.items[0].path, folder)
        self.assertEqual(result.items[0].size, (big.stat().st_blocks + folder.stat().st_blocks) * 512)
        self.assertEqual(len(result.largest), 1)
        self.assertEqual(result.largest[0].size, big.stat().st_blocks * 512)
        self.assertTrue(result.complete)
        self.assertEqual(result.skipped, 0)
        self.assertIsNone(self.read(cancelled=lambda: True))

    def test_older_downloads_are_review_only(self):
        old = self.downloads / 'old'
        for path in (old, self.trash / 'old', self.root / 'old', self.cache / 'tiny'):
            path.write_bytes(b'old')
            os.utime(path, (1, 1))
        (self.downloads / 'recent').write_bytes(b'new')
        result = self.read()
        self.assertEqual([item.path for item in result.suggestions], [old])
        self.assertTrue(old.exists())
        self.assertEqual(result.suggestions[0].reason, 'old')

    def test_protected_and_replaced_items_cannot_be_trashed(self):
        path = self.downloads / 'review.txt'
        path.write_text('review')
        report = self.read()
        check = lambda item: can_trash(item, self.root, self.trash, {self.downloads})
        for item in report.items:
            self.assertFalse(check(item))
        item = report.largest[0]
        self.assertTrue(check(item))
        path.rename(self.root / 'preserved')
        path.symlink_to(self.root / 'preserved')
        self.assertFalse(check(item))
        path.unlink()
        path.write_text('new')
        self.assertFalse(check(item))

    @patch('monet_files.usage.MIB', 1)
    def test_old_graphics_caches_are_excluded_from_cleanup_ideas(self):
        for folder in ('mesa_shader_cache', 'nvidia/GLCache', 'Steam', 'browser'):
            path = self.cache / folder / 'cache.bin'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'0' * 4096)
            os.utime(path, (1, 1))
        self.assertEqual([item.path for item in self.read().suggestions], [self.cache / 'browser/cache.bin'])

    def test_top_files_and_ideas_are_bounded_and_largest_first(self):
        for index in range(120):
            path = self.downloads / str(index)
            path.write_bytes(b'x' * (100000 if index == 118 else 100))
            os.utime(path, (1, 1))
        result = self.read()
        for items in (result.suggestions, result.largest):
            self.assertEqual(len(items), 100)
            self.assertEqual(items[0].path.name, '118')


if __name__ == '__main__':
    unittest.main()
