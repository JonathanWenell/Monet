#!/usr/bin/env python3
"""Install tested window/picker changes locally with the existing rollback receipts."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def plan(bundles,p=None,*,files_only=False):
    p=p or load(ROOT/'tools/install-desktop-preview.py','window_preview')
    native=load(ROOT/'tools/desktop-preview-native.py','window_native')
    # Validate every native component before any installation plan escapes.
    if not files_only:
        activity=native.load(ROOT/'image/activity/bundle.py','window_activity')
        am=native.checked(bundles/'activity',activity,activity.FILES);activity.compatible(bundles/'activity',am)
        picker=native.load(ROOT/'image/file-dialogs/bundle.py','window_picker')
        pm=picker.verified(bundles/'file-dialogs')
    dolphin=native.load(ROOT/'image/files-recovery/bundle.py','window_files')
    fm=json.loads((bundles/'files/runtime.json').read_text());dolphin.verify(fm)
    names=[Path(t['path']).name for t in fm['targets']]+['source.tar.xz']
    native.checked(bundles/'files',dolphin,names)
    for t in fm['targets']:dolphin.compatible(t['path'],bundles/'files'/Path(t['path']).name)
    files={}
    if not files_only:
        files=p.settings_plan();files.update(p.notch_plan());files.update(p.zen_notch_plan())
    def put(path,data,mode=0o644):files[path]=(data,mode)
    manifest=p.HELPERS/'native-preview.json'
    state=json.loads(manifest.read_text()) if manifest.exists() else dict(schema=1,components={})
    if state.get('schema')!=1 or not isinstance(state.get('components'),dict):raise ValueError('Invalid native preview manifest')
    def record(name,folder,entries,originals,**options):
        runtime={str(Path(path).resolve()) for path in originals};hashes={}
        for source,target in entries:
            put(target,source.read_bytes(),0o755 if source.suffix=='.so' or '.so.' in source.name or source.name=='dolphin' else 0o644)
            hashes[str(target)]=native.digest(source)
            if source.read_bytes()[:4]==b'\x7fELF':
                text=subprocess.check_output(['ldd',str(source)],text=True)
                if 'not found' in text:raise ValueError('Missing preview dependency')
                runtime.update(str(Path(path).resolve()) for path in re.findall(r'(?:=>\s+|^\s*)(/\S+)',text,re.M))
        state['components'][name]=dict(runtime={path:native.identity(path) for path in sorted(runtime)},files=hashes,**options)
        for filename in ('runtime.json','source.tar.xz','README.md'):put(folder/filename,(bundles/({'dolphin':'files'}.get(name,name))/filename).read_bytes())
    if not files_only:
        base=p.PRIVATE/'native/activity';qml=base/'qml'
        record('activity',base,[(bundles/'activity'/name,qml/'org/monet/activity'/name) for name in (activity.PLUGIN,'qmldir')],am['originals'],qml=str(qml))
        base=p.PRIVATE/'native/file-dialogs';name=Path(pm['path']).name
        record('file-dialogs',base,[(bundles/'file-dialogs'/name,base/name)],[pm['path']],libraries=str(base),executable='/usr/libexec/xdg-desktop-portal-kde')
        put(base/'libKF6KIOWidgets.so.6',base/name)
        state['components']['file-dialogs']['files'][str(base/'libKF6KIOWidgets.so.6')]=native.digest(bundles/'file-dialogs'/name)
    base=p.PRIVATE/'native/dolphin'
    record('dolphin',base,[(bundles/'files'/Path(t['path']).name,base/Path(t['path']).name) for t in fm['targets']],
           [t['path'] for t in fm['targets']],libraries=str(base),executable=str(base/'dolphin'))
    # The executable requests the library by SONAME. Without this link
    # the system library silently takes precedence over the tested pair.
    library=Path(fm['targets'][1]['path']).name
    link=base/'libdolphinprivate.so.6'
    put(link,base/library)
    state['components']['dolphin']['files'][str(link)]=native.digest(bundles/'files'/library)
    put(manifest,(json.dumps(state,indent=2)+'\n').encode(),0o600)
    put(p.HELPERS/'monet_native_preview.py',(ROOT/'tools/native-preview-runtime.py').read_bytes(),0o755)
    def wrapper(name,fallback):
        return ('#!/usr/bin/python3\nimport sys\nsys.path.insert(0, '+repr(str(p.HELPERS))+')\nfrom monet_native_preview import launch\nlaunch('+repr(name)+', '+repr(fallback)+', sys.argv[1:])\n').encode()
    put(p.BIN/'dolphin',wrapper('dolphin','/usr/bin/dolphin'),0o755)
    for original,target in (
            (Path('/usr/share/applications/org.kde.dolphin.desktop'),p.DATA/'applications/org.kde.dolphin.desktop'),
            (Path('/usr/share/dbus-1/services/org.kde.dolphin.FileManager1.service'),p.DATA/'dbus-1/services/org.kde.dolphin.FileManager1.service')):
        text=original.read_text();text=re.sub(r'^Exec=(?:/usr/bin/)?dolphin(?= |$)','Exec='+str(p.BIN/'dolphin'),text,flags=re.M)
        if target.suffix == '.desktop':
            text = p.named_launcher(text, 'Files')
        put(target,text.encode())
    put(p.CONFIG/'systemd/user/plasma-dolphin.service.d/monet-native.conf',
        ('[Service]\nExecStart=\nExecStart='+str(p.BIN/'dolphin')+' --daemon\n').encode())
    put(p.BIN/'monet-files',p.render(ROOT/'linux/libexec/monet-files'),0o755)
    put(p.DATA/'applications/monet-office.desktop',
        p.render(ROOT/'linux/share/applications/monet-office.desktop',bindir=p.BIN))
    for source in (ROOT/'linux/share/monet/monet_files').glob('*.py'):
        put(p.DATA/'monet/monet_files'/source.name,source.read_bytes())
    put(p.CONFIG/'systemd/user/monet-this-pc.service.d/monet-preview.conf',
        ('[Service]\nExecStart=\nExecStart="'+str(p.BIN/'monet-files')+'" watch-this-pc\n').encode())
    if files_only:
        return files
    # Use one shared frame directory for the standalone app windows.
    root=p.PRIVATE/'own-windows';share=root/'share';games=share/'monet/games'
    for resource in Path('/usr/share/monet').iterdir():
        if resource.name!='games':put(share/'monet'/resource.name,resource)
    # Earlier previews linked store-app directly into /usr/share. Stage
    # the updated QML beside Games and swap just the link on this account.
    store = share/'monet/store-ui'
    for source in (ROOT/'linux/share/locale').glob('*/LC_MESSAGES/monet.mo'):
        put(share/source.relative_to(ROOT/'linux/share'),source.read_bytes())
    for source in (ROOT/'linux/share/monet/store-app').rglob('*'):
        if source.is_file() and source.suffix not in ('.qmlc', '.jsc', '.pyc'):
            put(store/source.relative_to(ROOT/'linux/share/monet/store-app'), source.read_bytes())
    put(share/'monet/store-app', store)
    for source in (ROOT/'linux/share/monet/games').rglob('*'):
        if source.is_file() and source.suffix not in ('.qmlc','.jsc','.pyc'):
            put(games/source.relative_to(ROOT/'linux/share/monet/games'),source.read_bytes())
    put(p.PRIVATE/'settings-preview/monet/games',games)
    # Do not place a global library override in the login environment. Only
    # guarded app/portal launchers load these account-local native libraries.
    def bootstrap(data):
        return native.bootstrap(data).replace(b'import monet_native_preview\n',
            ('import sys\nsys.path.insert(0, '+repr(str(p.HELPERS))+')\nimport monet_native_preview\n').encode(),1
            ).replace(b'monet_native_preview.prepare()\n',b'monet_native_preview.prepare_process()\n',1)
    settings=p.PRIVATE/'settings-preview/libexec/monet-settings'
    files.update(p.steam_plan(settings.with_name('monet-quick')))
    put(settings,bootstrap(files[settings][0]),0o755)
    utilities=p.HELPERS/'monet-notch-utilities'
    put(utilities,bootstrap(files[utilities][0]),0o755)
    # Store and Games import some adjacent installed helpers by __file__.
    for source in Path('/usr/libexec').glob('monet*'):
        if source.is_file() and source.name not in ('monet-games','monet-store'):
            put(root/'libexec'/source.name,source)
    # Both sides of the installer handoff must use the same review protocol.
    put(root/'libexec/monet-quick', settings.with_name('monet-quick'))
    put(root/'libexec/monet-settings', settings)
    put(settings.with_name('monet-store'), root/'libexec/monet-store')
    for name in ('monet-games','monet-store'):
        launcher=root/'libexec'/name
        # Games and Settings must use the same preview of the launch policy.
        helpers = settings.parent if name == 'monet-games' else root/'libexec'
        data=(ROOT/'linux/libexec'/name).read_bytes().replace(b'@DATADIR@',str(share).encode()).replace(b'@LIBEXECDIR@',str(helpers).encode()).replace(b'@BINDIR@',b'/usr/bin')
        put(launcher,bootstrap(data),0o755)
        put(p.HELPERS/name,launcher)
        for desktop in (ROOT/'linux/share/applications').glob('*.desktop'):
            text=desktop.read_text()
            if '@LIBEXECDIR@/'+name in text and desktop.name != 'monet-windows-program.desktop':
                put(p.DATA/'applications'/desktop.name,text.replace('@LIBEXECDIR@/'+name,str(launcher)).encode())
    files.update(p.store_installers(root/'libexec/monet-store'))
    portal=p.HELPERS/'monet-file-dialog-portal'
    put(portal,wrapper('file-dialogs','/usr/libexec/xdg-desktop-portal-kde'),0o755)
    put(p.CONFIG/'systemd/user/plasma-xdg-desktop-portal-kde.service.d/monet-file-dialogs.conf',
        ('[Service]\nExecStart=\nExecStart='+str(portal)+'\n').encode())
    service=Path('/usr/share/dbus-1/services/org.freedesktop.impl.portal.desktop.kde.service')
    put(p.DATA/'dbus-1/services'/service.name,service.read_text().replace('Exec=/usr/libexec/xdg-desktop-portal-kde','Exec='+str(portal)).encode())
    # Config changes use a temporary native KConfig copy and the same rollback
    # receipt as code. Explicit preview/zoom choices remain intact.
    import tempfile
    with tempfile.TemporaryDirectory() as temp:
        target=p.CONFIG/'kdeglobals';staged=Path(temp)/'kdeglobals'
        staged.write_bytes(target.read_bytes() if target.exists() else b'')
        for key,value in [('Show Inline Previews','true'),('detailViewIconSize','48'),('iconViewIconSize','96'),('listViewIconSize','48')]:
            current=subprocess.check_output(['kreadconfig6','--file',str(staged),'--group','KFileDialog Settings','--key',key],text=True).strip()
            if not current:subprocess.run(['kwriteconfig6','--file',str(staged),'--group','KFileDialog Settings','--key',key,value],check=True)
        put(target,staged.read_bytes(),0o600)
    return files

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--bundles',type=Path,required=True);parser.add_argument('--apply',action='store_true')
    parser.add_argument('--files-only',action='store_true',help='Update just Files and its This PC shortcuts')
    args=parser.parse_args()
    p=load(ROOT/'tools/install-desktop-preview.py','window_preview');files=plan(args.bundles.resolve(),p,files_only=args.files_only)
    if args.apply:p.apply(files)
    else:print(json.dumps(dict(files=len(files),targets=[str(path) for path in files]),indent=2))
