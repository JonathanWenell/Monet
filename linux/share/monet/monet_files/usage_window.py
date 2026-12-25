"""Monet Disk Usage, an on-demand Files window."""
import os
from pathlib import Path
import subprocess
import sys
from typing import NamedTuple

from PySide6.QtCore import (QFile, QLocale, QModelIndex, QRect, QRectF,
                            QSignalBlocker, QStandardPaths, Qt, QThread, QUrl, Signal)
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QBoxLayout, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMenu, QMessageBox, QProgressBar, QSizePolicy, QStyle, QStyledItemDelegate, QStylePainter,
                               QTabBar, QTableView, QVBoxLayout)

from .computer import tr
from .controls import FileButton, FileRows, FileTable, FileWindow
from .usage import Report, scan, can_trash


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
    pages: tuple = (Page(), Page(), Page())
    drive: os.statvfs_result | None = None


def location(key):
    return Path(QStandardPaths.writableLocation(key)).resolve()


def amount(value):
    return QLocale().formattedDataSize(value, 1, QLocale.DataSizeSIFormat)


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


class Scan(QThread):
    updated = Signal(object)
    capacity = Signal(object)
    failed = Signal()

    def __init__(self, path, owner):
        super().__init__(owner)
        self.args = (path, owner.downloads, owner.cache, owner.trash)

    def run(self):
        try:
            os.nice(10)
            path = self.args[0]
            if path in (Path('/'), Path('/usr')) and Path('/run/ostree-booted').exists():
                path = Path('/var')
            try:
                self.capacity.emit(os.statvfs(path))
            except OSError:
                pass  # A missing capacity estimate shouldn't prevent a scan.
            if self.isInterruptionRequested():
                return
            report = scan(*self.args, cancelled=self.isInterruptionRequested, progress=self.updated.emit)
            if report:
                self.updated.emit(report)
        except (OSError, RuntimeError):
            self.failed.emit()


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

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        item = self.rows[index.row()]
        if role == Qt.DisplayRole:
            return item.path.name
        if role == Qt.ToolTipRole:
            return str(item.path)
        if role == Qt.AccessibleTextRole:
            return item.path.name + ', ' + amount(item.size) + ', ' + self.detail(item)

    def detail(self, item, metrics=None, width=0):
        if item.partial:
            return tr('Partial size')
        if item.reason:
            reasons = {'old': tr('Download unchanged for 90 days'), 'installer': tr('Large installer or archive'),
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
        size = amount(item.size)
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
        painter.drawText(QRect(right-sizeWidth, rect.top(), sizeWidth, rect.height()), Qt.AlignRight | Qt.AlignVCenter, size)
        if item.folder:
            painter.drawText(QRect(right + 7, rect.top(), 16, rect.height()), Qt.AlignCenter, '›')
        font.setWeight(QFont.Normal)
        if font.pointSizeF() > 0:
            font.setPointSizeF(max(9, font.pointSizeF() - 1))
        painter.setFont(font)
        painter.setOpacity(.78)
        metrics = QFontMetrics(font)
        detail = model.detail(item, metrics, end-left)
        painter.drawText(QRect(left, rect.top()+h-2, end-left, h), Qt.AlignLeft | Qt.AlignVCenter,
                         metrics.elidedText(detail, Qt.ElideRight if item.reason else Qt.ElideMiddle, end-left))
        if bar:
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
        self.home = Path.home().resolve()
        self.trash = location(QStandardPaths.GenericDataLocation) / 'Trash'
        self.cache = location(QStandardPaths.GenericCacheLocation)
        self.downloads = location(QStandardPaths.DownloadLocation)
        self.protected = {location(k) for k in (QStandardPaths.DownloadLocation, QStandardPaths.DocumentsLocation,
                         QStandardPaths.DesktopLocation, QStandardPaths.MusicLocation,
                         QStandardPaths.PicturesLocation, QStandardPaths.MoviesLocation)}
        self.worker = self.report = None
        self.history, self.future = [], []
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
        nav.addWidget(FileButton(tr('Whole disk'), 'drive-harddisk', lambda: self.open(Path('/'))))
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
        summary.addWidget(self.total)
        summary.addWidget(self.path)
        self.meter = QProgressBar()
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(8)
        self.meter.setRange(0, 1000)
        summary.addWidget(self.meter)
        summary.addWidget(self.capacity)
        self.options = QHBoxLayout()
        layout.addLayout(self.options)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        for text in (tr('Folders and files'), tr('Largest files'), tr('Cleanup ideas')):
            self.tabs.addTab(text)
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
        # without the window resizing. Keep all three tabs within reach.
        available = self.width() - self.layout().contentsMargins().left() * 2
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
        return View(self.folder, saved, self.mode, tuple(self.pages), self.drive)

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
            self.worker.requestInterruption()
            self.worker = None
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
                    stack[index] = view._replace(report=None, drive=None)
        self.show_view(self.view()._replace(report=None, drive=None))

    def show_view(self, view):
        if self.worker:
            self.worker.requestInterruption()
            self.worker = None
        self.folder, self.report, self.mode = view.folder, view.report, view.mode
        self.pages = list(view.pages)
        with QSignalBlocker(self.tabs):
            self.tabs.setCurrentIndex(self.mode)
        self.back.setEnabled(bool(self.history))
        self.forward.setEnabled(bool(self.future))
        self.up.setEnabled(self.folder != self.folder.parent)
        self.reload.setVisible(bool(self.report))
        self.stop.setVisible(not self.report)
        self.path.setText(str(self.folder))
        self.path.setToolTip(str(self.folder))
        self.show_drive(view.drive)
        self.show_page(self.pages[self.mode])
        if self.report:
            return
        work = Scan(self.folder, self)
        work.capacity.connect(self.receive_drive)
        work.updated.connect(self.receive)
        work.failed.connect(self.failure)
        work.finished.connect(work.deleteLater)
        self.worker = work
        work.start()

    def receive_drive(self, stats):
        if self.worker is not None and self.sender() == self.worker:
            self.show_drive(stats)

    def show_drive(self, stats):
        self.drive = stats
        self.meter.setVisible(stats is not None)
        if stats is None:
            self.capacity.clear()
            return
        self.meter.setValue(round(1000 * (stats.f_blocks - stats.f_bavail) / max(1, stats.f_blocks)))
        self.capacity.setText(tr('%1 free of %2 on this drive').replace('%1', amount(stats.f_bavail * stats.f_frsize))
                              .replace('%2', amount(stats.f_blocks * stats.f_frsize)))

    def receive(self, result):
        if self.worker is None or self.sender() != self.worker:
            return
        page = self.page()
        self.report = result
        if result.complete:
            self.stop.hide()
            self.reload.show()
            self.worker = None
        self.populate(page)

    def failure(self):
        if self.worker is not None and self.sender() == self.worker:
            self.worker = None
            self.stop.hide()
            self.reload.show()
            self.total.setText(tr('Could not read this folder'))
            self.status.setText(tr('Check permissions or choose another folder.'))

    def populate(self, page, *, reveal=False):
        report, mode = self.report, self.mode
        hint = (tr('Largest first. Open a folder to see what’s inside.'),
                tr('The 100 largest files in this folder and its subfolders.'),
                tr('Review older downloads, large packages and old cache files. Check each item before moving it to Trash.'))[mode]
        entries = []
        size = 0
        if not report:
            self.tabs.setTabText(2, tr('Cleanup ideas'))
        if report:
            size = report.size
            entries = (report.items, report.largest, report.suggestions)[mode]
            self.tabs.setTabText(2, tr('Cleanup ideas') + (f' ({len(report.suggestions)})' if report.suggestions else ''))
        self.fit_filter()
        query = self.search.text().casefold().strip()
        if query:
            entries = [item for item in entries if query in item.path.name.casefold()]
        if entries and (query or mode):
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
        if self.worker is None and (not report or not report.complete) and self.stop.isHidden():
            return
        self.total.setText((amount(size) + '  ·  ' if report else '') +
                           (tr('Space in this folder') if report and report.complete else tr('Scanning…')))
        if not report or not report.complete:
            self.status.setText(tr('Checking files and folders…') + (f'  {report.visited:,}' if report else ''))
        elif not entries:
            self.status.setText(tr('No cleanup suggestions here.') if mode == 2 and not query else tr('No matching items.'))
        else:
            self.status.setText(tr('Sizes are estimates on disk. Space is freed when Trash is emptied.'))
        if report and report.skipped:
            self.status.setText(self.status.text() + '  ' + tr('Some items could not be read.'))

    def current(self):
        idx = self.list.currentIndex()
        return self.rows.rows[idx.row()] if idx.isValid() and idx.row() < len(self.rows.rows) else None

    def selection(self):
        self.pending = None
        self.actions_for_selection()

    def actions_for_selection(self):
        item = self.current()
        self.reveal.setEnabled(bool(item))
        self.preview_button.setVisible(bool(item and not item.folder))
        self.explore.setVisible(not item or item.folder)
        self.explore.setEnabled(bool(item and item.folder))
        allowed = bool(item and can_trash(item, self.home, self.trash, self.protected))
        self.remove.setEnabled(allowed)
        self.remove.setToolTip('' if allowed else tr('Select a personal file or a folder with a complete size.'))

    def activate(self, index):
        if not index.isValid() or index.model() != self.rows:
            return
        self.list.setCurrentIndex(index)
        item = self.current()
        if item and item.folder:
            self.open(item.path)
        elif item:
            self.show_file()

    def context_menu(self, point):
        index = self.list.indexAt(point)
        if index.isValid():
            self.list.setCurrentIndex(index)
            self.menu.popup(self.list.viewport().mapToGlobal(point))

    def preview(self):
        item = self.current()
        if item:
            from .preview import show
            show(str(item.path), parent=self)
            self.list.setFocus(Qt.OtherFocusReason)

    def show_file(self):
        item = self.current()
        if item:
            try:
                subprocess.Popen(['dolphin', '--select', str(item.path)], start_new_session=True)
            except OSError:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.path.parent)))

    def confirm(self):
        item = self.current()
        if not item or not self.remove.isEnabled():
            return
        dialog = QMessageBox(QMessageBox.Question, tr('Move to Trash?'), tr('Move this item to Trash?'), parent=self)
        dialog.setTextFormat(Qt.PlainText)
        dialog.setInformativeText(str(item.path) + '\n' + amount(item.size) + '\n' +
                                  (tr('This includes everything inside the folder.') if item.folder else tr('You can restore this file from Trash.')))
        accept = dialog.addButton(tr('Move to Trash'), QMessageBox.AcceptRole)
        dialog.addButton(QMessageBox.Cancel)
        dialog.setDefaultButton(QMessageBox.Cancel)
        dialog.exec()
        if dialog.clickedButton() != accept:
            return
        if not can_trash(item, self.home, self.trash, self.protected) or not QFile(str(item.path)).moveToTrash():
            QMessageBox.warning(self, tr('Item was kept'), tr('The item changed or could not be moved to Trash. Refresh and try again.'))
            return
        self.refresh()

    def closeEvent(self, event):
        for worker in self.findChildren(Scan):
            worker.requestInterruption()
            worker.wait()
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
    window = Usage(path.resolve())
    window.show()
    return app.exec()
