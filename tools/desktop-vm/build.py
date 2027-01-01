"""Rootless, offline conversion of the pinned Monet beta to a disposable lab disk."""
from contextlib import ExitStack
from dataclasses import dataclass
from fnmatch import fnmatch
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
DIGEST = 'c0dee2a741884e6ee65fbfef7d9c0afc7cd15a05d8882e38741437c4a62ca94e'
IMAGE = f'docker://ghcr.io/jonathanwenell/monet-amd@sha256:{DIGEST}'
MODULES = 'usr/lib/modules/7.3.9-ogc1.1.fc45.x86_64/'
CONTEXTS = 'etc/selinux/targeted/contexts/files/file_contexts'
BOOT = {
    'BOOTX64.EFI': 'usr/lib/efi/shim/*/EFI/fedora/shimx64.efi',
    'mmx64.efi': 'usr/lib/efi/shim/*/EFI/fedora/mmx64.efi',
    'grubx64.efi': 'usr/lib/efi/grub2/*/EFI/fedora/grubx64.efi',
    'key.der': 'etc/pki/akmods/certs/akmods-ublue.der',
    'vmlinuz': MODULES + 'vmlinuz',
    'initramfs.img': MODULES + 'initramfs.img',
    'file_contexts': CONTEXTS,
    'file_contexts.subs_dist': CONTEXTS + '.subs_dist',
    'file_contexts.homedirs': CONTEXTS + '.homedirs',
}


def run(*cmd, **kwargs):
    return subprocess.run(cmd, check=True, **kwargs)


@dataclass
class Entry:
    info: tarfile.TarInfo
    source: object  # Shared, seekable layer stream

    def stream(self):
        self.source.seek(self.info.offset_data)
        return self.source

    def read(self):
        return self.stream().read(self.info.size)


def merge(files, members, source):
    """OCI whiteouts apply to lower layers only, regardless of tar order."""
    additions = {}
    for item in members:
        name = item.name
        if name in ('.', ''):
            continue
        if name.startswith('/') or '..' in name.split('/') or not (
                item.isfile() or item.isdir() or item.islnk() or item.issym()):
            raise ValueError(f'Unexpected image entry {name!r}')
        parent, slash, base = name.rpartition('/')
        if not base.startswith('.wh.'):
            additions[name] = Entry(item, source)
            continue
        if base == '.wh..wh..opq':
            prefix = parent + slash
        else:
            target = parent + slash + base[4:]
            old = files.pop(target, None)
            if not old or not old.info.isdir():
                continue
            prefix = target + '/'
        for key in list(files):
            if key.startswith(prefix):
                del files[key]
    files.update(additions)


def load(cache, stack, temp):
    manifest = (cache / 'manifest.json').read_bytes()
    if hashlib.sha256(manifest).hexdigest() != DIGEST:
        raise ValueError('Wrong Monet manifest')
    files = {}
    for layer in json.loads(manifest)['layers']:
        digest = layer['digest'].removeprefix('sha256:')
        with (cache / digest).open('rb') as blob:
            if hashlib.file_digest(blob, 'sha256').hexdigest() != digest:
                raise ValueError(f'Invalid image layer {digest}')
            blob.seek(0)
            stream = stack.enter_context(tempfile.TemporaryFile(dir=temp))
            run('gzip', '-dc', stdin=blob, stdout=stream)
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode='r:') as archive:
            merge(files, archive, stream)
    return files


def resolve(files, item):
    if item.info.islnk():
        item = files[item.info.linkname]
        if item.info.islnk():
            raise ValueError('Unexpected hard link chain')
    return item


def provision(files, password, tcg=False):
    def put(name, data=b'', mode=0o644, kind=tarfile.REGTYPE, owner=0, link=''):
        info = tarfile.TarInfo(name)
        info.mode, info.size, info.type = mode, len(data), kind
        info.uid = info.gid = owner
        info.linkname = link
        files[name] = Entry(info, io.BytesIO(data))

    def append(name, line):
        current = files[name]
        data = current.read()
        if re.search(rb'^lab:', data, re.M):
            raise ValueError('Duplicate lab account')
        put(name, data + line + b'\n', current.info.mode)

    hashed = subprocess.check_output(['openssl', 'passwd', '-6', '-stdin'],
                                     input=password.encode()).strip()
    append('etc/passwd', b'lab:x:1000:1000:Monet Lab:/var/home/lab:/bin/bash')
    append('etc/group', b'lab:x:1000:')
    append('etc/gshadow', b'lab:!::')
    append('etc/shadow', b'lab:' + hashed + b':20000:0:99999:7:::')
    units = 'etc/systemd/system/'
    wants = units + 'multi-user.target.wants'
    for name in ('var/home', 'var/roothome', wants):
        if name not in files:
            put(name, mode=0o755, kind=tarfile.DIRTYPE)
    put('var/home/lab', mode=0o700, kind=tarfile.DIRTYPE, owner=1000)
    for name, item in list(files.items()):
        if name.startswith('etc/skel/'):
            item = resolve(files, item)
            dest = 'var/home/lab/' + name.removeprefix('etc/skel/')
            put(dest, item.read(), item.info.mode, item.info.type, 1000, item.info.linkname)
    put('etc/fstab', b'LABEL=MONETROOT / ext4 defaults 0 1\n')
    put('etc/machine-id', secrets.token_hex(16).encode()+b'\n', 0o444)
    if tcg:
        # BPF verification alone can outlast the normal service timeout on
        # emulated CPUs. Give it time to finish, retaining every policy.
        put('etc/systemd/system.conf.d/zz-monet-lab.conf',
            b'[Manager]\nDefaultTimeoutStartSec=5min\nDefaultDeviceTimeoutSec=5min\n')
        directory = units + 'systemd-sysusers.service.d'
        if directory not in files:
            put(directory, mode=0o755, kind=tarfile.DIRTYPE)
        put(directory + '/zz-monet-lab.conf', b'[Service]\nTimeoutStartSec=5min\n')
    put('usr/libexec/monet-lab-status', (HERE / 'observe.sh').read_bytes(), 0o755)
    put(units + 'monet-lab.service', b"""[Unit]
After=systemd-logind.service
[Service]
ExecStart=/usr/libexec/monet-lab-status
StandardOutput=tty
TTYPath=/dev/ttyS0
""")
    put(wants + '/monet-lab.service', mode=0o777, kind=tarfile.SYMTYPE,
        link='../monet-lab.service')


def populate(files, sink):
    """Emit parents, regular entries, then hard links. Reapply file capabilities."""
    def order(name):
        info = files[name].info
        return info.islnk(), not info.isdir(), name

    commands = []
    with tarfile.open(fileobj=sink, mode='w|', format=tarfile.GNU_FORMAT,
                      bufsize=1024*128) as tar:
        for name in sorted(files, key=order):
            item = files[name]
            info = item.info
            if info.islnk():
                target = resolve(files, item)
                if target.info.issym():
                    info.type, info.linkname = tarfile.SYMTYPE, target.info.linkname
            tar.addfile(info, item.stream() if info.size else None)
            cap = info.pax_headers.get('SCHILY.xattr.security.capability')
            if cap:
                if not re.fullmatch(r'[A-Za-z0-9_./+-]+', name):
                    raise ValueError(f'Unsafe debugfs path {name!r}')
                path = Path(f'cap{len(commands)}')
                path.write_bytes(cap.encode('utf-8', 'surrogateescape'))
                commands.append(f'ea_set -f {path} /{name} security.capability\n')
    return ''.join(commands)


def disk(files):
    with open('base.raw', 'xb') as disk:
        disk.truncate(30 * 1024**3)
    with subprocess.Popen(['mke2fs', '-q', '-t', 'ext4', '-L', 'MONETROOT', '-b', '4096',
                           '-N', '1100000', '-m', '0', '-d', '-', 'base.raw'],
                          stdin=subprocess.PIPE) as mk:
        with mk.stdin:
            commands = populate(files, mk.stdin)
        if mk.wait():
            raise subprocess.CalledProcessError(mk.returncode, mk.args)
    result = run('debugfs', '-w', '-f', '-', 'base.raw', input=commands, text=True,
                 capture_output=True)
    # debugfs may return zero for a rejected command.
    if any(not line.startswith('debugfs ') for line in result.stderr.splitlines()):
        raise RuntimeError(result.stderr)
    run('./label')
    run('e2fsck', '-fn', 'base.raw')


def esp():
    with open('esp.img', 'xb') as image:
        image.truncate(650 * 1024**2)
    # A serial getty issues TTYVHangup on startup, invalidating the
    # observer's output descriptor. This console is for measurements only.
    Path('grub.cfg').write_text("""echo MONET_GRUB
search --no-floppy --label MONETQA --set=root
linux /vmlinuz console=tty0 console=ttyS0,115200 root=LABEL=MONETROOT rootfstype=ext4 rw lockdown=integrity enforcing=1 systemd.getty_auto=no rd.plymouth=0 plymouth.enable=0
initrd /initramfs.img
boot
""")
    run('mkfs.vfat', '-F', '32', '-n', 'MONETQA', 'esp.img')
    run('mmd', '-i', 'esp.img', '::/EFI', '::/EFI/BOOT', '::/EFI/fedora')
    run('mcopy', '-i', 'esp.img', 'BOOTX64.EFI', 'grubx64.efi', 'mmx64.efi',
        'grub.cfg', '::/EFI/BOOT/')
    run('mcopy', '-i', 'esp.img', 'grub.cfg', '::/EFI/fedora/')
    run('mcopy', '-i', 'esp.img', 'vmlinuz', 'initramfs.img', '::/')


def startup_files():
    """Reproduce install.sh --image for the local startup and wake changes."""
    root = HERE.parents[1] / 'linux'
    for dest, relative, mode in (
        ('usr/libexec/monet-login-brightness', 'libexec/monet-login-brightness', 0o755),
        ('usr/share/plasma/shells/org.kde.plasma.desktop/contents/lockscreen/MonetLockScreen.qml',
         'share/monet/lockscreen/MonetLockScreen.qml', 0o644),
        ('usr/lib/systemd/system/monet-login-brightness.service',
         'systemd/monet-login-brightness.service', 0o644),
        ('usr/lib/tmpfiles.d/monet-greeter-power.conf', 'tmpfiles/monet-greeter-power.conf', 0o644),
        ('usr/share/monet/greeter/powerdevilrc', 'share/monet/greeter/powerdevilrc', 0o644),
        ('usr/share/monet/monet_runtime/panel_wake.py', 'share/monet/monet_runtime/panel_wake.py', 0o644),
        ('usr/share/monet/monet_runtime/bluetooth_sleep.py', 'share/monet/monet_runtime/bluetooth_sleep.py', 0o644),
    ):
        data = (root / relative).read_bytes().replace(b'@LIBEXECDIR@', b'/usr/libexec')
        yield dest, data, mode


def stage_startup(files):
    hashes = {}
    for dest, data, mode in startup_files():
        if dest in files:
            original = files[dest].info
            if not original.isfile() or original.uid != 0 or original.mode & 0o7022:
                raise ValueError(f'Unexpected startup file in image: {dest}')
        info = tarfile.TarInfo(dest)
        info.mode, info.size = mode, len(data)
        files[dest] = Entry(info, io.BytesIO(data))
        hashes[dest] = hashlib.sha256(data).hexdigest()
    return hashes


def build(cache, password, tcg=False, local_startup=False):
    if not os.geteuid():
        raise PermissionError('Run the VM as a regular user')
    run('cc', '-Wall', '-o', 'label', HERE / 'label.c', '-lext2fs', '-lselinux')
    if not cache.exists():
        run('skopeo', 'copy', '--preserve-digests', IMAGE, 'dir:' + str(cache))
    with ExitStack() as stack:
        print('Checking and unpacking all Monet layers', flush=True)
        files = load(cache, stack, Path.cwd())
        for dest, pattern in BOOT.items():
            item, = (resolve(files, item) for key, item in files.items() if fnmatch(key, pattern))
            if not item.info.isfile() or not item.info.size:
                raise ValueError(f'Invalid image file {dest}')
            Path(dest).write_bytes(item.read())
        provision(files, password, tcg)
        changes = stage_startup(files) if local_startup else {}
        print(f'Building offline ext4 image from {len(files)} entries', flush=True)
        disk(files)
    esp()
    return changes
