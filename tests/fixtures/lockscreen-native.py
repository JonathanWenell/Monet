"""Load the complete Monet screen in KDE's actual greeter, on a private bus."""
import json
import ctypes
import ctypes.util
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import select
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.test import stop


def send_input(env, name=None, point=None, click=False):
    x11 = ctypes.CDLL(ctypes.util.find_library('X11'))
    xtst = ctypes.CDLL(ctypes.util.find_library('Xtst'))
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]; x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XStringToKeysym.argtypes = [ctypes.c_char_p]; x11.XStringToKeysym.restype = ctypes.c_ulong
    x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]; x11.XKeysymToKeycode.restype = ctypes.c_uint
    x11.XFlush.argtypes = [ctypes.c_void_p]; x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    xtst.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    xtst.XTestFakeMotionEvent.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
    xtst.XTestFakeButtonEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    display = x11.XOpenDisplay(env['DISPLAY'].encode()); assert display
    try:
        if point is not None:
            assert xtst.XTestFakeMotionEvent(display, -1, round(point[0]), round(point[1]), 0)
            if click:
                assert xtst.XTestFakeButtonEvent(display, 1, 1, 0)
                assert xtst.XTestFakeButtonEvent(display, 1, 0, 0)
        else:
            code = x11.XKeysymToKeycode(display, x11.XStringToKeysym(name.encode())); assert code
            assert xtst.XTestFakeKeyEvent(display, code, 1, 0)
            assert xtst.XTestFakeKeyEvent(display, code, 0, 0)
        x11.XFlush(display)
    finally:
        x11.XCloseDisplay(display)


@contextmanager
def private_display(env, folder):
    read_fd, write_fd = os.pipe()
    with (folder / 'xvfb.log').open('w') as log:
        server = subprocess.Popen(['Xvfb', '-displayfd', str(write_fd), '-screen', '0',
                                   '1920x1080x24', '-nolisten', 'tcp'], env=env,
                                  pass_fds=(write_fd,), stdout=log, stderr=log, start_new_session=True)
        os.close(write_fd)
        try:
            assert select.select([read_fd], [], [], 5)[0], 'Private X server did not start'
            number = os.read(read_fd, 32).decode().strip(); assert number.isdecimal(), number
            yield dict(env, DISPLAY=':' + number, QT_QPA_PLATFORM='xcb')
        finally:
            os.close(read_fd)
            stop(server)


# This instrumentation runs only inside the private greeter. Drive a new
# resume after Escape has actually restored the clock and cleared the field.
CYCLES = '''
    property int idleTicks: 0
    property int cycle: 0
    property string phase: "size"
    Timer {
        interval: 100; running: true; repeat: true
        onTriggered: {
            if (!monetLock.Window.window) return;
            if (phase === "size") {
                monetLock.Window.window.width = WIDTH;
                monetLock.Window.window.height = HEIGHT;
                phase = "idle";
            }
            if (phase === "clear" && !lockScreenRoot.uiVisible && passwordBox.length === 0) {
                phase = "idle";
                idleTicks = 0;
                console.log("MONET_CYCLE_CLEAR", cycle);
            }
            if (phase !== "idle" || lockScreenRoot.uiVisible || ++idleTicks < 12) return;
            cycle++;
            phase = "focus";
            sessionManagement.aboutToSuspend();
            console.log("MONET_CYCLE_BEGIN", cycle);
            sessionManagement.resumingFromSuspend();
        }
    }
    Connections {
        target: monetLock.Window.window
        function onFrameSwapped() {
            if (mainStack.opacity < 1 || !passwordBox.activeFocus
                    || passwordBox.showPassword || !passwordBox.enabled) return;
            if (phase === "focus" && passwordBox.length === 0) {
                phase = "input";
                console.log("MONET_CYCLE_FOCUS", cycle);
            } else if (phase === "input" && passwordBox.length === 1) {
                phase = "clear";
                console.log("MONET_CYCLE_INPUT", cycle);
            }
        }
    }
'''


def check_cycles(env, process, path):
    def observe(label, cycle):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            log = path.read_text()
            if f'MONET_CYCLE_{label} {cycle}' in log:
                return time.monotonic()
            assert process.poll() is None, log
            time.sleep(.002)
        raise AssertionError((label, cycle, log))

    for cycle in range(1, 7):
        start = observe('BEGIN', cycle)
        focus = observe('FOCUS', cycle)
        send_input(env, 'x')
        masked = observe('INPUT', cycle)
        send_input(env, 'Escape')
        observe('CLEAR', cycle)
        print(json.dumps(dict(cycle=cycle, focus_ms=round((focus-start)*1000),
                              mask_ms=round((masked-start)*1000))), flush=True)


assert os.environ['HOME'].startswith('/tmp/monet-tests-')
width, height = map(int, sys.argv[1:3])
consent = sys.argv[3] == 'consent'
retry = sys.argv[3] == 'retry'
early_activity = sys.argv[3] == 'resume-early'
resume = sys.argv[3] == 'resume' or early_activity
typing = sys.argv[3] == 'typing'
cycles = sys.argv[3] == 'cycles'
prompt = sys.argv[3] != 'clock'
cleaning = sys.argv[3].removeprefix('clean-') if sys.argv[3].startswith('clean-') else ''
with tempfile.TemporaryDirectory(prefix='monet-lockscreen-') as temporary:
    folder = Path(temporary)
    shell_id = 'org.monet.lockscreen-test'
    shell = folder / 'data/plasma/shells' / shell_id
    shutil.copytree('/usr/share/plasma/shells/org.kde.plasma.desktop', shell)
    metadata = json.loads((shell / 'metadata.json').read_text())
    metadata['KPlugin']['Id'] = shell_id
    (shell / 'metadata.json').write_text(json.dumps(metadata))
    shutil.copytree(ROOT / 'linux/share/fonts/monet', folder / 'data/fonts/monet')
    ui = shell / 'contents/lockscreen'
    for name in ('LockScreen.qml', 'MonetLockScreen.qml', 'CleaningScreen.qml'):
        shutil.copy2(ROOT / 'linux/share/monet/lockscreen' / name, ui / name)
    shutil.copy2(ROOT / 'linux/share/monet/widgets/ClockFormat.qml', ui / 'ClockFormat.qml')
    main = ui / 'MonetLockScreen.qml'
    source = main.read_text()
    instrumentation = '''
    property int fixtureStage: 0
    property bool fixtureRejected: false
    property bool fixtureWakeReady: false
    Timer {
        interval: 250; running: true; repeat: true
        onTriggered: {
            if (!monetLock.Window.window) return;
            if (fixtureStage === 0) {
                monetLock.Window.window.width = WIDTH;
                monetLock.Window.window.height = HEIGHT;
            }
            // Let native output/activation events settle before opening the prompt.
            if (fixtureStage === 3 && CONSENT) block.open = true;
            if (fixtureStage === 3 && RESUME) {
                // Exercise the real session signal connections without sleeping the host.
                passwordBox.text = "x";
                passwordBox.showPassword = true;
                sessionManagement.aboutToSuspend();
                // Pointer activity can begin opening the sheet before the
                // compositor delivers the resume notification.
                lockScreenRoot.uiVisible = EARLY_ACTIVITY;
                sessionManagement.resumingFromSuspend();
                fixtureWakeReady = mainStack.opacity === 1 && passwordBox.activeFocus
                    && passwordBox.enabled && !passwordBox.showPassword
                    && !monetLock.effects && !monetLock.blurred;
            } else if (fixtureStage === 3 && PROMPT) {
                console.log("MONET_LOCK_REQUEST_KEY");
            }
            if (fixtureStage > 6) {
                if (RETRY && !fixtureRejected) {
                    fixtureRejected = true;
                    // Submitting a real password moves focus off the field.
                    sunButton.forceActiveFocus();
                    authenticator.failed(0, null);
                }
                console.log("MONET_LOCK_STATE", JSON.stringify({prompt:lockScreenRoot.uiVisible,
                    passwordFocus:passwordBox.activeFocus, passwordCursor:passwordBox.cursorVisible,
                    passwordLength:passwordBox.length, passwordEnabled:passwordBox.enabled,
                    wakePresentation:lockScreenRoot.wakePresentation,
                    extendedFade:fadeoutTimer.interval > 10000,
                    retryDelay:graceLockTimer.running}));
                return;
            }
            if (fixtureStage++ !== 5) return;
            const passwordPoint = passwordBox.mapToGlobal(passwordBox.width/2, passwordBox.height/2);
            const state = {width:monetLock.width, height:monetLock.height,
                prompt:lockScreenRoot.uiVisible, clockWidth:timeReadout.width,
                clockContentWidth:timeReadout.contentWidth, clockY:placard.y,
                readoutY:timeReadout.y, readoutHeight:timeReadout.height,
                readoutContentHeight:timeReadout.contentHeight,
                clockBottom:placard.y+placard.height,
                sheetY:rise.y, sheetHeight:sheet.height,
                passwordFocus:passwordBox.activeFocus, passwordCursor:passwordBox.cursorVisible,
                consentFocus:openButton.activeFocus,
                cleared:passwordBox.length === 0 && !passwordBox.showPassword,
                typed:passwordBox.length, masked:!passwordBox.showPassword, wakeReady:fixtureWakeReady,
                fadeMs:fadeoutTimer.interval,
                passwordX:passwordPoint.x, passwordY:passwordPoint.y, scale:monetLock.Screen.devicePixelRatio};
            monetLock.grabToImage(result => {
                state.saved = result.saveToFile(SNAPSHOT);
                console.log("MONET_LOCK_READY", JSON.stringify(state));
            });
        }
    }
'''.replace('WIDTH', str(width)).replace('HEIGHT', str(height)).replace('PROMPT', str(prompt).lower()).replace('CONSENT', str(consent).lower()).replace('RETRY', str(retry).lower()).replace('RESUME', str(resume).lower()).replace('SNAPSHOT', json.dumps(str(folder / 'screen.png')))
    instrumentation = instrumentation.replace('EARLY_ACTIVITY', str(early_activity).lower())
    if cycles:
        instrumentation = CYCLES.replace('WIDTH', str(width)).replace('HEIGHT', str(height))
    main.write_text(source[:source.rfind('}')] + instrumentation + '}\n')
    if cleaning:
        from PySide6.QtCore import QSettings
        settings = QSettings(str(Path(os.environ['XDG_RUNTIME_DIR']) / 'monet-cleaning.ini'), QSettings.IniFormat)
        window_ms = {'expiry': 4000, 'expired': -1000, 'invalid': 3600000}.get(cleaning, 30000)
        settings.setValue('Cleaning/deadline', time.time_ns() // 1_000_000 + window_ms)
        settings.sync()
        overlay = ui / 'CleaningScreen.qml'
        raw = overlay.read_text()
        overlay.write_text(raw[:raw.rfind('}')] + """
    Timer {
        running: true; interval: 100; repeat: true
        onTriggered: {
            const p = finish.mapToGlobal(finish.width/2, finish.height/2)
            console.log("CLEAN_STATE", JSON.stringify({esc:cleaning.presses, seconds:cleaning.seconds,
                        x:p.x * cleaning.Screen.devicePixelRatio,y:p.y * cleaning.Screen.devicePixelRatio}))
        }
    }
}""")
        if cleaning == "missing":
            overlay.unlink()
    env = dict(os.environ, XDG_DATA_HOME=str(folder / 'data'), QT_FORCE_STDERR_LOGGING='1',
               QT_LOGGING_RULES='kscreenlocker_greet.debug=true;qml.debug=true')
    subprocess.run(['fc-cache', '-f', str(folder / 'data/fonts')], env=env, check=True,
                   stdout=subprocess.DEVNULL)
    assert 'Fraunces' in subprocess.check_output(['fc-match', '-f', '%{family}', 'Fraunces 72pt SuperSoft'], env=env, text=True)
    with private_display(env, folder) as env, (folder / 'greeter.log').open('w') as log:
        process = subprocess.Popen(['/usr/libexec/kscreenlocker_greet', '--testing', '--immediateLock', '--shell', shell_id],
                                   env=env, stdout=log, stderr=log, start_new_session=True)
        try:
            if cycles:
                check_cycles(env, process, folder / 'greeter.log')
                sys.exit(0)
            if cleaning and cleaning != "missing" and 0 < window_ms <= 120000:
                def cleaning_state(esc=0):
                    end = time.monotonic() + 5
                    while time.monotonic() < end:
                        logtext = (folder / 'greeter.log').read_text()
                        states = [json.loads(l.split('CLEAN_STATE ')[1]) for l in logtext.splitlines() if 'CLEAN_STATE {' in l]
                        assert process.poll() is None and 'MONET_LOCK_REQUEST_KEY' not in logtext, logtext
                        if states and states[-1]['esc'] == esc: return states[-1]
                        time.sleep(.025)
                    raise AssertionError(logtext)
                visible = cleaning_state()
                send_input(env, 'x')
                send_input(env, 'Return')
                send_input(env, point=(12, 12), click=True)
                if cleaning == 'enter':
                    send_input(env, 'x'); cleaning_state()
                    for n in (1, 2):
                        send_input(env, 'Return'); cleaning_state(n)
                    send_input(env, 'x'); cleaning_state()
                    for n in range(1, 5):
                        send_input(env, 'Return'); cleaning_state(n)
                    send_input(env, 'Return')
                elif cleaning == 'button':
                    send_input(env, point=(visible['x'], visible['y']), click=True)
                elif cleaning == 'peer':
                    settings.setValue('Cleaning/deadline', 0)
                    settings.sync()
            deadline = time.monotonic() + 15
            state = None
            key_sent = False
            while time.monotonic() < deadline:
                text = (folder / 'greeter.log').read_text()
                if prompt and not key_sent and 'MONET_LOCK_REQUEST_KEY' in text:
                    send_input(env, 'x' if typing else 'Return'); key_sent = True
                lines = [line.split('MONET_LOCK_READY ', 1)[1] for line in text.splitlines() if 'MONET_LOCK_READY ' in line]
                if lines:
                    state = json.loads(lines[-1]); break
                assert process.poll() is None, text
                time.sleep(.05)
            if cleaning:
                settings.sync()
                if cleaning in ('invalid', 'expired', 'missing'):
                    assert 'CLEAN_STATE {' not in text, text
                    if cleaning == 'missing':
                        assert int(settings.value('Cleaning/deadline', 0)) == 0
                else:
                    assert int(settings.value('Cleaning/deadline', 0)) == 0
                    assert 'CLEAN_STATE {' in text
            assert state is not None, (folder / 'greeter.log').read_text()
            assert state['saved'] and state['width'] == width and state['height'] == height, state
            assert state['prompt'] == prompt, state
            if not prompt:
                assert state['clockY'] >= 0 and state['clockBottom'] <= height, state
                assert state['clockContentWidth'] <= state['clockWidth'] + 1, state
                assert not state['passwordFocus'] and not state['passwordCursor'], state
            else:
                assert state['sheetY'] >= 0 and state['sheetY'] + state['sheetHeight'] <= height, state
                if resume:
                    assert not key_sent and state['cleared'] and state['fadeMs'] == 25000, state
                    assert state['wakeReady'], state
                else:
                    assert key_sent, state
                if consent or os.environ.get('MONET_LOCK_TEST_PASSWORDLESS') == '1':
                    assert state['consentFocus'] and not state['passwordFocus'] and not state['passwordCursor'], state
                else:
                    assert state['passwordFocus'] and state['passwordCursor'], state
                    if typing:
                        assert state['typed'] == 1 and state['masked'], state
                    if retry:
                        deadline = time.monotonic() + 6
                        saw_delay = False
                        while time.monotonic() < deadline:
                            text = (folder / 'greeter.log').read_text()
                            states = [json.loads(line.split('MONET_LOCK_STATE ', 1)[1]) for line in text.splitlines() if 'MONET_LOCK_STATE ' in line]
                            saw_delay = saw_delay or any(row['retryDelay'] for row in states)
                            if (saw_delay and states and not states[-1]['retryDelay']
                                    and states[-1]['passwordEnabled'] and states[-1]['passwordFocus']):
                                break
                            time.sleep(.05)
                        else:
                            raise AssertionError(('Password input did not recover after a failed attempt', text))
                    if typing or resume:
                        # Keep the pointer away from the prompt. Two deliberate
                        # identical keys must both arrive, followed by one edit.
                        for key in ('x', 'x', 'BackSpace', 'y'):
                            send_input(env, key)
                        length = 3 if typing else 2
                    else:
                        send_input(env, point=(state['passwordX']*state['scale'], state['passwordY']*state['scale']))
                        send_input(env, 'x')
                        length = 1
                    deadline = time.monotonic() + 3
                    while time.monotonic() < deadline:
                        text = (folder / 'greeter.log').read_text()
                        states = [json.loads(line.split('MONET_LOCK_STATE ', 1)[1]) for line in text.splitlines() if 'MONET_LOCK_STATE ' in line]
                        if states and states[-1]['prompt'] and states[-1]['passwordLength'] == length:
                            assert not states[-1]['extendedFade'], states[-1]
                            assert states[-1]['wakePresentation'] == resume, states[-1]
                            break
                        time.sleep(.04)
                    else: raise AssertionError(('Pointer movement interrupted password typing', text))
                send_input(env, 'Escape')
                # The passwordless test greeter can dismiss the prompt while
                # the injected failure's three-second retry timer still runs.
                deadline = time.monotonic() + (5 if retry else 3)
                while time.monotonic() < deadline:
                    text = (folder / 'greeter.log').read_text()
                    states = [json.loads(line.split('MONET_LOCK_STATE ', 1)[1]) for line in text.splitlines() if 'MONET_LOCK_STATE ' in line]
                    if states and not any(states[-1].values()): break
                    time.sleep(.04)
                else: raise AssertionError(('Escape did not restore the idle clock', text))
            errors = ('is not a type', 'ReferenceError:', 'TypeError:', 'Unable to assign', 'Cannot assign to non-existent property')
            assert not any(error in text for error in errors), text
            if os.environ.get('MONET_LOCK_CAPTURE'):
                capture = Path(os.environ['MONET_LOCK_CAPTURE']); capture.mkdir(parents=True, exist_ok=True)
                stem = f'{width}x{height}-' + sys.argv[3]
                shutil.copy2(folder / 'screen.png', capture / (stem + '.png'))
                shutil.copy2(folder / 'greeter.log', capture / (stem + '.log'))
            print(json.dumps(state))
        finally:
            stop(process)
            if cleaning:
                settings.remove("Cleaning/deadline")
                settings.sync()
