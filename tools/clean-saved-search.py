#!/usr/bin/python3 -I
"""One-time removal of Baloo databases from the caller's local Monet history.

Preview without privileges. For --apply, use sudo from the account whose
search cache is to be cleaned. Only for local history, never for snapshots
used as Btrfs incremental send parents. No subvolumes are deleted or replaced.
"""
import argparse
from contextlib import ExitStack
import fcntl
import os
from pathlib import Path
import pwd
import re
import signal
import stat
import struct
import sys

HOME = Path('/var/home')
HISTORY = Path('/var/lib/monet/snapshots')
STAMP = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}\.[0-9]{2}')
DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
# Linux btrfs.h: BTRFS_IOC_GET_SUBVOL_INFO and SUBVOL_{GET,SET}FLAGS.
# The subvolume info's internal root flags differ from the user ioctl flags.
GET_INFO, GET_FLAGS, SET_FLAGS, READ_ONLY = 0x81f8943c, 0x80089419, 0x4008941a, 2
INFO = struct.Struct('=Q256sQQQQ16s16s16sQQQQ128x')
SIGNATURES = {'index': (16, bytes.fromhex('dec0efbe01000000')),
              'index-lock': (0, bytes.fromhex('dec0efbe01000100'))}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def directory(stack, name, uid, parent=None):
    fd = os.open(name, DIRECTORY, dir_fd=parent)
    stack.callback(os.close, fd)
    info = os.fstat(fd)
    require(info.st_uid == uid and not info.st_mode & 0o022, f'Unexpected owner or mode for {name}')
    return fd


def flags(fd):
    return struct.unpack('=Q', fcntl.ioctl(fd, GET_FLAGS, bytes(8)))[0]


def volume(fd):
    require(os.fstat(fd).st_ino == 256, 'Not a subvolume root')
    return INFO.unpack(fcntl.ioctl(fd, GET_INFO, bytes(INFO.size)))


def local_snapshot(fd, name, parent, home_uuid):
    _, label, _, folder, _, _, uuid, source, received, changed, created, sent, imported = volume(fd)
    direct = source == home_uuid
    if not direct:
        # New versions descend from a private filtered draft. They must
        # never be made writable by the legacy index cleanup.
        try:
            lineage = os.getxattr(fd, 'user.monet.cache-filtered')
        except OSError:
            lineage = None
        require(os.fstat(fd).st_uid == 0 and lineage == home_uuid + source, 'Unrelated snapshot')
    require(label.rstrip(b'\0') == os.fsencode(name) and folder == os.fstat(parent).st_ino
            and source != bytes(16) and received == bytes(16)
            and not sent and not imported and flags(fd) == READ_ONLY,
            'Not a read-only local Home snapshot')
    return uuid, direct and changed == created


def cache_files(stack, snapshot, account, home_inode):
    device = os.fstat(snapshot).st_dev
    folder = snapshot
    for level, part in enumerate((account.pw_name, '.local', 'share', 'baloo')):
        try:
            folder = directory(stack, part, account.pw_uid, folder)
        except FileNotFoundError:
            return None, {}
        info = os.fstat(folder)
        if level == 3 and info.st_ino == 2:  # Empty Btrfs snapshot stub after isolation.
            return None, {}
        require(info.st_dev == device, 'Unexpected mount or nested subvolume')
        if level == 0:
            require(info.st_ino == home_inode, 'Home directory has changed')
    if 'index' not in os.listdir(folder):
        return folder, {}
    files = {}
    for name, (offset, signature) in SIGNATURES.items():
        info = os.stat(name, dir_fd=folder, follow_symlinks=False)
        require(stat.S_ISREG(info.st_mode) and info.st_dev == device and info.st_nlink == 1
                and info.st_uid == account.pw_uid and not info.st_mode & 0o022,
                f'Unexpected file or link at {name}')
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        stack.callback(os.close, fd)
        require(os.path.samestat(info, os.fstat(fd)) and os.pread(fd, len(signature), offset) == signature,
                f'Unrecognized search database at {name}')
        files[name] = info
    return folder, files


def remove(snapshot, folder, files):
    # Pin both inodes until the snapshot is read-only again. Last close of
    # a large fragmented database can take seconds, outside the writable window.
    require(files.keys() == SIGNATURES.keys() and flags(snapshot) == READ_ONLY, 'Unexpected cleanup plan')
    previous = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGHUP, signal.SIGTERM,
                                                         signal.SIGINT, signal.SIGQUIT})
    try:
        fcntl.ioctl(snapshot, SET_FLAGS, struct.pack('=Q', 0))
        try:
            for name in SIGNATURES:
                current = os.stat(name, dir_fd=folder, follow_symlinks=False)
                require(os.path.samestat(current, files[name]), 'Search database changed')
                os.unlink(name, dir_fd=folder)
        finally:
            for attempt in range(3):
                try:
                    fcntl.ioctl(snapshot, SET_FLAGS, struct.pack('=Q', READ_ONLY))
                    if flags(snapshot) == READ_ONLY:
                        break
                except OSError as error:
                    if attempt == 2:
                        raise OSError(f'Could not restore read-only status: {error}') from error
            else:
                raise OSError('Could not restore read-only status')
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, previous)
    require(SIGNATURES.keys().isdisjoint(os.listdir(folder)), 'Cleanup was incomplete')


def run(uid, apply):
    account = pwd.getpwuid(uid)
    require(uid > 0 and '/' not in account.pw_name and account.pw_name not in ('', '.', '..')
            and Path(account.pw_dir).resolve() == HOME / account.pw_name, 'Expected a local Monet account')
    with ExitStack() as stack:
        root = directory(stack, HOME, 0)
        home_uuid = volume(root)[6]
        home = directory(stack, account.pw_name, uid, root)
        history = directory(stack, HISTORY, 0)
        fcntl.flock(history, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if apply:
            live = home
            for part in ('.local', 'share', 'baloo'):
                live = directory(stack, part, uid, live)
            require(volume(live)[6] != home_uuid, 'Exclude the live search cache from Home snapshots first')
        count = skipped = 0
        print(f'Only {account.pw_name}/.local/share/baloo/index and index-lock inside Monet snapshots')
        for name in sorted(os.listdir(history)):
            if not STAMP.fullmatch(name):
                continue
            with ExitStack() as version:
                try:
                    snapshot = directory(version, name, 0, history)
                    uuid, unchanged = local_snapshot(snapshot, name, history, home_uuid)
                    folder, files = cache_files(version, snapshot, account, os.fstat(home).st_ino)
                    require(not files or unchanged, 'Snapshot was previously modified')
                except (ValueError, OSError) as exc:
                    print(f'{name}  Skipped ({exc})')
                    skipped += 1
                    continue
                if not files:
                    continue
                if apply:
                    print(f'{name}  Cleaning saved index', flush=True)
                    remove(snapshot, folder, files)
                    require(volume(snapshot)[6] == uuid and os.path.samestat(
                        os.fstat(snapshot), os.stat(name, dir_fd=history, follow_symlinks=False)),
                        'Snapshot identity changed')
                else:
                    print(f'{name}  Would remove saved index')
                count += 1
        print(f'{count} saved indexes {"removed" if apply else "eligible"}. {skipped} snapshots skipped.')
        return int(bool(skipped))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='remove verified saved indexes in place')
    args = parser.parse_args()
    if args.apply and (os.geteuid() != 0 or not os.environ.get('SUDO_UID')):
        parser.error('--apply needs sudo from your own account')
    if args.apply:
        print('This removes only saved Baloo indexes and locks from your local Monet history.\n'
              'Stop here if you use these snapshots for Btrfs send. Let cleanup finish before shutting down.')
        answer = input('Temporarily make each snapshot writable to remove its search cache? [y/N] ')
        if answer.strip().lower() not in ('y', 'yes'):
            sys.exit('Cancelled. No changes made.')
    try:
        sys.exit(run(int(os.environ.get('SUDO_UID', '0')) if os.geteuid() == 0 else os.getuid(), args.apply))
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f'Stopped: {error}')
