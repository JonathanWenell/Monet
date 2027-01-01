"""Observe actual widget state/helper launches on private native fixture services.

The staged copies add logging, shorten long periodic intervals and select the
fixture output. Production activity bindings and refresh functions stay intact.
"""
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time

import dbus
from PySide6.QtGui import QImage

ROOT = Path(__file__).resolve().parents[2]
name = sys.argv[1]
assert name in {'batteries', 'quick', 'brightness', 'nightlight', 'system', 'network', 'storage', 'played', 'frame', 'clock',
               'calendar', 'placard', 'sound', 'stacks', 'transfers', 'worldclock', 'weather', 'nowplaying'}
assert os.environ.get('QT_QPA_PLATFORM') == 'offscreen'
assert os.environ['HOME'].startswith('/tmp/monet-tests-')


def stop(process):
    process.terminate()
    try: process.wait(timeout=3)
    except subprocess.TimeoutExpired: process.kill(); process.wait()


with tempfile.TemporaryDirectory(prefix='monet-activity-widget-') as temporary:
    folder = Path(temporary)
    data = folder / 'data'; data.mkdir()
    helper_log = folder / 'commands.jsonl'
    env = dict(os.environ, XDG_DATA_HOME=str(data), WAYLAND_DISPLAY='monet-activity-test',
               DBUS_SYSTEM_BUS_ADDRESS=os.environ['DBUS_SESSION_BUS_ADDRESS'],
               QT_QPA_PLATFORMTHEME='kde', QT_FORCE_STDERR_LOGGING='1', QT_LOGGING_RULES='qml.debug=true')
    if name == 'transfers':
        env['XDG_STATE_HOME'] = str(folder / 'state')
        queue = folder / 'state/monet/files/transfers'
        queue.mkdir(parents=True)
        (folder / 'state/monet/store').mkdir()
        record = queue / 'job.json'
        record.write_text('paused')
        # A separate result file lets us deliberately withhold watcher events.
        payload = folder / 'transfers-result'

        def publish(state, store=None):
            temp = folder / 'result.tmp'
            temp.write_text(json.dumps(dict(state=state, store=store or [])))
            temp.replace(payload)

        publish('paused')
    if name == 'quick':
        config = folder / 'config'
        config.mkdir()
        env['XDG_CONFIG_HOME'] = str(config)
        # Use the same atomic replacement as monet-quick time-locale. A
        # direct in-place overwrite need not notify a directory watcher.
        def set_time_locale(value):
            subprocess.run(['kwriteconfig6', '--file', 'plasma-localerc', '--group', 'Formats',
                            '--key', 'LC_TIME', value], env=env, check=True, timeout=5)

        set_time_locale('en_US.UTF-8')
    package = data / 'plasma/plasmoids' / ('org.monet.' + name)
    shutil.copytree(ROOT / 'linux/share/plasma/plasmoids' / ('org.monet.' + name), package)
    ui = package / 'contents/ui'
    if name in ('brightness', 'nightlight'):
        for part in (ROOT / 'linux/share/plasma/plasmoids/org.monet.quick/contents/ui').glob('*.qml'):
            shutil.copy2(part, ui / part.name)
        shutil.copy2(ROOT / 'linux/share/monet/settings-app/DisplayBrightness.qml', ui)
    if name in ('quick', 'sound', 'brightness', 'nightlight'):
        shutil.copy2(ROOT / 'linux/share/monet/panel/PanelCustomizeAction.qml', ui / 'PanelCustomizeAction.qml')
        for part in ('MixerModel.qml', 'VolumeMixer.qml'):
            shutil.copy2(ROOT / 'linux/share/monet/settings-app' / part, ui / part)
    for part in (ROOT / 'linux/share/monet/widgets').iterdir():
        if part.is_file(): shutil.copy2(part, ui / part.name)
    helper = folder / 'helper'
    helper.write_text('''#!/usr/bin/python3
import json, os, sys, time
from pathlib import Path
name = Path(sys.argv[0]).name
args = sys.argv[1:]
with open(LOG, 'a') as output: output.write(json.dumps([name, args]) + '\\n')
command = args[0] if args else ''
result = {}
def hold_reply(kind):
    late = Path(__file__).with_name(kind + '-late')
    if late.exists():
        Path(__file__).with_name(kind + '-pending').touch()
        for _ in range(300):
            if not late.exists(): break
            time.sleep(.02)
        Path(__file__).with_name(kind + '-reply').touch()
if name == 'monet-quick':
    if command == 'listen': time.sleep(25); sys.exit(0)
    if command == 'notes': result = {}
    elif command == 'music': result = dict(apps=[], store='')
    elif command in ('outputs','played','batteries'): result = []
    elif command == 'power': result = dict(mode='automatic', modes=['automatic'], hasBattery=True)
    elif command == 'sound': result = dict(outputs=[], apps=[], inputs=[], microphone=None)
    elif command == 'keep-awake-status': result = dict(active=Path(__file__).with_name('awake-page').exists())
    elif args == ['quick-options', 'night']:
        result = dict(ok=True, enabled=Path(__file__).with_name('night-on').exists(), strength=45)
    elif args == ['status', 'display']:
        hold_reply('display')
        result = dict(brightness=0, legacyBrightness=True, night=False)
    elif args == ['quick-options', 'wifi-list']: result = dict(ok=True, enabled=True, networks=[])
    elif args == ['quick-options', 'bluetooth-list']: result = dict(ok=True, enabled=False, devices=[])
    elif args == ['status', 'bluetooth']:
        hold_reply('bluetooth')
        if not Path(__file__).with_name('bluetooth-restart').exists():
            result = dict(bluetooth=True, devices=[])
    elif args == ['status', 'wifi']:
        if not Path(__file__).with_name('network-restart').exists():
            result = dict(wifi=True, network='Fixture', lanConnected=False)
    elif command == 'status': result = dict(wifi=True, network='', bluetooth=False, night=False,
        quiet=Path(__file__).with_name('timed-quiet').exists(), quietIndefinite=False, quietUntil=int(time.time())+1800,
        volume=40, mic=30, brightness=50, keyboard=dict(level=2, levels=3) if Path(__file__).with_name('keyboard').exists() else None, light='mist')
elif name == 'monet-files-tools': result = dict(free=12345678, total=98765432)
elif name == 'monet-files': result = dict(groups=[], limited=False, folder=Path.home().as_uri())
elif name == 'monet-file-jobs':
    payload = Path(__file__).with_name('transfers-result')
    row = json.loads(payload.read_text())
    if command == 'cancel':
        row['state'] = 'cancelling'
        payload.write_text(json.dumps(row))
    result = dict(files=[dict(token='a'*32, name='Archive', kind='extract',
        destination=str(Path.home()/'Desktop'), destinationUrl=(Path.home()/'Desktop').as_uri(), state=row['state'],
        progress=-1, command='', updated=1, error='')], store=row['store'])
elif name == 'monet-graphics-use': result = dict(version=1, sleepingDevices=[])
elif name == 'monet-weather':
    from datetime import datetime, timedelta, timezone
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    days = [(today + timedelta(days=i)).strftime('%Y-%m-%d') for i in range(7)]
    hours = [(today + timedelta(hours=i)).strftime('%Y-%m-%dT%H:00') for i in range(168)]
    temp = 23 if Path(__file__).with_name('warm').exists() else 12
    result = dict(config=dict(place='Stockholm', latitude=59.3, longitude=18.1, places=[], fahrenheit=False),
        weather=dict(current=dict(temperature_2m=temp, is_day=1, weather_code=0),
            daily=dict(time=days, temperature_2m_max=[temp]*7, temperature_2m_min=[10]*7, weather_code=[1]*7),
            hourly=dict(time=hours, temperature_2m=[temp]*168, is_day=[1]*168, weather_code=[1]*168)),
        updated=time.time(), stale=False, problem='')
print(json.dumps(result))
'''.replace('LOG', repr(str(helper_log))))
    helper.chmod(0o700)
    for command in ('monet-quick', 'monet-files-tools', 'monet-files', 'monet-file-jobs', 'monet-weather', 'monet-graphics-use'):
        (folder / command).symlink_to(helper)
    for part in ui.glob('*.qml'):
        source = part.read_text().replace('@LIBEXECDIR@', str(folder)).replace('@BINDIR@', str(folder)).replace('@DATADIR@', '/usr/share')
        # Speed up only the long sampling intervals in disposable source copies.
        if name in ('brightness', 'nightlight'):
            # Keep the actual popup interval to distinguish an immediate
            # refresh on opening from a retry at the next watchdog tick.
            source = source.replace('interval: 30000', 'interval: 180')
        else:
            source = re.sub(r'interval: (?:10 \* 60 \* 1000|60 \* 1000|60000|3000|1000)(?!\d)', 'interval: 180', source)
        if part.name == 'QuickTools.qml':
            source = source.replace('interval: 5000', 'interval: 180')
        if name == 'sound' and part.name == 'main.qml':
            source = source.replace('!root.expanded ? 60000', '!root.expanded ? 180')
        if part.name == 'SessionActivity.qml':
            source = source.replace('property string outputName: Screen.name', 'property string outputName: "eDP-1"')
        part.write_text(source)
    sensors = {'system': '[cpu,cpuHeat,memory,memoryUsed,download,upload,gpu0,gpu1,gpuHeat0,gpuHeat1]',
               'network': '[download,upload,downloaded,uploaded]'}
    extra = {
        'batteries': '''state.levels = root.batteries.map(b => b.level);
            state.ready = activity.powerReady; state.loading = activity.powerLoading;''',
        'brightness': 'state.label = root.controlLabel; state.keyboard = root.info.keyboard?.level;',
        'nightlight': 'state.night = root.info.night; state.page = root.optionsPage;',
        'quick': '''state.battery = root.info.battery; state.power = activity.observePower;
            state.page = root.optionsPage; state.network = root.info.network; state.mixer = root.fixtureMixer;
            state.bluetooth = root.info.bluetooth; state.volume = root.info.volume;
            state.formatted = clockFormat.item?.time(new Date(2026, 9, 28, 18, 20)) || "";
            if (!fixtureBeat) Plasmoid.configuration.tiles = "network,bluetooth,night,quiet,awake,microphone";
            state.awake = tools.awake.active;
            state.wants = [tools.wantAwake, tools.wantMicrophone];
            const page = fixtureSwitch.count ? "" : fixturePower.count ? "power" : fixtureWifi.count ? "wifi" :
                fixtureBluetooth.count ? "bluetooth" : fixtureNight.count ? "night" : fixtureAwake.count ? "awake" : "";
            if (page && !root.optionsPage) root.openOptions(page, null);
            else if (!page && root.optionsPage) root.closeOptions();''',
        'clock': 'state.tick = minuteTick.running; state.notes = noteStore.active;',
        'calendar': 'state.notes = noteStore.active;',
        'placard': 'state.tick = minuteTick.running;',
        'nowplaying': 'state.at = fixtureRow.at; state.playing = fixtureRow.playing;',
        'frame': 'state.tick = changer.running;',
        'transfers': '''state.polling = watchdog.running; state.interval = watchdog.interval;
            state.job = root.localJobs[0]?.state; state.progress = root.localJobs[1]?.progress;
            state.visible = root.visibleLocalJobs.length;
            if (fixtureCancel.count && !fixtureSent) {
                fixtureSent = true;
                root.control("cancel", root.localJobs[0]);
                root.hideTransfer(root.localKey(root.localJobs[0]));
            }''',
        'weather': '''state.reading = shared.active;
            root.choosing = fixtureCitySearch.count > 0;
            if (fixtureForecast.count && !fixtureOpened) root.openDetails();
            if (!fixtureForecast.count && fixtureOpened) desktopDetails.closed();
            fixtureOpened = !!fixtureForecast.count;
            const forecast = root.inPanel ? root.fullRepresentationItem?.item : desktopDetails;
            state.popup = detailsPopup.visible; state.panel = root.inPanel;
            state.temperature = root.weather?.current?.temperature_2m;
            state.forecast = forecast?.weather ? {days:forecast.days.length, hour:forecast.hours?.[0]?.temperature,
                sampling:forecast.samplingActive,
                width:forecast.width, height:forecast.height, focus:forecast.activeFocus} : null;
            const search = fixtureFindSearch(root.fullRepresentationItem);
            if (search && root.choosing && search.visible && search.enabled) {
                search.Window.window.requestActivate();
                search.forceActiveFocus();
            }
            state.search = search ? {visible:search.visible, enabled:search.enabled,
                focused:search.activeFocus, cursor:search.cursorVisible} : null;''',
        'sound': '''state.request = root.soundRequest; state.serial = root.requestSerial;
            state.mixer = !!root.fullRepresentationItem?.nativeMixer; state.audio = audioLevel.nativeReady;
            state.fallback = root.readApps;''',
    }.get(name, '')
    if name in sensors: extra += 'state.sensors = ' + sensors[name] + '.map(s => s.sampling !== undefined ? s.active : s.enabled);'
    main = ui / 'main.qml'; source = main.read_text()
    if 'import Qt.labs.folderlistmodel' not in source:
        source = 'import Qt.labs.folderlistmodel\n' + source
    injection = '''
    property int fixtureBeat: 0
    FolderListModel { id: fixtureSwitch; folder: CONTROL; nameFilters: ["collapsed"]; showDirs: false }
    Timer {
        interval: 80; running: true; repeat: true
        onTriggered: {
            root.expanded = fixtureSwitch.count === 0;
            const state = {active: activity.active, native: activity.nativeReady,
                known: activity.nativeReady && activity.nativeState.displayKnown, expanded: root.expanded};
            EXTRA
            console.log("ACTIVITY_FIXTURE", JSON.stringify(state));
            if (root.fullRepresentationItem && root.fullRepresentationItem.width > 100 && fixtureBeat === 2)
                root.fullRepresentationItem.grabToImage(result => result.saveToFile(SNAPSHOT));
            fixtureBeat++;
        }
    }
'''.replace('EXTRA', extra).replace('SNAPSHOT', json.dumps(str(folder / 'widget.png'))).replace('CONTROL', json.dumps(folder.as_uri()))
    if name == 'worldclock':
        # Exercise the native Clock loaders in actual delegates, not an empty list.
        source = source.replace('Array.from(Plasmoid.configuration.zones || [])', '["Europe/Stockholm", "America/New_York"]')
    if name == 'quick':
        source = source.replace('sourceComponent: VolumeMixer {',
                                'onItemChanged: root.fixtureMixer = !!item\n                        sourceComponent: VolumeMixer {')
        injection += '    property bool fixtureMixer: false\n'
        injection += '    FolderListModel { id: fixturePower; folder: ' + json.dumps(folder.as_uri()) + '; nameFilters: ["power-page"]; showDirs: false }\n'
        injection += '    FolderListModel { id: fixtureNight; folder: ' + json.dumps(folder.as_uri()) + '; nameFilters: ["night-page"]; showDirs: false }\n'
        injection += '    FolderListModel { id: fixtureAwake; folder: ' + json.dumps(folder.as_uri()) + '; nameFilters: ["awake-page"]; showDirs: false }\n'
        injection += '    FolderListModel { id: fixtureWifi; folder: ' + json.dumps(folder.as_uri()) + '; nameFilters: ["wifi-page"]; showDirs: false }\n'
        injection += '    FolderListModel { id: fixtureBluetooth; folder: ' + json.dumps(folder.as_uri()) + '; nameFilters: ["bluetooth-page"]; showDirs: false }\n'
    if name == 'nowplaying':
        # Activity belongs to the actual media row, not the empty chooser.
        source = source.replace('id: players', 'id: players; onItemAdded: (index, item) => root.fixtureRow = item')
        source = source.replace('id: row', 'id: row; readonly property alias fixtureActivity: activity')
        injection = 'property var fixtureRow: null\n' + injection.replace(
            'const state =', 'const activity = root.fixtureRow?.fixtureActivity; if (!activity) return; const state =')
    if name == 'transfers':
        injection += '    property bool fixtureSent: false\n'
        injection += '    FolderListModel { id: fixtureCancel; folder: ' + json.dumps(folder.as_uri()) + '; nameFilters: ["cancel"]; showDirs: false }\n'
    if name == 'weather':
        # Exercise panel expansion with the same Plasma host as the desktop card.
        source = source.replace('readonly property bool inPanel: Plasmoid.formFactor',
                                'readonly property bool inPanel: fixturePanel.count > 0 || Plasmoid.formFactor')
        injection += '''
    property bool fixtureOpened: false
    FolderListModel { id: fixtureForecast; folder: CONTROL; nameFilters: ["forecast"]; showDirs: false }
    FolderListModel { id: fixturePanel; folder: CONTROL; nameFilters: ["panel"]; showDirs: false }
    FolderListModel { id: fixtureCitySearch; folder: CONTROL; nameFilters: ["choose-place"]; showDirs: false }
    function fixtureFindSearch(item) {
        if (!item) return null;
        if (item.objectName === "weatherPlaceSearch") return item;
        for (let child of item.children || []) {
            const found = fixtureFindSearch(child);
            if (found) return found;
        }
        return null;
    }
'''.replace('CONTROL', json.dumps(folder.as_uri()))
    source = source[:source.rfind('}')] + injection + '}\n'; main.write_text(source)
    with (folder/'fixture.log').open('w') as fixture_log, (folder/'widget.log').open('w') as widget_log:
        service = subprocess.Popen([os.environ['MONET_ACTIVITY_FIXTURE'], '--fixture'], env=env,
                                   stdout=subprocess.PIPE, stderr=fixture_log, text=True)
        widget = player = None
        try:
            assert select.select([service.stdout], [], [], 5)[0], 'Native fixture did not start'
            assert service.stdout.readline().strip() == 'READY', (folder/'fixture.log').read_text()
            control = dbus.Interface(dbus.SessionBus().get_object('org.monet.ActivityFixture', '/Fixture'), 'org.monet.ActivityFixture')
            if name == 'nowplaying':
                player = subprocess.Popen([sys.executable, str(ROOT / 'tests/fixtures/media-keys-wayland.py'),
                                           '--player', 'Video'], env=env, stdout=widget_log, stderr=widget_log)
            widget = subprocess.Popen(['plasmawindowed', 'org.monet.' + name], env=env, stdout=widget_log, stderr=widget_log)

            def states():
                result = []
                for line in (folder/'widget.log').read_text().splitlines():
                    if 'ACTIVITY_FIXTURE ' in line:
                        result.append(json.loads(line.split('ACTIVITY_FIXTURE ', 1)[1]))
                return result

            def until(predicate, seconds=5):
                deadline = time.monotonic() + seconds
                while time.monotonic() < deadline:
                    observed = states()
                    if observed and predicate(observed[-1]): return observed[-1]
                    assert widget.poll() is None, (folder/'widget.log').read_text()
                    time.sleep(.04)
                raise AssertionError((name, states()[-5:], (folder/'widget.log').read_text()))

            def commands():
                calls = [json.loads(line) for line in helper_log.read_text().splitlines()] if helper_log.exists() else []
                # The program-opening listener and saved panel-layout action
                # remain available while locked; neither is a sampling read.
                return [call for call in calls if call[1] and call[1][0] not in ('listen', 'bar-layout')]

            def paused():
                state = until(lambda s: s['native'] and s['known'] and not s['active'])
                if name == 'batteries': assert not state['ready'] and not state['loading'], state
                if name in sensors: assert not any(state['sensors']), state
                if name in ('clock','placard','frame'): assert not state['tick'], state
                if name in ('clock','calendar'): assert not state['notes'], state
                if name == 'weather': assert not state['reading'], state
                if name == 'transfers': assert not state['polling'], state
                if name == 'quick': assert not state['formatted'], state
                if name == 'sound': assert not state['mixer'] and not state['fallback'], state
                time.sleep(.25)  # Let already-submitted jobs finish; they need not be cancelled.
                before = len(commands()); metrics = json.loads(str(control.Metrics()))
                if name == 'nowplaying':
                    reads = media.PositionReads()
                time.sleep(.55)
                if name == 'nowplaying':
                    assert media.PositionReads() == reads, 'hidden player kept polling position'
                    assert states()[-1]['at'] == state['at'], 'hidden player kept advancing progress'
                assert len(commands()) == before, (name, commands()[before:])
                assert json.loads(str(control.Metrics())) == metrics, name

            until(lambda s: s['native'] and s['known'] and s['active'])
            if name == 'nowplaying':
                media = dbus.Interface(dbus.SessionBus().get_object('org.mpris.MediaPlayer2.Video',
                                       '/org/mpris/MediaPlayer2'), 'org.monet.TestPlayer')
                until(lambda s: s['playing'] and s['at'] >= 1_000_000)
            if name in ('brightness', 'nightlight'):
                display = name == 'brightness'
                scoped = ['status', 'display'] if display else ['quick-options', 'night']
                until(lambda s: s.get('label') == '50%' if display else s.get('night') is False)
                time.sleep(.4)
                marker = folder / 'collapsed'
                marker.touch()
                until(lambda s: not s['expanded'])
                time.sleep(.25)
                before = len(commands())
                (folder / ('keyboard' if display else 'night-on')).touch()
                until(lambda s: s.get('label') == '0%' if display else s.get('night') is True)
                until(lambda s: len(commands()) >= before + 2)
                assert all(args == scoped for _, args in commands()[before:]), commands()[before:]
                if display:
                    # A blocked compact read cannot hold up the keyboard row.
                    late = folder / 'display-late'
                    late.touch()
                    until(lambda s: (folder / 'display-pending').exists())
                    marker.unlink()
                    until(lambda s: s['expanded'] and s.get('keyboard') == 2 and s.get('label') == '50%', 2)
                    assert not (folder / 'display-reply').exists()
                    late.unlink()
                    until(lambda s: (folder / 'display-reply').exists())
                    time.sleep(.25)
                    assert states()[-1]['label'] == '50%'
                else:
                    marker.unlink()
                    until(lambda s: s['expanded'] and s['page'] == 'night' and s['night'])
                    (folder / 'night-on').unlink()
                    until(lambda s: s.get('night') is False)
                    assert all(args == scoped for _, args in commands()), commands()
            if name == 'transfers':
                until(lambda s: s.get('job') == 'paused' and s['polling'] and s['interval'] == 3000)
                time.sleep(.5)  # Drain discovery of both watched directories.
                before = len(commands())
                time.sleep(1.15)
                assert len(commands()) == before, commands()
                publish('running')
                temp = record.with_suffix('.tmp')
                temp.write_text('running')
                temp.replace(record)
                until(lambda s: s.get('job') == 'running', 1)
                # Missed event: current count is unchanged, and another writer
                # starts a download. Recover and keep its progress on fast reads.
                download = dict(token='b'*32, action='install', name='Download', state='running', updated=0, progress=.2, error='')
                publish('paused', [download])
                until(lambda s: s.get('progress') == .2 and s['interval'] == 1000, 3.8)
                publish('paused', [dict(download, progress=.8)])
                until(lambda s: s.get('progress') == .8, 1.65)
                publish('running')
                until(lambda s: s['interval'] == 3000 and s.get('job') == 'running', 1.65)
                (folder / 'cancel').touch()
                until(lambda s: s.get('job') == 'cancelling' and s['interval'] == 1000 and not s['visible'], 1.5)
                assert [args[0] for _,args in commands() if args[0] != 'status'] == ['cancel'], commands()
            if name == 'batteries': until(lambda s: s['ready'] and len(s['levels']) > 0)
            if name == 'quick':
                assert not states()[-1]['formatted']
                (folder / 'timed-quiet').touch()
                until(lambda s: 'PM' in s['formatted'])
                for value, expected in [('en_GB.UTF-8', '18:20'), ('en_US.UTF-8', 'PM'), ('en_GB.UTF-8', '18:20')]:
                    set_time_locale(value)
                    until(lambda s: expected in s['formatted'])
                # The optional tiles should stop polling when a detail covers them.
                until(lambda s: s.get('awake') is False and s['wants'] == [True, True]
                      and any(args == ['sound', 'devices'] for _, args in commands()))
                marker = folder / 'night-page'
                marker.touch()
                until(lambda s: s['page'] == 'night' and any(args == ['quick-options', 'night'] for _, args in commands()))
                time.sleep(.25)
                before = len(commands())
                time.sleep(.55)
                assert states()[-1]['wants'] == [False, False] and len(commands()) == before, commands()[before:]
                # Closing a detail clears optionsPage too. It must not be
                # mistaken for Back, which makes the tiles visible again.
                collapsed = folder / 'collapsed'
                collapsed.touch()
                until(lambda s: not s['expanded'] and not s['page'])
                time.sleep(.4)
                assert len(commands()) == before, commands()[before:]
                marker.unlink()
                collapsed.unlink()
                until(lambda s: s['expanded'] and not s['page'] and s['wants'] == [True, True]
                      and any(args == ['sound', 'devices'] for _, args in commands()[before:]))
                marker = folder / 'awake-page'
                marker.touch()
                until(lambda s: s['page'] == 'awake' and s['awake'])
                time.sleep(.25)  # Drain requests sent before the page opened.
                before = len(commands())
                time.sleep(.55)
                calls = [args for _, args in commands()[before:]]
                # StatusChanged keeps the panel current. No polling helper for a steady hold.
                assert states()[-1]['wants'] == [True, False] and not calls, calls
                marker.unlink()
                until(lambda s: not s['page'] and s['awake'] is False
                      and any(args == ['sound', 'devices'] for _, args in commands()[before:]))
                marker = folder / 'power-page'
                marker.touch()
                until(lambda s: s['page'] == 'power' and not s['formatted'] and any(args == ['power'] for _, args in commands()))
                time.sleep(.25)  # Drain requests sent before the page opened.
                before = len(commands())
                control.SetBattery(dbus.Double(62), dbus.Boolean(False))
                until(lambda s: s.get('battery') == 62)
                time.sleep(.55)
                # Changing battery zones may refresh the visible power profile.
                assert all(args == ['power'] for _, args in commands()[before:]), commands()[before:]
                marker.unlink()
                until(lambda s: not s['page'] and s['formatted'] and any(args == ['outputs'] for _, args in commands()[before:]))
                marker = folder / 'bluetooth-page'
                marker.touch()
                until(lambda s: s['page'] == 'bluetooth' and s.get('bluetooth') is True
                      and any(args == ['quick-options', 'bluetooth-list'] for _, args in commands()))
                restart = folder / 'bluetooth-restart'
                restart.touch()
                before = len(commands())
                until(lambda s: len(commands()) >= before + 2)
                assert all(args == ['status', 'bluetooth'] for _, args in commands()[before:]), commands()[before:]
                assert states()[-1]['bluetooth'] and states()[-1]['volume'] == 40, states()[-1]
                restart.unlink()
                # Leaving the detail must refresh the tiles immediately and
                # ignore a Bluetooth-only response that finishes afterwards.
                late = folder / 'bluetooth-late'
                reply = folder / 'bluetooth-reply'
                late.touch()
                until(lambda s: (folder / 'bluetooth-pending').exists())
                marker.unlink()
                until(lambda s: not s['page'] and s.get('bluetooth') is False)
                assert not reply.exists(), commands()[before:]
                late.unlink()
                until(lambda s: reply.exists())
                time.sleep(.25)
                assert states()[-1]['bluetooth'] is False and states()[-1]['mixer'], states()[-1]
                marker = folder / 'wifi-page'
                marker.touch()
                until(lambda s: s['page'] == 'wifi' and not s['mixer'] and s.get('network') == 'Fixture')
                time.sleep(.25)
                before = len(commands())
                until(lambda s: any(args == ['status', 'wifi'] for _, args in commands()[before:]))
                time.sleep(.4)
                assert all(args == ['status', 'wifi'] for _, args in commands()[before:]), commands()[before:]
                restart = folder / 'network-restart'
                restart.touch()
                until(lambda s: s.get('network') == '' and any(args == ['status', 'quick'] for _, args in commands()[before:]))
                restart.unlink()
                until(lambda s: s.get('network') == 'Fixture')
                marker.unlink()
                until(lambda s: not s['page'] and s['mixer'] and s['formatted'] and any(args == ['outputs'] for _, args in commands()[before:]))
            if name == 'weather':
                marker = folder / 'forecast'
                until(lambda s: s.get('temperature') == 12 and not s['forecast'] and not s['popup'])
                for temperature in (12, 23):
                    if temperature == 23:
                        (folder / 'warm').touch()
                        state = until(lambda s: s.get('temperature') == 23 and not s['popup'])
                        assert state['forecast']['hour'] == 12 and not state['forecast']['sampling'], state
                    marker.touch()
                    state = until(lambda s: s['popup'] and s['forecast'] and s['forecast'].get('hour') == temperature
                                  and s['forecast']['focus'])
                    detail = state['forecast']
                    assert detail['days'] == 7 and detail['width'] > 250 and detail['height'] > 250, detail
                    marker.unlink()
                    until(lambda s: not s['popup'] and s['forecast'] and not s['forecast']['sampling'])
                until(lambda s: s['search'] and not s['search']['visible'])
                (folder / 'choose-place').touch()
                until(lambda s: s['search'] and s['search']['visible'] and s['search']['focused'] and s['search']['cursor'])
                (folder / 'choose-place').unlink()
                hidden = until(lambda s: s['search'] and not s['search']['visible'])
                assert not any(hidden['search'][k] for k in ('enabled','focused','cursor')), hidden
                (folder / 'panel').touch()
                until(lambda s: s['panel'] and s['forecast'] and s['forecast'].get('days') == 7)
                (folder / 'collapsed').touch()
                until(lambda s: not s['expanded'] and (not s['forecast'] or not s['forecast']['sampling']))
                (folder / 'warm').unlink()
                until(lambda s: s.get('temperature') == 12)
                (folder / 'collapsed').unlink()
                until(lambda s: s['expanded'] and s['forecast'] and s['forecast'].get('hour') == 12)
            time.sleep(.5)
            visible = len(commands())
            control.SetLocked(True); paused()
            if name == 'nowplaying':
                media.SetReportedPosition(119_000_000)
            control.SetBattery(dbus.Double(37), dbus.Boolean(True))
            control.SetLocked(False)
            resumed = until(lambda s: s['active'])
            if name == 'nowplaying':
                # The last second asks the player instead of extrapolating.
                reads = media.PositionReads()
                until(lambda s: s['at'] == 119_000_000 and media.PositionReads() > reads)
            if name in sensors: assert all(resumed['sensors']), resumed
            if name == 'batteries': until(lambda s: s['ready'] and 37 in s['levels'])
            if name == 'sound':
                mixed = until(lambda s: s['mixer'] or s['fallback'])['mixer']
                (folder / 'collapsed').touch()
                state = until(lambda s: not s['expanded'] and not s['mixer'] and not s['fallback'])
                time.sleep(.25)
                before = len(commands())
                if not state['audio']:
                    # The legacy device watchdog must not list every app.
                    until(lambda s: len(commands()) > before)
                    assert all(args == ['sound', 'devices'] for _, args in commands()[before:]), commands()[before:]
                before = len(commands())
                (folder / 'collapsed').unlink()
                if mixed:
                    until(lambda s: s['mixer'])
                else:
                    until(lambda s: s['fallback'] and any(args == ['sound'] for _, args in commands()[before:]))
            if name == 'quick': until(lambda s: s.get('battery') == 37)
            if name in ('storage','played','clock','calendar','sound','stacks','transfers','weather'):
                deadline = time.monotonic() + 3
                while len(commands()) <= visible and time.monotonic() < deadline: time.sleep(.05)
                assert len(commands()) > visible, (name, 'no fresh read after resume', commands())
            assert control.SetMode('eDP-1', dbus.UInt32(3)); paused()
            if name == 'nowplaying':
                media.SetReportedPosition(42_000_000)
                media.Pause(dbus_interface='org.mpris.MediaPlayer2.Player')
            assert control.SetMode('eDP-1', dbus.UInt32(0)); until(lambda s: s['active'])
            if name == 'nowplaying':
                until(lambda s: not s['playing'] and s['at'] == 42_000_000)
                media.Play(dbus_interface='org.mpris.MediaPlayer2.Player')
                until(lambda s: s['at'] > 42_000_000)
            time.sleep(.2)
            if name in ('quick', 'clock', 'transfers'):
                (folder / 'collapsed').touch()
                state = until(lambda s: not s['expanded'])
                assert state['active'], state
                if name == 'clock': assert not state['notes'] and state['tick'], state
                if name == 'quick': assert not state['power'] and not state['formatted'], state
                if name == 'transfers': assert not state['polling'], state
                time.sleep(.25)
                before = len(commands()); metrics = json.loads(str(control.Metrics()))
                time.sleep(.55)
                assert len(commands()) == before, (name, 'closed popup still polls', commands()[before:])
                assert json.loads(str(control.Metrics())) == metrics, (name, 'closed popup still reads power')
                if name == 'quick':
                    # Preserve the initial snapshot while the grouped button is
                    # closed. It has no status label to refresh on resume.
                    control.SetLocked(True); paused()
                    control.SetLocked(False); until(lambda s: s['active'])
                    time.sleep(.5)
                    assert len(commands()) == before, (name, 'closed popup queried on resume', commands()[before:])
                    set_time_locale('en_US.UTF-8')
                if name == 'transfers': publish('cancelled')
                (folder / 'collapsed').unlink(); until(lambda s: s['expanded'])
                if name == 'quick':
                    until(lambda s: 'PM' in s['formatted'] and any(args == ['outputs'] for _, args in commands()[before:])
                          and any(args == ['status', 'quick'] for _, args in commands()[before:]))
                if name == 'transfers':
                    until(lambda s: s.get('job') == 'cancelled' and not s['visible'] and not s['polling'], 1)
            assert not any(args and args[0] == 'batteries' for command,args in commands()), commands()
            metrics = json.loads(str(control.Metrics())); assert metrics['modeRequests'] == 0, metrics
            errors = ('is not a type','is not installed','TypeError:','ReferenceError:',
                      'Cannot assign to non-existent property','Unable to assign', 'Cannot assign object')
            log = (folder/'widget.log').read_text()
            assert not any(error in log for error in errors), log
            assert (folder/'widget.png').exists(), log
            image = QImage(str(folder/'widget.png')); assert image.width() > 100 and image.height() > 80, image.size()
            print(json.dumps(dict(widget=name, helperCalls=len(commands()), nativeMetrics=metrics, rendered=[image.width(),image.height()])))
        finally:
            if widget is not None: stop(widget)
            if player is not None: stop(player)
            stop(service); service.stdout.close()
            if os.environ.get('MONET_ACTIVITY_CAPTURE'):
                destination = Path(os.environ['MONET_ACTIVITY_CAPTURE']) / name; destination.mkdir(parents=True, exist_ok=True)
                for filename in ('widget.log', 'widget.png', 'fixture.log', 'commands.jsonl'):
                    if (folder/filename).exists(): shutil.copy2(folder/filename, destination/filename)
