#!/usr/bin/env python3
"""Measure a real, password-protected Monet desktop in an isolated VM."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import tempfile
import time

from PIL import Image
from build import build, DIGEST, HERE, run
from wake_report import serial_events, summarize

bench = runpy.run_path(str(HERE.parent / 'bench-boot.py'))
MOK = '605dab50-e046-4300-abb6-3dd810dd8b23'


def qmp(command, **args):
    return bench['qmp']('qmp', command, **args)


def key_object(fd):
    return f'secret,id=sec0,file=/proc/self/fd/{fd}'


def command(code, accel, fd):
    return [
        'qemu-system-x86_64', '-S', '-name', 'MonetDesktop',
        '-smbios', 'type=1,product=MonetDesktopLab',
        '-machine', f'q35,accel={accel},smm=on', '-cpu', 'host' if accel == 'kvm' else 'max',
        '-smp', '3', '-m', '6144', '-nodefaults', '-nic', 'none', '-no-reboot',
        '-display', 'none', '-monitor', 'none', '-qmp', 'unix:qmp,server=on,wait=off',
        '-serial', 'file:serial.log',
        '-drive', f'if=pflash,format=raw,unit=0,readonly=on,file={code}',
        '-drive', 'if=pflash,format=raw,unit=1,file=private.fd',
        '-global', 'driver=cfi.pflash01,property=secure,value=on',
        '-drive', 'if=none,id=esp,format=raw,file=esp.img,readonly=on',
        '-device', 'virtio-blk-pci,drive=esp,bootindex=1',
        '-object', key_object(fd),
        '-drive', 'file=overlay.qcow2,if=none,id=disk,format=qcow2,encrypt.key-secret=sec0',
        '-device', 'virtio-blk-pci,drive=disk', '-device', 'VGA,edid=on,xres=1280,yres=800,vgamem_mb=32',
        '-device', 'virtio-rng-pci',
        '-sandbox', 'on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny',
    ]


def prepare(template, fd):
    run('virt-fw-vars', '-i', template, '-o', 'private.fd', '--add-mok', MOK, 'key.der')
    os.write(fd, secrets.token_hex(32).encode())
    run('qemu-img', 'create', '-f', 'qcow2', '-F', 'raw', '-b', 'base.raw',
        '--object', key_object(fd),
        '-o', 'encrypt.format=luks,encrypt.key-secret=sec0', 'overlay.qcow2', pass_fds=(fd,))


@contextmanager
def machine(code, template, accel):
    # Only the two QEMU processes inherit the disposable overlay key.
    with os.fdopen(os.memfd_create('monet-overlay'), 'w+b') as secret:
        fd = secret.fileno()
        prepare(template, fd)
        with subprocess.Popen(command(code, accel, fd), pass_fds=(fd,)) as vm:
            try:
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    if vm.poll() is not None:
                        raise RuntimeError('QEMU startup failed')
                    try:
                        if qmp('query-status')['status'] == 'prelaunch':
                            break
                    except (FileNotFoundError, ConnectionRefusedError, TimeoutError):
                        pass
                    time.sleep(.1)
                else:
                    raise TimeoutError('Waiting for QEMU')
                yield vm
            finally:
                if vm.poll() is None:
                    vm.terminate()
                    try:
                        vm.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        vm.kill()


def shot():
    path = f'frame-{os.getpid()}.ppm'
    qmp('screendump', filename=path)
    with Image.open(path) as image:
        return image.convert('RGB')


def key(*keys):
    # A virtual-time release timer can leave a key held while the guest
    # compositor stalls. Queue both edges together, releasing modifiers last.
    events = [{'type': 'key', 'data': {'down': down,
                                      'key': {'type': 'qcode', 'data': name}}}
              for down, names in ((True, keys), (False, reversed(keys)))
              for name in names]
    qmp('input-send-event', events=events)


def serial():
    return Path('serial.log').read_text(errors='replace')


def wait_for(description, check, timeout, interval=.2):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(interval)
    raise TimeoutError(description)


def ready(log):
    if 'MONET verified' not in log or 'MONET greeter' not in log:
        return False
    if 'Secure boot enabled' not in log or 'Kernel is locked down' not in log:
        return False
    if re.search('key was rejected by service|module verification failed', log, re.I):
        raise RuntimeError('Kernel module trust check failed')
    return True


def frame_when(predicate):
    image = shot()
    return image if predicate(image) else None


def reveal_field(predicate, description, timeout, *, result=None):
    """Shift reveals the prompt without editing or submitting a password."""
    next_press = 0
    if result is not None:
        result['wake_reveal_presses'] = 0

    def focused():
        nonlocal next_press
        frame = frame_when(predicate)
        if frame is None and time.monotonic() >= next_press:
            key('shift_r')
            if result is not None:
                result['wake_reveal_presses'] += 1
            next_press = time.monotonic() + 2
        return frame

    return wait_for(description, focused, timeout)


def empty_login(image):
    return bench['login_controls'](image) and not bench['password_bullet'](image)


def desktop_visible(image):
    """Check for the default beta dock icons and status area at 1280x800."""
    if image.size != (1280, 800):
        return False
    pixels = image.convert('RGB').resize((640, 400)).load()
    dock = (pixels[x, y] for y in range(370, 396) for x in range(214, 430))
    icons = sum(r > 155 and r > 1.6*b and r > 1.2*g for r, g, b in dock)
    tray = [pixels[x, y] for y in range(370, 396) for x in range(452, 630)]
    # The dock can appear over a black background while the widgets
    # are still being laid out. Require the large clock in its corner.
    clock = sum(min(pixels[x, y]) > 208 for x in range(18, 161) for y in range(61, 121))
    tray_clock = sum(min(pixels[x, y]) > 175 for x in range(597, 630) for y in range(373, 397))
    return (icons >= 60 and clock >= 200 and tray_clock >= 6
            and sum(min(p) > 190 for p in tray) >= 30 and sum(max(p) < 75 for p in tray) >= 30)


def measure(accel, password, output, result, *, automatic=False):
    start = time.monotonic()
    qmp('cont')
    wait_for('Verified boot and Plasma Login', lambda: ready(serial()), 1500, .5)
    result['login_service_observed_seconds'] = round(time.monotonic() - start, 3)
    # The native greeter can show only a clock until the first keystroke.
    login = wait_for('Monet login screen', lambda: frame_when(
        lambda im: bench['login_controls'](im) or bench['login_clock'](im)), 480)
    result['login_visible_seconds'] = round(time.monotonic() - start, 3)
    login.save(output / 'login.png')
    reveal_field(empty_login, 'Empty login field', 240 if accel == 'tcg' else 60)
    key('a')
    response = wait_for('Masked keyboard input', lambda: frame_when(
        lambda im: bench['login_controls'](im) and bench['password_bullet'](im)),
        240 if accel == 'tcg' else 60)
    result['cold_to_input_seconds'] = round(time.monotonic() - start, 3)
    response.save(output / 'login-input.png')
    print('Cold boot to masked input', result['cold_to_input_seconds'], flush=True)
    key('backspace')
    delay = .25 if accel == 'tcg' else .12
    reveal_field(empty_login, 'Clear input probe', 180 if accel == 'tcg' else 30)
    for char in password:
        time.sleep(delay)
        key(char)
    time.sleep(delay)
    entered = time.monotonic()
    key('ret')
    wait_for('Plasma desktop',
             lambda: re.search(r'MONET desktop \S+ locked=no screensaver=b false', serial()), 900)
    result['authentication_to_shell_seconds'] = round(time.monotonic() - entered, 3)
    print('Password accepted and Plasma responding', flush=True)
    wait_for_desktop_or_sleep(entered, output, result, accel)
    sleep_cycle(output, result, accel, automatic=automatic)


def wait_for_desktop_or_sleep(entered, output, result, accel):
    # With slow graphics, KDE's idle lock can fire before the first full
    # desktop frame. The observer already suspends on a confirmed lock.
    # Do not keep polling a suspended VM or count a lock as a desktop.
    def desktop_or_sleep():
        if 'MONET suspending' in serial():
            return 'suspending'
        return frame_when(desktop_visible)

    desktop = wait_for('Visible dock and status area or confirmed sleep',
                       desktop_or_sleep, 600, .5)
    if desktop == 'suspending':
        result['authentication_to_visible_desktop_seconds'] = None
        print('Locked before a complete desktop frame', flush=True)
        return
    result['authentication_to_visible_desktop_seconds'] = round(time.monotonic() - entered, 3)
    desktop.save(output / 'desktop.png')
    key('meta_l', 'l')
    wait_for('Confirmed session lock', lambda: 'MONET suspending' in serial(),
             480 if accel == 'tcg' else 120)


def sleep_cycle(output, result, accel, *, automatic=False):
    wait_for('Guest S3', lambda: qmp('query-status')['status'] == 'suspended', 120, .1)
    result['suspended'] = True
    print('Reached guest suspend', flush=True)
    time.sleep(3)
    if qmp('query-status')['status'] != 'suspended':
        raise RuntimeError('Guest woke up unexpectedly')
    wake(output, result, accel, automatic=automatic)


def idle_lock(image):
    """Look for the idle placard in the default 1280x800 beta layout."""
    if image.size != (1280, 800) or lock_field(image):
        return False
    # A thin slice through the digits missed 20:02. Cover the whole time
    # and both small text rows, which shift when the sheet opens. The
    # placard uses white or dark blue ink depending on the time of day.
    rgb = image.convert('RGB')
    def placard(ink):
        def count(box):
            return sum(ink(*pixel) for pixel in rgb.crop(box).getdata())

        return (45 <= count((48, 437, 137, 462)) <= 420
                and 120 <= count((45, 470, 230, 504)) <= 1600
                and 3000 <= count((48, 524, 427, 644)) <= 18000)

    return placard(lambda r, g, b: min(r, g, b) > 185) or placard(
        lambda r, g, b: abs(r-19) <= 6 and abs(g-32) <= 6 and abs(b-46) <= 6)


def repeat_wake(output, accel, sample, *, automatic=False):
    # The guest observer checks both lock signals and security on each
    # iteration. Require a new check immediately before sending Sleep.
    output.mkdir()
    if automatic:
        # Let the previous probe fade naturally. A lingering prompt would
        # make the next test pass even without a resume notification.
        clock = wait_for('Idle lock screen', lambda: frame_when(idle_lock), 90)
        clock.save(output / 'before-sleep.png')
    offset = len(serial())
    wait_for('Fresh lock confirmation before repeat',
             lambda: locked_since(serial(), offset, offset), 60)
    key('sleep')
    sleep_cycle(output, sample, accel, automatic=automatic)


def lock_field(image):
    """Locate the two teal focus edges from MonetLockScreen.qml."""
    from PIL import ImageChops
    r, g, b = image.convert('RGB').split()
    mask = ImageChops.multiply(r.point(lambda v: 255 if abs(v-77) <= 10 else 0),
                               g.point(lambda v: 255 if abs(v-180) <= 10 else 0))
    mask = ImageChops.multiply(mask, b.point(lambda v: 255 if abs(v-160) <= 10 else 0))
    # Two parallel horizontal spans approximately 40 pixels apart.
    rows = mask.tobytes()
    width, height = image.size
    spans = {}
    for y in range(height):
        for edge in re.finditer(rb'\xff{120,}', rows[y*width:(y+1)*width]):
            x = edge.start()
            for h in range(36, 41):
                if (y-h, x) in spans and abs(spans[y-h, x]-edge.end()) <= 3:
                    return x, y-h+6, x+105, y-6
            spans[y, x] = edge.end()
    return None


def lock_bullet(image):
    """Recognize a filled mask dot independently of the prompt's fade animation."""
    field = lock_field(image)
    if field is None:
        return False
    x, top, _, bottom = field
    y = (top + bottom) // 2
    patch = image.crop((x, y-8, x+20, y+9)).convert('L')
    background = patch.getpixel((1, 8))
    # The first character is centered about 12px inside the straight
    # focus edge. Exclude the blinking caret on either side of it.
    def width(row):
        return sum(abs(patch.getpixel((col, row)) - background) > 85
                   for col in range(6, 18))
    return (sum(width(row) >= 7 for row in range(5, 14)) >= 5
            and width(0) <= 3 and width(16) <= 3)


def lock_mask_count(image):
    """Count the lab password's 14 mask dots and detect a surplus dot."""
    field = lock_field(image)
    if not field:
        return None
    if not lock_bullet(image):
        return 0
    # On the beta's default layout the first 15 dots fit in 242 px.
    # Count solid runs through their centers, ignoring the thin caret
    # and stopping short of the password reveal button.
    x, top, _, bottom = field
    y = (top + bottom) // 2
    row = image.crop((x, y, x + 242, y + 1)).convert('L').tobytes()
    ink = bytes(abs(pixel - row[1]) > 85 for pixel in row)
    return len(re.findall(rb'\x01{7,}', ink))


def locked_since(log, start, checkpoint):
    """Reject any observed unlock, even if the screen locked again by the last poll."""
    lines = log[start:]
    if 'locked=no' in lines or 'screensaver=b false' in lines:
        raise RuntimeError('Unlocked session during sleep test')
    return 'MONET locked' in log[checkpoint:]


def wake(output, result, accel='kvm', *, automatic=False):
    offset = len(serial())
    started = time.monotonic()
    qmp('system_wakeup')

    wait_for('Fresh post-resume lock confirmation',
             lambda: locked_since(serial(), offset, offset), 120)
    result['wake_lock_confirmed_seconds'] = round(time.monotonic()-started, 3)
    # A previous framebuffer can linger in QEMU during S3. Check focus
    # only after the guest has reported a fresh lock on the resumed system.
    def empty(im):
        return lock_field(im) and not lock_bullet(im)

    if automatic:
        result['wake_reveal_presses'] = 0
        before = wait_for('Automatic password prompt', lambda: frame_when(empty), 60)
    else:
        before = reveal_field(empty, 'Focused empty Monet lock screen',
                              480 if accel == 'tcg' else 120, result=result)
    result['wake_prompt_verified_seconds'] = round(time.monotonic()-started, 3)
    # TCG may render a prompt that is already fading out. If a probe is
    # lost, retain the original start time and count every attempt.
    for attempt in range(1, 4):
        result['wake_input_attempts'] = attempt
        key('a')
        try:
            after = wait_for('Masked character in the lock screen',
                             lambda: frame_when(lock_bullet), 15, .1)
            break
        except TimeoutError:
            if automatic or attempt == 3:
                # Preserve both sides of the failed one-key probe. A rendered
                # focus outline alone is insufficient proof of usable input.
                result['wake_input_timed_out'] = True
                before.save(output / 'lock.png')
                shot().save(output / 'probe-timeout.png')
                if automatic:
                    # Preserve the failure. Observe without sending anything
                    # else so a late frame can be tied to the original key.
                    try:
                        late = wait_for('Late masked character',
                                        lambda: frame_when(lock_bullet), 25)
                    except TimeoutError:
                        result['wake_late_mask_seen'] = False
                    else:
                        result['wake_late_mask_seen'] = True
                        result['wake_late_mask_seconds'] = round(time.monotonic()-started, 3)
                        result['wake_late_mask_count'] = lock_mask_count(late)
                        late.save(output / 'probe-late.png')
                    locked_since(serial(), offset, offset)
                raise
            frame = reveal_field(lock_field, 'Return to the focused lock screen', 60)
            if lock_bullet(frame):
                after = frame
                break
            if not locked_since(serial(), offset, offset):
                raise RuntimeError('No verified lock for retry')
    elapsed = round(time.monotonic()-started, 3)
    count = lock_mask_count(after)
    result['wake_mask_count'] = count
    before.save(output / 'lock.png')
    after.save(output / 'lock-input.png')
    if not count or count > attempt:
        raise RuntimeError('Unexpected number of masked characters after wake')
    for _ in range(count):
        key('backspace')
        time.sleep(.12)
    wait_for('Empty field after clearing the wake probe', lambda: frame_when(empty), 30)
    result['wake_probe_cleared'] = True
    checkpoint = len(serial())
    wait_for('Still locked after input',
             lambda: locked_since(serial(), offset, checkpoint), 60)
    result['wake_to_input_seconds'] = elapsed


def locked_session(log, checkpoint):
    """Require the original lab session to have stayed locked across all cycles."""
    before, marker, after = log.partition('MONET suspending')
    login = re.search(r'MONET desktop (\S+) locked=no screensaver=b false', before)
    if not marker or not login:
        raise RuntimeError('No initial desktop and lock')
    session = login[1]
    if any(other != session for other in re.findall(r'MONET desktop (\S+) locked=', after)):
        raise RuntimeError('Session changed during sleep')
    if locked_since(log, len(before), checkpoint):
        return session
    return None


def verify_unlock(accel, password, output, result):
    """After the last timed wake, enter the disposable password exactly once."""
    offset = len(serial())
    session = wait_for('Fresh lock before authentication',
                       lambda: locked_session(serial(), offset), 60)
    reveal_field(lambda im: lock_field(im) and not lock_bullet(im),
                 'Empty password field after probe', 90)
    # A slow emulated keyboard can repeat or drop a key. Confirm each
    # mask before continuing and never submit a known length mismatch.
    def masked(expected):
        count = lock_mask_count(shot())
        if count is not None and count > expected:
            raise RuntimeError('Unexpected extra character in the password field')
        return count == expected

    for index, char in enumerate(password, 1):
        locked_session(serial(), offset)
        key(char)
        wait_for('One new password mask dot', lambda: masked(index), 35)
        time.sleep(.28 if accel == 'tcg' else .12)
    if not masked(len(password)):
        raise RuntimeError('Password field changed before submission')
    log = serial()
    locked_session(log, offset)
    key('ret')
    message = f'MONET desktop {session} locked=no screensaver=b false'
    wait_for('Unlock of the original session', lambda: message in serial()[len(log):], 180)
    desktop = wait_for('Visible desktop after unlock', lambda: frame_when(desktop_visible), 180)
    desktop.save(output / 'unlocked.png')
    result['same_session_unlocked'] = True


def wake_target_met(result, repeats):
    """Include the first wake and every requested repeat, even on failure."""
    cycles = [result, *result.get('repeat_wakes', [])]
    if not result.get('complete') or not result.get('same_session_unlocked'):
        return False
    if len(cycles) != repeats + 1:
        return False
    return all(cycle.get('suspended') and cycle.get('wake_probe_cleared')
               and not cycle.get('wake_input_timed_out')
               and cycle.get('wake_reveal_presses') == 0
               and cycle.get('wake_input_attempts') == cycle.get('wake_mask_count') == 1
               and 0 <= cycle.get('wake_lock_confirmed_seconds', -1)
               <= cycle.get('wake_prompt_verified_seconds', -1)
               <= cycle.get('wake_to_input_seconds', -1) < 10
               for cycle in cycles)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New directory for screenshots, log and result')
    parser.add_argument('--cache', type=Path, default=Path('target/desktop-vm-cache'))
    parser.add_argument('--code', type=Path, required=True, help='OVMF Secure Boot firmware')
    parser.add_argument('--vars', type=Path, required=True, help='OVMF template with Microsoft keys')
    parser.add_argument('--tcg', action='store_true', help='Use slow software emulation')
    parser.add_argument('--local-startup', action='store_true',
                        help='Test local startup, lock screen, panel and Bluetooth wake changes over the pinned image')
    parser.add_argument('--verify-unlock', action='store_true',
                        help='Use the lab password after the last wake and check the same desktop returns')
    parser.add_argument('--require-auto-prompt', action='store_true',
                        help='Start repeats at the idle clock, require focus without Shift and one input attempt')
    parser.add_argument('--repeat-wakes', type=int, choices=range(10),
                        help='Additional S3 cycles with the same locked session')
    parser.add_argument('--check-10s', action='store_true',
                        help='Require every wake under 10 seconds, one key each, then verify unlock. '
                             'Defaults to five additional wakes')
    args = parser.parse_args()
    if args.repeat_wakes is None:
        args.repeat_wakes = 5 if args.check_10s else 0
    if args.check_10s:
        args.require_auto_prompt = args.verify_unlock = True
    if args.require_auto_prompt and not args.repeat_wakes:
        parser.error('--require-auto-prompt needs at least one repeat wake')
    if not os.geteuid():
        parser.error('Use a regular unprivileged account')
    if not args.tcg and not os.access('/dev/kvm', os.R_OK | os.W_OK):
        parser.error('KVM unavailable. Use --tcg only for functional checks')
    os.umask(0o077)
    output, cache = args.output.resolve(), args.cache.resolve()
    code, template = args.code.resolve(strict=True), args.vars.resolve(strict=True)
    if not code.is_file() or not template.is_file() or ',' in str(code):
        parser.error('Expected regular firmware files without commas')
    output.mkdir(parents=True, exist_ok=False)
    cache.parent.mkdir(parents=True, exist_ok=True)
    accel = 'tcg' if args.tcg else 'kvm'
    result = dict(accelerator=accel, image=DIGEST, complete=False)
    password = secrets.token_hex(7)
    origin = Path.cwd()
    with tempfile.TemporaryDirectory(dir=output) as temp:
        os.chdir(temp)
        try:
            result['local_startup_sha256'] = build(cache, password, tcg=args.tcg,
                                                   local_startup=args.local_startup)
            with machine(code, template, accel):
                measure(accel, password, output, result, automatic=args.check_10s)
                result['repeat_wakes'] = []
                for index in range(args.repeat_wakes):
                    sample = {}
                    result['repeat_wakes'].append(sample)
                    repeat_wake(output / f'repeat-{index+1}', accel, sample,
                                automatic=args.require_auto_prompt)
                if args.verify_unlock:
                    verify_unlock(accel, password, output, result)
                elif result['authentication_to_visible_desktop_seconds'] is None:
                    raise RuntimeError('No complete desktop seen before sleep. Retry with --verify-unlock')
            result['complete'] = True
        finally:
            os.chdir(origin)
            log = Path(temp) / 'serial.log'
            if log.is_file():
                saved = log.replace(output / 'serial.log')
                with saved.open(errors='replace') as lines:
                    result['guest_kernel_wakes'] = summarize(serial_events(lines))
            if args.check_10s:
                result['requested_repeat_wakes'] = args.repeat_wakes
                result['wake_target_met'] = wake_target_met(result, args.repeat_wakes)
            (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
            print(json.dumps(result, indent=2))
    if args.check_10s and not result['wake_target_met']:
        raise SystemExit('One or more wakes missed the ten-second or first-key requirement')


if __name__ == '__main__':
    main()
