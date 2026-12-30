"""Disk Usage never needs to scan or trash the tester's personal data."""
import errno
from dataclasses import replace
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
from monet_files.usage import PREVIEW, ScanIndex, can_trash, scan
from monet_files.usage_changes import ENTRIES, PER_DIRECTION, ROOTS, Mount, Sample, ScanHistory, Scope, compare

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

    @unittest.skipUnless(QApplication, 'requires Qt')
    def test_capacity_keeps_the_same_decimal_as_settings_for_large_drives(self):
        from monet_files.usage_window import amount, capacity_amount
        for value in (9_800_000_000, 10_400_000_000, 268_900_000_000, 1_500_000_000_000):
            self.assertEqual(capacity_amount(value), amount(value))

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

    def scope(self, root=None, generation='301'):
        root = root or self.root
        return Scope(root, Mount(root, '1', '/dev/sample', 'ext4'), generation, (1, 2), frozenset())

    def test_comparison_rejects_replaced_drives_roots_and_different_exclusions(self):
        scope = self.scope()
        a = Sample(scope, 100, 10, 0, False, (('Photo', 10, False),))
        for different in (replace(scope, generation='302'), replace(scope, directory=(1, 3)),
                          replace(scope, root=self.downloads), replace(scope, excluded=frozenset({'/media'})),
                          replace(scope, mount=replace(scope.mount, device='/dev/other'))):
            change = compare(a, replace(a, scope=different, total=20, finished=110))
            self.assertIsNone(change.previous)
            self.assertIsNone(change.net)
            self.assertEqual(change.changes, ())

    def test_history_limits_scopes_and_retains_two_samples_per_root(self):
        history = ScanHistory()
        for i in range(ROOTS + 2):
            scope = self.scope(self.root / str(i))
            for tick in range(3):
                history.accept(Sample(scope, tick, 10, 0, False, ()))
        self.assertEqual(len(history.samples), ROOTS)
        self.assertNotIn(self.root / '1', history.samples)
        for pair in history.samples.values():
            self.assertEqual([s.finished for s in pair], [1, 2])

    def test_comparison_keeps_both_directions_and_never_treats_truncation_as_removal(self):
        from monet_files.usage import Item
        history, scope = ScanHistory(), self.scope()
        report = self.read()
        items = [Item(self.root / str(i), 10000 - i, False, ()) for i in range(ENTRIES + 1)]
        older, _ = ScanHistory.prepare(replace(report, items=items), scope, {}, 10)
        self.assertEqual(len(older.entries), ENTRIES)
        self.assertTrue(older.limited)
        history.accept(older)
        items[0] = replace(items[0], path=self.root / 'untracked')
        for i in range(1, 101):
            items[i] = replace(items[i], size=items[i].size + (i if i % 2 else -i))
        _, changes = ScanHistory.prepare(replace(report, items=items), scope, history.baselines(), 11)
        self.assertTrue(changes.limited)
        self.assertEqual(len(changes.changes), 2 * PER_DIRECTION)
        self.assertEqual([row.delta for row in changes.changes[:2]], [-100, 99])
        self.assertTrue(all(row.before and row.after for row in changes.changes))
        self.assertEqual(ScanHistory.prepare(replace(report, complete=False), scope, {}, 12), (None, None))

    def test_scope_must_stay_stable_until_the_walk_finishes(self):
        for name, answers in [('monet_files.usage.ScanIndex.mount_generation', ['12', '13']),
                              ('monet_files.usage.mounted_folders', [set(), {str(self.downloads)}])]:
            with patch(name, side_effect=answers), self.assertRaises(OSError) as exc:
                self.read(index=ScanIndex())
            self.assertEqual(exc.exception.errno, errno.ESTALE)

    def test_growth_needs_two_complete_measurements_and_both_thresholds(self):
        from monet_files.usage import Item
        from monet_files.usage_changes import GROWTH_BYTES
        item = Item(self.root / 'index', 4 * GROWTH_BYTES, False, ())
        old = Sample(self.scope(), 1, item.size, 0, False, (), (item,))
        new = replace(old, finished=2, watched=(replace(item, size=item.size + GROWTH_BYTES),))
        alert, = compare(old, new).alerts
        self.assertEqual((alert.path, alert.delta), (item.path, GROWTH_BYTES))
        self.assertFalse(compare(new, old).alerts)
        for invalid in [replace(old, watched=()), replace(old, skipped=1),
                        replace(old, scope=self.scope(generation='other')),
                        replace(old, watched=(replace(item, path=self.root / 'other'),))]:
            self.assertFalse(compare(invalid, new).alerts)
        for size, delta in [(100, GROWTH_BYTES - 1), (10 * GROWTH_BYTES, GROWTH_BYTES)]:
            smaller = replace(old, watched=(replace(item, size=size),))
            larger = replace(new, watched=(replace(item, size=size + delta),))
            self.assertFalse(compare(smaller, larger).alerts)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_growth_breakdown_uses_measured_index_and_backup_without_another_walk(self):
        from monet_files.usage_window import FileButton
        data = self.root / 'data'
        database = data / 'baloo/index'
        backup = self.root / 'Monet Backup'
        paths = (database, backup / 'copy', self.downloads / 'Monet Backup/copy')
        for path in paths:
            path.parent.mkdir(parents=True)
            path.write_bytes(b'1' * 4096)
        with patch.dict(os.environ, XDG_DATA_HOME=str(data)), \
                patch.object(ScanIndex, 'mount_at', return_value=self.scope().mount), \
                patch.object(ScanIndex, 'mount_generation', return_value='301'), \
                patch('monet_files.usage_changes.GROWTH_BYTES', 4096), \
                patch('monet_files.usage_window.scan', wraps=scan) as walk:
            window = self.show_folder(self.root)
            self.wait_for_scan(window)
            self.assertFalse(window.report.comparison.alerts)
            for path in paths:
                path.write_bytes(b'2' * 32768)
            window.refresh()
            self.wait_for_scan(window)
            self.assertEqual({a.path for a in window.report.comparison.alerts}, {database, backup})

            def open_first():
                dialog = self.app.activeModalWidget()
                buttons = dialog.findChildren(FileButton)
                if buttons:
                    buttons[0].click()
                else:
                    dialog.reject()

            QTimer.singleShot(20, open_first)
            window.details.click()
            self.assertIn(window.folder, (database.parent, backup))
            self.assertTrue(window.report.complete)
            window.previous()
            self.assertEqual(walk.call_count, 2)
            window.refresh()
            self.wait_for_scan(window)
            self.assertFalse(window.report.comparison.alerts)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_scan_changes_follow_refresh_and_history_while_removed_rows_are_read_only(self):
        from monet_files.usage_window import CHANGES
        removed = self.root / 'Removed'
        removed.write_bytes(b'old')
        old_size = removed.stat().st_blocks * 512
        with patch.object(ScanIndex, 'mount_generation', return_value='301'), \
                patch('monet_files.usage_window.scan', wraps=scan) as walk:
            window = self.show_folder(self.root)
            self.wait_for_scan(window)
            window.tabs.setCurrentIndex(CHANGES)
            self.assertTrue(window.empty.isVisible())
            first = window.report.comparison.finished
            removed.unlink()
            added = self.downloads / 'New'
            added.write_bytes(b'a' * 32768)
            os.link(added, self.downloads / 'Another name')
            window.reload.click()
            self.wait_for_scan(window)
            current = window.report.comparison
            self.assertEqual(current.previous, first)
            expected = added.stat().st_blocks * 512
            self.assertEqual(current.net, expected - old_size)
            self.assertEqual([(row.path, row.delta) for row in window.rows.rows],
                             [(self.downloads, expected), (removed, -old_size)])
            self.assertTrue(window.empty.isHidden())
            index = window.rows.index(1, 0)
            window.list.setCurrentIndex(index)
            self.assertFalse(window.reveal.isEnabled())
            self.assertFalse(window.remove.isEnabled())
            self.assertFalse(window.rows.flags(index) & Qt.ItemIsDragEnabled)
            self.assertIsNone(window.rows.mimeData([index]))
            with patch('monet_files.usage_window.subprocess.Popen') as launch:
                window.activate(index)
                window.show_file()
                window.preview()
                launch.assert_not_called()
            window.search.setText('down')
            self.assertEqual(window.rows.rowCount(), 1)
            window.activate(window.rows.index(0, 0))
            self.assertEqual(window.folder, self.downloads)
            window.previous()
            self.assertEqual(window.tabs.currentIndex(), CHANGES)
            self.assertEqual(window.search.text(), 'down')
            self.assertEqual(window.report.comparison, current)
            self.assertEqual(walk.call_count, 2)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_incomplete_coverage_hides_unknown_losses_and_keeps_good_baseline(self):
        from monet_files.usage_window import CHANGES, space_sections
        private = self.downloads / 'Private'
        private.mkdir()
        (private / 'hidden').write_bytes(b'x' * 16384)
        original_open = os.open

        def guarded(path, *args, **kwargs):
            if str(path) == str(private):
                raise PermissionError(errno.EACCES, 'private')
            return original_open(path, *args, **kwargs)

        with patch.object(ScanIndex, 'mount_generation', return_value='301'):
            window = self.show_folder(self.root)
            self.wait_for_scan(window)
            first = window.report.comparison.finished
            window.tabs.setCurrentIndex(CHANGES)
            (self.cache / 'new').write_bytes(b'x' * 8192)
            with patch('monet_files.usage.os.open', guarded):
                for _ in range(2):
                    window.refresh()
                    self.wait_for_scan(window)
                    self.assertEqual(window.report.unreadable, ((private, errno.EACCES),))
                    self.assertEqual(window.report.comparison.previous, first)
                    self.assertIsNone(window.report.comparison.net)
                    self.assertEqual([r.path for r in window.rows.rows], [self.cache])
                    self.assertIn(str(private), str(space_sections(window.report, window.drive, 0)))
            window.refresh()
            self.wait_for_scan(window)
            self.assertEqual(window.report.comparison.previous, first)
            self.assertEqual([r.path for r in window.rows.rows], [self.cache])

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_cancelled_and_retired_walk_cannot_advance_history(self):
        release, entered = threading.Event(), threading.Event()

        def late(*args, **kwargs):
            result = scan(*args, **kwargs)
            entered.set()
            release.wait(4)
            return result

        with patch.object(ScanIndex, 'mount_generation', return_value='301'):
            window = self.show_folder(self.root)
            self.wait_for_scan(window)
            first = window.report.comparison.finished
            (self.root / 'New').write_bytes(b'x' * 8192)
            with patch('monet_files.usage_window.scan', late):
                window.refresh()
                retired = window.worker
                try:
                    self.assertTrue(entered.wait(2))
                    window.stop.click()
                finally:
                    release.set()
                    retired.join(2)
            self.app.processEvents()
            self.assertEqual(len(window.scans.samples[self.root]), 1)
            window.refresh()
            self.wait_for_scan(window)
            self.assertEqual(window.report.comparison.previous, first)
            self.assertGreater(window.report.comparison.net, 0)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_drive_sample_and_live_free_space_are_separate(self):
        from monet_files.usage import Reading
        from monet_files.usage_window import amount, space_sections, capacity_amount
        old = os.statvfs_result((4096, 4096, 10000, 3000, 2500, 0, 0, 0, 0, 0))
        live = os.statvfs_result((4096, 4096, 10000, 2000, 1500, 0, 0, 0, 0, 0))
        reading = Reading(self.root, 123, old, self.scope(), 3)
        report = replace(self.read(), reading=reading, size=4096 * 6000)
        parts = space_sections(report, live, 321)
        self.assertIn(capacity_amount(1500 * 4096), parts[0][1])
        self.assertIn(capacity_amount(500 * 4096), parts[0][1])
        self.assertIn(capacity_amount(7000 * 4096), parts[2][1])
        self.assertIn(amount(1000 * 4096), parts[2][1])
        self.assertIn('3', parts[-2][1])
        overlap = space_sections(replace(report, size=4096 * 8000), live, 321)
        self.assertIn(amount(1000 * 4096), overlap[2][1])
        self.assertNotEqual(overlap[2][1], parts[2][1])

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

        with patch.object(QDialog, 'exec', capture), patch('monet_files.usage_window.subprocess') as commands:
            QTest.keyClick(window.list, Qt.Key_Space)
            QTest.qWait(60)
            commands.Popen.assert_not_called()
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
    def test_drill_down_reuses_one_walk_including_partial_folders_and_all_tabs(self):
        share = self.downloads / 'share'
        large = share / '90'
        small = share / '10'
        locked = large / 'unreadable'
        locked.mkdir(parents=True)
        small.mkdir()
        (small / 'small').write_bytes(b'x' * 4096)
        film = large / 'old movie'
        film.write_bytes(b'x' * 36864)
        os.utime(film, (1, 1))
        original_open = os.open

        def guarded(path, *args, **kwargs):
            if str(path) == str(locked):
                raise PermissionError(errno.EACCES, 'private')
            return original_open(path, *args, **kwargs)

        def walk_downloads(path, downloads, *args, **kwargs):
            return scan(path, self.downloads, *args, **kwargs)

        with patch('monet_files.usage_window.scan', side_effect=walk_downloads) as walk, \
                patch('monet_files.usage.os.open', guarded):
            window = self.show_folder(self.root)
            self.wait_for_scan(window)
            with patch('monet_files.usage.os.scandir', side_effect=AssertionError('second directory walk')):
                for path in (self.downloads, share, large):
                    row = window.rows.rows[0]
                    self.assertEqual(row.path, path)
                    self.assertTrue(row.partial)
                    window.activate(window.rows.index(0, 0))
                    self.assertIsNone(window.worker)
                    self.assertEqual(window.folder, path)
                    self.assertEqual(window.report.skipped, 1)
                    self.assertEqual(window.report.size, sum(r.size for r in window.rows.rows))
                    self.assertEqual(window.report.largest[0].path, film)
                    self.assertEqual(window.report.suggestions[0].reason, 'old')
                window.up.click()
                self.assertEqual(window.folder, share)
                window.open(small)
                self.assertEqual(window.report.skipped, 0)
                self.assertEqual(window.report.largest[0].path, small / 'small')
                window.previous()
                window.next_folder()
                self.assertEqual(window.folder, small)
                self.assertEqual(walk.call_count, 1)
            (small / 'new file').touch()
            window.refresh()
            self.wait_for_scan(window)
            self.assertEqual(walk.call_count, 2)
            self.assertEqual(window.rows.rowCount(), 2)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_entering_a_live_partial_folder_keeps_the_same_scan_and_selection(self):
        inside = self.downloads / 'share'
        inside.mkdir()
        for i in range(530):
            (inside / str(i)).write_bytes(b'x')
        release = threading.Event()

        def paused(*args, progress, **kwargs):
            def preview(report):
                progress(report)
                release.wait(5)
            return scan(*args, progress=preview, **kwargs)

        with patch('monet_files.usage.time', wraps=time) as clock, \
                patch('monet_files.usage_window.scan', side_effect=paused) as walk:
            clock.monotonic.side_effect = range(1000)
            window = self.show_folder(self.root)
            worker = window.worker
            try:
                deadline = time.monotonic() + 2
                while not window.report and time.monotonic() < deadline:
                    time.sleep(.01)
                    self.app.processEvents()
                self.assertIsNotNone(window.report)
                self.assertFalse(window.report.complete)
                for folder in (self.downloads, inside):
                    window.activate(window.rows.index(0, 0))
                    self.assertEqual(window.folder, folder)
                    self.assertIs(window.worker, worker)
                    self.assertFalse(worker.stop.is_set())
                window.list.setCurrentIndex(window.rows.index(4, 0))
                selected = window.current().path
            finally:
                release.set()
            self.wait_for_scan(window)
            self.assertEqual(window.folder, inside)
            self.assertEqual(window.rows.rowCount(), 530)
            self.assertEqual(window.current().path, selected)
            window.previous()
            self.assertTrue(window.report.complete)
            window.previous()
            self.assertTrue(window.report.complete)
            self.assertEqual(window.folder, self.root)
            self.assertEqual(walk.call_count, 1)

    def test_cached_rankings_include_files_outside_the_parents_top_hundred(self):
        sub = self.downloads / 'nested'
        sub.mkdir()
        for i in range(110):
            (self.root / str(i)).write_bytes(b'x' * 16384)
            child = sub / str(i)
            child.write_bytes(b'y')
            os.utime(child, (1, 1))
        index = ScanIndex()
        result = self.read(index=index)
        self.assertTrue(all(item.path.parent == self.root for item in result.largest))
        for path in (self.downloads, sub):
            expected = scan(path, self.downloads, self.cache, self.trash)
            self.assertEqual(index.lookup(path), expected)
            self.assertEqual(len(expected.largest), 100)
            self.assertEqual(len(expected.suggestions), 100)
        self.assertIsNone(index.lookup(self.root.parent))

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_wide_cached_listing_cannot_replace_the_view_after_back(self):
        for i in range(2600):
            (self.downloads / f'cached entry {i:04}').touch()
        window = self.show_folder(self.root)
        self.wait_for_scan(window)
        self.assertTrue(window.index.large(self.downloads))
        entered, release = threading.Event(), threading.Event()
        lookup = window.index.lookup

        def delayed(folder):
            if folder == self.downloads:
                entered.set()
                release.wait(5)
            return lookup(folder)

        with patch.object(window.index, 'lookup', delayed):
            window.open(self.downloads)
            listing = window.listing
            try:
                self.assertTrue(entered.wait(2))
                self.assertIsNone(window.worker)
                window.previous()
            finally:
                release.set()
                listing.join(2)
        self.app.processEvents()
        self.assertEqual(window.report.folder, self.root)
        window.next_folder()
        self.assertIsNone(window.worker)
        window.listing.join(2)
        self.app.processEvents()
        self.assertEqual(window.report.folder, self.downloads)
        self.assertEqual(window.rows.rowCount(), 2600)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_changed_mount_cannot_reuse_old_folder_sizes(self):
        window = self.show_folder(self.root)
        self.wait_for_scan(window)
        (self.downloads / 'on new drive').touch()
        with patch.object(window.index, 'mount_at', return_value=('changed', '/dev/new', 'ext4')):
            window.open(self.downloads)
            self.wait_for_scan(window)
        self.assertEqual([row.path.name for row in window.rows.rows], ['on new drive'])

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
                previous = window.worker
                self.assertIsInstance(previous, Scan)
                window.open(self.downloads)
                self.wait_for_scan(window)
            finally:
                release.set()
            previous.join(1)
            self.assertFalse(previous.is_alive())
            self.app.processEvents()
            self.assertEqual(window.report.folder, self.downloads)
            self.assertFalse(window.capacity.text())
            self.assertFalse(window.meter.isVisible())

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_quiet_drive_waits_for_a_result_without_polling(self):
        release = threading.Event()
        ticks = []

        def delayed(*args, **kwargs):
            release.wait(4)
            return scan(*args, **kwargs)

        with patch('monet_files.usage_window.scan', delayed):
            window = self.show_folder(self.root)
            try:
                window.poll.timeout.connect(lambda: ticks.append(True))
                QTest.qWait(170)
                self.assertEqual(ticks, [])
                self.assertTrue(window.poll.isActive())  # Still has a deadline.
            finally:
                release.set()
            self.wait_for_scan(window)
            self.assertEqual(ticks, [])
            self.assertFalse(window.poll.isActive())

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_stalled_capacity_read_reaches_its_deadline(self):
        from monet_files.usage_window import Scan
        release = threading.Event()

        def delayed(path):
            release.wait(4)
            raise OSError('removed')

        with patch.object(Scan, 'timeout', .25), patch('monet_files.usage_window.os.statvfs', delayed):
            window = self.show_folder(self.root)
            worker = window.worker
            try:
                deadline = time.monotonic() + 2
                while window.worker and time.monotonic() < deadline:
                    QTest.qWait(10)
                self.assertIsNone(window.worker)
                self.assertTrue(window.reload.isVisible())
                self.assertTrue(worker.stop.is_set())
                self.assertFalse(window.poll.isActive())
            finally:
                release.set()
                worker.join(1)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_stopping_after_selection_keeps_the_pending_trash_check(self):
        from dataclasses import replace
        release = threading.Event()
        partial = replace(self.read(), complete=False)

        def delayed(*args, progress, **kwargs):
            progress(partial)
            release.wait(5)

        with patch('monet_files.usage_window.scan', delayed), patch(
                'monet_files.usage_window.can_trash', return_value=True) as check:
            window = self.show_folder(self.root)
            worker = window.worker
            try:
                deadline = time.monotonic() + 2
                while not window.report and time.monotonic() < deadline:
                    QTest.qWait(10)
                self.assertIs(window.report, partial)
                window.list.setCurrentIndex(window.rows.index(1, 0))
                window.interrupt()
                deadline = time.monotonic() + 1
                while window.check and time.monotonic() < deadline:
                    QTest.qWait(10)
                self.assertTrue(window.remove.isEnabled())
                self.assertEqual(check.call_args.args[0], window.current())
                self.assertFalse(window.poll.isActive())
            finally:
                release.set()
                worker.join(1)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_retired_reader_wakes_the_latest_queued_refresh(self):
        gates = [threading.Event(), threading.Event()]
        entered = [threading.Event(), threading.Event()]
        waiting = []

        def delayed(*args, **kwargs):
            index = len(waiting)
            if index < 2:
                waiting.append(threading.current_thread())
                entered[index].set()
                gates[index].wait(5)
                raise OSError(errno.ENODEV, 'old scan')
            return scan(*args, **kwargs)

        with patch('monet_files.usage_window.scan', delayed):
            window = self.show_folder(self.root)
            try:
                for signal in entered:
                    self.assertTrue(signal.wait(1))
                    window.refresh()
                self.assertIsNone(window.worker.ident)
                gates[0].set()
                self.wait_for_scan(window)
                self.assertTrue(waiting[1].is_alive())
            finally:
                for gate in gates:
                    gate.set()
                for task in waiting:
                    task.join(1)
            self.app.processEvents()
            self.assertEqual(window.report, self.read())
            self.assertFalse(window.poll.isActive())

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_close_does_not_wait_for_a_stalled_mount(self):
        entered, release = threading.Event(), threading.Event()

        def delayed(path):
            entered.set()
            release.wait(3)
            raise OSError('removed')

        with patch('monet_files.usage_window.os.statvfs', delayed):
            window = self.show_folder(self.root)
            worker = window.worker
            try:
                self.assertTrue(entered.wait(1))
                window.close()
                self.assertTrue(worker.stop.is_set())
                self.assertTrue(worker.is_alive())
                self.assertFalse(window.poll.isActive())
            finally:
                release.set()
                worker.join(1)
            self.assertFalse(worker.is_alive())

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_refresh_on_stalled_drive_leaves_room_to_go_back(self):
        entered, release = threading.Event(), threading.Event()
        waiting = []

        def delayed(folder, *args, **kwargs):
            if folder == self.downloads:
                waiting.append(threading.current_thread())
                entered.set()
                release.wait(4)
                raise OSError(errno.ENODEV, 'disconnected')
            return scan(folder, *args, **kwargs)

        with patch('monet_files.usage_window.scan', delayed):
            window = self.show_folder(self.root)
            self.wait_for_scan(window)
            try:
                window.open(self.downloads)
                self.assertIsNone(window.worker)  # Already measured by the parent.
                window.refresh()
                self.assertTrue(entered.wait(1))
                for _ in range(25):
                    window.refresh()
                window.stop.click()
                self.assertIsNone(window.worker)
                self.assertTrue(window.reload.isVisible())
                window.previous()
                window.refresh()
                self.wait_for_scan(window)
                self.assertTrue(0 < len(waiting) <= 2)
                self.assertTrue(all(task.is_alive() for task in waiting))
            finally:
                release.set()
                for worker in waiting:
                    worker.join(1)
            QTest.qWait(60)
            self.assertEqual(window.report.folder, self.root)
            self.assertTrue(window.report.complete)
            self.assertFalse(window.poll.isActive())

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_one_transient_error_recovers_and_disconnect_clears_partial_results(self):
        from monet_files.usage_window import tr
        report = self.read()
        with patch('monet_files.usage_window.scan', side_effect=[OSError(errno.EIO, 'busy'), report]) as read:
            window = self.show_folder(self.root)
            self.wait_for_scan(window)
            self.assertEqual(read.call_count, 2)

        release = threading.Event()

        def disconnected(*args, progress, **kwargs):
            from dataclasses import replace
            progress(replace(report, complete=False))
            release.wait(3)
            raise OSError(errno.ENODEV, 'unplugged')

        with patch('monet_files.usage_window.scan', disconnected):
            window.refresh()
            try:
                deadline = time.monotonic() + 1
                while not window.report and time.monotonic() < deadline:
                    QTest.qWait(20)
                self.assertTrue(window.rows.rowCount())
                window.list.setCurrentIndex(window.rows.index(0, 0))
            finally:
                release.set()
            window.worker.join(1)
            window.check_workers()
            self.assertIsNone(window.worker)
            self.assertFalse(window.rows.rowCount())
            self.assertFalse(window.remove.isEnabled())
            self.assertFalse(window.meter.isVisible())
            self.assertEqual(window.status.text(), tr('The drive is unavailable. Reconnect it and try again.'))
        window.reload.click()
        self.wait_for_scan(window)
        self.assertEqual(window.report, report)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_timeout_and_refresh_ignore_the_old_scan(self):
        entered, release = threading.Event(), threading.Event()
        stale = self.read()

        def stalled(*args, **kwargs):
            entered.set()
            release.wait(3)
            return stale

        with patch('monet_files.usage_window.scan', stalled):
            window = self.show_folder(self.root)
            self.assertTrue(entered.wait(1))
            worker = window.worker
            worker.active -= worker.timeout + 1
            window.check_workers()
        try:
            self.assertTrue(window.reload.isVisible())
            self.assertTrue(worker.stop.is_set())
            (self.root / 'New').touch()
            window.reload.click()
            self.wait_for_scan(window)
        finally:
            release.set()
            worker.join(1)
        self.app.processEvents()
        self.assertEqual(window.rows.rowCount(), len(stale.items) + 1)

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_stalled_trash_check_cannot_enable_trash_for_the_next_selection(self):
        entered, release = threading.Event(), threading.Event()
        window = self.show_folder(self.root)
        self.wait_for_scan(window)
        first = window.rows.rows[0]

        def check(item, *args):
            if item == first:
                entered.set()
                release.wait(3)
                return True
            return False

        with patch('monet_files.usage_window.can_trash', check):
            window.list.setCurrentIndex(window.rows.index(0, 0))
            window.check_workers()
            worker = window.check
            try:
                self.assertTrue(entered.wait(1))
                window.list.setCurrentIndex(window.rows.index(1, 0))
                self.assertFalse(window.remove.isEnabled())
                self.assertTrue(worker.is_alive())
            finally:
                release.set()
                worker.join(1)
            QTest.qWait(120)
            self.assertIsNone(window.check)
            self.assertFalse(window.remove.isEnabled())
            self.assertFalse(window.poll.isActive())

    def test_large_folder_bounds_progress_but_keeps_all_bytes_and_final_rows(self):
        for i in range(1600):
            (self.downloads / f'File {i:04}').write_bytes(b'x')
        size = (self.downloads / 'File 0000').stat().st_blocks * 512
        reports = []
        with patch('monet_files.usage.time.monotonic', side_effect=range(100)):
            result = scan(self.downloads, self.downloads, self.cache, self.trash, progress=reports.append)
        self.assertTrue(any(r.visited > PREVIEW for r in reports))
        for report in reports:
            self.assertLessEqual(len(report.items), PREVIEW)
            self.assertEqual(report.size, (report.visited - 1) * size)
            self.assertFalse(report.complete)
        self.assertEqual(result.size, 1600 * size)
        self.assertEqual(len(result.items), 1600)
        self.assertEqual(result.items[-1].path.name, 'File 1599')

    def test_replaced_directory_is_skipped_before_descent(self):
        original = os.open
        saved = self.root / 'saved'
        folder = self.downloads / 'directory'
        folder.mkdir()

        def swap(path, flags, *args, **kwargs):
            if str(path) == str(folder):
                folder.rename(saved)
                folder.mkdir()
                (folder / 'replacement').write_bytes(b'new')
            return original(path, flags, *args, **kwargs)

        with patch('monet_files.usage.os.open', swap):
            result = scan(self.downloads, self.downloads, self.cache, self.trash)
        self.assertEqual(result.skipped, 1)
        self.assertTrue(result.items[0].partial)
        self.assertFalse(result.largest)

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

    def test_cleanup_rechecks_nested_trash_and_similar_folder_names(self):
        nested = self.downloads / 'old'
        trash = nested / 'Trash'
        sibling = self.root / 'Downloads archive'
        for folder in (nested, trash, sibling):
            folder.mkdir()
            path = folder / 'download'
            path.write_bytes(b'old')
            os.utime(path, (1, 1))
        for start in (self.root, self.downloads, nested, trash, sibling):
            with self.subTest(start=start):
                result = scan(start, self.downloads, self.cache, trash)
                expected = [] if start in (trash, sibling) else [nested / 'download']
                self.assertEqual([item.path for item in result.suggestions], expected)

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
    def test_temporary_and_leftover_candidates_stay_inside_review_locations(self):
        for folder, name in [(self.cache, 'a.tmp'), (self.downloads, 'b.old'), (self.root, 'document.old'),
                             (self.cache, 'old.part'), (self.trash, 'c.tmp'), (self.cache, 'steam.tmp')]:
            path = folder / name
            path.write_bytes(b'data' * 1024)
            os.utime(path, (1, 1))
        (self.cache / 'recent.tmp').write_bytes(b'data' * 1024)
        ideas = {i.path.name: i.reason for i in self.read().suggestions}
        self.assertEqual(ideas, {'a.tmp': 'temporary', 'b.old': 'leftover'})

    def test_estimates_require_complete_exclusive_maps_and_matching_drive(self):
        from monet_files import usage_cleanup as cleanup, saved_index

        def mapping(flags):
            def ioctl(fd, request, buf):
                saved_index.HEADER.pack_into(buf, 0, 0, 4096, 0, 1, 128, 0)
                saved_index.EXTENT.pack_into(buf, saved_index.HEADER.size, 0, 8192, 4096, flags)
            return ioctl

        for flags, result in [(1, (4096, False)), (0x2001, (None, True)), (0, (None, False)),
                              (0x201, (None, False)), (5, (None, False))]:
            with patch.object(cleanup.fcntl, 'ioctl', mapping(flags)):
                self.assertEqual(cleanup.exclusive_blocks(1, 4096), result)
        self.assertIsNone(cleanup.free_change(('first', 10), ('second', 11)))
        self.assertIsNone(cleanup.free_change(None, ('first', 5)))
        self.assertEqual(cleanup.free_change(('first', 10), ('first', 8)), -2)

    def test_review_uses_apparent_size_and_rejects_replaced_or_protected_files(self):
        from monet_files import usage_cleanup
        path = self.downloads / 'old'
        with path.open('wb') as stream:
            stream.write(b'x' * 4096)
            stream.truncate(1024 * 1024)
        os.utime(path, (1, 1))
        item = self.read().suggestions[0]
        result = usage_cleanup.review(item)
        self.assertEqual(result.apparent, 1024 * 1024)
        self.assertTrue(result.owner)
        self.assertLessEqual(result.estimate or 0, item.size)
        with patch('monet_files.drives.SNAPSHOTS', self.downloads):
            self.assertFalse(can_trash(item, self.root, self.trash))
        path.write_text('replacement')
        self.assertIsNone(usage_cleanup.review(item))

    @unittest.skipUnless(QApplication, 'Qt Widgets')
    def test_cleanup_review_defaults_to_cancel_and_rechecks_after_confirmation(self):
        from monet_files.usage_window import QMessageBox
        source = self.downloads / 'old'
        source.write_bytes(b'old' * 4096)
        os.utime(source, (1, 1))
        window = self.show_folder(self.root)
        self.wait_for_scan(window)
        window.home, window.downloads = self.root, self.downloads
        window.refresh()
        self.wait_for_scan(window)
        window.tabs.setCurrentIndex(2)
        window.list.setCurrentIndex(window.rows.index(0, 0))
        deadline = time.monotonic() + 3
        while window.check and time.monotonic() < deadline:
            time.sleep(.01)
            self.app.processEvents()
        self.assertTrue(window.remove.isEnabled())
        dialogs = []
        original = QMessageBox.exec

        def respond(box):
            dialogs.append(box.informativeText())
            self.assertEqual(box.defaultButton(), box.button(QMessageBox.Cancel))
            button = box.defaultButton()
            if len(dialogs) == 2:
                source.write_text('replacement')
                button = next(b for b in box.buttons() if box.buttonRole(b) == QMessageBox.AcceptRole)
            QTimer.singleShot(10, button.click)
            return original(box)

        with patch.object(QMessageBox, 'exec', respond), patch.object(QMessageBox, 'warning') as warning, \
                patch('monet_files.usage_window.QFile') as file, patch('monet_files.removal.prepare') as prepare:
            window.confirm()
            self.assertIn(str(source), dialogs[0])
            self.assertIn(window.review.owner, dialogs[0])
            self.assertEqual(source.read_bytes(), b'old' * 4096)
            warning.assert_not_called()
            window.confirm()
            warning.assert_called_once()
            self.assertEqual(source.read_text(), 'replacement')
            prepare.assert_not_called()
            file.assert_not_called()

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
