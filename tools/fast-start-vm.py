#!/usr/bin/env python3
"""Run the 0.9.9-6 beta 1 kernel, boot image and CLI in an isolated hibernation test.
This is a minimal synthetic guest, not a desktop benchmark. See docs/FAST-START-VM.md.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

REPO = "jonathanwenell/monet-amd"
KERNEL = "7.3.9-ogc1.1.fc45.x86_64"
BASE = f"usr/lib/modules/{KERNEL}/"
# Published OCI manifest sha256:c0dee2a741884e6ee65fbfef7d9c0afc7cd15a05d8882e38741437c4a62ca94e.
LAYERS = {
    "2b9eb75c05c38b859a402c51ade686bca95ccad00d5a320413f6d8d765877d38": [BASE + "vmlinuz"],
    "d17e42674c4c04ca89ee7465a5d22acd51aa329b8e4723fe77872b180dfe2c68":
        [BASE + "initramfs.img", "usr/bin/monet", "usr/lib/os-release"],
}
FILES = {
    "vmlinuz": "6b02d2ff62cacdea186251c09cdf1a93c8bf0247ad533f04b1a0695c67a5f605",
    "initramfs.img": "dc0e1d68b8d9cfe4f0f5d0dd90a091c54a403921d07364a1653005aa7b64b459",
    "monet": "df481ea2444360ca74762a6e731494b9fe4129dffa18b8b51e6fdf59528f5cd5",
    "os-release": "63a3ed33ed4397c4858ada0b4373adb948f66265fc9ca14d5351860b76081db3",
    "busybox": "7ae95c260622412ceba6eb9f45d68f616cdc091a1d71d6c0a08b5875bb2c31dd",
}
BUSYBOX = "https://deb.debian.org/debian/pool/main/b/busybox/busybox-static_1.37.0-6+b9_amd64.deb"
DEB_SHA = "598a3fd92bdafc34cd81196b2952ad36e910e47a4ecf162f8ce5e8e262598e53"
# Only copied into the private ext4 image. The host never invokes these commands.
INIT = r'''#!/bin/busybox sh
[ "$$" = 1 ] || exit 1
export PATH=/bin:/usr/bin
/bin/busybox --install -s /bin
exec </dev/console >/dev/console 2>&1
fail() { echo "PROBE FAIL $*"; poweroff -f; sleep 6; }
[ "$(cat /sys/block/vda/serial)" = "monet-lab-swap" ] || fail "No test swap"
[ -f /sys/kernel/security/lockdown ] || mount -t securityfs securityfs /sys/kernel/security
echo "PROBE KERNEL $(uname -r) lockdown=$(cat /sys/kernel/security/lockdown) state=$(cat /sys/power/state)"
id=$(cat /proc/sys/kernel/random/boot_id)
case " $(cat /proc/cmdline) " in
 *" lab=restore "*) fail "Unexpected fresh boot instead of resume" ;;
esac
monet --version || fail "CLI"
echo "PROBE READY $id"
case " $(cat /sys/power/state) " in
 *" disk "*) ;;
 *) echo "PROBE UNAVAILABLE"; poweroff -f; sleep 6; exit 1 ;;
esac
swapon /dev/vda || fail "Cannot activate lab swap"
mount -t tmpfs -o size=32M tmpfs /tmp || fail "No tmpfs"
dd if=/dev/urandom of=/tmp/sample bs=1M count=8 2>/dev/null || fail "Sample"
sha256sum /tmp/sample > /tmp/verify || fail "Checksum"
echo "PROBE SAVE $id $(cat /tmp/verify)"
echo shutdown > /sys/power/disk || fail "No shutdown mode"
sync
echo disk > /sys/power/state || fail "Hibernate refused"
[ "$id" = "$(cat /proc/sys/kernel/random/boot_id)" ] || fail "Boot ID changed"
sha256sum -c /tmp/verify || fail "Sample changed"
monet --version || fail "Restored CLI"
echo "PROBE RESTORED $id"
poweroff -f
sleep 6
'''


def verify(file, expected):
    with file.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"{file.name} does not match the pinned release")


def fetch(request, target, digest):
    with urllib.request.urlopen(request, timeout=120) as source, target.open("xb") as dest:
        shutil.copyfileobj(source, dest, length=1024 * 1024)
    verify(target, digest)


def components(cache):
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as temp:
        temp = Path(temp)
        for digest, paths in LAYERS.items():
            if all((cache / Path(name).name).exists() for name in paths):
                continue
            print("Fetching verified Monet layer", digest[:12], flush=True)
            token_url = f"https://ghcr.io/token?service=ghcr.io&scope=repository:{REPO}:pull"
            with urllib.request.urlopen(token_url, timeout=30) as reply:
                token = json.load(reply)["token"]
            blob = urllib.request.Request(f"https://ghcr.io/v2/{REPO}/blobs/sha256:{digest}",
                                          headers={"Authorization": "Bearer " + token})
            fetch(blob, temp / digest, digest)
            with tarfile.open(temp / digest, "r:gz") as layer:
                for name in paths:
                    member = layer.getmember(name)
                    if not member.isfile():
                        raise ValueError(name)
                    file = temp / Path(name).name
                    with layer.extractfile(member) as src, file.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    verify(file, FILES[file.name])
                    file.replace(cache / file.name)
        if not (cache / "busybox").exists():
            fetch(BUSYBOX, temp / "busybox.deb", DEB_SHA)
            data = subprocess.check_output(["ar", "p", temp / "busybox.deb", "data.tar.xz"])
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as archive:
                file = temp / "busybox"
                file.write_bytes(archive.extractfile("./usr/bin/busybox").read())
                verify(file, FILES["busybox"])
                file.replace(cache / "busybox")
    for name, digest in FILES.items():
        verify(cache / name, digest)


def provision(folder, cache):
    root = folder / "test-root"
    for name in ("bin", "sbin", "usr/lib", "usr/bin", "etc", "dev", "sys", "proc", "tmp", "run", "var", "root"):
        (root / name).mkdir(parents=True)
    for name, target in (("busybox", "bin/busybox"), ("monet", "usr/bin/monet"), ("os-release", "usr/lib/os-release")):
        shutil.copyfile(cache / name, root / target)
        (root / target).chmod(0o644 if name == "os-release" else 0o755)
    (root / "etc/os-release").symlink_to("../usr/lib/os-release")
    (root / "bin/sh").symlink_to("busybox")
    (root / "sbin/init").write_text(INIT)
    (root / "sbin/init").chmod(0o755)
    for name, size in (("root.raw", 256), ("swap.raw", 3072)):
        with (folder / name).open("xb") as file:
            file.truncate(size << 20)
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-d", "test-root", "root.raw"], cwd=folder, check=True)
    # A sparse host file is a full virtual block device in QEMU.
    subprocess.run(["mkswap", "swap.raw"], cwd=folder, check=True)


def firmware(folder, cache, ovmf):
    if not ovmf:
        return ["-machine", "pc"]
    def run(*cmd):
        subprocess.run(cmd, check=True, cwd=folder)
    # The published kernel was digest-checked first. Enroll its public signer
    # only in this VM's newly generated OVMF variables file.
    run("sbattach", "--detach", "kernel.p7", cache / "vmlinuz")
    run("openssl", "pkcs7", "-inform", "der", "-in", "kernel.p7", "-print_certs", "-out", "ublue.pem")
    run("sbverify", "--cert", "ublue.pem", cache / "vmlinuz")
    run("virt-fw-vars", "-i", ovmf / "OVMF_VARS_4M.fd", "--enroll-redhat", "--add-db",
        "56ac7667-f1ae-4fc6-88ab-a3a1c8b53112", "ublue.pem", "--secure-boot", "-o", "uefi.fd")
    shutil.copyfile(ovmf / "OVMF_CODE_4M.secboot.fd", folder / "firmware.fd")
    return ["-machine", "q35,smm=on", "-global", "driver=cfi.pflash01,property=secure,value=on",
            "-drive", "if=pflash,format=raw,unit=0,readonly=on,file=firmware.fd",
            "-drive", "if=pflash,format=raw,unit=1,file=uefi.fd"]


def boot(folder, cache, machine, accel, phase, integrity):
    cmdline = ("console=ttyS0,115200 panic=1 init=/sbin/init root=/dev/vdb rootfstype=ext4 rw "
               "resume=/dev/vda rd.plymouth=0 rd.shell=0 rd.emergency=poweroff lab=" + phase)
    if integrity:
        cmdline += " lockdown=integrity"
    cmd = ["qemu-system-x86_64", *machine, "-accel", accel, "-cpu", "host" if accel == "kvm" else "max",
           "-smp", "2", "-m", "2560", "-nic", "none", "-no-reboot", "-nodefaults", "-display", "none",
           "-serial", "stdio", "-monitor", "none", "-kernel", cache / "vmlinuz", "-initrd", cache / "initramfs.img",
           "-append", cmdline, "-drive", "file=swap.raw,format=raw,if=none,id=swap",
           "-device", "virtio-blk-pci,drive=swap,serial=monet-lab-swap",
           "-drive", "file=root.raw,format=raw,if=none,id=root", "-device", "virtio-blk-pci,drive=root,serial=monet-lab-root",
           "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny"]
    print(f"Starting {phase} guest with {accel}", flush=True)
    started = time.monotonic()
    stamps = {}
    raw = bytearray()
    with (folder / (phase + ".log")).open("xb") as log, selectors.DefaultSelector() as mux, \
            subprocess.Popen(cmd, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT) as vm:
        try:
            mux.register(vm.stdout, selectors.EVENT_READ)
            pending = b""
            while time.monotonic() - started < 420:
                if not mux.select(timeout=1):
                    continue
                chunk = os.read(vm.stdout.fileno(), 65536)
                if not chunk:
                    break
                log.write(chunk)
                log.flush()
                raw.extend(chunk)
                lines = (pending + chunk).split(b"\n")
                pending = lines.pop()
                for line in lines:
                    match = re.search(rb"PROBE (\w+)", line)
                    if match:
                        stamps[match[1].decode()] = round(time.monotonic() - started, 3)
                        print(line[match.start():].strip().decode(errors="replace"), flush=True)
            else:
                raise TimeoutError(phase)
            if vm.wait(timeout=10) != 0:
                raise RuntimeError(f"QEMU failed, see {phase}.log")
        finally:
            if vm.poll() is None:
                vm.kill()
                vm.wait()
    return raw.decode(errors="replace"), stamps


def check(log, secured):
    if "PROBE FAIL" in log or "monet 0.9.9-6" not in log:
        raise ValueError("Guest failed to run Monet")
    if secured and "Secure boot enabled" not in log:
        raise ValueError("Secure Boot was not confirmed")


def measure(options):
    cache = options.cache.resolve()
    components(cache)
    folder = options.output.resolve()
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    accel = "kvm" if os.access("/dev/kvm", os.R_OK | os.W_OK) and not options.tcg else "tcg"
    ovmf = options.ovmf.resolve() if options.ovmf else None
    machine = firmware(folder, cache, ovmf)
    provision(folder, cache)
    cold, stamps = boot(folder, cache, machine, accel, "cold", options.integrity)
    check(cold, bool(ovmf))
    ready = re.search(r"PROBE READY ([0-9a-f-]{36})", cold)
    policy = re.search(r"PROBE KERNEL [^\r\n]+", cold)
    if not ready or not policy or "PROBE KERNEL " + KERNEL not in policy[0]:
        raise ValueError("Cold boot failed")
    key = ready[1]
    result = dict(guest="Monet 0.9.9-6 beta 1 minimal test root", kernel=KERNEL,
                  acceleration=accel, secure_boot=bool(ovmf), boot_id=key, cold_seconds=stamps["READY"],
                  policy=policy[0])
    result["module_key_rejections"] = cold.count("Loading of module with unavailable key is rejected")
    if result["module_key_rejections"]:
        print("Some kernel modules were rejected. Inspect cold.log before drawing hardware conclusions.")
    if options.integrity and "[integrity]" not in result["policy"]:
        raise ValueError("Kernel integrity lockdown was not confirmed")
    if "PROBE UNAVAILABLE" in cold:
        result["result"] = "disk hibernation unavailable"
    else:
        if options.integrity or "PROBE SAVE " + key not in cold:
            raise ValueError("Unexpected policy or no hibernation request")
        with (folder / "swap.raw").open("rb") as swap:
            if not swap.read(4096).endswith(b"S1SUSPEND\0"):
                raise ValueError("Hibernation image missing")
        result["allocated_swap_mib"] = round((folder / "swap.raw").stat().st_blocks / 2048, 1)
        restored, stamps = boot(folder, cache, machine, accel, "restore", False)
        check(restored, bool(ovmf))
        if ("PROBE RESTORED " + key not in restored or "/tmp/sample: OK" not in restored
                or "PROBE READY" in restored):
            raise ValueError("Original boot ID and sample were not restored")
        result.update(result="restored with original boot ID and verified sample", resume_seconds=stamps["RESTORED"])
    (folder / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for the two disposable disks and logs")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/monet/fast-start-vm-beta1")
    parser.add_argument("--ovmf", type=Path, help="OVMF directory for the private Secure Boot test")
    parser.add_argument("--integrity", action="store_true", help="request kernel integrity lockdown")
    parser.add_argument("--tcg", action="store_true", help="use emulation even if KVM is available")
    if os.getuid() == 0:
        parser.error("Run as a regular user")
    os.umask(0o077)
    os.environ["PATH"] = os.environ.get("PATH", "") + ":/usr/sbin:/sbin"
    try:
        measure(parser.parse_args())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"VM test stopped: {error}")
