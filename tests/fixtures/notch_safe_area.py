"""Real Plasma notch and real app controls, using the compact panel session."""
import json
import math
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))


def client(clicks):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication,QWidget,QPushButton
    app=QApplication([])
    app.setDesktopFileName('org.monet.NotchSafeAreaFixture')
    class Client(QWidget):
        def mousePressEvent(self,event):
            if event.button()==Qt.MouseButton.LeftButton:
                self.windowHandle().startSystemMove()
    window=Client()
    window.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    window.setWindowTitle('Notch safe area fixture')
    window.setMinimumSize(160,120)
    window.resize(320,300)
    for i, name in enumerate(('minimize','close','field')):
        button=QPushButton(name,window)
        button.setGeometry(i*100,0,100,28)
        def clicked(checked=False,name=name):
            with clicks.open('a') as log: log.write(name+'\n')
        button.clicked.connect(clicked)
    window.show()
    return app.exec()


def exercise(output,env,launch,until,pointer,notch_state,logpath,x11=False):
    from tests.test_resume import r
    from PySide6.QtCore import QCoreApplication
    os.environ.update(env)
    app=QCoreApplication.instance() or QCoreApplication([])
    query=r.kwin_script
    reports={}
    def windows():
        return query('reply(workspace.stackingOrder.filter(w=>!w.deleted).map(w=>({id:String(w.internalId),'
            'title:w.captionNormal,cls:String(w.resourceClass),dock:w.dock,hidden:w.hidden,'
            'rect:rect(w.frameGeometry),client:rect(w.clientGeometry),mode:Number(w.maximizeMode),'
            'full:w.fullScreen,tiled:!!w.tile,screen:w.output?rect(w.output.geometry):null})))')
    def window():
        return next((w for w in windows() if w['title']=='Notch safe area fixture'),{})
    def action(body):
        assert query('const w=windows().find(w=>w.captionNormal==="Notch safe area fixture");'
            'if(w){'+body+'}reply(!!w);')
    def expect(rect,why):
        def matches():
            actual=window().get('rect',{})
            return all(key in actual and abs(actual[key]-value)<.5 for key,value in rect.items())
        try: until(matches,why,5)
        except AssertionError: raise AssertionError(dict(check=why,expected=rect,actual=window())) from None
        reports[why]=window()
        (output/'checks.json').write_text(json.dumps(reports,indent=2)+'\n')
    def move(x,y,width,height):
        action('w.frameGeometry='+json.dumps(dict(x=x,y=y,width=width,height=height))+';')
    def equal_rect(x,y,width,height): return dict(x=x,y=y,width=width,height=height)
    until(lambda:any(w['dock'] for w in windows()),'Notch host did not open')
    dock=next(w for w in windows() if w['dock'])
    (output/'windows-start.json').write_text(json.dumps(windows(),indent=2)+'\n')
    area=dock['screen'];d=dock['rect']
    top=d['y']+d['height']
    bottom=area['y']+area['height']
    clicks=output/'client-clicks.txt'
    if x11: env['QT_QPA_PLATFORM']='xcb'
    process=launch([sys.executable,__file__,'--client',str(clicks)])
    env['QT_QPA_PLATFORM']='wayland'
    until(lambda:process.poll() is None and window(),'App did not open')
    time.sleep(.4) # Initial app placement settles before deliberate moves.
    center=round(d['x']+d['width']/2-150)
    move(center,area['y'],320,300)
    expect(equal_rect(center,top,320,300),'floating under notch')
    for i,name in enumerate(('minimize','close','field')):
        pointer.point(center+i*100+50,top+14);pointer.click()
        until(lambda:clicks.exists() and name in clicks.read_text().splitlines(),'Covered app '+name+' did not receive click')
    # A full-height window beside the notch keeps all of the side space.
    side_width=int(d['x']-area['x'])-12
    assert side_width>=160,d
    move(area['x'],area['y'],side_width,area['height'])
    expect(equal_rect(area['x'],area['y'],side_width,area['height']),'left side stays full height')
    right=math.ceil(d['x']+d['width'])+12
    right_width=area['x']+area['width']-right
    move(right,area['y'],right_width,area['height'])
    expect(equal_rect(right,area['y'],right_width,area['height']),'right side stays full height')
    # Maximize and restore retain KWin's mode and the user's floating bounds.
    normal=equal_rect(center,area['y']+160,400,300)
    move(normal['x'],normal['y'],normal['width'],normal['height'])
    expect(normal,'normal restore geometry')
    action('w.setMaximize(true,true);')
    expect(equal_rect(area['x'],top,area['width'],bottom-top),'maximized below notch')
    assert window()['mode']==3,window()
    # Expanding the popup must not become a larger exclusion zone.
    control=notch_state()['controls']['notchCompactTitle']
    pointer.point(control['x'],control['y']);pointer.click()
    until(lambda:notch_state()['opened'] and notch_state()['surface']['progress']==1,'Notch did not expand')
    time.sleep(.25)
    expect(equal_rect(area['x'],top,area['width'],bottom-top),'popup does not resize app')
    clock=notch_state()['openControls']['notchHeaderClock']
    pointer.point(clock['x'],clock['y']);pointer.click()
    until(lambda:not notch_state()['opened'],'Notch did not close')
    action('w.setMaximize(false,false);')
    expect(normal,'restore after maximize')
    # Native tiling and custom snap rectangles still fit above the bottom edge.
    query('workspace.slotWindowQuickTileLeft();reply(true);')
    expect(equal_rect(area['x'],top,area['width']/2,bottom-top),'native half tile below notch')
    assert window()['tiled'],window()
    query('workspace.slotWindowQuickTileTop();reply(true);')
    expect(equal_rect(area['x'],top,area['width']/2,area['height']/2-(top-area['y'])),'native quarter keeps lower boundary')
    action('w.tile=null;w.setMaximize(false,false);')
    move(area['x'],area['y'],area['width']/2,area['height']/2)
    expect(equal_rect(area['x'],top,area['width']/2,area['height']/2),'floating upper half below notch')
    move(center,top+160,400,300)
    until(lambda:window()['rect']['y']==top+160,'Prepare drag into snap corner')
    pointer.point(center+200,top+300);time.sleep(.1);pointer.button(True);time.sleep(.1)
    pointer.point(area['x']+1,area['y']+1);time.sleep(.4);pointer.button(False)
    expect(equal_rect(area['x'],top,area['width']/2,area['height']/2-(top-area['y'])),'Monet snap quarter keeps lower boundary')
    # A second display without a notch retains its full rectangle, even when
    # its scale differs from the display with the notch.
    screens=query('reply(workspace.screens.map(s=>rect(s.geometry)))')
    other=next(s for s in screens if s!=area)
    move(other['x'],other['y'],400,300)
    expect(equal_rect(other['x'],other['y'],400,300),'other display stays at top')
    action('w.setMaximize(true,true);')
    expect(other,'other display maximize')
    action('w.setMaximize(false,false);')
    move(center,top+100,400,300)
    action('w.fullScreen=true;')
    expect(area,'fullscreen retains whole display')
    action('w.fullScreen=false;')
    until(lambda:not window()['full'],'Leave fullscreen')
    # Removing a notch gives an untouched maximized window its height back.
    action('w.setMaximize(true,true);')
    expect(equal_rect(area['x'],top,area['width'],bottom-top),'maximized before notch removal')
    import subprocess
    subprocess.run(['busctl','--user','call','org.kde.plasmashell','/PlasmaShell','org.kde.PlasmaShell',
        'evaluateScript','s','panels().forEach(p=>{if(p.widgets().some(w=>w.type==="org.monet.notch"))p.remove()})'],env=env,check=True,capture_output=True,text=True)
    expect(area,'notch removal restores height')
    assert window()['mode']==3,window()
    # A clock panel with the same outline is not a notch. Leave its explicitly
    # chosen overlay policy alone, including after a script reload/layout edit.
    subprocess.run(['busctl','--user','call','org.kde.plasmashell','/PlasmaShell','org.kde.PlasmaShell',
        'evaluateScript','s','var p=new Panel;p.location="top";p.height=48;p.lengthMode="fit";p.alignment="center";p.floating=false;p.hiding="windowsgobelow";p.addWidget("org.kde.plasma.digitalclock");'],env=env,check=True,capture_output=True,text=True)
    until(lambda:any(w['dock'] for w in windows()),'Other panel did not open')
    time.sleep(.3)
    expect(area,'other panels retain their overlay policy')
    errors=[line for line in logpath.read_text().splitlines() if any(token in line for token in
        ('TypeError:','ReferenceError:','Binding loop','Cannot assign','is not a type','Detected function'))]
    assert not errors,errors
    (output/'safe-area.json').write_text(json.dumps(dict(ok=True,x11=x11,dock=dock,checks=reports,clicks=clicks.read_text().splitlines()),indent=2)+'\n')
    print(json.dumps(dict(ok=True,checks=list(reports),clicks=clicks.read_text().splitlines())))


if __name__=='__main__':
    sys.exit(client(Path(sys.argv[2])))
