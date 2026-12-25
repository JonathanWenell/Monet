#!/usr/bin/env python3
"""Build/install guard for the native Task Manager executable and matching source."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def run(*args): return subprocess.check_output(args, text=True).strip()
def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def packages(names): return sorted(run('rpm','-q','--qf','%{NEVRA}\n',*names).splitlines())
def process_core():
    paths = [p for p in Path('/usr/lib64').glob('libprocesscore.so.*')
             if re.fullmatch(r'libprocesscore\.so\.\d+', p.name)]
    if len(paths) != 1:
        raise ValueError('Expected one KDE process library')
    return paths[0]

def capture():
    binary=Path('/usr/bin/plasma-systemmonitor')
    linked=run('ldd',str(binary))
    if 'not found' in linked: raise ValueError('Task Manager runtime is incomplete')
    core = process_core()
    paths = {str(binary), str(core), *re.findall(r'(?:=>\s+|^\s*)(/\S+)',linked,re.M)}
    resolved = sorted({str(Path(path).resolve()) for path in paths})
    names = set(run('rpm', '-qf', '--qf', '%{NAME}.%{ARCH}\n', *resolved).splitlines())
    return dict(original=digest(binary),originalPage=digest('/usr/lib64/libPlasmaSystemMonitorPage.so'),
                corePath=str(core),originalCore=digest(core),
                package_names=sorted(names),packages=packages(sorted(names)))
def verify(manifest):
    if packages(manifest['package_names'])!=manifest['packages'] or digest('/usr/bin/plasma-systemmonitor')!=manifest['original'] \
            or digest('/usr/lib64/libPlasmaSystemMonitorPage.so')!=manifest.get('originalPage') \
            or str(process_core())!=manifest.get('corePath') or digest(process_core())!=manifest.get('originalCore'):
        raise ValueError('Task Manager runtime changed; rebuild this local preview')
def seal(folder):
    manifest=json.loads((folder/'runtime.json').read_text());verify(manifest)
    manifest['binary']=digest(folder/'plasma-systemmonitor')
    manifest['source']=digest(folder/'source.tar.xz')
    manifest['page']=digest(folder/'libPlasmaSystemMonitorPage.so')
    manifest['core']=digest(folder/'libmonet-processcore.so')
    (folder/'runtime.json').write_text(json.dumps(manifest,indent=2)+'\n')
def verified_binary(folder):
    manifest=json.loads((folder/'runtime.json').read_text());verify(manifest)
    if manifest['binary']!=digest(folder/'plasma-systemmonitor') or manifest['source']!=digest(folder/'source.tar.xz') \
            or manifest.get('page')!=digest(folder/'libPlasmaSystemMonitorPage.so') \
            or manifest.get('core')!=digest(folder/'libmonet-processcore.so'):
        raise ValueError('Task Manager bundle checksum mismatch')
    return folder/'plasma-systemmonitor'

if __name__=='__main__':
    command,path=sys.argv[1:];path=Path(path)
    if command=='capture': path.write_text(json.dumps(capture(),indent=2)+'\n')
    elif command=='verify': verify(json.loads(path.read_text()))
    elif command=='seal': seal(path)
    elif command=='install':
        import shutil
        shutil.copy2(verified_binary(path),'/usr/bin/plasma-systemmonitor')
        library = next(Path('/usr/lib64').glob('libPlasmaSystemMonitorPage.so'), None)
        if library is None: raise ValueError('Task Manager page runtime is missing')
        shutil.copy2(path/'libPlasmaSystemMonitorPage.so', library)
        private=Path('/usr/libexec/monet-monitor')
        private.mkdir(parents=True,exist_ok=True)
        shutil.copy2(path/'libmonet-processcore.so',private/'libmonet-processcore.so')
        target=Path('/usr/share/monet/task-manager');target.mkdir(parents=True,exist_ok=True)
        for name in ['source.tar.xz','runtime.json','README.md']: shutil.copy2(path/name,target/name)
    else: raise ValueError(command)
