"""Shared controls for the Files search and disk windows."""
from PySide6.QtCore import QAbstractTableModel, QMimeData, QModelIndex, QObject, QTimer, QUrl, Qt
from PySide6.QtGui import QIcon, QKeySequence
from PySide6.QtWidgets import QApplication, QPushButton, QStyle, QStyleOptionButton, QStylePainter, QTableView, QWidget

from .computer import tr


class FileWindow(QWidget):
    """Let the compositor resize first, then catch a stale Wayland configure."""
    def __init__(self):
        super().__init__()
        self._geometry_connection = self._handle = None
        self._fit = QTimer(self, singleShot=True, interval=150)
        self._fit.timeout.connect(self._fit_if_needed)

    def showEvent(self, event):
        super().showEvent(event)
        handle = self.windowHandle()
        if handle and handle is not self._handle:
            self._handle = handle
            handle.screenChanged.connect(self._watch)
            self._watch(self.screen())
        self._fit.start()

    def _watch(self, screen):
        if self._geometry_connection:
            QObject.disconnect(self._geometry_connection)
            self._geometry_connection = None
        if screen:
            self._geometry_connection = screen.availableGeometryChanged.connect(self._schedule_fit)
            self._fit.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule_fit()

    def _schedule_fit(self):
        if self.isVisible():
            self._fit.start()

    def _fit_if_needed(self):
        if not self.isVisible() or self.windowState() & (Qt.WindowMaximized | Qt.WindowFullScreen | Qt.WindowMinimized):
            return
        screen = self.screen()
        if not screen or not screen.availableGeometry().isValid():
            return
        area = screen.availableGeometry()
        frame = self.frameGeometry()
        width, height = self.width(), self.height()
        if frame.width() > area.width():
            width = max(self.minimumWidth(), area.width() - max(32, frame.width() - width))
        if frame.height() > area.height():
            height = max(self.minimumHeight(), area.height() - max(48, frame.height() - height))
        if width != self.width() or height != self.height():
            self.resize(width, height)


class FileRows(QAbstractTableModel):
    """Single-selection results. Subclasses supply the local path of each item."""
    item_flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled | Qt.ItemNeverHasChildren

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def flags(self, index):
        return self.item_flags if index.isValid() else Qt.NoItemFlags

    def supportedDragActions(self):
        return Qt.CopyAction

    def mimeTypes(self):
        return ['text/uri-list']

    def mimeData(self, indexes):
        # A drag supplies all cells of one row. Keep its one URL independent
        # of later search replies, tab changes and sorting.
        if not indexes or not indexes[0].isValid() or indexes[0].row() >= len(self.rows):
            return None
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(self.path_at(indexes[0]))])
        return data


class FileTable(QTableView):
    """Keep a visible selection in view as the available height shrinks."""

    def add_preview_action(self, menu, callback):
        preview = menu.addAction(QIcon.fromTheme('document-preview'), tr('Preview'), callback)
        preview.setShortcut(QKeySequence('Space'))
        preview.setShortcutContext(Qt.WidgetShortcut)
        preview.setAutoRepeat(False)
        self.addAction(preview)

    def add_copy_actions(self, menu):
        self.setSelectionBehavior(QTableView.SelectRows)
        self.setSelectionMode(QTableView.SingleSelection)
        self.setDragDropMode(QTableView.DragOnly)
        self.setDefaultDropAction(Qt.CopyAction)
        copy = menu.addAction(QIcon.fromTheme('edit-copy'), tr('Copy'), self.copy_item)
        copy.setShortcuts(QKeySequence.Copy)
        copy.setShortcutContext(Qt.WidgetShortcut)
        self.addAction(copy)
        path_action = menu.addAction(QIcon.fromTheme('edit-copy-path'), tr('Copy path'), self.copy_path)
        path_action.setShortcut(QKeySequence('Ctrl+Shift+C'))
        self.addAction(path_action)

    def copy_item(self):
        data = self.model().mimeData([self.currentIndex()])
        if data is not None:
            QApplication.clipboard().setMimeData(data)

    def copy_path(self):
        if self.currentIndex().isValid():
            QApplication.clipboard().setText(self.model().path_at(self.currentIndex()))

    def resizeEvent(self, event):
        index = self.currentIndex()
        old_height = event.oldSize().height()
        follow = False
        if index.isValid() and event.size().height() < old_height:
            row = self.visualRect(index)
            # Don't move the viewport if the user already scrolled away.
            follow = row.top() >= 0 and event.size().height() <= row.bottom() < old_height
        super().resizeEvent(event)
        if follow:
            self.scrollTo(index)


class FileButton(QPushButton):
    """Keep navigation reachable when the window is moved to a smaller display."""

    fallback = {
        'go-previous': QStyle.SP_ArrowBack,
        'go-next': QStyle.SP_ArrowForward,
        'go-up': QStyle.SP_ArrowUp,
        'user-home': QStyle.SP_DirHomeIcon,
        'drive-harddisk': QStyle.SP_DriveHDIcon,
        'view-refresh': QStyle.SP_BrowserReload,
        'document-preview': QStyle.SP_FileDialogContentsView,
    }

    def __init__(self, text, icon, callback):
        symbol = QIcon.fromTheme(icon)
        if icon in self.fallback and symbol.isNull():
            symbol = QApplication.style().standardIcon(self.fallback[icon])
        super().__init__(symbol, text)
        self.clicked.connect(callback)
        self.can_collapse = icon in self.fallback and not symbol.isNull()
        if self.can_collapse:
            self.setMinimumWidth(self.iconSize().width() + 24)
            self.setToolTip(text)

    def paintEvent(self, event):
        # Leave text and the accessible name intact. Changing text in resizeEvent
        # would change the layout's size hints while it was negotiating sizes.
        if not self.can_collapse or self.width() >= self.sizeHint().width():
            return super().paintEvent(event)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ''
        painter = QStylePainter(self)
        painter.drawControl(QStyle.CE_PushButton, option)
