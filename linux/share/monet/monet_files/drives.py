"""Mounted local data volumes shared by Disk Usage and Settings.

Use mount IDs rather than device numbers. A Btrfs subvolume can have its
own st_dev while still sharing the capacity of the enclosing mount.
"""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess

from .strings import tr

SNAPSHOTS = Path('/var/lib/monet/snapshots')


def _snapshots(root):
    """A snapshot is a second view of Home, not another full copy."""
    if not SNAPSHOTS.is_relative_to(root) or root == SNAPSHOTS:
        return []
    try:
        return sorted(entry for entry in SNAPSHOTS.iterdir()
                      if re.fullmatch(r'\d{4}-\d\d-\d\d \d\d\.\d\d', entry.name)
                      and not entry.is_symlink() and entry.is_dir())
    except OSError:
        return []


def earlier_versions(root):
    return len(_snapshots(root))


def metadata_size(root):
    """Read allocated metadata in use, including both copies on DUP volumes."""
    try:
        result = subprocess.run(['btrfs', 'filesystem', 'df', '--raw', str(root)],
                                capture_output=True, timeout=2, env=dict(os.environ, LC_ALL='C'))
        if result.returncode:
            return None
        total = 0
        for line in result.stdout.splitlines():
            if line.startswith((b'Metadata,', b'System,')):
                match = re.fullmatch(rb'(?:Metadata|System), (single|DUP): total=\d+, used=(\d+)', line)
                if not match:
                    return None
                total += int(match[2]) * (2 if match[1] == b'DUP' else 1)
        return total or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _index_paths(volume, home, data, table, *, versions=None):
    # monet-keep snapshots /var/home. Never compare addresses on other mounts
    # (including a separately mounted Home or an XDG data folder elsewhere).
    root = volume.root
    if not volume.system or root not in table or table[root][2] != 'btrfs' or home.parent != Path('/var/home'):
        return None
    if not data.is_relative_to(home) or not home.is_relative_to(root):
        return None
    if versions is None:
        versions = _snapshots(root)
    if not versions:
        return None
    index = data / 'baloo/index'
    saved = [version / home.name / index.relative_to(home) for version in versions]
    for path in [index, *saved]:
        if next((p for p in (path, *path.parents) if p in table), None) != root:
            return None
    return index, saved


def _index_excluded(home, folder, latest=None):
    # A nested subvolume leaves an empty placeholder in Home snapshots.
    # The backup job also handles a busy index that could not be isolated.
    from monet_runtime.backup_status import cache_filtered
    try:
        if folder.resolve() != folder:
            return False
        if (latest and folder == home / '.local/share/baloo' and cache_filtered(latest)):
            saved = latest / home.name / '.local/share/baloo/index'
            try:
                saved.lstat()
            except FileNotFoundError:
                return saved.resolve() == saved
        info = folder.lstat()
        return (info.st_ino == 256 and info.st_dev != home.parent.stat().st_dev
                and folder.is_dir())
    except (OSError, RuntimeError):
        return False


def _existing_indexes(paths):
    result = []
    for path in paths:
        if path.resolve() != path:
            raise ValueError('Index path changed')
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        result.append(path)
    return result


def saved_index_size(key, home, data):
    from . import saved_index
    volume = selected(key)
    paths = _index_paths(volume, home.resolve(), data, mounts())
    if not paths:
        raise ValueError('No index history for this drive')
    contributions = []
    saved = list(reversed(paths[1]))
    # After the old copies expire or are cleaned, don't map a multi-GB
    # live database just to report that no snapshots contain it.
    existing = _existing_indexes(saved)
    size = saved_index.measure(paths[0], existing, contributions=contributions) if existing else 0
    if (volume != selected(key) or paths != _index_paths(volume, home.resolve(), data, mounts())
            or existing != _existing_indexes(saved)):
        raise ValueError('Drive or version history changed')
    sizes = dict(zip(existing, contributions))
    return dict(key=key, savedIndex=size, versions=len(saved), indexPath=str(paths[0]),
                indexRows=[dict(date=path.relative_to(SNAPSHOTS).parts[0], path=str(path),
                                present=path in sizes, size=sizes.get(path, 0)) for path in saved])


def other_details(key, home, data, date=None):
    """Compare one saved Home or measure a fixed set of protected system folders."""
    from . import storage_other
    volume = selected(key)
    table = mounts()
    if date is None:
        paths = storage_other.protected_paths(volume, table)
        details = dict(rows=storage_other.measure_protected(paths))
        if paths != storage_other.protected_paths(volume, mounts()):
            raise ValueError('Protected folders changed')
    else:
        home = home.resolve()
        indexes = _index_paths(volume, home, data, table)
        if not indexes or not any(p.relative_to(SNAPSHOTS).parts[0] == date for p in indexes[1]):
            raise ValueError('Unknown snapshot')
        saved = SNAPSHOTS / date / home.name
        before = saved.stat()
        details = storage_other.compare_snapshot(saved, home, table, indexes[0])
        if not os.path.samestat(saved.stat(), before) or table.get(volume.root) != mounts().get(volume.root):
            raise ValueError('Snapshot changed')
    if volume != selected(key):
        raise ValueError('Drive changed')
    return dict(details, ok=True, key=key, date=date)


def _system_paths(volume, table):
    """On bootc the OS and /var share capacity but have separate mount points."""
    sysroot = Path('/sysroot')
    if (not volume.system or volume.root != Path('/var') or sysroot not in table
            or table[sysroot][1] != volume.device):
        return []
    ostree = sysroot / 'ostree'
    candidates = [ostree / 'repo', *ostree.glob('deploy/*/deploy')]
    return [p for p in candidates if p.is_dir() and p.resolve() == p
            and not any(m.is_relative_to(p) for m in table)]


def shared_size(path):
    """Count Btrfs extents shared within a tree once. This isn't reclaimable space."""
    try:
        result = subprocess.run(['btrfs', 'filesystem', 'du', '-s', '--raw', str(path)],
                                capture_output=True, timeout=6, env=dict(os.environ, LC_ALL='C'))
        if result.returncode == 0:
            total, exclusive, shared = map(int, result.stdout.splitlines()[1].split()[:3])
            if 0 < exclusive + shared < total:
                return exclusive + shared, shared
    except (OSError, IndexError, ValueError, subprocess.TimeoutExpired):
        pass


@dataclass(frozen=True)
class Volume:
    key: str
    root: Path
    name: str
    device: str
    system: bool = False

    def summary(self):
        row = dict(key=self.key, root=str(self.root), name=self.name, device=self.device, system=self.system)
        try:
            total, used, free = shutil.disk_usage(self.root)
        except OSError:
            return row
        return dict(row, total=total, used=used, free=free, occupied=total-free,
                    reserved=max(0, total-used-free))


def unescape(value):
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), value)


def mounts():
    result = {}
    for line in Path('/proc/self/mountinfo').read_text(errors='surrogateescape').splitlines():
        fields, _, filesystem = line.partition(' - ')
        fields, filesystem = fields.split(), filesystem.split()
        if len(fields) >= 6 and len(filesystem) >= 2:
            result[Path(unescape(fields[4]))] = (fields[0], unescape(filesystem[1]), filesystem[0])
    return result


def volumes(table=None):
    table = mounts() if table is None else table
    system = Path('/var') if Path('/run/ostree-booted').exists() and Path('/var') in table else Path('/')
    result = []
    for path in [system, *sorted(table)]:
        if path == system and result:
            continue
        key, device, kind = table[path]
        if path != system:
            if path == Path('/') or not device.startswith('/dev/') or kind in ('tmpfs', 'devtmpfs', 'overlay'):
                continue
            if (path.parts[1] in ('boot', 'dev', 'proc', 'sys', 'sysroot', 'etc', 'usr')
                    or (path.parts[1] == 'run' and not path.is_relative_to('/run/media'))
                    or path.is_relative_to('/var/lib/containers') or path.is_relative_to('/var/lib/flatpak')):
                continue
            # System bind mounts and subvolume aliases are not extra disks.
            if any(row.device == device for row in result) and not any(
                    path.is_relative_to(base) for base in ('/mnt', '/media', '/run/media', '/var/mnt')):
                continue
        name = tr('System drive') if path == system else path.name
        result.append(Volume(key, path, name, device, path == system))
    return result


def selected(key):
    for volume in volumes():
        if volume.key == key:
            return volume
    raise ValueError('Drive no longer mounted')


def containing(path, choices):
    return max((vol for vol in choices if path.is_relative_to(vol.root)), key=lambda v: len(v.root.parts), default=None)


def breakdown(volume, home, trash, seconds=180):
    """Summarize non-overlapping children in one du process, including
    subvolumes but excluding nested mounts, bind mounts and symlinks.
    Flatten the path to Home so the first level includes personal folders.
    """
    import heapq
    import select
    import time
    from . import storage_other

    start = time.monotonic()
    table = mounts()
    if volume not in volumes(table):
        raise ValueError('Drive changed')
    root = volume.root
    skip = {p for p in table if p != root and p.is_relative_to(root)}
    snapshots = _snapshots(root)
    versions = len(snapshots)
    if versions:
        skip.add(SNAPSHOTS)
    if root == Path('/'):
        skip.update(map(Path, ['/dev', '/proc', '/sys', '/run', '/sysroot']))
    home, trash = home.resolve(), trash.absolute()
    # Split the path to nested mounts so du never needs to visit them.
    # An exclusion glob applied to millions of unrelated files is costly.
    split = {p for mount in skip for p in mount.parents if p.is_relative_to(root)}
    if volume.system:
        split.update((Path('/var'), Path('/var/lib')))
    todo = [root]
    paths = {}
    blocked = []
    limited = unreadable = False
    while todo:
        folder = todo.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if len(paths) >= 50000 or time.monotonic() - start > seconds:
                        limited = True
                        break
                    path = Path(entry.path)
                    if path in skip or entry.is_symlink():
                        continue
                    directory = entry.is_dir(follow_symlinks=False)
                    if directory and (home.is_relative_to(path) or path in split):
                        todo.append(path)
                    elif directory or entry.is_file(follow_symlinks=False):
                        paths[path] = directory
                        if directory and len(blocked) < 4 and not os.access(path, os.R_OK | os.X_OK):
                            blocked.append(str(path))
        except OSError as error:
            unreadable = True
            if isinstance(error, PermissionError) and len(blocked) < 4:
                blocked.append(str(folder))
    # One invocation counts hard links across the OS repository and deployments
    # just once. Keep these out of the clickable rows, which are scoped to root.
    system_paths = _system_paths(volume, table)
    largest, received, measured, system_size = [], 0, 0, 0
    if paths or system_paths:
        import tempfile
        command = ['nice', '-n', '12', 'du', '--null', '--summarize', '-B1', '--files0-from=-']
        with tempfile.TemporaryFile() as batch:
            ordered = sorted(paths, key=lambda p: (not p.is_relative_to(home), p.name.startswith('.'), p))
            for path in ordered + system_paths:
                batch.write(os.fsencode(path) + b'\0')
            batch.seek(0)
            with subprocess.Popen(command, stdin=batch, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as job:
                pending = b''
                try:
                    while True:
                        remaining = start + seconds - time.monotonic()
                        if remaining <= 0 or not select.select([job.stdout], [], [], remaining)[0]:
                            limited = True
                            break
                        chunk = os.read(job.stdout.fileno(), 65536)
                        if not chunk:
                            break
                        *records, pending = (pending + chunk).split(b'\0')
                        for record in records:
                            size, _, name = record.partition(b'\t')
                            path = Path(os.fsdecode(name))
                            if path in system_paths and size.isdigit():
                                system_size += int(size)
                                received += 1
                                continue
                            if path not in paths or not size.isdigit():
                                unreadable = True
                                continue
                            received += 1
                            measured += int(size)
                            if int(size):
                                heapq.heappush(largest, (int(size), path))
                                if len(largest) > 12:
                                    heapq.heappop(largest)
                finally:
                    if limited:
                        job.kill()
                    elif job.wait() != 0:
                        unreadable = True
    if volume != selected(volume.key):
        raise ValueError('Drive changed')
    capacity = volume.summary()
    rows = [dict(path=str(path), size=size, folder=paths[path]) for size, path in sorted(largest, reverse=True)]
    # A heavily reflinked tree can be larger than the entire drive. Check
    # only the largest outlier, with a bound on the extra filesystem work.
    if (rows and table[root][2] == 'btrfs' and capacity.get('used')
            and rows[0]['size'] > capacity['used'] and not limited):
        row = rows[0]
        extent = shared_size(row['path'])
        if extent and extent[0] < row['size']:
            measured -= row['size'] - extent[0]
            row.update(referenced=row['size'], size=extent[0], shared=extent[1])
            rows.sort(key=lambda r: r['size'], reverse=True)
    metadata = metadata_size(root) if table[root][2] == 'btrfs' else None
    try:
        held = storage_other.open_deleted({row[0] for row in table.values() if row[1] == volume.device})
    except OSError:
        held = dict(size=0, rows=[], count=0, partial=True)
    protected = storage_other.protected_paths(volume, table)
    # Keep the dates and the filter status tied to one snapshot inventory.
    # The later history measurement rechecks its own inventory before returning.
    indexes = _index_paths(volume, home, trash.parent, table, versions=snapshots) if versions else None
    if volume != selected(volume.key):
        raise ValueError('Drive changed')
    return dict(capacity, rows=rows, measured=True, limited=limited, versions=versions,
                systemFiles=system_size, metadata=metadata, scanUsed=capacity.get('used'), blocked=blocked,
                held=held, protectedFolders=[str(path) for path in protected],
                snapshotDates=[s.name for s in reversed(snapshots)],
                checkIndex=bool(indexes),
                indexExcluded=bool(indexes and _index_excluded(home, indexes[0].parent, snapshots[-1])),
                unreadable=unreadable or received < len(paths) + len(system_paths), referenced=measured,
                includesTrash=containing(trash, volumes(table)) == volume)
