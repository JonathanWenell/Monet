"""Read-only previews, virtual groups, and durable extraction controls."""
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

    def wait(self, token, state):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            job = self.queue.read(token)
            if job['state'] == state: return job
            time.sleep(.025)
        self.fail((state, job))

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
