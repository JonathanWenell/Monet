#!/usr/bin/env python3
"""Exercise guarded app/portal loading and rollback in a disposable account."""
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from tools.test import private_session,stop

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

def run(bundles,output):
    output.mkdir(parents=True,exist_ok=True)
    check_files_only(bundles)
    with private_session() as env:
        result=subprocess.run([sys.executable,str(ROOT/'tools/install-window-files-preview.py'),'--bundles',str(bundles),'--apply'],
            env=env,capture_output=True,text=True,check=True,timeout=60)
        receipt=json.loads(result.stdout)
        home=Path(env['HOME']);helpers=home/'.local/libexec/monet-desktop-preview'
        private=Path(env['XDG_DATA_HOME'])/'monet-desktop-preview'
        games=(private/'own-windows/libexec/monet-games').read_text()
        assert f'LIBEXECDIR = "{private}/settings-preview/libexec"' in games
        assert 'def game_graphics(' in (private/'settings-preview/libexec/monet_quick.py').read_text()
        assert (private/'settings-preview/libexec/monet-quick').read_bytes() == (ROOT/'linux/launchers/monet-quick').read_bytes()
        probe=home/'probe.py'
        probe.write_text('import sys,ctypes,json\nsys.path.insert(0,'+repr(str(helpers))+')\n'
            'import monet_native_preview as n\nn.prepare_process()\n'
            'ctypes.CDLL("libKF6KIOWidgets.so.6")\n'
            'assert "monet-desktop-preview/native/file-dialogs/libKF6KIOWidgets" in open("/proc/self/maps").read()\n'
            'assert all(n.valid(c) for c in n.read()["components"].values())\n'
            'print(json.dumps({"guardedLibraryLoaded":True}))\n')
        loaded=subprocess.run([sys.executable,str(probe)],env=env,capture_output=True,text=True,check=True,timeout=15)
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
                        expected='/native/file-dialogs/libKF6KIOWidgets' if name=='portal' else '/native/activity/qml/org/monet/activity/libmonetactivityplugin'
                        if expected in maps:found=True;break
                        time.sleep(.1)
                    assert found,(name,'Preview library not loaded',logfile.read_text()[-2500:])
                    text=logfile.read_text()
                    assert 'QQmlApplicationEngine failed to load component' not in text,(name,text)
                    checks.append(name)
                finally:stop(process)
        restored=subprocess.run([sys.executable,str(ROOT/'tools/install-desktop-preview.py'),'--restore',receipt['receipt']],
            env=env,capture_output=True,text=True,check=True,timeout=30)
        data=dict(ok=True,installation=receipt,validation=json.loads(loaded.stdout),actualLaunches=checks,rollback=json.loads(restored.stdout))
        assert not data['rollback']['preserved_edits'],data
        (output/'result.json').write_text(json.dumps(data,indent=2)+'\n');print(json.dumps(data))

if __name__=='__main__':run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
