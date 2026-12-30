"""Allocated space in a folder. No persistent index, symlink traversal or automatic cleanup."""
from dataclasses import dataclass, field, replace
import errno
import heapq
from itertools import islice
import marshal
import os
from pathlib import Path
import re
import stat
import time
import zlib
from . import drives
from .usage_changes import Comparison, Mount, Scope

MIB = 1024 ** 2
TOP = 100
PREVIEW = 512


@dataclass(frozen=True, slots=True)
class Item:
    path: Path
    size: int
    folder: bool
    identity: tuple
    reason: str = ""
    partial: bool = False


@dataclass(frozen=True)
class Reading:
    root: Path
    finished: float
    drive: os.statvfs_result | None
    scope: Scope | None
    versions: int


@dataclass(frozen=True)
class Report:
    folder: Path
    items: list
    largest: list
    suggestions: list
    visited: int
    skipped: int
    complete: bool
    size: int
    versions: int = 0
    comparison: Comparison | None = field(default=None, compare=False)
    reading: Reading | None = field(default=None, compare=False)
    unreadable: tuple = ()
    watched: tuple = ()


def identity(info):
    return info.st_dev, info.st_ino, info.st_ctime_ns


def capacity_path(path):
    if (path == Path('/') or path.is_relative_to('/usr')) and Path('/run/ostree-booted').exists():
        return Path('/var')
    return path


def mounted_folders():
    try:
        # A Btrfs subvolume (including /var/home) can change st_dev without
        # crossing a mount. Conversely, bind mounts can share st_dev.
        names = Path('/proc/self/mountinfo').read_text(errors='surrogateescape').splitlines()
        return {re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), line.split()[4]) for line in names}
    except (OSError, IndexError):
        return set()


def _keep(heap, value, limit=TOP):
    if len(heap) < limit:
        heapq.heappush(heap, value)
    elif value > heap[0]:
        heapq.heapreplace(heap, value)


def _report(folder, rows, largest, review, visited, skipped, complete, size, versions=0):
    items = [Item(folder / name, count, directory, key, partial=partial)
             for count, name, directory, key, partial in rows]
    items.sort(key=lambda i: (-i.size, i.path.name.casefold()))

    def ranked(values):
        return [Item(folder / name, count, False, key, reason)
                for count, name, key, reason in sorted(values, reverse=True)]

    return Report(folder, items, ranked(largest), ranked(review), visited, skipped, complete, size, versions)


class ScanIndex:
    """One window's last walk. No file contents, persistent paths or open directory handles."""
    def __init__(self):
        self.root = None
        self.pages = {}
        self.live = {}
        self.mount = None
        self.scope = None
        self.unreadable = []
        self.reading = None

    def begin(self, root):
        self.root = root
        self.pages.clear()
        self.live.clear()
        self.unreadable.clear()
        self.scope = None
        self.reading = None
        self.mount = self.mount_at(root)
        self.generation = self.mount_generation(self.mount)

    @staticmethod
    def mount_at(folder):
        table = drives.mounts()
        return next((Mount(p, *table[p]) for p in (folder, *folder.parents) if p in table), None)

    @staticmethod
    def mount_generation(mount):
        # A mountinfo number can be recycled immediately. Use the same
        # kernel generation as This PC, only from the scan worker.
        from .computer import mount_generations
        return mount_generations().get(mount.key) if mount else None

    def finish(self, original, excluded, current_exclusions, versions, drive):
        mount = self.mount_at(self.root)
        generation = self.mount_generation(mount)
        if mount != self.mount or generation != self.generation or excluded != current_exclusions:
            raise OSError(errno.ESTALE, 'Drive or scan boundary changed during scan')
        if mount and generation:
            if versions:
                excluded = excluded | {str(drives.SNAPSHOTS)}
            self.scope = Scope(self.root, mount, generation, identity(original)[:2], excluded)
        self.reading = Reading(self.root, time.time(), drive, self.scope, versions)

    def store(self, frame, visited, skipped, size):
        # Store names relative to their folder. Millions of Path and stat objects
        # would cost several GB. These bytes are created and decoded in-process only.
        def relative(heap):
            return [(count, name[len(frame.prefix):], key, reason) for count, name, key, reason in heap]

        # A leaf already contains every candidate for Largest files.
        largest = relative(frame.largest) if frame.has_children else None
        values = (frame.rows, largest, relative(frame.review), visited, skipped, size)
        data = marshal.dumps(values)
        self.pages[frame.path] = (len(data), zlib.compress(data, 1) if len(data) > 512 else data)

    def large(self, folder):
        page = self.pages.get(str(folder))
        return page is not None and page[0] > 128 * 1024

    def lookup(self, folder):
        # A worker stores a finished page before replacing the live snapshots.
        live = self.live
        page = self.pages.get(str(folder))
        if page is None:
            return live.get(folder)
        length, data = page
        rows, largest, review, visited, skipped, size = marshal.loads(zlib.decompress(data) if length > 512 else data)
        if largest is None:
            largest = heapq.nlargest(TOP, ((n, name, key, '') for n, name, _, key, _ in rows if n))
        report = _report(folder, rows, largest, review, visited, skipped, True, size)
        issues = tuple(row for row in self.unreadable if row[0].is_relative_to(folder)) if skipped else ()
        return replace(report, unreadable=issues, reading=self.reading)


class _Folder:
    """State for one level of the iterative depth-first walk."""
    def __init__(self, path, key, offset, visited, skipped, blocks=0):
        self.path = path
        self.prefix = os.path.join(path, '')
        self.key = key
        self.offset = offset
        self.blocks = blocks
        self.visited = visited
        self.skipped = skipped
        self.rows = []
        self.pending = []
        self.has_children = False
        self.preview = []
        self.largest = []
        self.review = []

    def add(self, row):
        self.rows.append(row)
        _keep(self.preview, (row[0], -len(self.rows), row), PREVIEW)

    def finish_child(self, child, size, skipped):
        self.has_children = True
        self.add((size, os.path.basename(child.path), True, child.key, skipped > 0))
        for value in child.largest:
            _keep(self.largest, value)
        for value in child.review:
            _keep(self.review, value)


def scan(folder, downloads, cache, trash, *, cancelled=lambda: False, progress=None, now=None, index=None):
    """Measure each entry once and optionally retain completed directory listings."""
    root = Path(folder).resolve(strict=True)
    if index is not None:
        index.begin(root)
    downloads, cache, trash = (str(Path(path).resolve()) for path in (downloads, cache, trash))

    def boundaries():
        prefix = os.path.join(str(root), '')
        return frozenset(path for path in mounted_folders() if path.startswith(prefix) and path != str(root))

    excluded = boundaries()
    ignore = set(excluded) | {'/sys', '/dev', '/proc', '/run', '/sysroot'}
    versions = drives.earlier_versions(root)
    if versions:
        ignore.add(str(drives.SNAPSHOTS))
    if root == Path('/') and Path('/run/ostree-booted').exists():
        ignore.discard('/var')  # Monet's writable data
    cutoff = (time.time() if now is None else now) - 90 * 86400
    home = str(Path.home().resolve())
    # The same two locations used by Monet's search and external backup jobs.
    # Capture their allocated bytes only when this walk already measures them.
    data = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
    search_index = str(data / 'baloo/index')
    backup = str(index.mount.path / 'Monet Backup') if index and index.mount else None
    watched = []
    if downloads == home:
        downloads = ''  # Some desktops set Downloads to the entire home folder.
    if cache in ('/', home):
        cache = ''  # A misconfigured XDG cache mustn't turn personal files into cleanup ideas.
    seen = set()
    visited = skipped = total = 0
    last = time.monotonic()
    original = root.lstat()
    top = _Folder(str(root), identity(original), 0, 0, 0)
    stack = [top]

    def missed(path, code):
        nonlocal skipped
        skipped += 1
        if index is not None and len(index.unreadable) < 12:
            index.unreadable.append((Path(path), code))

    def publish():
        # The user can enter a partially measured folder without restarting
        # the walk. Publish immutable, bounded snapshots of the open levels.
        live = {}
        child = None
        largest, review = [], []
        for frame in reversed(stack):
            rows = [value[2] for value in frame.preview]
            if child:
                rows.append((total - child.offset, os.path.basename(child.path), True, child.key, True))
            largest = heapq.nlargest(TOP, largest + frame.largest)
            review = heapq.nlargest(TOP, review + frame.review)
            if frame is top or index is not None:
                path = Path(frame.path)
                live[path] = _report(path, rows, largest, review, visited - frame.visited, skipped - frame.skipped,
                                     False, total - frame.offset - frame.blocks, versions if frame is top else 0)
            child = frame
        if index is not None:
            index.live = live
        progress(live[root])

    def cleanup_scope(prefix):
        if prefix.startswith(trash + os.sep):
            return None
        if downloads and prefix.startswith(downloads + os.sep):
            return 'downloads'
        if cache and prefix.startswith(cache + os.sep):
            return 'cache'

    def suggestion(entry, path, scope, info, allocated):
        if info.st_nlink != 1 or scope is None:
            return ''
        name = entry.name.casefold()
        if name.endswith(('.part', '.crdownload', '.download', '.!qb')):
            return ''
        if scope == 'cache' and any(term in path[len(cache):].casefold()
                                    for term in ('shader', 'nvidia', 'vulkan', 'glcache', 'dxvk', 'steam')):
            return ''
        if info.st_mtime <= cutoff and allocated >= 100 * MIB:
            if name.endswith(('.tmp', '.temp')):
                return 'temporary'
            if name.endswith(('.old', '.previous')):
                return 'leftover'
            if scope == 'cache':
                return 'cache'
        if scope == 'downloads':
            if info.st_mtime <= cutoff:
                return 'old'
            if allocated >= 100 * MIB and name.endswith(('.iso', '.dmg', '.msi', '.exe', '.zip', '.tar.gz')):
                return 'installer'
            if allocated >= 500 * MIB:
                return 'large'
        return ''

    def measure(frame, entry, scope):
        nonlocal visited, last, total, skipped
        visited += 1
        if progress and visited % 512 == 0 and time.monotonic() - last >= .35:
            publish()
            last = time.monotonic()
        path = frame.prefix + entry.name
        try:
            if path in ignore or entry.is_symlink():
                return
            info = entry.stat(follow_symlinks=False)
        except OSError as error:
            if error.errno in (errno.ENODEV, errno.ENXIO):
                raise
            missed(path, error.errno)
            return
        if stat.S_ISDIR(info.st_mode):
            frame.pending.append((path, info))
            return
        if not stat.S_ISREG(info.st_mode):
            return
        allocated = info.st_blocks * 512
        key = identity(info)
        if info.st_nlink > 1:
            if key[:2] in seen:
                allocated = 0
            seen.add(key[:2])
        total += allocated
        if path == search_index and info.st_nlink == 1:
            watched.append(Item(Path(path), allocated, False, key))
        frame.add((allocated, entry.name, False, key, False))
        if allocated:
            _keep(frame.largest, (allocated, path, key, ''))
            reason = suggestion(entry, path, scope, info, allocated)
            if reason:
                _keep(frame.review, (allocated, path, key, reason))

    def ordered(entries):
        def priority(entry):
            return (entry.path != downloads, entry.name in {'.local', '.var'}, entry.name.startswith('.'))
        while not cancelled() and (batch := list(islice(entries, 512))):
            yield from sorted(batch, key=priority)

    root_scope = cleanup_scope(top.prefix)
    with os.scandir(root) as entries:
        for entry in ordered(entries):
            if cancelled():
                return None
            measure(top, entry, root_scope)
            while top.pending or len(stack) > 1:
                if cancelled():
                    return None
                parent = stack[-1]
                if not parent.pending:
                    # Post-order finalization. A child contributes its directory
                    # blocks to the parent, but its own view sums only its contents.
                    frame = stack.pop()
                    errors = skipped - frame.skipped
                    if index is not None:
                        index.store(frame, visited - frame.visited, errors, total - frame.offset - frame.blocks)
                    if frame.path == backup and not errors:
                        watched.append(Item(Path(frame.path), total - frame.offset, True, frame.key))
                    stack[-1].finish_child(frame, total - frame.offset, errors)
                    continue
                path, expected = parent.pending.pop()
                frame = _Folder(path, identity(expected), total, visited, skipped, expected.st_blocks * 512)
                total += frame.blocks
                stack.append(frame)
                try:
                    # A queued folder may have been replaced before descent.
                    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
                    try:
                        if not os.path.samestat(expected, os.fstat(fd)):
                            missed(path, errno.ESTALE)
                            continue
                        with os.scandir(fd) as sub:
                            scope = cleanup_scope(frame.prefix)
                            for child in sub:
                                if cancelled():
                                    return None
                                measure(frame, child, scope)
                    finally:
                        os.close(fd)
                except OSError as error:
                    if error.errno in (errno.ENODEV, errno.ENXIO):
                        raise
                    missed(path, error.errno)
    if cancelled():
        return None
    result = _report(root, top.rows, top.largest, top.review, visited, skipped, True, total, versions)
    if index is not None:
        # Sample before validating the drive so a remount during a slow
        # capacity read cannot attach the new drive's data to this walk.
        try:
            drive = os.statvfs(capacity_path(root))
        except OSError:
            drive = None
        index.finish(original, excluded, boundaries(), versions, drive)
        if str(root) == backup and not skipped:
            watched.append(Item(root, total, True, top.key))
        result = replace(result, reading=index.reading, unreadable=tuple(index.unreadable), watched=tuple(watched))
    if not os.path.samestat(original, root.lstat()):
        raise OSError(errno.ESTALE, 'Folder changed during scan')
    if index is not None:
        index.live = {root: result}
    return result


def personal_volume(volume):
    return volume and not volume.system and any(volume.root.is_relative_to(root)
            for root in ('/mnt', '/media', '/var/mnt', '/run/media'))


def can_trash(item, home, trash, protected=()):
    """Review only local personal items. Do not follow a replaced path on confirmation."""
    path = item.path
    try:
        home, trash = Path(home).resolve(), Path(trash).resolve()
        protected = {Path(folder).resolve() for folder in protected}
    except (OSError, RuntimeError):
        return False
    base = home
    if not path.is_relative_to(home):
        volume = drives.containing(path, drives.volumes())
        if not personal_volume(volume):
            return False
        base = volume.root
        if path.is_relative_to(base / 'Monet Backup'):
            return False
    if (item.partial or path == base or path in protected
            or path.is_relative_to(trash) or trash.is_relative_to(path)
            or path.is_relative_to(drives.SNAPSHOTS) or drives.SNAPSHOTS.is_relative_to(path)
            or (item.folder and any(Path(folder).is_relative_to(path) for folder in protected))):
        return False
    relative = path.relative_to(base)
    if relative.parts[0].startswith('.') and not (relative.parts[0] == '.cache' and len(relative.parts) > 1):
        return False
    try:
        info = path.lstat()
        mounts = mounted_folders()
        if str(path) in mounts or (item.folder and any(m.startswith(str(path) + os.sep) for m in mounts)):
            return False
        return (path.resolve(strict=True) == path and not stat.S_ISLNK(info.st_mode)
                and identity(info) == item.identity and info.st_uid == os.getuid()
                and os.access(path.parent, os.W_OK | os.X_OK))
    except (OSError, RuntimeError):
        return False
