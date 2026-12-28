"""Prepare and repair a single-volume Setup stick. No raw device writes.

The signed-in account handles the download and file copies. Only monet-quick
can request a reset, and only after staging the complete verified payload.
"""
from collections import namedtuple
import contextlib
import errno
import fcntl
import gettext
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import tempfile
import time
import uuid

from .control_jobs import Problem, atomic_json

_ = gettext.translation("monet", localedir=Path(__file__).resolve().parents[2] / "locale",
                        fallback=True).gettext


def tr(text, *values):
    message = _(text)
    for index, value in reversed(list(enumerate(values, 1))):
        message = message.replace(f"%{index}", str(value))
    return message


# Publish the removable boot entry last. Never extract archive paths onto a drive.
FILES = ("LiveOS/squashfs.img", "images/pxeboot/initrd.img", "images/pxeboot/vmlinuz",
         "EFI/BOOT/grub.cfg", "EFI/BOOT/mmx64.efi", "EFI/BOOT/grubx64.efi", "EFI/BOOT/BOOTX64.EFI")
BLOCK = 1024 * 1024
STAGING_RESERVE = 32 * BLOCK
API = "https://api.github.com/repos/JonathanWenell/Monet/releases?per_page=10"
DOWNLOAD = "https://github.com/JonathanWenell/Monet/releases/download"
TAG = re.compile(r"v(\d+\.\d+\.\d+(?:-\d+)?)(?:-beta\.([1-9]\d{0,5}))?")
READ_ERROR = tr("The USB stick failed verification. Reconnect it directly to the PC and choose Check & repair. If it fails again, use another stick.")
# Retry name lookup, connection, timeout and interrupted transfer errors.
# A local write failure or certificate error must end the attempt immediately.
INTERRUPTED_CURL = {16, 18, 28, 56, 92}
RETRYABLE_CURL = INTERRUPTED_CURL | {5, 6, 7, 52, 55}
RETRYABLE_HTTP = {408, 425, 429, 500, 502, 503, 504}
RETRY_DELAYS = (1, 2, 4, 8)


def select_release(releases, build):
    """Use published assets only. Never silently put a beta on a stable user's stick."""
    choices = []
    for release in releases if isinstance(releases, list) else ():
        if not isinstance(release, dict) or release.get("draft") is not False:
            continue
        tag = release.get("tag_name")
        match = TAG.fullmatch(tag) if isinstance(tag, str) else None
        if not match or release.get("prerelease") is not bool(match[2]):
            continue
        version, beta = match.groups()
        if beta and (not build.get("beta") or int(beta) < build["beta"]):
            continue
        if build.get("beta") and version != build.get("version"):
            continue
        parts = tuple(map(int, re.split(r"[.-]", version)))
        order = (parts, int(beta or 1000000))
        if parts < (0, 9, 9, 5):
            continue
        choices.append((order, release, tag, f"Monet-{version}-Setup.iso"))
    if choices:
        _, release, tag, name = max(choices, key=lambda entry: entry[0])
        assets = release.get("assets")
        assets = [a for a in assets if isinstance(a, dict) and a.get("name") == name] if isinstance(assets, list) else []
        if len(assets) == 1:
            asset = assets[0]
            digest, size = asset.get("digest"), asset.get("size")
            if (asset.get("state") == "uploaded" and type(size) is int and 0 < size < 2_000_000_000
                    and isinstance(digest, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
                return tag, name, size, digest[7:]
    raise Problem(tr("No compatible Monet Setup download is available for this version. The stick is unchanged."))


def fetch(url, limit, output=None, progress=None, *, verify=None, retrying=None):
    """Fetch metadata or stage one asset. verify returns the payload or None on a checksum mismatch."""
    command = ["curl", "-q", "--fail", "--silent", "--location", "--proto", "=https",
               "--proto-redir", "=https", "--connect-timeout", "10"]
    if output is None:
        return subprocess.run([*command, "--retry", "2", "--max-filesize", str(limit), "--max-time", "20", url],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=45, check=True).stdout

    # The caller has locked a private file for this exact asset. A resumed
    # response still has to pass the same checksum as a fresh download.
    deadline = time.monotonic() + 1800
    # Budget one restart independently of transient failures. A connection
    # loss during that fresh transfer can still resume from its new offset.
    restarted = False
    retries = 0
    while True:
        remaining = int(deadline - time.monotonic())
        if remaining <= 0:
            raise subprocess.TimeoutExpired(command, 1800)
        offset = output.seek(0, os.SEEK_END)
        resume = ["--continue-at", str(offset)] if offset else []
        # --fail gives the same exit code for a busy server and a rejected
        # range. Keep the final HTTP status separate from the ISO bytes.
        args = [*command, *resume, "--max-filesize", str(limit - offset), "--max-time", str(remaining),
                "--speed-limit", "1024", "--speed-time", "45", "--write-out", "%{stderr}%{response_code}", url]
        with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.PIPE) as child:
            try:
                while child.poll() is None:
                    try:
                        child.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        if time.monotonic() >= deadline:
                            raise
                        if progress:
                            progress(os.fstat(output.fileno()).st_size)
            finally:
                if child.poll() is None:
                    child.kill()
            status = child.stderr.read(64).strip()
            http = int(status) if len(status) == 3 and status.isdigit() else 0
        size = os.fstat(output.fileno()).st_size
        code = child.returncode
        # curl can report a 416 as a successful, already finished transfer.
        # We know the required size, so a short file still needs a fresh copy.
        rejected = code in (33, 63) or (http == 416 and code in (0, 22))
        # A connection can drop after the last byte but before curl sees
        # the end of the response. Apply the same full checksum as a retry
        # would, without asking the user to start Setup a second time.
        late_disconnect = (verify is not None and code in INTERRUPTED_CURL
                           and http == (206 if offset else 200))
        if size == limit and not rejected and (code == 0 or late_disconnect):
            if verify is None:
                return
            output.seek(0)
            payload = verify(output)
            if payload or not offset or restarted:
                return payload
            rejected = True
        if rejected and offset and not restarted:
            restarted = True
            output.truncate(0)
            if progress:
                progress(0)
            continue
        transient = code in RETRYABLE_CURL or (code == 22 and http in RETRYABLE_HTTP)
        if rejected or size >= limit or (code and not transient):
            break
        # Keep the short retry limit when nothing has arrived. Give a partly
        # downloaded image more time to ride out a temporary disconnection.
        if retries >= (len(RETRY_DELAYS) if size else 2):
            break
        if retrying:
            retrying(size)
        delay = RETRY_DELAYS[retries]
        if delay >= remaining:
            raise subprocess.TimeoutExpired(command, 1800)
        time.sleep(delay)
        retries += 1
    raise OSError("Incomplete Monet Setup download")


def release_info(cache, build):
    # A previous successful online lookup allows a second stick offline. Never
    # trust a checksum supplied alongside an arbitrary ISO in Downloads.
    metadata = cache / "releases.json"
    try:
        releases = json.loads(fetch(API, 2 * BLOCK))
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
        try:
            fd = os.open(metadata, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as source:
                info = os.fstat(fd)
                if (not stat.S_ISREG(info.st_mode) or info.st_size > 2 * BLOCK
                        or not -300 <= time.time() - info.st_mtime <= 7 * 86400):
                    raise ValueError()
                releases = json.loads(source.read(2 * BLOCK + 1))
        except (ValueError, OSError, RecursionError):
            raise Problem(tr("Connect to the internet to check Monet Setup and try again. The stick is unchanged.")) from None
    else:
        selected = select_release(releases, build)
        # A cache write failure must not invalidate a successful online
        # check. The staging space check below still runs before any write.
        with contextlib.suppress(OSError):
            atomic_json(metadata, releases)
        return selected
    return select_release(releases, build)


def digest(stream, block=BLOCK, *, copy_to=None, progress=None, prefix=None):
    check = prefix if prefix is not None else hashlib.sha256()
    done = stream.tell() if prefix is not None else 0
    while chunk := stream.read(block):
        if copy_to is not None:
            copy_to.write(chunk)
        check.update(chunk)
        done += len(chunk)
        if progress is not None:
            progress(done)
    return check.hexdigest()


def file_progress(report, message, size):
    """Keep long flash transfers visible without writing a status file per block."""
    if size < 8 * BLOCK:
        return None
    last, next_update = 0, 0

    def update(done):
        nonlocal last, next_update
        percent = done * 100 // size
        # Completion still requires a successful flush and verification.
        if last < percent < 100 and time.monotonic() >= next_update:
            report(f"{message} {percent}%")
            last, next_update = percent, time.monotonic() + .5

    return update


def iso_region(fd, size, name):
    """Find a contiguous Monet ISO file using the Windows maker's ISO9660 layout.

    Only probe fixed names and bounded offsets. Leave other layouts to 7z.
    """
    sector = 2048
    header = os.pread(fd, sector, 16 * sector)
    if header[:7] != b"\x01CD001\x01" or header[128:132] != b"\x00\x08\x08\x00":
        return None
    limit = sector * int.from_bytes(header[80:84], "little")
    if limit > size or header[84:88] != header[80:84][::-1]:
        return None
    record = header[156:190]
    parts = name.upper().encode("ascii").split(b"/")
    parts[-1] += b";1" if b"." in parts[-1] else b".;1"
    for component in [*parts, None]:
        directory = component is not None
        if (len(record) < 34 or record[1] or record[25] != (2 if directory else 0)
                or record[26:28] != b"\0\0" or record[6:10] != record[2:6][::-1]
                or record[14:18] != record[10:14][::-1]):
            return None
        start = sector * int.from_bytes(record[2:6], "little")
        length = int.from_bytes(record[10:14], "little")
        if start < 17 * sector or not length or start + length > limit:
            return None
        if not directory:
            return start, length
        if length > 65536:
            return None
        data = os.pread(fd, length, start)
        if len(data) != length:
            return None
        record = None
        for offset in range(0, length, sector):
            block = data[offset:offset + sector]
            while block and block[0]:
                entry = block[:block[0]]
                if len(entry) != block[0] or len(entry) < 34 or 33 + entry[32] > len(entry):
                    return None
                if entry[33:33 + entry[32]] == component:
                    if record is not None:
                        return None
                    record = entry
                block = block[len(entry):]
        if record is None:
            return None


def image_checksums(iso, regions):
    """Hash the whole ISO and its large files from the same bytes in one pass."""
    if not regions:
        return digest(iso), {}
    from concurrent.futures import ThreadPoolExecutor
    image = hashlib.sha256()
    members = {name: hashlib.sha256() for name in regions}
    position = 0
    # One outstanding block at most. Keep file hashes provisional until the
    # full, published checksum matches. No extractor or clone runs before it.
    with ThreadPoolExecutor(max_workers=1) as worker:
        pending = None
        while chunk := iso.read(BLOCK):
            if pending:
                pending.result()
            pending = worker.submit(image.update, chunk)
            for name, (start, length) in regions.items():
                left = max(0, start - position)
                right = min(len(chunk), start + length - position)
                if left < right:
                    members[name].update(memoryview(chunk)[left:right])
            position += len(chunk)
        if pending:
            pending.result()
    return image.hexdigest(), {name: value.hexdigest() for name, value in members.items()}


def clone_member(fd, region, block, output):
    """Share the ISO's blocks on Btrfs. The copy survives changes to the ISO."""
    start, length = region
    # Range clones need whole filesystem blocks. Trim any ISO padding before
    # the file is exposed to the writer.
    aligned = (length + block - 1) // block * block
    try:
        fcntl.ioctl(output.fileno(), fcntl.FICLONERANGE, struct.pack("=qQQQ", fd, start, aligned, 0))
    except OSError:
        # A different filesystem, unsupported volume or unaligned extent.
        output.truncate(0)
        return 0
    if os.fstat(output.fileno()).st_size != aligned:
        raise OSError("Incomplete Setup file clone")
    output.truncate(length)
    return length


class StagingSpace(Problem):
    """A verified download can be retried after making room on the PC."""


def check_space(free, needed):
    missing = needed + STAGING_RESERVE - free
    if missing > 0:
        raise StagingSpace(tr("Free at least %1 MB on this PC and try again. The stick is unchanged.",
                              (missing + 999_999) // 1_000_000))


def extract(iso, outputs, size, expected, *, local=False, partial=None):
    """Keep the same open ISO from checksum through extraction, even across a rename."""
    fd = iso.fileno()
    target = outputs[FILES[0]].fileno()
    block = os.fstatvfs(target).f_frsize
    regions = {}
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size != size:
            return None
        if block and hasattr(fcntl, "FICLONERANGE") and before.st_dev == os.fstat(target).st_dev:
            for name in FILES:
                region = iso_region(fd, size, name)
                if region and region[0] % block == 0 and region[1] >= BLOCK:
                    regions[name] = region
        checksum, members = image_checksums(iso, regions)
    except OSError:
        if local:
            return None  # An unreadable Downloads file shouldn't hide a good cache.
        raise
    if checksum != expected or os.fstat(fd).st_ctime_ns != before.st_ctime_ns:
        return None
    cloned = {name: clone_member(fd, region, block, outputs[name]) for name, region in regions.items()}
    needed = size - sum(cloned.values())
    space = os.fstatvfs(target)
    missing = needed + STAGING_RESERVE - space.f_bavail * space.f_frsize
    # A verified local ISO makes a previous interrupted download redundant.
    # Only reclaim it early when that can cover the staging shortfall.
    if (missing > 0 and local and partial is not None and partial.name == f"Setup-{expected}.part"
            and os.fstat(fd).st_ctime_ns == before.st_ctime_ns
            and discard_part(partial, minimum=missing, below=size)):
        space = os.fstatvfs(target)  # Shared or still-open blocks may not have been freed.
    check_space(space.f_bavail * space.f_frsize, needed)
    hashes = {}
    for name, output in outputs.items():
        if cloned.get(name):
            hashes[name] = members[name]
            continue
        subprocess.run(["7z", "x", "-so", "-tiso", f"/proc/self/fd/{fd}", name], pass_fds=(fd,),
                       stdin=subprocess.DEVNULL, stdout=output, timeout=180, check=True)
        if not os.fstat(output.fileno()).st_size:
            raise Problem(tr("The Setup image is incomplete. The stick is unchanged."))
        output.seek(0)
        hashes[name] = digest(output)
        if name in members and hashes[name] != members[name]:
            raise OSError("Setup file differs from the verified ISO")
    menu = outputs["EFI/BOOT/grub.cfg"]
    menu.seek(0)
    config = menu.read(65536)
    if (b'set live_source="LABEL=MONETLIVE"' not in config or b'root=live:${live_source}' not in config
            or os.fstat(fd).st_ctime_ns != before.st_ctime_ns):
        raise Problem(tr("This image changed or needs an older USB layout. The stick is unchanged."))
    return hashes


def private_part(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
            and info.st_nlink == 1 and not info.st_mode & 0o077)


def cache_slots(cache):
    # A conflict at Setup.iso must survive later preparations, including
    # a new release. Once created, reuse one alternate slot across versions.
    return cache / "Setup-verified.iso", cache / "Setup.iso"


def discard_part(path, *, minimum=0, below=None):
    if not re.fullmatch(r"Setup-[a-f0-9]{64}\.part", path.name):
        return False
    # A curl process can briefly outlive its worker. Its stdout still
    # holds the original flock. Do not remove a file it's writing.
    with contextlib.suppress(OSError):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            info = os.fstat(fd)
            if (private_part(info) and minimum <= info.st_size and (below is None or info.st_size < below)
                    and same_revision(info, path.lstat())):
                path.unlink()
                return True
        finally:
            os.close(fd)
    return False


def discard_parts(cache, keep=None):
    """Keep at most the current image's unfinished download in our cache."""
    for path in cache.glob("Setup-*.part"):
        if path != keep:
            discard_part(path)


@contextlib.contextmanager
def locked_download(partial, size):
    fd = os.open(partial, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "r+b", buffering=0) as output:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem(tr("A Setup download is still running. Wait for it to finish and try again.")) from None
        info = os.fstat(fd)
        if not private_part(info) or not os.path.samestat(info, partial.lstat()):
            raise OSError("Unexpected Setup download file")
        fallback, primary = cache_slots(partial.parent)
        for cached in (fallback, primary):
            try:
                previous = cached.lstat()
                break
            except FileNotFoundError:
                previous = None
        try:
            yield output
            if not os.path.samestat(info, partial.lstat()) or not private_part(os.fstat(fd)):
                raise OSError("Setup download changed")
            # The payload is already staged. Leave the digest-named part for
            # retry if even the alternate slot is occupied or unavailable.
            if previous is None or (stat.S_ISREG(previous.st_mode) and previous.st_uid == os.getuid()
                                    and (cached != fallback or private_part(previous))):
                parent = os.open(partial.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    # A cache filesystem can also lack no-replace rename.
                    # Never fall back to an unconditional overwrite.
                    with contextlib.suppress(OSError):
                        published = publish_copy(parent, partial.name, cached.name, previous)
                        if not published and cached == primary and same_file(parent, partial.name, info):
                            publish_copy(parent, partial.name, fallback.name, None)
                finally:
                    os.close(parent)
        except (OSError, subprocess.SubprocessError, Problem) as exc:
            # Keep bytes across a network outage or a local extraction error.
            # An explicitly rejected image must never become a retry source.
            saved = os.fstat(fd).st_size
            if saved == 0 or saved > size or (saved == size and isinstance(exc, Problem)
                                               and not isinstance(exc, StagingSpace)):
                with contextlib.suppress(OSError):
                    if os.path.samestat(info, partial.lstat()):
                        partial.unlink()
            raise


def download(partial, outputs, release, report):
    """Resume only PC-side bytes. No device, selection or permission is saved."""
    tag, name, size, expected = release
    last = None

    def progress(done):
        nonlocal last
        amount = f"{done / 1e9:.2f} / {size / 1e9:.2f}"
        if amount != last:
            report(tr("Downloading Monet %1 · %2 GB…", tag[1:], amount))
            last = amount

    def verify(iso):
        report(tr("Verifying the download and preparing boot files…"))
        return extract(iso, outputs, size, expected)

    def retrying(done):
        report(tr("Download paused at %1%. Retrying automatically…", done * 100 // size))

    with locked_download(partial, size) as output:
        # A previous worker may have finished downloading but stopped while
        # extracting. Verify again before reuse. Never ask for an empty range.
        offset = os.fstat(output.fileno()).st_size
        if offset == size:
            if hashes := verify(output):
                return hashes
        if offset >= size:
            output.truncate(0)
            offset = 0
        check_space(shutil.disk_usage(partial.parent).free, size - offset)
        progress(offset)
        try:
            hashes = fetch(f"{DOWNLOAD}/{tag}/{name}", size, output, progress, verify=verify, retrying=retrying)
        except (OSError, subprocess.SubprocessError) as exc:
            saved = os.fstat(output.fileno()).st_size
            if 0 < saved < size:
                raise Problem(tr("Download interrupted at %1%. Check your connection and free space, then try again to resume. The stick is unchanged.",
                                 saved * 100 // size)) from exc
            raise
        if not hashes:
            raise Problem(tr("The download failed verification. Try again. The stick is unchanged."))
        return hashes


@contextlib.contextmanager
def prepare(build, downloads, report, cache=None):
    cache = cache or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "monet/setup-usb"
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    report(tr("Checking the latest Monet Setup…"))
    release = release_info(cache, build)
    tag, name, size, expected = release
    partial = cache / f"Setup-{expected}.part"
    discard_parts(cache, keep=partial)
    with contextlib.ExitStack() as stage:
        report(tr("Checking Monet %1 on this PC…", tag[1:]))
        try:
            # No named extraction tree to strand after SIGKILL or a reboot.
            # Keep each inode alive until both USB verification passes finish.
            outputs = {name: stage.enter_context(tempfile.TemporaryFile(dir=cache, buffering=0))
                       for name in FILES}
            for path in (*cache_slots(cache), downloads / ("Monet-" + tag[1:]) / name, downloads / name):
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
                except OSError:
                    continue
                try:
                    if not stat.S_ISREG(os.fstat(fd).st_mode):
                        continue
                    with os.fdopen(fd, "rb", closefd=False) as iso:
                        hashes = extract(iso, outputs, size, expected, local=True, partial=partial)
                finally:
                    os.close(fd)
                if hashes:
                    discard_parts(cache)
                    break
            else:
                hashes = download(partial, outputs, release, report)
        except (OSError, subprocess.SubprocessError) as exc:
            raise Problem(tr("Couldn’t prepare Monet Setup. Check the connection and free space, then try again. The stick is unchanged.")) from exc
        sources = {name: Path(f"/proc/self/fd/{output.fileno()}") for name, output in outputs.items()}
        yield sources, hashes, tag[1:]


@contextlib.contextmanager
def directory(root, path, create=False):
    """Pin each parent on the reviewed filesystem, including during removal."""
    device = os.fstat(root).st_dev
    parent = os.dup(root)
    try:
        for component in Path(path).parent.parts:
            if create:
                try:
                    os.mkdir(component, dir_fd=parent)
                except FileExistsError:
                    pass
            child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
            if os.fstat(parent).st_dev != device:
                raise Problem(tr("The USB folders changed. Reconnect the stick and try again."))
        yield parent
    finally:
        os.close(parent)


def inspect(root, path, block=BLOCK, *, report=None, message="", expected_size=None):
    """Keep the identity of the file actually checked, including damaged files."""
    try:
        with directory(root, path) as parent:
            fd = os.open(Path(path).name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(fd)
                if info.st_dev != os.fstat(root).st_dev or not stat.S_ISREG(info.st_mode):
                    raise Problem(tr("An unexpected item is in the Setup folders. Check the stick in Files."))
                # During repair a different length already proves this file
                # needs replacing. Keep it distinct from a missing file.
                if expected_size is not None and info.st_size != expected_size:
                    return "wrong-size", info
                # Drop clean cached pages before each pass. The complete verification
                # also runs after unmounting and mounting the stick again.
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                progress = file_progress(report, message, info.st_size) if report else None
                return digest(stream, block, progress=progress), info
    except FileNotFoundError:
        return None, None


# Older writers used only a random UUID4. New copies also name the exact
# payload so a different release never claims an unfinished write.
STAGING = re.compile(r"\.monet-(?:([0-9a-f]{64})-)?[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}")
SavedCopy = namedtuple("SavedCopy", "filename info checksum")


def lock_copy(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Problem(tr("Close open files on the stick and try Check & repair again.")) from None


def same_file(parent, name, info):
    try:
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return current.st_nlink == 1 and os.path.samestat(info, current)


def saved_copy(root, name, source, expected, report):
    """Only reuse a complete, matching prefix left by an interrupted write."""
    size = source.stat().st_size
    if size < BLOCK:
        return None
    with contextlib.suppress(FileNotFoundError), directory(root, name) as parent:
        with os.scandir(parent) as entries:
            candidates = []
            for entry in entries:
                match = STAGING.fullmatch(entry.name)
                if not match or match[1] not in (None, expected):
                    continue
                info = entry.stat(follow_symlinks=False)
                if (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
                        and info.st_dev == os.fstat(root).st_dev and BLOCK <= info.st_size <= size):
                    candidates.append((entry.name, info))
                    if len(candidates) > 1:
                        return None  # Do not guess which copy to take over.
        if not candidates:
            return None
        temporary, info = candidates[0]
        fd = os.open(temporary, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as saved, source.open("rb") as original:
            lock_copy(fd)
            if not os.path.samestat(info, os.fstat(fd)):
                return None
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            message = tr("Checking the interrupted copy…")
            report(message)
            progress = file_progress(report, message, info.st_size)
            check = hashlib.sha256()
            remaining = info.st_size
            while remaining:
                chunk = saved.read(min(BLOCK, remaining))
                if not chunk or original.read(len(chunk)) != chunk:
                    return None
                check.update(chunk)
                remaining -= len(chunk)
                if progress:
                    progress(info.st_size - remaining)
            return SavedCopy(temporary, info, check)
    return None


def same_revision(before, current):
    return (os.path.samestat(before, current) and current.st_nlink == 1
            and before.st_size == current.st_size and before.st_ctime_ns == current.st_ctime_ns
            and before.st_mtime_ns == current.st_mtime_ns)


def publish_copy(parent, temporary, name, previous):
    """Return False on a destination conflict. The caller owns the temporary file."""
    if previous is not None:
        # A long copy can outlive an edit, replacement or removal in Files.
        try:
            current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return False
        if not same_revision(previous, current):
            return False
        os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
        return True
    # Never overwrite a file that arrived after the scan. Use the kernel's
    # no-replace rename because FAT does not support hard links.
    import ctypes
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(parent, os.fsencode(temporary), parent, os.fsencode(name), 1):  # RENAME_NOREPLACE
        error = ctypes.get_errno()
        if error == errno.EEXIST:
            return False
        raise OSError(error, os.strerror(error))
    return True


def write_setup_file(parent, name, source, expected, saved, report, message, previous):
    if saved:
        temporary, before, prefix = saved
        fd = os.open(temporary, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    else:
        temporary, prefix = ".monet-" + expected + "-" + uuid.uuid4().hex, None
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent)
    changed = tr("A Setup file changed during copying. Choose Check & repair before using the stick.")
    with os.fdopen(fd, "wb") as target:
        info = os.fstat(fd)
        try:
            lock_copy(fd)
            if saved and not same_revision(before, info):
                raise Problem(changed)
            with source.open("rb") as stream:
                size = os.fstat(stream.fileno()).st_size
                progress = file_progress(report, message, size)
                stream.seek(info.st_size)
                # The hash covers the checked prefix and every new byte.
                if digest(stream, copy_to=target, progress=progress, prefix=prefix) != expected:
                    raise Problem(changed)
            target.flush()
            os.fsync(fd)
            if os.fstat(fd).st_size != size or not same_file(parent, temporary, info):
                raise Problem(changed)
            if not publish_copy(parent, temporary, Path(name).name, previous):
                raise Problem(changed)
            os.fsync(parent)
        finally:
            # Never remove a pre-existing partial or a file substituted by
            # another process while we were writing.
            if not saved and same_file(parent, temporary, info):
                os.unlink(temporary, dir_fd=parent)


def write_files(root, sources, hashes, repair, report):
    checking = tr("Checking the files already on the stick…")
    report(checking)
    sizes = {name: sources[name].stat().st_size for name in FILES}
    existing = {name: inspect(root, name, report=report, message=checking, expected_size=sizes[name])
                for name in FILES}
    changes = [name for name in FILES if existing[name][0] != hashes[name]]
    if any(value[0] for value in existing.values()):
        # A FAT label or a shared Fedora bootloader alone does not identify a
        # Monet installer. An interrupted copy may be missing its boot menu.
        recognized = "LiveOS/squashfs.img" not in changes or "EFI/BOOT/grub.cfg" not in changes
        if not repair or not recognized:
            raise Problem(tr("Couldn’t recognize the existing boot files. Back up this stick and choose Reset USB stick."))
    if not changes:
        return 0
    saved = {name: saved_copy(root, name, sources[name], hashes[name], report) if repair else None
             for name in changes}
    fs = os.fstatvfs(root)
    available = fs.f_bavail * fs.f_frsize
    for name in changes:
        needed = sizes[name] - (saved[name].info.st_size if saved[name] else 0)
        if available < needed + 8 * BLOCK:
            raise Problem(tr("The stick needs more free space to replace Setup files safely. Free 2 GB or use another stick."))
        previous = existing[name][1]
        available += (previous.st_size if previous else 0) - needed
    for index, name in enumerate(changes, 1):
        message = (tr("Resuming Setup files · %1 of %2…", index, len(changes)) if saved[name]
                   else tr("Writing Setup files · %1 of %2…", index, len(changes)))
        report(message)
        with directory(root, name, create=True) as parent:
            write_setup_file(parent, name, sources[name], hashes[name], saved[name], report, message, existing[name][1])
    return len(changes)


def verify(root, hashes, report):
    for index, name in enumerate(FILES, 1):
        message = tr("Verifying Setup files · %1 of %2…", index, len(FILES))
        report(message)
        if inspect(root, name, report=report, message=message)[0] != hashes[name]:
            raise Problem(READ_ERROR)
    report(tr("Rechecking boot files in small blocks…"))
    for name in FILES:
        if name.startswith("EFI/") and inspect(root, name, 65536)[0] != hashes[name]:
            raise Problem(READ_ERROR)


def eligible(row):
    return bool(row and row["usb"] and not row["locked"] and not row["system"]
                and not any(part["busy"] for part in row["partitions"]))


def same_stick(row, original):
    return eligible(row) and all(row[k] == original[k] for k in ("path", "size", "object", "drive", "sequence"))


def transfer(disk, current, mount, unmount, payload, repair, report):
    """Refresh identity on both sides of every mount. Never fall back to a
    directory on the PC if a USB disappears mid-copy."""
    import pwd
    user = pwd.getpwuid(os.getuid()).pw_name
    changed = tr("The USB stick changed. Refresh the drive list and select it again.")
    sources, hashes, version = payload
    not_ready = tr("The stick isn’t ready. Reconnect it and choose Check & repair again.")
    if not disk.get("setupReady") or not disk.get("setupUsb") or len(disk["partitions"]) != 1:
        raise Problem(changed)
    original = disk["partitions"][0]

    def volume(*, settling=False):
        row = current()
        if not same_stick(row, disk) or not row.get("setupUsb") or len(row["partitions"]) != 1:
            raise Problem(changed)
        part = row["partitions"][0]
        if (part.get("filesystemUuid") != original.get("filesystemUuid")
                or any(part[k] != original[k] for k in ("object", "path", "uuid", "size", "offset"))):
            raise Problem(changed)
        if not row.get("setupReady"):
            if settling and not part["mounts"]:
                return None  # A missing filesystem interface isn't proof of unmount.
            raise Problem(not_ready)
        return part

    def wait_for_mount(path, *, opening, existing=False):
        # The UDisks reply, MountPoints and the directory can arrive in
        # different orders. Retry observations only, never a device operation.
        deadline = time.monotonic() + 5
        delay = .05
        for _ in range(25):
            part = volume(settling=not existing)
            if part is not None:
                points = part["mounts"]
                if points and points != [path]:
                    raise Problem(changed)
                if not points and not opening:
                    return
                if not points and existing:
                    raise Problem(changed)
                if points and opening:
                    try:
                        return os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                    except FileNotFoundError:
                        pass
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(delay, remaining))
            delay = min(.25, delay * 2)
        if opening:
            raise Problem(not_ready)
        raise Problem(tr("Close open files on the stick and try Check & repair again."))

    @contextlib.contextmanager
    def mounted(readonly):
        for attempt in range(2):
            part = volume()
            points = part["mounts"]
            if len(points) > 1:
                raise Problem(tr("Close Files and unmount the extra copies of this stick, then try again."))
            if attempt and points:
                raise Problem(changed)
            path = points[0] if points else str(mount(part, readonly))
            if (os.path.dirname(path) not in (f"/run/media/{user}", f"/media/{user}")
                    or os.path.basename(path) in ("", ".", "..")):
                raise Problem(changed)
            root = wait_for_mount(path, opening=True, existing=bool(points))
            release = False
            try:
                device = os.stat(part["path"])
                if not stat.S_ISBLK(device.st_mode) or os.fstat(root).st_dev != device.st_rdev:
                    raise Problem(changed)
                if volume()["mounts"] != [path]:
                    raise Problem(changed)
                release = not points
                if not readonly and os.fstatvfs(root).f_flag & os.ST_RDONLY:
                    # An interrupted verification can leave its read-only
                    # mount behind. Reopen it once before any file changes.
                    if not points:
                        raise Problem(not_ready)
                    release = True
                    continue
                yield root
                release = True
                return
            finally:
                os.close(root)
                if release:
                    # Never unmount a replacement device or force a busy mount.
                    if volume()["mounts"] != [path]:
                        raise Problem(changed)
                    unmount(part)
                    wait_for_mount(path, opening=False)

    with mounted(False) as root:
        count = write_files(root, sources, hashes, repair, report)
    report(tr("Reopening the stick for verification…"))
    with mounted(True) as root:
        verify(root, hashes, report)
    detail = (tr("Replaced %1 of 7 files and verified all seven.", count)
              if repair and count else tr("All seven files verified."))
    return tr("Monet %1 is ready on %2. %3 You can unplug the stick.", version, disk["name"], detail)
