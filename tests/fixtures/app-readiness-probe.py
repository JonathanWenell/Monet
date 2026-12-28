#!/usr/bin/python3
"""Observe the real Settings/Store process without adding production timers.

Both revisions run through the same Qt probe. Ready means initial data has
settled and a subsequent frame was submitted, not that remote artwork arrived.
Only helper command names/counts and exit codes are recorded, never arguments.
"""
import argparse
import json
import os
from pathlib import Path
import runpy
import resource
import subprocess
import sys
import time

STARTED = time.monotonic()
CPU_STARTED = time.process_time()
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('app', choices=('settings', 'store'))
parser.add_argument('helper', type=Path)
parser.add_argument('--settings-page', choices=('power', 'light', 'updates', 'storage'), default='power')
args = parser.parse_args()

from PySide6.QtCore import QObject, QProcess, QTimer, Qt, Slot
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow

counts = {'started': 0, 'finished': 0, 'failed': 0, 'commands': {}}
process_start = QProcess.start
engine_load = QQmlApplicationEngine.load
original_run = subprocess.run
observers = []


def event(phase, **details):
    print('MONET_READINESS ' + json.dumps(dict(phase=phase, elapsed_ms=round(
        (time.monotonic() - STARTED) * 1000, 3), **details)), flush=True)


def readonly_run(command, *positional, **options):
    # A measurement must never refresh the real machine's Flatpak metadata.
    # The installed-app listing still reads the actual system installation.
    if isinstance(command, (list, tuple)) and command and Path(str(command[0])).name == 'flatpak':
        if command[1:2] != ['list']:
            event('metadata-refresh-suppressed')
            return subprocess.CompletedProcess(command, 1, stdout='', stderr='benchmark: metadata refresh disabled')
    return original_run(command, *positional, **options)


def offline(event, _args):
    # Patching urlopen here would preload the HTTP client for every app
    # and hide changes to the Store's local startup path.
    if event == 'urllib.Request':
        from urllib.error import URLError
        raise URLError('benchmark: optional network data disabled')


def track_start(process, *positional):
    label = str(positional[1][0]) if len(positional) > 1 and positional[1] else 'unknown'
    if (label == '--signal=KILL' and len(positional[1]) >= 4
            and positional[1][3] in ('power-overview', 'updates-overview', 'storage-overview', 'storage-details',
                                     'storage-disks')):
        label = positional[1][3]
    # The first argument is an internal command, not file names/URLs/passwords.
    label = label if label.replace('-', '').isalnum() and len(label) < 48 else 'other'
    counts['started'] += 1
    counts['commands'][label] = counts['commands'].get(label, 0) + 1
    done = False

    def finished(code, *_):
        nonlocal done
        if done: return
        done = True
        counts['finished'] += 1
        if code: counts['failed'] += 1

    def failed(error):
        if error == QProcess.FailedToStart: finished(-1)

    process.finished.connect(finished)
    process.errorOccurred.connect(failed)
    return process_start(process, *positional)


class Observer(QObject):
    def __init__(self, engine, window):
        super().__init__(window)
        self.window = window
        self.first = False
        self.ready = False
        self.awaiting_ready_frame = False
        # A battery reading can arrive even if the command loading the
        # actual policy failed. Wait for the controls as well as the queue.
        # A populated Store schedules Home after receiving the catalog.
        # Older revisions built it synchronously. An empty catalog shows
        # its recovery controls without ever building Home.
        expression = 'loaded && (typeof homeDirty === "undefined" || empty || !homeDirty)'
        if args.app == 'settings':
            self.page = window.findChild(QObject, 'settingsPageLoader')
            status = {
                'power': ('page === "power" && Object.prototype.hasOwnProperty.call(info, "battery")'
                          ' && typeof powerInfo.hasBattery === "boolean" && !!powerInfo.ac'
                          ' && keepAwakeTick > 0 && !returnReadProblem'),
                'light': ('page === "light" && !photoLoading && typeof info.light === "string" && '
                          'typeof prefs.series === "string" && typeof photoInfo.failed === "boolean"'),
                'storage': ('page === "storage" && storageLoaded && storageInfo.total > 0 && '
                            'disksLoaded && !checkingDisks && !diskReadFailed'),
                'updates': ('page === "updates" && !updateHistoryBusy && previousCheckState !== "loading"'
                            ' && whatsNew.items && whatsNew.items.length > 0'
                            ' && typeof resetState.pending === "boolean" && typeof pc.monet === "string"'),
            }[args.settings_page]
            expression = ('pageReady && !loadScheduled && !statusBusy && '
                          'Object.keys(waiting).length === 0 && ' + status)
        self.expression = QQmlExpression(engine.rootContext(), window, expression, self)
        self.expression.setNotifyOnValueChanged(True)
        # Store sets loaded before marking Home dirty in the same handler.
        # Evaluate the settled state after that handler has returned.
        self.expression.valueChanged.connect(self.check, Qt.QueuedConnection if args.app == 'store' else Qt.AutoConnection)
        window.frameSwapped.connect(self.frame, Qt.QueuedConnection)
        self.timer = QTimer(self); self.timer.setInterval(10); self.timer.timeout.connect(self.check)
        self.timer.start()
        event('window-created')

    @Slot()
    def frame(self):
        if not self.first:
            self.first = True
            event('first-frame')
        if self.awaiting_ready_frame:
            self.awaiting_ready_frame = False
            self.timer.stop()
            children = resource.getrusage(resource.RUSAGE_CHILDREN)
            event('ready-frame', helpers=dict(counts),
                child_cpu_ms=round((children.ru_utime + children.ru_stime) * 1000, 3), process_cpu_ms=round(
                1000 * (time.process_time() - CPU_STARTED), 3), peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            if os.environ.get('MONET_READINESS_CAPTURE'):
                try:
                    event('capture-complete', ok=self.window.grabWindow().save(os.environ['MONET_READINESS_CAPTURE']))
                except (AttributeError, RuntimeError) as error:
                    event('capture-complete', ok=False, message=str(error))

    @Slot()
    def synced(self):
        self.awaiting_ready_frame = True

    @Slot()
    def check(self):
        if self.ready: return
        result, undefined = self.expression.evaluate()
        if self.expression.hasError():
            event('probe-error', message=self.expression.error().description()); self.timer.stop(); return
        settled = bool(result) and not undefined
        if args.app == 'settings':
            settled = settled and self.first and counts['started'] == counts['finished']
            if settled and self.page is not None:
                # The loader can still be fading and moving after its reads finish.
                settled = self.page.opacity() == 1 and not self.page.property('shift')
        if settled:
            self.ready = True
            # The GUI queue may still contain swaps from before the last
            # reply. Only accept a swap after the next scene graph sync.
            once = Qt.ConnectionType(Qt.QueuedConnection.value | Qt.SingleShotConnection.value)
            self.window.afterSynchronizing.connect(self.synced, once)
            event('initial-data-settled', helpers=dict(counts))
            self.window.update()


def observe_load(engine, *positional, **options):
    result = engine_load(engine, *positional, **options)
    for window in engine.rootObjects():
        if hasattr(window, 'frameSwapped'):
            observers.append(Observer(engine, window))
    return result


subprocess.run = readonly_run
sys.addaudithook(offline)
QProcess.start = track_start
QQmlApplicationEngine.load = observe_load
sys.argv = [str(args.helper), *([args.settings_page] if args.app == 'settings' else [])]
# Python starts scripts with the resolved script directory on sys.path.
# Installed preview shortcuts can link to separate, versioned helper trees.
sys.path.insert(0, str(args.helper.resolve().parent))
event('probe-ready')
runpy.run_path(str(args.helper), run_name='__main__')
