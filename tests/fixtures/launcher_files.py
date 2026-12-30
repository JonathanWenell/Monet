"""Observe the installed Files preview on the load fixture's disposable desktop."""
import json
import os
from pathlib import Path
import time


APP = 'org.kde.dolphin'
WINDOW = 'w.normalWindow && String(w.resourceClass).includes("dolphin")'


def launch():
    program = os.environ['MONET_TEST_FILES_LAUNCHER']
    os.execv(program, [program, '--new-window', str(Path.home() / 'Workload')])


class FilesProbe:
    def __init__(self, env):
        # Resolve the account preview before switching to the disposable HOME.
        config = Path.home() / '.local/libexec/monet-desktop-preview/native-preview.json'
        manifest = json.loads(config.read_text())
        self.binary = Path(manifest['components']['dolphin']['executable']).resolve(strict=True)
        env['MONET_TEST_FILES_LAUNCHER'] = str(Path.home() / '.local/bin/dolphin')
        self.folder = Path(env['HOME']) / 'Workload'
        self.folder.mkdir()
        for i in range(1000):
            (self.folder / f'{i}.txt').touch()

    def observe(self, bus, output, wait):
        import dbus
        self.bus = bus
        self.daemon = dbus.Interface(bus.get_object('org.freedesktop.DBus', '/org/freedesktop/DBus'),
                                     'org.freedesktop.DBus')
        self.log = output / 'session.log'
        self.offset = time.time() - time.monotonic()
        script = self.folder.parent / 'observe.js'
        script.write_text('workspace.windowActivated.connect(w => { if (w && ' + WINDOW + ') '
                          'console.warn("FILES_FOCUS", JSON.stringify({pid:w.pid, wall:Date.now()})); });\n'
                          'console.warn("FILES_OBSERVER_READY");\n')
        scripting = dbus.Interface(bus.get_object('org.kde.KWin', '/Scripting'), 'org.kde.kwin.Scripting')
        if int(scripting.loadScript(str(script))) < 0:
            raise RuntimeError('Could not load Files observer')
        scripting.start()
        wait(lambda: 'FILES_OBSERVER_READY' in self.log.read_text(), 'Missing private KWin observer')

    def activations(self):
        if abs(time.time() - time.monotonic() - self.offset) > .05:
            raise RuntimeError('Clock changed during activation timing')
        for line in self.log.read_text().splitlines():
            if 'FILES_FOCUS {' in line:
                focus = json.loads(line.split('FILES_FOCUS ', 1)[1])
                yield dict(event='active', time=focus['wall'] / 1000 - self.offset, pid=focus['pid'])

    def ready(self, pid):
        import dbus
        if Path(f'/proc/{pid}/exe').resolve() != self.binary:
            raise RuntimeError('Files did not use the installed preview')
        for service in self.bus.list_names():
            if not str(service).startswith('org.kde.dolphin-'):
                continue
            try:
                if int(self.daemon.GetConnectionUnixProcessID(service)) != pid:
                    continue
                window = self.bus.get_object(service, '/dolphin/Dolphin_1')
                state = json.loads(str(window.monetFilesState(
                    dbus_interface='org.kde.dolphin.MainWindow', timeout=.5)))
                return state and state['tabs'][state['active']]['folders'] == [str(self.folder)]
            except (dbus.DBusException, ValueError, TypeError, KeyError, IndexError):
                continue
        return False

    def control(self, reader, shown, pid, *, close=False):
        # Only the verified process, on this private KWin, displaying the test folder.
        if len(shown) != 1 or shown[0]['pid'] != pid or not self.ready(pid):
            raise RuntimeError('Unexpected Files window in the private session')
        action = 'w.closeWindow()' if close else 'w.minimized=true'
        if not reader('let w=workspace.stackingOrder.find(w=>' + WINDOW + ' && w.pid===' + str(int(pid))
                      + '); if(w){' + action + ';reply(true)}else{reply(false)}'):
            raise RuntimeError('Files window disappeared')
