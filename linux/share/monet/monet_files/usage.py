"""Allocated space in a folder. No persistent index, symlink traversal or automatic cleanup."""
from dataclasses import dataclass, replace
from functools import cached_property
import heapq
import os
from pathlib import Path
import re
import stat
import time

MIB = 1024 ** 2
TOP = 100


@dataclass(frozen=True, slots=True)
class Item:
    path: Path
    size: int
    folder: bool
    identity: tuple
    reason: str = ""
    partial: bool = False


@dataclass(frozen=True)
class Report:
    folder: Path
    items: list
    largest: list
    suggestions: list
    visited: int
    skipped: int
    complete: bool

    @cached_property
    def size(self):
        return sum(item.size for item in self.items)


def identity(info):
    return info.st_dev, info.st_ino, info.st_ctime_ns


def mounted_folders():
    try:
        # A Btrfs subvolume (including /var/home) can change st_dev without
        # crossing a mount. Conversely, bind mounts can share st_dev.
        names = Path('/proc/self/mountinfo').read_text(errors='surrogateescape').splitlines()
        return {re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), line.split()[4]) for line in names}
    except (OSError, IndexError):
        return set()


def scan(folder, downloads, cache, trash, *, cancelled=lambda: False, progress=None, now=None):
    """Walk once, keeping only direct children and bounded top lists."""
    root = Path(folder).resolve(strict=True)
    downloads, cache, trash = (str(Path(path).resolve()) for path in (downloads, cache, trash))
    ignore = mounted_folders() | {'/sys', '/dev', '/proc', '/run', '/sysroot'}
    if root == Path('/') and Path('/run/ostree-booted').exists():
        ignore.discard('/var')  # Monet's writable data
    cutoff = (time.time() if now is None else now) - 90 * 86400
    if downloads == str(Path.home().resolve()):
        downloads = ''  # Some desktops set Downloads to the entire home folder.
    if cache in ('/', str(Path.home().resolve())):
        cache = ''  # A misconfigured XDG cache mustn't turn personal files into cleanup ideas.
    seen = set()
    children, largest, review = [], [], []
    visited = skipped = 0
    last = time.monotonic()
    current = None
    size = 0

    def keep(heap, path, size, info, reason=''):
        if size > 0 and (len(heap) < TOP or size > heap[0][0]):
            value = (size, path, Item(Path(path), size, False, identity(info), reason))
            if len(heap) < TOP:
                heapq.heappush(heap, value)
            else:
                heapq.heapreplace(heap, value)

    def report(done):
        items = children.copy()
        if current:
            items.append(replace(current, size=size, partial=True))
        items.sort(key=lambda i: (-i.size, i.path.name.casefold()))
        return Report(root, items, [e[2] for e in sorted(largest, reverse=True)],
                      [e[2] for e in sorted(review, reverse=True)], visited, skipped, done)

    def measure(entry, path):
        nonlocal visited, last
        visited += 1
        if progress and visited % 512 == 0 and time.monotonic() - last >= .35:
            last = time.monotonic()
            progress(report(False))
        if path in ignore or entry.is_symlink():
            return None
        info = entry.stat(follow_symlinks=False)
        directory = stat.S_ISDIR(info.st_mode)
        if not directory and not stat.S_ISREG(info.st_mode):
            return None
        allocated = info.st_blocks * 512
        if not directory:
            if info.st_nlink > 1:
                key = info.st_dev, info.st_ino
                if key in seen:
                    allocated = 0
                seen.add(key)
            keep(largest, path, allocated, info)
            # Never recommend clearing arbitrary dot folders, app profiles,
            # game shaders, a synced drive or the contents of Trash.
            # Another hard link keeps the blocks allocated even after emptying Trash.
            if info.st_nlink != 1 or path.startswith(trash + os.sep):
                return info, directory, allocated
            if downloads and path.startswith(downloads + os.sep):
                if entry.name.lower().endswith(('.part', '.crdownload', '.download', '.!qb')):
                    return info, directory, allocated
                if info.st_mtime <= cutoff:
                    keep(review, path, allocated, info, 'old')
                elif allocated >= 100 * MIB and entry.name.lower().endswith(('.iso', '.dmg', '.msi', '.exe', '.zip', '.7z', '.tar.gz')):
                    keep(review, path, allocated, info, 'installer')
                elif allocated >= 500 * MIB:
                    keep(review, path, allocated, info, 'large')
            elif cache and path.startswith(cache + os.sep) and info.st_mtime <= cutoff and allocated >= 100 * MIB:
                name = path[len(cache):].casefold()
                if not any(term in name for term in ('shader', 'nvidia', 'vulkan', 'glcache', 'dxvk', 'steam')):
                    keep(review, path, allocated, info, 'cache')
        return info, directory, allocated

    def safe_measure(entry, path):
        nonlocal skipped
        try:
            return measure(entry, path)
        except OSError:
            skipped += 1
            return None

    with os.scandir(root) as entries:
        # Visit personal folders before large hidden app trees. Downloads
        # can offer useful suggestions while a development cache is scanning.
        def priority(entry):
            return (entry.path != downloads, entry.name in {'.local', '.var'}, entry.name.startswith('.'))
        order = []
        for entry in entries:
            if cancelled():
                return None
            order.append(entry)
        order.sort(key=priority)
        for entry in order:
            if cancelled():
                return None
            before = skipped
            result = safe_measure(entry, entry.path)
            if result is None:
                continue
            info, directory, size = result
            current = Item(Path(entry.path), size, directory, identity(info))
            stack = [entry.path] if directory else []
            while stack:
                if cancelled():
                    return None
                path = stack.pop()
                try:
                    # Recheck directories queued before a rename, without following a replacement symlink.
                    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
                    try:
                        with os.scandir(fd) as sub:
                            for child in sub:
                                if cancelled():
                                    return None
                                value = safe_measure(child, os.path.join(path, child.name))
                                if value:
                                    size += value[2]
                                    if value[1]:
                                        stack.append(os.path.join(path, child.name))
                    finally:
                        os.close(fd)
                except OSError:
                    skipped += 1
            children.append(replace(current, size=size, partial=skipped > before))
            current = None
    return None if cancelled() else report(True)


def can_trash(item, home, trash, protected=()):
    """Review only local personal items. Do not follow a replaced path on confirmation."""
    path = item.path
    home, trash = Path(home).resolve(), Path(trash).resolve()
    if (item.partial or not path.is_relative_to(home) or path == home or path in protected
            or path.is_relative_to(trash) or trash.is_relative_to(path)
            or (item.folder and any(Path(folder).is_relative_to(path) for folder in protected))):
        return False
    relative = path.relative_to(home)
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
