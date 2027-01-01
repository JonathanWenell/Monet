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
    qmp('screendump', filename='frame.ppm')
    with Image.open('frame.ppm') as image:
        return image.convert('RGB')


def key(*keys):
    qmp('send-key', keys=[{'type': 'qcode', 'data': k} for k in keys], **{'hold-time': 60})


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


def reveal_field(predicate, description, timeout):
    """Shift reveals the prompt without editing or submitting a password."""
    next_press = 0

    def focused():
        nonlocal next_press
        frame = frame_when(predicate)
        if frame is None and time.monotonic() >= next_press:
            key('shift_r')
            next_press = time.monotonic() + 2
        return frame

    return wait_for(description, focused, timeout)


def empty_login(image):
    return bench['login_controls'](image) and not bench['password_bullet'](image)


def measure(accel, password, output, result):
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
    time.sleep(3)
    shot().save(output / 'desktop.png')
    print('Password accepted and Plasma responding', flush=True)
    key('meta_l', 'l')
    wait_for('Confirmed session lock', lambda: 'MONET suspending' in serial(),
             480 if accel == 'tcg' else 120)
    wait_for('Guest S3', lambda: qmp('query-status')['status'] == 'suspended', 120)
    result['suspended'] = True
    print('Reached guest suspend', flush=True)
    time.sleep(2)
    if qmp('query-status')['status'] != 'suspended':
        raise RuntimeError('Guest woke up unexpectedly')
    wake(output, result, accel)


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


def input_changed(before, after, box):
    """A blinking caret alone must not count as a key response."""
    from PIL import ImageChops
    if lock_field(after) != box:
        return False
    diff = ImageChops.difference(before.crop(box), after.crop(box)).convert('L')
    pixels = diff.point(lambda v: 255 if v > 30 else 0)
    bounds = pixels.getbbox()
    return bool(bounds and bounds[2]-bounds[0] >= 22 and pixels.histogram()[255] >= 65)


def wake(output, result, accel='kvm'):
    offset = len(serial())
    started = time.monotonic()
    qmp('system_wakeup')

    def after_resume():
        lines = serial()[offset:]
        if 'locked=no' in lines or 'screensaver=b false' in lines:
            raise RuntimeError('Unlocked session after wake')
        return 'MONET locked' in lines

    wait_for('Fresh post-resume lock confirmation', after_resume, 120)
    result['wake_lock_confirmed_seconds'] = round(time.monotonic()-started, 3)

    before = reveal_field(lock_field, 'Focused Monet lock screen',
                          480 if accel == 'tcg' else 120)
    box = lock_field(before)
    key('a')
    after = wait_for('Change inside the focused password field',
                     lambda: frame_when(lambda im: input_changed(before, im, box)),
                     180 if accel == 'tcg' else 30, .1)
    elapsed = round(time.monotonic()-started, 3)
    key('backspace')
    offset = len(serial())
    wait_for('Still locked after input', after_resume, 60)
    before.save(output / 'lock.png')
    after.save(output / 'lock-input.png')
    result['wake_to_input_seconds'] = elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New directory for screenshots, log and result')
    parser.add_argument('--cache', type=Path, default=Path('target/desktop-vm-cache'))
    parser.add_argument('--code', type=Path, required=True, help='OVMF Secure Boot firmware')
    parser.add_argument('--vars', type=Path, required=True, help='OVMF template with Microsoft keys')
    parser.add_argument('--tcg', action='store_true', help='Use slow software emulation')
    args = parser.parse_args()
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
            build(cache, password, tcg=args.tcg)
            with machine(code, template, accel):
                measure(accel, password, output, result)
            result['complete'] = True
        finally:
            os.chdir(origin)
            log = Path(temp) / 'serial.log'
            if log.is_file():
                log.replace(output / 'serial.log')
            (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
            print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
