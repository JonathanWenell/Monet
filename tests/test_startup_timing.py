"""The actual Store process paints before its catalog worker starts."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import ast
import select
import time

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "linux" and shutil.which("dbus-daemon"), "requires private Linux session")
class SessionStartup(unittest.TestCase):
    def stage_revision_session(self, root, env):
        helpers = root / 'helpers'; helpers.mkdir()
        events = root / 'events'
        share = root / 'share'; (share / 'monet').mkdir(parents=True)
        (share / 'monet/desktop-revision').write_text('unchanged-qml\n')
        revision = share / 'monet/session-revision'; revision.write_text('build-a\n')
        stub = helpers / 'stub'
        stub.write_text('''#!/usr/bin/python3
import os,sys
from pathlib import Path
name=Path(sys.argv[0]).name
command=sys.argv[1] if len(sys.argv)>1 else ''
def record(event):
    with open(os.environ['MONET_SESSION_EVENTS'],'a') as out: out.write(event+'\\n')
if name=='monet-quick' and command=='zen':
    record('zen-login' if '--login' in sys.argv else 'zen-later')
    if Path(os.environ['MONET_ZEN_FAIL']).exists(): sys.exit(1)
elif name=='monet-quick' and command=='trip-apps-again': record('restore')
elif name=='monet-quick' and command=='older-pc': print('no')
elif name=='monet' and command in ('version','--version'): print('monet 0.9.8-8')
elif name=='monet-files' and command=='stacks-reconcile': record('stacks')
''')
        stub.chmod(0o755)
        for name in ('monet','monet-quick','monet-files','monet-look','monet-light','monet-profile',
                     'monet-widgets','notify-send','systemd-run'):
            (helpers / name).symlink_to(stub)
        session = root / 'monet-session'
        session.write_text((ROOT / 'linux/libexec/monet-session').read_text().replace('@BINDIR@', str(helpers))
                           .replace('@LIBEXECDIR@', str(helpers)).replace('@DATADIR@', str(share)))
        env.update(PATH=str(helpers)+os.pathsep+env['PATH'], MONET_SESSION_EVENTS=str(events), MONET_ZEN_FAIL=str(root/'fail'))
        return session, events, revision

    def test_same_version_rebuild_prepares_zen_before_restore_and_failed_preparation_retries(self):
        from tools.test import private_session, stop
        with tempfile.TemporaryDirectory() as folder, private_session() as env:
            root = Path(folder)
            session, events, revision = self.stage_revision_session(root, env)
            receipt = Path(env['XDG_CACHE_HOME']) / 'monet/zen-login-revision'
            (root / 'fail').touch()
            for build, prepare, fail in [('build-a',True,True), ('build-a',True,False),
                                         ('build-a',False,False), ('build-b',True,False)]:
                if not fail: (root / 'fail').unlink(missing_ok=True)
                revision.write_text(build+'\n'); events.unlink(missing_ok=True)
                process = subprocess.Popen(['bash',str(session)],env=env,start_new_session=True,
                                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                try:
                    deadline=time.monotonic()+5
                    while time.monotonic()<deadline:
                        lines=events.read_text().splitlines() if events.exists() else []
                        if 'restore' in lines: break
                        time.sleep(.02)
                    self.assertIn('restore',lines)
                    self.assertEqual('zen-login' in lines,prepare)
                    if prepare: self.assertLess(lines.index('zen-login'),lines.index('restore'))
                    if fail: self.assertFalse(receipt.exists())
                    else: self.assertEqual(receipt.read_text(),build+'\n')
                finally: stop(process)

    def test_later_maintenance_does_not_restore_apps_and_uses_the_build_revision(self):
        from tools.test import private_session, stop
        with tempfile.TemporaryDirectory() as folder, private_session() as env:
            root=Path(folder)
            session,events,revision=self.stage_revision_session(root,env)
            seen=Path(env['XDG_CACHE_HOME'])/'monet/apps-seen'
            signatures=[]
            for build in ['build-a','build-b']:
                revision.write_text(build+'\n'); events.unlink(missing_ok=True)
                process=subprocess.Popen(['bash',str(session),'--later'],env=env,start_new_session=True,
                                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                try:
                    self.assertEqual(process.wait(timeout=5),0)
                    signatures.append(seen.read_text())
                    self.assertEqual(events.read_text().splitlines(),['zen-later'])
                finally: stop(process)
            self.assertNotEqual(*signatures)

    def test_later_failure_leaves_previous_revision_and_continues_other_jobs(self):
        from tools.test import private_session
        with tempfile.TemporaryDirectory() as folder, private_session() as env:
            root = Path(folder)
            session, events, revision = self.stage_revision_session(root, env)
            seen = Path(env['XDG_CACHE_HOME'])/'monet/apps-seen'
            def refresh():
                return subprocess.run(['bash', str(session), '--later'], env=env, timeout=5).returncode
            self.assertEqual(refresh(), 0)
            original = seen.read_bytes()
            revision.write_text('build-b\n')
            look = root/'helpers/monet-look'
            look.unlink()
            look.write_text('#!/bin/sh\nexit 1\n')
            look.chmod(0o755)
            self.assertNotEqual(refresh(), 0)
            self.assertEqual(seen.read_bytes(), original)
            look.write_text('#!/bin/sh\nexit 0\n')
            self.assertEqual(refresh(), 0)
            self.assertNotEqual(seen.read_bytes(), original)
            self.assertEqual(events.read_text().splitlines(), ['zen-later'] * 3)

    def test_broken_receipts_do_not_block_restore_or_overwrite_link_targets(self):
        from tools.test import private_session, stop
        with tempfile.TemporaryDirectory() as folder, private_session() as env:
            root = Path(folder)
            session, events, revision = self.stage_revision_session(root, env)
            cache = Path(env['XDG_CACHE_HOME']) / 'monet'
            config = Path(env['XDG_CONFIG_HOME']) / 'monet'
            for path in (cache, config):
                path.mkdir(parents=True, exist_ok=True)
            os.mkfifo(cache / 'zen-login-revision')
            os.mkfifo(cache / 'older-pc')
            outside = root / 'keep'
            outside.write_text('leave alone')
            (config / 'seen-version').symlink_to(outside)
            (cache / 'apps-seen').symlink_to(outside)
            process = subprocess.Popen(['bash', str(session)], env=env, start_new_session=True,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                self.assertEqual(process.wait(timeout=5), 0)
                self.assertTrue((cache / 'older-pc').is_file())
                self.assertEqual((cache / 'older-pc').read_text().splitlines()[1], 'no')
                self.assertEqual((config / 'seen-version').read_text(), '0.9.8-8\n')
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    lines = events.read_text().splitlines() if events.exists() else []
                    if 'restore' in lines:
                        break
                    time.sleep(.02)
                self.assertIn('restore', lines)
                self.assertLess(lines.index('zen-login'), lines.index('restore'))
                self.assertTrue((cache / 'zen-login-revision').is_file())
                self.assertEqual((cache / 'zen-login-revision').read_text(), revision.read_text())
            finally:
                stop(process)
            subprocess.run(['bash', str(session), '--later'], env=env, timeout=5, check=True)
            self.assertFalse((cache / 'apps-seen').is_symlink())
            self.assertEqual(outside.read_text(), 'leave alone')

    def test_later_reports_failure_when_the_receipt_cannot_be_saved(self):
        from tools.test import private_session
        with tempfile.TemporaryDirectory() as folder, private_session() as env:
            session, events, _ = self.stage_revision_session(Path(folder), env)
            seen = Path(env['XDG_CACHE_HOME']) / 'monet/apps-seen'
            seen.mkdir(parents=True)
            result = subprocess.run(['bash', str(session), '--later'], env=env, capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(events.read_text().splitlines(), ['zen-later'])
            self.assertTrue(seen.is_dir())
            self.assertFalse(list(seen.parent.glob('apps-seen.*')))

    def test_failed_hardware_check_preserves_the_lighter_desktop_until_retry(self):
        from tools.test import private_session, stop
        with tempfile.TemporaryDirectory() as folder, private_session() as env:
            root = Path(folder)
            session, _, _ = self.stage_revision_session(root, env)
            quick = root / 'helpers/monet-quick'
            quick.unlink()
            quick.write_text('#!/bin/sh\nif [ "$1" = older-pc ]; then echo no; exit 1; fi\n')
            quick.chmod(0o755)
            config = Path(env['XDG_CONFIG_HOME'])
            glass, steam = config / 'monet/glass-lite', config / 'autostart/steam.desktop'
            for path in (glass, steam):
                path.parent.mkdir(parents=True, exist_ok=True)
            glass.touch()
            steam.write_text('[Desktop Entry]\nType=Application\nName=Steam\nHidden=true\nX-Monet=true\n')
            hardware = Path(env['XDG_CACHE_HOME']) / 'monet/older-pc'
            hardware.parent.mkdir(parents=True, exist_ok=True)
            hardware.write_text('old version\nyes\n')
            for failed in (True, False):
                if not failed:
                    quick.write_text('#!/bin/sh\nif [ "$1" = older-pc ]; then echo no; fi\n')
                process = subprocess.Popen(['bash', str(session)], env=env, start_new_session=True,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    self.assertEqual(process.wait(timeout=5), 0)
                    self.assertEqual(glass.exists(), failed)
                    self.assertEqual(steam.exists(), failed)
                    self.assertEqual(hardware.read_text().splitlines()[1], 'yes' if failed else 'no')
                finally:
                    stop(process)

    def test_guest_login_does_not_prepare_personal_profiles_or_restore_apps(self):
        from tools.test import private_session, stop
        with tempfile.TemporaryDirectory() as folder, private_session() as env:
            root = Path(folder)
            session, events, revision = self.stage_revision_session(root, env)
            identity = root / 'helpers/id'
            identity.write_text('#!/bin/sh\nprintf "guest\\n"\n'); identity.chmod(0o755)
            process = subprocess.Popen(['bash',str(session)],env=env,start_new_session=True,
                                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                self.assertEqual(process.wait(timeout=5),0)
                lines = events.read_text().splitlines() if events.exists() else []
                self.assertNotIn('restore',lines)
                self.assertNotIn('zen-login',lines)
                self.assertFalse((Path(env['XDG_CACHE_HOME'])/'monet/zen-login-revision').exists())
            finally: stop(process)

    def test_restore_starts_before_unrelated_sign_in_work_finishes(self):
        from tools.test import private_session, stop
        with tempfile.TemporaryDirectory() as folder, private_session() as env:
            root = Path(folder); helpers = root / "helpers"; helpers.mkdir()
            events = root / "events"
            stub = helpers / "stub"
            stub.write_text('''#!/usr/bin/python3
import os,sys,time
from pathlib import Path
name=Path(sys.argv[0]).name
command=sys.argv[1] if len(sys.argv)>1 else ""
def record(event):
    with open(os.environ["MONET_SESSION_EVENTS"],"a") as stream: stream.write(event+"\\n")
if name=="monet-quick" and command=="trip-apps-again": record("restore")
elif name=="monet-quick" and command=="files-place":
    record("maintenance-start"); time.sleep(.8); record("maintenance-finish")
elif name=="monet-quick" and command=="older-pc": print("no")
elif name=="monet" and command in ("version","--version"): print("monet 0.9.8-7")
''')
            stub.chmod(0o755)
            for name in ("monet", "monet-quick", "monet-files", "monet-look", "monet-light", "monet-profile", "notify-send", "systemd-run"):
                (helpers / name).symlink_to(stub)
            session = root / "monet-session"
            source = (ROOT / "linux/libexec/monet-session").read_text()
            session.write_text(source.replace("@LIBEXECDIR@", str(helpers)).replace("@BINDIR@", str(helpers)))
            env.update(PATH=str(helpers) + os.pathsep + env["PATH"], MONET_SESSION_EVENTS=str(events))
            process = subprocess.Popen(["bash", str(session)], env=env, start_new_session=True,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    lines = events.read_text().splitlines() if events.exists() else []
                    if "maintenance-finish" in lines and "restore" in lines: break
                    time.sleep(.02)
                self.assertIn("restore", lines)
                self.assertIn("maintenance-finish", lines)
                self.assertLess(lines.index("restore"), lines.index("maintenance-finish"))
            finally:
                stop(process)


@unittest.skipUnless(sys.platform == 'linux' and importlib.util.find_spec('PySide6')
                     and shutil.which('dbus-daemon'), 'requires Linux Qt and private D-Bus')
class NativeStartup(unittest.TestCase):
    def test_readiness_probe_blocks_requests_without_preloading_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = Path(tmp) / 'monet-store'
            helper.write_text('''
import sys
assert 'urllib.request' not in sys.modules
import urllib.request
try:
    urllib.request.urlopen('data:text/plain,fixture')
except urllib.error.URLError as error:
    assert 'network data disabled' in str(error)
else:
    raise AssertionError('the benchmark allowed a request')
''')
            result = subprocess.run([sys.executable, str(ROOT / 'tests/fixtures/app-readiness-probe.py'),
                'store', str(helper)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_store_probe_waits_for_deferred_home_but_accepts_empty_catalog(self):
        spec = importlib.util.spec_from_file_location('readiness_bench', ROOT / 'tools/bench-app-readiness.py')
        bench = importlib.util.module_from_spec(spec); spec.loader.exec_module(bench)
        with tempfile.TemporaryDirectory() as tmp, bench.private_session() as env:
            helpers = Path(tmp)
            (helpers / 'Store.qml').write_text('''import QtQuick
Window {
    visible: true
    property bool loaded: false
    property bool empty: true
    property bool homeDirty: false
}
''')
            (helpers / 'monet-store').write_text('''
import os
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
app = QGuiApplication([])
engine = QQmlApplicationEngine()
engine.load(str(Path(__file__).with_name('Store.qml')))
window = engine.rootObjects()[0]
def home():
    print('MONET_STARTUP {"phase":"home-built"}', flush=True)
    window.setProperty('homeDirty', False)
def catalog():
    window.setProperty('loaded', True)
    window.setProperty('homeDirty', True)
    if not os.environ.get('EMPTY_CATALOG'):
        window.setProperty('empty', False)
        QTimer.singleShot(150, home)
    window.update()
QTimer.singleShot(50, catalog)
QTimer.singleShot(3000, app.quit)
app.exec()
''')
            for empty in ('', '1'):
                result = bench.sample('store', helpers, dict(env, EMPTY_CATALOG=empty), 10)
                self.assertNotIn('error', result, result)
                phases = [event['phase'] for event in result['events']]
                self.assertIn('ready-frame', phases)
                if not empty:
                    self.assertIn('home-built', phases)
                    self.assertLess(phases.index('home-built'), phases.index('initial-data-settled'))

    def test_settings_readiness_requires_a_completed_read_including_on_desktops(self):
        spec = importlib.util.spec_from_file_location('readiness_bench', ROOT / 'tools/bench-app-readiness.py')
        bench = importlib.util.module_from_spec(spec); spec.loader.exec_module(bench)
        with tempfile.TemporaryDirectory() as tmp, bench.private_session() as env:
            helpers = Path(tmp)
            (helpers / 'Settings.qml').write_text('''import QtQuick
Window {
    visible: true
    property string page: "power"
    property bool pageReady: true
    property bool loadScheduled: false
    property bool statusBusy: false
    property var waiting: ({})
    property var info: ({})
    property var powerInfo: ({})
    property int keepAwakeTick: 0
    property string returnReadProblem: ""
    property bool updateHistoryBusy: false
    property string previousCheckState: "unknown"
    property var whatsNew: ({})
    property var resetState: ({})
    property var pc: ({})
    Item {
        objectName: "settingsPageLoader"
        property real shift: 0
    }
    property var prefs: ({})
    property var photoInfo: ({})
    property bool photoLoading: false
}
''')
            (helpers / 'monet-settings').write_text('''
import os
import sys
from pathlib import Path
from PySide6.QtCore import QObject, QProcess, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
app = QGuiApplication([])
engine = QQmlApplicationEngine()
engine.load(str(Path(__file__).with_name('Settings.qml')))
window = engine.rootObjects()[0]
mode = os.environ['MONET_PROBE_CASE']
window.setProperty('page', sys.argv[1])
page = window.findChild(QObject, 'settingsPageLoader')
page.setOpacity(0.5)
page.setProperty('shift', 8)
process = QProcess()
if mode != 'light':
    process.start('/bin/true', ['updates-overview' if mode.endswith('updates') else
                                'power' if mode == 'worker' else 'status'])
def read():
    print('MONET_STARTUP {"phase":"read-returned"}', flush=True)
    if mode == 'light':
        window.setProperty('info', {'light': 'mist'})
        window.setProperty('prefs', {'series': 'hours'})
    elif mode.endswith('updates'):
        window.setProperty('pc', {'monet': 'test'})
        window.setProperty('resetState', {'pending': False})
    elif mode != 'missing':
        window.setProperty('waiting', {'policy': True})
        window.setProperty('info', {'battery': None if mode == 'worker' else 70})
    QTimer.singleShot(100, finish)
def finish():
    print('MONET_STARTUP {"phase":"policy-returned"}', flush=True)
    if mode == 'light':
        window.setProperty('photoInfo', {'failed': False, 'state': ''})
    elif mode.endswith('updates'):
        if mode == 'updates':
            window.setProperty('whatsNew', {'items': ['one']})
    else:
        window.setProperty('keepAwakeTick', 1)
        if mode != 'missing-policy':
            window.setProperty('powerInfo', {'hasBattery': mode != 'worker', 'ac': {'sleep': 0}})
    window.setProperty('waiting', {})
    QTimer.singleShot(60, settled)
    if mode.startswith('missing'):
        QTimer.singleShot(400, app.quit)
def settled():
    print('MONET_STARTUP {"phase":"page-visible"}', flush=True)
    window.setProperty('waiting', {'last': True})
    # An earlier swap can be queued on the GUI thread when the last
    # reply arrives. Only a new sync can include the finished page.
    window.frameSwapped.emit()
    page.setOpacity(1)
    page.setProperty('shift', 0)
    window.afterSynchronizing.connect(lambda: print('MONET_STARTUP {"phase":"page-synced"}', flush=True))
    window.setProperty('waiting', {})
QTimer.singleShot(150, read)
app.exec()
''')
            for case in ('worker', 'legacy', 'missing', 'missing-policy', 'light', 'updates', 'missing-updates'):
                with self.subTest(case=case):
                    result = bench.sample('settings', helpers, dict(env, MONET_PROBE_CASE=case), 5,
                                          settings_page='updates' if case.endswith('updates') else
                                          'light' if case == 'light' else 'power')
                    phases = [event['phase'] for event in result['events']]
                    self.assertIn('policy-returned', phases, result)
                    if case.startswith('missing'):
                        self.assertIn('error', result)
                        self.assertEqual(result['exit_code'], 0)
                        self.assertNotIn('initial-data-settled', phases)
                        self.assertNotIn('ready-frame', result)
                    else:
                        self.assertNotIn('error', result, result)
                        self.assertLess(phases.index('policy-returned'), phases.index('initial-data-settled'))
                        self.assertLess(phases.index('page-visible'), phases.index('initial-data-settled'))
                        self.assertLess(phases.index('first-frame'), phases.index('ready-frame'))
                        self.assertIn('page-synced', phases)
                        self.assertLess(phases.index('page-synced'), phases.index('ready-frame'))
                        ready = result['events'][phases.index('ready-frame')]
                        self.assertGreaterEqual(ready['child_cpu_ms'], 0)
                        commands = {} if case == 'light' else {
                            'updates-overview' if case == 'updates' else 'power' if case == 'worker' else 'status': 1}
                        self.assertEqual(ready['helpers']['commands'], commands)
                        self.assertEqual(ready['helpers']['finished'], len(commands))

    def test_store_probe_uses_the_rendered_source_through_a_preview_link(self):
        spec = importlib.util.spec_from_file_location('readiness_bench', ROOT / 'tools/bench-app-readiness.py')
        bench = importlib.util.module_from_spec(spec); spec.loader.exec_module(bench)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            command = root / 'monet-store'
            shortcut = root / 'Store'
            shortcut.symlink_to(command)
            command.write_bytes((ROOT / 'linux/libexec/monet-store').read_bytes())
            self.assertEqual(bench.app_source(shortcut), command)
            command.write_bytes((ROOT / 'linux/launchers/monet-store').read_bytes())
            self.assertEqual(bench.app_source(shortcut), root / 'monet_store.py')
            settings = root / 'monet-settings'
            shortcut = root / 'Settings'
            shortcut.symlink_to(settings)
            settings.write_bytes((ROOT / 'linux/libexec/monet-settings').read_bytes())
            self.assertEqual(bench.app_source(shortcut), settings)
            settings.write_bytes((ROOT / 'linux/launchers/monet-settings').read_bytes())
            self.assertEqual(bench.app_source(shortcut), root / 'monet_settings.py')
            games = root / 'monet-games'
            games.write_bytes((ROOT / 'linux/launchers/monet-games').read_bytes())
            self.assertEqual(bench.app_source(games), root / 'monet_games.py')

    def test_two_catalog_measurement_keeps_private_homes_and_a_stable_appstream_snapshot(self):
        from unittest.mock import patch
        spec = importlib.util.spec_from_file_location('readiness_bench', ROOT / 'tools/bench-app-readiness.py')
        bench = importlib.util.module_from_spec(spec); spec.loader.exec_module(bench)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, XDG_DATA_HOME=str(root / 'data'), FLATPAK_USER_DIR=''):
                self.assertEqual(bench.local_user_catalog(), root / 'data/flatpak' / bench.CATALOG_SUFFIX)
                os.environ['FLATPAK_USER_DIR'] = str(root / 'user')
                self.assertEqual(bench.local_user_catalog(), root / 'user' / bench.CATALOG_SUFFIX)
            source = root / 'source'
            source.mkdir()
            xml = source / 'appstream.xml'
            xml.write_text('<components/>')
            (source / 'unrelated').touch()
            homes = bench.store_profiles(root, ('baseline', 'candidate'), source)
            xml.write_text('replacement')
            self.assertNotEqual(homes['baseline'], homes['candidate'])
            for home in homes.values():
                active = Path(home) / bench.USER_CATALOG
                self.assertEqual((active / 'appstream.xml').read_text(), '<components/>')
                self.assertFalse((active / 'unrelated').exists())

    def test_new_windows_and_store_worker_start_in_order(self):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / 'timing.json'
            result = subprocess.run([sys.executable, str(ROOT / 'tools/bench-desktop.py'),
                '--samples', '1', '--verify-store-start', '--output', str(report)],
                capture_output=True, text=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr
                             + (report.read_text() if report.exists() else ''))
            data = json.loads(report.read_text())
            for app in ('settings', 'store'):
                sample = data['apps'][app]['samples'][0]
                self.assertGreater(sample['external_first_frame_ms'], 0)
                phases = [event['phase'] for event in sample['events']]
                self.assertLess(phases.index('qml-load-start'), phases.index('first-frame'))
                if app == 'settings':
                    if 'power-overview-queued' in phases:
                        self.assertEqual(phases.count('power-overview-queued'), 1)
                        self.assertLess(phases.index('first-frame'), phases.index('power-overview-queued'))
                        self.assertLess(phases.index('power-overview-queued'), phases.index('initial-page-ready'))
                    self.assertEqual(phases.count('initial-data-start'), 1)
                    self.assertLess(phases.index('first-frame'), phases.index('initial-data-start'))
                    self.assertLess(phases.index('initial-page-ready'), phases.index('initial-data-start'))
                    self.assertGreater(sample['external_initial_page_ms'], 0)
                if app == 'store':
                    self.assertEqual(phases.count('catalog-load-start'), 1)
                    self.assertLess(phases.index('first-frame'), phases.index('catalog-load-start'))

    def test_storage_starts_inventory_after_paint_and_waits_for_both_results(self):
        spec = importlib.util.spec_from_file_location('readiness_bench', ROOT / 'tools/bench-app-readiness.py')
        bench = importlib.util.module_from_spec(spec); spec.loader.exec_module(bench)
        with tempfile.TemporaryDirectory() as tmp, bench.private_session() as env:
            helpers = bench.stage(Path(tmp) / 'candidate')
            # Use the real window and startup queue without consulting any drives.
            (helpers / 'monet-quick').write_text("""#!/bin/sh
case "$1" in
    storage-disks)
        test "$#" -eq 1 || exit 2
        sleep .15
        echo '{"ok":true,"disks":[]}' ;;
    storage-overview)
        echo '{"section":"storage-capacity","total":9876,"free":321,"measured":false}'
        echo '{"section":"shared-files","available":false}'
        echo '{"section":"onedrive","connected":false}' ;;
    *) exit 2 ;;
esac
""")
            result = bench.sample('settings', helpers, env, 15, settings_page='storage')
            self.assertNotIn('error', result, result)
            phases = [event['phase'] for event in result['events']]
            if 'storage-overview-queued' in phases:
                self.assertEqual(phases.count('storage-overview-queued'), 1)
                self.assertLess(phases.index('first-frame'), phases.index('storage-overview-queued'))
                self.assertLess(phases.index('storage-overview-queued'), phases.index('initial-page-ready'))
            else:
                self.assertLess(phases.index('initial-page-ready'), phases.index('initial-data-start'))
            self.assertLess(phases.index('first-frame'), phases.index('initial-data-start'))
            ready = result['events'][phases.index('ready-frame')]['helpers']
            self.assertEqual(ready['commands'], {'storage-overview': 1, 'storage-disks': 1})
            self.assertEqual((ready['finished'], ready['failed']), (2, 0))

    def test_real_store_defers_cache_serialization_until_after_its_catalog_frame(self):
        from tests.test_look import STORE_CATALOG
        spec = importlib.util.spec_from_file_location('readiness_bench', ROOT / 'tools/bench-app-readiness.py')
        bench = importlib.util.module_from_spec(spec); spec.loader.exec_module(bench)
        with tempfile.TemporaryDirectory() as tmp, bench.private_session() as env:
            root = Path(tmp); catalog = root / 'catalog'; catalog.mkdir()
            (catalog / 'appstream.xml').write_text(STORE_CATALOG)
            helpers = bench.stage(root / 'candidate')
            source = helpers / 'monet-store'; text = source.read_text(); lines = text.splitlines(keepends=True)
            assignment = next(node for node in ast.parse(text).body if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == 'CATALOGS' for target in node.targets))
            lines[assignment.lineno-1:assignment.end_lineno] = ['CATALOGS = (Path('+repr(str(catalog))+'),)\n']
            text = ''.join(lines).replace('def save_catalog_cache(path, identity, apps):\n',
                'def save_catalog_cache(path, identity, apps):\n    time.sleep(.5)\n')
            source.write_text(text)
            # Make the loading frame race deterministic. Leave enough time
            # for a swap after loaded changes but before Home has any rows.
            view = helpers.parent / 'linux/share/monet/store-app/Store.qml'
            qml = view.read_text()
            self.assertIn('function updateHome() {', qml)
            view.write_text(qml.replace('function updateHome() {', '''
                function updateHome() { deferredHome.start() }
                Timer { id: deferredHome; interval: 150; onTriggered: root.populateHome() }
                function populateHome() {''', 1))
            cold = bench.sample('store', helpers, env, 15)
            self.assertNotIn('error', cold, cold)
            phases = {event['phase']: event for event in cold['events'] if event.get('channel') == 'app'}
            self.assertIn('catalog-data-frame', phases)
            self.assertGreaterEqual(phases['catalog-cache-write-start']['external_ms'], cold['ready-frame'])
            self.assertGreater(phases['catalog-cache-settled']['external_ms'] - cold['ready-frame'], 400)
            self.assertEqual(len(list((Path(env['XDG_CACHE_HOME'])/'monet/store/catalog').glob('*.json'))), 1)
            warm = bench.sample('store', helpers, env, 15)
            self.assertNotIn('error', warm, warm)
            phases = [event['phase'] for event in warm['events']]
            self.assertIn('catalog-cache-hit', phases)
            self.assertNotIn('catalog-cache-write-start', phases)
            # The probe imports extra Qt bindings. Check both the normal
            # entry point and Installed, which leaves Home dirty indefinitely.
            view.write_text(qml)
            for args in ([], ['installed']):
                with self.subTest(args=args):
                    self.check_store_cache_frame(bench, env, source, args)

    def check_store_cache_frame(self, bench, env, source, args):
        for path in (Path(env['XDG_CACHE_HOME'])/'monet/store/catalog').glob('*.json'): path.unlink()
        process = subprocess.Popen([sys.executable, str(source), *args],
            env=dict(env, MONET_STARTUP_TIMING='1', TMPDIR=env['XDG_RUNTIME_DIR']),
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
        output = ''; events = []
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and 'catalog-cache-settled' not in events:
                if select.select([process.stderr], [], [], .1)[0]:
                    raw = os.read(process.stderr.fileno(), 65536)
                    if not raw: break
                    output += raw.decode('utf-8','replace')
                    events = [json.loads(line[len('MONET_STARTUP '):])['phase'] for line in output.splitlines()
                        if line.startswith('MONET_STARTUP ') and line.endswith('}')]
            self.assertIn('catalog-data-frame', events, output)
            self.assertLess(events.index('catalog-data-frame'), events.index('catalog-cache-write-start'))
            self.assertIn('catalog-cache-settled', events, output)
            self.assertNotIn('Traceback', output)
        finally:
            bench.stop(process); process.stderr.close()
