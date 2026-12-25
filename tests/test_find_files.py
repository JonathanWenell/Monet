"""Find by name in the source tree or the account-local Files preview."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get('MONET_FIND_TEST_SOURCE', str(ROOT / 'linux/share/monet')))
from monet_files.find import search, snapshot

try:
    from PySide6.QtCore import QPoint, QProcess, QRect, QTimer, Qt
    from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit
    from PySide6.QtTest import QTest
    from monet_files.find_window import Find
except ImportError:
    Find = None


class Names(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sub = self.root / 'Café notes'
        self.sub.mkdir()
        (self.sub / 'Café 100%.pdf').touch()
        (self.root / '.cafe.pdf').touch()
        (self.root / 'loop').symlink_to(self.root)
        (self.root / 'cafe link').symlink_to(self.sub)

    def test_literal_names_filters_and_links(self):
        self.assertEqual(search(self.root, 'CAFE', True, 'all'), (
            [(str(self.sub), True), (str(self.sub / 'Café 100%.pdf'), False)], 'done'))
        self.assertEqual(search(self.root, 'cafe', False, 'files'), ([], 'done'))
        self.assertEqual(search(self.root, 'cafe', True, 'folders')[0], [(str(self.sub), True)])
        self.assertEqual(search(self.root, '%.pdf cafe', True, 'all')[0], [(str(self.sub / 'Café 100%.pdf'), False)])
        self.assertEqual(search(self.root, '*', True, 'all'), ([], 'done'))

    def test_limits_are_visible_and_empty_queries_do_no_io(self):
        self.assertEqual(search(self.root / 'gone', ' ', True, 'all'), ([], 'empty'))
        for opts in (dict(seconds=0), dict(limit=1), dict(budget=0)):
            self.assertEqual(search(self.root, 'cafe', True, 'all', **opts)[1], 'limit')
        self.assertEqual(search(self.root, 'cafe', True, 'all', limit=2)[1], 'done')
        self.assertEqual(search(self.root, 'cafe', True, 'all', path_budget=1), ([], 'limit'))

    def test_long_scan_sends_a_single_early_page_then_finishes_the_same_scan(self):
        for i in range(260):
            (self.root / f'Print {i}.pdf').touch()
        pages = []
        with patch('monet_files.find.time.monotonic', side_effect=(i / 1000 for i in range(400))):
            rows, state = search(self.root, 'Print', True, 'all', True, limit=500, preview=pages.append)
        self.assertEqual((len(rows), state), (260, 'done'))
        self.assertEqual(pages, [rows[:200]])
        self.assertEqual(snapshot(self.root, rows)[12][:2], ['Print 12.pdf', ''])

    def test_types_filter_before_limit_and_metadata_is_read_without_opening_files(self):
        for i in range(210):
            (self.root / f'Notes {i}.jpg').touch()
        (self.root / 'Notes.pdf').mkdir()
        os.mkfifo(self.root / 'Notes pipe.pdf')
        (self.root / 'Notes link.pdf').symlink_to(self.sub / 'Café 100%.pdf')
        slides = self.sub / 'Notes.PPTX'
        slides.write_bytes(b'123')
        self.assertEqual(search(self.root, 'notes', True, 'Documents', True),
                         ([(str(slides), False, 3, slides.stat().st_mtime_ns)], 'done'))
        self.assertEqual(search(self.root, 'notes', True, 'Images')[1], 'limit')
        self.assertEqual(search(self.root, 'notes', True, 'Archives'), ([], 'done'))

    def window(self):
        self.app = QApplication.instance() or QApplication([])
        window = Find(self.root)
        self.addCleanup(window.close)
        window.show()
        self.assertTrue(QTest.qWaitForWindowActive(window, 1000))
        self.assertTrue(window.query.hasFocus())

        def wait(count):
            for _ in range(150):
                QTest.qWait(20)
                if not window.worker and not window.delay.isActive():
                    break
            self.assertIsNone(window.worker)
            self.assertEqual(window.results.model().rowCount(), count, window.status.text())

        return window, wait

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_copy_result_offers_one_local_file_without_stealing_copy_from_search(self):
        source = self.sub / 'Café #1 & 50%?.txt'
        source.write_text('The original')
        window, wait = self.window()
        window.query.setText('cafe')
        wait(3)
        clipboard = self.app.clipboard()
        self.addCleanup(clipboard.clear)
        window.query.selectAll()
        QTest.keyClick(window.query, Qt.Key_C, Qt.ControlModifier)
        self.assertEqual(clipboard.text(), 'cafe')
        self.assertFalse(clipboard.mimeData().hasUrls())
        results = window.results
        results.setFocus()
        with patch('monet_files.find_window.subprocess.Popen') as start:
            for path in (source, self.sub):
                index = next(window.matches.index(i, 2) for i in range(3)
                             if window.matches.index(i, 0).data() == path.name)
                results.setCurrentIndex(index)
                QTest.keyClick(results, Qt.Key_C, Qt.ControlModifier)
                data = clipboard.mimeData()
                self.assertEqual([url.toLocalFile() for url in data.urls()], [str(path)])
                self.assertNotEqual(data.data('application/x-kde-cutselection'), b'1')
                self.assertEqual(window.selected_path(), str(path))
                QTest.keyClick(results, Qt.Key_C, Qt.ControlModifier | Qt.ShiftModifier)
                self.assertEqual(clipboard.text(), str(path))
                self.assertFalse(clipboard.mimeData().hasUrls())
            start.assert_not_called()
        self.assertEqual(source.read_text(), 'The original')

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_drag_exports_a_single_copy_and_keeps_the_path_across_resorting(self):
        window, wait = self.window()
        window.query.setText('cafe')
        wait(2)
        model = window.matches
        self.assertTrue(window.results.dragEnabled())
        self.assertFalse(window.results.acceptDrops())
        self.assertEqual(model.supportedDragActions(), Qt.CopyAction)
        self.assertIn('text/uri-list', model.mimeTypes())
        for row, path in enumerate((self.sub, self.sub / 'Café 100%.pdf')):
            indexes = [model.index(row, i) for i in range(model.columnCount())]
            self.assertTrue(all(model.flags(index) & Qt.ItemIsDragEnabled for index in indexes))
            data = model.mimeData(indexes)
            self.assertEqual([url.toLocalFile() for url in data.urls()], [str(path)])
        window.sort_by(0)
        window.query.clear()
        self.assertEqual([url.toLocalFile() for url in data.urls()], [str(path)])
        self.assertFalse(model.mimeData([]))

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_late_resize_is_fitted_once_without_resizing_a_smaller_window(self):
        window, wait = self.window()
        window.query.setText('cafe')
        wait(2)
        with patch.object(window, 'screen') as screen:
            area = QRect(1280, 0, 640, 450)
            screen.return_value.availableGeometry.return_value = area
            window.resize(846, 510)
            QTest.qWait(250)
            self.assertLessEqual(window.frameGeometry().width(), area.width())
            self.assertLessEqual(window.frameGeometry().height(), area.height())
            window.resize(510, 380)
            QTest.qWait(220)
            self.assertEqual((window.width(), window.height()), (510, 380))
            screen.return_value.availableGeometry.return_value = QRect()
            window.resize(680, 460)
            QTest.qWait(220)
            self.assertEqual((window.width(), window.height()), (680, 460))
            self.assertFalse(window._fit.isActive())
        self.assertTrue(window.query.hasFocus())
        self.assertEqual(window.query.text(), 'cafe')
        self.assertEqual(window.results.model().rowCount(), 2)

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_narrow_window_preserves_search_and_restores_user_column_width(self):
        for i in range(24):
            (self.sub / f'Notes {i}.txt').touch()
        window, wait = self.window()
        window.query.setText('notes')
        wait(25)
        results = window.results
        results.setFocus()
        results.setCurrentIndex(results.model().index(12, 0))
        window.sort_by(3)
        selected = window.selected_path()
        results.setColumnWidth(0, 315)
        for width in (500, 760, 500, 760):
            window.resize(width, 395)
            QTest.qWait(50)
            self.assertEqual(window.width(), width)
            self.assertEqual(results.horizontalScrollBar().maximum(), 0)
            self.assertEqual(results.columnWidth(0) == 315, width == 760)
            self.assertEqual(window.selected_path(), selected)
            self.assertTrue(results.viewport().rect().contains(results.visualRect(results.currentIndex())))
            self.assertTrue(results.hasFocus())
            self.assertIsNone(window.worker)
            self.assertFalse(window.delay.isActive())
            self.assertEqual(window.sort_column, 3)
            self.assertEqual(window.places.currentData(), str(self.root))

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_latest_search_wins_and_revealing_does_not_execute_a_file(self):
        window, wait = self.window()
        window.query.setText('missing')
        window.enter()
        window.query.setText('cafe')
        wait(2)
        self.assertTrue(window.inside.isEnabled())
        window.inside.click()
        wait(1)
        self.assertEqual(window.path, self.sub)
        self.assertFalse(window.inside.isEnabled())
        with patch('monet_files.find_window.subprocess.Popen') as start:
            window.reveal.click()
            start.assert_called_once_with(['dolphin', '--select', str(self.sub / 'Café 100%.pdf')], start_new_session=True)
        window.back.click()
        wait(2)
        self.assertEqual(window.path, self.root)
        window.deep.setChecked(False)
        wait(1)
        with patch('monet_files.find_window.subprocess.Popen') as start:
            window.activate(window.results.currentIndex())
            start.assert_called_once_with(['dolphin', str(self.sub)], start_new_session=True)
        window.kind.setCurrentIndex(1)
        wait(0)
        self.assertFalse(window.reveal.isEnabled())
        window.query.clear()
        self.assertFalse(window.delay.isActive())

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_refining_shows_known_matches_then_checks_the_folder_again(self):
        target = self.sub / 'Café notes.txt'
        target.write_text('a')
        window, wait = self.window()
        window.query.setText('cafe')
        wait(3)
        window.query.setText('NOTES cafe')
        self.assertEqual(window.matches.rowCount(), 2)
        self.assertTrue(window.delay.isActive())
        window.query.setText('notes café txt')
        self.assertEqual(window.selected_path(), str(target))
        window.query.setText('café %')
        self.assertEqual(window.selected_path(), str(self.sub / 'Café 100%.pdf'))
        window.query.setText('cafe notes txt')
        target.rename(self.root / target.name)
        window.enter()
        wait(1)
        self.assertEqual(window.selected_path(), str(self.root / target.name))
        self.assertTrue(window.results.hasFocus())

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_refining_keeps_the_chosen_copy_and_drops_other_folders_and_types(self):
        first = self.root / 'Café 100%.pdf'
        first.touch()
        (self.sub / 'Café 100%.jpg').touch()
        window, wait = self.window()
        window.query.setText('cafe')
        wait(4)
        target = self.sub / first.name
        window.results.setCurrentIndex(window.matches.index(3, 0))
        self.assertEqual(window.selected_path(), str(target))
        window.query.setText('cafe 100')
        self.assertEqual(window.selected_path(), str(target))
        window.kind.setCurrentIndex(window.kind.findData('Documents'))
        self.assertEqual(window.matches.rowCount(), 2)
        self.assertEqual(window.selected_path(), str(target))
        wait(2)
        self.assertEqual(window.selected_path(), str(target))
        window.deep.setChecked(False)
        self.assertEqual(window.matches.rowCount(), 1)
        self.assertEqual(window.selected_path(), str(first))
        window.go(self.sub)
        self.assertFalse(window.reveal.isEnabled())
        wait(1)
        self.assertEqual(window.selected_path(), str(target))
        window.query.clear()
        window.query.setText('cafe 100')
        self.assertFalse(window.reveal.isEnabled())

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_refining_keeps_a_selection_beyond_the_first_page(self):
        for n in range(600):
            (self.root / f'Notes file {n}.txt').touch()
        window, wait = self.window()
        window.query.setText('notes')
        wait(601)
        window.results.setCurrentIndex(window.matches.index(505, 0))
        target = window.selected_path()
        window.query.setText('notes file')
        self.assertEqual(window.matches.rowCount(), 200)
        self.assertEqual(window.selected_path(), target)
        window.query.setText('notes file txt')
        wait(600)
        self.assertEqual(window.selected_path(), target)
        self.assertTrue(window.results.viewport().rect().intersects(
            window.results.visualRect(window.results.currentIndex())))

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_interrupted_refinement_does_not_replace_a_new_location(self):
        for n in range(420):
            (self.root / f'Chapter {n}.txt').touch()
        window, wait = self.window()
        window.query.setText('chapter')
        wait(420)
        with patch('monet_files.find_window.time.monotonic', side_effect=range(100)):
            window.query.setText('chapter 418')
        self.assertTrue(window.refine_timer.isActive())
        window.go(self.sub)
        self.assertFalse(window.refine_timer.isActive())
        self.assertIsNone(window.recent)
        wait(0)
        self.assertFalse(window.reveal.isEnabled())

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_failed_rescan_retires_the_provisional_results(self):
        window, wait = self.window()
        window.go(self.sub)
        window.query.setText('cafe')
        wait(1)
        self.sub.rename(self.root / 'moved')
        window.query.setText('cafe pdf')
        self.assertTrue(window.reveal.isEnabled())
        wait(0)
        self.assertFalse(window.reveal.isEnabled())
        self.assertIsNone(window.recent)

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_context_preview_uses_the_right_clicked_path(self):
        window, wait = self.window()
        window.query.setText('cafe')
        wait(2)
        row = window.matches.index(1, 0)
        with patch('monet_files.preview.show') as show, patch.object(window.menu, 'popup'):
            window.context_menu(window.results.visualRect(row).center())
            preview = next(a for a in window.menu.actions() if a.shortcut().toString() == 'Space')
            preview.trigger()
            show.assert_called_once_with(str(self.sub / 'Café 100%.pdf'), parent=window)

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_context_menu_does_not_transfer_to_a_different_file_after_rescan(self):
        target = self.root / 'Café summary.txt'
        target.touch()
        window, wait = self.window()
        window.query.setText('cafe')
        wait(3)
        for remove in (False, True):
            window.query.setText('cafe ' if not remove else 'cafe  ')
            index = window.matches.index(1, 0)
            self.assertEqual(index.data(), target.name)
            window.context_menu(window.results.visualRect(index).center())
            self.assertTrue(window.menu.isVisible())
            if remove:
                target.unlink()
            wait(2 if remove else 3)
            self.assertEqual(window.menu.isVisible(), not remove)
            window.menu.close()

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_space_previews_without_launching_and_keeps_the_selected_result(self):
        target = self.sub / 'Café summary.txt'
        target.write_text('The selected document')
        window, wait = self.window()
        window.query.setText('cafe')
        wait(3)
        identity = (self.app.applicationName(), self.app.desktopFileName())
        QTest.keyClick(window.query, Qt.Key_Space)
        self.assertEqual(window.query.text(), 'cafe ')
        wait(3)
        window.results.setFocus()
        window.results.setCurrentIndex(window.matches.index(2, 0))
        self.assertEqual(window.selected_path(), str(target))
        seen = []
        original = QDialog.exec

        def capture(dialog):
            def check():
                text = dialog.findChild(QPlainTextEdit)
                if text and text.isVisible():
                    seen.append((dialog.windowTitle(), text.toPlainText()))
                    timer.stop()
                    QTest.keyClick(dialog, Qt.Key_Space)

            timer = QTimer(dialog)
            timer.timeout.connect(check)
            timer.start(40)
            QTimer.singleShot(5000, dialog, dialog.reject)
            return original(dialog)

        with patch.object(QDialog, 'exec', capture), patch('monet_files.find_window.subprocess.Popen') as start:
            QTest.keyClick(window.results, Qt.Key_Space)
            QTest.qWait(60)
            self.assertEqual(seen, [(target.name, target.read_text())])
            self.assertEqual(identity, (self.app.applicationName(), self.app.desktopFileName()))
            # The offscreen platform has no window manager to reactivate
            # the parent. Check its focus target before and after activation.
            self.assertIs(window.focusWidget(), window.results)
            window.activateWindow()
            self.assertTrue(QTest.qWaitForWindowActive(window, 1000))
            self.assertTrue(window.results.hasFocus())
            self.assertEqual(window.selected_path(), str(target))
            start.assert_not_called()

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_back_forward_restore_search_and_new_navigation_branches(self):
        for n in range(40):
            (self.root / f'notes {n}').mkdir()
        window, wait = self.window()
        window.query.setText('notes')
        window.kind.setCurrentIndex(2)
        window.deep.setChecked(False)
        wait(41)
        window.sort_by(0)
        window.results.setCurrentIndex(window.results.model().index(33, 0))
        window.results.verticalScrollBar().setValue(30)
        old = window.view()
        self.assertGreater(old.scroll, 0)
        window.inside.click()
        path = window.path
        self.assertEqual(str(path), old.selected)
        (path / 'Report.pdf').touch()
        window.deep.setChecked(True)
        window.query.setText('Report')
        window.kind.setCurrentIndex(window.kind.findData('Documents'))
        wait(1)
        window.sort_by(3)
        second = window.view()
        window.back.click()
        wait(41)
        self.assertEqual(window.view(), old)
        window.forward.click()
        wait(1)
        self.assertEqual(window.view(), second)
        window.back.click()
        window.go(self.sub)
        wait(0)
        self.assertFalse(window.forward.isEnabled())
        self.assertFalse(window.reveal.isEnabled())

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_large_search_sorts_the_full_snapshot_and_keeps_the_chosen_copy(self):
        for i in range(650):
            (self.root / f'Print {i}.pdf').touch()
        target = self.sub / 'Print 10.pdf'
        target.write_bytes(b'PDF')
        window, wait = self.window()
        window.query.setText('Print')
        self.assertEqual(window.delay.interval(), 200)
        window.kind.setCurrentIndex(window.kind.findData('Documents'))
        self.assertEqual(window.delay.interval(), 0)
        wait(651)
        results = window.results
        window.reload()
        wait(651)
        window.sort_by(2)
        self.assertEqual(window.selected_path(), str(target))
        self.assertEqual(results.currentIndex().row(), 0)
        self.assertEqual(results.verticalScrollBar().value(), 0)
        results.setFocus()
        QTest.keyClick(results, Qt.Key_Down)
        QTest.keyClick(results, Qt.Key_Up)
        window.sort_by(2)
        self.assertEqual(results.currentIndex().row(), 650)
        self.assertEqual(window.selected_path(), str(target))
        self.assertTrue(results.viewport().rect().intersects(results.visualRect(results.currentIndex())))
        window.sort_by(1)
        window.sort_by(0)
        self.assertEqual(window.selected_path(), str(target))
        self.assertIsNone(window.worker)
        with patch('monet_files.find_window.subprocess.Popen') as start:
            QTest.keyClick(results, Qt.Key_Return)
            start.assert_called_once_with(['dolphin', '--select', str(target)], start_new_session=True)
        QTest.keyClick(results, Qt.Key_F5)
        self.assertEqual(window.delay.interval(), 0)
        wait(651)
        self.assertEqual(window.selected_path(), str(target))

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_preview_keeps_intentional_selection_but_does_not_scroll_to_a_default_row(self):
        window, wait = self.window()
        rows = snapshot(self.root, [(str(self.root / f'Copy {i}'), False, i, 0) for i in range(600)])
        for picked in (False, True):
            window.refresh()
            worker = window.worker = Mock()
            lines = []
            worker.canReadLine.side_effect = lambda: bool(lines)
            worker.readLine.side_effect = lambda: json.dumps(lines.pop(0)).encode()
            worker.state.return_value = QProcess.Running
            lines.append(['preview', rows[-200:]])
            window.receive()
            self.assertEqual(window.results.model().rowCount(), 200)
            self.assertEqual(window.results.currentIndex().data(), 'Copy 400')
            if picked:
                window.results.setCurrentIndex(window.matches.index(5, 0))
            lines.extend([['rows', rows[:512]], ['rows', rows[512:]], ['done', 'done']])
            worker.state.return_value = QProcess.NotRunning
            worker.exitCode.return_value = 0
            window.receive()
            wait(600)
            self.assertEqual(window.results.currentIndex().data(), 'Copy 405' if picked else 'Copy 0')
            self.assertEqual(window.results.verticalScrollBar().value() > 0, picked)

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_rapid_navigation_and_repeated_refresh_keep_pending_selection_and_scroll(self):
        for i in range(80):
            (self.root / f'notes {i}.txt').touch()
        window, wait = self.window()
        window.query.setText('notes')
        wait(81)
        window.results.setCurrentIndex(window.matches.index(62, 0))
        window.results.verticalScrollBar().setValue(57)
        initial = window.view()
        window.go(self.sub)
        wait(0)
        window.previous()
        self.assertEqual(window.delay.interval(), 0)
        window.next_folder()
        window.previous()
        window.reload()
        window.reload()
        wait(81)
        self.assertEqual(window.view(), initial)

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_sort_snapshot_and_refresh_without_opening_results(self):
        (self.root / 'drafts').mkdir()
        for number, size in [(2, 1024), (10, 9), (3, 0)]:
            path = self.root / f'draft {number}.txt'
            path.write_bytes(b'x' * size)
            os.utime(path, (number, number))
        window, wait = self.window()
        window.query.setText('draft')
        QTest.keyClick(window.query, Qt.Key_Down)
        wait(4)
        self.assertTrue(window.results.hasFocus())
        self.assertFalse(window.results.model().index(0, 2).data())
        header = window.results.horizontalHeader()

        def click(column):
            x = header.sectionViewportPosition(column) + 10
            QTest.mouseClick(header.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, 10))
            self.assertIsNone(window.worker)
            self.assertFalse(window.delay.isActive())
            return [window.results.model().index(i, 0).data() for i in range(4)]

        (self.root / 'draft 4.txt').touch()
        self.assertEqual(click(0)[:3], ['draft 2.txt', 'draft 3.txt', 'draft 10.txt'])
        self.assertEqual(click(2), ['draft 2.txt', 'draft 10.txt', 'draft 3.txt', 'drafts'])
        self.assertEqual(click(2), ['draft 3.txt', 'draft 10.txt', 'draft 2.txt', 'drafts'])
        self.assertEqual(click(2)[0], 'drafts')
        self.assertFalse(header.isSortIndicatorShown())
        self.assertEqual(click(3)[1:], ['draft 10.txt', 'draft 3.txt', 'draft 2.txt'])
        self.assertEqual(click(3)[:3], ['draft 2.txt', 'draft 3.txt', 'draft 10.txt'])
        window.results.setCurrentIndex(window.results.model().index(1, 0))
        with patch('monet_files.find_window.subprocess.Popen') as start:
            QTest.keyClick(window.results, Qt.Key_C, Qt.ControlModifier | Qt.ShiftModifier)
            self.assertEqual(self.app.clipboard().text(), str(self.root / 'draft 3.txt'))
            start.assert_not_called()
        QTest.keyClick(window.results, Qt.Key_F5)
        wait(5)
        self.assertEqual(window.selected_path(), str(self.root / 'draft 3.txt'))
