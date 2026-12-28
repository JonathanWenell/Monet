"""Exercise the native folder watcher and Utilities' choice of download folder."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from tools.test import private_session

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "linux/share/plasma/plasmoids/org.monet.notch/contents/ui"
NATIVE = importlib.util.find_spec("PySide6") and any(
    Path("/usr").glob("lib*/qt6/qml/org/kde/private/desktopcontainment/folder/qmldir"))


@unittest.skipUnless(NATIVE, "requires the Plasma directory model and Qt")
class NotchDownloads(unittest.TestCase):
    def test_arrivals_replacements_and_removable_folders(self):
        with private_session() as env:
            child = subprocess.run([sys.executable, "-m", "tests.test_notch_downloads", "--fixture"],
                                   cwd=ROOT, env=env, capture_output=True, text=True, timeout=40)
        self.assertEqual(child.returncode, 0, child.stdout + child.stderr)

    @unittest.skipUnless(any(Path("/usr").glob("lib*/qt6/qml/org/kde/notificationmanager/qmldir")),
                         "requires KDE notifications")
    def test_progress_preserves_other_buttons_and_refreshes_the_size(self):
        with private_session() as env:
            child = subprocess.run([sys.executable, "-m", "tests.test_notch_downloads", "--cards"],
                                   cwd=ROOT, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(child.returncode, 0, child.stdout + child.stderr)


def cards():
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuick import QQuickView
    from PySide6.QtTest import QTest

    app = QGuiApplication([])
    view = QQuickView()
    errors = []
    view.engine().warnings.connect(lambda warnings: errors.extend(e.toString() for e in warnings))
    folder = tempfile.TemporaryDirectory()
    page = Path(folder.name) / "Test.qml"
    page.write_text('import QtQuick\nimport "' + UI.as_uri() + '''" as Monet
Monet.Downloads {
    width: 320; height: 300
    function i18n(s, a) { return s.replace("%1", a) }
    property string size: "1 B"
    property string name: "finished"
    property string opened: ""
    checking: false; directory: "file:///tmp/"; localPath: "Downloads"
    opener: ({busy: false, error: "", open: url => opened = url})
    feed: ({ready: true, recent: [
        { name: "new.part", url: "file:///tmp/new.part", partial: true, size: size },
        { name, url: "file:///tmp/" + name, partial: false, size: "10 B" }
    ]})
}''')
    view.setSource(QUrl.fromLocalFile(str(page)))
    assert view.status() == QQuickView.Ready, view.errors()
    view.show()
    QTest.qWait(50)
    root = view.rootObject()

    def find(label):
        pending = [root]
        while pending:
            item = pending.pop()
            if item.property("text") == label:
                return item
            pending.extend(item.childItems())
        raise AssertionError((label, errors))

    show = find("Show finished in Files")
    show.forceActiveFocus()
    root.setProperty("size", "2 B")
    QTest.qWait(20)
    assert find("Show finished in Files") is show and show.hasActiveFocus()
    find("Downloading · 2 B")
    root.setProperty("name", "replacement")
    QTest.qWait(20)
    find("Show replacement in Files").click()
    assert root.property("opened") == "file:///tmp/replacement"
    assert not errors, errors
    view.close()
    folder.cleanup()


def fixture():
    from PySide6.QtCore import QSettings, QStandardPaths, QUrl
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    sys.path.insert(0, str(ROOT / "linux/share/monet/utilities"))
    from pages import Downloads
    from window import Receiver, Window

    app = QApplication([])
    engine = QQmlApplicationEngine()
    warnings = []
    engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))

    def until(test):
        end = time.monotonic() + 6
        while not test() and time.monotonic() < end:
            QTest.qWait(25)
        assert test(), warnings

    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        folder = base / "Special %20 & # å"
        folder.mkdir()
        for i in range(20):
            path = folder / f"document {i}.txt"
            path.write_text("Saved")
            os.utime(path, (10 + i, 10 + i))
        (folder / "Empty.txt").touch()
        (folder / "Movie.mkv").touch()
        partial = folder / "Movie.abcd1234.mkv.part"
        partial.write_bytes(b"piece")
        (folder / "New folder").mkdir()
        (folder / ".hidden").touch()

        component = base / "Test.qml"
        component.write_text('import QtQuick\nimport "' + UI.as_uri() + '''" as Monet
Item {
    id: viewer
    property url directory
    property var rows: feed.recent
    property int completions: 0
    property bool observe: true
    property int updates: 0
    function reread() { feed.collect() }
    function tracking(name) { return feed.finishing.has(name) }
    Monet.DownloadFeed {
        id: feed
        directory: viewer.directory
        watchCompletions: viewer.observe
        onDownloadCompleted: viewer.completions++
        onRecentChanged: viewer.updates++
    }
}''')
        engine.setInitialProperties({"directory": QUrl.fromLocalFile(str(folder))})
        engine.load(QUrl.fromLocalFile(str(component)))
        assert engine.rootObjects(), warnings
        root = engine.rootObjects()[0]

        def rows():
            return root.property("rows").toVariant()

        until(lambda: len(rows()) == 12)
        names = [r["name"] for r in rows()]
        assert "Empty.txt" in names and "Movie.mkv" not in names, names
        assert [r["name"] for r in rows() if r["partial"]] == [partial.name]
        assert names[-1] == "document 10.txt" and "New folder" not in names, names
        assert root.property("completions") == 0
        partial.replace(folder / "Movie.mkv")
        until(lambda: any(r["name"] == "Movie.mkv" and not r["partial"] for r in rows()))
        assert not any(r["partial"] for r in rows())
        assert root.property("completions") == 1
        (folder / "unrelated.txt").write_text("New file")
        until(lambda: any(r["name"] == "unrelated.txt" for r in rows()))
        assert root.property("completions") == 1
        # A completion outside the visible dozen still matters to the companion.
        updates = root.property("updates")
        root.reread()
        assert root.property("updates") == updates
        older = base / "older.zip.part"
        older.write_bytes(b"partial")
        os.utime(older, (1, 1))
        older = older.rename(folder / older.name)
        until(lambda: root.tracking("older.zip"))
        older.rename(folder / "older.zip")
        until(lambda: root.property("completions") == 2)
        assert root.property("updates") == updates
        root.setProperty("observe", False)
        # A newer empty placeholder may have its partial beyond the visible dozen.
        late = base / "late.txt.part"
        late.write_bytes(b"partial")
        os.utime(late, (2, 2))
        (folder / "late.txt").touch()
        until(lambda: any(r["name"] == "late.txt" for r in rows()))
        late.rename(folder / late.name)
        until(lambda: all(r["name"] != "late.txt" for r in rows()))
        archive = folder / "archive.zip.crdownload"
        archive.write_text("Archive")
        until(lambda: any(r["partial"] for r in rows()))
        archive.rename(folder / "archive.zip")
        until(lambda: any(r["name"] == "archive.zip" for r in rows()))
        assert root.property("completions") == 2
        other = base / "Reconnected #2"
        other.mkdir()
        file = other / "Photo #12 %2F.png"
        file.touch()
        root.setProperty("directory", QUrl.fromLocalFile(str(other)))
        until(lambda: [r["name"] for r in rows()] == [file.name])
        assert QUrl(rows()[0]["url"]).toLocalFile() == str(file)
        assert not warnings, warnings

        # A running Utilities window keeps its current page and focus. Adding
        # again is idempotent and the shelf stores the exact local path.
        window = Window("/usr/libexec")
        receiver = Receiver(window)
        previous = window.stack.currentWidget()
        address = file.as_uri()
        assert receiver.AddToShelf(address) and receiver.AddToShelf(address)
        assert window.pages["shelf"].files.paths() == [str(file)]
        assert window.stack.currentWidget() == previous and not window.isVisible()
        for invalid in ("https://example.org/file", "file://host/tmp/remote", (base / "missing").as_uri()):
            assert not receiver.AddToShelf(invalid)
        receiver.idle.stop()

        conf = QSettings(str(base / "prefs.ini"), QSettings.IniFormat)
        conf.setValue("downloads", str(other))
        page = Downloads(conf)
        page.show()
        until(lambda: page.view.isVisible())
        assert page.model.filePath(page.view.rootIndex()) == str(other)
        file.unlink()
        other.rmdir()
        until(lambda: page.view.isHidden() and page.unavailable.isVisible())
        assert conf.value("downloads") == str(other)
        other.mkdir()
        until(lambda: page.view.isVisible() and page.model.filePath(page.view.rootIndex()) == str(other))
        page.reset_folder()
        assert not conf.contains("downloads")
        assert page.path.text() == QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        page.close()
        assert not page.folder_watch.directories()


if __name__ == "__main__":
    if "--cards" in sys.argv:
        cards()
    elif "--fixture" in sys.argv:
        fixture()
    else:
        unittest.main()
