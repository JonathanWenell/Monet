"""Exercise Downloads, the toolbar and optional drive navigation in disposable Files."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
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


def check_layout_matrix(home, config, data, child, find, output, log):
    """Compare identical real windows. Two Desktop labels must identify different folders."""
    import dbus
    import pyatspi
    from PySide6.QtGui import QGuiApplication

    scale = float(os.environ.get('QT_SCALE_FACTOR', '1'))
    gui = QGuiApplication([])
    bus = dbus.SessionBus()
    duplicate = home / 'Archive/Desktop'
    duplicate.mkdir(parents=True)
    long_name = home / 'Travel photographs and documents from past summers'
    for item in (home / 'Downloads').iterdir():
        if item.is_dir():
            (long_name / item.name).mkdir()
        elif item.name != 'download-only.txt':
            shutil.copyfile(item, long_name / item.name)
    folders = [home / 'Desktop', duplicate, long_name, child.parent]
    # Record the launch target without asking Disk Usage to crawl a host volume.
    helper = home / 'monet-files'
    helper.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$HOME/scan-args"\n')
    helper.chmod(0o700)
    os.environ['PATH'] = str(home) + os.pathsep + os.environ['PATH']
    widths = (1440, 960, 720)
    results = []

    def key(*args):
        subprocess.run(['xdotool', *args], check=True, timeout=5)

    def state():
        return json.loads(bus.call_blocking(f'org.kde.dolphin-{app.pid}', '/dolphin/Dolphin_1',
            'org.kde.dolphin.MainWindow', 'monetFilesState', '', (), timeout=2))

    def paths():
        snapshot = state()
        return [Path(tab['folders'][0]) for tab in snapshot['tabs']] if snapshot else []

    def tabs():
        # Qt exposes the tab rectangles but keeps its native close widgets private.
        bar = find(None, 'page tab list', node_only=True)
        if bar:
            bar.clearCache()
            return [tab.queryComponent().getExtents(pyatspi.DESKTOP_COORDS)
                    for tab in bar if tab and tab.getRoleName() == 'page tab']
        return []

    def pixels(value):
        return str(round(value * scale))

    def click(box):
        key('mousemove', pixels(box.x + box.width / 2), pixels(box.y + box.height / 2), 'click', '1')

    for layout in ('monet', 'explorer', 'this-pc'):
        subprocess.run(['kwriteconfig6', '--file', str(config / 'dolphinrc'), '--group', 'Monet',
                        '--key', 'ExplorerLayout', str(layout != 'monet').lower()], check=True)
        opened = [data / 'monet/This PC'] if layout == 'this-pc' else folders
        app = subprocess.Popen(['dolphin', '--new-window', *opened], stdout=log, stderr=log, start_new_session=True)
        try:
            window = wait(lambda: subprocess.run(['xdotool', 'search', '--onlyvisible', '--pid', str(app.pid)],
                          capture_output=True, text=True).stdout.splitlines())[0]
            key('windowfocus', '--sync', window)
            if layout != 'this-pc':
                wait(lambda: len(tabs()) == 4)
                # Inactive tabs are lazy. Visit every folder before asking for the native state.
                key('key', '--delay', '120', 'alt+1', 'alt+2', 'alt+4', 'alt+3')
            wait(lambda: paths() == opened)
            for width in widths:
                key('windowsize', window, pixels(width), pixels(640))
                time.sleep(.4)
                shot = gui.primaryScreen().grabWindow(int(window))
                assert shot.width() == round(width * scale), (layout, width, shot.size())
                assert shot.save(str(output / f'{layout}-{width}.png'))
                if layout != 'explorer':
                    continue
                assert state()['active'] == 2
                address = wait(lambda: find('Go to Location on Path', 'button'))
                search = wait(lambda: find('Search ' + long_name.name, 'text'))
                assert abs(address.y - search.y) <= 1 and abs(address.height - search.height) <= 1, (address, search)
                add = wait(lambda: find('Open a new tab', 'button'))
                row = tabs()
                assert len(row) == 4 and row[-1].x + row[-1].width <= add.x
                assert all(a.x + a.width <= b.x for a, b in zip(row, row[1:]))
                assert find('More', 'push button menu') and find('Layout', 'push button menu')
                results.append(dict(width=width, address_height=address.height, search_height=search.height,
                                    tabs=[[t.x, t.width] for t in row]))
            if layout == 'this-pc':
                assert find('Disk Usage', 'button') and find('Layout', 'push button menu')
                click(wait(lambda: find('System drive', 'list item')))
                scan = wait(lambda: find('Scan drive', 'button'))
                assert gui.primaryScreen().grabWindow(int(window)).save(str(output / 'scan-drive.png'))
                click(scan)
                args = home / 'scan-args'
                wait(lambda: args.exists() and args.stat().st_size)
                assert args.read_text().splitlines() == ['usage', '/var' if Path('/run/ostree-booted').exists() else '/']
            if layout == 'explorer':
                # The command moves into More on a smaller window. Qt's
                # transient popup isn't in the normal AT-SPI widget tree.
                assert find('Information', 'check box')
                key('windowsize', window, pixels(604), pixels(640))
                wait(lambda: not find('Information', 'check box'))
                assert find('Layout', 'push button menu')
                click(wait(lambda: find('More', 'push button menu')))
                key('key', 'Home', 'Return')
                wait(lambda: find('Information', 'panel'))
                key('key', 'F11')
                wait(lambda: not find('Information', 'panel'))
                key('windowsize', window, pixels(720), pixels(640))
                wait(lambda: find('Information', 'check box'))
                # Hit the glyph through the X server, then check every surviving path in order.
                remaining = folders.copy()
                for index in (1, 2, 0):
                    box = wait(lambda: row if len(row := tabs()) == len(remaining) else None)[index]
                    key('mousemove', pixels(box.x + box.width - 22), pixels(box.y + box.height / 2), 'click', '1')
                    remaining.pop(index)
                    wait(lambda: paths() == remaining)
                assert remaining == [long_name]
                key('key', 'ctrl+w')
                assert app.wait(timeout=10) == 0
        finally:
            if app.poll() is None:
                stop(app)
    result = dict(scale=scale, dark='--dark' in sys.argv, layouts=results, closed_tabs=4)
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


def check_transfers(home, config, find, output, log):
    """Drop actual Dolphin items on tabs, including a separate local filesystem."""
    from PySide6.QtGui import QGuiApplication
    import pyatspi

    gui = QGuiApplication([])
    source, local = home / 'Source', home / 'Local'
    source.mkdir()
    local.mkdir()
    for name in ('Copy', 'Move', 'Cancel', 'Conflict'):
        (source / (name + '.txt')).write_text('Original ' + name)

    def key(*args):
        subprocess.run(['xdotool', *args], check=True, timeout=5)

    def capture(name):
        assert gui.primaryScreen().grabWindow(0).save(str(output / (name + '.png')))

    def drag(name, index, modifier=None, cancel=False):
        key('key', 'alt+1')
        item = wait(lambda: find(name + '.txt', 'list item'))
        bar = wait(lambda: find(None, 'page tab list', node_only=True))
        tabs = [tab.queryComponent().getExtents(pyatspi.DESKTOP_COORDS)
                for tab in bar if tab and tab.getRoleName() == 'page tab']
        assert len(tabs) == 3
        # Aim at the text, beyond the tree expander and selection toggle.
        x, y = item.x + 85, item.y + item.height // 2
        target = tabs[index]
        end = str(target.x + target.width // 2), str(target.y + target.height // 2)
        # Clear any prior selection in the empty area below the four files.
        key('mousemove', str(x), str(y + 200), 'click', '1', 'mousemove', str(x), str(y), 'mousedown', '1')
        try:
            key('mousemove', str(x + 24), str(y), 'sleep', '0.15')
            if modifier:
                key('keydown', modifier)
            key('mousemove', str(x + 48), str(y - 20), 'sleep', '0.15',
                'mousemove', *end, 'sleep', '0.2')
            capture('drag-' + name + '-' + str(index))
            if cancel:
                key('key', 'Escape')
        finally:
            key('mouseup', '1')
            if modifier:
                key('keyup', modifier)

    explorer = '--explorer' in sys.argv
    (config / 'dolphinrc').write_text('[Monet]\nExplorerLayout=' + str(explorer).lower() + '\n')
    with tempfile.TemporaryDirectory(prefix='monet-transfer-', dir='/dev/shm') as other:
        drive = Path(other) / 'USB #1'
        drive.mkdir()
        assert source.stat().st_dev != drive.stat().st_dev
        (drive / 'Conflict.txt').write_text('Keep me')
        app = subprocess.Popen(['dolphin', '--new-window', source, local, drive],
                               stdout=log, stderr=log, start_new_session=True)
        try:
            window = wait(lambda: subprocess.run(['xdotool', 'search', '--onlyvisible', '--pid', str(app.pid)],
                          capture_output=True, text=True).stdout.splitlines())[0]
            key('windowfocus', '--sync', window, 'windowsize', window, '960', '680')
            wait(lambda: find(None, 'page tab list'))
            key('key', '--delay', '180', 'alt+2', 'alt+3', 'alt+1')
            drag('Copy', 1, 'ctrl')
            wait(lambda: (local / 'Copy.txt').exists())
            drag('Copy', 2, 'ctrl')
            wait(lambda: (drive / 'Copy.txt').exists())
            drag('Move', 2, 'shift')
            wait(lambda: (drive / 'Move.txt').exists() and not (source / 'Move.txt').exists())
            drag('Cancel', 2, cancel=True)
            drag('Conflict', 2, 'shift')
            # Cancel the conflict itself, independently of cancelling a drag.
            both = wait(lambda: find('Keep both', 'button', node_only=True))
            stack = [both.parent]
            while stack:
                node = stack.pop()
                if node.name == 'Cancel' and node.getRoleName() == 'button':
                    assert node.queryAction().doAction(0)
                    break
                stack.extend(node)
            else:
                raise AssertionError('No Cancel button on the name conflict dialog')
            wait(lambda: not find('Keep both', 'button'))
            assert (source / 'Conflict.txt').read_text() == 'Original Conflict'
            assert (drive / 'Conflict.txt').read_text() == 'Keep me'
            assert len(list(drive.glob('Conflict*'))) == 1
            drag('Conflict', 2, 'ctrl')
            keep = wait(lambda: find('Keep both', 'button'))
            capture('conflict')
            key('mousemove', str(keep.x + keep.width // 2), str(keep.y + keep.height // 2), 'click', '1')
            wait(lambda: len(list(drive.glob('Conflict*'))) == 2)
            assert sorted(p.read_text() for p in drive.glob('Conflict*')) == ['Keep me', 'Original Conflict']
            assert (drive / 'Conflict.txt').read_text() == 'Keep me'
            assert (source / 'Conflict.txt').read_text() == 'Original Conflict'
            for folder in (source, local, drive):
                assert (folder / 'Copy.txt').read_text() == 'Original Copy'
            assert (drive / 'Move.txt').read_text() == 'Original Move'
            assert (source / 'Cancel.txt').read_text() == 'Original Cancel'
            assert not (drive / 'Cancel.txt').exists()
            key('key', 'alt+3')
            wait(lambda: find('Move.txt', 'list item'))
            capture('transferred')
            result = dict(all_passed=True, explorer=explorer, local_copy=True, cross_device_copy=True,
                          cross_device_move=True, cancelled=True, conflict_cancelled=True, keep_both=True)
            (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
            print(json.dumps(result))
        except Exception:
            capture('failure')
            raise
        finally:
            stop(app)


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


def browser_download(home, output, *, changed):
    """Run the installed Zen binary twice with a disposable profile and a loopback attachment."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading

    root = home / '.var/app/app.zen_browser.zen/.zen'
    profile = root / 'monet.default'
    prefs = profile / 'user.js'
    downloads = home / 'Downloads'
    if not changed:
        profile.mkdir(parents=True)
        (root / 'profiles.ini').write_text('[Profile0]\nName=Monet\nIsRelative=1\nPath=monet.default\nDefault=1\n')
        prefs.write_text('user_pref("zen.welcome-screen.seen", true);\n'
                         'user_pref("browser.startup.homepage_override.mstone", "ignore");\n'
                         'user_pref("browser.shell.checkDefaultBrowser", false);\n'
                         'user_pref("browser.warnOnQuitShortcut", false);\n'
                         'user_pref("browser.tabs.warnOnClose", false);\n'
                         'user_pref("browser.download.folderList", 1);\n')
    destination = downloads / 'Incoming' if changed else downloads
    filename = 'after-restart.txt' if changed else 'before-restart.txt'
    if changed:
        assert 'user_pref("browser.download.dir", ' + json.dumps(str(destination)) + ');' in prefs.read_text()
        assert 'user_pref("zen.welcome-screen.seen", true);' in prefs.read_text()
    payload = ('Monet browser download: ' + filename + '\n').encode()

    class Attachment(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != '/' + filename:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/octet-stream')
            self.send_header('Content-Disposition', 'attachment; filename="' + filename + '"')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    # Avoid Flatpak's live per-account profile bindings and existing windows.
    location = subprocess.check_output(['flatpak', 'info', '--show-location', 'app.zen_browser.zen'], text=True).strip()
    binary = Path(location) / 'files/zen/zen'
    with ThreadingHTTPServer(('127.0.0.1', 0), Attachment) as server, (output / 'browser.log').open('a') as log:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = subprocess.Popen([binary, '--no-remote', '--new-instance', '--profile', profile,
            f'http://127.0.0.1:{server.server_port}/{filename}'], start_new_session=True,
            env=dict(os.environ, LD_LIBRARY_PATH=str(binary.parent), MOZ_ENABLE_WAYLAND='0', GDK_BACKEND='x11'),
            stdout=log, stderr=log)
        try:
            target = destination / filename
            wait(lambda: target.is_file() and target.read_bytes() == payload, 35)
            assert list(home.rglob(filename)) == [target]
            assert not (home / 'Desktop' / filename).exists()
            time.sleep(1)
            ids = subprocess.check_output(['xdotool', 'search', '--onlyvisible', '--pid', str(browser.pid)], text=True)
            window = ids.splitlines()[0]
            subprocess.run(['xdotool', 'windowfocus', '--sync', window, 'key', 'Escape', 'sleep', '0.2',
                            'key', 'ctrl+q'], check=True)
            assert browser.wait(timeout=12) == 0
        except Exception:
            subprocess.run([sys.executable, '-c',
                'from PySide6.QtGui import QGuiApplication;import sys;a=QGuiApplication([]);'
                'a.primaryScreen().grabWindow(0).save(sys.argv[1])', str(output / 'browser-failure.png')])
            raise
        finally:
            server.shutdown()
            if browser.poll() is None:
                stop(browser)


def check_destinations(home, config, find, window, output, reopen):
    """Use the jump list and folder context menu in this isolated profile."""
    def key(*args):
        subprocess.run(['xdotool', *args], check=True, timeout=5)

    def capture(name):
        subprocess.run([sys.executable, '-c',
            'from PySide6.QtGui import QGuiApplication;import sys;a=QGuiApplication([]);'
            'assert a.primaryScreen().grabWindow(0).save(sys.argv[1])', str(output / name)], check=True)

    def go_to_downloads(screenshot):
        key('key', 'ctrl+j')
        # Like the context menu, the popup lives outside Dolphin's AT-SPI tree.
        wait(lambda: subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', '^Go to'],
             capture_output=True, timeout=5).stdout)
        capture(screenshot)
        key('type', 'Downloads')
        key('key', 'Return')

    browser = '--browser-download' in sys.argv
    if browser:
        browser_download(home, output, changed=False)
        key('windowfocus', '--sync', window)
    go_to_downloads('jump.png')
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
    # Wait until the helper releases the keyboard before restarting Files.
    wait(lambda: dialog[0] not in subprocess.run(
        ['xdotool', 'search', '--onlyvisible', '--name', 'Download path changed'],
        capture_output=True, text=True, timeout=5).stdout.splitlines())
    key('windowfocus', '--sync', window)
    window = reopen(home / 'Desktop')
    if browser:
        browser_download(home, output, changed=True)
        key('windowfocus', '--sync', window)
    go_to_downloads('jump-after-restart.png')
    wait(lambda: find('destination-only.txt') and not find('desktop-only.txt'))
    if browser:
        wait(lambda: find('after-restart.txt', 'list item'))
    capture('destination-after-restart.png')
    key('key', 'alt+Up')
    wait(lambda: find('download-only.txt'))
    box = wait(lambda: find('Incoming', 'list item'))
    key('mousemove', str(box.x + 90), str(box.y + box.height // 2), 'click', '3')
    time.sleep(.4)
    capture('current-download-folder.png')
    key('key', 'Escape')
    return window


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
    items = [('Home', home, 'user-home'), ('System drive', Path('/'), 'preferences-system-disks'),
             ('Bilder & musik', drive, 'drive-removable-media')]
    if '--layout-matrix' in sys.argv:
        # A real second mount for the capacity read. The simulated USB folder
        # has no mount and must not inherit the host's free space.
        items.append(('Shared memory', Path('/dev/shm'), 'drive-harddisk'))
    landing = refresh(items=items)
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
    if '--browser-download' in sys.argv and '--destinations' not in sys.argv:
        raise ValueError('--browser-download requires --destinations')
    matrix = '--layout-matrix' in sys.argv
    with private_session() as env, patch.dict(os.environ, env, clear=True), desktop('3000x1500x24' if matrix else '1024x768x24'):
        home, config, data = (Path(os.environ[key]) for key in ('HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME'))
        os.environ.update(TMPDIR=os.environ['XDG_RUNTIME_DIR'], QT_LINUX_ACCESSIBILITY_ALWAYS_ON='1',
            QT_ACCESSIBILITY='1', NO_AT_BRIDGE='0', LANG='C.UTF-8', LC_ALL='C.UTF-8', LANGUAGE='en_US:en')
        for folder in ('Desktop', 'Downloads'):
            (home / folder).mkdir()
        (home / 'Desktop/desktop-only.txt').write_text('Leave this file here.')
        (home / 'Downloads/download-only.txt').write_text('A downloaded document.')
        (home / 'Downloads/Designs').mkdir()
        if matrix or any(flag in sys.argv for flag in ('--transfers', '--destinations', '--remove-running')):
            scheme = 'BreezeDark' if '--dark' in sys.argv else 'BreezeLight'
            shutil.copyfile(f'/usr/share/color-schemes/{scheme}.colors', config / 'kdeglobals')
            os.environ.update(QT_QPA_PLATFORMTHEME='kde', QT_STYLE_OVERRIDE='Breeze')
        if matrix or '--explorer' in sys.argv or '--explorer-if-present' in sys.argv:
            (home / 'Travel photographs and documents from past summers').mkdir()
            for name in ('Photographs', 'Receipts', 'Projects'):
                (home / 'Downloads' / name).mkdir()
            for name in ('Budget.ods', 'Itinerary.pdf', 'Garden.jpg', 'Meeting notes.odt'):
                (home / 'Downloads' / name).write_text('Example document')
        if '--destinations' in sys.argv:
            (home / 'Downloads/Incoming').mkdir()
            (home / 'Downloads/Incoming/destination-only.txt').touch()
        (config / 'user-dirs.dirs').write_text('XDG_DESKTOP_DIR="$HOME/Desktop"\nXDG_DOWNLOAD_DIR="$HOME/Downloads"\n')
        # Reproduce the old Desktop redirect, including a localized label.
        bookmark = data / 'user-places.xbel'
        bookmark.write_text(places((home / 'Desktop').as_uri()).replace('<title>Downloads</title>', '<title>Personal bookmark</title>').replace('Hämtningar', 'Downloads'))
        assert repair_downloads(bookmark, home / 'Downloads')
        details_layout(data, config, force=True)
        if '--remove-running' in sys.argv:
            (config / 'kiorc').write_text('[Confirmations]\nConfirmTrash=true\nConfirmDelete=true\n')
        custom = '--custom-toolbar' in sys.argv
        child = prepare_drives(home, config, data, custom) if matrix or custom or '--drives' in sys.argv else None
        with (output / 'native.log').open('w') as log, accessibility_bus(os.environ, log) as address:
            os.environ['AT_SPI_BUS_ADDRESS'] = address
            app = None
            try:
                import pyatspi
                root = pyatspi.Registry.getDesktop(0)
                def find(name, role=None, *, node_only=False):
                    stack = [root]; seen = 0
                    while stack and seen < 2000:
                        node = stack.pop(); seen += 1
                        try:
                            if (name is None or node.name == name) and (not role or node.getRoleName() == role) and node.getState().contains(pyatspi.STATE_SHOWING):
                                bounds = node.queryComponent().getExtents(pyatspi.DESKTOP_COORDS)
                                if bounds.width > 0 and bounds.height > 0:
                                    return node if node_only else bounds
                            stack.extend(node[i] for i in reversed(range(min(node.childCount, 200))))
                        except Exception:
                            continue
                if matrix:
                    return check_layout_matrix(home, config, data, child, find, output, log)
                if '--transfers' in sys.argv:
                    return check_transfers(home, config, find, output, log)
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
                if '--toolbar' in sys.argv or '--destinations' in sys.argv:
                    assert toolbar, 'Missing Files toolbar'
                if '--destinations' in sys.argv:
                    assert not custom, 'Download verification needs the standard Files toolbar'
                # The stock Dolphin used before packaging has no layout switch.
                # Once the preview exposes it, exercise real clicks in both layouts.
                explorer = '--explorer' in sys.argv or ('--explorer-if-present' in sys.argv
                    and any(name == 'Windows Explorer' and role == 'menu item' for name, role, _ in tree))
                if explorer:
                    window = check_explorer(home, config, find, window, output, open_window, custom)
                if toolbar and not custom:
                    check_toolbar(home, bookmark, find, window)
                    if '--destinations' in sys.argv:
                        window = check_destinations(home, config, find, window, output, open_window)
                if child:
                    check_drives(child, find, custom)
                if '--preview' in sys.argv:
                    check_preview(home, find, window)
                if '--remove-running' in sys.argv:
                    from files_busy import check_running
                    check_running(home, data, find, window, output, wait)
                result = dict(all_passed=True, downloads_clicks=1, desktop_unchanged=True, columns=columns, toolbar=toolbar,
                    browser_download='--browser-download' in sys.argv,
                    destinations='--destinations' in sys.argv, running='--remove-running' in sys.argv,
                    drives=bool(child), custom_toolbar=custom, preview='--preview' in sys.argv, explorer=explorer,
                    scope='Actual Dolphin, private X server and accessibility bus, disposable profile')
                (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
                print(json.dumps(result))
            finally:
                if app is not None:
                    stop(app)


if __name__ == '__main__':
    # Unwind the private desktop, accessibility bus and Files processes even
    # when the parent times out. They run in their own process groups.
    def terminate(signum, frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminate)
    main(Path(sys.argv[1]).resolve())
