#!/usr/bin/env python3
"""Real Settings frames, compositor geometry and pointer input under a real notch."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))

def worker(output):
    from PySide6.QtCore import QPointF,QTimer,QSettings,QPoint
    from PySide6.QtWidgets import QApplication,QToolButton
    app=QApplication([])
    from tests.test_settings_navigation import SettingsNavigation
    SettingsNavigation.setUpClass()
    cases=[]
    for i in range(2):
        case=SettingsNavigation();case.setUp();case.window.setTitle('Settings fixture '+str(i));cases.append(case)
    sys.path.insert(0,str(ROOT/'linux/share/monet/utilities'))
    from window import Window
    from notch_settings import NotchSettingsWindow
    owner=Window('/usr/libexec',defer_catalog=True)
    owner.settings=QSettings(str(Path.home()/'fixture.ini'),QSettings.IniFormat)
    widget=NotchSettingsWindow(owner);widget.setWindowTitle('Settings fixture 2');widget.open_page('tools')
    def report():
        rows=[]
        for case in cases:
            w=case.window
            controls={}
            for name in ('windowMinimize','windowMaximize','windowClose'):
                item=case.item(name);p=item.mapToScene(QPointF(0,0))
                controls[name]=dict(x=p.x(),y=p.y(),width=item.width(),height=item.height())
            n=w.property('notchObstruction')
            rows.append(dict(title=w.title(),visible=w.isVisible(),size=[w.width(),w.height()],
                notch=dict(x=n.x(),y=n.y(),width=n.width(),height=n.height()),controls=controls))
        controls={}
        for action in ('minimize','maximize','close'):
            button=widget.findChild(QToolButton,'settings-'+action);p=button.mapTo(widget,QPoint(0,0))
            controls['window'+action.title()]=dict(x=p.x(),y=p.y(),width=button.width(),height=button.height())
        n=widget.notch_client.property('obstruction')
        rows.append(dict(title=widget.windowTitle(),visible=widget.isVisible(),size=[widget.width(),widget.height()],
            notch=dict(x=n.x(),y=n.y(),width=n.width(),height=n.height()),controls=controls))
        tmp=output/'parts.tmp';tmp.write_text(json.dumps(rows));tmp.replace(output/'parts.json')
    timer=QTimer();timer.timeout.connect(report);timer.start(50)
    return SettingsNavigation.app.exec()

def run(output,scale):
    from tools.test import private_session,private_plasmashell,stop
    from tests.notch_fixture import system_share
    from wayland_pointer import Pointer
    output.mkdir(parents=True,exist_ok=True)
    (output/'result.json').unlink(missing_ok=True)
    with private_session() as env:
        data=Path(env['XDG_DATA_HOME']);config=Path(env['XDG_CONFIG_HOME']);home=Path(env['HOME'])
        shutil.copytree(ROOT/'linux/share/kwin/scripts/monet-notch-access',data/'kwin/scripts/monet-notch-access')
        (config/'kwinrc').write_text('[Plugins]\nmonet-notch-accessEnabled=true\nmonet-titlesEnabled=false\n')
        share=system_share(home/'system-share')
        stage='import runpy;from pathlib import Path;m=runpy.run_path('+repr(str(ROOT/'tools/install-desktop-preview.py'))+',run_name="fixture");m["apply"](m["notch_plan"](Path('+repr(str(share))+')))'
        subprocess.run([sys.executable,'-c',stage],env=env,check=True,stdout=subprocess.DEVNULL)
        look=data/'plasma/look-and-feel/org.monet.fixture.desktop';(look/'contents/layouts').mkdir(parents=True)
        (look/'metadata.json').write_text(json.dumps({'KPackageStructure':'Plasma/LookAndFeel','KPlugin':{'Id':'org.monet.fixture.desktop','Name':'Window test','Version':'1','License':'MIT'}}))
        (look/'contents/layouts/org.kde.plasma.desktop-layout.js').write_text('var p=new Panel;p.location="top";p.height=40;p.lengthMode="fit";p.alignment="center";p.floating=false;var w=p.addWidget("org.monet.notch");w.currentConfigGroup=["General"];w.writeConfig("hoverControls",false);w.writeConfig("alerts",false);w.writeConfig("closedClock",true);w.reloadConfig();')
        (config/'kdeglobals').write_text('[KDE]\nLookAndFeelPackage=org.monet.fixture.desktop\nAnimationDurationFactor=1\n')
        env.update(QT_FORCE_STDERR_LOGGING='1',KWIN_COMPOSE='O2',LIBGL_ALWAYS_SOFTWARE='1',LP_NUM_THREADS='2',QT_QPA_PLATFORM='wayland',WAYLAND_DISPLAY='monet-own-frame-test')
        for key in ('QT_QUICK_BACKEND','QT_QUICK_CONTROLS_STYLE','QT_QPA_PLATFORMTHEME'):env.pop(key,None)
        binary=home/'kwin_wayland';shutil.copyfile('/usr/bin/kwin_wayland',binary);binary.chmod(0o700)
        processes=[];checks=[];logpath=output/'session.log'
        with logpath.open('w') as log:
            def launch(args):
                p=subprocess.Popen(args,env=env,cwd=ROOT,stdout=log,stderr=log,start_new_session=True);processes.append(p);return p
            def until(check,why,timeout=20):
                end=time.monotonic()+timeout
                while time.monotonic()<end:
                    if check():return
                    time.sleep(.1)
                raise AssertionError(why+'\n'+logpath.read_text()[-2500:])
            def bus(*args):return subprocess.check_output(['busctl','--user',*args],env=env,text=True,timeout=5).strip()
            def kwin(script):
                return json.loads(subprocess.check_output([sys.executable,'-c','import json;from tests.test_resume import r;print(json.dumps(r.kwin_script('+repr(script)+')))'],cwd=ROOT,env=env,text=True,timeout=10))
            def windows():return kwin('reply(workspace.stackingOrder.filter(w=>!w.deleted).map(w=>({id:String(w.internalId),pid:w.pid,title:w.caption,dock:w.dock,hidden:w.hidden,minimized:w.minimized,fullscreen:w.fullScreen,mode:Number(w.maximizeMode),frame:rect(w.frameGeometry),client:rect(w.clientGeometry),area:rect(workspace.clientArea(KWin.MaximizeArea,w))})))')
            def client(i=0):return next((w for w in windows() if w['title'].startswith('Settings fixture '+str(i))),{})
            def action(js,i=0):return kwin('const w=workspace.stackingOrder.find(w=>w.caption.startsWith("Settings fixture '+str(i)+'"));if(w){'+js+'}reply(!!w);')
            def parts(i=0):
                try:return json.loads((output/'parts.json').read_text())[i]
                except (OSError,ValueError,IndexError):return {}
            def notch():return next(w['frame'] for w in windows() if w['dock'] and not w['hidden'])
            def reachable(i=0):
                p=parts(i);w=client(i);n=notch()
                if not p or not w or p['notch']['width']<=0:return False
                for b in p['controls'].values():
                    x=w['client']['x']+b['x'];y=w['client']['y']+b['y']
                    if x<n['x']+n['width'] and x+b['width']>n['x'] and y<n['y']+n['height'] and y+b['height']>n['y']:return False
                return True
            def click(name,i=0):
                w=client(i);b=parts(i)['controls'][name]
                pointer.point(w['client']['x']+b['x']+b['width']/2,w['client']['y']+b['y']+b['height']/2);time.sleep(.1);pointer.click()
            try:
                launch([str(binary),'--virtual','--width',str(round(2020*scale)),'--height',str(round(1000*scale)),'--no-lockscreen','--no-global-shortcuts','--no-kactivities','--socket',env['WAYLAND_DISPLAY']])
                until(lambda:Path(env['XDG_RUNTIME_DIR'],env['WAYLAND_DISPLAY']).exists(),'No private compositor')
                until(lambda:bus('call','org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','NameHasOwner','s','org.kde.KWin')=='b true','Compositor bus not ready')
                if scale!=1:
                    outputs=json.loads(subprocess.check_output(['kscreen-doctor','-j'],env=env,text=True))['outputs']
                    subprocess.run(['kscreen-doctor',f'output.{outputs[0]["name"]}.scale.{scale}'],env=env,stdout=log,stderr=log,check=True)
                launch(['/usr/libexec/kactivitymanagerd'])
                launch([sys.executable,str(ROOT/'tests/fixtures/media-keys-wayland.py'),'--player','Music'])
                launch([private_plasmashell(env),'--no-respawn'])
                until(lambda:any(w['dock'] for w in windows()),'No real notch',30)
                helper=launch([sys.executable,str(ROOT/'linux/libexec/monet-notch-access')])
                launch([sys.executable,str(Path(__file__).resolve()),'worker',str(output)])
                until(lambda:client(0) and client(1) and client(2) and parts(2),'Settings did not open')
                pointer=Pointer(Path(env['XDG_RUNTIME_DIR'])/env['WAYLAND_DISPLAY'])
                action('w.minimized=true;',1)
                action('w.minimized=true;',2)
                for name,width in [('left-half',1010),('wide-left',1200)]:
                    action('w.setMaximize(false,false);w.frameGeometry={x:0,y:0,width:'+str(width)+',height:1000};workspace.activeWindow=w;')
                    until(reachable,'Covered controls in '+name)
                    w=client();assert w['frame']['y']==0 and abs(w['frame']['height']-1000)<2,w
                    subprocess.run(['spectacle','--new-instance','-b','-n','-f','-o',str(output/(name+'.png'))],env=env,stdout=log,stderr=log,timeout=12,check=True)
                    checks.append(dict(case=name,window=w,parts=parts(),notch=notch()))
                    click('windowMinimize');until(lambda:client().get('minimized'),'Minimize did not reach Settings')
                    action('w.minimized=false;workspace.activeWindow=w;');until(reachable,'Restore lost notch geometry')
                bus('call','org.mpris.MediaPlayer2.Music','/org/mpris/MediaPlayer2','org.monet.TestPlayer','SetTitle','s','A much longer title changes the notch')
                until(reachable,'Media resize covered controls')
                checks.append(dict(case='media-resize',parts=parts(),notch=notch()))
                click('windowMaximize');until(lambda:client().get('mode')==3,'Maximize did not reach Settings')
                until(reachable,'Maximized controls covered')
                w=client();assert w['frame']==w['area'] and abs(w['frame']['height']-1000)<2,w
                checks.append(dict(case='maximized-full-height',window=w,parts=parts()))
                action('w.fullScreen=true;');until(lambda:parts().get('notch',{}).get('width')==0,'Fullscreen kept obstruction')
                action('w.fullScreen=false;');until(reachable,'Fullscreen exit lost geometry')
                stop(helper);until(lambda:parts().get('notch',{}).get('width')==0,'Dead service left stale geometry')
                def cpu():
                    # The client must back off while its service is absent;
                    # an immediate reconnect timer otherwise spins on one CPU.
                    fields=Path('/proc/'+str(client()['pid'])+'/stat').read_text().rsplit(')',1)[1].split()
                    return (int(fields[11])+int(fields[12]))/os.sysconf('SC_CLK_TCK')
                before_cpu=cpu();time.sleep(2.2);absent_cpu=cpu()-before_cpu
                assert absent_cpu<1.0,('Missing-service reconnect loop',absent_cpu)
                helper=launch([sys.executable,str(ROOT/'linux/libexec/monet-notch-access')]);until(reachable,'Client did not reconnect')
                checks.append(dict(case='fullscreen-and-service-restart',missingServiceCpuSeconds=absent_cpu))
                action('w.minimized=false;w.frameGeometry={x:1300,y:200,width:700,height:600};',1)
                until(lambda:parts(1).get('notch',{}).get('width')==0,'Second same-process window got wrong geometry')
                action('workspace.activeWindow=w;');click('windowClose');until(lambda:not client(),'Close did not reach Settings')
                assert client(1),'Close reached another window'
                action('w.minimized=false;w.setMaximize(false,false);w.frameGeometry={x:0,y:0,width:1010,height:1000};workspace.activeWindow=w;',2)
                until(lambda:reachable(2),'Widget Settings controls covered')
                checks.append(dict(case='widget-settings',window=client(2),parts=parts(2),notch=notch()))
                click('windowMinimize',2);until(lambda:client(2).get('minimized'),'Widget minimize failed')
                action('w.minimized=false;workspace.activeWindow=w;',2);until(lambda:reachable(2),'Widget restore lost geometry')
                click('windowClose',2);until(lambda:not client(2),'Widget close failed')
                result=dict(ok=True,scale=scale,checks=checks,sameProcessIsolation=True,actualPointerActions=['minimize','maximize','close'])
                (output/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
            finally:
                for p in reversed(processes):stop(p)

if __name__=='__main__':
    if sys.argv[1]=='worker':sys.exit(worker(Path(sys.argv[2])))
    run(Path(sys.argv[1]).resolve(),float(sys.argv[2]) if len(sys.argv)>2 else 1)
