"""Exercise Downloads, the toolbar and optional drive navigation in disposable Files."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.test import private_session, stop
from tests.native_archive_session import desktop
from tests.native_accessibility import accessibility_bus
from tests.test_files_navigation import places, repair_downloads, details_layout
from monet_files.computer import refresh


def wait(check, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(.04)
    raise AssertionError('Native Files navigation did not finish')


def check_explorer(home, config, find, window, output, reopen, custom):
    """Switch the running desktop window in both directions without changing the open folder."""
    def key(*args):
        subprocess.run(['xdotool', *args], check=True)

    def click(label):
        box = wait(lambda: find(label))
        key('mousemove', str(box.x + box.width // 2), str(box.y + box.height // 2), 'click', '1')

    def click_places():
        # Exercise the actual sidebar mouse handler while Explorer is active.
        # The first item's accessible rectangle may include a section header.
        for label, marker in [('Desktop', 'desktop-only.txt'), ('Downloads', 'download-only.txt')]:
            box = wait(lambda: find(label, 'list item'))
            pane = wait(lambda: find('Places', 'panel'))
            assert pane.x <= box.x < pane.x + pane.width, (label, pane, box)
            key('mousemove', str(box.x + box.width // 2), str(box.y + box.height * 3 // 4), 'click', '1')
            wait(lambda: find(marker, 'list item'))

    def capture(name):
        time.sleep(.35)
        subprocess.run([sys.executable, '-c',
            'from PySide6.QtGui import QGuiApplication;import sys;a=QGuiApplication([]);'
            'assert a.primaryScreen().grabWindow(int(sys.argv[1])).save(sys.argv[2])',
            window, str(output / name)], check=True)

    key('windowsize', '--sync', window, '1010', '690')
    if custom:
        # This profile only has a main toolbar. Qt's temporary hamburger
        # popup is outside the accessible widget tree. Reach Layout via
        # the keyboard, above Panels, Configure, Help and More.
        click('Open Menu')
        key('key', '--delay', '90', 'End', 'Up', 'Up', 'Up', 'Up', 'Right', 'End', 'Return')
    else:
        wait(lambda: find('Go to', 'button'))
        click('Layout')
        click('Windows Explorer')
    wait(lambda: find('Search Downloads'))
    assert 'ExplorerLayout=true' in (config / 'dolphinrc').read_text()
    assert find('download-only.txt') and (find('Sort By') or find('Sort'))
    assert find('Places', 'panel') and not find('Folders', 'panel')
    capture('explorer.png')
    click_places()
    key('windowsize', '--sync', window, '604', '510')
    capture('explorer-narrow.png')
    assert find('Search Downloads') and find('Open Menu') and find('Layout')
    key('windowsize', window, '720', '530')
    capture('explorer-small.png')
    sidebar = wait(lambda: find('Places', 'panel'))
    assert sidebar.width <= 180 and sidebar.height > 300, sidebar
    key('key', 'F7')
    tree = wait(lambda: find('Folders', 'panel'))
    assert not find('Places', 'panel') and tree.height > 300, tree
    # A container resize used to override the tree's scroll settings.
    # Long names should elide without adding a horizontal scrollbar.
    key('windowsize', '--sync', window, '680', '530')
    capture('explorer-tree.png')
    tree = wait(lambda: find('Folders', 'panel'))
    row = wait(lambda: find('Travel photographs and documents from past summers'))
    assert tree.x <= row.x and row.x + row.width <= tree.x + tree.width, (tree, row)
    key('windowsize', '--sync', window, '720', '530')
    key('key', 'F7')
    wait(lambda: find('Places', 'panel') and not find('Folders', 'panel'))
    add = wait(lambda: find('Open a new tab'))
    click('Open a new tab')
    wait(lambda: (tab := find('Open a new tab')) and tab.x > add.x and find('Search Downloads'))
    capture('explorer-tabs.png')
    key('key', 'ctrl+w')
    wait(lambda: find('download-only.txt'))
    window = reopen(home / 'Downloads')
    wait(lambda: find('Search Downloads'))
    assert find('Places', 'panel') and not find('Folders', 'panel')
    key('windowsize', window, '1010', '690')
    capture('explorer-reopened.png')
    click_places()
    (home / 'Downloads/Designs/scoped-result.txt').write_text('inside')
    (home / 'Desktop/scoped-unrelated.txt').write_text('outside')
    key('key', 'ctrl+f')
    key('type', 'discard this')
    key('key', 'Escape')
    key('key', 'ctrl+f')
    key('type', 'scoped-')
    key('key', 'Return')
    wait(lambda: find('scoped-result.txt'))
    assert not find('scoped-unrelated.txt') and not find('download-only.txt')
    key('key', 'alt+Left')
    wait(lambda: find('Search Downloads'))
    click('Layout')
    if custom:
        key('key', 'Home', 'Return')
        wait(lambda: find('Personal toolbar', 'tool bar'))
        wait(lambda: not find('Files', 'tool bar'))
    else:
        click('Monet')
        wait(lambda: find('Go to', 'button'))
    assert not find('Search Downloads') and wait(lambda: find('download-only.txt'))
    assert 'ExplorerLayout=false' in (config / 'dolphinrc').read_text()
    capture('monet-restored.png')
    return window


def check_toolbar(home, bookmark, find, window):
    """Use only the disposable desktop. Pin the current folder, not its selected child."""
    def key(*args):
        subprocess.run(['xdotool', *args], check=True)

    def click(label, role):
        box = wait(lambda: find(label, role))
        key('mousemove', str(box.x + box.width // 2), str(box.y + box.height // 2), 'click', '1')

    folder = home / 'Downloads/Designs'
    (folder / 'Selected').mkdir()
    (folder / 'one.txt').write_text('one')
    (folder / 'two.txt').write_text('two')
    key('windowsize', window, '760', '580')
    key('key', 'ctrl+l')
    key('type', str(folder))
    key('key', 'Return')
    wait(lambda: find('one.txt') and find('two.txt'))
    up = wait(lambda: find('Up', 'push button menu'))
    assert up.y < find('Add to Places', 'button').y
    key('key', 'Home')
    def bookmarks():
        return [entry.get('href', '').rstrip('/') for entry in ET.parse(bookmark).findall('bookmark')]
    click('Add to Places', 'button')
    wait(lambda: folder.as_uri() in bookmarks())
    click('Add to Places', 'button')
    click('Filter', 'check box')
    key('type', 'one')
    wait(lambda: find('one.txt') and not find('two.txt'))
    click('Filter', 'check box')
    wait(lambda: find('two.txt'))
    assert bookmarks().count(folder.as_uri()) == 1
    assert (folder / 'Selected').as_uri() not in bookmarks()
    assert find('Folders', 'check box')
    # A pinned folder no longer shows Downloads in the breadcrumb. The
    # arrow on Up still offers it, and Back must return to the same folder.
    key('mousemove', str(up.x + up.width - 5), str(up.y + up.height // 2), 'click', '1')
    click('Downloads', 'menu item')
    wait(lambda: find('download-only.txt') and not find('one.txt'))
    key('key', 'alt+Left')
    wait(lambda: find('one.txt') and find('two.txt'))


def check_destinations(config, find, window, output):
    """Use the jump list and folder context menu in this isolated profile."""
    def key(*args):
        subprocess.run(['xdotool', *args], check=True, timeout=5)

    def capture(name):
        subprocess.run([sys.executable, '-c',
            'from PySide6.QtGui import QGuiApplication;import sys;a=QGuiApplication([]);'
            'assert a.primaryScreen().grabWindow(0).save(sys.argv[1])', str(output / name)], check=True)

    key('key', 'ctrl+j')
    time.sleep(.4)
    capture('jump.png')
    key('type', 'Downloads')
    key('key', 'Return')
    wait(lambda: find('download-only.txt') and not find('one.txt'))
    box = wait(lambda: find('Incoming', 'list item'))
    key('mousemove', str(box.x + 90), str(box.y + box.height // 2), 'click', '3')
    time.sleep(.6)
    capture('menu.png')
    # Qt exposes the file list through AT-SPI but not this popup. Exercise
    # the direct action after Dolphin's four Open actions, without Advanced.
    key('key', 'Home', 'Down', 'Down', 'Down', 'Down', 'Return')
    wait(lambda: 'XDG_DOWNLOAD_DIR="$HOME/Downloads/Incoming"' in (config / 'user-dirs.dirs').read_text())
    dialog = wait(lambda: subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', 'Download path changed'],
                      capture_output=True, text=True).stdout.splitlines())
    key('windowfocus', dialog[0], 'key', 'Return')
    key('windowfocus', window)


def check_running(home, data, find, window):
    """Only the disposable copy should close when Delete sends it to Trash."""
    def key(*args):
        subprocess.run(['xdotool', *args], check=True, timeout=5)

    folder = home / 'Running'
    folder.mkdir()
    program = folder / 'Sample'
    shutil.copy(shutil.which('sleep'), program)
    with subprocess.Popen([program, '60']) as sample, subprocess.Popen(['sleep', '60']) as neighbor:
        try:
            key('windowfocus', window, 'key', 'ctrl+l')
            key('type', str(folder))
            key('key', 'Return')
            box = wait(lambda: find('Sample', 'list item'))
            key('mousemove', str(box.x + 82), str(box.y + box.height // 2), 'click', '1', 'key', 'Delete')
            accept = wait(lambda: find('Close and continue', 'button'))
            assert program.exists() and sample.poll() is None
            key('mousemove', str(accept.x + accept.width // 2), str(accept.y + accept.height // 2), 'click', '1')
            wait(lambda: sample.poll() is not None)
            wait(lambda: not program.exists())
            assert neighbor.poll() is None
            assert (data / 'Trash/files/Sample').is_file()
        finally:
            sample.terminate()
            neighbor.terminate()


def prepare_drives(home, config, data, custom):
    """Simulate a mounted drive without mounting anything on the host."""
    drive = home / 'Mounts/USB #1'
    child = drive / 'Hämtningar'
    child.mkdir(parents=True)
    (drive.parent / 'mounts-only.txt').touch()
    (drive / 'drive-only.txt').touch()
    (child / 'child-only.txt').touch()
    literal = drive / '100%20'
    literal.mkdir()
    (literal / 'literal-only.txt').touch()
    landing = refresh(items=[('Home', home, 'user-home'), ('System drive', Path('/'), 'preferences-system-disks'),
                             ('Bilder & musik', drive, 'drive-removable-media')])
    (landing / 'landing-only.txt').touch()
    subprocess.run(['kwriteconfig6', '--file', str(config / 'dolphinrc'), '--group', 'General',
                    '--key', 'HomeUrl', str(landing)], check=True)
    if custom:
        toolbar = data / 'kxmlgui5/dolphin/dolphinui.rc'
        toolbar.parent.mkdir(parents=True)
        toolbar.write_text('''<gui name="dolphin" version="999">
            <ToolBar noMerge="1" name="mainToolBar">
                <text>Personal toolbar</text>
                <Action name="go_back"/><Action name="go_forward"/><Action name="url_navigators"/>
                <Action name="view_settings"/><Action name="toggle_search"/><Action name="hamburger_menu"/>
            </ToolBar>
        </gui>''')
    return child


def check_drives(child, find, custom):
    def key(*args):
        subprocess.run(['xdotool', *args], check=True)

    def visit(path):
        key('key', 'ctrl+l')
        key('type', str(path))
        key('key', 'Return')

    def go(shortcut, marker):
        key('key', shortcut)
        wait(lambda: find(marker))

    visit(child.as_uri())
    wait(lambda: find('child-only.txt'))
    if custom:
        assert find('Personal toolbar', 'tool bar')
        assert not find('Up', 'push button menu')
        assert not find('Up', 'button')
    else:
        up = wait(lambda: find('Up', 'push button menu'))
        key('mousemove', str(up.x + up.width - 5), str(up.y + up.height // 2), 'click', '1')
        drive = wait(lambda: find('Bilder & musik', 'menu item'))
        assert find('This PC', 'menu item')
        assert not find('Mounts', 'menu item')
        key('mousemove', str(drive.x + drive.width // 2), str(drive.y + drive.height // 2), 'click', '1')
        wait(lambda: find('drive-only.txt'))
        go('alt+Left', 'child-only.txt')
    go('alt+Up', 'drive-only.txt')
    if not custom:
        # A middle click opens the parent in a background tab.
        up = wait(lambda: find('Up', 'push button menu'))
        key('mousemove', str(up.x + up.width // 3), str(up.y + up.height // 2), 'click', '2')
        go('ctrl+Tab', 'landing-only.txt')
        go('ctrl+w', 'drive-only.txt')
        key('click', '1')
        wait(lambda: find('landing-only.txt'))
        go('alt+Left', 'drive-only.txt')
    go('alt+Up', 'landing-only.txt')
    go('alt+Left', 'drive-only.txt')
    go('alt+Right', 'landing-only.txt')
    visit(Path('/'))
    wait(lambda: find('etc'))
    go('alt+Up', 'landing-only.txt')
    go('alt+Left', 'etc')
    visit(child.parent / '100%20')
    wait(lambda: find('literal-only.txt'))
    # The watcher removes a drive while the same Files process is running.
    visit(child)
    wait(lambda: find('child-only.txt'))
    refresh(items=[])
    go('alt+Up', 'drive-only.txt')
    go('alt+Up', 'mounts-only.txt')


def check_preview(home, find, window):
    """Run through Dolphin's real window shortcuts, including Selection Mode."""
    folder = home / 'Preview'
    folder.mkdir()
    item = folder / 'Preview-check.txt'
    item.write_text('Read only')

    def key(*args):
        subprocess.run(['xdotool', *args], check=True, timeout=5)

    def preview_windows():
        return subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', '^Preview-check[.]txt'],
                              capture_output=True, text=True, timeout=5).stdout.splitlines()

    key('windowfocus', '--sync', window)
    key('key', 'ctrl+l')
    key('type', str(folder))
    key('key', 'Return')
    wait(lambda: find(item.name))
    key('key', 'Home', 'ctrl+a', 'space')
    windows = wait(preview_windows)
    assert len(windows) == 1
    key('windowfocus', '--sync', windows[0])
    key('key', 'space')
    wait(lambda: not preview_windows())
    key('windowfocus', '--sync', window)
    key('key', 'F2')
    # The inline editor does not expose a named AT-SPI text node.
    time.sleep(.4)
    key('type', 'With spaces')
    key('key', 'Return')
    renamed = folder / 'With spaces.txt'
    wait(renamed.is_file)
    assert renamed.read_text() == 'Read only' and not preview_windows()

    # A folder preview must show its contents, not just open a dialog.
    # Keep one selected folder so the test doesn't depend on sort order.
    outer = home / 'Folder check'
    child = outer / 'Preview folder'
    child.mkdir(parents=True)
    sample = child / 'Inside preview.txt'
    sample.write_text('Read only')
    key('key', 'ctrl+l')
    key('type', str(outer))
    key('key', 'Return')
    wait(lambda: find(child.name))
    assert not find(sample.name)
    key('key', 'Home', 'ctrl+a', 'space')
    wait(lambda: find(sample.name))
    windows = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', '^Preview folder'],
                             capture_output=True, text=True, check=True, timeout=5).stdout.splitlines()
    assert len(windows) == 1
    key('windowfocus', '--sync', windows[0])
    key('key', 'Escape')
    wait(lambda: not find(sample.name))
    assert sample.read_text() == 'Read only'


def main(output):
    output.mkdir(parents=True, exist_ok=True)
    with private_session() as env, patch.dict(os.environ, env, clear=True), desktop():
        home, config, data = (Path(os.environ[key]) for key in ('HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME'))
        os.environ.update(TMPDIR=os.environ['XDG_RUNTIME_DIR'], QT_LINUX_ACCESSIBILITY_ALWAYS_ON='1',
            QT_ACCESSIBILITY='1', NO_AT_BRIDGE='0', LANG='C.UTF-8', LC_ALL='C.UTF-8', LANGUAGE='en_US:en')
        for folder in ('Desktop', 'Downloads'):
            (home / folder).mkdir()
        (home / 'Desktop/desktop-only.txt').write_text('Leave this file here.')
        (home / 'Downloads/download-only.txt').write_text('A downloaded document.')
        (home / 'Downloads/Designs').mkdir()
        if '--explorer' in sys.argv or '--explorer-if-present' in sys.argv:
            (home / 'Travel photographs and documents from past summers').mkdir()
            for name in ('Photographs', 'Receipts', 'Projects'):
                (home / 'Downloads' / name).mkdir()
            for name in ('Budget.ods', 'Itinerary.pdf', 'Garden.jpg', 'Meeting notes.odt'):
                (home / 'Downloads' / name).write_text('Example document')
        if '--destinations' in sys.argv: (home / 'Downloads/Incoming').mkdir()
        (config / 'user-dirs.dirs').write_text('XDG_DESKTOP_DIR="$HOME/Desktop"\nXDG_DOWNLOAD_DIR="$HOME/Downloads"\n')
        # Reproduce the old Desktop redirect, including a localized label.
        bookmark = data / 'user-places.xbel'
        bookmark.write_text(places((home / 'Desktop').as_uri()).replace('<title>Downloads</title>', '<title>Personal bookmark</title>').replace('Hämtningar', 'Downloads'))
        assert repair_downloads(bookmark, home / 'Downloads')
        details_layout(data, config, force=True)
        custom = '--custom-toolbar' in sys.argv
        child = prepare_drives(home, config, data, custom) if custom or '--drives' in sys.argv else None
        with (output / 'native.log').open('w') as log, accessibility_bus(os.environ, log) as address:
            os.environ['AT_SPI_BUS_ADDRESS'] = address
            app = None
            try:
                import pyatspi
                root = pyatspi.Registry.getDesktop(0)
                def find(name, role=None):
                    stack = [root]; seen = 0
                    while stack and seen < 2000:
                        node = stack.pop(); seen += 1
                        try:
                            if node.name == name and (not role or node.getRoleName() == role) and node.getState().contains(pyatspi.STATE_SHOWING):
                                bounds = node.queryComponent().getExtents(pyatspi.DESKTOP_COORDS)
                                if bounds.width > 0 and bounds.height > 0:
                                    return bounds
                            stack.extend(node[i] for i in reversed(range(min(node.childCount, 200))))
                        except Exception:
                            continue
                def open_window(folder):
                    nonlocal app
                    if app is not None:
                        subprocess.run(['xdotool', 'key', 'ctrl+q'], check=True)
                        assert app.wait(timeout=10) == 0
                    app = subprocess.Popen(['dolphin', '--new-window', str(folder)], stdout=log, stderr=log, start_new_session=True)
                    wait(lambda: find('desktop-only.txt' if folder.name == 'Desktop' else 'download-only.txt'))
                    ids = wait(lambda: subprocess.run(['xdotool', 'search', '--onlyvisible', '--pid', str(app.pid)], capture_output=True, text=True).stdout.splitlines())
                    subprocess.run(['xdotool', 'windowfocus', '--sync', ids[0]], check=True)
                    return ids[0]
                window = open_window(home / 'Desktop')
                bounds = wait(lambda: find('Downloads'))
                # The first Places item's accessible rectangle includes its
                # section heading. Click within the lower (item) part.
                subprocess.run(['xdotool', 'mousemove', str(bounds.x + bounds.width // 2), str(bounds.y + bounds.height * 3 // 4), 'click', '1'], check=True)
                time.sleep(.8)
                subprocess.run([sys.executable, '-c',
                    'from PySide6.QtGui import QGuiApplication;import sys;a=QGuiApplication([]);'
                    'assert a.primaryScreen().grabWindow(int(sys.argv[1])).save(sys.argv[2])',
                    window, str(output / 'after-click.png')], check=True)
                (output / 'places.xbel').write_text(bookmark.read_text())
                wait(lambda: find('download-only.txt'))
                assert not find('desktop-only.txt'), 'Downloads still displays Desktop contents'
                tree = []
                def inspect(node, depth=0):
                    if depth > 16 or len(tree) > 2000: return
                    try:
                        tree.append([node.name, node.getRoleName(), node.getState().contains(pyatspi.STATE_CHECKED)])
                        for i in range(min(node.childCount, 200)): inspect(node[i], depth+1)
                    except Exception: pass
                inspect(root)
                (output / 'accessibility.json').write_text(json.dumps(tree, indent=2))
                columns = ['Name', 'Size', 'Type', 'Modified']
                # Dolphin's painted column headers have no AT-SPI nodes. Its
                # actual native view/column actions expose their checked state.
                checked = {name for name, role, selected in tree if selected}
                assert 'Details' in checked, checked
                assert {'Size', 'Type', 'Modified'} <= checked, checked
                subprocess.run([sys.executable, '-c',
                    'from PySide6.QtGui import QGuiApplication;import sys;a=QGuiApplication([]);'
                    'assert a.primaryScreen().grabWindow(int(sys.argv[1])).save(sys.argv[2])',
                    window, str(output / 'downloads.png')], check=True)
                assert (home / 'Desktop/desktop-only.txt').read_text() == 'Leave this file here.'
                # The stock desktop test image also runs this fixture before
                # the native Monet build. Require the new toolbar on request.
                toolbar = any(name == 'Files' and role == 'tool bar' for name, role, _ in tree)
                if '--toolbar' in sys.argv:
                    assert toolbar, 'Missing Files toolbar'
                # The stock Dolphin used before packaging has no layout switch.
                # Once the preview exposes it, exercise real clicks in both layouts.
                explorer = '--explorer' in sys.argv or ('--explorer-if-present' in sys.argv
                    and any(name == 'Windows Explorer' and role == 'menu item' for name, role, _ in tree))
                if explorer:
                    window = check_explorer(home, config, find, window, output, open_window, custom)
                if toolbar and not custom:
                    check_toolbar(home, bookmark, find, window)
                    if '--destinations' in sys.argv:
                        check_destinations(config, find, window, output)
                if child:
                    check_drives(child, find, custom)
                if '--preview' in sys.argv:
                    check_preview(home, find, window)
                if '--remove-running' in sys.argv:
                    check_running(home, data, find, window)
                result = dict(all_passed=True, downloads_clicks=1, desktop_unchanged=True, columns=columns, toolbar=toolbar,
                    destinations='--destinations' in sys.argv, running='--remove-running' in sys.argv,
                    drives=bool(child), custom_toolbar=custom, preview='--preview' in sys.argv, explorer=explorer,
                    scope='Actual Dolphin, private X server and accessibility bus, disposable profile')
                (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
                print(json.dumps(result))
            finally:
                if app is not None:
                    stop(app)


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
