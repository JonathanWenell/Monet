"""Read-only previews, virtual groups, and durable extraction controls."""
from concurrent.futures import ThreadPoolExecutor
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'linux/share/monet'))
from monet_files import desktop, preview

try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QUrl, QMetaObject
    from PySide6.QtGui import QImage, QColor, QPdfWriter, QPainter
    from PySide6.QtQml import QJSEngine
except ImportError:
    QApplication = None


def jobs_module():
    loader = importlib.machinery.SourceFileLoader('file_jobs', str(ROOT / 'linux/libexec/monet-file-jobs'))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader)); loader.exec_module(module)
    return module


@unittest.skipUnless(importlib.util.find_spec("dbus"), "requires Python D-Bus bindings")
class RenameShortcut(unittest.TestCase):
    def test_repeat_request_only_raises_the_matching_files_dialog(self):
        from monet_files import rename_shortcut
        title = "Configure Keyboard Shortcuts — Dolphin"
        dialog = Mock()
        dialog.get_name.return_value = title
        dialog.get_process_id.return_value = 410
        runner, kwin = Mock(), Mock()
        runner.Match.return_value = [("3_other", title), ("0_other", title), ("0_folder", title), ("0_editor", title)]
        kwin.getWindowInfo.side_effect = [
            {"pid": 411, "caption": title, "hasTransientParent": True},
            {"pid": 410, "caption": title, "hasTransientParent": False},
            {"pid": 410, "caption": title, "hasTransientParent": True},
        ]
        with patch.object(rename_shortcut.dbus, "Interface", side_effect=[runner, kwin]):
            self.assertTrue(rename_shortcut.raise_editor(Mock(), dialog))
        runner.Run.assert_called_once_with("0_editor", "", timeout=.5)

    def test_filter_uses_localized_label_and_preserves_user_input(self):
        from monet_files import rename_shortcut
        field = Mock()
        field.get_accessible_id.return_value = "editor.searchFilter.KTreeWidgetSearchLine"
        field.get_text_iface.return_value.get_character_count.side_effect = [0, 3]
        dialog = Mock()
        dialog.get_accessible_id.return_value = "QApplication.KShortcutsDialog"
        dialog.get_child_count.return_value = 1
        dialog.get_child_at_index.return_value = field
        for _ in range(2):
            rename_shortcut.filter_rename(Mock(), dialog, "Byt namn")
        field.get_editable_text_iface.return_value.set_text_contents.assert_called_once_with("Byt namn")


@unittest.skipUnless(QApplication, 'Qt preview runtime')
class Previews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root = Path(self.temp.name)

    def test_text_image_pdf_and_archive_are_bounded_and_read_only(self):
        text = self.root / 'example.txt'; text.write_text('x' * (preview.TEXT_LIMIT + 100))
        result = preview.data(text)
        self.assertEqual(result['kind'], 'text'); self.assertTrue(result['truncated'])
        self.assertEqual(len(result['text']), preview.TEXT_LIMIT)
        image = self.root / 'photo.png'
        pixels = QImage(1800, 1200, QImage.Format_RGB32); pixels.fill(QColor('red')); pixels.save(str(image))
        self.assertEqual(preview.data(image)['kind'], 'image')
        pdf = self.root / 'report.pdf'; writer = QPdfWriter(str(pdf)); painter = QPainter(writer)
        painter.drawText(50, 100, 'Preview fixture'); painter.end(); del writer
        self.assertEqual(preview.data(pdf)['pages'], 1)
        archive = self.root / 'archive.zip'
        with zipfile.ZipFile(archive, 'w') as out:
            out.writestr('../outside.txt', 'never extract'); out.writestr('$(touch NO).txt', 'never execute')
        before = {path.name: path.read_bytes() for path in self.root.iterdir()}
        result = preview.data(archive)
        self.assertEqual(result['kind'], 'archive'); self.assertEqual(len(result['entries']), 2)
        self.assertEqual({path.name: path.read_bytes() for path in self.root.iterdir()}, before)
        self.assertFalse((self.root.parent / 'outside.txt').exists())

    def test_folder_preview_lists_files_without_sizes_or_unrelated_views(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QDialog, QPlainTextEdit, QPushButton, QTableWidget, QTreeWidget
        (self.root / 'Music').mkdir()
        (self.root / 'Notes.txt').write_text('Read me')
        (self.root / '.hidden').touch()
        (self.root / 'broken').symlink_to('missing')
        original = QDialog.exec
        result = []

        def capture(dialog):
            retry = next(b for b in dialog.findChildren(QPushButton) if b.text() == 'Try again')

            def check():
                tree = dialog.findChild(QTreeWidget)
                if tree and tree.isVisible():
                    result.append(sorted(tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())))
                    result.append(tree.isColumnHidden(1))
                    result.append(bool(dialog.findChild(QPlainTextEdit) or dialog.findChild(QTableWidget)))
                elif not retry.isVisible():
                    return
                timer.stop()
                dialog.reject()

            timer = QTimer(dialog)
            timer.timeout.connect(check)
            timer.start(20)
            QTimer.singleShot(5000, dialog, dialog.reject)
            return original(dialog)

        with patch.object(QDialog, 'exec', capture):
            preview.show(self.root)
        self.assertEqual(result, [['Music', 'Notes.txt', 'broken'], True, False])

    def test_folder_preview_reports_only_additional_visible_entries_as_truncated(self):
        (self.root / '.hidden').touch()
        (self.root / 'one').touch()
        (self.root / 'two').touch()
        with patch.object(preview, 'ENTRY_LIMIT', 2):
            self.assertFalse(preview.data(self.root)['truncated'])
            (self.root / 'three').touch()
            result = preview.data(self.root)
        self.assertTrue(result['truncated'])
        self.assertEqual(len(result['entries']), 2)

    def test_prestarted_reader_is_reaped_if_the_window_cannot_open(self):
        document = self.root / 'notes.txt'
        document.write_text('Opening a preview')
        children = []

        def fail_before_watch(path, parent, executable, worker):
            children.append(worker.process)
            self.assertIsNone(worker.notifier)
            raise RuntimeError('No window')

        with patch.object(preview, '_dialog', fail_before_watch), \
                self.assertRaisesRegex(RuntimeError, 'No window'):
            preview.show(document)
        self.assertEqual(len(children), 1)
        children[0].wait(timeout=2)
        self.assertTrue(children[0].stdin.closed and children[0].stdout.closed)

    def test_failed_initial_reader_can_retry_in_the_same_preview(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QDialog, QPlainTextEdit, QPushButton
        path = self.root / 'example.txt'
        path.write_text('Retry succeeded')
        original, reader = QDialog.exec, preview.Reader
        calls, seen = [], []

        def launch(executable, document):
            calls.append(document)
            if len(calls) == 1:
                raise OSError('Temporary launch failure')
            return reader(executable, document)

        def capture(dialog):
            retry = next(b for b in dialog.findChildren(QPushButton) if b.text() == 'Try again')

            def check():
                if not seen and retry.isVisible():
                    seen.append(retry.text())
                    retry.click()
                field = dialog.findChild(QPlainTextEdit)
                if field and field.isVisible():
                    seen.append(field.toPlainText())
                    timer.stop()
                    dialog.reject()

            timer = QTimer(dialog)
            timer.timeout.connect(check)
            timer.start(20)
            QTimer.singleShot(5000, dialog, dialog.reject)
            return original(dialog)

        with patch.object(preview, 'Reader', launch), patch.object(QDialog, 'exec', capture):
            preview.show(path)
        self.assertEqual(calls, [path, path])
        self.assertEqual(seen, ['Try again', 'Retry succeeded'])

    def test_pdf_worker_turns_pages_and_stops_at_both_ends(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QDialog, QLabel, QToolButton
        pdf = self.root / 'pages.pdf'
        writer = QPdfWriter(str(pdf))
        painter = QPainter(writer)
        painter.drawText(50, 100, 'First')
        writer.newPage()
        painter.drawText(50, 100, 'Second')
        painter.end()
        del writer
        self.assertNotEqual(preview.data(pdf)['image'], preview.data(pdf, 1)['image'])
        self.assertEqual(preview.data(pdf, 2)['kind'], 'message')
        original = QDialog.exec
        seen = []

        def capture(dialog):
            previous = dialog.findChild(QToolButton, 'previewPrevious')
            following = dialog.findChild(QToolButton, 'previewNext')
            position = dialog.findChild(QLabel, 'previewPosition')
            self.assertFalse(previous.icon().isNull())
            self.assertFalse(following.icon().isNull())

            def check():
                if not (previous.isEnabled() or following.isEnabled()):
                    return
                # Paging controls stay responsive while the next page renders.
                if seen and seen[-1][0] == position.text():
                    return
                seen.append((position.text(), previous.isEnabled(), following.isEnabled()))
                if len(seen) == 3:
                    dialog.reject()
                else:
                    (following if len(seen) == 1 else previous).click()

            timer = QTimer(dialog)
            timer.timeout.connect(check)
            timer.start(50)
            QTimer.singleShot(8000, dialog.reject)
            return original(dialog)

        with patch.object(QDialog, 'exec', capture):
            preview.show(str(pdf))
        first = ('Page 1 of 2', False, True)
        self.assertEqual(seen, [first, ('Page 2 of 2', True, False), first])

    def test_preview_cache_reopens_changed_pdf_and_never_uses_missing_pages(self):
        pdf = self.root / 'pages.pdf'

        def write(path, count):
            writer = QPdfWriter(str(path))
            painter = QPainter(writer)
            for i in range(count):
                if i:
                    writer.newPage()
                painter.drawText(100, 200, f'Report {count} page {i}')
            painter.end()
            del writer

        write(pdf, 6)
        pages = preview.Pages(pdf)
        with patch.object(preview, 'data', wraps=preview.data) as render:
            first = pages.read(0)
            second = pages.read(1)
            self.assertNotEqual(json.loads(first)['image'], json.loads(second)['image'])
            self.assertEqual(pages.read(0), first)
            self.assertEqual(render.call_count, 2)
            for i in (2, 3, 0, 4):
                pages.read(i)
            self.assertEqual(list(pages.cache), [2, 3, 0, 4])
            with patch.object(preview, 'CACHE_LIMIT', len(second) + 32):
                pages.read(1)
                self.assertEqual(list(pages.cache), [1])
        new = self.root / 'replacement.pdf'
        write(new, 1)
        new.replace(pdf)
        result = json.loads(pages.read(1))
        self.assertEqual((result['index'], result['pages']), (0, 1))
        self.assertNotEqual(result['image'], json.loads(first)['image'])
        self.assertFalse(pages.cache)
        pdf.unlink()
        with self.assertRaises(FileNotFoundError):
            pages.read(0)

    def test_preview_worker_limits_and_temporary_read_failure(self):
        import errno
        from io import BytesIO
        path = self.root / 'info.txt'
        path.write_text('Some text\nAnother line')
        for bad in (b'-1\n', b'0', b'\n', b'12345678\n', b'./other\n'):
            self.assertEqual(preview.serve(path, BytesIO(bad), BytesIO()), 2)
        original = preview.version
        calls = []

        def flaky(name):
            calls.append(name)
            if len(calls) == 1:
                raise OSError(errno.EIO, 'read failed')
            return original(name)

        out = BytesIO()
        with patch.object(preview, 'version', flaky):
            self.assertEqual(preview.serve(path, BytesIO(b'0\n'), out), 0)
        self.assertEqual(json.loads(out.getvalue())['text'], path.read_text())
        self.assertEqual(len(calls), 3)
        with patch.object(preview, 'REPLY_LIMIT', 8):
            reply = preview.Pages(path).read(0)
            self.assertEqual(json.loads(reply)['kind'], 'error')
        with patch.object(preview, 'version', side_effect=OSError(errno.EIO, 'offline')) as failed:
            out = BytesIO()
            self.assertEqual(preview.serve(path, BytesIO(b'0\n'), out), 0)
            self.assertEqual(failed.call_count, 2)
            self.assertIn('Reconnect', json.loads(out.getvalue())['text'])

    def test_sheet_burst_disconnect_and_retry_preserve_destination(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QTableWidget, QToolButton
        book = self.root / 'reports.xlsx'
        backup = self.root / 'unmounted'
        with zipfile.ZipFile(book, 'w') as archive:
            sheets = ''.join(f'<sheet name="Day {n}"/>' for n in range(1, 6))
            archive.writestr('xl/workbook.xml', f'<workbook><sheets>{sheets}</sheets></workbook>')
            for n in range(1, 6):
                archive.writestr(f'xl/worksheets/sheet{n}.xml',
                                 f'<sheetData><row><c r="A1"><v>{n}</v></c></row></sheetData>')
        original = QDialog.exec
        seen = []
        requested = []
        request = preview.Reader.request

        def record(worker, index):
            requested.append(index)
            request(worker, index)

        def capture(dialog):
            previous = dialog.findChild(QToolButton, 'previewPrevious')
            following = dialog.findChild(QToolButton, 'previewNext')
            position = dialog.findChild(QLabel, 'previewPosition')
            retry = next(b for b in dialog.findChildren(QPushButton) if b.text() == 'Try again')

            def check():
                grid = dialog.findChild(QTableWidget)
                if grid is None:
                    return
                if len(seen) == 2 and retry.isVisible():
                    seen.append((position.text(), grid.isVisible()))
                    backup.rename(book)
                    retry.click()
                elif grid.isVisible() and grid.item(0, 0):
                    number = grid.item(0, 0).text()
                    if not seen and number == '1':
                        seen.append(position.text())
                        for _ in range(4):
                            following.click()
                        previous.click()
                    elif len(seen) == 1 and number == '4':
                        seen.append(position.text())
                        book.rename(backup)
                        for _ in range(3):
                            previous.click()
                    elif len(seen) == 3 and number == '1':
                        seen.append(position.text())
                        timer.stop()
                        dialog.reject()

            timer = QTimer(dialog)
            timer.timeout.connect(check)
            timer.start(20)
            QTimer.singleShot(8000, dialog, dialog.reject)
            return original(dialog)

        with patch.object(QDialog, 'exec', capture), patch.object(preview.Reader, 'request', record):
            preview.show(book)
        self.assertEqual(seen, ['Sheet 1 of 5', 'Sheet 4 of 5', ('', False), 'Sheet 1 of 5'])
        self.assertEqual(requested, [0, 1, 3, 2, 0])

    def test_stalled_reader_is_replaced_and_idle_reader_released(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QToolButton
        stalled = self.root / 'stalled.py'
        stalled.write_text("import time\ninput()\nprint('{', end='', flush=True)\ntime.sleep(30)\n")
        book = self.root / 'sheets.xlsx'
        with zipfile.ZipFile(book, 'w') as archive:
            archive.writestr('xl/workbook.xml', '<workbook><sheets><sheet name="A"/><sheet name="B"/></sheets></workbook>')
            for n in (1, 2):
                archive.writestr(f'xl/worksheets/sheet{n}.xml', '<sheetData/>')
        original = QDialog.exec
        reader = preview.Reader
        children = []
        seen = []

        def start(executable, path):
            instance = reader(executable if children else stalled, path)
            children.append(instance.process)
            return instance

        def capture(dialog):
            following = dialog.findChild(QToolButton, 'previewNext')
            position = dialog.findChild(QLabel, 'previewPosition')
            retry = next(b for b in dialog.findChildren(QPushButton) if b.text() == 'Try again')

            def check():
                if not seen and retry.isVisible():
                    seen.extend(label.text() for label in dialog.findChildren(QLabel)
                                if label.isVisible() and 'too long' in label.text())
                    preview.TIMEOUT_MS = 6000
                    retry.click()
                elif len(seen) == 1 and position.text() == 'Sheet 1 of 2' and children[-1].poll() is not None:
                    seen.append(position.text())
                    following.click()
                elif position.text() == 'Sheet 2 of 2':
                    seen.append(position.text())
                    timer.stop()
                    dialog.reject()

            timer = QTimer(dialog)
            timer.timeout.connect(check)
            timer.start(20)
            QTimer.singleShot(8000, dialog, dialog.reject)
            return original(dialog)

        with patch.object(QDialog, 'exec', capture), patch.object(preview, 'Reader', start), \
                patch.object(preview, 'TIMEOUT_MS', 250), patch.object(preview, 'IDLE_MS', 100):
            preview.show(book)
        self.assertEqual(seen, ['Preview took too long. Open this file in its application.',
                                'Sheet 1 of 2', 'Sheet 2 of 2'])
        self.assertEqual(len(children), 3)
        for child in children:
            child.wait(timeout=2)

    def test_special_files_do_not_block_and_archive_lists_are_capped(self):
        if hasattr(os, 'mkfifo'):
            pipe = self.root / 'pipe'; os.mkfifo(pipe)
            self.assertEqual(preview.data(pipe)['kind'], 'message')
        archive = self.root / 'many.zip'
        with zipfile.ZipFile(archive, 'w') as out:
            for index in range(300): out.writestr(str(index), '')
        result = preview.data(archive)
        self.assertEqual(len(result['entries']), preview.ENTRY_LIMIT); self.assertTrue(result['truncated'])

    def test_word_document_is_plain_text_and_gui_worker_renders(self):
        document = self.root / 'notes.docx'
        with zipfile.ZipFile(document, 'w') as out:
            out.writestr('word/document.xml', '<document><p><t>Notes from Stockholm</t></p></document>')
        self.assertEqual(preview.data(document)['text'], 'Notes from Stockholm')
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QDialog, QPlainTextEdit
        original = QDialog.exec
        result = []
        def capture(dialog):
            def check():
                field = dialog.findChild(QPlainTextEdit)
                if field and 'Notes from Stockholm' in field.toPlainText():
                    result.append(True); dialog.grab().save('/tmp/monet-files-preview/document.png'); dialog.reject()
            timer = QTimer(dialog); timer.setInterval(100); timer.timeout.connect(check); timer.start()
            QTimer.singleShot(5000, dialog.reject)
            return original(dialog)
        with patch.object(QDialog, 'exec', capture): preview.show(str(document))
        self.assertTrue(result)

    @unittest.skipUnless(shutil.which('7z'), 'native 7-Zip lister')
    def test_seven_zip_lists_contents_without_extracting(self):
        source = self.root / 'notes.txt'; source.write_text('read only')
        archive = self.root / 'notes.7z'
        subprocess.run(['7z', 'a', str(archive), str(source)], stdout=subprocess.DEVNULL, check=True)
        before = sorted(path.name for path in self.root.iterdir())
        result = preview.data(archive)
        self.assertEqual(result['kind'], 'archive')
        self.assertEqual(result['entries'][0]['name'], 'notes.txt')
        self.assertEqual(before, sorted(path.name for path in self.root.iterdir()))


class Stacks(unittest.TestCase):
    def test_date_groups_and_partial_group_notices(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name, days in (('today.txt', 0), ('yesterday.txt', 1), ('recent.txt', 3), ('old.txt', 10)):
                path = root / name; path.touch(); stamp = time.time() - days * 86400
                os.utime(path, (stamp, stamp))
            groups = {group['name']: group for group in desktop.stacks('date', root)['groups']}
            self.assertEqual(groups['Today']['items'][0]['name'], 'today.txt')
            self.assertEqual(groups['Yesterday']['items'][0]['name'], 'yesterday.txt')
            self.assertEqual(groups['Last 7 days']['items'][0]['name'], 'recent.txt')
            self.assertEqual(groups['Older']['items'][0]['name'], 'old.txt')
            self.assertTrue(desktop.stacks(folder=root, visible=1)['limited'])

    def test_groups_do_not_move_files_or_traverse_folders_and_links(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'photos').mkdir(); (root / 'photos/inside.jpg').write_bytes(b'not enumerated')
            for name in ('photo.jpg', 'report.pdf', 'bundle.tar.gz', 'video.mp4', '.private'):
                (root / name).touch()
            (root / 'link').symlink_to(root / 'photos', target_is_directory=True)
            before = sorted(str(path.relative_to(root)) for path in root.rglob('*'))
            result = desktop.stacks(folder=root)
            groups = {group['name']: group for group in result['groups']}
            self.assertEqual(groups['Folders']['count'], 1)
            self.assertEqual(groups['Archives']['items'][0]['name'], 'bundle.tar.gz')
            self.assertEqual(sum(group['count'] for group in groups.values()), 6)
            self.assertEqual(before, sorted(str(path.relative_to(root)) for path in root.rglob('*')))
            self.assertTrue(desktop.stacks(folder=root, limit=2)['limited'])

    @unittest.skipUnless(QApplication, 'Qt JavaScript runtime')
    def test_toggle_restores_filter_and_keeps_a_newer_user_filter(self):
        app = QApplication.instance() or QApplication([])
        engine = QJSEngine()
        result = engine.evaluate('''var gridUnit=20, config={General:{url:"desktop:/",filterMode:1,filterPattern:"*.png",filterMimeTypes:["image/png"]},MonetStacks:{}}, widgets=[];
var d={type:"org.kde.plasma.folder",currentConfigGroup:["General"],widgets:()=>widgets,
 readConfig:(k,f)=>config[d.currentConfigGroup[0]][k]===undefined?f:config[d.currentConfigGroup[0]][k],
 writeConfig:(k,v)=>config[d.currentConfigGroup[0]][k]=v,reloadConfig:()=>{},
 addWidget:()=>{var w={remove:()=>widgets=[]};widgets.push(w);return w;}};
function desktops(){return[d];}''')
        self.assertFalse(result.isError(), result.toString())
        source = (ROOT / 'linux/share/monet/stacks.js').read_text()
        def run():
            result = engine.evaluate(source); self.assertFalse(result.isError(), result.toString())
            return json.loads(engine.evaluate('JSON.stringify(config.General)').toString())
        self.assertEqual(run()['filterMode'], 2)
        saved = run(); self.assertEqual(saved['filterMode'], 1); self.assertEqual(saved['filterPattern'], '*.png')
        run(); engine.evaluate('config.General.filterPattern="*.pdf";config.General.filterMode=1;')
        self.assertEqual(run()['filterPattern'], '*.pdf')
        # Adding through the gallery enables the existing widget without a toggle
        # removing it. A stale receipt is repaired after native widget removal.
        engine.evaluate('widgets=[{remove:()=>widgets=[]}]; var forceOn=true;')
        self.assertEqual(run()['filterMode'], 2)
        engine.evaluate('forceOn=undefined; widgets=[]; var reconcile=true;')
        self.assertEqual(run()['filterPattern'], '*.pdf')


@unittest.skipUnless(os.name == 'posix', 'POSIX archive worker')
class Transfers(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root = Path(self.temp.name)
        self.bin = self.root / 'bin'; self.bin.mkdir()
        self.env = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / 'state'), PATH=str(self.bin) + ':' + os.environ['PATH'])
        self.env.start(); self.addCleanup(self.env.stop)
        self.module = jobs_module(); self.queue = self.module.Queue()
        self.source = self.root / 'An archive $(touch NO).zip'; self.source.write_bytes(b'fixture')
        (self.bin / 'dolphin').write_text('#!/bin/sh\nexit 0\n'); (self.bin / 'dolphin').chmod(0o700)

    def ark(self, code):
        path = self.bin / 'ark'; path.write_text('#!/usr/bin/python3\n' + code); path.chmod(0o700)

    def test_progress_snapshot_escapes_paths_without_importing_the_http_client(self):
        target = self.root / 'Hämtat #1%?'
        job = self.queue.submit(self.source, target)
        self.queue.change(job['token'], state='done')
        with patch.dict(sys.modules, {'urllib.request': None, 'uuid': None, 'tempfile': None}):
            snapshot = jobs_module().Queue().status()
        self.assertEqual([row['destinationUrl'] for row in snapshot], [target.resolve().as_uri()])

    def wait(self, token, state):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            job = self.queue.read(token)
            if job['state'] == state: return job
            time.sleep(.025)
        self.fail((state, job))

    def test_invalid_lock_is_skipped_without_blocking_other_transfers(self):
        job = self.queue.submit(self.source, self.root / 'one')
        other = self.queue.submit(self.source, self.root / 'two')
        self.queue.change(job['token'], state='failed')
        path = self.queue.folder / (job['token'] + '.lock')
        path.unlink()
        os.mkfifo(path)
        with patch.object(self.module.os, 'open', wraps=os.open) as opened:
            with self.assertRaises(OSError):
                self.queue.control(job['token'], 'retry')
            self.assertTrue(opened.call_args.args[1] & os.O_NONBLOCK)
        self.assertTrue(path.is_fifo())
        self.assertEqual(self.queue.control(other['token'], 'cancel')['command'], 'cancel')

    def test_extraction_notices_coalesce_for_one_burst_only(self):
        result = subprocess.CompletedProcess([], 0, stdout="75\n")
        with patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.root)), patch.object(
                self.module.subprocess, 'run', return_value=result) as notify, patch.object(
                self.module.time, 'monotonic', side_effect=[100, 103, 103, 140, 140]):
            for _ in range(3):
                self.module.notify_failure()
        first, repeated, later = [call.args[0] for call in notify.call_args_list]
        self.assertIn('--hint=string:desktop-entry:org.kde.dolphin', first)
        self.assertNotIn('--replace-id=75', first)
        self.assertIn('--replace-id=75', repeated)
        self.assertIn('2', repeated[-2])
        self.assertNotIn('--replace-id=75', later)

    def test_background_failure_notifies_without_opening_a_transfers_window(self):
        self.ark('raise SystemExit(1)\n')
        job = self.queue.submit(self.source, self.root / 'extracted')
        with patch.object(self.module, 'notify_failure') as notice:
            self.queue.run(job['token'])
            notice.assert_called_once_with()
        self.assertEqual(self.queue.read(job['token'])['state'], 'failed')
        with patch.object(self.module.subprocess, 'run', side_effect=FileNotFoundError):
            self.module.notify_failure()  # Missing notification service does not hide the recorded error.

    def test_folder_reveal_is_independent_and_preserves_a_literal_destination(self):
        destination = self.root / "Folder $HOME %U å"
        with patch.object(shutil, "which", side_effect=lambda name: str(self.bin / name)), \
                patch.object(self.module.subprocess, "run") as run, \
                patch.object(self.module.subprocess, "Popen") as direct:
            run.return_value.returncode = 0
            self.module.reveal_folder(destination)
            command = run.call_args.args[0]
            self.assertIn("--expand-environment=no", command)
            self.assertIn("--slice=app.slice", command)
            self.assertEqual(command[-2:], [str(self.bin / "dolphin"), str(destination)])
            run.side_effect = subprocess.TimeoutExpired("systemd-run", 3)
            self.module.reveal_folder(destination)
            direct.assert_not_called()
            run.side_effect = FileNotFoundError()
            self.module.reveal_folder(destination)
            self.assertEqual(direct.call_args.args[0], command[-2:])

    def test_detached_worker_survives_submitter_and_preserves_partial_output_on_retry(self):
        self.ark('from pathlib import Path\nPath("partial").write_text("keep")\nraise SystemExit(1)\n')
        job = self.queue.submit(self.source, self.root / 'extracted')
        self.queue.launch(job['token']); self.wait(job['token'], 'failed')
        self.assertEqual((self.root / 'extracted/partial').read_text(), 'keep')
        self.ark('from pathlib import Path\nPath("complete").write_text("done")\n')
        retry = self.queue.control(job['token'], 'retry'); self.wait(retry['token'], 'done')
        self.assertNotEqual(job['destination'], retry['destination'])
        self.assertEqual((self.root / 'extracted/partial').read_text(), 'keep')
        self.assertEqual((Path(retry['destination']) / 'complete').read_text(), 'done')
        self.assertFalse((self.root / 'NO').exists())

    def test_pause_resume_cancel_and_existing_destination(self):
        self.ark('import time\nfrom pathlib import Path\nPath("started").touch()\ntime.sleep(30)\n')
        job = self.queue.submit(self.source, self.root / 'output')
        with self.assertRaises(FileExistsError): self.queue.submit(self.source, self.root / 'output')
        self.queue.launch(job['token']); self.wait(job['token'], 'running')
        self.addCleanup(lambda: self.queue.control(job['token'], 'cancel') if self.queue.read(job['token'])['state'] in self.module.ACTIVE else None)
        self.queue.control(job['token'], 'pause'); self.wait(job['token'], 'paused')
        self.queue.control(job['token'], 'resume'); self.wait(job['token'], 'running')
        self.queue.control(job['token'], 'cancel'); self.wait(job['token'], 'cancelled')
        self.assertTrue((self.root / 'output').is_dir())

    def test_changed_input_and_lost_worker_never_report_success(self):
        job = self.queue.submit(self.source, self.root / 'output')
        self.source.write_bytes(b'changed input')
        self.queue.run(job['token'], reveal=False)
        self.assertEqual(self.queue.read(job['token'])['state'], 'failed')
        self.queue.change(job['token'], state='running', updated=1)
        stale = self.queue.read(job['token']); stale['updated'] = 1; self.queue.write(stale)
        self.assertEqual(self.queue.status()[0]['state'], 'interrupted')

    def test_bad_history_never_hides_other_jobs_or_consumes_the_last_slot(self):
        old = self.queue.submit(self.source, self.root / 'old')
        old.update(state='done', updated=1)
        self.queue.write(old)
        for i in range(98):
            self.queue.write(dict(old, token=f'{i + 1:032x}', updated=2))
        bad = self.queue.folder / ('e' * 32 + '.json')
        bad.write_bytes(b'{"token":')
        for index, content in enumerate((b'[]', b'[' * 1100, b'{}', b' ' * 65537)):
            (self.queue.folder / (f'{1000 + index:032x}.json')).write_bytes(content)
        os.mkfifo(self.queue.folder / ('c' * 32 + '.json'))
        (self.queue.folder / ('d' * 32 + '.json')).symlink_to(self.source)
        job = self.queue.submit(self.source, self.root / 'next')
        self.assertEqual(len(self.queue.status()), 100)
        self.assertEqual(self.queue.read(old['token']), old)
        with self.assertRaises(FileExistsError):
            self.queue.submit(self.source, self.root / 'next')
        self.assertEqual(self.queue.read(old['token']), old)
        self.queue.submit(self.source, self.root / 'another')
        self.assertEqual(len(self.queue.status()), 100)
        self.assertEqual(self.queue.read(job['token']), job)
        with self.assertRaises(FileNotFoundError):
            self.queue.read(old['token'])
        self.assertEqual(bad.read_bytes(), b'{"token":')
        self.assertTrue((self.root / 'old').is_dir())

    def test_full_queue_recovers_an_abandoned_slot_without_opening_transfers(self):
        job = self.queue.submit(self.source, self.root / 'partial')
        (self.root / 'partial/keep').write_text('kept')
        self.queue.write(dict(job, updated=1, state='running'))
        for i in range(99):
            self.queue.write(dict(job, token=f'{i + 1:032x}'))
        # A long-running worker can have a very old timestamp. Never evict
        # its entry until it releases the worker lock.
        with self.queue.lock(job['token'], worker=True):
            with self.assertRaisesRegex(ValueError, 'Too many active'):
                self.queue.submit(self.source, self.root / 'next')
            self.assertFalse((self.root / 'next').exists())
            self.assertEqual(self.queue.read(job['token'])['state'], 'running')
        next_job = self.queue.submit(self.source, self.root / 'next')
        self.assertEqual(len(list(self.queue.records())), 100)
        self.assertEqual(self.queue.read(next_job['token']), next_job)
        self.assertEqual((self.root / 'partial/keep').read_text(), 'kept')

    def test_missing_archive_retry_reports_recovery_and_keeps_original_job(self):
        from contextlib import redirect_stdout
        import io
        job = self.queue.submit(self.source, self.root / 'output')
        self.queue.change(job['token'], state='failed')
        self.source.unlink()
        result = io.StringIO()
        with redirect_stdout(result):
            self.assertEqual(self.module.main(['retry', 'files', job['token']]), 1)
        self.assertEqual(json.loads(result.getvalue())['problem'],
                         self.module.tr('Check the file location or reconnect the drive, then try again.'))
        self.assertEqual([row['token'] for row in self.queue.status()], [job['token']])
        self.assertFalse((self.root / 'output (2)').exists())

    def test_retry_rechecks_both_the_original_archive_and_the_destination_parent(self):
        import io
        from contextlib import redirect_stdout
        target = self.root / 'removable'
        target.mkdir()
        job = self.queue.submit(self.source, target / 'Documents')
        self.queue.change(job['token'], state='failed')
        original = self.root / 'original'
        self.source.rename(original)
        shutil.copy2(original, self.source)  # Same name, size and timestamps, new file.
        with patch.object(self.module.Queue, 'launch') as launch:
            for changed in ('archive', 'parent'):
                if changed == 'parent':
                    self.source.unlink()
                    original.rename(self.source)
                    target.rename(self.root / 'disconnected')
                    target.mkdir()
                response = io.StringIO()
                with redirect_stdout(response):
                    self.assertEqual(self.module.main(['retry', 'files', job['token']]), 1)
                self.assertIn('Open the archive again', json.loads(response.getvalue())['problem'])
                self.assertFalse((target / 'Documents (2)').exists())
                self.assertEqual(len(self.queue.status()), 1)
            launch.assert_not_called()

    @patch('os.fstatvfs', return_value=Mock(f_fsid=55))
    def test_retry_after_device_renumbering_keeps_partial_files_and_refreshes_identities(self, _volume):
        job = self.queue.submit(self.source, self.root / 'Projects')
        partial = self.root / 'Projects/partial'
        partial.write_text('keep')
        for field in ('sourceIdentity', 'parentIdentity', 'destinationIdentity'):
            job[field][0] += 11
        self.queue.write(dict(job, state='running', updated=1))
        self.assertEqual(self.queue.status()[0]['state'], 'interrupted')
        with patch.object(self.queue, 'launch') as launch:
            next_job = self.queue.control(job['token'], 'retry')
            launch.assert_called_once_with(next_job['token'])
        self.assertEqual(next_job['sourceIdentity'][0], self.source.stat().st_dev)
        self.assertEqual(next_job['parentIdentity'][0], self.root.stat().st_dev)
        self.assertEqual(Path(next_job['destination']), self.root / 'Projects (2)')
        self.assertEqual(partial.read_text(), 'keep')

    def test_reused_device_number_and_wrong_volume_never_start_retry(self):
        job = self.queue.submit(self.source, self.root / 'Projects')
        for key in ('parentFilesystem', 'sourceFilesystem'):
            with self.subTest(key=key), patch.object(self.queue, 'launch') as launch:
                self.queue.write(dict(job, state='failed', **{key: job[key] + 1}))
                with self.assertRaises(self.module.RetryUnavailable):
                    self.queue.control(job['token'], 'retry')
                self.assertFalse((self.root / 'Projects (2)').exists())
                launch.assert_not_called()

    def test_remount_does_not_accept_a_changed_source_with_restored_size_and_mtime(self):
        job = self.queue.submit(self.source, self.root / 'Projects')
        job['sourceIdentity'][0] += 1
        job['sourceCtimeNs'] -= 1
        self.queue.write(dict(job, state='interrupted'))
        with self.assertRaises(self.module.RetryUnavailable):
            self.queue.control(job['token'], 'retry')
        self.assertFalse((self.root / 'Projects (2)').exists())

    def test_missing_volume_id_or_legacy_record_still_requires_exact_device(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy), patch.object(os, 'fstatvfs', side_effect=OSError), \
                    patch.object(self.queue, 'launch') as launch:
                job = self.queue.submit(self.source, self.root / str(legacy))
                if legacy:
                    for field in ('parentIdentity', 'parentFilesystem', 'sourceFilesystem', 'sourceCtimeNs'):
                        del job[field]
                job['state'] = 'failed'
                for field in ('sourceIdentity', 'destinationIdentity'):
                    job[field][0] += 1
                    self.queue.write(job)
                    with self.assertRaises(self.module.RetryUnavailable):
                        self.queue.control(job['token'], 'retry')
                    job[field][0] -= 1
                launch.assert_not_called()
                self.queue.write(job)
                self.queue.control(job['token'], 'retry')
                launch.assert_called_once()

    def test_incomplete_filesystem_info_cannot_be_treated_as_a_legacy_request(self):
        job = self.queue.submit(self.source, self.root / 'Projects')
        del job['sourceFilesystem']
        self.queue.write(dict(job, state='failed'))
        with self.assertRaisesRegex(ValueError, 'Invalid transfer record'):
            self.queue.control(job['token'], 'retry')

    def test_clock_rollback_recovers_only_abandoned_jobs(self):
        job = self.queue.submit(self.source, self.root / 'Projects')
        self.queue.write(dict(job, updated=time.time() + 3600, state='running'))
        with self.queue.lock(job['token'], worker=True):
            self.assertEqual(self.queue.status()[0]['state'], 'running')
        self.assertEqual(self.queue.status()[0]['state'], 'interrupted')

    def test_retry_reuses_one_reservation_and_numbers_consecutive_attempts(self):
        job = self.queue.submit(self.source, self.root / 'Reports (2025)')
        self.queue.change(job['token'], state='interrupted')
        for index in range(2, 32):
            (self.root / f'Reports (2025) ({index})').symlink_to(self.root / 'absent')
        with patch.object(self.queue, 'launch'), patch.object(self.queue, 'submit', wraps=self.queue.submit) as submit:
            second = self.queue.control(job['token'], 'retry')
            self.assertEqual(submit.call_count, 1)
            self.assertEqual(Path(second['destination']).name, 'Reports (2025) (32)')
            self.queue.change(second['token'], state='failed')
            third = self.queue.control(second['token'], 'retry')
            self.assertEqual(Path(third['destination']).name, 'Reports (2025) (33)')
        self.assertTrue((self.root / 'Reports (2025) (31)').is_symlink())

    def test_corrupt_store_list_keeps_archive_controls_and_original_data(self):
        from contextlib import redirect_stdout
        import io
        job = self.queue.submit(self.source, self.root / 'archive')
        store = self.root / 'state/monet/store/downloads.json'
        store.parent.mkdir()
        store.write_text('{"unfinished"')
        result = io.StringIO()
        with redirect_stdout(result):
            self.assertEqual(self.module.main(['status']), 0)
        data = json.loads(result.getvalue())
        self.assertTrue(data['partial'])
        self.assertEqual(data['files'][0]['token'], job['token'])
        self.assertEqual(data['store'], [])
        self.assertEqual(store.read_text(), '{"unfinished"')

    def test_refresh_rechecks_stale_result_after_worker_exits(self):
        job = self.queue.submit(self.source, self.root / 'completed')
        stale = dict(job, state='running', updated=1)
        self.queue.write(stale)
        # Another process committed its result after the panel read the row.
        done = self.queue.change(job['token'], state='done', progress=1)
        with patch.object(self.queue, 'records', return_value=[stale]):
            self.assertEqual(self.queue.status()[0]['state'], 'done')
        self.assertEqual(self.queue.read(job['token']), done)
        self.queue.write(dict(stale, command='cancel'))
        self.assertEqual(self.queue.status()[0]['state'], 'cancelled')

    def test_slow_drive_reservation_does_not_block_another_submission(self):
        from threading import Event
        blocked, release = Event(), Event()
        mkdir = Path.mkdir
        drive = self.root / 'removable'

        def slow(path, *args, **kwargs):
            if path == drive:
                blocked.set()
                if not release.wait(5):
                    raise TimeoutError
            return mkdir(path, *args, **kwargs)

        with patch.object(Path, 'mkdir', slow), ThreadPoolExecutor(2) as pool:
            first = pool.submit(self.queue.submit, self.source, drive)
            try:
                self.assertTrue(blocked.wait(2))
                local = pool.submit(self.queue.submit, self.source, self.root / 'Downloads')
                self.assertEqual(local.result(2)['state'], 'queued')
            finally:
                release.set()
            self.assertEqual(first.result(2)['state'], 'queued')
        self.assertEqual(len(self.queue.status()), 2)

    def test_simultaneous_retries_launch_once_and_keep_partial_folder(self):
        job = self.queue.submit(self.source, self.root / 'unpacked')
        token = job['token']
        self.queue.change(token, state='failed')
        partial = self.root / 'unpacked/partial'
        partial.write_text('keep')
        with patch.object(self.queue, 'launch') as launch, ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.queue.control(token, 'retry'), range(4)))
            launch.assert_called_once_with(results[0]['token'])
        self.assertEqual(len({result['token'] for result in results}), 1)
        self.assertEqual(Path(results[0]['destination']).name, 'unpacked (2)')
        history = {row['token']: row for row in self.queue.status()}
        self.assertTrue(history[token]['retried'])
        self.assertEqual(len(history), 2)
        self.assertEqual(partial.read_text(), 'keep')

    def test_cancel_wins_against_late_pause_and_missing_source(self):
        job = self.queue.submit(self.source, self.root / 'cancelled')
        token = job['token']
        self.queue.control(token, 'cancel')
        self.queue.control(token, 'pause')
        self.source.unlink()
        with patch.object(self.module.subprocess, 'Popen') as launch:
            self.queue.run(token, reveal=False)
            launch.assert_not_called()
        result = self.queue.read(token)
        self.assertEqual((result['state'], result['command']), ('cancelled', ''))

    def test_monitor_works_without_process_notifications(self):
        self.ark('from pathlib import Path\nPath("finished").touch()\n')
        job = self.queue.submit(self.source, self.root / 'out')
        with patch.object(os, 'pidfd_open', side_effect=OSError, create=True):
            self.queue.run(job['token'], reveal=False)
        self.assertEqual(self.queue.read(job['token'])['state'], 'done')
        self.assertTrue((self.root / 'out/finished').exists())

    def test_preassigned_submission_token_cannot_replace_an_existing_job(self):
        token='b'*32
        job=self.queue.submit(self.source,self.root/'first',token=token)
        original=self.queue.read(token)
        with self.assertRaises(FileExistsError):self.queue.submit(self.source,self.root/'second',token=token)
        self.assertEqual(self.queue.read(token),original)
        self.assertEqual(job['token'],token)
        self.assertFalse((self.root/'second').exists())
        with self.assertRaises(ValueError): self.queue.submit(self.source,self.root/'invalid',token='0'*32)
        self.assertFalse((self.root/'invalid').exists())

    def test_destination_replaced_during_extraction_never_reports_success(self):
        self.ark('from pathlib import Path\n'
                 'folder=Path.cwd(); retained=folder.with_name("retained-partial")\n'
                 'folder.rename(retained); folder.mkdir()\n'
                 '(retained / "partial").write_text("keep")\n')
        job = self.queue.submit(self.source, self.root / 'output')
        self.queue.run(job['token'], reveal=False)
        result = self.queue.read(job['token'])
        self.assertEqual(result['state'], 'failed')
        self.assertIn('folder changed', result['error'])
        self.assertEqual((self.root / 'retained-partial/partial').read_text(), 'keep')
        self.assertEqual(list((self.root / 'output').iterdir()), [])

    def test_destination_disappearing_after_successful_backend_keeps_partial_files(self):
        self.ark('from pathlib import Path\n'
                 'folder=Path.cwd(); (folder / "partial").write_text("keep")\n'
                 'folder.rename(folder.with_name("disconnected-output"))\n')
        job = self.queue.submit(self.source, self.root / 'output')
        self.queue.run(job['token'], reveal=False)
        self.assertEqual(self.queue.read(job['token'])['state'], 'failed')
        self.assertEqual(self.queue.read(job['token'])['error'],
                         self.module.tr('Check the file location or reconnect the drive, then try again.'))
        self.assertEqual((self.root / 'disconnected-output/partial').read_text(), 'keep')

    @unittest.skipUnless(shutil.which('ark'), 'native Ark backend')
    def test_native_zip_worker_and_destination_url(self):
        with zipfile.ZipFile(self.source, 'w') as archive: archive.writestr('readme.txt', 'native extraction')
        job = self.queue.submit(self.source, self.root / 'output #å')
        self.queue.run(job['token'], reveal=False)
        self.assertEqual(self.queue.read(job['token'])['state'], 'done')
        self.assertEqual((self.root / 'output #å/readme.txt').read_text(), 'native extraction')
        self.assertEqual(self.queue.status()[0]['destinationUrl'], (self.root / 'output #å').as_uri())


@unittest.skipUnless(QApplication and shutil.which('plasmawindowed'), 'native Plasma widget host')
class NativeWidgets(unittest.TestCase):
    def test_stacks_render_with_native_plasma(self):
        subprocess.run([sys.executable, str(ROOT / 'tests/fixtures/files-qol-native.py'), 'stacks'], check=True, timeout=20)

    def test_transfers_render_with_native_jobs_model(self):
        subprocess.run([sys.executable, str(ROOT / 'tests/fixtures/files-qol-native.py'), 'transfers'], check=True, timeout=20)


@unittest.skipUnless(sys.platform.startswith('linux'), 'Linux Files')
class ThisPC(unittest.TestCase):
    def test_remount_at_same_location_refreshes_only_the_changed_shortcut(self):
        from monet_files import computer
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
                'XDG_DATA_HOME': temp, 'XDG_RUNTIME_DIR': str(Path(temp) / 'runtime')}):
            root = Path(temp)
            disk = root / 'USB #1'
            items = [('System drive', Path('/'), 'preferences-system-disks'), ('Photos', disk, 'drive-removable-media')]
            with (patch('monet_files.drives.mounts', return_value={disk: ('42', '/dev/sdb', 'ext4')}) as mounts,
                  patch.object(computer, 'mount_generations', return_value={'42': '2147483674'}) as generations):
                landing = computer.refresh(items=items)
                system = (landing / 'System drive').stat()
                shortcut = landing / 'Photos'
                self.assertIn('X-Monet-MountId=42\n', shortcut.read_text())
                self.assertIn('X-Monet-UniqueId=2147483674\n', shortcut.read_text())
                generations.return_value = {'42': '2147483675'}
                computer.refresh(items=items)
                self.assertIn('X-Monet-UniqueId=2147483675\n', shortcut.read_text())
                mounts.return_value = {disk: ('85', '/dev/sdb', 'ext4')}
                computer.refresh(items=items)
                self.assertIn('X-Monet-MountId=85\n', shortcut.read_text())
                mounts.side_effect = OSError()
                computer.refresh(items=items)
                self.assertIn('X-Monet-MountId=0\n', shortcut.read_text())
                self.assertEqual((landing / 'System drive').stat(), system)
                self.assertFalse(disk.exists())

    def test_mount_generations_are_bounded_and_optional(self):
        from monet_files import computer
        with patch('subprocess.run', return_value=subprocess.CompletedProcess(
                [], 0, stdout=b'42 2147483674\ninvalid\n12 /bad\n')) as run:
            self.assertEqual(computer.mount_generations(), {'42': '2147483674'})
            self.assertIn('--kernel=listmount', run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs['timeout'], 2)
            run.side_effect = subprocess.TimeoutExpired('findmnt', 2)
            self.assertEqual(computer.mount_generations(), {})

    def test_drive_index_tracks_visible_names_and_removal_without_accessing_targets(self):
        from monet_files import computer
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
                'XDG_DATA_HOME': temp, 'XDG_RUNTIME_DIR': str(Path(temp) / 'runtime')}):
            root = Path(temp)
            index = root / 'runtime/monet/this-pc-drives.json'
            landing = computer.location()
            landing.mkdir(parents=True)
            (landing / 'Bilder & musik').write_text('my document')
            folders = [('Home', root, 'user-home'), ('Projects', root / 'Work', computer.PIN_ICON)]
            disk = root / 'USB #1'
            drives = [('System drive', Path('/'), 'preferences-system-disks'),
                      ('Bilder & musik', disk, 'drive-removable-media'),
                      ('Bilder & musik', root / 'USB #2', 'drive-harddisk')]
            computer.refresh(items=folders + drives)
            self.assertEqual(json.loads(index.read_text()), {
                'page': str(landing), 'drives': {'/': 'System drive', str(disk): 'Bilder & musik (2)',
                                                 str(root / 'USB #2'): 'Bilder & musik (3)'}})
            self.assertEqual(index.stat().st_mode & 0o777, 0o600)
            self.assertFalse(disk.exists())
            computer.refresh(items=folders + drives[:1])
            self.assertEqual(json.loads(index.read_text())['drives'], {'/': 'System drive'})
            self.assertEqual((landing / 'Bilder & musik').read_text(), 'my document')
            self.assertFalse((landing / 'Bilder & musik (2)').exists())
            computer.refresh(root / 'other', drives)
            self.assertEqual(json.loads(index.read_text())['drives'], {'/': 'System drive'})

    def test_drive_index_is_optional_and_respects_user_files(self):
        from monet_files import computer
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
                'XDG_DATA_HOME': temp, 'XDG_RUNTIME_DIR': temp}):
            root = Path(temp)
            landing = computer.location()
            index = root / 'monet/this-pc-drives.json'
            disk = [('Disk', root / 'Offline', 'drive-harddisk')]
            with patch.object(os, 'link', side_effect=FileExistsError):
                computer.refresh(items=disk)
            self.assertEqual(json.loads(index.read_text())['drives'], {})
            index.unlink()
            index.mkdir()
            computer.refresh(items=disk)
            self.assertTrue((landing / 'Disk').is_file())
            self.assertFalse(list(index.parent.glob('.drives-*')))
            del os.environ['XDG_RUNTIME_DIR']
            computer.refresh(items=[])
            self.assertFalse((landing / 'Disk').exists())

    def test_pins_follow_places_without_duplicate_folders_or_device_probes(self):
        from monet_files import computer
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
                'XDG_DATA_HOME': temp, 'XDG_RUNTIME_DIR': str(Path(temp) / 'runtime')}):
            root = Path(temp)
            landing = computer.location()
            places = computer.places_file()
            target = root / 'Mix #1'
            def link(href, title, meta=''):
                return (f'<bookmark href="{href}"><title>{title}</title>'
                        f'<info><metadata>{meta}</metadata></info></bookmark>')
            places.write_text('<xbel>' + ''.join((
                link(target.as_uri(), 'Music &amp; mixes'),
                link(target.as_uri() + '/', 'Same place'),
                link((root / 'Disk').as_uri(), 'Mounted disk'),
                link(landing.as_uri(), 'This PC'),
                link((landing / 'Home').as_uri(), 'Loop'),
                link('file:///downloads', 'Standard', '<isSystemItem>true</isSystemItem>'),
                link('file:///private', 'Private', '<IsHidden>true</IsHidden>'),
                link('file:///app', 'App', '<OnlyInApp>other</OnlyInApp>'),
                link('file:///shared', 'Shared', '<ID>monet-shared-with-windows</ID>'),
                link('file:///drive', 'Device', '<UDI>id</UDI>'),
                link('file:///bad%00path', 'Bad'),
                link('file://remote/path', 'Network'), link('smb://nas/share', 'SMB'),
                link('file:///x/../home', 'Parent'), link('file:///', 'Root'),
            )) + '</xbel>')
            with patch.object(Path, 'stat', side_effect=AssertionError('probed a target')):
                links = list(computer.pins(places, {root / 'Disk'}))
            self.assertEqual(links, [('Music & mixes', target, computer.PIN_ICON)])
            landing.mkdir(parents=True)
            saved = landing / 'Music & mixes'
            saved.write_text('mine')
            computer.refresh(landing, links)
            pin = landing / 'Music & mixes (2)'
            self.assertIn('X-Monet-Group=pinned\n', pin.read_text())
            self.assertIn('URL=' + target.as_uri(), pin.read_text())
            places.write_text('<xbel/>')
            computer.refresh(landing, computer.pins(places, set()))
            self.assertFalse(pin.exists())
            self.assertEqual(saved.read_text(), 'mine')

    def test_places_reader_skips_unsafe_and_incomplete_inputs(self):
        from monet_files import computer
        with tempfile.TemporaryDirectory() as temp:
            places = Path(temp) / 'user-places.xbel'
            for content in ('<xbel>', '<xbel>' + ' ' * 1048576 + '</xbel>'):
                places.write_text(content)
                self.assertEqual(list(computer.pins(places, set())), [])
            places.unlink()
            places.symlink_to(places.parent)
            self.assertEqual(list(computer.pins(places, set())), [])

    def test_personal_home_is_a_single_folder_even_if_an_xdg_directory_points_to_it(self):
        from monet_files import computer
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            glib = Mock()
            glib.get_user_special_dir.return_value = str(home)
            with patch.dict(sys.modules, {'gi.repository': Mock(GLib=glib)}), \
                    patch.object(Path, 'home', return_value=home), \
                    patch.object(computer, 'devices', return_value=[]):
                items = list(computer.entries())
            self.assertEqual([item for item in items if item[1] == home],
                             [(computer.tr("Home"), home, "user-home")])
            landing = computer.refresh(home / "This PC", items)
            link = (landing / computer.tr("Home")).read_text()
            self.assertIn("X-Monet-Group=folders\n", link)
            self.assertIn("URL=" + home.as_uri() + "\n", link)

    def test_mount_icons_distinguish_drives_from_personal_folders(self):
        from monet_files.computer import drive_icon
        for name, icon in (('drive-harddisk-usb-symbolic', 'drive-removable-media-usb'),
                           ('media-optical-dvd', 'drive-optical'), ('media-flash-sd', 'drive-removable-media'),
                           ('folder-remote', 'folder-network'), ('folder-music', 'drive-harddisk'),
                           ('drive-harddisk-solidstate', 'drive-harddisk-solidstate')):
            self.assertEqual(drive_icon([name, 'drive-harddisk']), icon)

    def test_drive_removal_preserves_user_files_and_other_shortcuts(self):
        from monet_files.computer import refresh

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            landing = root / 'This PC'
            landing.mkdir()
            (landing / 'Music').mkdir()
            saved = landing / 'Document'
            saved.write_text('keep my notes')
            link = landing / 'Other'
            link.symlink_to(saved)
            targets = [('Music', root / 'My music', 'folder-music'),
                       ('Extra drive', root / 'Disk #2', 'drive-harddisk')]
            refresh(landing, targets)
            music = landing / 'Music (2)'
            disk = landing / 'Extra drive'
            self.assertIn((root / 'Disk #2').as_uri(), disk.read_text())
            self.assertFalse(os.access(disk, os.X_OK))
            modified = music.stat().st_mtime_ns
            refresh(landing, targets[:1])
            self.assertEqual(modified, music.stat().st_mtime_ns)
            self.assertFalse(disk.exists())
            self.assertTrue((landing / 'Music').is_dir())
            self.assertTrue(link.is_symlink())
            self.assertEqual(saved.read_text(), 'keep my notes')

    def test_drive_and_folder_with_same_label_stay_distinct(self):
        from monet_files.computer import refresh

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            landing = root / 'This PC'
            refresh(landing, [('Photos', root / 'home' / 'Photos', 'folder-pictures'),
                              ('Photos', root / 'mnt' / 'Photos', 'drive-removable-media')])
            self.assertIn((root / 'home' / 'Photos').as_uri(), (landing / 'Photos').read_text())
            self.assertIn((root / 'mnt' / 'Photos').as_uri(), (landing / 'Photos (2)').read_text())
            self.assertIn('X-Monet-Group=folders\n', (landing / 'Photos').read_text())
            self.assertIn('X-Monet-Group=drives\n', (landing / 'Photos (2)').read_text())
