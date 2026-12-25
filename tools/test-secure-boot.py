#!/usr/bin/env python3
"""Boot a local Monet image's signed kernel through shim in disposable KVM guests.

Requires rootless Podman, mtools, dosfstools, OVMF, virt-fw-vars and QEMU.
Only private copies of firmware variables and an offline test ESP are used.
The test stops in the initramfs. There is deliberately no OS or data drive.
"""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import uuid


FILES = {
    'BOOTX64.EFI': 'usr/lib/efi/shim/*/EFI/fedora/shimx64.efi',
    'mmx64.efi': 'usr/lib/efi/shim/*/EFI/fedora/mmx64.efi',
    'grubx64.efi': 'usr/lib/efi/grub2/*/EFI/fedora/grubx64.efi',
    'vmlinuz': 'usr/lib/modules/*/vmlinuz',
    'initramfs.img': 'usr/lib/modules/*/initramfs.img',
    'key.der': 'etc/pki/akmods/certs/akmods-ublue.der',
}
PODMAN = ['podman', 'run', '--pull=never', '--rm', '--read-only', '--network=none',
          '--cap-drop=ALL', '--security-opt=no-new-privileges']
CASES = ('enrolled', 'no-mok', 'ms-uefi-2011', 'ms-uefi-2023', 'windows-only')


def firmware_client(image):
    """Run the real Settings firmware client against a disposable D-Bus service."""
    fixture = Path(__file__).resolve().parents[1] / 'tests/fixtures/secure-boot-fwupd.py'
    subprocess.run([*PODMAN, '--init', '--user=65534:65534', '--entrypoint=/usr/bin/timeout',
                    '-i', image, '60s', '/usr/bin/dbus-run-session', '--', '/usr/bin/python3', '-I', '-'],
                   input=fixture.read_bytes(), check=True, timeout=90)


def build_esp(root, image):
    # Read a fixed set of files from a pinned, local container. No host mounts.
    code = """
import sys, tarfile
from pathlib import Path
with tarfile.open(fileobj=sys.stdout.buffer, mode='w|') as archive:
    for name, glob in files.items():
        path, = Path('/').glob(glob)
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise ValueError(path)
        archive.add(path, arcname=name)
"""
    archive = root / 'boot.tar'
    with archive.open('wb') as output:
        subprocess.run([*PODMAN, '--entrypoint=/usr/bin/python3', image, '-I', '-c',
                        f'files = {FILES!r}\n' + code], stdout=output, check=True, timeout=120)
    with tarfile.open(archive, 'r:') as source:
        if source.getnames() != list(FILES) or not all(item.isfile() for item in source):
            raise ValueError('Unexpected boot files in the image')
        source.extractall(root, filter='data')
    archive.unlink()
    with (root / 'esp.img').open('wb') as disk:
        disk.truncate(650 * 1024**2)
    (root / 'grub.cfg').write_text("""echo MONET_GRUB
search --no-floppy --label MONETQA --set=root
linux /vmlinuz console=tty0 console=ttyS0,115200 root=LABEL=MONET_ABSENT ro rd.retry=10 rd.timeout=15 loglevel=8 ignore_loglevel
initrd /initramfs.img
boot
""")
    for cmd in (
        ['mkfs.vfat', '-F', '32', '-n', 'MONETQA', 'esp.img'],
        ['mmd', '-i', 'esp.img', '::/EFI', '::/EFI/BOOT', '::/EFI/fedora'],
        ['mcopy', '-i', 'esp.img', 'BOOTX64.EFI', 'grubx64.efi', 'mmx64.efi', 'grub.cfg', '::/EFI/BOOT/'],
        ['mcopy', '-i', 'esp.img', 'grub.cfg', '::/EFI/fedora/'],
        ['mcopy', '-i', 'esp.img', 'vmlinuz', 'initramfs.img', '::/'],
    ):
        subprocess.run(cmd, cwd=root, check=True, timeout=90)


def variables(args, root, case):
    template = args.ovmf / 'OVMF_VARS.secboot.fd'
    output = root / (case + '.fd')
    if case == 'no-mok':
        shutil.copyfile(template, output)
        return
    cmd = ['virt-fw-vars', '--input', template, '--output', output, '--add-mok',
           '605dab50-e046-4300-abb6-3dd810dd8b23', root / 'key.der']
    if case != 'enrolled':
        # Isolate each third-party CA while retaining Windows boot trust.
        cmd += ['--delete', 'db']
        certs = ['windows-2011', 'windows-2023']
        if case != 'windows-only':
            certs.append(case)
        for cert in certs:
            cmd += ['--add-db', '77fa9abd-0359-4d32-bd60-28f36e78f784', args.certs / (cert + '.pem')]
    subprocess.run(cmd, cwd=root, check=True, timeout=30)


def confirmed(case, log):
    """A timeout, missing disk or refusal at the wrong stage is never a pass."""
    grub = 'MONET_GRUB' in log
    linux = 'Linux version ' in log
    if case == 'windows-only':
        return not grub and not linux and bool(re.search(r'BdsDxe:.*(Access Denied|Security Violation)', log, re.I))
    if case == 'no-mok':
        return grub and not linux and 'bad shim signature' in log.lower()
    return (case in CASES and grub and linux and 'secure boot enabled' in log.lower()
            and 'systemd[1]:' in log)


def trial(args, root, case):
    variables(args, root, case)
    log = root / (case + '.serial')
    name = 'monet-boot-' + uuid.uuid4().hex
    command = []
    if args.qemu_image:
        command = [*PODMAN, '--device=/dev/kvm', '--userns=keep-id', '--memory=5g', '--cpus=2',
                   '--name', name, '-v', f'{root}:/vm:Z', '-w', '/vm', args.qemu_image]
    command += ['qemu-system-x86_64', '-machine', 'q35,accel=kvm,smm=on', '-cpu', 'host',
                '-smp', '2', '-m', '3072', '-global', 'driver=cfi.pflash01,property=secure,value=on',
                '-drive', 'if=pflash,format=raw,unit=0,readonly=on,file=CODE.fd',
                '-drive', f'if=pflash,format=raw,unit=1,file={case}.fd',
                '-drive', 'if=none,id=esp,format=raw,file=esp.img,readonly=on',
                '-device', 'virtio-blk-pci,drive=esp', '-display', 'none', '-monitor', 'none',
                '-serial', 'file:' + log.name, '-nic', 'none', '-no-reboot']
    guest = subprocess.Popen(command, cwd=root)
    try:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and guest.poll() is None:
            time.sleep(1)
            if log.is_file() and confirmed(case, log.read_text(errors='replace')):
                print(f'{case} passed', flush=True)
                return
        data = log.read_text(errors='replace') if log.is_file() else ''
        evidence = [mark for mark in ('MONET_GRUB', 'Linux version ', 'Secure boot enabled',
                                      'systemd[1]:', 'bad shim signature', 'Access Denied') if mark in data]
        raise RuntimeError(f'{case} failed to reach the expected Secure Boot stage. Observed {evidence}')
    finally:
        if guest.poll() is None:
            if args.qemu_image:
                subprocess.run(['podman', 'stop', '-t', '5', name], timeout=30, check=True,
                               stdout=subprocess.DEVNULL)
            else:
                guest.terminate()
            guest.wait(timeout=20)


def image_id(name):
    image = subprocess.check_output(['podman', 'image', 'inspect', '--format', '{{.Id}}', '--',
                                     name], text=True).strip()
    if not re.fullmatch(r'(sha256:)?[a-f0-9]{64}', image):
        raise ValueError('Expected a single local image')
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', help='Already built local Monet image ID or tag')
    parser.add_argument('--qemu-image', help='Optional local image containing QEMU')
    parser.add_argument('--firmware-client', action='store_true',
                        help='Also exercise Settings with a simulated fwupd service in the image')
    parser.add_argument('--ovmf', type=Path, default=Path('/usr/share/edk2/ovmf'))
    parser.add_argument('--certs', type=Path, default=Path('/usr/share/virt-sb-certs/microsoft.com'))
    args = parser.parse_args()
    args.ovmf = args.ovmf.resolve()
    args.certs = args.certs.resolve()
    image = image_id(args.image)
    if args.qemu_image:
        args.qemu_image = image_id(args.qemu_image)
    print(image, flush=True)
    if args.firmware_client:
        firmware_client(image)
    with tempfile.TemporaryDirectory(prefix='monet-boot-') as name:
        root = Path(name)
        shutil.copyfile(args.ovmf / 'OVMF_CODE.secboot.fd', root / 'CODE.fd')
        build_esp(root, image)
        for case in CASES:
            trial(args, root, case)


if __name__ == '__main__':
    main()
