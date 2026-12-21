"""Monet Disk Usage, an on-demand Files window."""
import os
from pathlib import Path
import subprocess
import sys

from PySide6.QtCore import (QAbstractListModel, QFile, QLocale, QModelIndex, QRect, QRectF, QSize,
                            QStandardPaths, Qt, QThread, QUrl, Signal)
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListView, QMessageBox, QProgressBar, QPushButton, QStyle, QStyledItemDelegate,
                               QTabBar, QVBoxLayout, QWidget)

from .computer import tr
from .usage import scan, can_trash


def location(key):
    return Path(QStandardPaths.writableLocation(key)).resolve()


def amount(value):
    return QLocale().formattedDataSize(value, 1, QLocale.DataSizeSIFormat)


def label(text):
    result = QLabel(text)
    result.setTextFormat(Qt.PlainText)
    return result


def button(text, icon, callback):
    result = QPushButton(QIcon.fromTheme(icon), text)
    result.clicked.connect(callback)
    return result


class Scan(QThread):
    updated = Signal(object)
    failed = Signal()

    def __init__(self, path, owner):
        super().__init__(owner)
        self.args = (path, owner.downloads, owner.cache, owner.trash)

    def run(self):
        try:
            os.nice(10)
            report = scan(*self.args, cancelled=self.isInterruptionRequested, progress=self.updated.emit)
            if report:
                self.updated.emit(report)
        except (OSError, RuntimeError):
            self.failed.emit()


class Rows(QAbstractListModel):
    def __init__(self, owner):
        super().__init__(owner)
        self.rows = []
        self.total = 0

    def change(self, entries, total, root):
        self.beginResetModel()
        self.rows, self.total, self.root = entries, total, root
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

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

    def detail(self, item):
        reasons = {'old': tr('Download unchanged for 90 days'), 'installer': tr('Large installer or archive'),
                   'large': tr('Large download'), 'cache': tr('Old cached file')}
        if item.partial:
            return tr('Partial size')
        if item.reason:
            return reasons[item.reason] + '  ·  ' + str(item.path.parent)
        if item.path.parent != self.root:
            return str(item.path.parent)
        if self.root == self.parent().home:
            names = {'.var': tr('App data and settings'), '.local': tr('Local apps, games and data'),
                     '.cache': tr('App caches'), '.config': tr('App preferences')}
            if item.path.name in names:
                return names[item.path.name]
        return tr('Folder') if item.folder else tr('File')


class SizeRow(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(1, max(58, option.fontMetrics.height() * 2 + 16))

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
        icon = QIcon.fromTheme('folder' if item.folder else 'text-x-generic')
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
        painter.drawText(QRect(left, rect.top()+h-2, end-left, h), Qt.AlignLeft | Qt.AlignVCenter,
                         QFontMetrics(font).elidedText(model.detail(item), Qt.ElideMiddle, end-left))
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


class Usage(QWidget):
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
        self.history = []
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
                           'QProgressBar {background:'+edge+';border:0;border-radius:4px;}'
                           'QProgressBar::chunk {background:'+accent+';border-radius:4px;}'
                           'QListView {border: 1px solid '+edge+'; border-radius:12px; background:'+panel+'; padding:4px;}')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(11)
        nav = QHBoxLayout()
        layout.addLayout(nav)
        self.back = button(tr('Back'), 'go-previous', self.previous)
        self.up = button(tr('Up'), 'go-up', lambda: self.open(self.folder.parent))
        nav.addWidget(self.back)
        nav.addWidget(self.up)
        nav.addStretch()
        nav.addWidget(button(tr('Home'), 'user-home', lambda: self.open(self.home)))
        nav.addWidget(button(tr('Whole disk'), 'drive-harddisk', lambda: self.open(Path('/'))))
        nav.addWidget(button(tr('Choose folder…'), 'folder-open', self.browse))
        self.reload = button(tr('Refresh'), 'view-refresh', self.refresh)
        self.stop = button(tr('Stop'), 'process-stop', self.interrupt)
        nav.addWidget(self.reload)
        nav.addWidget(self.stop)
        card = QFrame()
        card.setObjectName('capacity')
        layout.addWidget(card)
        summary = QVBoxLayout(card)
        summary.setContentsMargins(18, 14, 18, 14)
        self.total = label('')
        self.total.setObjectName('headline')
        self.path = label('')
        self.path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.path.setMinimumWidth(0)
        self.capacity = label('')
        summary.addWidget(self.total)
        summary.addWidget(self.path)
        self.meter = QProgressBar()
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(8)
        self.meter.setRange(0, 1000)
        summary.addWidget(self.meter)
        summary.addWidget(self.capacity)
        options = QHBoxLayout()
        layout.addLayout(options)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        for text in (tr('Folders and files'), tr('Largest files'), tr('Cleanup ideas')):
            self.tabs.addTab(text)
        options.addWidget(self.tabs)
        options.addStretch()
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(tr('Filter by name'))
        self.search.setMaximumWidth(216)
        options.addWidget(self.search)
        self.hint = label('')
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.rows = Rows(self)
        self.list = QListView()
        self.list.setModel(self.rows)
        self.list.setProperty('accent', accent)
        self.list.setItemDelegate(SizeRow(self.list))
        self.list.setUniformItemSizes(True)
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        layout.addWidget(self.list, 1)
        self.status = label('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        actions.addWidget(button(tr('Open Trash'), 'user-trash', lambda: QDesktopServices.openUrl(QUrl('trash:/'))))
        actions.addStretch()
        self.reveal = button(tr('Show in Files'), 'folder-open', self.show_file)
        self.explore = button(tr('Explore'), 'go-next', lambda: self.activate(self.list.currentIndex()))
        self.remove = button(tr('Move to Trash…'), 'user-trash', self.confirm)
        for action in (self.reveal, self.explore, self.remove):
            actions.addWidget(action)
        self.list.selectionModel().currentChanged.connect(self.selection)
        self.list.activated.connect(self.activate)
        self.tabs.currentChanged.connect(self.populate)
        self.search.textChanged.connect(self.populate)
        for key, action in ((QKeySequence.Refresh, self.refresh), ('Alt+Up', self.up.click),
                            ('Alt+Left', self.back.click), ('Delete', self.remove.click),
                            (QKeySequence.Find, self.search.setFocus)):
            shortcut = QShortcut(QKeySequence(key), self.list if key == 'Delete' else self)
            if key == 'Delete':
                shortcut.setContext(Qt.WidgetShortcut)
            shortcut.activated.connect(action)
        self.refresh()

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, tr('Choose folder'), str(self.folder))
        if path:
            self.open(Path(path))

    def open(self, path):
        if path != self.folder:
            self.history.append((self.folder, self.report if self.report and self.report.complete else None))
            self.history = self.history[-12:]
            self.folder = path
            self.tabs.setCurrentIndex(0)
            self.refresh()

    def previous(self):
        if self.history:
            self.folder, saved = self.history.pop()
            self.refresh(saved)

    def interrupt(self):
        if self.worker:
            self.worker.requestInterruption()
            self.worker = None
            self.stop.hide()
            self.reload.show()
            self.total.setText(tr('Scan stopped') + ('  ·  ' + amount(self.report.size) if self.report else ''))
            self.status.setText(tr('These results are incomplete. Refresh to scan again.'))

    def refresh(self, saved=None):
        if self.worker:
            self.worker.requestInterruption()
            self.worker = None
        self.back.setEnabled(bool(self.history))
        self.up.setEnabled(self.folder != self.folder.parent)
        self.report = saved or None
        self.reload.setVisible(bool(saved))
        self.stop.setVisible(not saved)
        self.search.clear()
        self.path.setText(str(self.folder))
        self.path.setToolTip(str(self.folder))
        try:
            device = Path('/var') if self.folder in (Path('/'), Path('/usr')) and Path('/run/ostree-booted').exists() else self.folder
            stats = os.statvfs(device)
            self.meter.show()
            self.meter.setValue(round(1000 * (stats.f_blocks - stats.f_bavail) / max(1, stats.f_blocks)))
            self.capacity.setText(tr('%1 free of %2 on this drive').replace('%1', amount(stats.f_bavail * stats.f_frsize))
                                  .replace('%2', amount(stats.f_blocks * stats.f_frsize)))
        except OSError:
            self.capacity.setText('')
            self.meter.hide()
        self.populate()
        if saved:
            return
        work = Scan(self.folder, self)
        work.updated.connect(self.receive)
        work.failed.connect(self.failure)
        work.finished.connect(work.deleteLater)
        self.worker = work
        work.start()

    def receive(self, result):
        if self.sender() == self.worker:
            # A scan can run for minutes. Keep the viewport steady while the
            # user reads the list, even when the size ranking changes.
            bar = self.list.verticalScrollBar()
            offset = bar.value()
            first = self.list.indexAt(self.list.viewport().rect().topLeft())
            anchor = self.rows.rows[first.row()].path if offset and first.isValid() else None
            top = self.list.visualRect(first).top() if anchor else 0
            self.report = result
            if result.complete:
                self.stop.hide()
                self.reload.show()
                self.worker = None
            self.populate()
            if anchor:
                for index, item in enumerate(self.rows.rows):
                    if item.path == anchor:
                        rect = self.list.visualRect(self.rows.index(index))
                        offset = bar.value() + rect.top() - top
                        break
            bar.setValue(offset)

    def failure(self):
        if self.sender() == self.worker:
            self.worker = None
            self.stop.hide()
            self.reload.show()
            self.total.setText(tr('Could not read this folder'))
            self.status.setText(tr('Check permissions or choose another folder.'))

    def populate(self):
        report = self.report
        mode = self.tabs.currentIndex()
        self.hint.setText([tr('Largest first. Open a folder to see what’s inside.'),
                           tr('The 100 largest files in this folder and its subfolders.'),
                           tr('Review older downloads, large packages and old cache files. Check each item before moving it to Trash.')][mode])
        entries = []
        size = 0
        if not report:
            self.tabs.setTabText(2, tr('Cleanup ideas'))
        if report:
            size = report.size
            entries = (report.items, report.largest, report.suggestions)[mode]
            self.tabs.setTabText(2, tr('Cleanup ideas') + (f' ({len(report.suggestions)})' if report.suggestions else ''))
        query = self.search.text().casefold().strip()
        if query:
            entries = [item for item in entries if query in item.path.name.casefold()]
        previous = self.current()
        self.rows.change(entries, size, self.folder)
        if previous:
            for index, row in enumerate(entries):
                if row.path == previous.path:
                    self.list.setCurrentIndex(self.rows.index(index))
                    break
        self.selection()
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
        item = self.current()
        self.reveal.setEnabled(bool(item))
        self.explore.setEnabled(bool(item and item.folder))
        allowed = bool(item and can_trash(item, self.home, self.trash, self.protected))
        self.remove.setEnabled(allowed)
        self.remove.setToolTip('' if allowed else tr('Select a personal file or a folder with a complete size.'))

    def activate(self, index):
        item = self.current()
        if item and item.folder:
            self.open(item.path)
        elif item:
            self.show_file()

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
        self.history = [(path, None) for path, _ in self.history]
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
