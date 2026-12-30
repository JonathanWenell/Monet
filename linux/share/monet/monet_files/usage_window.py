"""Monet Disk Usage, an on-demand Files window."""
from collections import deque
from dataclasses import replace
from datetime import datetime
import errno
import os
from pathlib import Path
import socket
import subprocess
import sys
from threading import Event, Thread
import time
from typing import NamedTuple
from weakref import WeakSet

from PySide6.QtCore import (QEvent, QFile, QLocale, QModelIndex, QRect, QRectF,
                            QSignalBlocker, QSocketNotifier, QStandardPaths, Qt, QTimer, QUrl)
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QBoxLayout, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox, QProgressBar, QScrollArea, QSizePolicy,
                               QStyle, QStyledItemDelegate, QStylePainter, QTabBar, QTableView, QVBoxLayout, QWidget)

from .controls import FileButton, FileRows, FileTable, FileWindow
from .strings import tr
from . import drives, usage_cleanup
from .usage import Report, ScanIndex, scan, can_trash, capacity_path
from .usage_changes import Change, ScanHistory, ENTRIES, GROWTH_BYTES, GROWTH_PERCENT, PER_DIRECTION

CHANGES = 3


class Page(NamedTuple):
    query: str = ''
    selected: Path | None = None
    scroll: int = 0
    anchor: Path | None = None
    top: int = 0


class View(NamedTuple):
    folder: Path
    report: Report | None = None
    mode: int = 0
    pages: tuple = (Page(), Page(), Page(), Page())


def location(key):
    return Path(QStandardPaths.writableLocation(key))


def capacity_amount(value):
    precision = int(value >= 10**9)
    return QLocale().formattedDataSize(value, precision, QLocale.DataSizeSIFormat)


def amount(value):
    return QLocale().formattedDataSize(value, 1, QLocale.DataSizeSIFormat)


def signed_amount(value):
    return ('+' if value > 0 else '−' if value < 0 else '') + amount(abs(value))


def scan_time(value):
    return datetime.fromtimestamp(value).strftime('%Y-%m-%d %H:%M:%S')


def available(item):
    return item is not None and (not isinstance(item, Change) or item.after is not None)


def review_details(item, review):
    if review.shared:
        estimate = tr('Unknown because this file shares blocks.')
    elif review.estimate is None:
        estimate = tr('Unknown because exclusive blocks could not be verified.')
    else:
        estimate = tr('Up to %1 after removal from Trash').replace('%1', amount(review.estimate))
    return '\n'.join((str(item.path), tr('Owner') + '  ·  ' + review.owner,
                      tr('File size') + '  ·  ' + amount(review.apparent),
                      tr('On disk') + '  ·  ' + amount(item.size),
                      tr('Estimated space you could free') + '  ·  ' + estimate, '',
                      tr('Trash keeps the file. Saved versions can still retain blocks.')))


def growth_details(comparison, alert):
    title = tr('Monet Backup folder grew') if alert.folder else tr('Search index grew')
    threshold = tr('Flagged because growth reached both %1 and %2% of the earlier size.').replace(
        '%1', capacity_amount(GROWTH_BYTES)).replace('%2', str(GROWTH_PERCENT))
    line = (scan_time(comparison.previous) + '  ·  ' + amount(alert.before) + '\n' +
            scan_time(comparison.finished) + '  ·  ' + amount(alert.after))
    return title + '  ·  ' + signed_amount(alert.delta), str(alert.path) + '\n' + line + '\n' + threshold


def space_sections(report, live, sampled):
    """Explain a particular reading without asking the filesystem to do more work."""
    sections = []
    if live:
        reserved = max(0, live.f_bfree - live.f_bavail) * live.f_frsize
        free = capacity_amount(live.f_bavail * live.f_frsize)
        total = capacity_amount(live.f_blocks * live.f_frsize)
        line = tr('%1 free of %2').replace('%1', free).replace('%2', total)
        if reserved:
            line += '  ·  ' + tr('%1 reserved by the filesystem').replace('%1', capacity_amount(reserved))
        sections.append((tr('Live drive space') + '  ·  ' + scan_time(sampled), line))
    else:
        sections.append((tr('Live drive space'), tr('Unavailable')))

    reading = report.reading
    title = tr('Last scan')
    if reading:
        title += '  ·  ' + scan_time(reading.finished)
    measured = tr('%1 in measured files and folders').replace('%1', amount(report.size))
    sections.append((title, str(report.folder) + '\n' + measured))
    if report.skipped:
        issues = [str(path) + '  ·  ' + (os.strerror(code) if code else tr('Could not read this item'))
                  for path, code in report.unreadable]
        if report.skipped > len(issues):
            issues.append(tr('Some additional locations could not be read.'))
        sections.append((tr('Unreadable') + '  ·  ' + str(report.skipped), '\n'.join(issues)))

    whole_drive = bool(reading and reading.scope and report.folder == reading.root == reading.scope.mount.path
                       and capacity_path(reading.root) == reading.root)
    if whole_drive and reading.drive:
        stats = reading.drive
        used = (stats.f_blocks - stats.f_bfree) * stats.f_frsize
        difference = used - report.size
        body = tr('Used space at last scan') + '  ·  ' + capacity_amount(used) + '\n'
        if difference >= 0:
            body += tr('%1 could not be assigned to measured items.').replace('%1', amount(difference))
        else:
            body += tr('Measured sizes exceed used space by %1. Shared blocks can be counted more than once.').replace(
                '%1', amount(-difference))
        sections.append((tr('Drive comparison'), body))
    elif not reading or not reading.scope or whole_drive:
        sections.append((tr('Drive comparison'), tr('A matching drive reading was unavailable at scan time.')))
    else:
        sections.append((tr('Folder scope'), tr('This folder covers part of the drive. Other folders and mounted drives are outside this total.')))
    sections.append((tr('What the numbers include'),
                     tr('Folder sizes count allocated blocks. Hard links count once per scan. Files with shared blocks can overlap. '
                        'System data, filesystem metadata and protected folders can account for other used space.')))
    versions = reading.versions if reading else report.versions
    saved = tr('Saved versions can retain blocks after a file changes or is deleted. Check Settings → Backups.')
    if versions:
        saved = tr('Saved versions excluded from this scan') + '  ·  ' + str(versions) + '\n' + saved
    sections.append((tr('Saved versions'), saved))
    sections.append((tr('Before cleanup'), tr('Unassigned space and size changes do not tell you how much space you can safely free.')))
    return sections


def label(text):
    result = QLabel(text)
    result.setTextFormat(Qt.PlainText)
    return result


class Location(QLineEdit):
    """Show both ends of a deep path. Focus or select it to copy the full text."""
    def paintEvent(self, event):
        area = self.contentsRect().adjusted(2, 0, -2, 0)
        if self.hasFocus() or self.hasSelectedText() or self.fontMetrics().horizontalAdvance(self.text()) <= area.width():
            return super().paintEvent(event)
        painter = QStylePainter(self)
        painter.drawItemText(area, Qt.AlignVCenter | Qt.TextSingleLine, self.palette(), True,
                             self.fontMetrics().elidedText(self.text(), Qt.ElideMiddle, area.width()))


class Worker(Thread):
    """A mount may hold a system call past window destruction. Keep Qt and
    the window out of the reader threads, even when signalling completion."""
    def __init__(self, owner):
        super().__init__(daemon=True)
        self.sender = owner.sender
        self.finished = False

    def notify(self):
        try:
            self.sender.send(b'1')
        except OSError:
            pass  # The window closed or a wakeup is already buffered.

    def run(self):
        try:
            self.read()
        finally:
            # Even a retired worker can free a slot for a queued refresh.
            self.finished = True
            self.notify()


class Capacity(Worker):
    def __init__(self, path, owner):
        super().__init__(owner)
        self.path = path
        self.drive = None
        self.scope = owner.report.reading.scope if owner.report and owner.report.reading else None
        self.changed = False

    def read(self):
        try:
            self.drive = os.statvfs(capacity_path(self.path))
        except OSError:
            self.drive = None
        if self.scope:
            try:
                mount = ScanIndex.mount_at(self.path)
                self.changed = mount != self.scope.mount or ScanIndex.mount_generation(mount) != self.scope.generation
            except OSError:
                self.drive = None


class Listing(Worker):
    """Rebuild unusually wide listings off the GUI thread, entirely from memory."""
    def __init__(self, path, owner):
        super().__init__(owner)
        self.path = path
        self.index = owner.index
        self.report = None

    def read(self):
        self.report = self.index.lookup(self.path)


class Scan(Worker):
    timeout = 30

    def __init__(self, path, owner):
        super().__init__(owner)
        self.args = (path, owner.downloads, owner.cache, owner.trash)
        self.index = ScanIndex()
        self.baselines = owner.scans.baselines()
        self.sample = None
        self.stop = Event()
        self.active = time.monotonic()
        self.drive = None
        self.results = deque(maxlen=1)
        self.error = None

    def cancelled(self):
        self.active = time.monotonic()
        return self.stop.is_set()

    def progress(self, report):
        self.results.append(report)
        self.notify()

    def read(self):
        report = None
        try:
            os.nice(10)
            path = capacity_path(self.args[0])
            try:
                self.drive = os.statvfs(path)
                self.notify()
            except OSError:
                pass  # A missing capacity estimate shouldn't prevent a scan.
            for attempt in range(2):
                if self.cancelled():
                    return
                try:
                    result = scan(*self.args, cancelled=self.cancelled, progress=self.progress, index=self.index)
                    if result is not None and not self.cancelled():
                        finished = result.reading.finished if result.reading else time.time()
                        self.sample, comparison = ScanHistory.prepare(result, self.index.scope, self.baselines, finished)
                        report = replace(result, comparison=comparison)
                        if self.index.root == report.folder:
                            self.index.live = {report.folder: report}
                    break
                except OSError as error:
                    if (attempt or error.errno not in (errno.EINTR, errno.EAGAIN, errno.ETIMEDOUT, errno.EIO)
                            or self.stop.wait(.25)):
                        self.error = error.errno
                        break
        except (OSError, RuntimeError):
            pass
        finally:
            self.results.append(report)


class TrashCheck(Worker):
    def __init__(self, item, owner):
        super().__init__(owner)
        self.args = (item, owner.home, owner.trash, owner.protected)
        self.allowed = False
        self.review = None
        self.started = time.monotonic()

    def read(self):
        self.allowed = can_trash(*self.args)
        if self.allowed and self.args[0].reason:
            self.review = usage_cleanup.review(self.args[0])
            self.allowed = self.review is not None


class Rows(FileRows):
    def __init__(self, owner):
        super().__init__(owner)
        self.rows = []
        self.total = 0

    def change(self, entries, total, root):
        self.beginResetModel()
        self.rows, self.total, self.root = entries, total, root
        self.endResetModel()

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 1

    def path_at(self, index):
        return str(self.rows[index.row()].path)

    def flags(self, index):
        flags = super().flags(index)
        if index.isValid() and not available(self.rows[index.row()]):
            return flags & ~Qt.ItemIsDragEnabled
        return flags

    def mimeData(self, indexes):
        if indexes and indexes[0].isValid() and not available(self.rows[indexes[0].row()]):
            return None
        return super().mimeData(indexes)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        item = self.rows[index.row()]
        if role == Qt.DisplayRole:
            return item.path.name
        if role == Qt.ToolTipRole:
            if isinstance(item, Change):
                return str(item.path) + '\n' + self.detail(item) + '  ·  ' + signed_amount(item.delta)
            return str(item.path)
        if role == Qt.AccessibleTextRole:
            size = signed_amount(item.delta) if isinstance(item, Change) else amount(item.size)
            return item.path.name + ', ' + size + ', ' + self.detail(item)

    def detail(self, item, metrics=None, width=0):
        if isinstance(item, Change):
            before = tr('New') if item.before is None else amount(item.before)
            after = tr('Removed') if item.after is None else amount(item.after)
            return before + '  →  ' + after
        if item.partial:
            return tr('Partial size')
        if item.reason:
            reasons = {'old': tr('Download unchanged for 90 days'), 'installer': tr('Large installer or archive'),
                       'temporary': tr('Temporary file unchanged for 90 days'),
                       'leftover': tr('Possible leftover unchanged for 90 days'),
                       'large': tr('Large download'), 'cache': tr('Old cached file')}
            reason = reasons[item.reason]
            full = reason + '  ·  ' + str(item.path.parent)
            if metrics is None:
                return full  # Screen readers always get the complete location.
            if item.path.parent == self.root:
                return reason
            if metrics.horizontalAdvance(full) <= width:
                return full
            short = reason + '  ·  …/' + item.path.parent.name
            return short if metrics.horizontalAdvance(short) <= width else reason
        if item.path.parent != self.root:
            return str(item.path.parent)
        if self.root == self.parent().home:
            names = {'.var': tr('App data and settings'), '.local': tr('Local apps, games and data'),
                     '.cache': tr('App caches'), '.config': tr('App preferences')}
            if item.path.name in names:
                return names[item.path.name]
        return tr('Folder') if item.folder else tr('File')


class SizeRow(QStyledItemDelegate):
    def __init__(self, parent):
        super().__init__(parent)
        self.folder = QIcon.fromTheme('folder', parent.style().standardIcon(QStyle.SP_DirIcon))
        self.file = QIcon.fromTheme('text-x-generic', parent.style().standardIcon(QStyle.SP_FileIcon))

    def paint(self, painter, option, index):
        model = index.model()
        item = model.rows[index.row()]
        rect = option.rect.adjusted(4, 2, -4, -2)
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        selected = option.state & QStyle.State_Selected
        tint = QColor(self.parent().property("accent"))
        text = option.palette.text().color()
        painter.setPen(Qt.NoPen)
        if selected or option.state & QStyle.State_MouseOver:
            shade = QColor(tint)
            shade.setAlpha(44 if selected else 18)
            painter.setBrush(shade)
            painter.drawRoundedRect(rect, 10, 10)
        icon = self.folder if item.folder else self.file
        icon.paint(painter, QRect(rect.left() + 12, rect.center().y() - 13, 26, 26))
        left = rect.left() + 50
        change = isinstance(item, Change)
        size = signed_amount(item.delta) if change else amount(item.size)
        font = QFont(option.font)
        font.setWeight(QFont.DemiBold)
        metrics = QFontMetrics(font)
        painter.setFont(font)
        painter.setPen(text)
        right = rect.right() - 26
        bar = min(210, rect.width() // 4) if rect.width() >= 540 else 0
        sizeWidth = max(metrics.horizontalAdvance(size), metrics.horizontalAdvance('999.9 MB')) + 16
        end = right - sizeWidth - bar - 12
        h = rect.height() // 2
        painter.drawText(QRect(left, rect.top() + 2, end-left, h), Qt.AlignLeft | Qt.AlignVCenter,
                         metrics.elidedText(item.path.name, Qt.ElideMiddle, end-left))
        if change and item.delta > 0:
            tint = QColor('#ffc183' if option.palette.base().color().lightness() < 128 else '#a14b10')
        painter.setPen(tint if change else text)
        painter.drawText(QRect(right-sizeWidth, rect.top(), sizeWidth, rect.height()), Qt.AlignRight | Qt.AlignVCenter, size)
        painter.setPen(text)
        if item.folder and available(item):
            painter.drawText(QRect(right + 7, rect.top(), 16, rect.height()), Qt.AlignCenter, '›')
        font.setWeight(QFont.Normal)
        if font.pointSizeF() > 0:
            font.setPointSizeF(max(9, font.pointSizeF() - 1))
        painter.setFont(font)
        painter.setOpacity(.78)
        metrics = QFontMetrics(font)
        detail = model.detail(item, metrics, end-left)
        painter.drawText(QRect(left, rect.top()+h-2, end-left, h), Qt.AlignLeft | Qt.AlignVCenter,
                         metrics.elidedText(detail, Qt.ElideRight if not change and item.reason else Qt.ElideMiddle, end-left))
        if bar and change:
            center = end + bar // 2
            length = max(2, (bar // 2 - 12) * abs(item.delta) / max(1, model.total))
            painter.setPen(Qt.NoPen)
            painter.setBrush(text)
            painter.setOpacity(.18)
            painter.drawRect(QRectF(center, rect.center().y() - 9, 1, 18))
            painter.setBrush(tint)
            painter.setOpacity(1)
            left = center + 2 if item.delta > 0 else center - length - 1
            painter.drawRoundedRect(QRectF(left, rect.center().y() - 4, length, 8), 3, 3)
        elif bar:
            share = item.size / max(1, model.total)
            track = QRectF(end+8, rect.center().y()-3, bar-56, 6)
            painter.setPen(Qt.NoPen)
            painter.setOpacity(.14)
            painter.setBrush(tint)
            painter.drawRoundedRect(track, 3, 3)
            painter.setOpacity(1)
            track.setWidth(share * track.width())
            painter.drawRoundedRect(track, 3, 3)
            painter.setPen(text)
            percentage = '<1%' if 0 < share < .01 else f'{share:.0%}'
            painter.drawText(QRect(end + bar-45, rect.top(), 54, rect.height()), Qt.AlignVCenter | Qt.AlignRight, percentage)
        painter.restore()


class Usage(FileWindow):
    def __init__(self, root):
        super().__init__()
        self.setWindowTitle(tr('Disk Usage'))
        self.setWindowIcon(QIcon.fromTheme('filelight'))
        self.resize(900, 690)
        self.home = Path.home()
        self.trash = location(QStandardPaths.GenericDataLocation) / 'Trash'
        self.cache = location(QStandardPaths.GenericCacheLocation)
        self.downloads = location(QStandardPaths.DownloadLocation)
        self.protected = {location(k) for k in (QStandardPaths.DownloadLocation, QStandardPaths.DocumentsLocation,
                         QStandardPaths.DesktopLocation, QStandardPaths.MusicLocation,
                         QStandardPaths.PicturesLocation, QStandardPaths.MoviesLocation)}
        self.worker = self.report = self.check = self.checked = self.capacity_worker = None
        self.review = None
        self.index = self.listing = None
        self.running = WeakSet()
        self.events, self.sender = socket.socketpair()
        self.events.setblocking(False)
        self.sender.setblocking(False)
        self.ready = QSocketNotifier(self.events.fileno(), QSocketNotifier.Read, self)
        self.ready.activated.connect(self.read_updates)
        self.poll = QTimer(self, singleShot=True)
        self.poll.setTimerType(Qt.PreciseTimer)
        self.poll.timeout.connect(self.check_workers)
        self.history, self.future = [], []
        self.scans = ScanHistory()
        self.folder = root
        dark = self.palette().window().color().lightness() < 128
        accent = '#83cdb7' if dark else '#337e71'
        surface = '#263532' if dark else '#edf3ee'
        panel = '#35423e' if dark else '#ffffff'
        edge = '#52615c' if dark else '#d3dfd9'
        self.setStyleSheet('QFrame#capacity { background: '+surface+'; border-radius: 15px; }'
                           'QPushButton, QLineEdit, QTabBar::tab { background: '+panel+'; border: 1px solid '+edge+';'
                           'border-radius: 9px; padding: 7px 10px; } QTabBar::tab { margin-right:4px; }'
                           'QPushButton:hover, QTabBar::tab:selected, QLineEdit:focus, QPushButton:focus {'
                           'background:'+surface+'; border-color:'+accent+'; color:'+accent+'; }'
                           'QTabBar::tab:selected {font-weight:600;}'
                           'QLabel#headline {font-size: 20px; font-weight: 600;}'
                           'QLineEdit#location {background: transparent; padding: 0; border: 0;}'
                           'QProgressBar {background:'+edge+';border:0;border-radius:4px;}'
                           'QProgressBar::chunk {background:'+accent+';border-radius:4px;}'
                           'QTableView {border: 1px solid '+edge+'; border-radius:12px; background:'+panel+';'
                           'selection-background-color: transparent; padding:4px;}')
        layout = QVBoxLayout(self)
        nav = QHBoxLayout()
        nav.setSpacing(4)
        layout.addLayout(nav)
        self.back = FileButton(tr('Back'), 'go-previous', self.previous)
        self.forward = FileButton(tr('Forward'), 'go-next', self.next_folder)
        self.up = FileButton(tr('Up'), 'go-up', lambda: self.open(self.folder.parent))
        nav.addWidget(self.back)
        nav.addWidget(self.forward)
        nav.addWidget(self.up)
        nav.addStretch()
        nav.addWidget(FileButton(tr('Home'), 'user-home', lambda: self.open(self.home)))
        self.drive_button = FileButton(tr('Scan drive'), 'drive-harddisk', self.choose_drive)
        self.drive_menu = QMenu(self)
        self.drive_button.setText(self.drive_button.text() + '  ▾')
        nav.addWidget(self.drive_button)
        nav.addWidget(FileButton(tr('Choose folder…'), 'folder-open', self.browse))
        self.reload = FileButton(tr('Refresh'), 'view-refresh', self.refresh)
        self.stop = FileButton(tr('Stop'), 'process-stop', self.interrupt)
        nav.addWidget(self.reload)
        nav.addWidget(self.stop)
        card = QFrame()
        card.setObjectName('capacity')
        layout.addWidget(card)
        summary = QVBoxLayout(card)
        self.summary = summary
        self.set_spacing()
        self.total = label('')
        self.total.setObjectName('headline')
        # Keep the entire path selectable without making it the minimum window width.
        self.path = Location()
        self.path.setObjectName('location')
        self.path.setAccessibleName(tr('Location'))
        self.path.setReadOnly(True)
        self.capacity = label('')
        self.capacity.setWordWrap(True)
        self.capacity.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        summary.addWidget(self.total)
        self.details = FileButton(tr('Space details'), 'dialog-information', self.space_details)
        self.details.setEnabled(False)
        self.details.setStyleSheet('QPushButton {padding: 2px 6px; border-radius: 6px;}')
        summary.addWidget(self.path)
        self.meter = QProgressBar()
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(8)
        self.meter.setRange(0, 1000)
        summary.addWidget(self.meter)
        capacity_line = QHBoxLayout()
        capacity_line.addWidget(self.capacity, 1)
        capacity_line.addWidget(self.details)
        summary.addLayout(capacity_line)
        self.options = QHBoxLayout()
        layout.addLayout(self.options)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        for text in (tr('Folders and files'), tr('Largest files'), tr('Cleanup ideas'), tr('Changes')):
            self.tabs.addTab(text)
        self.tabs.setTabToolTip(CHANGES, tr('Changes since last scan'))
        self.tabs.setAccessibleTabName(CHANGES, tr('Changes since last scan'))
        self.options.addWidget(self.tabs)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(tr('Filter by name'))
        self.search.setAccessibleName(self.search.placeholderText())
        self.search.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.search.setMinimumWidth(120)
        self.options.addWidget(self.search, 1)
        self.hint = label('')
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.rows = Rows(self)
        # A fixed-height, single-column table avoids visiting every row on
        # each layout, even with tens of thousands of direct children.
        self.list = FileTable()
        self.list.setModel(self.rows)
        self.list.setProperty('accent', accent)
        self.list.setItemDelegate(SizeRow(self.list))
        self.list.horizontalHeader().hide()
        self.list.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.list.verticalHeader().hide()
        self.list.verticalHeader().setDefaultSectionSize(max(58, self.list.fontMetrics().height() * 2 + 16))
        self.list.setShowGrid(False)
        self.menu = QMenu(self.list)
        self.menu.addAction(QIcon.fromTheme('folder-open'), tr('Show in Files'), self.show_file)
        self.list.add_preview_action(self.menu, self.preview)
        self.menu.addSeparator()
        self.list.add_copy_actions(self.menu)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.context_menu)
        self.rows.modelAboutToBeReset.connect(self.menu.hide)
        self.list.setTabKeyNavigation(False)
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QTableView.ScrollPerPixel)
        layout.addWidget(self.list, 1)
        self.empty = label('')
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet('background:' + panel + '; border:1px solid ' + edge + '; border-radius:12px; padding:12px;')
        self.empty.hide()
        layout.addWidget(self.empty, 1)
        self.status = label('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        actions.setSpacing(4)
        layout.addLayout(actions)
        actions.addWidget(FileButton(tr('Open Trash'), 'user-trash', lambda: QDesktopServices.openUrl(QUrl('trash:/'))))
        actions.addStretch()
        self.reveal = FileButton(tr('Show in Files'), 'folder-open', self.show_file)
        self.explore = FileButton(tr('Explore'), 'go-next', lambda: self.activate(self.list.currentIndex()))
        self.preview_button = FileButton(tr('Preview'), 'document-preview', self.preview)
        self.remove = FileButton(tr('Move to Trash…'), 'user-trash', self.confirm)
        self.menu.addSeparator()
        self.trash_action = self.menu.addAction(self.remove.icon(), self.remove.text(), self.confirm)
        for action in (self.reveal, self.explore, self.preview_button, self.remove):
            actions.addWidget(action)
        self.list.selectionModel().currentChanged.connect(self.selection)
        self.list.verticalScrollBar().actionTriggered.connect(self.user_scroll)
        self.list.activated.connect(self.activate)
        self.tabs.currentChanged.connect(self.switch_tab)
        self.search.textChanged.connect(self.filter_rows)
        for key, action in ((QKeySequence.Refresh, self.refresh), ('Alt+Up', self.up.click),
                            ('Alt+Left', self.back.click), ('Alt+Right', self.forward.click),
                            ('Delete', self.remove.click),
                            (QKeySequence.Find, self.search.setFocus)):
            shortcut = QShortcut(QKeySequence(key), self.list if key == 'Delete' else self)
            if key == 'Delete':
                shortcut.setContext(Qt.WidgetShortcut)
            shortcut.activated.connect(action)
        self.show_view(View(root))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.set_spacing()
        self.fit_filter()

    def fit_filter(self):
        # A translated label or a new suggestion count can change the fit
        # without the window resizing. Keep all four tabs within reach.
        available = self.width() - self.layout().contentsMargins().left() * 2
        self.tabs.setTabText(0, tr('Folders') if available < 550 else tr('Folders and files'))
        stack = self.tabs.sizeHint().width() + 150 > available
        self.options.setDirection(QBoxLayout.TopToBottom if stack else QBoxLayout.LeftToRight)
        self.search.setMaximumWidth(available if stack else 216)

    def set_spacing(self):
        # Leave room for results and the Trash actions at high display scales.
        compact = self.height() < 580
        margin = 8 if compact else 14
        self.layout().setContentsMargins(margin + 6, margin, margin + 6, margin)
        self.layout().setSpacing(5 if compact else 8)
        self.summary.setContentsMargins(margin + 4, margin - 2, margin + 4, margin - 2)
        self.summary.setSpacing(2 if compact else 4)

    def choose_drive(self):
        self.drive_menu.clear()
        for volume in drives.volumes():
            text = volume.name + '  ·  ' + str(volume.root)
            action = self.drive_menu.addAction(QIcon.fromTheme('drive-harddisk'), text.replace('&', '&&'))
            action.triggered.connect(lambda checked=False, target=volume: self.scan_drive(target))
        self.drive_menu.popup(self.drive_button.mapToGlobal(self.drive_button.rect().bottomLeft()))

    def scan_drive(self, volume):
        if volume not in drives.volumes():
            self.status.setText(tr('The drive is unavailable. Reconnect it and try again.'))
        elif self.folder == volume.root:
            self.refresh()
        else:
            self.open(volume.root)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and self.isActiveWindow() and getattr(self, 'report', None):
            self.refresh_capacity()

    def refresh_capacity(self):
        if not self.capacity_worker:
            reader = Capacity(self.folder, self)
            if self.start_worker(reader):
                self.capacity_worker = reader

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, tr('Choose folder'), str(self.folder))
        if path:
            self.open(Path(path))

    def page(self):
        if self.pending:
            return self.pending
        item = self.current()
        offset = self.list.verticalScrollBar().value()
        first = self.list.indexAt(self.list.viewport().rect().topLeft())
        anchor = self.rows.rows[first.row()].path if offset and first.isValid() else None
        top = self.list.visualRect(first).top() if anchor else 0
        return Page(self.search.text(), item.path if item else None, offset, anchor, top)

    def view(self):
        self.pages[self.mode] = self.page()
        saved = self.report if self.report and self.report.complete else None
        return View(self.folder, saved, self.mode, tuple(self.pages))

    def open(self, path):
        if path != self.folder:
            self.history.append(self.view())
            self.history = self.history[-12:]
            self.future.clear()
            self.show_view(View(path))

    def previous(self):
        if self.history:
            self.future.append(self.view())
            self.show_view(self.history.pop())

    def next_folder(self):
        if self.future:
            self.history.append(self.view())
            self.show_view(self.future.pop())

    def switch_tab(self, mode):
        self.pages[self.mode] = self.page()
        self.mode = mode
        self.show_page(self.pages[mode])

    def show_page(self, page):
        with QSignalBlocker(self.search):
            self.search.setText(page.query)
        self.pending = page if page.selected or page.scroll else None
        self.populate(page)

    def filter_rows(self):
        self.pending = None
        item = self.current()
        self.populate(Page(self.search.text(), item.path if item else None), reveal=True)

    def user_scroll(self):
        self.pending = None

    def interrupt(self):
        if self.worker:
            self.worker.stop.set()
            self.worker = None
            self.index = None
            if not self.check:  # Keep a pending selection check on its short timer.
                self.poll.stop()
            self.stop.hide()
            self.reload.show()
            self.total.setText(tr('Scan stopped') + ('  ·  ' + amount(self.report.size) if self.report else ''))
            self.status.setText(tr('These results are incomplete. Refresh to scan again.'))

    def refresh(self):
        # A manual rescan or a Trash action can invalidate both child
        # and parent totals. Keep the navigation state, drop stale sizes.
        for stack in (self.history, self.future):
            for index, view in enumerate(stack):
                if self.folder.is_relative_to(view.folder) or view.folder.is_relative_to(self.folder):
                    stack[index] = view._replace(report=None)
        self.index = None
        self.show_view(self.view()._replace(report=None))

    def show_view(self, view):
        # A folder already measured by this walk is a new view of the same
        # scan. Keep the walker going if other parts are still being counted.
        self.listing = None
        cached = None
        if self.index and self.index.root and view.folder.is_relative_to(self.index.root):
            if self.index.mount_at(view.folder) == self.index.mount:
                if self.index.large(view.folder) and not view.report:
                    self.listing = Listing(view.folder, self)
                else:
                    cached = view.report or self.index.lookup(view.folder)
                if cached or self.listing:
                    view = view._replace(report=cached)
            else:
                view = view._replace(report=None)
        if self.worker and not cached and not self.listing:
            self.worker.stop.set()
            self.worker = None
            self.index = None
        self.capacity_worker = None
        self.checked = self.check = None
        self.poll.stop()
        self.report, self.mode = view.report, view.mode
        self.pages = list(view.pages)
        with QSignalBlocker(self.tabs):
            self.tabs.setCurrentIndex(self.mode)
        self.back.setEnabled(bool(self.history))
        self.forward.setEnabled(bool(self.future))
        self.set_folder(view.folder)
        done = bool(self.report and self.report.complete)
        self.reload.setVisible(done)
        self.stop.setVisible(not done and not self.listing)
        self.show_drive(None)
        self.show_page(self.pages[self.mode])
        if self.report or self.listing:
            if self.listing:
                self.start_worker(self.listing)
            self.refresh_capacity()
            self.arm_timeout()
            return
        self.worker = Scan(self.folder, self)
        self.index = self.worker.index
        self.start_worker(self.worker)
        self.arm_timeout()

    def set_folder(self, path):
        self.folder = path
        self.volume = drives.containing(capacity_path(path), drives.volumes())
        self.up.setEnabled(path != path.parent and (not self.volume or self.volume.root != path))
        self.setWindowTitle(tr('Disk Usage') + '  ·  ' + (self.volume.name if self.volume else str(path)))
        self.path.setText(str(path))
        self.path.setToolTip(str(path))

    def start_worker(self, work):
        # Allow navigation past a stalled read. Repeated Refresh or a held
        # arrow key must not create an unbounded queue of blocked readers.
        if work.ident is None:
            tasks = [task for task in self.running if type(task) is type(work) and not task.finished]
            # Keep one scan available for a different location, e.g. Home.
            if isinstance(work, Scan):
                if len(tasks) >= 3 or sum(task.args[0] == work.args[0] for task in tasks) >= 2:
                    return False
            elif len(tasks) >= 2:
                return False
            try:
                work.start()
            except RuntimeError:
                if work is self.worker or work is self.listing:
                    self.failure()
                else:
                    self.check = self.checked = None
                return False
            self.running.add(work)
        return True

    def read_updates(self):
        if not self.ready.isEnabled():
            return
        try:
            self.events.recv(4096)
        except BlockingIOError:
            return
        self.check_workers()

    def arm_timeout(self):
        deadlines = []
        if self.worker:
            deadlines.append(self.worker.active + self.worker.timeout)
        if self.check:
            deadlines.append(self.check.started + Scan.timeout)
        if deadlines:
            self.poll.start(max(1, round(1000 * (min(deadlines) - time.monotonic()))))
        else:
            self.poll.stop()

    def check_workers(self):
        work = self.worker
        if work:
            if time.monotonic() - work.active > work.timeout:
                work.stop.set()
                self.failure()
            elif self.start_worker(work):
                if work.drive is not None and self.drive is not work.drive:
                    self.show_drive(work.drive)
                if work.results:
                    report = work.results.popleft()
                    if report is None:
                        self.failure(work.error)
                    else:
                        self.receive(report)
        listing = self.listing
        if listing and self.start_worker(listing) and listing.finished:
            self.listing = None
            if listing.report is not None:
                self.display_report(listing.report)
            else:
                self.failure()
        reader = self.capacity_worker
        if reader and reader.finished:
            self.capacity_worker = None
            if reader.path == self.folder:
                if reader.changed:
                    self.failure(errno.ESTALE)
                else:
                    self.show_drive(reader.drive)
        check = self.check
        if check:
            if time.monotonic() - check.started > Scan.timeout:
                self.check = self.checked = None
            elif self.start_worker(check) and check.finished:
                self.check = None
                self.review = check.review
                self.set_allowed(check.allowed)
        self.arm_timeout()

    def show_drive(self, stats):
        self.drive = stats
        self.capacity_time = time.time()
        self.meter.setVisible(stats is not None)
        if stats is None:
            self.capacity.clear()
            return
        self.meter.setValue(round(1000 * (stats.f_blocks - stats.f_bavail) / max(1, stats.f_blocks)))
        free = capacity_amount(stats.f_bavail * stats.f_frsize)
        total = capacity_amount(stats.f_blocks * stats.f_frsize)
        name = self.volume.name if self.volume else tr('Drive')
        text = tr('Live') + '  ·  ' + name + '  ·  ' + tr('%1 free of %2').replace('%1', free).replace('%2', total)
        self.capacity.setText(text)
        self.capacity.setToolTip(text + ('  ·  ' + str(self.volume.root) if self.volume else ''))
        self.meter.setAccessibleName(text)

    def space_details(self):
        if not self.report or not self.report.complete:
            return
        report = self.report
        dialog = QDialog(self)
        dialog.setWindowTitle(tr('Space details'))
        dialog.resize(min(self.width(), 640), min(self.height(), 620))
        layout = QVBoxLayout(dialog)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        rows = QVBoxLayout(content)
        rows.setSpacing(5)
        def section(heading, description):
            title = label(heading)
            title.setStyleSheet('font-weight:600; padding-top:6px;')
            title.setWordWrap(True)
            rows.addWidget(title)
            body = label(description)
            body.setWordWrap(True)
            body.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
            body.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            rows.addWidget(body)

        def breakdown(folder):
            dialog.accept()
            if self.report is report:
                self.open(folder)
                self.tabs.setCurrentIndex(0)
                self.search.clear()

        if report.comparison:
            for alert in report.comparison.alerts:
                section(*growth_details(report.comparison, alert))
                if self.index and self.index.reading is report.reading:
                    folder = alert.path if alert.folder else alert.path.parent
                    text = tr('View backup breakdown') if alert.folder else tr('View index folder')
                    button = FileButton(text, 'folder-open', lambda checked=False, path=folder: breakdown(path))
                    rows.addWidget(button, 0, Qt.AlignLeft)
        for heading, description in space_sections(report, self.drive, self.capacity_time):
            section(heading, description)
        rows.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()
        dialog.deleteLater()

    def receive(self, result):
        finished = result.complete
        browsing = self.worker and self.folder != self.worker.args[0] and self.folder != result.folder
        if finished:
            if self.worker and self.worker.sample is not None and not self.worker.stop.is_set():
                self.scans.accept(self.worker.sample)
            if result.reading:
                self.show_drive(result.reading.drive)
            self.worker = None
        if browsing:
            # Progress always arrives from the scan root. Never navigate back
            # there or replace a completed child while its siblings finish.
            if self.listing:
                return
            if self.report and self.report.complete:
                if finished:
                    self.report = replace(self.report, reading=result.reading)
                return
            if self.index.large(self.folder):
                self.listing = Listing(self.folder, self)
                self.stop.hide()
                self.start_worker(self.listing)
                return
            result = self.index.lookup(self.folder)
            if result is None:
                self.failure()
                return
        elif self.folder != result.folder:
            self.set_folder(result.folder)
        self.display_report(result)

    def display_report(self, result):
        page = self.page()
        self.report = result
        if result.complete:
            self.stop.hide()
            self.reload.show()
            if not result.reading or result.folder != result.reading.root:
                self.refresh_capacity()
        self.populate(page)

    def failure(self, error=None):
        if self.worker:
            self.worker.stop.set()
        self.worker = self.report = self.index = self.listing = self.capacity_worker = None
        self.stop.hide()
        self.reload.show()
        self.show_drive(None)
        self.populate(Page())
        self.total.setText(tr('Could not read this folder'))
        if error in (errno.EACCES, errno.EPERM):
            self.status.setText(tr('Check permissions or choose another folder.'))
        elif error in (errno.ENODEV, errno.ENXIO):
            self.status.setText(tr('The drive is unavailable. Reconnect it and try again.'))
        elif error == errno.ESTALE:
            self.status.setText(tr('The folder or drive changed during the scan. Refresh to try again.'))
        else:
            self.status.setText(tr('These results are incomplete. Refresh to scan again.'))

    def show_changes(self, report, entries):
        comparison = report.comparison
        title = tr('Changes since last scan')
        hint = status = empty = ''
        if comparison is None:
            if self.index and self.index.root != self.folder:
                empty = tr('This folder was measured inside a larger scan. Refresh here to start its own history.')
            else:
                empty = tr('The drive identity could not be verified. No comparison was saved.')
        elif comparison.previous is None:
            hint = tr('First scan') + '  ·  ' + scan_time(comparison.finished)
            empty = tr('Refresh this folder to compare it with this scan.')
            status = tr('Scan history lasts until you close this window.')
        else:
            if comparison.net is not None:
                title += '  ·  ' + signed_amount(comparison.net)
            hint = scan_time(comparison.previous) + '   →   ' + scan_time(comparison.finished)
            status = tr('Up to %1 increases and decreases each. Allocated sizes can include shared blocks.').replace(
                '%1', str(PER_DIRECTION))
            if not entries:
                empty = tr('No matching items.') if comparison.changes else tr('No measured size changes.')
        if comparison and comparison.limited:
            status += '  ' + tr('Only the %1 largest entries from each scan were retained.').replace('%1', str(ENTRIES))
        if report.skipped or (comparison and comparison.previous_skipped):
            skipped = [str(report.skipped)]
            if comparison and comparison.previous is not None:
                skipped.insert(0, str(comparison.previous_skipped))
            hint += '  ·  ' + tr('Unreadable') + '  ' + ' → '.join(skipped)
            status = tr('Incomplete coverage. Only fully measured entries are compared.') + '  ' + status
        self.total.setText(title)
        self.hint.setText(hint)
        self.status.setText(status)
        if empty:
            self.empty.setText(empty)
            self.list.hide()
            self.empty.show()

    def populate(self, page, *, reveal=False):
        report, mode = self.report, self.mode
        self.details.setEnabled(bool(report and report.complete))
        alerts = report.comparison.alerts if report and report.comparison else ()
        if alerts:
            title = tr('Growth alerts') if len(alerts) > 1 else (
                tr('Backup grew') if alerts[0].folder else tr('Index grew'))
            self.details.setText(title)
            self.details.setIcon(QIcon.fromTheme('dialog-warning'))
            self.details.setToolTip(tr('Review growth and space details'))
        else:
            self.details.setText(tr('Space details'))
            self.details.setIcon(QIcon.fromTheme('dialog-information'))
            self.details.setToolTip('')
        self.empty.hide()
        self.list.show()
        hint = (tr('Largest first. Open a folder to see what’s inside.'),
                tr('The 100 largest files in this folder and its subfolders.'),
                tr('Select a file to review its location, owner and possible savings.'),
                tr('Changes since last scan'))[mode]
        entries = []
        size = 0
        if not report:
            self.tabs.setTabText(2, tr('Cleanup ideas'))
        if report:
            size = report.size
            if mode == 0 and report.complete and self.index and report.folder != self.index.root:
                hint = tr('Showing sizes from this scan. Press F5 to refresh.')
            changes = report.comparison.changes if report.comparison else ()
            entries = (report.items, report.largest, report.suggestions, changes)[mode]
            self.tabs.setTabText(2, tr('Cleanup ideas') + (f' ({len(report.suggestions)})' if report.suggestions else ''))
        self.fit_filter()
        query = self.search.text().casefold().strip()
        if query:
            entries = [item for item in entries if query in item.path.name.casefold()]
        if mode == CHANGES:
            size = max((abs(row.delta) for row in entries), default=0)
        elif entries and (query or mode):
            # The bars always show shares of the whole folder. Give the
            # filtered subset its own count and allocated size.
            hint = (tr('Results') + f' · {len(entries)} · ' +
                    amount(sum(row.size for row in entries)) + '    ' + hint)
        self.hint.setText(hint)
        with QSignalBlocker(self.list.selectionModel()):
            self.rows.change(entries, size, self.folder)
            offset = page.scroll
            if page.selected or page.anchor:
                # Match by path. The size order can change during a scan.
                for i, row in enumerate(entries):
                    if row.path == page.selected:
                        self.list.setCurrentIndex(self.rows.index(i, 0))
                    if row.path == page.anchor:
                        offset = i * self.list.verticalHeader().defaultSectionSize() - page.top
            self.list.doItemsLayout()
            if reveal and self.current():
                self.list.scrollTo(self.list.currentIndex())
            else:
                self.list.verticalScrollBar().setValue(offset)
        if report and report.complete:
            self.pending = None
        self.actions_for_selection()
        if self.listing:
            self.total.setText(tr('Loading scan results…'))
            self.status.clear()
            return
        if self.worker is None and (not report or not report.complete) and self.stop.isHidden():
            return
        if mode == CHANGES and report and report.complete:
            self.show_changes(report, entries)
            return
        scope = tr('Home') if self.folder == self.home else tr('Folder')
        if self.volume and self.folder == self.volume.root:
            scope = self.volume.name
        self.total.setText(scope + '  ·  ' + (tr('%1 in files').replace('%1', amount(report.size)) if report else tr('Scanning…')))
        if not report or not report.complete:
            self.status.setText(tr('Checking files and folders…') + (f'  {report.visited:,}' if report else ''))
        elif not entries:
            self.status.setText(tr('No cleanup suggestions here.') if mode == 2 and not query else tr('No matching items.'))
        else:
            self.status.setText(tr('Shared files can count more than once. Empty Trash to free space.'))
        if report and report.skipped:
            self.status.setText(self.status.text() + '  ' + tr('Some items could not be read. See Space details.'))
        if report and report.complete and report.versions:
            self.status.setText(self.status.text() + '  ' + tr('Earlier versions can keep deleted files on disk. Manage them in Settings → Backups.'))

    def current(self):
        idx = self.list.currentIndex()
        return self.rows.rows[idx.row()] if idx.isValid() and idx.row() < len(self.rows.rows) else None

    def selection(self):
        self.pending = None
        self.actions_for_selection()

    def actions_for_selection(self):
        item = self.current()
        self.reveal.setEnabled(available(item))
        self.preview_button.setVisible(available(item) and not item.folder)
        self.explore.setVisible(not available(item) or item.folder)
        self.explore.setEnabled(available(item) and item.folder)
        self.remove.setVisible(self.mode != CHANGES)
        self.trash_action.setVisible(self.mode != CHANGES)
        action = tr('Review…') if self.mode == 2 else tr('Move to Trash…')
        self.remove.setText(action)
        self.trash_action.setText(action)
        if item is not None and item == self.checked:
            return
        self.checked = item
        self.review = None
        self.set_allowed(False)
        self.check = TrashCheck(item, self) if item and not isinstance(item, Change) and not item.partial else None
        if self.check:
            self.poll.start(32)  # Coalesce rapid keyboard selection changes.
        else:
            self.arm_timeout()

    def set_allowed(self, allowed):
        self.remove.setEnabled(allowed)
        self.trash_action.setEnabled(allowed)
        self.remove.setToolTip('' if allowed else tr('Select a personal file or a folder with a complete size.'))

    def activate(self, index):
        if not index.isValid() or index.model() != self.rows:
            return
        self.list.setCurrentIndex(index)
        item = self.current()
        if not available(item):
            return
        if item.folder:
            self.open(item.path)
        else:
            self.show_file()

    def context_menu(self, point):
        index = self.list.indexAt(point)
        if index.isValid():
            self.list.setCurrentIndex(index)
            if available(self.current()):
                self.menu.popup(self.list.viewport().mapToGlobal(point))

    def preview(self):
        item = self.current()
        if available(item):
            from .preview import show
            show(str(item.path), parent=self)
            self.list.setFocus(Qt.OtherFocusReason)

    def show_file(self):
        item = self.current()
        if available(item):
            try:
                subprocess.Popen(['dolphin', '--select', str(item.path)], start_new_session=True)
            except OSError:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.path.parent)))

    def confirm(self):
        item = self.current()
        if not item or isinstance(item, Change) or not self.remove.isEnabled():
            return
        review = self.review if item.reason else None
        if item.reason and (not review or self.checked != item):
            return
        title = tr('Review cleanup') if review else tr('Move to Trash?')
        dialog = QMessageBox(QMessageBox.Question, title, tr('Move this item to Trash?'), parent=self)
        dialog.setTextFormat(Qt.PlainText)
        if review:
            dialog.setInformativeText(review_details(item, review))
        else:
            dialog.setInformativeText(str(item.path) + '\n' + amount(item.size) + '\n' +
                                      (tr('This includes everything inside the folder.') if item.folder else tr('You can restore this file from Trash.')))
        accept = dialog.addButton(tr('Move to Trash'), QMessageBox.AcceptRole)
        dialog.addButton(QMessageBox.Cancel)
        dialog.setDefaultButton(QMessageBox.Cancel)
        dialog.exec()
        if dialog.clickedButton() != accept or self.current() != item:
            return
        from .removal import prepare
        if can_trash(item, self.home, self.trash, self.protected) and not prepare([item.path], self):
            return
        before = usage_cleanup.free_space(item.path.parent) if review else None
        if not can_trash(item, self.home, self.trash, self.protected) or not QFile(str(item.path)).moveToTrash():
            QMessageBox.warning(self, tr('Item was kept'), tr('The item changed or could not be moved to Trash. Refresh and try again.'))
            return
        if review:
            delta = usage_cleanup.free_change(before, usage_cleanup.free_space(item.path.parent))
            measured = signed_amount(delta) if delta is not None else tr('Unavailable')
            QMessageBox.information(self, tr('Moved to Trash'),
                                    tr('Actual change in free space') + '  ·  ' + measured + '\n\n' +
                                    tr('Other activity can affect this reading. You can restore the file from Trash.'))
        self.refresh()

    def closeEvent(self, event):
        self.poll.stop()
        self.ready.setEnabled(False)
        self.events.close()
        self.sender.close()
        if self.worker:
            self.worker.stop.set()
        self.worker = self.check = self.index = self.listing = self.capacity_worker = None
        self.scans.samples.clear()
        super().closeEvent(event)


def show(target=None):
    app = QApplication(sys.argv[:1])
    app.setDesktopFileName('org.kde.filelight')
    app.setApplicationName('monet-disk-usage')
    path = Path.home()
    if target:
        url = QUrl(target)
        if url.scheme() and not url.isLocalFile():
            QMessageBox.warning(None, tr('Disk Usage'), tr('Choose a local folder to check its size.'))
            return 1
        path = Path(url.toLocalFile() if url.isLocalFile() else target)
    if path == Path('/') and Path('/run/ostree-booted').exists():
        path = Path('/var')
    window = Usage(path.absolute())
    window.show()
    return app.exec()
