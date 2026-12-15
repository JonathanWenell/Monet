"""Small, read-only Office previews for the disposable Files worker.

Never execute a spreadsheet formula, follow an external relationship or
unpack anything to disk. Limit expanded input independently of ZIP size.
"""
import posixpath
import re
from xml.etree import ElementTree
from zipfile import ZipFile

REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
ROWS = 40
COLUMNS = 12


class Package:
    def __init__(self, archive):
        self.archive = archive
        self.remaining = 12 * 1024 * 1024

    def read(self, name, limit):
        info = self.archive.getinfo(name)
        if info.flag_bits & 1 or info.file_size > min(limit, self.remaining):
            raise ValueError('Open this document in its application to see its contents.')
        self.remaining -= info.file_size
        return self.archive.read(info)

    def xml(self, name):
        raw = self.read(name, 3 * 1024 * 1024)
        if b'<!DOCTYPE' in raw.upper():
            raise ValueError('No preview is available.')
        return ElementTree.fromstring(raw)

    def links(self, part):
        base, file = posixpath.split(part)
        rels = posixpath.join(base, '_rels', file + '.rels')
        if rels not in self.archive.NameToInfo:
            return {}
        links = {}
        for rel in self.xml(rels):
            target = rel.get('Target', '')
            if rel.get('TargetMode', 'Internal') != 'Internal' or ':' in target:
                continue
            name = posixpath.normpath(posixpath.join(base, target)).lstrip('/')
            if name in self.archive.NameToInfo:
                links[rel.get('Id')] = name
        return links


def text_runs(element):
    return ''.join(t.text or '' for t in element.iterfind('.//{*}t'))[:512]


def worksheet(package, sheet, index):
    # Resolve by relationship, never by ordinal when hidden sheets precede
    # a visible sheet. Simple single-sheet exporters sometimes omit the ID.
    relation = sheet.get(REL + 'id')
    if relation:
        path = package.links('xl/workbook.xml')[relation]
    else:
        path = f'xl/worksheets/sheet{index + 1}.xml'
    strings = []
    if 'xl/sharedStrings.xml' in package.archive.NameToInfo:
        strings = [text_runs(si) for si in package.xml('xl/sharedStrings.xml').iterfind('.//{*}si')]
    values = []
    truncated = False
    for cell in package.xml(path).iterfind('.//{*}c'):
        ref = re.fullmatch(r'([A-Z]{1,3})([1-9][0-9]{0,6})', cell.get('r', ''))
        if not ref:
            continue
        row, col = int(ref[2]) - 1, ord(ref[1][0]) - ord('A')
        if row >= ROWS or len(ref[1]) != 1 or col >= COLUMNS:
            truncated = True
            continue
        kind = cell.get('t')
        value = cell.findtext('{*}v', '')[:512]
        if kind == 'inlineStr':
            value = text_runs(cell)
        elif kind == 's':
            value = strings[int(value)] if value.isascii() and value.isdigit() and int(value) < len(strings) else ''
        elif kind == 'b':
            value = 'TRUE' if value == '1' else 'FALSE'
        elif not value and cell.find('{*}f') is not None:
            value = '=' + cell.findtext('{*}f', '')[:511]
        if value:
            values.append((row, col, value))
        if len(values) >= ROWS * COLUMNS:
            truncated = True
            break
    return dict(kind='sheet', sheet=sheet.get('name', '')[:64], cells=values, truncated=truncated)


def slide_image(package, deck, item):
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QPainter
    from .preview import image_result

    # Follow the presentation order. Slide numbers can survive reordering.
    path = package.links('ppt/presentation.xml')[item.get(REL + 'id')]
    slide = package.xml(path)
    links = package.links(path)
    size = deck.find('{*}sldSz')
    width, height = (int(size.get('cx')), int(size.get('cy'))) if size is not None else (9144000, 6858000)
    if not (0 < width <= 60000000 and 0 < height <= 60000000):
        raise ValueError('No preview is available.')
    scale = min(1120 / width, 760 / height)
    image = QImage(max(1, round(width * scale)), max(1, round(height * scale)), QImage.Format_RGB32)
    bg = slide.find('.//{*}bg/{*}bgPr/{*}solidFill/{*}srgbClr')
    image.fill(QColor('#' + bg.get('val', 'ffffff')) if bg is not None else Qt.white)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painted = False
    try:
        # Basic DrawingML geometry and text. Unsupported effects and objects
        # are left to Impress. Most title placeholders inherit their layout.
        for shape in slide.findall('.//{*}spTree/*')[:128]:
            props = shape.find('{*}spPr')
            if props is None:
                continue
            start = props.find('{*}xfrm/{*}off')
            extent = props.find('{*}xfrm/{*}ext')
            ph = shape.find('.//{*}ph')
            role = ph.get('type') if ph is not None else ''
            title = role in ('ctrTitle', 'title')
            if start is not None and extent is not None:
                coords = [int(el.get(key, '0')) * scale for el, key in
                          ((start, 'x'), (start, 'y'), (extent, 'cx'), (extent, 'cy'))]
                if max(map(abs, coords)) > 8192:
                    continue
                rect = QRectF(*coords)
            else:
                y, h = {'ctrTitle': (.19, .36), 'title': (.04, .18), 'subTitle': (.56, .28)}.get(role, (.25, .65))
                rect = QRectF(image.width() * .06, image.height() * y, image.width() * .88, image.height() * h)
            fill = props.find('{*}solidFill/{*}srgbClr')
            if fill is not None:
                painter.fillRect(rect, QColor('#' + fill.get('val', 'ffffff')))
            blip = shape.find('.//{*}blip')
            media = links.get(blip.get(REL + 'embed'), '') if blip is not None else ''
            if media.startswith('ppt/media/') and media.lower().endswith(('.jpg', '.jpeg', '.png')):
                buf = QBuffer()
                buf.setData(QByteArray(package.read(media, 6 * 1024 * 1024)))
                buf.open(QIODevice.ReadOnly)
                reader = QImageReader(buf, b'png' if media.lower().endswith('.png') else b'jpeg')
                reader.setAutoDetectImageFormat(False)
                source = reader.size()
                if source.isValid() and source.width() * source.height() <= 16000000:
                    reader.setScaledSize(source.scaled(1120, 760, Qt.KeepAspectRatio))
                    picture = reader.read()
                    if not picture.isNull():
                        painter.drawImage(rect, picture)
                        painted = True
            text = '\n'.join(text_runs(p) for p in shape.iterfind('.//{*}p'))[:4096].strip()
            if not text:
                continue
            run = shape.find('.//{*}rPr')
            attrs = run.attrib if run is not None else {}
            font = QFont('Carlito')
            points = float(attrs.get('sz', 4200 if title else 2100)) / 100
            font.setPixelSize(round(max(9, min(points * 12700 * scale, 125))))
            font.setBold(attrs.get('b') == '1')
            painter.setFont(font)
            ink = shape.find('.//{*}rPr/{*}solidFill/{*}srgbClr')
            painter.setPen(QColor('#' + ink.get('val', '222222')) if ink is not None else Qt.black)
            center = role in ('ctrTitle', 'subTitle')
            flags = Qt.AlignCenter if center else Qt.AlignLeft | Qt.AlignVCenter if title else Qt.AlignLeft | Qt.AlignTop
            painter.drawText(rect.adjusted(4, 2, -4, -2), flags | Qt.TextWordWrap, text)
            painted = True
    finally:
        painter.end()
    if not painted:
        raise ValueError('Slide contents are unavailable.')
    return image_result(image)


def read(path, page=0):
    """Render one page in the disposable worker. Keep navigation available
    when a single slide or sheet contains unsupported content."""
    result = {}
    with ZipFile(path) as archive:
        package = Package(archive)
        try:
            if path.suffix.lower() in ('.xlsx', '.xltx'):
                book = package.xml('xl/workbook.xml')
                sheets = [(i, s) for i, s in enumerate(book.iterfind('.//{*}sheet'))
                          if s.get('state', 'visible') == 'visible']
                result['sheets'] = len(sheets)
                if not 0 <= page < len(sheets):
                    raise ValueError
                index, sheet = sheets[page]
                result.update(worksheet(package, sheet, index))
            else:
                deck = package.xml('ppt/presentation.xml')
                slides = deck.findall('.//{*}sldIdLst/{*}sldId')
                result['slides'] = len(slides)
                if not 0 <= page < len(slides):
                    raise ValueError
                result.update(slide_image(package, deck, slides[page]))
        except (ValueError, KeyError, TypeError, RuntimeError, OverflowError, ElementTree.ParseError):
            result['kind'] = 'message'
    return result
