"""Keep Baloo out of Home snapshots and optionally compact its idle index at sign-in."""
import contextlib
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

MIN_SAVING = 512 * 1024**2
QUIET_SECONDS = 20
LMDB = "liblmdb.so.0.0.0"  # Fedora's lmdb-libs, also used by Baloo


def paths():
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return data / "baloo/index", state / "monet/compact-search-index"


def checked(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_nlink != 1 or info.st_mode & 0o022):
        raise ValueError("Unexpected search cache file")
    return info


def stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def measure(index):
    # Baloo understands its own table layout. Keep this probe local, bounded
    # and independent of the live session bus, including for the staged copy.
    env = dict(os.environ, XDG_DATA_HOME=str(index.parent.parent),
               DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", LC_ALL="C", LANGUAGE="C")
    report = subprocess.run(["balooctl6", "indexSize"], env=env, capture_output=True,
                            timeout=3, check=True, text=True).stdout
    match = re.search(r"^Used:\s*([0-9.]+)\s+(B|KiB|MiB|GiB|TiB)$", report, re.M)
    if not match or not all(key in report for key in ("PostingDB:", "IdTree:", "IdFileName:", "DocTerms:")):
        raise ValueError("Unknown search index format")
    used = int(float(match[1]) * 1024 ** ("B", "KiB", "MiB", "GiB", "TiB").index(match[2]))
    # Everything after File Size must agree, including every table's usage.
    return used, report[match.start():]


def cache_file(index):
    parent = index.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid() or parent.st_mode & 0o022:
        raise ValueError("Unexpected search cache directory")
    info = checked(index)
    allocated = info.st_blocks * 512
    if allocated <= MIN_SAVING:
        raise ValueError("Small index")
    checked(index.with_name("index-lock"))
    return info


def candidate(index, *, copying=True):
    info = cache_file(index)
    allocated = info.st_blocks * 512
    used, tables = measure(index)
    saving = allocated - used
    if used <= 0 or saving < max(MIN_SAVING, allocated // 4):
        raise ValueError("Little reusable space")
    if copying and shutil.disk_usage(index.parent).free < used + max(MIN_SAVING, used // 4):
        raise ValueError("Insufficient staging space")
    # File content normally changes between review and logout. A different
    # index at the next sign-in must get a fresh review.
    token = hashlib.sha256(os.fsencode(index) + b"\0" + str(info.st_ino).encode()).hexdigest()
    return token, saving, stamp(info), tables


def review():
    index, request = paths()
    pending = request.is_file()
    try:
        token, saving, _, _ = candidate(index)
        return dict(pending=pending, token=token, estimated=saving,
                    skipped=not pending and request.with_suffix(".skipped").is_file())
    except (OSError, ValueError, subprocess.SubprocessError):
        return dict(pending=pending)


def preparation(index, marker):
    # Renaming the marker at sign-in preserves these fields. A new review,
    # even for the same database, must never pick up a cancelled copy.
    return index.parent / f".monet-prepare-{marker.st_ino:x}-{marker.st_mtime_ns:x}"


def private_folder(path):
    info = path.lstat()
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077


def discard(folder):
    # Only remove files made for this particular request, never follow links
    # or recursively delete an unexpected directory.
    with contextlib.suppress(OSError, ValueError):
        if not private_folder(folder):
            return
        data = folder / "baloo"
        if data.exists() and private_folder(data):
            for name in ("index", "index-lock"):
                (data / name).unlink(missing_ok=True)
            data.rmdir()
        (folder / "snapshot").unlink(missing_ok=True)
        folder.rmdir()


def preparation_service(action):
    # The offline path works on its own if the user service is unavailable.
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(["systemctl", "--user", "--no-block", action, "monet-search-prepare.service"],
                       timeout=1, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def change(args):
    index, request = paths()
    try:
        if args == ["cancel"]:
            if request.is_file():
                folder = preparation(index, request.stat())
                request.unlink(missing_ok=True)
                preparation_service("stop")
                discard(folder)
            return dict(ok=True, searchIndex=review())
        current = review()
        if len(args) == 2 and args[0] == "schedule" and args[1] == current.get("token"):
            if current["pending"]:
                return dict(ok=True, searchIndex=current)
            request.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=request.parent) as tmp:
                marker = Path(tmp) / "request"
                marker.write_text(args[1], encoding="ascii")
                os.link(marker, request)
            preparation_service("restart")
            return dict(ok=True, searchIndex=dict(current, pending=True, skipped=False))
        return dict(ok=False, searchIndex=current)
    except OSError:
        return dict(ok=False, searchIndex=review())


@contextlib.contextmanager
def idle(index, *, both=False):
    # LMDB clients share a POSIX lock. Also require exclusive file leases
    # on both files so even a client still opening the database blocks us.
    lock = index.with_name("index-lock")
    with contextlib.ExitStack() as stack:
        handles = {}
        # Release the lock first on exit. Closing the old data inode can
        # take time on a heavily fragmented filesystem.
        for path in (index, lock):
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
            stack.callback(os.close, fd)
            if path == lock:
                fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_WRLCK)
            handles[path] = fd
        for path, fd in handles.items():
            if (stamp(checked(path)) != stamp(os.fstat(fd))
                    or fcntl.fcntl(fd, fcntl.F_GETLEASE) != fcntl.F_WRLCK):
                raise OSError("Search cache busy")
        yield handles if both else handles[index]


def exchange(first, second):
    """Keep the live path valid even across interruption. No two-rename fallback."""
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(first), -100, os.fsencode(second), 2):  # RENAME_EXCHANGE
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def cache_attributes(source, destination):
    # Subvolumes created with an ioctl can lack the SELinux label a normal
    # directory inherits. Baloo also commonly uses +C (NOCOW). Btrfs refuses
    # to reflink between files with different data checksum policies.
    if "security.selinux" in os.listxattr(source):
        os.setxattr(destination, "security.selinux", os.getxattr(source, "security.selinux"))
    import struct
    getflags, setflags, nocow = 0x80086601, 0x40086602, 0x00800000  # linux/fs.h
    with contextlib.ExitStack() as stack:
        def flags(path):
            fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            return fd, struct.unpack("=I", fcntl.ioctl(fd, getflags, bytes(4)))[0]
        _, old = flags(source)
        fd, new = flags(destination)
        if (old ^ new) & nocow:
            fcntl.ioctl(fd, setflags, struct.pack("=I", new ^ nocow))


def migrate_cache(folder, staged, handles):
    # An ordinary rename can't move files between subvolumes. Reflink both
    # leased inodes without copying the database or starting a full reindex.
    copies = {}
    try:
        for path, fd in handles.items():
            source = os.fstat(fd)
            if os.pread(fd, 4, 16 if path.name == "index" else 0) != b"\xde\xc0\xef\xbe":
                raise ValueError("Unrecognized LMDB files")
            with (staged / path.name).open("xb") as out:
                copies[path.name] = os.fstat(out.fileno())
                fcntl.ioctl(out, getattr(fcntl, "FICLONE", 0x40049409), fd)
                os.fchmod(out.fileno(), source.st_mode & 0o777)
                os.utime(out.fileno(), ns=(source.st_atime_ns, source.st_mtime_ns))
                os.fsync(out)
                if os.fstat(out.fileno()).st_size != source.st_size:
                    raise OSError("Incomplete search cache")
        if (set(folder.iterdir()) != set(handles) or {p.name for p in staged.iterdir()} != copies.keys()
                or any(not os.path.samestat(checked(staged / name), info) for name, info in copies.items())
                or any(not os.path.samestat(checked(path), os.fstat(fd))
                       or fcntl.fcntl(fd, fcntl.F_GETLEASE) != fcntl.F_WRLCK for path, fd in handles.items())):
            raise OSError("Search cache changed")
        originals = {path.name: os.fstat(fd) for path, fd in handles.items()}
        exchange(folder, staged)
        copies = originals
    finally:
        # After the swap, staged is the old directory. Never recurse, even
        # if a different application put something there during migration.
        for name, info in copies.items():
            path = staged / name
            if os.path.samestat(path.lstat(), info):
                path.unlink()
    staged.rmdir()


def isolate():
    """Run before Baloo. Btrfs snapshots of /var/home stop at a nested subvolume."""
    index, request = paths()
    folder = index.parent
    home = Path.home().resolve()
    if (home.parent != Path("/var/home") or folder != home / ".local/share/baloo"
            or folder.resolve() != folder or request.exists()):
        return
    root = home.parent.stat()
    if root.st_ino != 256 or home.stat().st_dev != root.st_dev:
        return
    folder.parent.mkdir(parents=True, exist_ok=True)
    for path in (home, home / ".local", folder.parent, folder):
        if not path.exists():
            continue
        info = path.lstat()
        if (info.st_dev != root.st_dev or not stat.S_ISDIR(info.st_mode)
                or info.st_uid != os.getuid() or info.st_mode & 0o022):
            return
    if subprocess.check_output(["stat", "-f", "-c", "%T", home], timeout=3).strip() != b"btrfs":
        return
    if not folder.exists():
        subprocess.run(["btrfs", "subvolume", "create", folder], check=True, timeout=10)
        cache_attributes(folder.parent, folder)
        return
    names = {path.name for path in folder.iterdir()}
    if names and names != {"index", "index-lock"}:
        return
    with contextlib.ExitStack() as stack:
        previous = signal.signal(signal.SIGIO, signal.SIG_IGN)
        stack.callback(signal.signal, signal.SIGIO, previous)
        handles = stack.enter_context(idle(index, both=True)) if names else {}
        staged = folder.with_name(".monet-baloo-stage")
        if not staged.exists():
            subprocess.run(["btrfs", "subvolume", "create", staged], check=True, timeout=10)
            staged.chmod(0o700)
        info = staged.lstat()
        if (info.st_dev == root.st_dev or info.st_ino != 256 or not private_folder(staged)
                or any(staged.iterdir())):
            raise ValueError("Unexpected search cache staging folder")
        cache_attributes(folder, staged)
        migrate_cache(folder, staged, handles)


def copy_lmdb(index, staged, *, background):
    # Use LMDB's consistent read-only snapshot and compact-copy API. Leave
    # the original data file and the live lock file in place throughout.
    import ctypes as c
    lib = c.CDLL(LMDB)
    env = c.c_void_p()
    def check(code):
        if code:
            raise OSError("LMDB copy failed")
    check(lib.mdb_env_create(c.byref(env)))
    try:
        MDB_NOSUBDIR, MDB_RDONLY, MDB_NORDAHEAD, MDB_CP_COMPACT = 0x4000, 0x20000, 0x800000, 1
        # Preparing while the desktop is in use, avoid filling the page
        # cache with unused blocks. Keep normal readahead for the offline path.
        flags = MDB_NOSUBDIR | MDB_RDONLY | (MDB_NORDAHEAD if background else 0)
        check(lib.mdb_env_open(env, os.fsencode(index), flags, 0))
        with staged.open("xb") as out:
            os.fchmod(out.fileno(), 0o600)
            check(lib.mdb_env_copyfd2(env, out.fileno(), MDB_CP_COMPACT))
            os.fsync(out.fileno())
    finally:
        lib.mdb_env_close(env)


@contextlib.contextmanager
def watch_changes(index, request):
    # Only for a scheduled cleanup. No polling or database handles while
    # waiting for a change, and no dependency on a desktop bus or daemon.
    with contextlib.ExitStack() as stack:
        try:
            import ctypes
            libc = ctypes.CDLL(None)
            events = libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
            if events < 0:
                raise OSError
            stack.callback(os.close, events)
            # IN_MODIFY | IN_ATTRIB | IN_DELETE_SELF | IN_MOVE_SELF | IN_DONT_FOLLOW
            for path in (request, index):
                if libc.inotify_add_watch(events, os.fsencode(path), 0x02000C06) < 0:
                    raise OSError
        except (AttributeError, ImportError, OSError):
            events = None  # The ordinary single preparation is still safe.
        yield events


def wait_for_change(events, worker=None):
    import select
    poll = select.poll()
    poll.register(events, select.POLLIN)
    if worker is None:
        poll.poll()
        return True
    try:
        exited = os.pidfd_open(worker.pid)
    except (AttributeError, OSError):
        worker.wait(timeout=90)
        return False
    try:
        poll.register(exited, select.POLLIN)
        result = poll.poll(90000)
        if not result:
            raise subprocess.TimeoutExpired(worker.args, 90)
        return any(fd == events for fd, _ in result)
    finally:
        os.close(exited)


def compact_copy(index, staged, *, background=False, events=None):
    # SIGTERM cannot interrupt Python inside LMDB's native copy loop. Keep
    # the parent available to reap an interrupted worker and remove its file.
    mode = "--snapshot" if background else "--copy"
    args = [sys.executable, "-I", "-B", __file__, mode, str(index), str(staged)]
    if events is None:
        subprocess.run(args, check=True, timeout=90 if background else 15, stderr=subprocess.DEVNULL)
        return True
    with subprocess.Popen(args, stderr=subprocess.DEVNULL) as worker:
        try:
            # Stop writing a snapshot that can no longer be published.
            if wait_for_change(events, worker):
                return False
            if worker.wait():
                raise OSError("Search copy failed")
            return True
        finally:
            if worker.poll() is None:
                worker.kill()


def revision(index, fd=None):
    # Include both LMDB metadata pages. A memory-mapped writer may commit
    # without changing the index's length or recording a fresh timestamp.
    if fd is None:
        handle = os.open(index, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            if not stat.S_ISREG(os.fstat(handle).st_mode):
                raise ValueError("Unexpected search cache file")
            return revision(index, handle)
        finally:
            os.close(handle)
    header = os.pread(fd, 2 * os.sysconf("SC_PAGE_SIZE"), 0)
    return hashlib.sha256(repr(stamp(os.fstat(fd))).encode() + header).hexdigest()


def prepare(*, refresh=False):
    index, request = paths()
    marker = checked(request)
    if marker.st_size != 64:
        return

    def pending():
        try:
            return stamp(checked(request)) == stamp(marker)
        except FileNotFoundError:
            return False  # Cancelled in Settings or consumed at sign-in.

    for attempt in range(2 if refresh else 1):
        watch = watch_changes(index, request) if refresh else contextlib.nullcontext()
        with watch as events:
            version, saved = snapshot(index, request, marker, events)
            if events is None or attempt or not version:
                return
            if saved:
                wait_for_change(events)
        if not pending() or revision(index) == version:
            return
        discard(preparation(index, marker))
        # Coalesce a burst of writes. A continuously changing index gets
        # no further background copies. Sign-in still checks the live file.
        for _ in range(6):
            before = revision(index)
            time.sleep(QUIET_SECONDS)
            if not pending():
                return
            if revision(index) == before:
                break
        else:
            return


def snapshot(index, request, marker, events):
    token, _, original, tables = candidate(index)
    if stamp(checked(request)) != stamp(marker) or request.read_text("ascii") != token:
        return None, False
    version = revision(index)
    folder = preparation(index, marker)
    folder.mkdir(mode=0o700)
    staged = folder / "baloo/index"
    keep = False
    try:
        staged.parent.mkdir(mode=0o700)
        if not compact_copy(index, staged, background=True, events=events):
            return version, False
        if (checked(staged).st_size >= original[2] or measure(staged)[1] != tables
                or stamp(checked(index)) != original or revision(index) != version):
            return version, False
        with (folder / "snapshot").open("x", encoding="ascii") as receipt:
            receipt.write(version + revision(staged))
        keep = stamp(checked(request)) == stamp(marker)
        return version, keep
    finally:
        if not keep:
            discard(folder)


def prepared(folder, version):
    staged = folder / "baloo/index"
    receipt = folder / "snapshot"
    try:
        if (private_folder(folder) and private_folder(staged.parent)
                and checked(receipt).st_size == 128 and checked(staged).st_size > 0
                and receipt.read_text("ascii") == version + revision(staged)):
            # A second Baloo probe will open the lock file for writing.
            with contextlib.suppress(FileNotFoundError):
                checked(staged.with_name("index-lock"))
            return staged
    except (OSError, ValueError):
        pass
    return None


def ready():
    # Once the new file is visible and the lock released, search can start.
    # Dropping the last handle to the old file can take several seconds.
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        import socket
        with contextlib.suppress(OSError), socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(b"READY=1", "\0" + address[1:] if address.startswith("@") else address)


def run():
    with contextlib.ExitStack() as cleanup:
        try:
            consume(cleanup)
        finally:
            ready()


def consume(cleanup):
    index, request = paths()
    if not request.is_file():
        return
    skipped = request.with_suffix(".skipped")
    # Consume once even if the worker is interrupted. Never delay every login.
    request.replace(skipped)
    marker = checked(skipped)
    if marker.st_size != 64:
        return
    folder = preparation(index, marker)
    approval = skipped.read_text("ascii")
    cleanup.callback(discard, folder)
    previous = signal.signal(signal.SIGIO, signal.SIG_IGN)
    cleanup.callback(signal.signal, signal.SIGIO, previous)
    cache_file(index)
    with idle(index) as fd:
        version = revision(index, fd)
    staged = prepared(folder, version)
    if not staged:
        discard(folder)
    token, _, original, tables = candidate(index, copying=not staged)
    if token != approval:
        return
    with tempfile.TemporaryDirectory(dir=index.parent, prefix=".monet-") as tmp:
        if not staged:
            staged = Path(tmp) / "baloo/index"
            staged.parent.mkdir(mode=0o700)
            compact_copy(index, staged)
        copy = checked(staged)
        if copy.st_size >= original[2] or measure(staged)[1] != tables:
            return
        with idle(index) as fd:
            if (stamp(checked(index)) != original or revision(index, fd) != version
                    or stamp(checked(staged)) != stamp(copy)):
                return
            cleanup.callback(os.close, os.dup(fd))
            os.replace(staged, index)
        skipped.unlink(missing_ok=True)


def main(worker=run):
    try:
        worker()
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        print("File search cleanup skipped. The current index is still available.", file=sys.stderr)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] in ("--copy", "--snapshot"):
        copy_lmdb(Path(sys.argv[2]), Path(sys.argv[3]), background=sys.argv[1] == "--snapshot")
        sys.exit(0)
    def stop(*_):
        if sys.argv[1:2] == ["--prepare"]:
            # Ending the session normally stops the sleeping watcher.
            raise SystemExit(0)
        raise TimeoutError
    signal.signal(signal.SIGTERM, stop)
    if sys.argv[1:] == ["--isolate"]:
        try:
            isolate()
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError) as error:
            print(f"Could not exclude the search cache from Home snapshots: {error}", file=sys.stderr)
            sys.exit(1)
    elif sys.argv[1:] == ["--prepare"]:
        main(prepare)
    elif sys.argv[1:] == ["--prepare", "--refresh-once"]:
        main(lambda: prepare(refresh=True))
    elif sys.argv[1:] == ["--run"]:
        main()
    else:
        sys.exit(2)
