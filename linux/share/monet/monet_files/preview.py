"""Bounded, read-only previews. Decoding happens in a disposable worker."""
import base64
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tarfile
import zipfile
from xml.etree import ElementTree

from .computer import tr

TEXT_LIMIT = 256 * 1024
ENTRY_LIMIT = 250


class PreviewError(ValueError):
    """A message intended for the preview window."""


def check_zip_directory(path):
    # Don't let a huge central directory allocate memory before our list cap.
    with path.open('rb') as stream:
        stream.seek(max(0, path.stat().st_size - 65557))
        tail = stream.read(65557)
    index = tail.rfind(b'PK\x05\x06')
    if index < 0 or len(tail) - index < 22:
        raise PreviewError(tr('Archive directory is incomplete.'))
    end = struct.unpack('<4s4H2LH', tail[index:index + 22])
    if end[4] > 20000 or end[5] > 8 * 1024 * 1024:
        raise PreviewError(tr('This archive is too large to preview. Open it in Archives.'))


def archive_entries(path):
    entries = []
    if zipfile.is_zipfile(path):
        check_zip_directory(path)
        with zipfile.ZipFile(path) as archive:
            for item in archive.infolist()[:ENTRY_LIMIT]:
                entries.append(dict(name=item.filename, size=item.file_size, folder=item.is_dir()))
            more = len(archive.infolist()) > ENTRY_LIMIT
    else:
        with tarfile.open(path, 'r|*') as archive:
            for item in archive:
                if len(entries) == ENTRY_LIMIT:
                    break
                entries.append(dict(name=item.name, size=item.size, folder=item.isdir()))
            more = len(entries) == ENTRY_LIMIT
    return {'kind': 'archive', 'entries': entries, 'truncated': more}


def image_result(image):
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice
    if image.isNull():
        raise PreviewError(tr('No preview is available.'))
    buffer = QBuffer(); buffer.open(QIODevice.WriteOnly)
    image.save(buffer, 'PNG')
    return {'kind': 'image', 'image': base64.b64encode(bytes(buffer.data())).decode()}


def office_text(path):
    # Validate the central directory before opening a document ZIP.
    check_zip_directory(path)
    names = {'.dotx': 'word/document.xml', '.docx': 'word/document.xml', '.odt': 'content.xml', '.odp': 'content.xml', '.ods': 'content.xml'}
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo(names[path.suffix.lower()])
        if info.file_size > 2 * 1024 * 1024:
            raise PreviewError(tr('This document is too large to preview. Open it in its application.'))
        tree = ElementTree.fromstring(archive.read(info))
    # Plain text only: document macros, links, images and embedded objects never run.
    text = '\n'.join(part.strip() for part in tree.itertext() if part.strip())
    return dict(kind='text', text=text[:TEXT_LIMIT], truncated=len(text) > TEXT_LIMIT)


def seven_zip_entries(path):
    child = subprocess.Popen(['7z', 'l', '-slt', '--', str(path)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    entries = []; current = None; listing = False; received = 0
    try:
        while True:
            line = child.stdout.readline(8192)
            if not line: break
            received += len(line)
            if received > 1024 * 1024 or len(entries) >= ENTRY_LIMIT: break
            text = line.decode('utf-8', 'replace').rstrip('\r\n')
            if text.startswith('----------'): listing = True
            elif listing and text.startswith('Path = '):
                current = dict(name=text[7:], folder=False); entries.append(current)
            elif current and text.startswith('Size = '):
                try: current['size'] = int(text[7:])
                except ValueError: pass
            elif current and text.startswith('Folder = '): current['folder'] = text.endswith('+')
        if not entries and child.wait(timeout=1) != 0:
            raise PreviewError(tr('This archive is locked or cannot be previewed. Open it in Archives.'))
        return dict(kind='archive', entries=entries, truncated=len(entries) >= ENTRY_LIMIT or received > 1024 * 1024)
    finally:
        if child.poll() is None: child.kill()
        child.wait(timeout=1); child.stdout.close()


def data(name, page=0):
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QGuiApplication, QImageReader
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    app = QGuiApplication.instance() or QGuiApplication([])
    path = Path(name).resolve(strict=True)
    info = path.stat()
    result = dict(name=path.name, path=str(path), size=info.st_size, modified=info.st_mtime)
    try:
        if stat.S_ISDIR(info.st_mode):
            entries = []
            with os.scandir(path) as iterator:
                for item in iterator:
                    if not item.name.startswith('.'):
                        entries.append(dict(name=item.name, folder=item.is_dir(follow_symlinks=False)))
                    if len(entries) >= ENTRY_LIMIT:
                        break
            result.update(kind='archive', entries=entries, truncated=len(entries) == ENTRY_LIMIT)
        elif not stat.S_ISREG(info.st_mode):
            result.update(kind='message', text=tr('This item cannot be previewed.'))
        elif path.suffix.lower() == '.pdf':
            from PySide6.QtPdf import QPdfDocument
            document = QPdfDocument(None)
            if document.load(str(path)) != QPdfDocument.Error.None_:
                raise PreviewError(tr('This PDF is locked or cannot be previewed.'))
            result['pages'] = document.pageCount()
            if not 0 <= page < document.pageCount():
                raise PreviewError(tr('This page is unavailable.'))
            size = document.pagePointSize(page).toSize().scaled(QSize(1100, 800), Qt.KeepAspectRatio)
            result.update(image_result(document.render(page, size)))
        elif path.suffix.lower() in {'.xlsx', '.xltx', '.pptx', '.ppsx', '.potx'}:
            from . import office_preview
            check_zip_directory(path)
            result.update(office_preview.read(path, page))
            if result['kind'] == 'message':
                result['text'] = tr('Open this document in its application for a full preview.')
        elif path.suffix.lower() in {'.docx', '.dotx', '.odt', '.odp', '.ods'}:
            result.update(office_text(path))
        elif path.suffix.lower() in {'.7z', '.rar'}:
            result.update(seven_zip_entries(path))
        elif zipfile.is_zipfile(path) or path.name.lower().endswith(('.tar', '.tgz', '.tar.gz', '.tar.bz2', '.tar.xz', '.tar.zst', '.tbz2', '.txz')):
            result.update(archive_entries(path))
        else:
            reader = QImageReader(str(path)); reader.setAutoTransform(True)
            if reader.canRead():
                size = reader.size()
                if size.width() * size.height() > 100_000_000:
                    raise PreviewError(tr('This image is too large to preview.'))
                reader.setScaledSize(size.scaled(QSize(1100, 800), Qt.KeepAspectRatio))
                result.update(image_result(reader.read()))
            else:
                # Never read a device, FIFO or an entire large file.
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
                with os.fdopen(fd, 'rb') as stream:
                    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                        raise PreviewError(tr('This item cannot be previewed.'))
                    raw = stream.read(TEXT_LIMIT + 1)
                if b'\0' in raw:
                    result.update(kind='message', text=tr('No preview for this file type. Open it in its application.'))
                else:
                    result.update(kind='text', text=raw[:TEXT_LIMIT].decode('utf-8', 'replace'), truncated=len(raw) > TEXT_LIMIT)
    except PreviewError as error:
        result.update(kind='message', text=str(error))
    except (OSError, ValueError, RuntimeError, KeyError, zipfile.BadZipFile, tarfile.TarError,
            ElementTree.ParseError, subprocess.TimeoutExpired):
        result.update(kind='message', text=tr('No preview available. Open this file in its application.'))
    return result


def show(path, *, parent=None):
    from PySide6.QtCore import QLocale, QProcess, QProcessEnvironment, QRect, QTimer, Qt, QUrl
    from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
    from PySide6.QtWidgets import (QAbstractItemView, QApplication, QDialog, QDialogButtonBox,
                                  QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy,
                                  QStackedWidget, QStyle, QTableWidget, QTableWidgetItem, QToolButton,
                                  QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)
    from .office_preview import COLUMNS, ROWS

    class Picture(QWidget):
        pixmap = None

        def paintEvent(self, event):
            if self.pixmap is None:
                return
            # Fit the original pixels directly. A QLabel's scaled pixmap can
            # otherwise set a new minimum size and prevent window shrinking.
            rect = QRect()
            rect.setSize(self.pixmap.size().scaled(self.size(), Qt.KeepAspectRatio))
            rect.moveCenter(self.rect().center())
            with QPainter(self) as painter:
                painter.setRenderHint(QPainter.SmoothPixmapTransform)
                painter.drawPixmap(rect, self.pixmap)

    app = QApplication.instance() or QApplication(sys.argv[:1])
    if parent is None:
        app.setApplicationName('monet-files-preview')
        app.setDesktopFileName('org.kde.dolphin')
    path = Path(path).absolute()
    dialog = QDialog(parent)
    dialog.setWindowTitle(path.name)
    dialog.setWindowIcon(QIcon.fromTheme('document-preview'))
    screen = dialog.screen().availableGeometry()
    dialog.resize(min(900, round(screen.width() * .9)), min(680, round(screen.height() * .9)))
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(12)
    header = QHBoxLayout()
    layout.addLayout(header)

    def label(value):
        item = QLabel()
        item.setTextFormat(Qt.PlainText)
        item.setText(value)
        return item

    title = label(path.name)
    title.setToolTip(path.name)
    title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    title.setMinimumWidth(32)
    font = title.font()
    font.setBold(True)
    font.setPointSizeF(max(11, font.pointSizeF() + 1))
    title.setFont(font)
    header.addWidget(title, 1)

    def arrow(name, icon, fallback, caption):
        button = QToolButton()
        button.setObjectName(name)
        button.setIcon(QIcon.fromTheme(icon, button.style().standardIcon(fallback)))
        button.setAccessibleName(caption)
        button.setToolTip(caption)
        button.setMinimumSize(32, 32)
        header.addWidget(button)
        return button

    previous = arrow('previewPrevious', 'go-previous', QStyle.SP_ArrowBack, tr('Previous'))
    counter = label('')
    counter.setObjectName('previewPosition')
    header.addWidget(counter)
    following = arrow('previewNext', 'go-next', QStyle.SP_ArrowForward, tr('Next'))
    content = QStackedWidget()
    layout.addWidget(content, 1)
    picture = Picture()
    text = QPlainTextEdit()
    text.setReadOnly(True)
    tree = QTreeWidget()
    tree.setHeaderLabels([tr('Name'), tr('Size')])
    tree.setRootIsDecorated(False)
    grid = QTableWidget(ROWS, COLUMNS)
    grid.setHorizontalHeaderLabels([chr(65 + i) for i in range(COLUMNS)])
    grid.setEditTriggers(QAbstractItemView.NoEditTriggers)
    grid.setAlternatingRowColors(True)
    message = label(tr('Loading preview…'))
    message.setAlignment(Qt.AlignCenter)
    message.setWordWrap(True)
    for widget in (message, picture, text, tree, grid):
        content.addWidget(widget)

    footer = QHBoxLayout()
    layout.addLayout(footer)
    status = label('')
    status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    footer.addWidget(status, 1)
    retry = QPushButton(tr('Try again'))
    retry.setAutoDefault(False)
    retry.hide()
    footer.addWidget(retry)
    buttons = QDialogButtonBox(QDialogButtonBox.Close)
    buttons.button(QDialogButtonBox.Close).setText(tr('Close'))
    opening = buttons.addButton(tr('Open in application'), QDialogButtonBox.ActionRole)
    footer.addWidget(buttons)
    buttons.rejected.connect(dialog.reject)

    def open_file():
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            status.setText(tr('Could not open this file.'))

    opening.clicked.connect(open_file)
    # The Settings preview has its own libexec beside monet/, while
    # installed tools live one level above share/ in bin or libexec.
    prefix = Path(__file__).resolve().parents[2]
    if prefix.name == 'share':
        prefix = prefix.parent
    executable = prefix / 'bin/monet-files'
    if not executable.exists():
        executable = prefix / 'libexec/monet-files'
    worker = QProcess(dialog)
    environment = QProcessEnvironment.systemEnvironment()
    environment.insert('QT_QPA_PLATFORM', 'offscreen')
    worker.setProcessEnvironment(environment)
    output = bytearray()
    timeout = QTimer(dialog)
    timeout.setSingleShot(True)
    timeout.setInterval(6000)
    page = 0
    count = 1
    busy = False
    failure = ''

    def navigation():
        for widget in (previous, counter, following):
            widget.setVisible(count > 1)
        previous.setEnabled(not busy and page > 0)
        following.setEnabled(not busy and page + 1 < count)

    def load(index):
        nonlocal busy, failure, page
        if busy or not 0 <= index < count:
            return
        busy, failure, page = True, '', index
        navigation()
        output.clear()
        retry.hide()
        status.setText(tr('Loading preview…'))
        timeout.start()
        worker.start(sys.executable, [str(executable), '--preview-data', str(path), str(page)])

    def step(amount):
        if count > 1:
            load(page + amount)

    previous.clicked.connect(lambda: step(-1))
    following.clicked.connect(lambda: step(1))
    retry.clicked.connect(lambda: load(page))
    for key in ('Space', 'Escape'):
        shortcut = QShortcut(QKeySequence(key), dialog, dialog.reject)
        shortcut.setAutoRepeat(False)
    for key, amount in (('PgUp', -1), ('PgDown', 1), ('Left', -1), ('Right', 1)):
        # Sheet cells and plain text keep native scrolling and navigation.
        shortcut = QShortcut(QKeySequence(key), dialog)
        shortcut.setEnabled(False)
        shortcut.activated.connect(lambda delta=amount: step(delta))
        content.currentChanged.connect(lambda _, sc=shortcut: sc.setEnabled(content.currentWidget() is picture))

    def stop(reason):
        nonlocal failure
        if not failure:
            failure = reason
            worker.kill()

    def read():
        chunk = worker.readAllStandardOutput()
        if failure:
            return
        if len(output) + chunk.size() > 5 * 1024 * 1024:
            stop(tr('Preview is too large. Open this file in its application.'))
        else:
            output.extend(bytes(chunk))

    def unavailable(reason):
        message.setText(reason)
        content.setCurrentWidget(message)
        status.clear()
        retry.show()

    def finished(code, _state):
        nonlocal count, busy, page
        timeout.stop()
        read()
        busy = False
        navigation()
        if failure or code:
            unavailable(failure or tr('No preview available. Open this file in its application.'))
            return
        try:
            result = json.loads(output)
            count = 1
            for key, pattern in (('slides', tr('Slide %1 of %2')), ('pages', tr('Page %1 of %2')),
                                 ('sheets', tr('Sheet %1 of %2'))):
                if result.get(key):
                    count = result[key]
                    page = min(page, count - 1)
                    counter.setText(pattern.replace('%1', str(page + 1)).replace('%2', str(count)))
                    break
            navigation()
            info = [QLocale().formattedDataSize(result['size'])]
            if result.get('sheet'):
                info.append(result['sheet'])
            if result.get('truncated'):
                info.append(tr('Preview shortened'))
            status.setText('  ·  '.join(info))
            if result['kind'] == 'sheet':
                grid.clearContents()
                for row, column, value in result['cells']:
                    grid.setItem(row, column, QTableWidgetItem(value))
                grid.setCurrentCell(0, 0)
                grid.scrollToTop()
                content.setCurrentWidget(grid)
            elif result['kind'] == 'image':
                image = QPixmap()
                if not image.loadFromData(base64.b64decode(result['image'])):
                    raise ValueError
                picture.pixmap = image
                picture.update()
                content.setCurrentWidget(picture)
            elif result['kind'] == 'archive':
                tree.clear()
                for item in result['entries']:
                    size = '' if item.get('folder') else QLocale().formattedDataSize(item['size'])
                    entry = QTreeWidgetItem([item['name'], size])
                    entry.setIcon(0, QIcon.fromTheme('folder' if item.get('folder') else 'text-x-generic'))
                    tree.addTopLevelItem(entry)
                tree.setColumnWidth(0, max(100, content.width() - 150))
                content.setCurrentWidget(tree)
            elif result['kind'] == 'text':
                text.setPlainText(result.get('text', ''))
                content.setCurrentWidget(text)
            else:
                unavailable(result.get('text') or tr('No preview available.'))
        except (ValueError, KeyError, TypeError, OverflowError):
            unavailable(tr('No preview available.'))

    def errored(error):
        nonlocal busy
        if error == QProcess.FailedToStart:
            timeout.stop()
            busy = False
            navigation()
            unavailable(tr('Could not start the preview.'))

    timeout.timeout.connect(lambda: stop(tr('Preview took too long. Open this file in its application.')))
    worker.readyReadStandardOutput.connect(read)
    worker.readyReadStandardError.connect(worker.readAllStandardError)
    worker.finished.connect(finished)
    worker.errorOccurred.connect(errored)
    load(0)
    dialog.exec()
    timeout.stop()
    worker.kill()
    worker.waitForFinished(1000)
    if parent is not None:
        dialog.deleteLater()
    return 0
