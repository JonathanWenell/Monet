"""Read-only checks shared by Settings and the Windows USB image builder."""
import os
from pathlib import Path
import re
import stat
import subprocess

UNIT = "monet-windows-usb.service"


def work_dir():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "monet/windows-usb"


def identity(image):
    # Btrfs assigns a new device number to a subvolume at mount time. Bind
    # the file to the filesystem ID instead, retaining the exact inode,
    # nanosecond change time and size. Read both IDs from the same handle.
    fd = os.dup(image) if isinstance(image, int) else os.open(image, os.O_PATH | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not info.st_size:
            return None
        revision = f"{info.st_dev}:{info.st_ino}:{info.st_ctime_ns}:{info.st_size}"
        fsid = os.fstatvfs(fd).f_fsid
        return {"revision": revision, "filesystem": str(fsid) if fsid else ""}
    finally:
        os.close(fd)


def matches(receipt, current):
    if not current or not isinstance(receipt, dict) or not isinstance(receipt.get("edition"), str):
        return False
    saved = receipt.get("revision")
    if not isinstance(saved, str) or not re.fullmatch(r"[0-9]+:[0-9]+:[0-9]+:[0-9]+", saved):
        return False
    if not receipt.get("filesystem"):
        # A legacy receipt has no independent way to identify a remount.
        return receipt.get("filesystem", "") == "" and saved == current["revision"]
    return (receipt["filesystem"] == current["filesystem"]
            and saved.partition(":")[2] == current["revision"].partition(":")[2])


def progress(work):
    try:
        with os.fdopen(os.open(work / "progress", os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
            if stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return stream.read(1024).decode("utf-8", "replace").strip().split("\t")
    except FileNotFoundError:
        pass
    return [""]


def active():
    # A missing transient unit reports "inactive". A missing bus, timed-out
    # query or unrecognized state must never grant permission to start a job.
    result = subprocess.run(["systemctl", "--user", "show", UNIT, "--property=ActiveState", "--value"],
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=3, check=True)
    state = result.stdout.strip()
    if state in (b"inactive", b"failed"):
        return False
    if state in (b"active", b"activating", b"reloading", b"deactivating", b"refreshing"):
        return True
    raise ValueError("Unknown Windows USB job state")


def job(work):
    if not active():
        return {"state": "idle"}
    fields = progress(work)
    if not fields[0]:
        return {"state": "working"}
    percent = int(fields[0]) if re.fullmatch(r"[0-9]{1,3}", fields[0]) else 0
    info = {"state": "working", "percent": min(percent, 100)}
    if (len(fields) == 3 and fields[1] == "Download paused at %1%. Retrying automatically…"
            and re.fullmatch(r"[0-9]{1,2}", fields[2])):
        info["retryPercent"] = int(fields[2])
    return info
