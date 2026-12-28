"""Find by name in a local folder, then reveal a result in Files."""
import errno
from operator import itemgetter
from pathlib import Path
import socket
import subprocess
import sys
from threading import BoundedSemaphore, Event, Thread
import time
from typing import NamedTuple

from PySide6.QtCore import (QDateTime, QLocale, QModelIndex, QSignalBlocker, QSize, QSocketNotifier,
                            QStandardPaths, QTimer, Qt)
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMenu, QStyle, QVBoxLayout)

from .computer import PIN_ICON, pinned_folders, places_file
from .controls import FileButton, FileRows, FileTable, FileWindow
from .find import FIRST_PAGE, SCAN_SECONDS, folded, matches_name
from .navigation import read_places
from .strings import tr


class Search(Thread):
    """Keep process I/O, decoding and reaping away from the window. A disk
    read can outlive a kill request. Only the current reader is consulted."""
    slots = BoundedSemaphore(3)
    timeout = SCAN_SECONDS + 2
    script = Path(__file__).with_name('find.py')

    def __init__(self, path, query, recursive, kind):
        super().__init__(daemon=True)
        self.request = (str(path), query, recursive, kind)
        self.stop = Event()
        self.active = time.monotonic()
        self.child = self.preview = self.state = self.error = None
        self.rows = []
        # A byte announces a preview, EOF announces completion. The window
        # can close its end immediately, even during a blocked read.
        self.events, self.notify = socket.socketpair()
        self.events.setblocking(False)

    def cancel(self):
        self.stop.set()
        child = self.child
        if child is not None:
            child.kill()

    def run(self):
        with self.notify:
            if not self.slots.acquire(timeout=.25):
                return
            try:
                self.read()
                if (self.error in (errno.EINTR, errno.EAGAIN, errno.ETIMEDOUT, errno.EIO)
                        and not self.stop.wait(.25)):
                    self.read()
            except (OSError, ValueError):
                pass  # No completion record. Offer Retry, never commit partial data.
            finally:
                self.slots.release()

    def read(self):
        if self.stop.is_set():
            return
        import json
        request = json.dumps(self.request).encode()
        # This isolated helper uses only the standard library and Files.
        command = [sys.executable, '-I', '-S', str(self.script)]
        self.error = None
        rows, state = [], None
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as child:
            self.child = child
            if self.stop.is_set():
                child.kill()
                return
            child.stdin.write(request)
            child.stdin.close()
            last_yield = time.monotonic()
            for line in child.stdout:
                tag, value = json.loads(line)
                self.active = time.monotonic()
                if tag == 'rows':
                    rows.extend(value)
                    # Hand the interpreter back to Qt between bursts of
                    # cached data, even when the pipe is always readable.
                    if self.active - last_yield >= .002:
                        if self.stop.wait(.00025):
                            return
                        last_yield = self.active
                elif tag == 'preview':
                    self.preview = value
                    self.notify.send(b'p')
                elif tag == 'done':
                    state = value
                elif tag == 'error':
                    self.error = value
        if child.returncode == 0 and state in ('done', 'limit', 'partial', 'empty'):
            self.rows, self.state = rows, state


class View(NamedTuple):
    folder: Path
    query: str
    kind: int
    recursive: bool
    sort_column: int
    descending: bool
    selected: str
    scroll: int
    picked: bool


class Matches(FileRows):
    """Keep the worker's compact rows. Only format the cells Qt asks for."""
    display, icon, tooltip, path = Qt.DisplayRole, Qt.DecorationRole, Qt.ToolTipRole, Qt.UserRole

    def __init__(self, view):
        super().__init__(view)
        self.locale = QLocale()
        self.headers = [tr('Name'), tr('Location'), tr('Size'), tr('Modified')]
        self.here = tr('This folder')
        self.folder = QIcon.fromTheme('folder', view.style().standardIcon(QStyle.SP_DirIcon))
        self.document = QIcon.fromTheme('text-x-generic', view.style().standardIcon(QStyle.SP_FileIcon))
        self.rows = []

    def replace(self, root, rows):
        self.beginResetModel()
        self.root, self.rows = root, rows
        self.endResetModel()

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def path_at(self, index):
        return index.data(self.path)[0]

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == self.display and orientation == Qt.Horizontal:
            return self.headers[section]

    def data(self, index, role=Qt.DisplayRole):
        # Qt queries a range of unneeded roles for each visible cell.
        if role not in (self.display, self.icon, self.tooltip, self.path):
            return
        if not index.isValid():
            return
        name, parent, directory, size, modified, _, _ = self.rows[index.row()]
        column = index.column()
        if role == self.display:
            if column == 0:
                return name
            if column == 1:
                return parent or self.here
            if column == 2:
                return '' if directory else self.locale.formattedDataSize(size, 1, QLocale.DataSizeSIFormat)
            date = QDateTime.fromMSecsSinceEpoch(modified // 1000000)
            return self.locale.toString(date, QLocale.ShortFormat)
        if role == self.icon and column == 0:
            return self.folder if directory else self.document
        if role == self.tooltip and column < 2:
            from html import escape
            return '<qt>' + escape(name if column == 0 else str(self.root / parent)) + '</qt>'
        if role == self.path:
            return str(self.root / parent / name), directory


class Places(QComboBox):
    def __init__(self):
        super().__init__()
        self.addItem(QIcon.fromTheme('folder'), '')
        self.snapshot = None
        self.positions = {}
        self.omitted = None

    def set_folder(self, path):
        # Row zero always shows the current path. Keep the remaining model
        # across visits and omit only the duplicate of the current folder.
        self.setCurrentIndex(0)
        self.setItemText(0, str(path))
        self.setItemData(0, str(path))
        self.setToolTip(str(path))
        if self.omitted:
            self.model().insertRow(*self.omitted)
            self.omitted = None
        index = self.positions.get(path)
        if index is not None:
            self.omitted = index, self.model().takeRow(index)

    def prepare_choices(self):
        # Only read the local bookmark file when choosing a location. Never
        # stat its targets, which may be on disconnected drives.
        try:
            data, _ = read_places(places_file())
        except (OSError, ValueError):
            data = b''
        defaults = (QStandardPaths.HomeLocation, QStandardPaths.DownloadLocation, QStandardPaths.DocumentsLocation,
                    QStandardPaths.DesktopLocation, QStandardPaths.PicturesLocation)
        paths = tuple(QStandardPaths.writableLocation(key) for key in defaults)
        if self.snapshot == (data, paths):
            return
        self.omitted = None
        self.positions.clear()
        self.model().removeRows(1, self.count() - 1)
        for key, path in zip(defaults, paths):
            if path and Path(path) not in self.positions:
                self.positions[Path(path)] = self.count()
                self.addItem(self.itemIcon(0), QStandardPaths.displayName(key), path)
        if data:
            pin = QIcon.fromTheme(PIN_ICON)
            for name, folder, _ in pinned_folders(data, self.positions):
                self.positions[folder] = self.count()
                self.addItem(pin, name, str(folder))
        self.snapshot = data, paths
        self.set_folder(Path(self.itemData(0)))

    def showPopup(self):
        self.prepare_choices()
        super().showPopup()

    def focusInEvent(self, event):
        # Keyboard and accessibility navigation can select a row without
        # opening a popup. Do not reread the file on every keystroke.
        if event.reason() != Qt.PopupFocusReason:
            self.prepare_choices()
        super().focusInEvent(event)

    def wheelEvent(self, event):
        if not self.hasFocus():
            self.prepare_choices()
        super().wheelEvent(event)

    def initStyleOption(self, option):
        super().initStyleOption(option)
        if self.currentIndex() == 0:
            area = self.style().subControlRect(QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, self)
            icon = 0 if option.currentIcon.isNull() else option.iconSize.width() + 4
            option.currentText = option.fontMetrics.elidedText(option.currentText, Qt.ElideLeft,
                                                               max(0, area.width() - icon - 4))


class Results(FileTable):
    """Make room for metadata while retaining the user's preferred Name width."""
    preferred = 280
    adjusting = False

    def section_changed(self, column, old, size):
        if self.adjusting:
            return
        if column == 0:
            self.preferred = size
        elif column in (2, 3):
            self.fit_name()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_name()

    def fit_name(self):
        if self.adjusting:
            return
        self.adjusting = True
        try:
            available = self.viewport().width() - self.columnWidth(2) - self.columnWidth(3)
            minimum = self.horizontalHeader().minimumSectionSize()
            self.setColumnWidth(0, max(minimum, min(self.preferred, available - minimum)))
        finally:
            self.adjusting = False


class Find(FileWindow):
    def __init__(self, path):
        super().__init__()
        self.setWindowTitle(tr('Find files'))
        self.setWindowIcon(QIcon.fromTheme('system-search'))
        self.resize(860, 510)
        self.history = []
        self.future = []
        self.sort_column = -1
        self.descending = False
        self.restore = None
        self.focus_when_ready = False
        self.rows = []
        self.worker = None
        self.picked = False
        self.recent = None
        self.refinement = None
        self.refine_timer = QTimer(self, singleShot=True)
        self.refine_timer.timeout.connect(self.refine)
        self.ready = None
        self.watchdog = QTimer(self, singleShot=True)
        self.watchdog.timeout.connect(self.check_timeout)
        self.delay = QTimer(self, singleShot=True)
        self.delay.timeout.connect(self.start)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        def row():
            line = QHBoxLayout()
            layout.addLayout(line)
            return line

        def button(line, name, icon, action):
            control = FileButton(name, icon, action)
            line.addWidget(control)
            return control

        nav = row()
        self.back = button(nav, tr('Back'), 'go-previous', self.previous)
        self.forward = button(nav, tr('Forward'), 'go-next', self.next_folder)
        self.up = button(nav, tr('Up'), 'go-up', lambda: self.go(self.path.parent))
        self.places = Places()
        self.places.setMinimumWidth(128)
        self.places.setAccessibleName(tr('Search in'))
        self.places.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.places.activated.connect(lambda i: self.go(Path(self.places.itemData(i))))
        nav.addWidget(self.places, 1)
        button(nav, tr('Choose folder…'), 'folder-open', self.browse)
        line = row()
        self.query = QLineEdit()
        self.query.setPlaceholderText(tr('File or folder name'))
        self.query.setAccessibleName(self.query.placeholderText())
        self.query.setClearButtonEnabled(True)
        self.query.setMaxLength(256)
        self.query.textChanged.connect(lambda: self.refresh(typing=True))
        self.query.returnPressed.connect(self.enter)
        line.addWidget(self.query, 1)
        self.kind = QComboBox()
        self.kind.setAccessibleName(tr('File type'))
        for key, label in [('all', tr('All items')), ('files', tr('Files')), ('folders', tr('Folders')),
                           ('Documents', tr('Documents')), ('Images', tr('Images')), ('Videos', tr('Videos')),
                           ('Music', tr('Music')), ('Archives', tr('Archives')), ('Applications', tr('Applications'))]:
            self.kind.addItem(label, key)
        self.kind.currentIndexChanged.connect(lambda: self.refresh(filtering=True))
        line.addWidget(self.kind)
        self.deep = QCheckBox(tr('Include subfolders'))
        self.deep.setChecked(True)
        self.deep.toggled.connect(lambda: self.refresh(filtering=True))
        line.addWidget(self.deep)
        self.results = Results()
        self.matches = Matches(self.results)
        self.results.setModel(self.matches)
        self.results.setTabKeyNavigation(False)
        self.results.setShowGrid(False)
        self.results.setWordWrap(False)
        self.results.verticalHeader().hide()
        self.results.verticalHeader().setDefaultSectionSize(max(32, self.fontMetrics().height() + 10))
        self.results.setAlternatingRowColors(True)
        self.results.setIconSize(QSize(20, 20))
        self.results.setTextElideMode(Qt.ElideMiddle)
        header = self.results.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setResizeContentsPrecision(24)
        header.setStretchLastSection(False)
        header.setSectionsClickable(True)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setMinimumSectionSize(88)
        header.sectionClicked.connect(self.sort_by)
        self.results.setColumnWidth(0, self.results.preferred)
        header.sectionResized.connect(self.results.section_changed)
        self.results.activated.connect(self.activate)
        self.results.selectionModel().currentChanged.connect(self.pick)
        self.results.clicked.connect(self.pick)
        layout.addWidget(self.results, 1)
        footer = row()
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        self.retry = button(footer, tr('Retry'), 'view-refresh', self.reload)
        self.retry.hide()
        self.inside = button(footer, tr('Search here'), 'system-search', self.inside_folder)
        self.reveal = button(footer, tr('Show in Files'), 'system-file-manager', self.show_item)
        self.menu = QMenu(self.results)
        self.menu.addAction(self.reveal.icon(), self.reveal.text(), self.reveal.click)
        self.results.add_preview_action(self.menu, self.preview)
        self.search_action = self.menu.addAction(self.inside.icon(), self.inside.text(), self.inside.click)
        self.menu.addSeparator()
        self.results.add_copy_actions(self.menu)
        self.results.setContextMenuPolicy(Qt.CustomContextMenu)
        self.results.customContextMenuRequested.connect(self.context_menu)
        QShortcut(QKeySequence.Find, self, activated=self.focus_query)
        QShortcut(QKeySequence('Down'), self.query, activated=self.enter, context=Qt.WidgetShortcut)
        QShortcut(QKeySequence('Alt+Up'), self, activated=self.up.click)
        QShortcut(QKeySequence.Back, self, activated=self.back.click)
        QShortcut(QKeySequence.Forward, self, activated=self.forward.click)
        QShortcut(QKeySequence.Refresh, self, activated=self.reload)
        QShortcut(QKeySequence('Escape'), self, activated=self.close)
        self.go(path, remember=False)
        self.setTabOrder(self.query, self.results)

    def focus_query(self):
        self.query.setFocus()
        self.query.selectAll()

    def browse(self):
        folder = QFileDialog.getExistingDirectory(self, tr('Search in'), str(self.path))
        if folder:
            self.go(Path(folder))

    def selected_path(self):
        index = self.results.currentIndex()
        return index.data(Qt.UserRole)[0] if index.isValid() else ''

    def view(self):
        if self.restore and not self.rows:
            # A second Back, Forward or Refresh can arrive before the first
            # scan finishes. Preserve the destination's selection in history.
            return self.restore._replace(sort_column=self.sort_column, descending=self.descending)
        return View(self.path, self.query.text(), self.kind.currentIndex(), self.deep.isChecked(),
                    self.sort_column, self.descending, self.selected_path(), self.results.verticalScrollBar().value(),
                    self.picked)

    def previous(self):
        if self.history:
            self.future.append(self.view())
            view = self.history.pop()
            self.go(view.folder, remember=False, restore=view)

    def next_folder(self):
        if self.future:
            self.history.append(self.view())
            view = self.future.pop()
            self.go(view.folder, remember=False, restore=view)

    def go(self, path, remember=True, restore=None):
        if remember and self.path == path:
            return
        if remember:
            self.history.append(self.view())
            self.future.clear()
        self.path = path
        if restore:
            with QSignalBlocker(self.query), QSignalBlocker(self.kind), QSignalBlocker(self.deep):
                self.query.setText(restore.query)
                self.kind.setCurrentIndex(restore.kind)
                self.deep.setChecked(restore.recursive)
            self.sort_column, self.descending = restore.sort_column, restore.descending
            self.update_header()
        self.up.setEnabled(path != path.parent)
        self.back.setEnabled(bool(self.history))
        self.forward.setEnabled(bool(self.future))
        self.places.set_folder(path)
        self.refresh()
        self.restore = restore
        self.focus_query()

    def reload(self):
        view = self.view()
        self.refresh()
        self.restore = view

    def refresh(self, *, typing=False, filtering=False):
        self.menu.hide()
        self.delay.stop()
        self.detach(cancel=True)
        self.retry.hide()
        self.inside.show()
        self.reveal.show()
        self.stop_refining()
        words = folded(self.query.text()).split()
        if not (typing or filtering) or not words:
            self.recent = None
        selected = None
        if self.recent and self.picked:
            selected = self.view(), self.matches.rows[self.results.currentIndex().row()]
        self.restore = None
        self.focus_when_ready = False
        self.rows = []
        self.picked = False
        self.matches.replace(self.path, [])
        self.selection()
        if words:
            self.status.setText(tr('Searching this folder…'))
            self.delay.start(200 if typing else 0)
            if self.recent:
                previous, rows = self.recent
                if all(any(old in word for word in words) for old in previous):
                    self.refinement = self.filter_recent(rows, words, selected)
                    self.refine()
        else:
            self.status.setText(tr('Type a name to search this folder.'))

    def stop_refining(self):
        self.refine_timer.stop()
        self.refinement = None

    def refine(self):
        if self.refinement is not None and next(self.refinement, False):
            self.refine_timer.start()
        else:
            self.refinement = None

    def filter_recent(self, rows, words, selected):
        # A provisional first page only. Keep the disk scan, even for an
        # exact match, so new and renamed files and changed sizes show up.
        recursive, kind = self.deep.isChecked(), self.kind.currentData()

        def matches(row):
            return (recursive or not row[1]) and matches_name(row[0], row[2], words, kind)

        page = []
        deadline = time.monotonic() + 0.002
        for i, row in enumerate(rows):
            if i % 128 == 0 and time.monotonic() >= deadline:
                yield True
                deadline = time.monotonic() + 0.002
            if matches(row):
                page.append(row)
                if len(page) == FIRST_PAGE:
                    break
        # A match below the first 200 still belongs in the temporary
        # selection. Compare the parent too, since names can be repeated.
        restore = None
        if selected:
            restore, chosen = selected
            if matches(chosen) and not any(row[:2] == chosen[:2] for row in page):
                if len(page) == FIRST_PAGE:
                    page.pop()
                page.append(chosen)
        if page:
            self.rows = page
            self.populate(restore, reveal=True)
            self.focus_results()

    def detach(self, *, cancel=False):
        self.watchdog.stop()
        if self.ready:
            self.ready.setEnabled(False)
            self.ready.deleteLater()
            self.ready = None
        if self.worker:
            if cancel:
                self.worker.cancel()
            self.worker.events.close()
            self.worker = None

    def start(self):
        self.delay.stop()
        try:
            self.worker = Search(self.path, self.query.text(), self.deep.isChecked(), self.kind.currentData())
            self.ready = QSocketNotifier(self.worker.events.fileno(), QSocketNotifier.Read, self)
            self.ready.activated.connect(self.receive)
            self.worker.start()
        except (OSError, RuntimeError):
            if self.worker:
                self.worker.notify.close()
            self.detach(cancel=True)
            self.failure()
            return
        self.watchdog.start(self.worker.timeout * 1000)

    def check_timeout(self):
        worker = self.worker
        if not worker:
            return
        remaining = worker.timeout - (time.monotonic() - worker.active)
        if not worker.is_alive():
            self.receive()
        elif remaining > 0:
            self.watchdog.start(max(1, round(remaining * 1000)))
        else:
            self.detach(cancel=True)
            self.failure()

    def receive(self):
        worker = self.worker
        if not worker:
            return
        try:
            preview = worker.events.recv(16)
        except BlockingIOError:
            return
        if not preview or not worker.is_alive():
            self.detach()
            if worker.state is None:
                self.failure(worker.error)
            else:
                self.complete(worker.rows, worker.state)
        elif worker.preview and not self.rows and not (self.restore and (self.restore.selected or self.restore.scroll)):
            # Only a final snapshot can restore a position from history.
            self.stop_refining()
            self.rows = worker.preview
            self.populate()
            self.focus_results()

    def failure(self, error=None):
        self.stop_refining()
        self.worker = self.recent = None
        self.rows = []
        self.populate()
        self.inside.hide()
        self.reveal.hide()
        if error in (errno.ENODEV, errno.ENXIO):
            self.status.setText(tr('The drive is unavailable. Reconnect it and try again.'))
        elif error in (errno.ENOENT, errno.ENOTDIR, errno.EPERM, errno.EACCES, errno.ESTALE):
            self.status.setText(tr("Couldn't search this folder. Check that it is available and readable."))
        else:
            self.status.setText(tr('Could not search this folder.'))
        self.retry.show()

    def focus_results(self):
        if self.focus_when_ready and self.rows and self.query.hasFocus():
            self.results.setFocus()
        self.focus_when_ready = False

    def complete(self, rows, state):
        self.stop_refining()
        restore = self.restore
        picked = self.picked
        if self.rows and picked:
            restore = self.view()
        elif self.rows and self.results.verticalScrollBar().value():
            # Scrolling the preview without clicking shouldn't make the
            # automatic highlight jump into view when the scan finishes.
            restore = self.view()._replace(selected='')
        self.rows = rows
        self.populate(restore, reveal=picked)
        self.recent = (folded(self.query.text()).split(), self.matches.rows) if rows else None
        self.restore = None
        self.focus_results()
        count = tr('Results') + ' · ' + str(len(rows)) if rows else tr('No matches')
        if state == 'limit':
            count += ' · ' + tr('Search limit reached. Try a smaller folder or a longer name.')
        elif state == 'partial':
            count += ' · ' + tr('Some folders could not be read.')
            self.retry.show()
        self.status.setText(count)

    def update_header(self):
        header = self.results.horizontalHeader()
        header.setSortIndicatorShown(self.sort_column >= 0)
        header.setSortIndicator(self.sort_column, Qt.DescendingOrder if self.descending else Qt.AscendingOrder)

    def sort_by(self, column):
        # A third click restores nearby matches first. Sort only this snapshot.
        first_descending = column in (2, 3)
        if self.sort_column != column:
            self.sort_column, self.descending = column, first_descending
        elif self.descending == first_descending:
            self.descending = not self.descending
        else:
            self.sort_column, self.descending = -1, False
        self.update_header()
        if self.rows:
            self.populate(self.view() if self.picked else None, reveal=True)
            if self.recent and not self.worker and not self.delay.isActive():
                self.recent = (self.recent[0], self.matches.rows)

    def ordered(self):
        # The worker sends name, location, folder flag, size, modified time
        # and two natural sort ranks. Python's stable sort keeps ties nearby.
        if self.sort_column == -1:
            return self.rows
        if self.sort_column == 2:
            files = sorted((row for row in self.rows if not row[2]), key=itemgetter(3), reverse=self.descending)
            return files + [row for row in self.rows if row[2]]
        return sorted(self.rows, key=itemgetter((5, 6, 3, 4)[self.sort_column]), reverse=self.descending)

    def populate(self, restore=None, *, reveal=False):
        menu_target = self.results.currentIndex().data(Qt.UserRole) if self.menu.isVisible() else None
        rows = self.ordered()
        self.matches.replace(self.path, rows)
        self.selection()
        self.picked = False
        if not rows:
            self.menu.hide()
            return
        selected = None
        if restore and restore.selected:
            path = Path(restore.selected)
            name = path.name
            parent = str(path.parent.relative_to(self.path)) if path.parent != self.path else ''
            selected = next((i for i, row in enumerate(rows) if row[0] == name and row[1] == parent), None)
        index = self.matches.index(selected or 0, 0)
        # A fresh scan may remove the item under an open context menu.
        # Never let the next click act on the replacement selection.
        if menu_target and index.data(Qt.UserRole) != menu_target:
            self.menu.hide()
        self.results.setCurrentIndex(index)
        self.results.doItemsLayout()
        self.results.verticalScrollBar().setValue(restore.scroll if restore else 0)
        self.picked = selected is not None and restore.picked
        if reveal:
            self.results.scrollTo(index)

    def context_menu(self, point):
        index = self.results.indexAt(point)
        if index.isValid():
            self.results.setCurrentIndex(index)
            self.picked = True
            self.search_action.setVisible(self.inside.isEnabled())
            self.menu.popup(self.results.viewport().mapToGlobal(point))

    def preview(self):
        if path := self.selected_path():
            from .preview import show
            self.picked = True
            show(path, parent=self)
            self.results.setFocus(Qt.OtherFocusReason)

    def pick(self):
        self.picked = self.results.currentIndex().isValid()
        self.selection()

    def selection(self):
        index = self.results.currentIndex()
        self.inside.setEnabled(index.isValid() and index.data(Qt.UserRole)[1])
        self.reveal.setEnabled(index.isValid())

    def inside_folder(self):
        self.go(Path(self.selected_path()))

    def enter(self):
        self.focus_when_ready = True
        if self.delay.isActive():
            self.start()
        if self.results.currentIndex().isValid():
            self.focus_results()

    def activate(self, index):
        if index.isValid():
            self.results.setCurrentIndex(index)
            self.show_item(open_folder=index.data(Qt.UserRole)[1])

    def show_item(self, *, open_folder=False):
        filename = self.selected_path()
        if not filename:
            return
        try:
            subprocess.Popen(['dolphin', *([] if open_folder else ['--select']), filename], start_new_session=True)
        except OSError:
            self.status.setText(tr('Could not open Files.'))

    def closeEvent(self, event):
        self.stop_refining()
        self.recent = None
        self.delay.stop()
        self.detach(cancel=True)
        super().closeEvent(event)


def show(target=None):
    app = QApplication.instance() or QApplication(['monet-files'])
    window = Find(Path(target).absolute() if target else Path.home())
    window.show()
    return app.exec()
