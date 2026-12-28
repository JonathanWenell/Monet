#!/usr/bin/env python3
"""Exercise guarded app/portal loading and rollback in a disposable account."""
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from tools.test import private_session,stop

def installed_bundles(destination):
    """Rehearse the preview lifecycle with the exact code shipped in /usr."""
    for name in ('activity', 'file-dialogs', 'files-recovery'):
        bundle = destination / ('files' if name == 'files-recovery' else name)
        bundle.mkdir()
        docs = Path('/usr/share/doc') / ('monet-' + name)
        shipped = json.loads((docs / 'runtime.json').read_text())
        builder = runpy.run_path(str(ROOT / 'image' / name / 'bundle.py'))
        current = builder['capture']()
        # The shipped metadata identifies the pre-patch originals. Here the
        # installed outputs are also the base for a disposable overlay.
        expected = current.copy()
        if name == 'activity':
            paths = {key: Path(current['path']) / key for key in ('qmldir', builder['PLUGIN'])}
        elif name == 'file-dialogs':
            path = Path(current['path'])
            paths = {path.name: path}
            expected['original_sha256'] = shipped['original_sha256']
        else:
            paths = {Path(t['path']).name: Path(t['path']) for t in current['targets']}
            expected['targets'] = [
                dict(target, original_sha256=original['original_sha256'])
                for target, original in zip(current['targets'], shipped['targets'], strict=True)
            ]
        if any(value != shipped[key] for key, value in expected.items()):
            raise ValueError(f'{name} runtime differs from this OS image')
        for key in ('README.md', 'source.tar.xz'):
            paths[key] = docs / key
        for key, source in paths.items():
            shutil.copy2(source, bundle / key)
            if (name, key) != ('files-recovery', 'README.md'):
                if builder['digest'](bundle / key) != shipped['files'][key]:
                    raise ValueError(f'{name} installed file differs from the build: {key}')
        manifest = bundle / 'runtime.json'
        manifest.write_text(json.dumps(current))
        builder['seal'](bundle)
        if json.loads(manifest.read_text())['files'] != shipped['files']:
            raise ValueError(f'{name} bundle differs from the installed build')

def check_places(env):
    """Keep the watcher alive while a disposable profile rewrites Places."""
    data = Path(env['XDG_DATA_HOME'])
    home = Path(env['HOME'])
    places = data / 'user-places.xbel'
    landing = data / 'monet/This PC'
    index = Path(env['XDG_RUNTIME_DIR']) / 'monet/this-pc-drives.json'
    saved = home / 'Design #1'
    saved.mkdir()
    def replace(name):
        temp = places.with_suffix('.tmp')
        entry = f'<bookmark href="{saved.as_uri()}"><title>{name}</title></bookmark>' if name else ''
        temp.write_text(f'<xbel>{entry}</xbel>')
        temp.replace(places)
    replace('Drawings')
    watcher = subprocess.Popen([str(home / '.local/bin/monet-files'), 'watch-this-pc'],
                               env=env, start_new_session=True)
    def wait_for(name, removed):
        end = time.monotonic() + 6
        while time.monotonic() < end:
            assert watcher.poll() is None
            if (index.is_file() and (not name or (landing / name).exists())
                    and (not removed or not (landing / removed).exists())):
                page = json.loads(index.read_text())
                assert page['page'] == str(landing)
                assert str(saved) not in page['drives']
                assert 'URL=file:///\n' in (landing / page['drives']['/']).read_text()
                return
            time.sleep(.05)
        raise AssertionError('This PC did not follow Places')
    try:
        wait_for('Drawings', None)
        assert 'X-Monet-Group=pinned' in (landing / 'Drawings').read_text()
        replace('Sketches')
        wait_for('Sketches', 'Drawings')
        assert saved.as_uri() in (landing / 'Sketches').read_text()
        replace(None)
        wait_for(None, 'Sketches')
        assert saved.is_dir()
    finally:
        stop(watcher)

def check_files_only(bundles):
    with private_session() as env:
        result=subprocess.run([sys.executable,str(ROOT/'tools/install-window-files-preview.py'),
            '--bundles',str(bundles),'--files-only','--apply'],env=env,capture_output=True,text=True,check=True,timeout=60)
        receipt=json.loads(result.stdout)
        home=Path(env['HOME'])
        folder=Path(env['XDG_DATA_HOME'])/'monet-desktop-preview/native/dolphin'
        config=Path(env['XDG_CONFIG_HOME'])
        manifest=json.loads((home/'.local/libexec/monet-desktop-preview/native-preview.json').read_text())
        assert set(manifest['components'])=={'dolphin'}
        link=folder/'libdolphinprivate.so.6'
        assert link.is_symlink() and link.resolve().parent==folder
        assert str(link) in manifest['components']['dolphin']['files']
        assert str(home/'.local/bin/monet-files') in (config/'systemd/user/monet-this-pc.service.d/monet-preview.conf').read_text()
        check_places(env)
        subprocess.run([sys.executable,str(ROOT/'tools/install-desktop-preview.py'),'--restore',receipt['receipt']],
                       env=env,capture_output=True,text=True,check=True,timeout=30)
        assert not link.is_symlink() and not (home/'.local/bin/dolphin').exists()

def check_dialog_loading(home, helpers, env, bundles):
    pm = json.loads((bundles / 'file-dialogs/runtime.json').read_text())
    system = Path(pm['path'])
    same = system.read_bytes() == (bundles / 'file-dialogs' / system.name).read_bytes()
    manifest = helpers / 'native-preview.json'
    data = json.loads(manifest.read_text())
    component = data['components']['file-dialogs']
    assert component['system_default'] is same
    preview = Path(component['libraries']) / system.name
    probe = home / 'probe.py'
    probe.write_text('''import sys, ctypes, os
sys.path.insert(0, sys.argv[1])
import monet_native_preview as n
n.MANIFEST = sys.argv[2]
starts = int(os.environ.get("MONET_TEST_HOST_STARTS", "0")) + 1
assert starts <= 2, "Repeated host restart"
os.environ["MONET_TEST_HOST_STARTS"] = str(starts)
n.prepare_process()
ctypes.CDLL("libKF6KIOWidgets.so.6")
assert sys.argv[3] in open("/proc/self/maps").read()
assert all(n.valid(c) for c in n.read()["components"].values())
print(starts)
''')
    clean = env.copy()
    clean.pop('LD_LIBRARY_PATH', None)
    clean.pop('MONET_TEST_HOST_STARTS', None)
    def check(record, expected, starts):
        result = subprocess.run([sys.executable, probe, helpers, record, expected], env=clean,
                                text=True, stdout=subprocess.PIPE, check=True, timeout=15)
        assert int(result.stdout) == starts, result.stdout
    if same:
        check(manifest, system, 1)
        # Exercise the real private loader too, leaving the receipt untouched.
        component.pop('system_default')
        manifest = home / 'overlay.json'
        manifest.write_text(json.dumps(data))
    check(manifest, preview, 2)
    return str(system if same else preview)


def run(bundles,output):
    output.mkdir(parents=True,exist_ok=True)
    check_files_only(bundles)
    with private_session() as env:
        result=subprocess.run([sys.executable,str(ROOT/'tools/install-window-files-preview.py'),'--bundles',str(bundles),'--apply'],
            env=env,capture_output=True,text=True,check=True,timeout=60)
        receipt=json.loads(result.stdout)
        home=Path(env['HOME']);helpers=home/'.local/libexec/monet-desktop-preview'
        private=Path(env['XDG_DATA_HOME'])/'monet-desktop-preview'
        games=(private/'own-windows/libexec/monet_games.py').read_text()
        for app in ('own-windows','settings-preview'):
            assert (private/app/'libexec/monet-games').read_bytes() == (ROOT/'linux/launchers/monet-games').read_bytes()
        assert f'LIBEXECDIR = "{private}/settings-preview/libexec"' in games
        for root in (private/'own-windows/share/monet', private/'settings-preview/monet'):
            for name in ('GlassSettings.qml', 'ScrollInput.qml'):
                assert (root/'widgets'/name).read_bytes() == (ROOT/'linux/share/monet/widgets'/name).read_bytes()
        assert 'def game_graphics(' in (private/'settings-preview/libexec/monet_quick.py').read_text()
        assert (private/'settings-preview/libexec/monet-quick').read_bytes() == (ROOT/'linux/launchers/monet-quick').read_bytes()
        dialog_library=check_dialog_loading(home,helpers,env,bundles)
        checks=[]
        for name,path in [('settings',private/'settings-preview/libexec/monet-settings'),
                          ('store',private/'own-windows/libexec/monet-store'),
                          ('games',private/'own-windows/libexec/monet-games'),
                          ('portal',helpers/'monet-file-dialog-portal')]:
            logfile=output/(name+'.log')
            with logfile.open('w') as log:
                process=subprocess.Popen([str(path)],env=env,stdout=log,stderr=log,start_new_session=True)
                try:
                    end=time.monotonic()+12;found=False
                    while time.monotonic()<end:
                        assert process.poll() is None,(name,logfile.read_text()[-2500:])
                        maps=Path('/proc/'+str(process.pid)+'/maps').read_text()
                        expected=dialog_library if name=='portal' else '/native/activity/qml/org/monet/activity/libmonetactivityplugin'
                        if expected in maps:found=True;break
                        time.sleep(.1)
                    assert found,(name,'Preview library not loaded',logfile.read_text()[-2500:])
                    text=logfile.read_text()
                    assert 'QQmlApplicationEngine failed to load component' not in text,(name,text)
                    checks.append(name)
                finally:stop(process)
        restored=subprocess.run([sys.executable,str(ROOT/'tools/install-desktop-preview.py'),'--restore',receipt['receipt']],
            env=env,capture_output=True,text=True,check=True,timeout=30)
        data=dict(ok=True,installation=receipt,validation=dict(guardedLibraryLoaded=True,dialogLibrary=dialog_library),actualLaunches=checks,rollback=json.loads(restored.stdout))
        assert not data['rollback']['preserved_edits'],data
        (output/'result.json').write_text(json.dumps(data,indent=2)+'\n');print(json.dumps(data))

if __name__ == '__main__':
    output = Path(sys.argv[2]).resolve()
    if sys.argv[1] == '--installed':
        with tempfile.TemporaryDirectory(prefix='monet-installed-') as tmp:
            installed_bundles(Path(tmp))
            run(Path(tmp), output)
    else:
        run(Path(sys.argv[1]).resolve(), output)
