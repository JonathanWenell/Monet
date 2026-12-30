"""Click Zen's Show in Folder in a private Wayland session with the real KDE portal."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import runpy
import shutil
import subprocess
import sys
import threading
import time
from unittest.mock import patch

import dbus

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.test import private_session, stop
from wayland_pointer import Pointer

PAYLOAD = b'isolated zen download\n'
NAME = 'Zen #41 test.txt'


class Download(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/test':
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/octet-stream')
        self.send_header('Content-Disposition', f'attachment; filename="{NAME}"')
        self.send_header('Content-Length', str(len(PAYLOAD)))
        self.end_headers()
        self.wfile.write(PAYLOAD)


def wait(check, why, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(.12)
    raise AssertionError(why)


def configure(env, source, existing):
    env.pop('QT_QUICK_BACKEND', None)
    env.update(QT_QPA_PLATFORMTHEME='kde', QT_STYLE_OVERRIDE='Breeze', LC_ALL='C.UTF-8',
               LANGUAGE='en_US:en', XDG_CURRENT_DESKTOP='KDE', XDG_SESSION_TYPE='wayland',
               QT_QPA_PLATFORM='wayland', WAYLAND_DISPLAY='private-zen', LIBGL_ALWAYS_SOFTWARE='1',
               QT_FORCE_STDERR_LOGGING='1', KWIN_COMPOSE='O2', LP_NUM_THREADS='2')
    home = Path(env['HOME'])
    config = Path(env['XDG_CONFIG_HOME'])
    scheme = 'BreezeLight' if existing else 'BreezeDark'
    shutil.copyfile('/usr/share/color-schemes/'+scheme+'.colors', config/'kdeglobals')
    (config/'kxkbrc').write_text('[Layout]\nUse=true\nLayoutList=us\n')
    ext = Path(env['XDG_DATA_HOME'])/'flatpak/extension/app.zen_browser.zen.systemconfig'
    shutil.copytree(source, ext/platform.machine()/'stable')
    profile = home/'profile'
    profile.mkdir()
    (home/'Downloads').mkdir()
    target = home/'Projects å #7' if existing else home/'Downloads'/'Saved here'
    target.mkdir()
    (config/'dolphinrc').write_text('[General]\nGlobalViewProps=true\n[Monet]\nExplorerLayout=true\n')
    (config/'user-dirs.dirs').write_text('XDG_DOWNLOAD_DIR="$HOME/Downloads"\n')
    prefs = {
        'zen.glance.open-essential-external-links': False, 'zen.welcome-screen.seen': True,
        'browser.startup.homepage_override.mstone': 'ignore', 'browser.shell.checkDefaultBrowser': False,
        'browser.download.folderList': 2, 'browser.download.useDownloadDir': True,
        'browser.download.dir': str(target), 'browser.download.alwaysOpenPanel': True,
        'browser.download.always_ask_before_handling_new_types': False, 'browser.startup.page': 0,
        'browser.startup.homepage': 'about:blank', 'browser.newtabpage.enabled': False,
        'network.proxy.type': 1, 'network.proxy.http': '127.0.0.1', 'network.proxy.http_port': 1,
        'network.proxy.ssl': '127.0.0.1', 'network.proxy.ssl_port': 1,
        'network.proxy.no_proxies_on': 'localhost, 127.0.0.1',
    }
    (profile/'user.js').write_text(''.join(f'user_pref("{k}", {json.dumps(v)});\n' for k,v in prefs.items()))
    return target, profile


def open_downloads(pointer, shot):
    def key(code, modifier=None):
        if modifier:
            pointer.key(modifier, True)
        pointer.key(code, True)
        pointer.key(code, False)
        if modifier:
            pointer.key(modifier, False)
        time.sleep(.06)

    key(38, 29)  # Ctrl+L
    time.sleep(1.2)
    for code in (30, 48, 24, 22, 20):  # about
        key(code)
    key(39, 42)  # colon on the disposable KWin US keyboard
    for code in (32, 24, 17, 49, 38, 24, 30, 32, 31):  # downloads
        key(code)
    time.sleep(.5)
    shot('address')
    key(28)


def check_clicks(bus, pointer, file, shot):
    script = runpy.run_path(str(ROOT/'linux/libexec/monet-resume'))['kwin_script']

    def windows():
        return script('reply(workspace.stackingOrder.filter(w=>w.normalWindow).map(w=>'
                      '({pid:w.pid,id:String(w.internalId),title:w.caption,active:w.active,min:w.minimized})))')

    def downloads():
        return any('Downloads' in w['title'] and w['active'] for w in windows())

    def click(x, y):
        pointer.point(x, y)
        time.sleep(.35)
        pointer.click()

    def revealed():
        matches = [w for w in windows() if w['title'].startswith(file.parent.name + ' ')]
        if len(matches) != 1 or not matches[0]['active'] or matches[0]['min']:
            return
        win = matches[0]
        obj = bus.get_object(f"org.kde.dolphin-{win['pid']}", '/dolphin/Dolphin_1')
        state = json.loads(obj.monetFilesState(dbus_interface='org.kde.dolphin.MainWindow', timeout=2))
        if state and len(state['tabs']) == 1:
            tab = state['tabs'][0]
            if tab['folders'] == [str(file.parent)] and tab['views'][0]['selected'] == [str(file)]:
                return win

    wait(lambda: any(w['active'] and 'Zen' in w['title'] for w in windows()), 'Zen not focused')
    time.sleep(1)
    open_downloads(pointer, shot)
    wait(downloads, 'Downloads page missing')
    time.sleep(1)
    click(1208, 127)  # Close the first-launch Little Zen tip at 1280x900.
    time.sleep(.6)
    shot('downloads')
    checks = []
    for mode in ('new', 'minimized', 'background', 'minimized-again'):
        if mode != 'new':
            if mode == 'background':
                script('for (const w of workspace.stackingOrder) if(w.normalWindow && '
                       'w.caption.includes("Downloads")) workspace.activeWindow=w; reply(true)')
            else:
                script('for (const w of workspace.stackingOrder) if(String(w.internalId)==='
                       + json.dumps(checks[0]['id']) + ') w.minimized=true; reply(true)')
            wait(downloads, 'Zen did not regain focus')
            current, = [w for w in windows() if w['id'] == checks[0]['id']]
            assert current['min'] == (mode != 'background') and not current['active']
            time.sleep(.4)
        click(1190, 151)  # The folder icon on the one real download.
        window = wait(revealed, 'Download did not become visible and selected after ' + mode)
        if checks:
            assert window['id'] == checks[0]['id'] and window['pid'] == checks[0]['pid']
        assert file.read_bytes() == PAYLOAD
        checks.append(dict(window, mode=mode, selected=file.name))
        time.sleep(.4)
        shot(mode)
    return checks


def run(output, source, existing):
    output.mkdir(parents=True)
    with private_session() as env, (output/'session.log').open('w') as log:
        target, profile = configure(env, source, existing)
        home = Path(env['HOME'])
        display = Path(env['XDG_RUNTIME_DIR'])/env['WAYLAND_DISPLAY']
        bus = dbus.bus.BusConnection(env['DBUS_SESSION_BUS_ADDRESS'])
        assert not bus.name_has_owner('org.freedesktop.FileManager1')
        processes = []

        def launch(args, service):
            proc = subprocess.Popen(args, env=env, stdout=log, stderr=log, start_new_session=True)
            processes.append(proc)
            if service:
                wait(lambda: bus.name_has_owner(service) or proc.poll() is not None, service)
                assert proc.poll() is None, service

        def shot(name):
            subprocess.run(['spectacle', '--new-instance', '-b', '-n', '-f', '-o', str(output/(name+'.png'))],
                           env=env, check=True, stdout=log, stderr=log, timeout=15)

        try:
            kwin = home/'kwin_wayland'
            shutil.copyfile(shutil.which('kwin_wayland'), kwin)
            kwin.chmod(0o700)
            launch([str(kwin), '--virtual', '--width', '1280', '--height', '900', '--socket', display.name,
                    '--no-lockscreen', '--no-global-shortcuts', '--no-kactivities'], 'org.kde.KWin')
            launch(['/usr/libexec/xdg-permission-store'], 'org.freedesktop.impl.portal.PermissionStore')
            launch(['/usr/libexec/xdg-desktop-portal-kde'], 'org.freedesktop.impl.portal.desktop.kde')
            launch(['/usr/libexec/xdg-desktop-portal'], 'org.freedesktop.portal.Desktop')
            launch(['dolphin', '--new-window', str(home)] if existing else ['dolphin', '--daemon'],
                   'org.freedesktop.FileManager1')
            with ThreadingHTTPServer(('127.0.0.1', 0), Download) as server:
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    launch(['flatpak', 'run', '--command=env', '--nosocket=fallback-x11',
                            '--filesystem='+str(home)+':ro', '--filesystem='+str(display)+':ro',
                            '--filesystem='+str(target), '--filesystem='+str(profile),
                            '--env=MOZ_ENABLE_WAYLAND=1', 'app.zen_browser.zen',
                            'XDG_RUNTIME_DIR='+str(display.parent), 'WAYLAND_DISPLAY='+str(display),
                            '/app/bin/launch-script.sh', '--no-remote', '--new-instance', '--profile', str(profile),
                            f'http://127.0.0.1:{server.server_port}/test'], None)
                    file = target/NAME
                    wait(lambda: file.is_file() and file.read_bytes() == PAYLOAD, 'Download incomplete', 60)
                    # KWin registers its bus name before its Wayland event loop
                    # is ready. Bind input only once Zen is running on it.
                    pointer = Pointer(display, version=4)
                    with patch.dict(os.environ, env, clear=True):
                        checks = check_clicks(bus, pointer, file, shot)
                    (output/'result.json').write_text(json.dumps(checks, indent=2)+'\n')
                finally:
                    server.shutdown()
        except Exception:
            if display.exists():
                shot('error')
            raise
        finally:
            for proc in reversed(processes):
                if proc.poll() is None:
                    stop(proc)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--systemconfig', type=Path, default=ROOT/'linux/share/monet/zen/systemconfig')
    parser.add_argument('--existing', action='store_true',
                        help='Start with another folder open and save outside Downloads')
    args = parser.parse_args()
    run(args.output.resolve(), args.systemconfig, args.existing)
