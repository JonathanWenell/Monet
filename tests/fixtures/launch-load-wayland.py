#!/usr/bin/env python3
"""Click the real dock and installed Monet menu on a disposable Plasma desktop."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.test import private_plasmashell, private_session, stop
from tools.bench_activity import power_state
from wayland_pointer import Pointer
import launcher_files

APP = 'monet-load-probe'
PLUGIN = 'org.monet.fixture.load'


def client(files=False):
    folder = Path.home()
    if (folder.parent.parent != Path('/tmp') or not folder.parent.name.startswith('monet-tests-')
            or os.environ.get('WAYLAND_DISPLAY') != 'monet-load'
            or Path(os.environ['XDG_RUNTIME_DIR']) != folder.parent / 'runtime'):
        raise RuntimeError('Launch clients require a private test home and display')

    def record(event):
        with (folder / 'events.jsonl').open('a') as log:
            log.write(json.dumps(dict(event=event, pid=os.getpid(), time=time.monotonic())) + '\n')
    record('start')
    if files:
        launcher_files.launch()
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuick import QQuickWindow
    app = QGuiApplication([])
    app.setDesktopFileName(APP)
    window = QQuickWindow()
    window.setColor("#37685c")
    window.resize(320, 220)
    window.setTitle(APP)
    window.activeChanged.connect(lambda: record('active' if window.isActive() else 'inactive'))
    def check():
        if (folder / 'close').exists():
            app.quit()
        elif (folder / 'hide').exists():
            (folder / 'hide').unlink(missing_ok=True)
            window.showMinimized()
    timer = QTimer()
    timer.timeout.connect(check)
    timer.start(40)
    QTimer.singleShot(90000, app.quit)
    window.show()
    return app.exec()


def stage(env, menu, qml, files):
    app_id = launcher_files.APP if files else APP
    data = Path(env['XDG_DATA_HOME'])
    package = data / 'plasma/plasmoids' / PLUGIN
    (package / 'contents/ui').mkdir(parents=True)
    (package / 'contents/config').mkdir()
    (package / 'metadata.json').write_text(json.dumps({'KPackageStructure': 'Plasma/Applet',
        'KPlugin': {'Id': PLUGIN, 'Name': 'Probe', 'Version': '1.0', 'License': 'MIT'},
        'X-Plasma-API-Minimum-Version': '6.0'}))
    source = Path(__file__).with_suffix('.qml').read_text()
    (package / 'contents/ui/main.qml').write_text(source.replace(APP, app_id))
    (package / 'contents/config/main.xml').write_text(
        '<kcfg xmlns="http://www.kde.org/standards/kcfg/1.0"><kcfgfile name=""/><group name="General">'
        '<entry name="request" type="Int"><default>0</default></entry>'
        '<entry name="report" type="String"/></group></kcfg>')
    shutil.copytree(menu, package.parent / 'org.monet.menu')
    env['QML_IMPORT_PATH'] = str(qml)
    apps = data / 'applications'
    apps.mkdir()
    mode = '--files-client' if files else '--client'
    command = f'"{sys.executable}" "{Path(__file__).resolve()}" {mode}'
    (apps / (app_id + '.desktop')).write_text(
        '[Desktop Entry]\nType=Application\nName=AAA Monet launch probe\nIcon=applications-other\n'
        f'Exec={command}\nStartupNotify=true\nSingleMainWindow=true\n')
    subprocess.run(['kbuildsycoca6', '--noincremental'], env=env, check=True, timeout=30, capture_output=True)
    look = data / 'plasma/look-and-feel/org.monet.fixture.desktop'
    (look / 'contents/layouts').mkdir(parents=True)
    (look / 'metadata.json').write_text(json.dumps({'KPackageStructure': 'Plasma/LookAndFeel',
        'KPlugin': {'Id': 'org.monet.fixture.desktop', 'Name': 'Launch tests', 'Version': '1.0', 'License': 'MIT'}}))
    (look / 'contents/layouts/org.kde.plasma.desktop-layout.js').write_text('''
var p=new Panel; p.location="bottom"; p.height=64; p.lengthMode="fill"; p.floating=false;
p.addWidget("org.monet.menu"); p.addWidget("org.kde.plasma.icontasks"); p.addWidget("org.monet.fixture.load");
var t=p.widgets("org.kde.plasma.icontasks")[0]; t.currentConfigGroup=["General"];
t.writeConfig("maxStripes",1); t.writeConfig("launchers",["applications:monet-load-probe.desktop"]); t.reloadConfig();
'''.replace(APP, app_id))
    Path(env['XDG_CONFIG_HOME'], 'kdeglobals').write_text('[KDE]\nLookAndFeelPackage=org.monet.fixture.desktop\n')


def wait(read, description, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = read()
            if result:
                return result
        except (ValueError, subprocess.CalledProcessError):
            pass
        time.sleep(.04)
    raise RuntimeError(description)


def session(env, shell, folder, output, args, stack, files):
    import dbus
    bus = dbus.SessionBus(private=True)
    stack.callback(bus.close)
    wait(lambda: bus.name_has_owner('org.kde.plasmashell'), 'Private Plasma did not start')
    plasma = dbus.Interface(bus.get_object('org.kde.plasmashell', '/PlasmaShell'), 'org.kde.PlasmaShell')
    query = 'var w=panels()[0].widgets("org.monet.fixture.load")[0]; w.currentConfigGroup=["General"];'
    serial = 0

    def report():
        nonlocal serial
        serial += 1
        plasma.evaluateScript(query + f'w.writeConfig("request",{serial}); w.reloadConfig();')
        def latest():
            data = json.loads(str(plasma.evaluateScript(query + 'print(w.readConfig("report",""));')))
            return data if data['request'] == serial else None
        return wait(latest, 'Probe did not report task geometry', 4)

    def targets(*names):
        # A registered applet can still have zero-sized controls during layout.
        # Wait for the hit targets without ever repeating a click.
        def laid_out():
            info = report()
            return info if all(info.get(name) for name in names) else None
        return wait(laid_out, 'Missing launch target ' + ', '.join(names))

    reader = runpy.run_path(str(ROOT / 'linux/libexec/monet-resume'))['kwin_script']
    match = launcher_files.WINDOW if files else 'w.caption==="' + APP + '"'
    def windows():
        return reader('reply(workspace.stackingOrder.filter(w=>w.pid===' + str(shell.pid)
            + '||' + match + ').map(w=>({x:w.frameGeometry.x,y:w.frameGeometry.y,'
            'width:w.frameGeometry.width,height:w.frameGeometry.height,dock:w.dock,'
            'probe:' + match + ',pid:w.pid,active:w.active,minimized:w.minimized})));')

    wait(lambda: 'true' in str(plasma.evaluateScript(
        'print(panels().length===1 && panels()[0].widgets("org.monet.fixture.load").length===1);')),
        'Test panel did not start')
    time.sleep(2)
    pointer = Pointer(Path(env['XDG_RUNTIME_DIR']) / 'monet-load', version=4)
    stack.callback(pointer.sock.close)
    status = targets('dock', 'menu', 'native')
    opened = windows()
    (output / 'geometry.json').write_text(json.dumps([status, opened], indent=2))
    print(status, opened, flush=True)
    panel = next(w for w in opened if w['dock'] and w['width'] >= 1000)
    plugin = 'org/monet/launcher/libmonetlauncherplugin.so'
    expected = (args.qml / plugin).resolve()
    if str(expected) not in Path(f'/proc/{shell.pid}/maps').read_text():
        raise RuntimeError('Wrong launcher module loaded')

    def click(rect, pos):
        pointer.point(rect['x'] + pos[0], rect['y'] + pos[1])
        time.sleep(.07)
        start = time.monotonic()
        pointer.click()
        pointer.point(1200, 60)
        return start

    def target(entry):
        if entry == 'dock':
            return panel, targets('dock')['dock']
        click(panel, targets('menu')['menu'])
        time.sleep(.35)
        page = targets('all', 'popup')
        popup = next(w for w in windows() if [w['width'], w['height']] == page['popup'])
        click(popup, page['all'])
        time.sleep(.24)
        listing = targets('row')
        return popup, listing['row']

    if files:
        files.observe(bus, output, wait)

    def events():
        path = folder / 'events.jsonl'
        records = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        if files:
            records.extend(files.activations())
            records.sort(key=lambda e: e['time'])
        return records
    def probes():
        return [w for w in windows() if w['probe']]

    if args.load:
        from launcher_load import start_load
        healthy = start_load(stack, output, stop)
    samples = []
    for pair in range(args.pairs):
        for entry in (['dock', 'menu'] if pair % 2 == 0 else ['menu', 'dock']):
            previous = len(events())
            for action in ('start', 'activate'):
                if action == 'activate':
                    if files:
                        files.control(reader, probes(), started[0]['pid'])
                    else:
                        (folder / 'hide').touch()
                    wait(lambda: any(w['minimized'] for w in probes()), 'Window did not minimize')
                rect, pos = target(entry)
                if args.load:
                    healthy()
                power = power_state()
                start = click(rect, pos)
                def received():
                    return [e for e in events()[previous:] if e['time'] >= start and e['event'] == 'active']
                try:
                    wait(received, 'No activation', 20)
                except RuntimeError:
                    pass
                time.sleep(.35)
                group = events()[previous:]
                started = [e for e in group if e['event'] == 'start']
                focused = received()
                shown = probes()
                if files and len(shown) == 1:
                    wait(lambda: files.ready(shown[0]['pid']), 'Files did not open the test folder')
                result = dict(pair=pair, entry=entry, action=action, click=start, power=power, processes=len(started), windows=len(shown),
                              activations=len(focused), elapsed_ms=round((focused[0]['time'] - start)*1000, 2) if focused else None)
                result['ok'] = (len(started) == len(shown) == len(focused) == 1 and shown[0]['active']
                                and not shown[0]['minimized'] and shown[0]['pid'] == started[0]['pid'] == focused[0]['pid'])
                with (output / 'clicks.jsonl').open('a') as log:
                    log.write(json.dumps(result) + '\n')
                print(result, flush=True)
                samples.append(result)
                if not result['ok']:
                    print(group, shown, flush=True)
                    break
            if files:
                if not result['ok']:
                    return samples, events()
                files.control(reader, probes(), started[0]['pid'], close=True)
            else:
                (folder / 'close').touch()
            wait(lambda: not probes(), 'Private client did not exit')
            time.sleep(.3)
            if not files:
                (folder / 'close').unlink()
    time.sleep(1.5)
    if args.load:
        healthy()
    return samples, events()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pairs', type=int, default=10, choices=range(1, 21))
    parser.add_argument('--files-preview', action='store_true',
                        help='Open and verify a 1,000-file folder in the installed account preview')
    parser.add_argument('--load', action='store_true',
                        help='Four shader compilers, a memory transfer and two local Opus streams')
    parser.add_argument('--menu', type=Path, required=True)
    parser.add_argument('--qml', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    before = power_state()
    with private_session() as env, ExitStack() as stack:
        folder = Path(env['HOME'])
        log = stack.enter_context((output / 'session.log').open('w'))
        env.update(QT_FORCE_STDERR_LOGGING='1', KWIN_COMPOSE='O2', LP_NUM_THREADS='2',
                   XDG_SESSION_TYPE='wayland', XDG_CURRENT_DESKTOP='KDE', QT_QPA_PLATFORMTHEME='kde')
        env.pop('QT_QUICK_BACKEND', None)
        env.pop('QT_QUICK_CONTROLS_STYLE', None)
        files = launcher_files.FilesProbe(env) if args.files_preview else None
        stage(env, args.menu, args.qml, files)
        ui = Path(env['XDG_DATA_HOME']) / 'plasma/plasmoids/org.monet.menu/contents/ui'
        menu_sources = {name: hashlib.sha256((ui / name).read_bytes()).hexdigest()
                        for name in ('main.qml', 'AppRow.qml', 'AppTile.qml')}
        binary = folder / 'kwin_wayland'
        shutil.copyfile(shutil.which('kwin_wayland'), binary)
        binary.chmod(0o700)
        def launch(command):
            proc = subprocess.Popen(command, env=env, start_new_session=True, stdout=log, stderr=log)
            stack.callback(stop, proc)
            return proc
        launch([str(binary), '--virtual', '--width', '1280', '--height', '900', '--no-lockscreen',
                '--no-global-shortcuts', '--no-kactivities', '--socket', 'monet-load'])
        wait(lambda: Path(env['XDG_RUNTIME_DIR'], 'monet-load').exists(), 'Private KWin did not start')
        env.update(QT_QPA_PLATFORM='wayland', WAYLAND_DISPLAY='monet-load')
        launch(['/usr/libexec/kactivitymanagerd'])
        shell = launch([private_plasmashell(env), '--no-respawn'])
        with patch.dict(os.environ, env, clear=True):
            rows, events = session(env, shell, folder, output, args, stack, files)
        (output / 'result.json').write_text(json.dumps(dict(samples=rows, events=events, loaded=args.load,
            client=launcher_files.APP if files else APP, cpus=sorted(os.sched_getaffinity(0)),
            menu=menu_sources['main.qml'], menu_sources=menu_sources,
            launcher=hashlib.sha256((args.qml / 'org/monet/launcher/libmonetlauncherplugin.so').read_bytes()).hexdigest(),
            power_before=before, power_after=power_state()), indent=2) + '\n')
        return int(len(rows) != args.pairs * 4 or any(not r['ok'] for r in rows)
                   or sum(e['event'] == 'start' for e in events) != args.pairs * 2
                   or sum(e['event'] == 'active' for e in events) != args.pairs * 4)


if __name__ == '__main__':
    if sys.argv[1:] in (['--client'], ['--files-client']):
        sys.exit(client(files=sys.argv[1] == '--files-client'))
    sys.exit(main())
