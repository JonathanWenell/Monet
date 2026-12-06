#!/usr/bin/env python3
"""Exercise guarded app/portal loading and rollback in a disposable account."""
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from tools.test import private_session,stop

def run(bundles,output):
    output.mkdir(parents=True,exist_ok=True)
    with private_session() as env:
        result=subprocess.run([sys.executable,str(ROOT/'tools/install-window-files-preview.py'),'--bundles',str(bundles),'--apply'],
            env=env,capture_output=True,text=True,check=True,timeout=60)
        receipt=json.loads(result.stdout)
        home=Path(env['HOME']);helpers=home/'.local/libexec/monet-desktop-preview'
        private=Path(env['XDG_DATA_HOME'])/'monet-desktop-preview'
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
