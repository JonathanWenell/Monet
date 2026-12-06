#!/usr/bin/env python3
"""Actual Discord and GTK custom controls under the notch, in a private desktop.

No account login, personal profile, remote debugging or host input is used.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))

def gtk_client():
    import gi
    gi.require_version('Gtk','4.0')
    from gi.repository import Gtk
    app=Gtk.Application(application_id='org.monet.TestCustomControls')
    def activate(app):
        window=Gtk.ApplicationWindow(application=app,title='Generic GTK custom controls')
        header=Gtk.HeaderBar();header.set_decoration_layout('menu:minimize,maximize,close')
        window.set_titlebar(header);window.set_default_size(850,600)
        window.set_child(Gtk.Label(label='Unmodified GTK header with its own window buttons'))
        window.present()
    app.connect('activate',activate);app.run([])

def run(output,scale,baseline=False):
    from tools.test import private_session,private_plasmashell,stop
    from tests.notch_fixture import system_share
    from wayland_pointer import Pointer
    from notch_title_sides import instrument
    output.mkdir(parents=True,exist_ok=True);(output/'result.json').unlink(missing_ok=True)
    identity=subprocess.check_output(['flatpak','info','--show-commit','com.discordapp.Discord'],text=True).strip()
    with private_session() as env:
        home,config,data,runtime=(Path(env[k]) for k in ('HOME','XDG_CONFIG_HOME','XDG_DATA_HOME','XDG_RUNTIME_DIR'))
        package=data/'kwin/scripts/monet-titles'
        shutil.copytree(ROOT/'linux/share/kwin/scripts/monet-titles',package)
        if baseline:
            for name in ('main.qml','TitleBar.qml','hover.js'):
                path='linux/share/kwin/scripts/monet-titles/contents/ui/'+name
                (package/'contents/ui'/name).write_bytes(subprocess.check_output(['git','show','HEAD:'+path],cwd=ROOT))
        for qml in package.rglob('*.qml'):qml.write_text(qml.read_text().replace('@DATADIR@','/usr/share'))
        instrument(package/'contents/ui/TitleBar.qml')
        (config/'kwinrc').write_text('[Plugins]\nmonet-titlesEnabled=true\nmonet-notch-accessEnabled=false\n')
        share=system_share(home/'system-share')
        stage='import runpy;from pathlib import Path;m=runpy.run_path('+repr(str(ROOT/'tools/install-desktop-preview.py'))+',run_name="fixture");m["apply"](m["notch_plan"](Path('+repr(str(share))+')))'
        subprocess.run([sys.executable,'-c',stage],env=env,check=True,stdout=subprocess.DEVNULL)
        look=data/'plasma/look-and-feel/org.monet.fixture.desktop';(look/'contents/layouts').mkdir(parents=True)
        (look/'metadata.json').write_text(json.dumps({'KPackageStructure':'Plasma/LookAndFeel','KPlugin':{'Id':'org.monet.fixture.desktop','Name':'Custom controls test','Version':'1','License':'MIT'}}))
        (look/'contents/layouts/org.kde.plasma.desktop-layout.js').write_text('var p=new Panel;p.location="top";p.height=40;p.lengthMode="fit";p.alignment="center";p.floating=false;var w=p.addWidget("org.monet.notch");w.currentConfigGroup=["General"];w.writeConfig("hoverControls",false);w.writeConfig("alerts",false);w.writeConfig("closedClock",true);w.reloadConfig();')
        (config/'kdeglobals').write_text('[KDE]\nLookAndFeelPackage=org.monet.fixture.desktop\nAnimationDurationFactor=1\n')
        env.update(QT_FORCE_STDERR_LOGGING='1',KWIN_COMPOSE='O2',LIBGL_ALWAYS_SOFTWARE='1',LP_NUM_THREADS='2',QT_QPA_PLATFORM='wayland',WAYLAND_DISPLAY='monet-csd-test')
        for key in ('QT_QUICK_BACKEND','QT_QUICK_CONTROLS_STYLE','QT_QPA_PLATFORMTHEME'):env.pop(key,None)
        binary=home/'kwin_wayland';shutil.copyfile('/usr/bin/kwin_wayland',binary);binary.chmod(0o700)
        processes=[];checks=[];logpath=output/'session.log'
        with logpath.open('w') as log:
            def launch(args):
                p=subprocess.Popen(args,env=env,cwd=ROOT,stdout=log,stderr=log,start_new_session=True);processes.append(p);return p
            def until(check,why,timeout=20):
                end=time.monotonic()+timeout
                while time.monotonic()<end:
                    result=check()
                    if result:return result
                    time.sleep(.1)
                raise AssertionError(why+'\n'+logpath.read_text()[-2500:])
            def bus(*args):return subprocess.check_output(['busctl','--user',*args],env=env,text=True,timeout=5).strip()
            def kwin(script):
                return json.loads(subprocess.check_output([sys.executable,'-c','import json;from tests.test_resume import r;print(json.dumps(r.kwin_script('+repr(script)+')))'],cwd=ROOT,env=env,text=True,timeout=10))
            def windows():return kwin('reply(workspace.stackingOrder.filter(w=>!w.deleted).map(w=>({id:String(w.internalId),pid:w.pid,title:w.caption,name:w.resourceClass,dock:w.dock,hidden:w.hidden,minimized:w.minimized,fullscreen:w.fullScreen,mode:Number(w.maximizeMode),noBorder:w.noBorder,csd:w.clientSideDecorated,frame:rect(w.frameGeometry),client:rect(w.clientGeometry),area:rect(workspace.clientArea(KWin.MaximizeArea,w)),screen:rect(w.output.geometry)})))')
            def shot(name):subprocess.run(['spectacle','--new-instance','-b','-n','-f','-o',str(output/(name+'.png'))],env=env,stdout=log,stderr=log,timeout=12,check=True)
            def same_rect(a,b):return all(abs(a[k]-b[k])<.001 for k in ('x','y','width','height'))
            def parts():
                lines=[line.split('MONET_TITLE_PARTS ',1)[1] for line in logpath.read_text().splitlines() if 'MONET_TITLE_PARTS ' in line]
                return json.loads(lines[-1]) if lines else {}
            try:
                launch([str(binary),'--virtual','--width',str(round(2020*scale)),'--height',str(round(1000*scale)),'--no-lockscreen','--no-global-shortcuts','--no-kactivities','--socket',env['WAYLAND_DISPLAY']])
                until(lambda:(runtime/env['WAYLAND_DISPLAY']).exists(),'No private compositor')
                until(lambda:bus('call','org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','NameHasOwner','s','org.kde.KWin')=='b true','Compositor bus not ready')
                if scale!=1:
                    outputs=json.loads(subprocess.check_output(['kscreen-doctor','-j'],env=env,text=True))['outputs']
                    subprocess.run(['kscreen-doctor',f'output.{outputs[0]["name"]}.scale.{scale}'],env=env,stdout=log,stderr=log,check=True)
                launch(['/usr/libexec/kactivitymanagerd'])
                launch([sys.executable,str(ROOT/'tests/fixtures/media-keys-wayland.py'),'--player','Music'])
                launch([private_plasmashell(env),'--no-respawn'])
                until(lambda:any(w['dock'] for w in windows()),'No real notch',30)
                bus('call','org.mpris.MediaPlayer2.Music','/org/mpris/MediaPlayer2','org.monet.TestPlayer','SetTitle','s','Lady (Hear Me Tonight)')
                profile=home/'discord-profile';profile.mkdir()
                for folder in ('discord-config','discord-cache','discord-data'):(home/folder).mkdir()
                command=['flatpak','run','--command=env','--nosocket=x11','--nosocket=fallback-x11',
                    '--filesystem='+str(home),'--filesystem='+str(runtime/env['WAYLAND_DISPLAY'])+':ro',
                    'com.discordapp.Discord','HOME='+str(home),'XDG_CONFIG_HOME='+str(home/'discord-config'),
                    'XDG_CACHE_HOME='+str(home/'discord-cache'),'XDG_DATA_HOME='+str(home/'discord-data'),
                    'XDG_RUNTIME_DIR='+str(runtime),'WAYLAND_DISPLAY='+str(runtime/env['WAYLAND_DISPLAY']),
                    '/app/bin/com.discordapp.Discord','--user-data-dir='+str(profile),'--ozone-platform=wayland']
                launch(command)
                discord=until(lambda:next((w for w in windows() if 'discord' in w['name'].lower() and w['client']['width']>600),None),'Actual Discord did not open',60)
                # The renderer may finish its welcome/login screen after mapping.
                time.sleep(3)
                pointer=Pointer(runtime/env['WAYLAND_DISPLAY'])
                for kind,initial in [('discord',discord),('gtk',None)]:
                    if kind=='gtk':
                        launch([sys.executable,__file__,'--gtk-client'])
                        initial=until(lambda:next((w for w in windows() if w['title']=='Generic GTK custom controls'),None),'GTK did not open')
                    ident=initial['id']
                    def client():return next((w for w in windows() if w['id']==ident),{})
                    def action(js):return kwin('const w=workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(ident)+');if(w){'+js+'}reply(!!w)')
                    def place(x=0,y=0,width=1100):
                        pointer.point(1500,700);action('w.minimized=false;w.setMaximize(false,false);w.frameGeometry='+json.dumps(dict(x=x,y=y,width=width,height=1000-y))+';workspace.activeWindow=w;')
                        until(lambda:abs(client()['frame']['x']-x)<2 and abs(client()['frame']['y']-y)<2,'Placement did not settle')
                        time.sleep(.4)
                    def reveal():
                        pointer.point(1500,700);time.sleep(.45)
                        c=client()['client'];n=next(w['frame'] for w in windows() if w['dock'] and not w['hidden'])
                        x=c['x']+50 if c['x']+50<n['x'] else c['x']+c['width']-50
                        pointer.point(x,c['y']+2)
                        until(lambda:parts().get('open') and parts().get('title')==client()['title'],'Fallback did not reveal')
                        p=parts();n=next(w['frame'] for w in windows() if w['dock'] and not w['hidden'])
                        for item in p['controls'].values():
                            if item['visible']:
                                assert item['x']+item['w']/2<=n['x']+1 or item['x']-item['w']/2>=n['x']+n['width']-1,(p,n)
                        assert p['layout']['main']['y']==round(c['y']),p
                        assert p['layout']['main']['width']<=176,p
                        return p
                    def click(name):
                        b=parts()['controls'][name];assert b['visible'] and b['enabled'],b
                        pointer.point(b['x'],b['y']);time.sleep(.15);pointer.click()
                    place()
                    if baseline:
                        pointer.point(50,2);time.sleep(.8);assert not parts().get('open'),parts()
                        shot(kind+'-before');checks.append(dict(app=kind,reproducedMissingControls=True,window=client()))
                    else:
                        for location,x,y,width in [('left',0,0,1100),('right',1000,0,1000),('floating',0,100,1100)]:
                            place(x,y,width)
                            if location=='floating':
                                pointer.point(50,102);time.sleep(.8);assert not parts().get('open'),parts()
                                checks.append(dict(app=kind,case='unobstructed-no-duplicate'));continue
                            before=client();shown=reveal();shot(kind+'-'+location)
                            click('titleMinimize');until(lambda:client().get('minimized'),'Minimize did not reach '+kind)
                            action('w.minimized=false;workspace.activeWindow=w;');reveal()
                            assert same_rect(client()['frame'],before['frame']),('Fallback moved/resized app',before['frame'],client()['frame'])
                            checks.append(dict(app=kind,case=location,window=before,parts=shown,actions=['minimize','restore']))
                        place();reveal();click('titleMaximize');until(lambda:client().get('mode')==3,'Maximize did not reach '+kind)
                        full=client();assert same_rect(full['frame'],full['area']) and same_rect(full['area'],full['screen']),full
                        until(lambda:not parts().get('open'),'Fallback duplicates unobstructed maximized controls')
                        action('w.fullScreen=true');time.sleep(.4);pointer.point(50,2);time.sleep(.5);assert not parts().get('open')
                        action('w.fullScreen=false');place();reveal();click('titleClose')
                        until(lambda:not client() or client()['hidden'],'Close did not reach '+kind)
                        checks.append(dict(app=kind,case='maximize-full-height-fullscreen-close',window=full))
                    if client():action('w.closeWindow()')
                assert subprocess.check_output(['flatpak','info','--show-commit','com.discordapp.Discord'],text=True).strip()==identity
                (output/'result.json').write_text(json.dumps(dict(ok=True,baseline=baseline,scale=scale,discordCommit=identity,checks=checks),indent=2)+'\n')
            finally:
                # Flatpak may put descendants in a separate systemd scope. Ask
                # only this disposable compositor's Discord windows to close.
                try:kwin('for(const w of workspace.stackingOrder)if(!w.deleted&&String(w.resourceClass).toLowerCase().includes("discord"))w.closeWindow();reply(true)')
                except Exception:pass
                for process in reversed(processes):stop(process)

if __name__=='__main__':
    if '--gtk-client' in sys.argv:gtk_client()
    else:
        parser=argparse.ArgumentParser();parser.add_argument('output',type=Path);parser.add_argument('--scale',type=float,default=1);parser.add_argument('--baseline',action='store_true');args=parser.parse_args()
        run(args.output.resolve(),args.scale,args.baseline)
