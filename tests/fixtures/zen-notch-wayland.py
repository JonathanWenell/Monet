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


def run(output,scale,compact=False,hover_lifecycle=False):
    output.mkdir(parents=True,exist_ok=True)
    (output/'result.json').unlink(missing_ok=True)
    with private_session() as env:
        data=Path(env['XDG_DATA_HOME']);config=Path(env['XDG_CONFIG_HOME']);home=Path(env['HOME'])
        # Match login-time preparation, but deliberately start the geometry
        # service only after Flatpak has created the browser sandbox. Otherwise
        # this fixture masks the first-launch missing-directory mount race.
        subprocess.run(['systemd-tmpfiles','--user','--create',str(ROOT/'linux/share/user-tmpfiles.d/monet-notch.conf')],env=env,check=True)
        assert Path(env['XDG_RUNTIME_DIR'],'monet-notch').is_dir()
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
        if compact:
            prefs.update({'zen.view.use-single-toolbar':True,'zen.view.hide-window-controls':True,
                          'zen.view.compact.enable-at-startup':True,'zen.theme.content-element-separation':0,
                          'toolkit.legacyUserProfileCustomizations.stylesheets':True})
            chrome=profile/'chrome';chrome.mkdir()
            shutil.copytree(ROOT/'linux/share/monet/zen',chrome/'monet')
            (chrome/'userChrome.css').write_text('@import url("monet/zen.css");\n')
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
                screen_width,screen_height=(2021,1263) if compact else (1280,900)
                launch([str(binary),'--virtual','--width',str(round(screen_width*scale)),'--height',str(round(screen_height*scale)),'--no-lockscreen','--no-global-shortcuts','--no-kactivities','--socket',env['WAYLAND_DISPLAY']])
                until(lambda:Path(env['XDG_RUNTIME_DIR'],env['WAYLAND_DISPLAY']).exists(),'No private KWin')
                until(lambda:bus('call','org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','NameHasOwner','s','org.kde.KWin')=='b true','KWin did not register its session API')
                if scale!=1:
                    outputs=json.loads(subprocess.check_output(['kscreen-doctor','-j'],env=env,text=True))['outputs']
                    subprocess.run(['kscreen-doctor',f'output.{outputs[0]["name"]}.scale.{scale}'],env=env,stdout=log,stderr=log,check=True)
                launch(['/usr/libexec/kactivitymanagerd'])
                launch([sys.executable,str(ROOT/'tests/fixtures/media-keys-wayland.py'),'--player','Music'])
                launch([private_plasmashell(env),'--no-respawn'])
                until(lambda:any(w['dock'] for w in windows()),'No real notch',30)
                if compact:
                    bus('call','org.mpris.MediaPlayer2.Music','/org/mpris/MediaPlayer2','org.monet.TestPlayer','SetTitle','s','A longer song title')
                assert not Path(env['XDG_RUNTIME_DIR'],'monet-notch/geometry.sock').exists()
                # Bind only the socket and notch directory, not their parent:
                # a parent bind would hide Flatpak's missing-directory race.
                runtime=Path(env['XDG_RUNTIME_DIR'])
                command=['flatpak','run','--command=env','--nosocket=fallback-x11','--filesystem='+str(home)+':ro','--filesystem='+str(runtime/env['WAYLAND_DISPLAY'])+':ro','--filesystem='+str(runtime/'monet-notch')+':ro','--filesystem='+str(profile),'--filesystem='+str(output),'--env=MOZ_ENABLE_WAYLAND=1','--env=MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1','app.zen_browser.zen','XDG_RUNTIME_DIR='+env['XDG_RUNTIME_DIR'],'WAYLAND_DISPLAY='+str(runtime/env['WAYLAND_DISPLAY']),'/app/bin/launch-script.sh','--new-instance','--profile',str(profile),'--marionette','about:blank']
                browser_process=launch(command)
                until(lambda:f'Listening on port {port}' in logpath.read_text(),'No private Marionette',30)
                until(lambda:any(w['name']=='app.zen_browser.zen' for w in windows()),'Initial Zen window did not map')
                helper=launch([sys.executable,str(ROOT/'linux/libexec/monet-notch-access')])
                until(lambda:Path(env['XDG_RUNTIME_DIR'],'monet-notch/geometry.sock').exists(),'No geometry socket')
                rejected=subprocess.run(['busctl','--user','call','org.monet.NotchAccess','/NotchAccess','org.monet.NotchAccess','Geometry','s','{"windows":[],"notches":[]}'],env=env,capture_output=True,text=True)
                assert rejected.returncode and ('Only the compositor' in rejected.stderr or 'Access denied' in rejected.stderr),rejected.stderr
                checks.append('untrusted geometry publisher rejected')
                time.sleep(1)
                Browser=runpy.run_path(str(ROOT/'prototypes/passwords/test_zen.py'),run_name='fixture')['Browser']
                browser=Browser.__new__(Browser);browser.sock=socket.create_connection(('127.0.0.1',port),timeout=10);browser.ident=0;browser.read()
                browser.call('WebDriver:NewSession',{'capabilities':{}});browser.call('Marionette:SetContext',{'value':'chrome'})
                def js(script):return browser.js("const w=[...Services.wm.getEnumerator('navigator:browser')][0],doc=w.document;"+script)
                assert js("""return ["zen.window-sync.sync-only-pinned-tabs",
                    "zen.workspaces.swipe-actions.edge-actions", "middlemouse.paste"].map(
                    key => Services.prefs.getBoolPref(key))""") == [True, False, False]
                js("const tab=w.gBrowser.addTrustedTab('data:text/html,<title>Monet notch test</title><h1>Private browser fixture</h1>');w.gBrowser.selectedTab=tab;for(const other of [...Services.wm.getEnumerator('navigator:browser')].slice(1))other.close();w.focus();return true;")
                handles=browser.call('WebDriver:GetWindowHandles')
                browser.call('WebDriver:SwitchToWindow',{'handle':handles[0]})
                time.sleep(.5)
                def header():return js("return {width:w.innerWidth,height:w.innerHeight,dpr:w.devicePixelRatio,content:w.gBrowser.selectedBrowser.getBoundingClientRect().toJSON(),items:[...doc.querySelectorAll('.titlebar-buttonbox, #nav-bar-customization-target > *, #zen-sidebar-top-buttons-customization-target > *, #zen-sidebar-top-buttons > toolbarbutton, #PanelUI-button, #unified-extensions-button, #nav-bar-overflow-button')].filter(e=>!['toolbarspring','toolbarseparator','toolbarspacer'].includes(e.localName)&&e.getBoundingClientRect().width>1&&e.getBoundingClientRect().height>1&&w.getComputedStyle(e).visibility==='visible').map(e=>({id:e.id,tag:e.localName,cls:typeof e.className==='string'?e.className:'',rect:e.getBoundingClientRect().toJSON(),translate:e.style.translate})),buttons:[...doc.querySelectorAll('.titlebar-button')].filter(e=>e.getBoundingClientRect().height>1&&e.getBoundingClientRect().width>1).map(e=>({cls:e.className,rect:e.getBoundingClientRect().toJSON()}))};")
                def adapted():return any(e['translate'] for e in header()['items'])
                if compact:
                    pointer=Pointer(Path(env['XDG_RUNTIME_DIR'],env['WAYLAND_DISPLAY']),version=4)
                    zen=lambda:next(w for w in windows() if w['name']=='app.zen_browser.zen')
                    ident=zen()['id']
                    zen=lambda:next(w for w in windows() if w['id']==ident)
                    def control(script):return kwin('const w=workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(ident)+');'+script+';reply(true)')
                    def notch():return next(w['frame'] for w in windows() if w['dock'] and not w['hidden'])
                    def place(x=0,y=0):
                        control('w.setMaximize(false,false)')
                        until(lambda:zen()['mode']==0,'Compact browser did not unmaximize');time.sleep(.3)
                        rect=dict(x=x,y=y,width=1013,height=1263 if y==0 else 900)
                        control('w.frameGeometry='+json.dumps(rect))
                        until(lambda:all(abs(zen()['frame'][k]-v)<1 for k,v in rect.items()),'Compact browser geometry did not settle')
                    def buttons():
                        # Independent of the integration's candidate selectors:
                        # require the actual command targets to receive pointer hits.
                        return js("return [...doc.querySelectorAll('.titlebar-button')].filter(e=>e.getBoundingClientRect().width>1).map(e=>{const r=e.getBoundingClientRect(),hit=doc.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return {cls:e.className,rect:r.toJSON(),hit:!!hit&&(hit===e||e.contains(hit))};});")
                    def reachable():
                        h=header();frame=zen()['client'];n=notch();ratio=frame['width']/h['width'];items=buttons()
                        if len(items)!=3 or not all(b['hit'] for b in items):return False
                        for item in items:
                            r=item['rect'];x=frame['x']+r['x']*ratio;y=frame['y']+r['y']*ratio
                            if x<n['x']+n['width'] and x+r['width']*ratio>n['x'] and y<n['y']+n['height'] and y+r['height']*ratio>n['y']:return False
                        return True
                    def reveal(x=500,y=2):
                        frame=zen()['client'];pointer.point(frame['x']+x,frame['y']+y)
                        until(reachable,'Compact-mode window controls remain covered or cannot receive pointer input')
                        time.sleep(.3)
                    def hide():
                        frame=zen()['client'];pointer.point(frame['x']+500,frame['y']+400)
                        until(lambda:js("return w.getComputedStyle(doc.getElementById('zen-appcontent-navbar-wrapper')).opacity==='0';"),'Compact toolbar did not hide')
                        until(lambda:not adapted(),'Hidden toolbar retained notch layout styles')
                    def click(suffix):
                        reveal();h=header();frame=zen()['client'];ratio=frame['width']/h['width']
                        r=next(b['rect'] for b in buttons() if 'titlebar-'+suffix in b['cls'])
                        pointer.point(frame['x']+(r['x']+r['width']/2)*ratio,frame['y']+(r['y']+r['height']/2)*ratio)
                        time.sleep(.1)
                        if suffix!='min':
                            pointer.click()
                            return
                        pointer.button(True)
                        try:
                            time.sleep(.12)
                            before=js("doc.documentElement.style.setProperty('--monet-test-press','1');return w.__monetLayoutPasses;")
                            time.sleep(.3)
                            assert js('return w.__monetLayoutPasses;')==before,'Notch layout moved during a press'
                        finally:
                            pointer.button(False)
                        checks.append('toolbar layout waits for a real pointer release')
                    def settled():
                        time.sleep(.5);before=js('return w.__monetLayoutPasses;');time.sleep(1)
                        after=js('return w.__monetLayoutPasses;');assert after-before<=2,dict(before=before,after=after)
                    def evidence(name):
                        (output/(name+'.json')).write_text(json.dumps(dict(window=zen(),header=header(),buttons=buttons(),notch=notch()),indent=2))
                        shot(name)
                    def same_rect(a,b):return all(abs(a[k]-b[k])<1 for k in ('x','y','width','height'))
                    place();hide()
                    original=header()['content'];assert original['y']<1 and original['x']<1,original
                    assert same_rect(zen()['area'],zen()['screen']) and zen()['frame']['y']==0,zen()
                    if hover_lifecycle:
                        js("w.OpenBrowserWindow();return true;")
                        until(lambda:len([v for v in windows() if v['name']=='app.zen_browser.zen'])==2,'Second browser did not open')
                        second=next(v for v in windows() if v['name']=='app.zen_browser.zen' and v['id']!=ident)
                        kwin('const other=workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(second['id'])+');other.setMaximize(false,false);other.frameGeometry={x:1100,y:150,width:850,height:800};reply(true)')
                        for cycle in range(5):
                            hide()
                            kwin('workspace.activeWindow=workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(second['id'])+');reply(true)')
                            time.sleep(.2)
                            reveal();settled();assert reachable(),'Inactive browser did not reveal its controls'
                            control('workspace.activeWindow=w')
                            time.sleep(.2);assert reachable(),'Activating browser hid the controls'
                            hide();control('w.minimized=true')
                            until(lambda:zen()['minimized'],'Browser did not minimize')
                            control('w.minimized=false;workspace.activeWindow=w')
                            until(lambda:not zen()['minimized'],'Browser did not restore')
                            reveal();settled();assert reachable(),'Restored browser did not reveal its controls'
                            assert header()['content']==original,'Focus or restore moved page content'
                        checks.append('five focus and minimize/restore cycles retain usable hover controls and full-height pages')
                        kwin('workspace.stackingOrder.find(w=>String(w.internalId)==='+json.dumps(second['id'])+').closeWindow();reply(true)')
                        until(lambda:len([v for v in windows() if v['name']=='app.zen_browser.zen'])==1,'Second browser did not close')
                        # Respect the browser mode and explicit user preference.
                        for setting in ['fullscreen','customizing','experimental']:
                            if setting=='fullscreen':control('w.fullScreen=true')
                            elif setting=='customizing':js("doc.documentElement.setAttribute('customizing','true');return true;")
                            else:js("Services.prefs.setBoolPref('zen.view.experimental-no-window-controls',true);return true;")
                            until(lambda:js("return w.getComputedStyle(doc.getElementById('zen-appcontent-navbar-wrapper'),'::before').content==='none';"),'Hover area remained enabled for '+setting)
                            if setting=='fullscreen':control('w.fullScreen=false')
                            elif setting=='customizing':js("doc.documentElement.removeAttribute('customizing');return true;")
                            else:js("Services.prefs.clearUserPref('zen.view.experimental-no-window-controls');return true;")
                            time.sleep(.5);hide();reveal();assert reachable(),setting+' did not restore hover behavior'
                        checks.append('fullscreen customization and explicit no-controls preference disable the hover target and restore cleanly')
                        assert js("return [...doc.querySelectorAll('.titlebar-button')].filter(e=>e.getBoundingClientRect().height>1).every(e=>{const r=e.getBoundingClientRect(),hit=doc.elementFromPoint(r.x+r.width/2,r.y+1);return hit===e||e.contains(hit);});"),'Hover area blocks the top of the native buttons'
                        checks.append('native window buttons remain clickable along their top edge')
                        evidence('lifecycle-final');settled()
                        (output/'result.json').write_text(json.dumps(dict(ok=True,scale=scale,checks=checks),indent=2))
                        print(json.dumps(dict(ok=True,scale=scale,checks=checks)),flush=True)
                        browser.close();pointer.sock.close()
                        return
                    for x,y in [(200,0),(500,2),(650,4)]:
                        hide();reveal(x,y);settled()
                        assert reachable() and header()['content']==original,'Hover target shifted page or lost controls'
                    checks.append('top-edge hover works at multiple positions without exact-pixel aiming or flicker')
                    hide();frame=zen()['client'];pointer.point(frame['x']+500,frame['y']+10);time.sleep(.5)
                    assert js("return w.getComputedStyle(doc.getElementById('zen-appcontent-navbar-wrapper')).opacity==='0';"),'Hover target covers page below the edge'
                    checks.append('page below the narrow hover edge does not open the toolbar')
                    for cycle in range(3):
                        reveal();assert header()['content']==original,'Hover reveal moved page content'
                        assert reachable();settled()
                        if cycle==0:evidence('compact-left-revealed')
                        hide();assert header()['content']==original,'Hidden header reserved a strip'
                    settled()
                    checks.append('three compact hover cycles keep all native controls reachable and page full height')
                    checks.append('revealed and hidden compact layout settles without polling')
                    reveal();before=notch()['width']
                    bus('call','org.mpris.MediaPlayer2.Music','/org/mpris/MediaPlayer2','org.monet.TestPlayer','SetTitle','s','Short')
                    until(lambda:notch()['width']<before-5,'Shorter media title did not change notch width')
                    until(reachable,'Compact controls did not follow smaller notch')
                    bus('call','org.mpris.MediaPlayer2.Music','/org/mpris/MediaPlayer2','org.monet.TestPlayer','SetTitle','s','A much longer title changes the notch while the controls are showing')
                    until(lambda:notch()['width']>before,'Longer media title did not expand notch')
                    until(reachable,'Compact controls did not follow wider notch');evidence('compact-expanded-notch')
                    checks.append('visible compact controls follow shrinking and growing media notch')
                    click('min');until(lambda:zen()['minimized'],'Real compact minimize click missed')
                    control('w.minimized=false;workspace.activeWindow=w')
                    until(lambda:not zen()['minimized'],'Compact browser did not restore')
                    click('max');until(lambda:zen()['mode']==3,'Real compact maximize click missed')
                    assert same_rect(zen()['frame'],zen()['screen']) and same_rect(zen()['area'],zen()['screen']),zen()
                    click('restore');until(lambda:zen()['mode']==0,'Real compact restore click missed')
                    checks.append('real pointer minimizes maximizes and restores compact Zen without a screen gap')
                    place(x=screen_width-1013);hide();reveal();evidence('compact-right-revealed')
                    checks.append('compact controls remain reachable on the right half of the screen')
                    place(y=150);hide();reveal();assert not adapted(),'Moving away retained compact header adjustments'
                    checks.append('moving compact browser away restores native layout')
                    place();hide()
                    # Revealing the translated sidebar changes no box size. Its
                    # completed CSS transition must still trigger a fresh layout.
                    js("Services.prefs.setBoolPref('zen.tabs.vertical.right-side',true);return true;")
                    pointer.point(zen()['client']['width']-1,200);time.sleep(1)
                    until(lambda:js("return doc.getElementById('navigator-toolbox').hasAttribute('zen-has-hover');"),'Right compact sidebar did not reveal')
                    settled();evidence('compact-right-sidebar')
                    # Check all visible chrome command targets against native
                    # hit testing, including controls outside the sidebar's box.
                    assert js("return [...doc.querySelectorAll('#zen-sidebar-top-buttons toolbarbutton')].filter(e=>{const r=e.getBoundingClientRect();return r.width>1&&r.height>1&&w.getComputedStyle(e).visibility==='visible';}).every(e=>{const r=e.getBoundingClientRect(),hit=doc.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return hit===e||e.contains(hit);});"),'Sidebar chrome cannot receive clicks'
                    checks.append('right compact sidebar finishes revealing with usable native controls')
                    js("Services.prefs.setBoolPref('zen.tabs.vertical.right-side',false);return true;")
                    hide();reveal();evidence('compact-final')
                    click('close');until(lambda:not any(w['name']=='app.zen_browser.zen' for w in windows()),'Real compact close click missed')
                    checks.append('real pointer closes compact Zen using its relocated native control')
                    (output/'result.json').write_text(json.dumps(dict(ok=True,scale=scale,compact=True,checks=checks),indent=2))
                    print(json.dumps(dict(ok=True,scale=scale,compact=True,checks=checks)))
                    browser.close();pointer.sock.close()
                    return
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
                def input_clear():
                    r=js('return w.gURLBar.inputField.getBoundingClientRect().toJSON();')
                    return not (r['y']<notch['height'] and r['x']<notch['x']+notch['width'] and r['right']>notch['x'])
                until(input_clear,'Focused address input did not finish opening clear of the notch',3)
                # The expanded popup may be in Firefox's top layer. Click and
                # type into the actual input, not just its former container.
                r=js('return w.gURLBar.inputField.getBoundingClientRect().toJSON();')
                current=zen()['client'];ratio=current['width']/header()['width']
                pointer.point(current['x']+(r['x']+r['width']/2)*ratio,current['y']+(r['y']+r['height']/2)*ratio);pointer.click()
                pointer.key(29,True);pointer.key(30,True);pointer.key(30,False);pointer.key(29,False)
                pointer.key(30,True);pointer.key(30,False)
                until(lambda:js("return w.gURLBar.value==='a';"),'Expanded address input did not accept real keyboard input')
                until(input_clear,'Typing moved the address input behind the notch',3)
                shot('focused-address')
                time.sleep(.5);before=js('return w.__monetLayoutPasses;');time.sleep(1)
                assert js('return w.__monetLayoutPasses;')-before<=2,'Expanded address popup kept relaying out'
                checks.append('real pointer and keyboard operate the relocated expanded address field')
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
                    if not (output/'result.json').exists():
                        try:
                            (output/'last-urlbar.json').write_text(json.dumps(js("return ['urlbar-container','urlbar','urlbar-input'].map(id=>{const e=doc.getElementById(id),s=w.getComputedStyle(e);return {id,attributes:[...e.attributes].map(a=>[a.name,a.value]),rect:e.getBoundingClientRect().toJSON(),position:s.position,width:s.width,translate:s.translate};});"),indent=2))
                            shot('failure')
                        except Exception:pass
                for process in reversed(processes):stop(process)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('output',type=Path);parser.add_argument('--scale',type=float,default=1)
    parser.add_argument('--compact',action='store_true')
    parser.add_argument('--hover-lifecycle',action='store_true',help='Check focus, restore and excluded modes; requires --compact')
    args=parser.parse_args()
    if args.hover_lifecycle and not args.compact:parser.error('--hover-lifecycle requires --compact')
    run(args.output.resolve(),args.scale,args.compact,args.hover_lifecycle)
