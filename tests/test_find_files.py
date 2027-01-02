"""Find by name in the source tree or the account-local Files preview."""
import errno
import importlib.util
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get('MONET_FIND_TEST_SOURCE', str(ROOT / 'linux/share/monet')))
from monet_files import find
from monet_files.find import search, snapshot

try:
    from PySide6.QtCore import QPoint, QRect, QTimer, Qt
    from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit
    from PySide6.QtTest import QTest
    from monet_files.find_window import Find, Search
except ImportError:
    Find = None


class Ranking(unittest.TestCase):
    def test_preview_avoids_loading_the_library(self):
        hits = [(f'/folder/item {i}', False, i, 1) for i in reversed(range(find.FIRST_PAGE))]
        with patch.object(find, '_native_ranker', side_effect=AssertionError):
            self.assertEqual(snapshot('/folder', hits)[2][0], 'item 2')

    def test_missing_or_incompatible_library_keeps_python_order(self):
        labels = {f'item {i}' for i in range(find.NATIVE_RANK_MIN)}
        with patch.object(find, '_native_ranker', return_value=None):
            expected = find._ranks(labels)
        with patch.object(find, '_native_ranker', return_value=Mock(return_value=False)) as loader:
            self.assertEqual(find._ranks(labels), expected)
            loader.return_value.assert_called_once()

    def test_single_folder_reuses_ranks_and_keeps_directories_first(self):
        hits = [('/base/v10', True, None, 1), ('/base/v02', False, 2, 0),
                ('/base/v2', True, None, 1), ('/base/v1', False, 1, 0)]
        rows = snapshot('/base', hits)
        self.assertEqual([(row[0], row[5], row[6]) for row in rows],
                         [('v2', 2, 0), ('v10', 3, 0), ('v1', 0, 0), ('v02', 1, 0)])
        # A duplicate hit cannot overwrite the other result with the same rank.
        self.assertEqual(len(snapshot('/base', hits + hits)), 8)


class NativeRanking(unittest.TestCase):
    def setUp(self):
        name = 'libmonet_find.so'
        library = Path(os.environ.get('MONET_TEST_FIND_LIBRARY', ROOT/'target/release'/name))
        if not library.is_file() and 'MONET_TEST_FIND_LIBRARY' not in os.environ:
            self.skipTest('build with cargo build --release -p monet-find')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.script = self.root / 'find.py'
        shutil.copyfile(find.__file__, self.script)
        shutil.copyfile(library, self.root / name)
        spec = importlib.util.spec_from_file_location('fixture_find', self.script)
        self.worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.worker)
        self.assertIsNotNone(self.worker._native_ranker())

    def test_native_ranks_match_both_columns_including_unicode_and_ties(self):
        names = ['ß2', 'SS02', 'ss2', 'İ', 'i\u0307', 'x١2', 'x９', 'x٠00', 'x०',
                 'x', 'x!9', 'x0a', 'x0', 'x000', 'Ångström', 'raw\udcff', '7' * 255]
        rng = random.Random(24)
        names += [''.join(rng.choices('aA.béß٢๐０1₂!- ㊀', k=15))
                  for _ in range(find.NATIVE_RANK_MIN + 100)]
        hits = [(f'/base/{i % 7}/folder {i}/{name}', False, i, -i) for i, name in enumerate(names)]
        hits += [(f'/base/{name}', True, None, 1) for name in names[:30]]
        hits += [('/base/z', False, 2, 0), ('/base/dir/z', False, 1, 0)]
        rng.shuffle(hits)
        with patch.object(find, '_native_ranker', return_value=None):
            expected = snapshot('/base', hits)
        # Both columns have enough unique labels to exercise the Rust path.
        with patch.object(self.worker, 'natural', side_effect=AssertionError):
            self.assertEqual(self.worker.snapshot('/base', hits), expected)

    def test_isolated_worker_keeps_preview_batches_and_final_snapshot(self):
        folder = self.root / 'results'
        folder.mkdir()
        sub = folder / 'sub'
        sub.mkdir()
        count = 4600
        for i in range(count):
            ((sub if i % 2 else folder) / f'Print {i}.pdf').touch()
        (folder / 'Print link').symlink_to(sub)
        (folder / '.Print hidden').touch()
        request = [str(folder), 'print', True, 'all']
        hits, state = search(*request, details=True, limit=find.SCAN_BUDGET)
        self.assertEqual((len(hits), state), (count, 'done'))
        with patch.object(find, '_native_ranker', return_value=None):
            expected = snapshot(folder, hits)
        result = subprocess.run([sys.executable, '-I', '-S', str(self.script)],
                                input=json.dumps(request), text=True, capture_output=True, check=True, timeout=10)
        preview, *batches, done = map(json.loads, result.stdout.splitlines())
        self.assertEqual(preview[0], 'preview')
        self.assertTrue(0 < len(preview[1]) <= find.FIRST_PAGE)
        self.assertEqual(done, ['done', 'done'])
        self.assertTrue(all(tag == 'rows' and 0 < len(rows) <= 512 for tag, rows in batches))
        self.assertEqual([row for _, rows in batches for row in rows], expected)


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

    def test_one_nearby_match_appears_before_reading_subfolders(self):
        target = self.root / 'Print first.pdf'
        target.touch()
        (self.sub / 'Print later.pdf').touch()
        pages = []
        original = os.scandir
        child = self.sub.stat()

        def watch(fd):
            if os.path.samestat(child, os.fstat(fd)):
                self.assertEqual(pages, [[(str(target), False)]])
            return original(fd)

        with patch('monet_files.find.os.scandir', watch):
            rows, state = search(self.root, 'Print', True, 'all', preview=pages.append)
        self.assertEqual((len(rows), state, len(pages)), (2, 'done', 1))

    def test_queued_folders_replaced_by_links_or_other_folders_are_skipped(self):
        (self.root / 'Print.pdf').touch()
        for link in (False, True):
            with self.subTest(link=link):
                def swap(page):
                    saved = self.sub.rename(self.root / '.old')
                    if link:
                        self.sub.symlink_to(saved)
                    else:
                        self.sub.mkdir()
                        (self.sub / 'Print from new folder.pdf').touch()

                rows, state = search(self.root, 'pdf', True, 'all', preview=swap)
                self.assertEqual(state, 'partial')
                self.assertEqual(rows, [(str(self.root / 'Print.pdf'), False)])
                if not link:
                    (self.sub / 'Print from new folder.pdf').unlink()
                    self.sub.rmdir()
                    (self.root / '.old').rename(self.sub)

    def test_root_changed_during_scan_cannot_commit_a_stale_snapshot(self):
        root = self.root / 'removable'
        (root / 'nested').mkdir(parents=True)
        (root / 'Print.pdf').touch()

        def reconnect(page):
            root.rename(self.root / 'old-drive')
            root.mkdir()

        with self.assertRaises(OSError) as caught:
            search(root, 'Print', True, 'all', preview=reconnect)
        self.assertEqual(caught.exception.errno, errno.ESTALE)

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
    def test_places_only_reads_bookmarks_on_demand_and_preserves_history(self):
        from monet_files import computer
        bookmarks = self.root / 'user-places.xbel'
        bookmarks.write_text(f'<xbel><bookmark href="{self.sub.as_uri()}"><title>My pin</title></bookmark>'
                             f'<bookmark href="{self.root.as_uri()}"><title>Main</title></bookmark></xbel>')
        with patch.dict(os.environ, XDG_DATA_HOME=str(self.root)), \
                patch.object(computer.ET, 'fromstring', wraps=computer.ET.fromstring) as parse:
            window, _ = self.window()
            combo = window.places
            window.go(self.sub)
            window.previous()
            self.assertEqual(combo.currentData(), str(self.root))
            self.assertEqual(parse.call_count, 0)
            combo.showPopup()
            combo.hidePopup()
            self.assertEqual(parse.call_count, 1)
            self.assertEqual(combo.itemText(combo.findData(str(self.sub))), 'My pin')
            self.assertEqual(combo.findText('Main'), -1)
            window.next_folder()
            self.assertEqual(combo.currentData(), str(self.sub))
            combo.showPopup()
            combo.hidePopup()
            self.assertEqual(combo.findText('My pin'), -1)
            self.assertEqual(combo.itemText(combo.findData(str(self.root))), 'Main')
            self.assertEqual(parse.call_count, 1)
            # A change in Dolphin must also reach a stationary Find window.
            bookmarks.write_text(bookmarks.read_text().replace('Main', 'Home pin'))
            combo.showPopup()
            combo.hidePopup()
            self.assertEqual(combo.itemText(combo.findData(str(self.root))), 'Home pin')
            self.assertEqual(parse.call_count, 2)
            bookmarks.unlink()
            combo.showPopup()
            combo.hidePopup()
            self.assertEqual(combo.findData(str(self.root)), -1)
            self.assertEqual(combo.currentData(), str(self.sub))

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_places_keyboard_can_reach_a_pin_before_opening_the_popup(self):
        bookmarks = self.root / 'user-places.xbel'
        bookmarks.write_text(f'<xbel><bookmark href="{self.sub.as_uri()}"><title>Café</title></bookmark></xbel>')
        with patch.dict(os.environ, XDG_DATA_HOME=str(self.root)):
            window, _ = self.window()
            window.places.setFocus()
            QTest.keyClick(window.places, Qt.Key_End)
            self.assertEqual(window.path, self.sub)
            self.assertEqual(window.places.currentData(), str(self.sub))
            self.assertEqual(window.places.currentIndex(), 0)
            window.previous()
            self.assertEqual(window.path, self.root)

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
        self.assertTrue(window.retry.isVisible())
        (self.root / 'moved').rename(self.sub)
        window.retry.click()
        wait(1)
        self.assertEqual(window.query.text(), 'cafe pdf')
        self.assertFalse(window.retry.isVisible())
        self.assertTrue(window.reveal.isEnabled())

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_stalled_subprocess_times_out_then_retry_uses_the_same_search(self):
        script = self.root / 'stalled.py'
        script.write_text("""import time
input()
print('["preview", [["Old.pdf", "", false, 1, 0, 0, 0]]]', flush=True)
time.sleep(30)
""")
        window, wait = self.window()
        window.resize(540, 410)
        window.kind.setCurrentIndex(window.kind.findData('Documents'))
        with patch.object(Search, 'script', script):
            window.query.setText('pdf')
            window.enter()
            worker = window.worker
            for _ in range(100):
                QTest.qWait(20)
                if window.rows:
                    break
            self.assertEqual(window.selected_path(), str(self.root / 'Old.pdf'))
            worker.active -= worker.timeout + 1
            window.check_timeout()
            wait(0)
            self.assertFalse(window.watchdog.isActive())
            self.assertIsNone(window.ready)
            self.assertTrue(window.retry.isVisible())
            self.assertTrue(window.rect().contains(window.retry.geometry()))
            self.assertFalse(window.reveal.isEnabled())
            worker.join(2)
            self.assertFalse(worker.is_alive())
            self.assertIsNotNone(worker.child.returncode)
        window.retry.click()
        wait(1)
        self.assertEqual(window.kind.currentData(), 'Documents')
        self.assertEqual(window.selected_path(), str(self.sub / 'Café 100%.pdf'))
        self.assertTrue(window.reveal.isVisible())
        self.assertFalse(window.retry.isVisible())

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_interrupted_read_retries_only_once_and_never_commits_incomplete_rows(self):
        window, wait = self.window()
        original = Search.read
        attempts = []

        def transient(reader):
            attempts.append(reader.request)
            if len(attempts) != 2:
                reader.error = errno.EIO
            else:
                original(reader)

        with patch.object(Search, 'read', transient):
            window.query.setText('cafe')
            wait(2)
            self.assertEqual(len(attempts), 2)
            self.assertEqual(attempts[0], attempts[1])
            window.reload()
            wait(0)
            self.assertEqual(len(attempts), 4)
            self.assertTrue(window.retry.isVisible())
        script = self.root / 'interrupted.py'
        script.write_text("""input()
print('["rows", [["Incomplete", "", false, 0, 0, 0, 0]]]')
""")
        with patch.object(Search, 'script', script):
            window.retry.click()
            wait(0)
        self.assertIsNone(window.recent)
        self.assertTrue(window.retry.isVisible())
        window.query.clear()
        self.assertFalse(window.retry.isVisible())

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_partial_search_keeps_good_results_and_offers_retry(self):
        window, wait = self.window()
        folder = self.root / 'Café notes'
        with patch.object(Search, 'read', autospec=True) as read:
            def partial(worker):
                worker.rows = snapshot(self.root, [(str(folder), True, None, 0)])
                worker.state = 'partial'

            read.side_effect = partial
            window.query.setText('cafe')
            wait(1)
            self.assertTrue(window.reveal.isEnabled())
            self.assertTrue(window.retry.isVisible())
        window.retry.click()
        wait(2)
        self.assertFalse(window.retry.isVisible())
        self.assertEqual(window.selected_path(), str(folder))

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_new_search_and_close_do_not_wait_for_a_reader_or_accept_its_late_reply(self):
        window, wait = self.window()
        for close in (False, True):
            entered, release = threading.Event(), threading.Event()

            def blocked(reader):
                entered.set()
                release.wait(5)
                reader.rows = [['Late', '', False, 1, 0, 0, 0]]
                reader.state = 'done'

            try:
                with patch.object(Search, 'read', blocked):
                    window.query.setText('late')
                    window.enter()
                    worker = window.worker
                    self.assertTrue(entered.wait(1))
                if close:
                    window.close()
                else:
                    window.query.setText('cafe')
                    window.enter()
                    wait(2)
                self.assertTrue(worker.stop.is_set())
                self.assertTrue(worker.is_alive())
                self.assertFalse(window.watchdog.isActive())
                self.assertIsNone(window.ready)
            finally:
                release.set()
                worker.join(1)
            QTest.qWait(50)
            self.assertEqual(window.matches.rowCount(), 0 if close else 2)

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

        with patch.object(QDialog, 'exec', capture), patch('monet_files.find_window.subprocess') as commands:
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
            commands.Popen.assert_not_called()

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
        # Cross the native ranking threshold on installed or packaged builds.
        count = find.NATIVE_RANK_MIN + 1
        for i in range(count):
            (self.root / f'Print {i}.pdf').touch()
        target = self.sub / 'Print 10.pdf'
        target.write_bytes(b'PDF')
        window, wait = self.window()
        window.query.setText('Print')
        self.assertEqual(window.delay.interval(), 200)
        window.kind.setCurrentIndex(window.kind.findData('Documents'))
        self.assertEqual(window.delay.interval(), 0)
        wait(count + 1)
        results = window.results
        window.reload()
        wait(count + 1)
        window.sort_by(2)
        self.assertEqual(window.selected_path(), str(target))
        self.assertEqual(results.currentIndex().row(), 0)
        self.assertEqual(results.verticalScrollBar().value(), 0)
        results.setFocus()
        QTest.keyClick(results, Qt.Key_Down)
        QTest.keyClick(results, Qt.Key_Up)
        window.sort_by(2)
        self.assertEqual(results.currentIndex().row(), count)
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
        wait(count + 1)
        self.assertEqual(window.selected_path(), str(target))

    @unittest.skipUnless(Find, 'Qt Widgets')
    def test_preview_keeps_intentional_selection_but_does_not_scroll_to_a_default_row(self):
        window, wait = self.window()
        rows = snapshot(self.root, [(str(self.root / f'Copy {i}'), False, i, 0) for i in range(600)])
        for picked in (False, True):
            window.refresh()
            worker = window.worker = Mock()
            worker.is_alive.return_value = True
            worker.events.recv.side_effect = [b'p', b'']
            worker.preview = rows[-200:]
            window.receive()
            self.assertEqual(window.results.model().rowCount(), 200)
            self.assertEqual(window.results.currentIndex().data(), 'Copy 400')
            if picked:
                window.results.setCurrentIndex(window.matches.index(5, 0))
            worker.is_alive.return_value = False
            worker.rows, worker.state = rows, 'done'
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
