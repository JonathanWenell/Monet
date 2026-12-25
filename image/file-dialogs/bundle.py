#!/usr/bin/python3
"""Guard the distribution KIO library replacement and retain its matching source."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

def run(*args):return subprocess.check_output(args,text=True).strip()
def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def packages(names):return sorted(run('rpm','-q','--qf','%{NEVRA}\n',*names).splitlines())
def library():return (Path(run('rpm','--eval','%{_libdir}'))/'libKF6KIOWidgets.so.6').resolve()

def capture():
    original=library();linked=run('ldd',str(original))
    if 'not found' in linked:raise ValueError('Incomplete KIO runtime')
    paths={str(original),*re.findall(r'(?:=>\s+|^\s*)(/\S+)',linked,re.M)}
    resolved = sorted({str(Path(path).resolve()) for path in paths})
    names = set(run('rpm', '-qf', '--qf', '%{NAME}.%{ARCH}\n', *resolved).splitlines())
    names=sorted(names)
    return dict(schema=1,path=str(original),original_sha256=digest(original),package_names=names,packages=packages(names))

def verify(manifest):
    names=manifest.get('package_names')
    if (manifest.get('schema')!=1 or manifest.get('path')!=str(library()) or not isinstance(names,list)
        or not 1<=len(names)<=512 or any(not isinstance(n,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9+_.-]*',n) for n in names)
        or packages(names)!=manifest.get('packages') or digest(library())!=manifest.get('original_sha256')):
        raise ValueError('File dialog runtime changed: rebuild for this image')

def compatible(original,replacement):
    def dependencies(path):
        dynamic=run('readelf','-d',str(path))
        if '(RPATH)' in dynamic or '(RUNPATH)' in dynamic:raise ValueError('KIO build contains a build-time path')
        return set(re.findall(r'\((?:NEEDED|SONAME)\).*\[([^\]]+)\]',dynamic))
    if not dependencies(original) or dependencies(original)!=dependencies(replacement):
        raise ValueError('KIO build features differ from the installed runtime')
    def symbols(path):
        return {p[0]:p[1] for line in run('nm','--dynamic','--defined-only','--format=posix',str(path)).splitlines() if len(p:=line.split())>=2}
    exported={n for n,k in symbols(original).items() if k in ('T','V') or 'staticMetaObject' in n}
    if not exported or not exported<=symbols(replacement).keys():raise ValueError('KIO replacement lost native exports')
    linked=run('ldd','-r',str(replacement))
    if 'not found' in linked or 'undefined symbol' in linked:raise ValueError('Unresolved KIO replacement')

def seal(folder):
    manifest=json.loads((folder/'runtime.json').read_text());verify(manifest)
    name=Path(manifest['path']).name;compatible(manifest['path'],folder/name)
    manifest['files']={n:digest(folder/n) for n in (name,'source.tar.xz','README.md')}
    (folder/'runtime.json').write_text(json.dumps(manifest,indent=2)+'\n')

def verified(folder):
    manifest=json.loads((folder/'runtime.json').read_text());verify(manifest)
    name=Path(manifest['path']).name
    for entry in (name,'source.tar.xz','README.md'):
        if digest(folder/entry)!=manifest['files'][entry]:raise ValueError('Damaged file dialog bundle')
    compatible(manifest['path'],folder/name)
    return manifest

def copy(source,target,mode):
    fd,tmp=tempfile.mkstemp(prefix='.monet-kio-',dir=target.parent)
    try:
        with os.fdopen(fd,'wb') as out,source.open('rb') as src:
            shutil.copyfileobj(src,out);out.flush();os.fchmod(out.fileno(),mode);os.fsync(out.fileno())
        os.replace(tmp,target)
    finally:Path(tmp).unlink(missing_ok=True)

def install(folder):
    manifest=verified(folder);target=Path(manifest['path'])
    copy(folder/target.name,target,0o755)
    docs=Path('/usr/share/doc/monet-file-dialogs');docs.mkdir(parents=True,exist_ok=True)
    for name in ('runtime.json','source.tar.xz','README.md'):copy(folder/name,docs/name,0o644)

if __name__=='__main__':
    command,path=sys.argv[1],Path(sys.argv[2])
    if command=='capture':path.write_text(json.dumps(capture(),indent=2)+'\n')
    elif command=='verify':verify(json.loads(path.read_text()))
    elif command=='seal':seal(path)
    elif command=='install':install(path)
    else:raise ValueError('Unknown bundle command')
