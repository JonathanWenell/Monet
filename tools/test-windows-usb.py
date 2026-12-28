#!/usr/bin/env python3
"""Capture a Windows USB cold boot for manual inspection on Linux with KVM and QEMU.

Provide a raw USB image, a new output directory and a matched OVMF code/vars pair.
The guest has no network or installation target. No keys are sent. Exit zero means
the capture completed without a detected I/O problem. Inspect the screenshots for
the Windows Setup language dialog. Even a clean I/O log can accompany Recovery.
"""

import argparse
import json
import os
import select
import shutil
import stat
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image

EARLY_BYTES = 10 * 1024**2


def regular(path):
    # Check before opening for I/O. Pass the pinned inode to QEMU, never a user
    # path interpreted as drive options, a block device or a symlink.
    fd = os.open(path, os.O_PATH | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not info.st_size:
            raise ValueError(f"Expected a nonempty regular file at {path}")
        return open(f"/proc/self/fd/{fd}", "rb")
    finally:
        os.close(fd)


def command(image_fd):
    return ["qemu-system-x86_64", "-no-user-config", "-nodefaults",
            "-machine", "q35,smm=on,accel=kvm", "-cpu", "host", "-smp", "2", "-m", "4096",
            "-display", "none", "-device", "VGA,edid=on,xres=1280,yres=800,vgamem_mb=64",
            "-nic", "none", "-global", "driver=cfi.pflash01,property=secure,value=on",
            "-drive", "if=pflash,unit=0,format=raw,readonly=on,file=code.fd",
            "-drive", "if=pflash,unit=1,format=raw,file=vars.fd",
            "-device", "qemu-xhci",
            "-drive", f"if=none,id=stick,format=raw,readonly=on,file=/proc/self/fd/{image_fd},cache=none,aio=native",
            "-device", "usb-storage,drive=stick,removable=on,bootindex=1", "-device", "usb-kbd",
            "-qmp", "stdio", "-no-reboot",
            "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny"]


class Monitor:
    def __init__(self, process):
        self.process = process
        self.pending = b""
        self.request()
        self.request("qmp_capabilities")

    def request(self, action=None, **args):
        pipe = self.process.stdout
        deadline = time.monotonic() + 5
        if action:
            msg = {"execute": action, "arguments": args}
            self.process.stdin.write(json.dumps(msg).encode() + b"\n")
            self.process.stdin.flush()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or len(self.pending) > 1024**2:
                raise TimeoutError(f"Missing or oversized QMP response to {action or 'startup'}")
            if b"\n" not in self.pending:
                if not select.select([pipe], [], [], remaining)[0]:
                    raise TimeoutError(f"QMP timed out during {action or 'startup'}")
                chunk = os.read(pipe.fileno(), 65536)
                if not chunk:
                    raise RuntimeError("QEMU exited early. Check qemu.log and the last screenshot.")
                self.pending += chunk
                continue
            line, _, self.pending = self.pending.partition(b"\n")
            reply = json.loads(line)
            if "event" in reply:
                continue
            key = "return" if action else "QMP"
            if key not in reply:
                raise RuntimeError(f"Unexpected QMP response: {reply}")
            return reply[key]


def observe(request, work, output, seconds):
    start = time.monotonic()
    shots = iter([8, 20, 36])
    due = next(shots)
    with (output / "usb-boot.tsv").open("w", buffering=1) as log:
        print("seconds\tread_bytes\tread_ops\tread_ms\tfailed_reads", file=log)
        while True:
            disks = request("query-blockstats")
            stats = next((d["stats"] for d in disks if d.get("device") == "stick"), None)
            if stats is None:
                raise RuntimeError("Missing USB disk statistics")
            elapsed = time.monotonic() - start
            read = stats["rd_bytes"]
            failed = stats["failed_rd_operations"]
            print(f"{elapsed:.2f}", read, stats["rd_operations"], round(stats["rd_total_time_ns"] / 1e6),
                  failed, sep="\t", file=log)
            final = failed or elapsed >= seconds
            if final or elapsed >= due:
                name = "final" if final else f"{due}s"
                request("screendump", filename="frame.ppm")
                with Image.open(work / "frame.ppm") as frame:
                    frame.save(output / f"{name}.png")
                if failed or (final and read < EARLY_BYTES):
                    raise RuntimeError(f"USB progress stopped at {read} bytes with {failed} failed reads")
                if final:
                    return
                if due == 20 and read < EARLY_BYTES:
                    print("Slow early USB reads. Check 20s.png and usb-boot.tsv for stalls.", flush=True)
                due = next(shots, seconds)
            # Match vm-test.py. Sparse monitoring can itself stall early virtual
            # USB transfers for several seconds without a failed read.
            time.sleep(min(0.25 if read < EARLY_BYTES else 1, seconds - elapsed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ovmf-code", type=Path, required=True)
    parser.add_argument("--ovmf-vars", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    if not 30 <= args.seconds <= 180:
        parser.error("--seconds must be between 30 and 180")
    with regular(args.image) as image:
        args.output.mkdir(mode=0o700)
        with tempfile.TemporaryDirectory(dir=args.output) as tmp:
            work = Path(tmp)
            for path, dest in [(args.ovmf_code, "code.fd"), (args.ovmf_vars, "vars.fd")]:
                with regular(path) as source, (work / dest).open("wb") as target:
                    if os.fstat(source.fileno()).st_size > 16 * 1024**2:
                        raise ValueError(f"Unexpected firmware size at {path}")
                    shutil.copyfileobj(source, target)
            with (args.output / "qemu.log").open("wb") as log, subprocess.Popen(
                command(image.fileno()), cwd=work, pass_fds=(image.fileno(),),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
            ) as vm:
                try:
                    observe(Monitor(vm).request, work, args.output, args.seconds)
                finally:
                    vm.terminate()
                    try:
                        vm.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        vm.kill()
    print(f"Capture only. Inspect {args.output}/final.png manually for the Windows Setup language dialog.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        raise SystemExit(str(error))
