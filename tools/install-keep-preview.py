#!/usr/bin/python3 -I
"""Preview the hourly backup filter on Monet 0.9.9-5 without replacing the OS image.

Dry run by default. With sudo and --apply, test an unpublished snapshot and
install a root-owned copy for the timer. --remove restores the packaged job.
Neither operation runs retention, changes the timer or edits saved versions.
"""
import argparse
import hashlib
import os
from pathlib import Path
import runpy
import stat
import subprocess
import tempfile

SOURCE = Path(__file__).resolve().parents[1] / 'linux/libexec/monet-keep'
PACKAGE = Path('/usr/libexec/monet-keep')
BASE = 'af17406d05cd9d1b1beabfcef480cb9785d483e8ccf8a71719cdf20acf10325a'
TESTED = '5685ed7e9893ba64822e140f844fbbff53aed1c97bc06ea41a7497e09549dd06'
HELPER = Path('/etc/monet/keep-preview.py')
UNIT = Path('/etc/systemd/system/monet-keep.service.d/50-monet-cache-preview.conf')
COMMAND = f'/usr/bin/python3 -I -B {HELPER} snap'
DROP_IN = f'[Service]\nExecStart=\nExecStart={COMMAND}\nTimeoutStartSec=15min\n'.encode()
# Stop overriding the implementation automatically when the OS changes it.
GUARD = f'''# Monet hourly backup preview
import hashlib, os
if __name__ == "__main__" and hashlib.sha256(open("{PACKAGE}", "rb").read()).hexdigest() != "{BASE}":
    os.execv("{PACKAGE}", ["{PACKAGE}", "snap"])
'''.encode()


def plan():
    if hashlib.sha256(PACKAGE.read_bytes()).hexdigest() != BASE:
        raise RuntimeError('The installed backup job has changed. Leave the packaged job in place.')
    source = SOURCE.read_bytes()
    if hashlib.sha256(source).hexdigest() != TESTED:
        raise RuntimeError('The preview differs from the tested backup job.')
    compile(GUARD + source, str(HELPER), 'exec')
    return GUARD + source


def put(path, data):
    path.parent.mkdir(mode=0o755, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / path.name
        staged.write_bytes(data)
        staged.chmod(0o644)
        staged.replace(path)


def verify_private_copy():
    job = runpy.run_path(str(HELPER))
    with job['locked']():
        # A separate, private destination. Never call snap() or thin() here.
        folder = Path(tempfile.mkdtemp(dir=job['SNAPSHOTS'].parent, prefix='keep-test-'))
        probe = folder / 'check'
        try:
            job['publish'](probe)
            if not job['home_snapshot'](probe, sealed=True):
                raise RuntimeError('The test snapshot failed verification.')
        finally:
            if probe.exists():
                subprocess.run(['/usr/bin/btrfs', 'subvolume', 'delete', probe], check=True)
            folder.rmdir()


def install(remove):
    if os.geteuid() != 0:
        raise RuntimeError('Administrator access is required for the system backup timer.')
    os.environ['PATH'] = '/usr/bin:/usr/sbin'
    for path in (HELPER, UNIT):
        for parent in path.parents:
            if not os.path.lexists(parent):
                continue
            info = parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid or info.st_mode & 0o022:
                raise RuntimeError(f'Unsafe installation directory {parent}')
        if os.path.lexists(path):
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid or info.st_mode & 0o022:
                raise RuntimeError(f'Unsafe destination {path}')
    old = {p: p.read_bytes() if p.exists() else None for p in (HELPER, UNIT)}
    if old[UNIT] not in (None, DROP_IN) or (old[HELPER] is not None and not old[HELPER].startswith(GUARD)):
        raise RuntimeError('An unrelated override exists. Leaving it unchanged.')
    reload = ['/usr/bin/systemctl', 'daemon-reload']
    if remove:
        UNIT.unlink(missing_ok=True)
        subprocess.run(reload, check=True)
        HELPER.unlink(missing_ok=True)
        print('Packaged backup job restored.')
        return
    data = plan()
    try:
        put(HELPER, data)
        print('Checking a private test copy. Existing backups will stay in place.', flush=True)
        verify_private_copy()
        put(UNIT, DROP_IN)
        subprocess.run(reload, check=True)
        command = subprocess.check_output(['/usr/bin/systemctl', 'show', 'monet-keep.service',
                                           '-p', 'ExecStart', '--value'], text=True)
        if COMMAND not in command:
            raise RuntimeError('The timer did not pick up the new backup helper.')
    except BaseException:
        for path, before in old.items():
            if before is None:
                path.unlink(missing_ok=True)
            else:
                put(path, before)
        subprocess.run(reload, check=False)
        raise
    print('Verified. Future hourly backups will skip search indexes, app caches and Trash.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--remove', action='store_true')
    args = parser.parse_args()
    try:
        if args.apply or args.remove:
            install(args.remove)
        else:
            plan()
            print('Ready to test and install the hourly backup filter. No changes made.')
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
