"""Bounded, read-only previews. Decoding happens in a disposable worker."""
import base64
import errno
import json
import os
from pathlib import Path
import signal
import stat
import struct
import subprocess
import sys
from threading import Thread
import time

from .strings import tr
from . import print_preview

TEXT_LIMIT = 256 * 1024
ENTRY_LIMIT = 250
REPLY_LIMIT = 5 * 1024 * 1024
CACHE_LIMIT = 8 * 1024 * 1024
IDLE_MS = 20000
TIMEOUT_MS = 6000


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
    import tarfile
    import zipfile
    entries = []
    if zipfile.is_zipfile(path):
        check_zip_directory(path)
        with zipfile.ZipFile(path) as archive:
            for item in archive.infolist()[:ENTRY_LIMIT]:
                entries.append(dict(name=item.filename, size=item.file_size, folder=item.is_dir()))
            more = len(archive.infolist()) > ENTRY_LIMIT
    else:
        more = False
        with tarfile.open(path, 'r|*') as archive:
            for item in archive:
                if len(entries) == ENTRY_LIMIT:
                    more = True
                    break
                entries.append(dict(name=item.name, size=item.size, folder=item.isdir()))
    return {'kind': 'archive', 'entries': entries, 'truncated': more}


def image_result(image):
    from PySide6.QtCore import QBuffer, QIODevice
    if image.isNull():
        raise PreviewError(tr('No preview is available.'))
    buffer = QBuffer(); buffer.open(QIODevice.WriteOnly)
    image.save(buffer, 'PNG')
    return {'kind': 'image', 'image': base64.b64encode(bytes(buffer.data())).decode()}


def office_text(path):
    import zipfile
    from xml.etree import ElementTree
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


def gui():
    from PySide6.QtGui import QGuiApplication
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    return QGuiApplication.instance() or QGuiApplication([])


def read_bounded(path, limit):
    # A regular file can be replaced by a FIFO or symlink after the initial stat.
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise PreviewError(tr('This item cannot be previewed.'))
        return stream.read(limit + 1)


def plain_text(path):
    raw = read_bounded(path, TEXT_LIMIT)
    if b'\0' in raw:
        raise PreviewError(tr('No preview for this file type. Open it in its application.'))
    return dict(kind='text', text=raw[:TEXT_LIMIT].decode('utf-8', 'replace'), truncated=len(raw) > TEXT_LIMIT)


class Pdf:
    """Let Qt reuse a small PDF in memory without holding the drive open."""
    def __init__(self, path, *, snapshot=False):
        from PySide6.QtPdf import QPdfDocument
        self.app = gui()
        self.document = QPdfDocument(None)
        if snapshot:
            from PySide6.QtCore import QBuffer, QIODevice
            raw = read_bounded(path, CACHE_LIMIT)
            if len(raw) > CACHE_LIMIT:
                raise OSError(errno.ESTALE, 'Document changed during preview')
            self.buffer = QBuffer(self.document)
            self.buffer.setData(raw)
            self.buffer.open(QIODevice.ReadOnly)
            self.document.load(self.buffer)
        else:
            self.document.load(str(path))
        if self.document.status() != QPdfDocument.Status.Ready:
            raise PreviewError(tr('This PDF is locked or cannot be previewed.'))

    def render(self, result, page):
        from PySide6.QtCore import QSize, Qt
        result['pages'] = self.document.pageCount()
        if not 0 <= page < result['pages']:
            raise PreviewError(tr('This page is unavailable.'))
        size = self.document.pagePointSize(page).toSize().scaled(QSize(1100, 800), Qt.KeepAspectRatio)
        result.update(image_result(self.document.render(page, size)))


def data(name, page=0, *, session=None):
    import tarfile
    import zipfile
    from xml.etree import ElementTree
    path = Path(name).resolve(strict=True)
    info = path.stat()
    result = dict(name=path.name, path=str(path), size=info.st_size, modified=info.st_mtime)
    try:
        if stat.S_ISDIR(info.st_mode):
            entries = []
            more = False
            with os.scandir(path) as iterator:
                for item in iterator:
                    if item.name.startswith('.'):
                        continue
                    if len(entries) == ENTRY_LIMIT:
                        more = True
                        break
                    entries.append(dict(name=item.name, folder=item.is_dir(follow_symlinks=False)))
            result.update(kind='archive', directory=True, entries=entries, truncated=more)
        elif not stat.S_ISREG(info.st_mode):
            result.update(kind='message', text=tr('This item cannot be previewed.'))
        elif path.suffix.lower() in print_preview.FORMATS:
            png, pages = print_preview.preview(path, 800, page)
            result.update(kind='image', image=base64.b64encode(png).decode())
            if pages > 1:
                result['pages'] = pages
        elif path.suffix.lower() == '.pdf':
            if session is not None and info.st_size <= CACHE_LIMIT:
                if session.pdf is None:
                    session.pdf = Pdf(path, snapshot=True)
                session.pdf.render(result, page)
            else:
                Pdf(path).render(result, page)
        elif path.suffix.lower() in {'.xlsx', '.xltx', '.pptx', '.ppsx', '.potx'}:
            from . import office_preview
            check_zip_directory(path)
            if path.suffix.lower() not in {'.xlsx', '.xltx'}:
                app = gui()
            result.update(office_preview.read(path, page))
            if result['kind'] == 'message':
                result['text'] = tr('Open this document in its application for a full preview.')
        elif path.suffix.lower() in {'.docx', '.dotx', '.odt', '.odp', '.ods'}:
            result.update(office_text(path))
        elif path.suffix.lower() in {'.7z', '.rar'}:
            result.update(seven_zip_entries(path))
        elif zipfile.is_zipfile(path) or path.name.lower().endswith(('.tar', '.tgz', '.tar.gz', '.tar.bz2', '.tar.xz', '.tar.zst', '.tbz2', '.txz')):
            result.update(archive_entries(path))
        elif path.suffix.lower() in {'.txt', '.md', '.log', '.csv', '.json'}:
            result.update(plain_text(path))
        else:
            from PySide6.QtCore import QSize, Qt
            from PySide6.QtGui import QImageReader
            app = gui()
            reader = QImageReader(str(path)); reader.setAutoTransform(True)
            if reader.canRead():
                size = reader.size()
                if size.width() * size.height() > 100_000_000:
                    raise PreviewError(tr('This image is too large to preview.'))
                reader.setScaledSize(size.scaled(QSize(1100, 800), Qt.KeepAspectRatio))
                result.update(image_result(reader.read()))
            else:
                result.update(plain_text(path))
    except PreviewError as error:
        result.update(kind='message', text=str(error))
    except OSError:
        if session is not None:
            raise
        result.update(kind='message', text=tr('No preview available. Open this file in its application.'))
    except (ValueError, RuntimeError, KeyError, zipfile.BadZipFile, tarfile.TarError,
            ElementTree.ParseError, subprocess.TimeoutExpired):
        result.update(kind='message', text=tr('No preview available. Open this file in its application.'))
    return result


def version(path):
    resolved = path.resolve(strict=True)
    info = resolved.stat()
    return resolved, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def page_count(result):
    return result.get('slides') or result.get('pages') or result.get('sheets') or 1


def encode(result):
    return json.dumps(result, ensure_ascii=True, separators=(',', ':')).encode('ascii') + b'\n'


class Pages:
    """One file per worker. Keep only a few finished replies, never open file handles."""
    def __init__(self, path):
        self.path = Path(path)
        self.version = None
        self.cache = {}
        self.pdf = None

    def read(self, index):
        stamp = version(self.path)
        if stamp != self.version:
            self.cache.clear()
            self.pdf = None
            self.version = stamp
        if index in self.cache:
            self.cache[index] = self.cache.pop(index)
            return self.cache[index]

        result = data(stamp[0], index, session=self)
        if index >= page_count(result):
            # A replacement document may have fewer pages than the original.
            index = 0
            result = data(stamp[0], index, session=self)
        if version(self.path) != stamp:
            raise OSError(errno.ESTALE, 'Document changed during preview')

        result['index'] = index
        reply = encode(result)
        if len(reply) > REPLY_LIMIT:
            return encode(dict(kind='error', text=tr('Preview is too large. Open this file in its application.')))
        if page_count(result) > 1 and result['kind'] in {'sheet', 'image'} and len(reply) <= CACHE_LIMIT:
            while len(self.cache) >= 4 or sum(map(len, self.cache.values())) + len(reply) > CACHE_LIMIT:
                del self.cache[next(iter(self.cache))]
            self.cache[index] = reply
        return reply


def serve(name, requests, replies):
    pages = Pages(name)
    while line := requests.readline(9):
        if not line.endswith(b'\n') or len(line) > 8 or not line[:-1].isdigit():
            return 2
        for attempt in range(2):
            try:
                reply = pages.read(int(line))
                break
            except OSError as error:
                pages = Pages(name)
                if not attempt and error.errno in {errno.ESTALE, errno.EIO, errno.EAGAIN, errno.ENOENT}:
                    time.sleep(.15)
                    continue
                if error.errno in {errno.ENODEV, errno.ESTALE, errno.EIO, errno.ENOTCONN}:
                    reason = tr('The drive is unavailable. Reconnect it and try again.')
                elif error.errno in {errno.ENOENT, errno.ENOTDIR}:
                    reason = tr('Check the file location or reconnect the drive, then try again.')
                else:
                    reason = tr('No preview available. Open this file in its application.')
                reply = encode(dict(kind='error', text=reason))
        replies.write(reply)
        replies.flush()
    return 0


class Reader:
    """One outstanding page. Retire a stalled reader without waiting in the GUI."""
    def __init__(self, executable, path):
        self.notifier = None
        self.output = bytearray()
        self.process = subprocess.Popen(
            [sys.executable, '-I', '-B', str(executable), '--preview-pages', str(path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            # Only the dialog needs the desktop theme and its session plugins.
            env=dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QPA_PLATFORMTHEME=''),
            start_new_session=True, bufsize=0)

    def watch(self, dialog, ready, failed):
        from PySide6.QtCore import QSocketNotifier
        self.ready = ready
        self.failed = failed
        os.set_blocking(self.process.stdout.fileno(), False)
        self.notifier = QSocketNotifier(self.process.stdout.fileno(), QSocketNotifier.Read, dialog)
        self.notifier.activated.connect(self.receive)

    def request(self, index):
        # At most eight bytes in an otherwise empty pipe.
        self.process.stdin.write(f'{index}\n'.encode())

    def receive(self):
        if self.process is None:
            return
        try:
            chunk = self.process.stdout.read(128 * 1024)
        except OSError:
            chunk = b''
        if chunk is None:
            return
        if not chunk:
            self.failed(tr('No preview available. Open this file in its application.'))
            return
        self.output.extend(chunk)
        if len(self.output) > REPLY_LIMIT:
            self.failed(tr('Preview is too large. Open this file in its application.'))
        elif b'\n' in chunk:
            reply, self.output = self.output, bytearray()
            self.ready(reply)

    def close(self):
        if self.process is None:
            return
        if self.notifier is not None:
            self.notifier.setEnabled(False)
            self.notifier.activated.disconnect(self.receive)
            self.notifier.deleteLater()
            self.notifier = self.ready = self.failed = None
        self.output.clear()
        child, self.process = self.process, None
        child.stdin.close()
        child.stdout.close()
        if child.poll() is None:
            # Also stop an archive listing started by this isolated worker.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            Thread(target=child.wait, daemon=True).start()


def show(path, *, parent=None):
    # Start decoding while Qt loads. A large reply waits in the bounded pipe
    # until the dialog attaches its notifier. Never decode in the UI process.
    path = Path(path).absolute()
    prefix = Path(__file__).resolve().parents[2]
    if prefix.name == 'share':
        prefix = prefix.parent
    executable = prefix / 'bin/monet-files'
    if not executable.exists():
        executable = prefix / 'libexec/monet-files'
    first = None
    try:
        try:
            first = Reader(executable, path)
            first.request(0)
        except OSError:
            if first is not None:
                first.close()
            first = None
        return _dialog(path, parent, executable, first)
    finally:
        if first is not None:
            first.close()


def _dialog(path, parent, executable, worker):
    from PySide6.QtCore import QLocale, QRect, QTimer, Qt, QUrl
    from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
    from PySide6.QtWidgets import (QAbstractItemView, QApplication, QDialog, QDialogButtonBox,
                                  QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy,
                                  QStackedWidget, QStyle, QTableWidget, QTableWidgetItem, QToolButton,
                                  QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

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
    picture = text = tree = grid = None
    message = label(tr('Loading preview…'))
    message.setAlignment(Qt.AlignCenter)
    message.setWordWrap(True)
    content.addWidget(message)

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
    idle = QTimer(dialog)
    idle.setSingleShot(True)
    timeout = QTimer(dialog)
    timeout.setSingleShot(True)
    target = 0
    pending = None
    count = 1
    shortcuts = []

    def retire():
        nonlocal worker
        idle.stop()
        timeout.stop()
        if worker is not None:
            worker.close()
            worker = None

    def navigation():
        for widget in (previous, counter, following):
            widget.setVisible(count > 1)
        previous.setEnabled(target > 0)
        following.setEnabled(target + 1 < count)
        # Keep sheet cells and plain text on their native keyboard navigation.
        for shortcut in shortcuts:
            shortcut.setEnabled(count > 1 and content.currentWidget() in (message, picture))

    def load(index, *, initial=False):
        nonlocal pending, target, worker
        if not 0 <= index < count:
            return
        target = index
        navigation()
        if pending is not None:
            return  # Keep the latest destination, skip intermediate paints.
        if not initial and worker is not None and worker.process.poll() is not None:
            retire()
        idle.stop()
        pending = index
        retry.hide()
        status.setText(tr('Loading preview…'))
        timeout.start(TIMEOUT_MS)
        try:
            if initial and worker is None:
                failed(tr('Could not start the preview.'))
                return
            if worker is None:
                worker = Reader(executable, path)
            if worker.notifier is None:
                worker.watch(dialog, finished, failed)
            if not initial:
                worker.request(index)
        except OSError:
            failed(tr('Could not start the preview.'))

    previous.clicked.connect(lambda: load(target - 1))
    following.clicked.connect(lambda: load(target + 1))
    retry.clicked.connect(lambda: load(target))
    for key in ('Space', 'Escape'):
        shortcut = QShortcut(QKeySequence(key), dialog, dialog.reject)
        shortcut.setAutoRepeat(False)
    for key, amount in (('PgUp', -1), ('PgDown', 1), ('Left', -1), ('Right', 1)):
        shortcut = QShortcut(QKeySequence(key), dialog)
        shortcut.activated.connect(lambda delta=amount: load(target + delta))
        shortcuts.append(shortcut)

    def unavailable(reason):
        message.setText(reason)
        content.setCurrentWidget(message)
        status.clear()
        retry.show()

    def failed(reason):
        nonlocal pending
        retire()
        if pending is None:
            return  # Reader exited while idle. Start a new one on the next turn.
        pending = None
        counter.clear()
        unavailable(reason)
        navigation()

    def finished(output):
        nonlocal count, pending, target, grid, picture, tree, text
        timeout.stop()
        try:
            result = json.loads(output)
            if result['kind'] == 'error':
                failed(result['text'])
                return
            total = page_count(result)
            index = result['index']
            if not (isinstance(index, int) and isinstance(total, int) and 0 <= index < total):
                raise ValueError
            count = total
            if target != pending and target < count and target != index:
                pending = None
                load(target)
                return
            target = index
            for key, pattern in (('slides', tr('Slide %1 of %2')), ('pages', tr('Page %1 of %2')),
                                 ('sheets', tr('Sheet %1 of %2'))):
                if result.get(key):
                    counter.setText(pattern.replace('%1', str(index + 1)).replace('%2', str(count)))
                    break
            locale = QLocale()
            info = [tr('Folder') if result.get('directory') else locale.formattedDataSize(result['size'])]
            if result.get('sheet'):
                info.append(result['sheet'])
            if result.get('truncated'):
                info.append(tr('Preview shortened'))
            status.setText('  ·  '.join(info))
            if result['kind'] == 'sheet':
                if grid is None:
                    from .office_preview import COLUMNS, ROWS
                    grid = QTableWidget(ROWS, COLUMNS)
                    grid.setHorizontalHeaderLabels([chr(65 + i) for i in range(COLUMNS)])
                    grid.setEditTriggers(QAbstractItemView.NoEditTriggers)
                    grid.setAlternatingRowColors(True)
                    content.addWidget(grid)
                grid.clearContents()
                for row, column, value in result['cells']:
                    grid.setItem(row, column, QTableWidgetItem(value))
                grid.setCurrentCell(0, 0)
                grid.scrollToTop()
                content.setCurrentWidget(grid)
            elif result['kind'] == 'image':
                if picture is None:
                    picture = Picture()
                    content.addWidget(picture)
                image = QPixmap()
                if not image.loadFromData(base64.b64decode(result['image'])):
                    raise ValueError
                picture.pixmap = image
                picture.update()
                content.setCurrentWidget(picture)
            elif result['kind'] == 'archive':
                if tree is None:
                    tree = QTreeWidget()
                    tree.setHeaderLabels([tr('Name'), tr('Size')])
                    tree.setRootIsDecorated(False)
                    content.addWidget(tree)
                tree.clear()
                # Directories and some archive listings provide names only.
                # Avoid one extra filesystem lookup per child on slow drives.
                icons = (QIcon.fromTheme('text-x-generic'), QIcon.fromTheme('folder'))
                rows = []
                has_sizes = False
                for item in result['entries']:
                    folder = bool(item.get('folder'))
                    length = item.get('size')
                    size = ''
                    if not folder and isinstance(length, int) and 0 <= length < 2**63:
                        size = locale.formattedDataSize(length)
                        has_sizes = True
                    entry = QTreeWidgetItem([item['name'], size])
                    entry.setIcon(0, icons[folder])
                    rows.append(entry)
                tree.addTopLevelItems(rows)
                tree.setColumnHidden(1, not has_sizes)
                if has_sizes:
                    tree.setColumnWidth(0, max(100, content.width() - 150))
                content.setCurrentWidget(tree)
            elif result['kind'] == 'text':
                if text is None:
                    text = QPlainTextEdit()
                    text.setReadOnly(True)
                    content.addWidget(text)
                text.setPlainText(result.get('text', ''))
                content.setCurrentWidget(text)
            else:
                unavailable(result.get('text') or tr('No preview available.'))
        except (ValueError, KeyError, TypeError, OverflowError, AttributeError):
            failed(tr('No preview available.'))
            return
        pending = None
        navigation()
        if count > 1:
            idle.start(IDLE_MS)
        else:
            retire()

    timeout.timeout.connect(lambda: failed(tr('Preview took too long. Open this file in its application.')))
    idle.timeout.connect(retire)
    try:
        load(0, initial=True)
        dialog.exec()
    finally:
        retire()
        if parent is not None:
            dialog.deleteLater()
    return 0
