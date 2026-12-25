"""Disk Usage never needs to scan or trash the tester's personal data."""
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get('MONET_FIND_TEST_SOURCE', str(ROOT / 'linux/share/monet')))
from monet_files.usage import can_trash, scan

try:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit
except ImportError:
    QApplication = None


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

    def show_folder(self, folder):
        from monet_files.usage_window import Usage
        self.app = QApplication.instance() or QApplication([])
        window = Usage(folder)
        self.addCleanup(window.close)
        window.show()
        self.assertTrue(QTest.qWaitForWindowActive(window, 1000))
        return window

    def wait_for_scan(self, window):
        deadline = time.monotonic() + 4
        while window.worker and time.monotonic() < deadline:
            time.sleep(.01)
            self.app.processEvents()
        self.assertIsNone(window.worker)
        self.assertTrue(window.report.complete)
        QTest.qWait(20)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_copy_and_drag_from_disk_usage_leave_source_alone_across_tabs(self):
        source = self.downloads / 'Demo #1 50%.zip'
        source.write_bytes(b'example')
        window = self.show_folder(self.root)
        self.wait_for_scan(window)
        clipboard = self.app.clipboard()
        self.addCleanup(clipboard.clear)
        self.assertTrue(window.list.dragEnabled())
        self.assertFalse(window.list.acceptDrops())
        self.assertEqual(window.rows.supportedDragActions(), Qt.CopyAction)
        for tab, path in enumerate([self.downloads, source]):
            window.tabs.setCurrentIndex(tab)
            window.search.setText(path.name)
            window.search.setFocus()
            window.search.selectAll()
            QTest.keyClick(window.search, Qt.Key_C, Qt.ControlModifier)
            self.assertEqual(clipboard.text(), path.name)
            self.assertFalse(clipboard.mimeData().hasUrls())
            window.list.setFocus()
            index = window.rows.index(0, 0)
            window.list.setCurrentIndex(index)
            QTest.keyClick(window.list, Qt.Key_C, Qt.ControlModifier)
            self.assertEqual([u.toLocalFile() for u in clipboard.mimeData().urls()], [str(path)])
            self.assertEqual([u.toLocalFile() for u in window.rows.mimeData([index]).urls()], [str(path)])
            QTest.keyClick(window.list, Qt.Key_C, Qt.ControlModifier | Qt.ShiftModifier)
            self.assertEqual(clipboard.text(), str(path))
            self.assertFalse(clipboard.mimeData().hasUrls())
        self.assertEqual(source.read_bytes(), b'example')

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_disk_copy_menu_closes_before_a_filter_can_replace_its_item(self):
        for name in ['One.txt', 'Two.txt']:
            (self.downloads / name).touch()
        window = self.show_folder(self.downloads)
        self.wait_for_scan(window)
        self.assertEqual(window.rows.rowCount(), 2)
        second = window.rows.index(1, 0)
        window.list.customContextMenuRequested.emit(window.list.visualRect(second).center())
        self.assertTrue(window.menu.isVisible())
        self.assertEqual(window.current().path.name, 'Two.txt')
        window.search.setText('One')
        self.assertFalse(window.menu.isVisible())

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_preview_follows_the_selected_item_and_never_steals_spaces_in_filter(self):
        source = self.root / 'Old notes.txt'
        source.write_text('Inspect before cleanup')
        window = self.show_folder(self.root)
        self.wait_for_scan(window)
        with patch('monet_files.preview.show') as show:
            window.search.setFocus()
            window.search.setText('Old')
            QTest.keyClick(window.search, Qt.Key_Space)
            self.assertEqual(window.search.text(), 'Old ')
            show.assert_not_called()
            window.list.setCurrentIndex(window.rows.index(0, 0))
            self.assertTrue(window.preview_button.isVisible())
            self.assertFalse(window.explore.isVisible())
            window.preview_button.click()
            show.assert_called_once_with(str(source), parent=window)
            self.assertIs(window.focusWidget(), window.list)
            window.search.clear()
            index = next(window.rows.index(i, 0) for i, row in enumerate(window.rows.rows)
                         if row.path == self.downloads)
            with patch.object(window.menu, 'popup'):
                window.context_menu(window.list.visualRect(index).center())
            self.assertTrue(window.explore.isVisible())
            self.assertTrue(window.explore.isEnabled())
            self.assertFalse(window.preview_button.isVisible())
            action = next(a for a in window.menu.actions() if a.shortcut().toString() == 'Space')
            self.assertFalse(action.autoRepeat())
            action.trigger()
            show.assert_called_with(str(self.downloads), parent=window)
            self.assertEqual(window.folder, self.root)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_inspect_cleanup_suggestion_in_place_and_close_with_space(self):
        source = self.downloads / 'Résumé #1.txt'
        source.write_text('My old download')
        os.utime(source, (1, 1))
        window = self.show_folder(self.root)
        self.wait_for_scan(window)
        window.downloads = self.downloads
        window.refresh()
        self.wait_for_scan(window)
        window.tabs.setCurrentIndex(2)
        window.search.setText('Résumé')
        window.list.setFocus()
        window.list.setCurrentIndex(window.rows.index(0, 0))
        self.assertEqual(window.current().path, source)
        seen = []
        original = QDialog.exec

        def capture(dialog):
            def read():
                text = dialog.findChild(QPlainTextEdit)
                if text and text.isVisible():
                    seen.append((dialog.windowTitle(), text.toPlainText()))
                    timer.stop()
                    QTest.keyClick(dialog, Qt.Key_Space)

            timer = QTimer(dialog)
            timer.timeout.connect(read)
            timer.start(40)
            QTimer.singleShot(5000, dialog, dialog.reject)
            return original(dialog)

        with patch.object(QDialog, 'exec', capture), patch('monet_files.usage_window.subprocess.Popen') as start:
            QTest.keyClick(window.list, Qt.Key_Space)
            QTest.qWait(60)
            start.assert_not_called()
        self.assertEqual(seen, [(source.name, 'My old download')])
        self.assertEqual(source.read_text(), 'My old download')
        self.assertIs(window.focusWidget(), window.list)
        self.assertEqual(window.current().path, source)
        self.assertEqual(window.tabs.currentIndex(), 2)
        self.assertEqual(window.search.text(), 'Résumé')

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_cleanup_keeps_reason_before_long_path_on_a_small_display(self):
        source = self.downloads / ('Deep folder ' * 10) / 'Cards' / 'Old notes.txt'
        source.parent.mkdir(parents=True)
        source.write_text('Inspect before cleanup')
        os.utime(source, (1, 1))
        window = self.show_folder(self.root)
        self.wait_for_scan(window)
        rows = window.rows
        item = self.read().suggestions[0]
        rows.change([item], item.size, self.root)
        metrics = window.list.fontMetrics()
        full = rows.detail(item)
        reason = full.split('  ·  ')[0]
        short = reason + '  ·  …/Cards'
        self.assertEqual(rows.detail(item, metrics, metrics.horizontalAdvance(reason)), reason)
        self.assertEqual(rows.detail(item, metrics, metrics.horizontalAdvance(short)), short)
        self.assertEqual(rows.detail(item, metrics, metrics.horizontalAdvance(full)), full)
        self.assertIn(str(source.parent), rows.index(0, 0).data(Qt.AccessibleTextRole))
        self.assertEqual(rows.index(0, 0).data(Qt.ToolTipRole), str(source))
        rows.change([item], item.size, source.parent)
        self.assertEqual(rows.detail(item, metrics, 4096), reason)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_long_path_fits_small_display_and_can_be_copied(self):
        folder = self.root / ('Development ' * 10 + 'Archive')
        folder.mkdir()
        for i in range(30):
            (folder / f'Report {i}.txt').write_bytes(b'test')
        window = self.show_folder(folder)
        self.wait_for_scan(window)
        window.search.setText('Report 1')
        window.list.setCurrentIndex(window.rows.index(5, 0))
        selected = window.current()
        self.assertIsNotNone(selected)
        window.search.setFocus()
        for width, height in [(632, 410), (500, 410), (760, 690)]:
            window.resize(width, height)
            QTest.qWait(50)
            self.assertEqual((window.width(), window.height()), (width, height))
            self.assertEqual(window.current(), selected)
            self.assertTrue(window.list.viewport().rect().contains(window.list.visualRect(window.list.currentIndex())))
            self.assertEqual(window.rows.rowCount(), 11)
            self.assertTrue(window.search.hasFocus())
            self.assertTrue(window.rect().contains(window.remove.geometry()))
            for i in range(window.tabs.count()):
                self.assertTrue(window.tabs.rect().contains(window.tabs.tabRect(i)))
            self.assertGreaterEqual(window.list.viewport().height(), 58)
            self.assertIsNone(window.worker)
        window.path.setFocus()
        self.assertTrue(window.path.isReadOnly())
        QTest.keyClick(window.path, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClick(window.path, Qt.Key_C, Qt.ControlModifier)
        self.assertEqual(self.app.clipboard().text(), str(folder))

        # If the user scrolled away from a selection, keep reading there.
        window.list.verticalScrollBar().setValue(0)
        window.list.setCurrentIndex(window.rows.index(9, 0))
        window.list.verticalScrollBar().setValue(0)
        window.resize(590, 420)
        QTest.qWait(50)
        self.assertEqual(window.list.verticalScrollBar().value(), 0)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_folder_and_tab_history_keeps_filter_selection_and_scroll(self):
        for i in range(60):
            folder = self.root / f'Work {i:03}'
            folder.mkdir()
            (folder / 'Video.clip').write_bytes(b'v' * 4096)
        window = self.show_folder(self.root)
        self.wait_for_scan(window)
        window.search.setText('Work')
        window.list.setFocus()
        window.list.setCurrentIndex(window.rows.index(39, 0))
        window.list.verticalScrollBar().setValue(2100)
        first = window.page()
        self.assertEqual(first.selected, self.root / 'Work 039')
        self.assertGreater(first.scroll, 0)
        self.assertIn('60', window.hint.text())
        QTest.keyClick(window.list, Qt.Key_C, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(self.app.clipboard().text(), str(first.selected))
        window.tabs.setCurrentIndex(1)
        self.assertFalse(window.search.text())
        window.search.setText('Video')
        window.list.setCurrentIndex(window.rows.index(24, 0))
        largest = window.page()
        window.tabs.setCurrentIndex(0)
        self.assertEqual(window.page(), first)
        QTest.keyClick(window.list, Qt.Key_Return)
        self.wait_for_scan(window)
        self.assertEqual(window.folder, first.selected)
        window.tabs.setCurrentIndex(1)
        window.search.setText('clip')
        window.list.setCurrentIndex(window.rows.index(0, 0))
        child = window.page()
        QTest.keyClick(window.list, Qt.Key_Left, Qt.AltModifier)
        self.assertEqual(window.folder, self.root)
        self.assertEqual(window.page(), first)
        window.tabs.setCurrentIndex(1)
        self.assertEqual(window.page(), largest)
        QTest.keyClick(window.list, Qt.Key_Right, Qt.AltModifier)
        self.assertEqual(window.tabs.currentIndex(), 1)
        self.assertEqual(window.page(), child)
        QTest.keyClick(window.list, Qt.Key_F5)
        self.wait_for_scan(window)
        self.assertEqual(window.page(), child)
        child.selected.unlink()
        window.refresh()
        self.wait_for_scan(window)
        self.assertIsNone(window.current())
        self.assertFalse(window.remove.isEnabled())
        self.assertEqual(window.search.text(), 'clip')
        window.previous()
        self.wait_for_scan(window)
        self.assertEqual(window.rows.rowCount(), 59)
        window.tabs.setCurrentIndex(0)
        self.assertEqual(window.current().path, first.selected)
        window.open(self.downloads)
        self.assertFalse(window.forward.isEnabled())

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_late_drive_response_cannot_overwrite_another_folder(self):
        from monet_files.usage_window import Scan
        entered, release = threading.Event(), threading.Event()
        real = os.statvfs

        def delayed(path):
            if path == self.root:
                entered.set()
                release.wait(3)
                return real(path)
            if path == self.downloads:
                raise OSError('capacity unavailable')
            return real(path)

        with patch('monet_files.usage_window.os.statvfs', delayed):
            try:
                window = self.show_folder(self.root)
                self.assertTrue(entered.wait(1))
                self.assertIsInstance(window.worker, Scan)
                window.open(self.downloads)
                self.wait_for_scan(window)
            finally:
                release.set()
            for worker in window.findChildren(Scan):
                self.assertTrue(worker.wait(1000))
            self.app.processEvents()
            self.assertEqual(window.report.folder, self.downloads)
            self.assertFalse(window.capacity.text())
            self.assertFalse(window.meter.isVisible())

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

    def test_cleanup_excludes_linked_and_unfinished_downloads(self):
        for name in ('shared', 'image.iso.part', 'Movie.CRDOWNLOAD', 'Media.!qB', 'App.download'):
            file = self.downloads / name
            file.write_bytes(b'0' * 4096)
            os.utime(file, (1, 1))
        (self.root / 'other copy').hardlink_to(self.downloads / 'shared')
        result = self.read()
        self.assertEqual(len(result.largest), 5)
        self.assertFalse(result.suggestions)

    @patch('monet_files.usage.MIB', 1)
    def test_home_used_as_cache_does_not_make_my_documents_cleanup_candidates(self):
        document = self.root / 'report'
        document.write_bytes(b'0' * 4096)
        os.utime(document, (1, 1))
        with patch.object(Path, 'home', return_value=self.root):
            self.assertFalse(scan(self.root, self.downloads, self.root, self.trash).suggestions)

    def test_parents_of_protected_folders_and_mounts_are_protected(self):
        folder = self.root / 'Personal'
        (folder / 'Documents').mkdir(parents=True)
        item = next(i for i in self.read().items if i.path == folder)
        self.assertTrue(can_trash(item, self.root, self.trash))
        self.assertFalse(can_trash(item, self.root, self.trash, {folder / 'Documents'}))
        with patch('monet_files.usage.mounted_folders', return_value={str(folder / 'Media')}):
            self.assertFalse(can_trash(item, self.root, self.trash))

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
