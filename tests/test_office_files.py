"""Office files must never fall back to their ZIP parent or recurse into Files."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'linux/share/monet'))
from monet_files import main, preview

try:
    from monet_files import office
    from PySide6.QtWidgets import QApplication
except ImportError:
    office = None


@unittest.skipUnless(office, 'Requires the Files desktop runtime')
class OfficeFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "Slide deck 01.PPTX"
        with ZipFile(self.file, 'w') as archive:
            archive.writestr('ppt/presentation.xml', '<presentation/>')
        entry = (ROOT / 'linux/share/applications' / office.HANDLER).read_text()
        self.handler = Mock()
        self.handler.get_id.return_value = office.HANDLER
        self.handler.get_supported_types.return_value = entry.split('MimeType=')[1].splitlines()[0].split(';')
        self.store = Mock()
        registry = {office.HANDLER: self.handler, 'monet-store.desktop': self.store}
        self.enterContext(patch.object(office.GioUnix.DesktopAppInfo, 'new', side_effect=registry.get))
        self.ark = Mock()
        self.ark.get_id.return_value = 'org.kde.ark.desktop'
        self.apps = self.enterContext(patch.object(office.Gio.AppInfo, 'get_recommended_for_type',
                                                   return_value=[self.handler, self.ark]))

    def test_spreadsheet_preview_handles_sparse_cells_without_running_formulas(self):
        path = self.file.with_suffix('.xlsx')
        with ZipFile(path, 'w') as archive:
            archive.writestr('xl/workbook.xml', '<workbook><sheets><sheet name="Totals"/></sheets></workbook>')
            archive.writestr('xl/sharedStrings.xml', '<sst><si><t>North</t></si></sst>')
            archive.writestr('xl/worksheets/sheet1.xml', '<sheetData><row><c r="B2" t="s"><v>0</v></c>'
                             '<c r="D2"><f>SUM(A1:A5)</f><v>45</v></c><c r="C3" t="inlineStr"><is><t>West</t></is></c>'
                             '<c r="E3"><f>1+1</f></c><c r="XFD1048576"><v>5</v></c></row></sheetData>')
        result = preview.data(path)
        self.assertEqual((result['kind'], result['sheet']), ('sheet', 'Totals'))
        self.assertEqual(result['cells'], [(1, 1, 'North'), (1, 3, '45'), (2, 2, 'West'), (2, 4, '=1+1')])
        self.assertTrue(result['truncated'])

    def test_sheet_navigation_skips_hidden_sheets_and_follows_workbook_order(self):
        path = self.file.with_suffix('.xlsx')
        with ZipFile(path, 'w') as archive:
            archive.writestr('xl/workbook.xml',
                '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Private" state="veryHidden" r:id="one"/>'
                '<sheet name="Summary" r:id="three"/><sheet name="Details" r:id="two"/>'
                '<sheet name="Hidden" state="hidden" r:id="four"/></sheets></workbook>')
            archive.writestr('xl/_rels/workbook.xml.rels',
                '<Relationships><Relationship Id="three" Target="/xl/worksheets/sheet3.xml"/>'
                '<Relationship Id="two" Target="worksheets/sheet2.xml"/></Relationships>')
            for n in (1, 2, 3):
                archive.writestr(f'xl/worksheets/sheet{n}.xml', f'<sheetData><c r="A1"><v>{n}</v></c></sheetData>')
        for i, name, value in ((0, 'Summary', '3'), (1, 'Details', '2')):
            result = preview.data(path, i)
            self.assertEqual((result['sheets'], result['sheet'], result['cells']), (2, name, [(0, 0, value)]))
        for page in (-1, 2):
            self.assertEqual(preview.data(path, page)['kind'], 'message')

    def test_slide_navigation_uses_presentation_order_and_renders_in_memory(self):
        from PySide6.QtGui import QImage
        from base64 import b64decode
        with ZipFile(self.file, 'w') as archive:
            archive.writestr('ppt/presentation.xml',
                '<presentation xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sldIdLst><sldId r:id="cover"/><sldId r:id="chart"/></sldIdLst></presentation>')
            archive.writestr('ppt/_rels/presentation.xml.rels',
                '<Relationships><Relationship Id="cover" Target="slides/slide2.xml"/>'
                '<Relationship Id="chart" Target="slides/slide1.xml"/></Relationships>')
            archive.writestr('ppt/slides/slide1.xml',
                '<sld><spTree><sp><spPr/><txBody><p><r><t>Second slide</t></r></p></txBody></sp></spTree></sld>')
            archive.writestr('ppt/slides/slide2.xml',
                '<sld><bg><bgPr><solidFill><srgbClr val="216151"/></solidFill></bgPr></bg>'
                '<spTree><sp><spPr/><txBody><p><r><t>First slide</t></r></p></txBody></sp></spTree></sld>')
        before = self.file.read_bytes()
        result = preview.data(self.file)
        self.assertEqual((result['kind'], result['slides']), ('image', 2))
        image = QImage.fromData(b64decode(result['image']))
        self.assertEqual(image.pixelColor(0, 0).name(), '#216151')
        second = preview.data(self.file, 1)
        self.assertEqual(second['slides'], 2)
        self.assertEqual(QImage.fromData(b64decode(second['image'])).pixelColor(0, 0).name(), '#ffffff')
        self.assertEqual(preview.data(self.file, 2)['kind'], 'message')
        for invalid in ('-1', '12345678', '1e2', 'one'):
            self.assertEqual(main(['--preview-data', str(self.file), invalid]), 2)
        self.assertEqual(self.file.read_bytes(), before)

    def test_broken_office_file_does_not_expose_zip_internals(self):
        self.assertEqual(preview.data(self.file)['kind'], 'message')

    def test_existing_viewer_receives_the_original_file(self):
        viewer = Mock()
        viewer.get_id.return_value = 'preferred-viewer.desktop'
        self.apps.return_value.append(viewer)
        before = self.file.read_bytes()
        self.assertEqual(main(['office', str(self.file)]), 0)
        self.apps.assert_called_once_with('application/vnd.openxmlformats-officedocument.presentationml.presentation')
        viewer.launch.assert_called_once()
        documents, context = viewer.launch.call_args.args
        self.assertEqual([document.get_path() for document in documents], [str(self.file)])
        self.assertIsNone(context)
        self.assertEqual(self.file.read_bytes(), before)
        self.ark.launch.assert_not_called()
        self.handler.launch.assert_not_called()
        self.store.launch_uris.assert_not_called()

    def test_missing_app_offers_the_matching_editor_and_cancel_does_nothing(self):
        for suffix, editor in (('.pptx', 'Impress'), ('.docx', 'Writer'), ('.xlsx', 'Calc')):
            document = self.file.with_suffix(suffix)
            document.touch()
            with self.subTest(suffix=suffix), patch('PySide6.QtWidgets.QMessageBox') as box:
                self.assertEqual(office.open_office(document), 0)
                self.assertIn(editor, box.return_value.setText.call_args.args[0])
                self.store.launch_uris.assert_not_called()
                self.handler.launch.assert_not_called()
                self.ark.launch.assert_not_called()

    def test_store_receives_only_the_app_id(self):
        with patch('PySide6.QtWidgets.QMessageBox') as box:
            box.return_value.clickedButton.return_value = box.return_value.addButton.return_value
            self.assertEqual(office.open_office(self.file), 0)
        self.store.launch_uris.assert_called_once_with(['appstream://org.libreoffice.LibreOffice'], None)

    def test_missing_store_reports_a_launch_failure(self):
        with patch('PySide6.QtWidgets.QMessageBox') as box, patch.object(
                office.GioUnix.DesktopAppInfo, 'new', side_effect=TypeError('constructor returned NULL')):
            box.return_value.clickedButton.return_value = box.return_value.addButton.return_value
            self.assertEqual(office.offer_office('application/vnd.ms-powerpoint'), 1)
            box.warning.assert_called_once()

    def test_zip_and_missing_files_are_out_of_scope(self):
        archive = self.file.rename(self.file.with_suffix('.zip'))
        for path in (self.file, archive):
            self.assertEqual(office.open_office(path), 2)
        self.apps.assert_not_called()
        self.store.launch_uris.assert_not_called()
