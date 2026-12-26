#!/usr/bin/env python3
"""Account preview only. Let beta 3 reopen its own disk review after a failed export.

The original helper already supports reviewing unallocated space, but only
when the status is "not-found". Never run an account copy of the installer
as root. The only administrator operation here is an exact status change
under the installed preparer's lock. Setup still needs separate approval.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys


HELPER = Path("/usr/libexec/monet-prepare-windows")
ORIGINAL = "d5de713525d538742d6a4e91a1bd6dc4282b5a2458194c37ceb8be5af395d6a9"
STATE = Path("/var/lib/monet")
STATUS = STATE / "windows-setup"
PROGRESS = Path("/run/monet/windows-progress")
LOCK = Path("/run/monet/windows-setup.lock")


def eligible():
    if hashlib.sha256(HELPER.read_bytes()).hexdigest() != ORIGINAL:
        return False
    if STATUS.is_symlink() or STATUS.read_bytes() != b"no-space":
        return False
    if any((STATE / name).exists() for name in (
            "windows-partitions.json", "windows-space.json", "windows-reserved-mib", "windows-setup-mib",
            "windows-staging.json", "windows-media-limit")):
        return False
    if PROGRESS.exists() and not PROGRESS.read_text().startswith(
            "0\tThe Windows image and drivers exceed the space saved for setup files."):
        return False
    review = json.loads(subprocess.check_output([str(HELPER), "--inspect-space"], timeout=8))
    return review.get("state") == "available" and review.get("setupGiB") == 10


def reset():
    if not eligible():
        return False
    # No shell, user-controlled file paths, or writable scripts in the
    # authenticated command. Match the entire marker including any newlines.
    result = subprocess.run(["/usr/bin/pkexec", "/usr/bin/flock", "-n", str(LOCK),
                             "/usr/bin/sed", "-z", "-i", "s/^no-space$/not-found/", str(STATUS)])
    return result.returncode == 0 and STATUS.read_bytes() == b"not-found"


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--check"]:
            sys.exit(0 if eligible() else 1)
        if sys.argv[1:] == ["--reset"]:
            sys.exit(0 if reset() else 1)
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit(1)
    sys.exit(2)
