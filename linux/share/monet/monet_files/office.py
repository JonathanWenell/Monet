"""Last resort for Office files that would otherwise inherit ZIP extraction."""
from pathlib import Path

from gi.repository import Gio, GioUnix, GLib

HANDLER = 'monet-office.desktop'


def desktop_entry(name):
    try:
        return GioUnix.DesktopAppInfo.new(name)
    except TypeError:  # PyGObject raises for a missing desktop entry.
        return None


def open_office(path):
    path = Path(path).absolute()
    if not path.is_file():
        return 2
    document = Gio.File.new_for_path(str(path))
    mime, uncertain = Gio.content_type_guess(path.name, None)
    if uncertain:
        try:
            mime = document.query_info('standard::content-type', Gio.FileQueryInfoFlags.NONE).get_content_type()
        except GLib.Error:
            return 2
    handler = desktop_entry(HANDLER)
    if not handler or mime not in (handler.get_supported_types() or ()):
        return 2

    # Ask for exact matches only. Reopening the URL through the default
    # dispatcher could select this helper again or fall back to an archiver.
    for app in Gio.AppInfo.get_recommended_for_type(mime):
        if app.get_id() in (HANDLER, 'monet-archive.desktop', 'org.kde.ark.desktop'):
            continue
        if app.supports_files() or app.supports_uris():
            try:
                if app.launch([document], None):
                    return 0
            except GLib.Error:
                continue
    return offer_office(mime)


def offer_office(mime):
    from PySide6.QtWidgets import QApplication, QMessageBox
    from .computer import tr

    _app = QApplication.instance() or QApplication(['monet-files'])
    dialog = QMessageBox()
    dialog.setWindowTitle(tr('Open office file'))
    if '.wordprocessingml.' in mime:
        dialog.setText(tr('LibreOffice Writer can open and edit documents on this PC.'))
    elif '.spreadsheetml.' in mime:
        dialog.setText(tr('LibreOffice Calc can open and edit spreadsheets on this PC.'))
    else:
        dialog.setText(tr('LibreOffice Impress can open and edit presentations on this PC.'))
    store = dialog.addButton(tr('View in Store'), QMessageBox.AcceptRole)
    dialog.addButton(QMessageBox.Cancel)
    dialog.exec()
    if dialog.clickedButton() is not store:
        return 0

    # Only the public app ID goes to the Store. Keep the document local.
    shop = desktop_entry('monet-store.desktop')
    try:
        if shop and shop.launch_uris(['appstream://org.libreoffice.LibreOffice'], None):
            return 0
    except GLib.Error:
        pass
    QMessageBox.warning(None, tr('Open office file'), tr('Could not open the Store.'))
    return 1
