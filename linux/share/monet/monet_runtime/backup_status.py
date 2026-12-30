"""Account-local backup state shared by Settings and the scheduled copy."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat


def cache_filtered(snapshot):
    """The hourly job records both Btrfs UUIDs only after filtering the draft."""
    try:
        marker = os.getxattr(snapshot, "user.monet.cache-filtered", follow_symlinks=False)
    except OSError:
        return False  # Older versions predate the filter.
    return len(marker) == 32 and bytes(16) not in (marker[:16], marker[16:])


def preferences(path, *, strict=False):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError("Invalid backup record")
            data = json.loads(source.read(65536))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as error:
        if strict:
            raise ValueError("Unreadable backup record") from error
        return {}
    if not isinstance(data, dict):
        if strict:
            raise ValueError("Invalid backup record")
        return {}
    for key in ("drive", "label", "error"):
        if data.get(key) is not None and not isinstance(data[key], str):
            if strict:
                raise ValueError("Invalid backup field")
            data.pop(key)
    for key in ("last", "reminded", "pid", "percent"):
        if data.get(key) is not None and (type(data[key]) is not int or data[key] < 0):
            if strict:
                raise ValueError("Invalid backup field")
            data.pop(key)
    return data


@contextmanager
def writer(path):
    """Reserve the destination before mounting. Keep the lock across atomic status replacements."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path.with_suffix(".lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("Invalid backup lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def active(path):
    try:
        fd = os.open(path.with_suffix(".lock"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


def progress(path=None):
    """Read only the small local record. A PID may already belong to another application."""
    if path is None:
        path = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "monet/backup.json"
    prefs = preferences(path)
    busy = active(path)
    percent = prefs.get("percent")
    return {"copying": busy, "interrupted": bool(prefs.get("pid")) and not busy,
            "percent": min(100, max(0, percent)) if type(percent) is int else 0,
            "error": prefs.get("error", ""), "last": prefs.get("last"), "drive": prefs.get("drive"),
            "label": prefs.get("label", "")}
