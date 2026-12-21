"""Real pointer checks for controls on either side of the real compact notch."""
import json
import os
import subprocess
import time


def instrument(qml):
    probe = '''
    property string lastTitleParts: ""
    Timer { interval:50;repeat:true;running:true
        onTriggered: {
            const controls={}
            for(const item of [minimize,maximize,dismiss,menu]) {
                const p=item.mapToGlobal(item.width/2,item.height/2)
                controls[item.objectName]={x:p.x,y:p.y,w:item.width,h:item.height,
                    visible:item.visible,enabled:item.enabled,kind:item.kind}
            }
            // A clock change can resize the panel between cases. Sample the
            // live panel and the global button bounds in the same frame.
            const screen=bar.window?.output?.geometry
            const dock=screen && bar.panels.find(w=>Hover.topNotch(w,screen))
            const next=JSON.stringify({visible:bar.visible,open:bar.open,dock:dock?.frameGeometry,
                title:bar.window?.caption,client:bar.window?.clientGeometry,
                layout:bar.layout,controls:controls})
            if(next!==bar.lastTitleParts) {bar.lastTitleParts=next;console.warn("MONET_TITLE_PARTS "+next)}
        }
    }
'''
    qml.write_text(qml.read_text().replace('    id: bar\n', '    id: bar\n'+probe, 1))
    qml.with_suffix('.qmlc').unlink(missing_ok=True)


def exercise(output, env, logpath, state, window_state, kwin_script, until, pointer, launch_client):
    title = 'Notch overlap fixture'
    records = []

    def window():
        return next((w for w in window_state() if w['title']==title), {})

    def action(body):
        script='const w=windows().find(w=>w.caption==='+json.dumps(title)+'); if(w){'+body+'} reply(!!w);'
        assert kwin_script(script)

    def parts():
        rows=[line.split('MONET_TITLE_PARTS ',1)[1] for line in logpath.read_text().splitlines() if 'MONET_TITLE_PARTS ' in line]
        return json.loads(rows[-1]) if rows else {}

    def close(a,b):
        return all(abs(a[k]-b[k])<1.1 for k in ('x','y','width','height'))

    def reveal(detached=False):
        client=window()['client']
        pointer.point(100,700);time.sleep(.25)
        x=client['x']+8 if client['x']<dock['x'] else client['x']+client['width']-8
        pointer.point(client['x']+client['width']/2 if detached else x,
                      dock['y']+dock['height']+2 if detached else client['y']+1)
        until(lambda:parts().get('open') and parts().get('title')==title
              and close(parts()['client'],client),'Side controls did not reveal',5)
        time.sleep(.15)
        assert close(window()['client'],client),'Revealing controls moved the app'
        controls=parts()['controls']
        if not parts()['layout'].get('menu'):
            assert controls['titleMinimize']['x']<controls['titleMaximize']['x']<controls['titleClose']['x'],controls
        return parts()

    def click(name):
        control=parts()['controls'][name]
        assert control['visible'] and control['enabled'],control
        pointer.point(control['x'],control['y']);time.sleep(.15);pointer.click()

    def screenshot(name):
        if os.environ.get('MONET_TITLE_SIDES_SCREENSHOTS'):
            subprocess.run(['spectacle','--new-instance','-b','-n','-f','-o',str(output/(name+'.png'))],
                           env=env,capture_output=True,check=True,timeout=12)

    # Finish the preceding popup checks; the actual compact notch stays running.
    clock=state()['openControls']['notchHeaderClock']
    pointer.point(clock['x'],clock['y']);pointer.click()
    until(lambda:not state()['opened'],'Could not close the notch before title checks',4)
    time.sleep(.35)
    dock=next(w['rect'] for w in window_state() if w['dock'] and w['rect']['y']==0)
    right=dock['x']+dock['width']
    cases=[('left',dict(x=100,y=0,width=dock['x'],height=420)),
           ('right',dict(x=right-100,y=0,width=350,height=420)),
           ('split',dict(x=dock['x']-64,y=0,width=dock['width']+128,height=420)),
           ('menu',dict(x=dock['x']-36,y=0,width=200,height=420)),
           ('covered',dict(x=dock['x']+dock['width']/2-80,y=0,width=160,height=420))]
    for name,bounds in cases:
        if not window():
            launch_client();until(window,'Client did not remap');time.sleep(.5)
        pointer.point(100,700)
        action('w.setMaximize(false,false);w.frameGeometry='+json.dumps(bounds)+';workspace.activeWindow=w;')
        time.sleep(.35)
        before=window()
        shown=reveal(name=='covered')
        assert shown.get('dock'),shown
        dock=shown['dock']
        right=dock['x']+dock['width']
        layout=shown['layout']
        assert layout['main']['y']==round(before['client']['y']),shown
        if name=='left':assert layout['main']['x']<dock['x'],shown
        if name=='right':assert layout['main']['x']>=right-1,shown
        if name=='split':assert layout.get('sideButtons') in (1,2),shown
        if name in ('menu','covered'):assert layout.get('menu'),shown
        if name=='covered':
            assert layout.get('detached'),shown
            # Move slowly along the reachable edge, then up into the adjacent
            # menu. A single teleported event would miss a disappearing target.
            menu=shown['controls']['titleMenu']
            start=before['client']['x']+before['client']['width']/2
            for step in range(1,13):
                pointer.point(start+(menu['x']-start)*step/12,layout['bridgeY']+2);time.sleep(.04)
            pointer.point(menu['x'],menu['y']);time.sleep(.15)
            assert parts()['open'],'Adjacent menu vanished on the pointer route'
        for control in shown['controls'].values():
            if not control['visible']:continue
            assert control['w']>=24,control
            assert control['x']+control['w']/2<=dock['x']+1 or control['x']-control['w']/2>=right-1,(control,dock)
        screenshot(name)
        if name in ('menu','covered'):
            click('titleMenu')
            until(lambda:any(w['popup'] and not w['hidden'] and w['title']!='Monet title bar' for w in window_state()),'Native window menu did not open',4)
            assert close(window()['rect'],before['rect']),'Menu moved the app'
            pointer.key(1,True);pointer.key(1,False);time.sleep(.2)
            action('w.closeWindow();')
        else:
            click('titleMaximize');until(lambda:window().get('mode')==3,'Maximize click did not work',4)
            maximized=window()
            assert close(maximized['rect'],maximized['screen']) and close(maximized['area'],maximized['screen']),maximized
            reveal();click('titleMaximize');until(lambda:window().get('mode')==0,'Restore click did not work',4)
            assert close(window()['rect'],before['rect']),'Restore changed the original app bounds'
            reveal();click('titleMinimize');until(lambda:window().get('minimized'),'Minimize click did not work',4)
            action('w.minimized=false;workspace.activeWindow=w;');time.sleep(.2)
            reveal();click('titleClose')
        until(lambda:not window(),'Close did not reach the correct app',4)
        assert not (output/'behind-clicks.jsonl').exists(),'A title control click reached app content'
        records.append(dict(case=name,before=before,shown=shown,actions=['menu'] if name in ('menu','covered') else ['maximize','restore','minimize','close']))
    (output/'side-controls.json').write_text(json.dumps(dict(ok=True,dock=dock,cases=records),indent=2)+'\n')
