"""Inactive QML stores defer reads while preserving queued preference writes."""
import json
import os
from pathlib import Path
import py_compile
import shutil
import sys
import tempfile
import time

from PySide6.QtCore import QMetaObject, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parents[2]
assert os.environ['HOME'].startswith('/tmp/monet-tests-')
app = QGuiApplication([])
with tempfile.TemporaryDirectory(prefix='monet-activity-stores-') as temporary:
    folder = Path(temporary); log = folder / 'calls.jsonl'; preferences = folder / 'weather.json'
    config, cache = [Path(os.environ[key])/'monet/weather.json' for key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME')]
    note_file = Path(os.environ['XDG_DATA_HOME']) / 'monet/notes.json'
    for path in (config, cache, note_file):
        assert path.is_relative_to(Path.home().parent)
        path.parent.mkdir(parents=True, exist_ok=True)
    for part in (ROOT / 'linux/share/monet/widgets').iterdir():
        if part.is_file(): shutil.copy2(part, folder / part.name)
    shutil.copy2(ROOT / 'linux/share/plasma/plasmoids/org.monet.weather/contents/ui/WeatherStore.qml', folder / 'WeatherStore.qml')
    # Match the installed helper. Each note still starts a fresh process, but
    # parsing the entire command suite on every read can dominate a busy shard.
    launcher = folder / 'monet-quick'
    source = folder / 'monet_quick.py'
    shutil.copyfile(ROOT / 'linux/launchers/monet-quick', launcher)
    shutil.copyfile(ROOT / 'linux/libexec/monet-quick', source)
    py_compile.compile(str(source), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
    script = folder / 'helper'
    script.write_text('''#!/usr/bin/python3
import json, subprocess, sys, time
from pathlib import Path
def hold_snapshot(hold, ready):
    # The fixture must see the queued follow-up before releasing this reply.
    hold.with_name(ready).touch()
    deadline = time.monotonic() + 15
    while hold.exists():
        if time.monotonic() >= deadline: raise SystemExit('Snapshot was never released')
        time.sleep(.01)

name, args = Path(sys.argv[0]).name, sys.argv[1:]
with open(LOG, 'a') as output: output.write(json.dumps([name, args]) + '\\n')
time.sleep(.08)
if name == 'notes':
    if args == ['notes'] and Path(__file__).with_name('fail-read').exists():
        raise SystemExit(1)
    hold = Path(__file__).with_name('hold-read')
    if args == ['notes'] and hold.exists():
        result = subprocess.run([sys.executable, REAL, *args], stdout=subprocess.PIPE)
        hold_snapshot(hold, 'snapshot-ready')
        sys.stdout.buffer.write(result.stdout)
        raise SystemExit(result.returncode)
    raise SystemExit(subprocess.run([sys.executable, REAL, *args]).returncode)
file = Path(PREFS)
config = json.loads(file.read_text()) if file.exists() else dict(place='',latitude=0,longitude=0,places=[],fahrenheit=False)
if args[0] == 'set':
    config.update(json.loads(bytes.fromhex(args[1])))
    file.write_text(json.dumps(config))
hold = file.with_name('hold-weather')
if args == ['status'] and hold.exists():
    hold_snapshot(hold, 'weather-ready')
now = time.time()
print(json.dumps(dict(config=config,weather={"current":{}},updated=now,validUntil=now+1800,stale=False,problem='')))
'''.replace('LOG', repr(str(log))).replace('REAL', repr(str(launcher))).replace('PREFS', repr(str(preferences))))
    script.chmod(0o700)
    for name in ('notes','weather'): (folder / name).symlink_to(script)
    path = folder / 'Stores.qml'
    path.write_text('''import QtQuick
Item {
    property bool sampling: false
    property int pendingNotes: notes.writing
    property int pendingWeather: weather.queue.length + (weather.inFlight ? 1 : 0)
    property bool notesLoaded: notes.loaded
    property bool readingNotes: notes.reading
    property bool readPending: notes.readPending
    property bool watchingNotes: !!notes.watch
    property string firstNote: notes.noteFor(new Date(2026, 10, 5))
    property bool weatherLoaded: weather.loaded
    property string place: weather.config.place
    NoteStore { id: notes; helper: NOTE_HELPER; active: sampling }
    WeatherStore { id: weather; helper: WEATHER_HELPER; active: sampling }
    function writeWhileInactive() {
        notes.write(new Date(2026, 10, 5), "Saved while inactive", "none");
        notes.write(new Date(2026, 10, 6), "Second queued note", "weekly");
        weather.refresh(); weather.seed({place: "Deferred legacy seed"});
        weather.write({place:"Stockholm",latitude:59.3,longitude:18.1});
        weather.write({fahrenheit:true});
    }
    function requestReads() { notes.refresh(); weather.refresh(); }
    function emptySeed() { weather.seed({place:""}); }
    function tickNotes() { notes.refresh(true); }
    function openNotes() { notes.refresh(); }
    function expireNotes() { notes.lastReadAt = Date.now() - 300001; notes.refresh(true); }
    function tickWeather() { weather.poll.triggered(); }
    function expireWeather() { weather.validUntil = Date.now()/1000 - 1; weather.poll.triggered(); }
    function openWeather() { weather.refresh(); }
    function retryWeather() { weather.retry(); }
}'''.replace('NOTE_HELPER', json.dumps(str(folder/'notes'))).replace('WEATHER_HELPER', json.dumps(str(folder/'weather'))))
    engine = QQmlApplicationEngine(); errors = []
    engine.warnings.connect(lambda values: errors.extend(v.toString() for v in values))
    engine.load(QUrl.fromLocalFile(str(path))); assert engine.rootObjects(), errors
    root = engine.rootObjects()[0]

    def until(predicate):
        # Process events until the real reply arrives, including serial writes.
        # Allow slow process creation without adding any delay to a fast run.
        deadline = time.monotonic() + 10
        while not predicate():
            if time.monotonic() >= deadline:
                state = {name: root.property(name) for name in
                         ('sampling', 'pendingNotes', 'pendingWeather', 'readingNotes', 'readPending')}
                raise AssertionError((state, errors, log.read_text() if log.exists() else 'no calls'))
            QTest.qWait(20)

    def calls(): return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    try:
        QTest.qWait(150); assert calls() == [], calls()
        assert not root.property('watchingNotes')
        QMetaObject.invokeMethod(root, 'writeWhileInactive')
        until(lambda: root.property('pendingNotes') == 0 and root.property('pendingWeather') == 1)
        # Seed is deferred; both explicit weather writes and both real note saves finish.
        saved = json.loads((Path(os.environ['XDG_DATA_HOME'])/'monet/notes.json').read_text())
        assert saved['2026-11-05'] == 'Saved while inactive', saved
        assert saved['2026-11-06'] == dict(text='Second queued note', repeat='weekly'), saved
        assert json.loads(preferences.read_text())['fahrenheit'] is True
        assert len([args for command,args in calls() if command == 'notes' and args[0] == 'note']) == 2
        assert len([args for command,args in calls() if command == 'weather' and args[0] == 'set']) == 2
        assert not any(args[0] in ('notes', 'status', 'seed') for command,args in calls()), calls()
        QMetaObject.invokeMethod(root, 'requestReads'); QTest.qWait(200)
        before = calls(); assert len(before) == 4, before
        root.setProperty('sampling', True)
        until(lambda: root.property('notesLoaded') and root.property('weatherLoaded') and root.property('pendingWeather') == 0)
        assert any(args[0] == 'notes' for command,args in calls())
        assert any(args[0] == 'seed' for command,args in calls())
        assert any(args[0] == 'status' for command,args in calls())
        # Both watched paths must be present before the store trusts its deadline.
        for path in (config, cache):
            path.write_text('{}')

        def weather_calls():
            return [args[0] for command, args in calls() if command == 'weather']

        def expect_read(action, command='status'):
            QTest.qWait(240)  # Plasma retires a disconnected command source asynchronously.
            before = len(weather_calls())
            action()
            until(lambda: len(weather_calls()) > before and not root.property('pendingWeather'))
            assert weather_calls()[-1] == command

        # Let both directory monitors settle, then trigger the real minute callback.
        QTest.qWait(550)
        until(lambda: not root.property('pendingWeather'))
        before = weather_calls()
        root.emptySeed()
        for _ in range(5): root.tickWeather()
        QTest.qWait(220)
        assert weather_calls() == before, weather_calls()
        expect_read(root.openWeather)
        expect_read(root.retryWeather, 'refresh')
        expect_read(root.expireWeather)
        root.setProperty('sampling', False)
        expect_read(lambda: root.setProperty('sampling', True))
        for path in (config, cache):
            replacement = path.with_suffix('.tmp')
            replacement.write_text('{"changed":true}')
            expect_read(lambda: replacement.replace(path))
        # A second widget changed place after the running helper took its
        # snapshot. Reconnecting too early replays Plasma's cached old answer.
        QTest.qWait(240)
        hold_weather = folder / 'hold-weather'
        hold_weather.touch()
        before = len(weather_calls())
        root.openWeather()
        until((folder / 'weather-ready').exists)
        preferences.write_text(json.dumps(dict(place='Gothenburg')))
        replacement = config.with_suffix('.tmp')
        replacement.write_text(preferences.read_text())
        replacement.replace(config)
        until(lambda: root.property('pendingWeather') == 2)
        hold_weather.unlink()
        until(lambda: not root.property('pendingWeather') and root.property('place') == 'Gothenburg')
        assert weather_calls()[before:] == ['status', 'status'], weather_calls()
        expect_read(cache.unlink)
        expect_read(root.tickWeather)

        def note_reads():
            return sum(command == 'notes' and args == ['notes'] for command, args in calls())

        def expect_notes(action, text):
            QTest.qWait(240)
            before = note_reads()
            action()
            until(lambda: note_reads() > before and not root.property('readingNotes')
                  and root.property('firstNote') == text)

        original = 'Saved while inactive'
        expect_notes(root.openNotes, original)
        before = note_reads()
        for _ in range(4): root.tickNotes()
        QTest.qWait(300)
        assert note_reads() == before, calls()
        expect_notes(root.expireNotes, original)
        for text in ('Changed', 'Updated'):
            replacement = note_file.with_suffix('.tmp')
            replacement.write_text(json.dumps({'2026-11-05': text}))
            expect_notes(lambda: replacement.replace(note_file), text)
        expect_notes(note_file.unlink, '')
        expect_notes(root.tickNotes, '')  # No watched file, retain the short fallback.
        expect_notes(lambda: note_file.write_text(json.dumps({'2026-11-05': original})), original)
        failure = folder / 'fail-read'
        failure.touch()
        expect_notes(root.openNotes, original)
        failure.unlink()
        expect_notes(root.tickNotes, original)
        root.setProperty('sampling', False)
        before = note_reads()
        replacement = note_file.with_suffix('.tmp')
        replacement.write_text(json.dumps({'2026-11-05': 'On resume'}))
        replacement.replace(note_file)
        QTest.qWait(350)
        assert note_reads() == before, calls()
        assert not root.property('watchingNotes')
        expect_notes(lambda: root.setProperty('sampling', True), 'On resume')
        assert root.property('watchingNotes')
        # A second widget may save after the helper took its snapshot. The
        # pending refresh must fetch new data even when Plasma caches a result.
        QTest.qWait(240)
        hold = folder / 'hold-read'
        hold.touch()
        root.openNotes()
        until((folder / 'snapshot-ready').exists)
        replacement.write_text(json.dumps({'2026-11-05': 'During read'}))
        replacement.replace(note_file)
        until(lambda: root.property('readPending'))
        hold.unlink()
        until(lambda: root.property('firstNote') == 'During read' and not root.property('readingNotes'))
        assert not errors, errors
        print(json.dumps(dict(inactiveNoteSaves=2, inactiveWeatherWrites=2, deferredReads='resumed')))
    finally:
        engine.deleteLater(); QTest.qWait(30)
