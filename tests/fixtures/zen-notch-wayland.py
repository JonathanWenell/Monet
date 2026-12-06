#!/usr/bin/env python3
"""Actual Flatpak Zen, disposable profile, private KWin/Plasma, real pointer input.

Marionette is enabled only in this test profile. Never attach to a personal one.
"""
import argparse
import json
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from tools.test import private_session,private_plasmashell,stop
from tests.notch_fixture import system_share
from wayland_pointer import Pointer


def run(output,scale):
    output.mkdir(parents=True,exist_ok=True)
    (output/'result.json').unlink(missing_ok=True)
    with private_session() as env:
        data=Path(env['XDG_DATA_HOME']);config=Path(env['XDG_CONFIG_HOME']);home=Path(env['HOME'])
        extension=data/'flatpak/extension/app.zen_browser.zen.systemconfig/x86_64/stable'
        payload=data/'monet-test/zen-systemconfig'
        shutil.copytree(ROOT/'linux/share/monet/zen/systemconfig',payload)
        extension.parent.mkdir(parents=True);extension.symlink_to(payload)
        cfg=extension/'monet-notch.cfg'
        cfg.write_text(cfg.read_text().replace('function layout() {','function layout() { w.__monetLayoutPasses=(w.__monetLayoutPasses||0)+1;'))
        if __import__('os').environ.get('MONET_ZEN_TEST_DEBUG'):
            cfg=extension/'monet-notch.cfg'
            cfg.write_text(cfg.read_text().replace('function attach(w) {','function attach(w) { dump("MONET_ATTACH\\n");').replace('}catch(_){disconnect();}', '}catch(error){dump("MONET_CONNECT "+error+"\\n");disconnect();}').replace('geometry=data;backoff', 'dump("MONET_GEOMETRY "+JSON.stringify(data)+"\\n");geometry=data;backoff').replace('onStopRequest(){','onStopRequest(request,status){dump("MONET_STOP "+status+"\\n");').replace('if(!best)continue;', 'dump("MONET_LAYOUT "+JSON.stringify({left,right,row:row.map(i=>({id:i.e.id,w:i.r.width})),fits:!!best})+"\\n");if(!best)continue;'))
        # Flatpak's own runtime directory differs from this deliberately private
        # runtime. Remap it in the fixture launcher, not in production code.
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1',0));port=reservation.getsockname()[1]
        profile=home/'zen-profile';profile.mkdir()
        prefs={'zen.glance.open-essential-external-links':False,'zen.welcome-screen.seen':True,'browser.shell.checkDefaultBrowser':False,
               'browser.startup.page':0,'browser.startup.homepage_override.mstone':'ignore',
               'datareporting.policy.dataSubmissionPolicyBypassNotification':True,
               'marionette.port':port,'zen.view.use-single-toolbar':False,'zen.view.hide-window-controls':False,
               'browser.dom.window.dump.enabled':True,'ui.GtkCSDMinimizeButton':1,'ui.GtkCSDMaximizeButton':1,'ui.GtkCSDCloseButton':1,'browser.tabs.warnOnClose':False,'browser.warnOnQuit':False}
        (profile/'user.js').write_text('\n'.join('user_pref('+json.dumps(k)+','+json.dumps(v)+');' for k,v in prefs.items()))
        gtk=home/'.var/app/app.zen_browser.zen/config/gtk-3.0';gtk.mkdir(parents=True)
        (gtk/'settings.ini').write_text('[Settings]\ngtk-decoration-layout=:minimize,maximize,close\n')
        (config/'kwinrc').write_text('[Plugins]\nmonet-notch-accessEnabled=true\nmonet-titlesEnabled=false\n')
        shutil.copytree(ROOT/'linux/share/kwin/scripts/monet-notch-access',data/'kwin/scripts/monet-notch-access')
        share=system_share(home/'system-share')
        stage='import runpy;from pathlib import Path;m=runpy.run_path('+repr(str(ROOT/'tools/install-desktop-preview.py'))+',run_name="fixture");m["apply"](m["notch_plan"](Path('+repr(str(share))+')))'
        subprocess.run([sys.executable,'-c',stage],env=env,check=True,stdout=subprocess.DEVNULL)
        look=data/'plasma/look-and-feel/org.monet.fixture.desktop';(look/'contents/layouts').mkdir(parents=True)
        (look/'metadata.json').write_text(json.dumps({'KPackageStructure':'Plasma/LookAndFeel','KPlugin':{'Id':'org.monet.fixture.desktop','Name':'Zen test','Version':'1','License':'MIT'}}))
        (look/'contents/layouts/org.kde.plasma.desktop-layout.js').write_text('var p=new Panel;p.location="top";p.height=40;p.lengthMode="fit";p.alignment="center";p.floating=false;var w=p.addWidget("org.monet.notch");w.currentConfigGroup=["General"];w.writeConfig("hoverControls",false);w.writeConfig("alerts",false);w.writeConfig("previews",false);w.writeConfig("closedClock",true);w.reloadConfig();')
        (config/'kdeglobals').write_text('[KDE]\nLookAndFeelPackage=org.monet.fixture.desktop\nAnimationDurationFactor=1\n')
        env.update(QT_FORCE_STDERR_LOGGING='1',KWIN_COMPOSE='O2',LIBGL_ALWAYS_SOFTWARE='1',LP_NUM_THREADS='2',QT_QPA_PLATFORM='wayland',WAYLAND_DISPLAY='monet-zen-test')
        for key in ('QT_QUICK_BACKEND','QT_QUICK_CONTROLS_STYLE','QT_QPA_PLATFORMTHEME'):env.pop(key,None)
        binary=home/'kwin_wayland';shutil.copyfile('/usr/bin/kwin_wayland',binary);binary.chmod(0o700)
        processes=[];checks=[];logpath=output/'session.log'
        with logpath.open('w') as log:
            def launch(args):
                p=subprocess.Popen(args,env=env,stdout=log,stderr=log,start_new_session=True);processes.append(p);return p
            def until(check,why,timeout=15):
                end=time.monotonic()+timeout
                while time.monotonic()<end:
                    if check():return
                    time.sleep(.1)
                raise AssertionError(why+'\n'+logpath.read_text()[-2500:])
            def bus(*args):return subprocess.check_output(['busctl','--user',*args],env=env,text=True,timeout=5).strip()
            def kwin(script):
                return json.loads(subprocess.check_output([sys.executable,'-c','import json;from tests.test_resume import r;print(json.dumps(r.kwin_script('+repr(script)+')))'],cwd=ROOT,env=env,text=True,timeout=10))
            def windows():return kwin('reply(workspace.stackingOrder.filter(w=>!w.deleted).map(w=>({id:String(w.internalId),pid:w.pid,name:w.resourceClass,dock:w.dock,hidden:w.hidden,minimized:w.minimized,fullscreen:w.fullScreen,mode:Number(w.maximizeMode),frame:rect(w.frameGeometry),client:rect(w.clientGeometry),area:rect(workspace.clientArea(KWin.MaximizeArea,w)),screen:rect(w.output.geometry)})))')
            def shot(name):subprocess.run(['spectacle','--new-instance','-b','-n','-f','-o',str(output/(name+'.png'))],env=env,stdout=log,stderr=log,timeout=12,check=True)
            try:
                launch([str(binary),'--virtual','--width',str(round(1280*scale)),'--height',str(round(900*scale)),'--no-lockscreen','--no-global-shortcuts','--no-kactivities','--socket',env['WAYLAND_DISPLAY']])
                until(lambda:Path(env['XDG_RUNTIME_DIR'],env['WAYLAND_DISPLAY']).exists(),'No private KWin')
                until(lambda:bus('call','org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','NameHasOwner','s','org.kde.KWin')=='b true','KWin did not register its session API')
                if scale!=1:
                    outputs=json.loads(subprocess.check_output(['kscreen-doctor','-j'],env=env,text=True))['outputs']
                    subprocess.run(['kscreen-doctor',f'output.{outputs[0]["name"]}.scale.{scale}'],env=env,stdout=log,stderr=log,check=True)
                helper=launch([sys.executable,str(ROOT/'linux/libexec/monet-notch-access')])
                launch(['/usr/libexec/kactivitymanagerd'])
                launch([sys.executable,str(ROOT/'tests/fixtures/media-keys-wayland.py'),'--player','Music'])
                launch([private_plasmashell(env),'--no-respawn'])
                until(lambda:any(w['dock'] for w in windows()),'No real notch',30)
                rejected=subprocess.run(['busctl','--user','call','org.monet.NotchAccess','/NotchAccess','org.monet.NotchAccess','Geometry','s','{"windows":[],"notches":[]}'],env=env,capture_output=True,text=True)
                assert rejected.returncode and ('Only the compositor' in rejected.stderr or 'Access denied' in rejected.stderr),rejected.stderr
                checks.append('untrusted geometry publisher rejected')
                command=['flatpak','run','--command=env','--nosocket=fallback-x11','--filesystem='+str(home.parent)+':ro','--filesystem='+str(profile),'--filesystem='+str(output),'--filesystem=xdg-run/monet-notch:ro','--env=MOZ_ENABLE_WAYLAND=1','--env=MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1','app.zen_browser.zen','XDG_RUNTIME_DIR='+env['XDG_RUNTIME_DIR'],'WAYLAND_DISPLAY='+str(Path(env['XDG_RUNTIME_DIR'])/env['WAYLAND_DISPLAY']),'/app/bin/launch-script.sh','--new-instance','--profile',str(profile),'--marionette','about:blank']
                browser_process=launch(command)
                until(lambda:f'Listening on port {port}' in logpath.read_text(),'No private Marionette',30)
                until(lambda:any(w['name']=='app.zen_browser.zen' for w in windows()),'Initial Zen window did not map')
                time.sleep(1)
                Browser=runpy.run_path(str(ROOT/'prototypes/passwords/test_zen.py'),run_name='fixture')['Browser']
                browser=Browser.__new__(Browser);browser.sock=socket.create_connection(('127.0.0.1',port),timeout=10);browser.ident=0;browser.read()
                browser.call('WebDriver:NewSession',{'capabilities':{}});browser.call('Marionette:SetContext',{'value':'chrome'})
                def js(script):return browser.js("const w=[...Services.wm.getEnumerator('navigator:browser')][0],doc=w.document;"+script)
                js("const tab=w.gBrowser.addTrustedTab('data:text/html,<title>Monet notch test</title><h1>Private browser fixture</h1>');w.gBrowser.selectedTab=tab;for(const other of [...Services.wm.getEnumerator('navigator:browser')].slice(1))other.close();w.focus();return true;")
                handles=browser.call('WebDriver:GetWindowHandles')
                browser.call('WebDriver:SwitchToWindow',{'handle':handles[0]})
                time.sleep(.5)
                def header():return js("return {width:w.innerWidth,height:w.innerHeight,dpr:w.devicePixelRatio,content:w.gBrowser.selectedBrowser.getBoundingClientRect().toJSON(),items:[...doc.querySelectorAll('.titlebar-buttonbox, #nav-bar-customization-target > *, #zen-sidebar-top-buttons-customization-target > *, #zen-sidebar-top-buttons > toolbarbutton, #PanelUI-button, #unified-extensions-button, #nav-bar-overflow-button')].filter(e=>!['toolbarspring','toolbarseparator','toolbarspacer'].includes(e.localName)&&e.getBoundingClientRect().width>1&&e.getBoundingClientRect().height>1&&w.getComputedStyle(e).visibility==='visible').map(e=>({id:e.id,tag:e.localName,cls:typeof e.className==='string'?e.className:'',rect:e.getBoundingClientRect().toJSON(),translate:e.style.translate})),buttons:[...doc.querySelectorAll('.titlebar-button')].filter(e=>e.getBoundingClientRect().height>1&&e.getBoundingClientRect().width>1).map(e=>({cls:e.className,rect:e.getBoundingClientRect().toJSON()}))};")
                def adapted():return any(e['translate'] for e in header()['items'])
                until(adapted,'Header did not receive notch geometry')
                pointer=Pointer(Path(env['XDG_RUNTIME_DIR'],env['WAYLAND_DISPLAY']),version=4)
                zen=lambda:next(w for w in windows() if w['name']=='app.zen_browser.zen')
                first=zen();ident=first['id']
                def check_header(name):
                    current=zen();h=header();n=next(w['frame'] for w in windows() if w['dock'] and not w['hidden'])
                    ratio=current['client']['width']/h['width'];bad=[]
                    for item in h['items']:
                        r=item['rect'];x=current['client']['x']+r['x']*ratio;y=current['client']['y']+r['y']*ratio
                        if y<n['y']+n['height'] and y+r['height']*ratio>n['y'] and x<n['x']+n['width']-.5 and x+r['width']*ratio>n['x']+.5:bad.append(item)
                    assert not bad,dict(case=name,covered=bad,notch=n,header=h)
                    checks.append(name);(output/(name+'.json')).write_text(json.dumps(dict(window=current,header=h,notch=n),indent=2));return h
                h=check_header('maximized-header')
                assert first['frame']==first['screen']==first['area'],first
                checks.append('maximized window fills screen without reserved strip')
                shot('maximized')
                time.sleep(.5);before=js('return w.__monetLayoutPasses;');time.sleep(1)
                after=js('return w.__monetLayoutPasses;');assert after-before<=2,dict(reason='Header layout does not settle',before=before,after=after)
                checks.append('header settles without a continuous layout loop')
                (output/'urlbar-details.json').write_text(json.dumps(js("return ['urlbar-container','urlbar','urlbar-input','nav-bar','nav-bar-customization-target'].map(id=>{let e=doc.getElementById(id),s=w.getComputedStyle(e);return {id,children:[...e.querySelectorAll('*')].map(c=>({id:c.id,tag:c.localName,rect:c.getBoundingClientRect().toJSON()})),rect:e.getBoundingClientRect().toJSON(),position:s.position,left:s.left,width:s.width,transform:s.transform,translate:s.translate,style:e.getAttribute('style')};});"),indent=2))
                # Native input must hit the relocated original address field.
                field=next(e['rect'] for e in h['items'] if e['id']=='urlbar-container')
                pointer.point(field['x']+field['width']/2,field['y']+field['height']/2);pointer.click()
                until(lambda:js("return w.gURLBar.focused || w.gURLBar.hasAttribute('focused');"),'Relocated address field did not receive focus')
                input_rect=js('return w.gURLBar.inputField.getBoundingClientRect().toJSON();')
                notch=next(v['frame'] for v in windows() if v['dock'] and not v['hidden'])
                assert not (input_rect['y']<notch['height'] and input_rect['x']<notch['x']+notch['width'] and input_rect['right']>notch['x']),input_rect
                checks.append('real pointer focuses relocated address field')
                pointer.key(1,True);pointer.key(1,False)
                js("w.gURLBar.view.close();w.gURLBar.inputField.blur();w.gBrowser.selectedBrowser.focus();return true;")
                until(lambda:not js('return w.gURLBar.view.isOpen;'),'Address suggestions did not close')
                def place(rect):
                    kwin('const w=workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(ident)+');w.setMaximize(false,false);reply(true)')
                    until(lambda:zen()['mode']==0,'Browser did not unmaximize')
                    time.sleep(.25)
                    kwin('const w=workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(ident)+');w.frameGeometry='+json.dumps(rect)+';reply(true)')
                    until(lambda:all(abs(zen()['frame'][k]-v)<1 for k,v in rect.items()),'Browser did not reach requested geometry')
                    time.sleep(.4)
                def click_button(suffix):
                    h=header();frame=zen()['client'];r=next(b['rect'] for b in h['buttons'] if 'titlebar-'+suffix in b['cls']);ratio=frame['width']/h['width']
                    pointer.point(frame['x']+(r['x']+r['width']/2)*ratio,frame['y']+(r['y']+r['height']/2)*ratio);time.sleep(.1);pointer.click()
                for name,rect in [('left-overlap',dict(x=0,y=0,width=650,height=700)),('right-overlap',dict(x=700,y=0,width=580,height=700)),('away',dict(x=100,y=180,width=900,height=650))]:
                    place(rect)
                    if name=='away':assert not adapted(),header();checks.append('moving away restores original header styles')
                    else:
                        check_header(name);shot(name)
                        if name=='left-overlap':
                            click_button('min');until(lambda:zen()['minimized'],'Relocated minimize button missed')
                            kwin('const w=workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(ident)+');w.minimized=false;workspace.activeWindow=w;reply(true)')
                            until(lambda:not zen()['minimized'],'Browser did not restore after minimization');time.sleep(.3)
                            click_button('max');until(lambda:zen()['mode']==3,'Relocated maximize button missed')
                            click_button('restore');until(lambda:zen()['mode']==0,'Restore button missed')
                            checks.append('real minimize maximize and restore buttons')
                kwin('const w=workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(ident)+');w.setMaximize(true,true);reply(true)')
                until(adapted,'Maximizing did not readapt')
                stop(helper)
                until(lambda:not adapted(),'Disconnected helper left stale header styles')
                checks.append('helper loss restores original header')
                helper=launch([sys.executable,str(ROOT/'linux/libexec/monet-notch-access')])
                until(adapted,'Restarted helper did not reconnect',35)
                check_header('helper-reconnected')
                js('w.fullScreen=true;return true;')
                until(lambda:not adapted(),'Fullscreen retained notch header adjustments')
                js('w.fullScreen=false;return true;')
                until(adapted,'Leaving fullscreen did not readapt')
                checks.append('fullscreen enters and exits cleanly')
                # Different windows from the same browser PID must not share geometry.
                js('w.__monetSecond=w.OpenBrowserWindow();return true;')
                until(lambda:len([v for v in windows() if v['name']=='app.zen_browser.zen'])==2,'Second Zen window did not map')
                second=next(v for v in windows() if v['name']=='app.zen_browser.zen' and v['id']!=ident)
                second_id=second['id'];time.sleep(.6)
                place(dict(x=100,y=180,width=900,height=650))
                kwin('const w=workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(second_id)+');w.setMaximize(true,true);reply(true)')
                until(lambda:js("return !!w.__monetSecond?.document.querySelector('[style*=translate]');"),'Second Zen window did not adapt')
                assert not adapted(),'Geometry from second Zen window leaked into first'
                checks.append('two same-process browser windows use separate geometry')
                # Close the second window through its original native button.
                r=js("return w.__monetSecond.document.querySelector('.titlebar-close').getBoundingClientRect().toJSON();")
                second=next(v for v in windows() if v['id']==second_id)
                pointer.point(second['client']['x']+r['x']+r['width']/2,second['client']['y']+r['y']+r['height']/2);pointer.click()
                until(lambda:len([v for v in windows() if v['name']=='app.zen_browser.zen'])==1,'Native close button did not close the second window')
                checks.append('real native close button')
                kwin('const w=workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(ident)+');w.setMaximize(true,true);reply(true)')
                until(adapted,'Primary window did not readapt')
                js("Services.prefs.setBoolPref('zen.view.use-single-toolbar',true);return true;")
                time.sleep(.8);check_header('single-toolbar');shot('single-toolbar')
                (output/'result.json').write_text(json.dumps(dict(ok=True,scale=scale,checks=checks),indent=2));print(json.dumps(dict(ok=True,scale=scale,checks=checks)))
                browser.close();pointer.sock.close()
            finally:
                if 'browser' in locals():
                    try:(output/'browser-windows.json').write_text(json.dumps(browser.js("return [...Services.wm.getEnumerator('navigator:browser')].map(w=>({outerWidth:w.outerWidth,innerWidth:w.innerWidth,windowState:w.windowState,screenX:w.screenX,screenY:w.screenY,handle:w.docShell.treeOwner.QueryInterface(Ci.nsIBaseWindow).nativeHandle}));"),indent=2));(output/'last-header.json').write_text(json.dumps(header(),indent=2))
                    except Exception:pass
                for process in reversed(processes):stop(process)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('output',type=Path);parser.add_argument('--scale',type=float,default=1)
    args=parser.parse_args();run(args.output.resolve(),args.scale)
