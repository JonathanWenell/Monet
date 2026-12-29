"""Read-only evidence for space outside the normal folder walk."""
import heapq
import os
from pathlib import Path
import stat
import subprocess
import time


def open_deleted(mount_ids, proc=Path('/proc'), seconds=2):
    """Files unlinked from the directory tree but still held by this account."""
    deadline = time.monotonic() + seconds
    files = {}
    partial = False
    for process in proc.iterdir():
        if not process.name.isdigit():
            continue
        if time.monotonic() >= deadline:
            partial = True
            break
        try:
            if process.stat().st_uid != os.getuid():
                continue
            with os.scandir(process / 'fd') as descriptors:
                for fd in descriptors:
                    if time.monotonic() >= deadline:
                        partial = True
                        break
                    try:
                        target = os.readlink(fd.path)
                        if not target.endswith(' (deleted)'):
                            continue
                        st = fd.stat()
                        if st.st_nlink or not st.st_blocks or not stat.S_ISREG(st.st_mode):
                            continue
                        with (process / 'fdinfo' / fd.name).open() as details:
                            mount = next((line.split()[-1] for line in details if line.startswith('mnt_id:')), '')
                        if mount not in mount_ids or not os.path.samestat(st, os.stat(fd.path)):
                            continue
                        item = files.setdefault((st.st_dev, st.st_ino), dict(
                            path=target.removesuffix(' (deleted)'), size=st.st_blocks * 512, apps=[]))
                        name = (process / 'comm').read_text(errors='replace').strip()
                        if name and name not in item['apps']:
                            item['apps'].append(name)
                    except (FileNotFoundError, ProcessLookupError):
                        continue  # Closed while enumerating.
                    except OSError:
                        partial = True
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError:
            partial = True
    return dict(size=sum(item['size'] for item in files.values()), count=len(files), partial=partial,
                rows=heapq.nlargest(20, files.values(), key=lambda item: item['size']))


def compare_snapshot(snapshot, home, mounts, index, seconds=120, threshold=64_000_000):
    """Compare one read-only Home snapshot to today's filenames, on demand.

    These are examples, not incremental bytes. Renames, other snapshots and
    reflinks can all retain the same data. Never sum them into the drive chart.
    """
    from . import saved_index
    deadline = time.monotonic() + seconds
    if snapshot.resolve(strict=True) != snapshot or not snapshot.is_dir():
        raise ValueError('Snapshot changed')
    device = snapshot.stat().st_dev
    boundaries = {str(p) for p in mounts}
    todo = [str(snapshot)]
    deferred = []
    largest = []
    skipped = count = 0
    limited = False
    while todo or deferred:
        if not todo:
            todo, deferred = deferred, []
        folder = todo.pop()
        if time.monotonic() >= deadline:
            limited = True
            break
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if time.monotonic() >= deadline:
                        limited = True
                        break
                    if entry.path in boundaries or entry.is_symlink():
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                        if st.st_dev != device:
                            continue
                        if stat.S_ISDIR(st.st_mode):
                            # Prioritize personal folders before very large app
                            # trees when the scan has a finite time budget.
                            if folder == str(snapshot) and entry.name.startswith('.'):
                                deferred.append(entry.path)
                            else:
                                todo.append(entry.path)
                            continue
                        size = st.st_blocks * 512
                        if not stat.S_ISREG(st.st_mode) or size < threshold:
                            continue
                        path = Path(entry.path)
                        live = home / path.relative_to(snapshot)
                        if live == index or any(parent in mounts for parent in (live, *live.parents)
                                                if parent.is_relative_to(home)):
                            continue
                        if live.resolve() != live:
                            skipped += 1
                            continue
                        try:
                            now = live.stat(follow_symlinks=False)
                        except FileNotFoundError:
                            now = None
                        if now and (st.st_ino, st.st_size, st.st_mtime_ns) == (
                                now.st_ino, now.st_size, now.st_mtime_ns):
                            continue
                        count += 1
                        heapq.heappush(largest, (size, entry.path, str(live), now is None))
                        if len(largest) > 30:
                            heapq.heappop(largest)
                    except (OSError, RuntimeError):
                        skipped += 1
        except OSError:
            skipped += 1
    rows = []
    map_deadline = time.monotonic() + 15
    for size, path, live, missing in sorted(largest, reverse=True):
        extra = None
        if not missing and time.monotonic() < map_deadline:
            try:
                extra = saved_index.measure(Path(live), [Path(path)], seconds=map_deadline - time.monotonic())
            except (OSError, RuntimeError, ValueError):
                pass
        rows.append(dict(size=size, path=path, original=live, missing=missing, extra=extra))
    return dict(count=count, skipped=skipped, limited=limited, threshold=threshold, rows=rows)


def protected_paths(volume, table):
    """Only predefined system locations, never a path supplied by the UI."""
    if not volume.system or volume.root != Path('/var'):
        return []
    candidates = [Path('/var/roothome'), Path('/var/lib/containers/cache')]
    if table.get(Path('/sysroot'), (None, None))[1] == volume.device:
        candidates.append(Path('/sysroot/ostree/deploy/default/backing'))
    result = []
    for path in candidates:
        try:
            if (path.resolve(strict=True) == path and path.is_dir() and path.stat().st_uid == 0
                    and not os.access(path, os.R_OK | os.X_OK)
                    and not any(mount.is_relative_to(path) for mount in table)
                    and next(table[p][1] for p in path.parents if p in table) == volume.device):
                result.append(path)
        except (OSError, RuntimeError):
            continue
    return result


def measure_protected(paths):
    """Only after an explicit click. Ask the system du for totals, never contents."""
    if not paths:
        raise ValueError('No protected folders on this drive')
    command = ['/usr/bin/pkexec', '/usr/bin/du', '--one-file-system', '--summarize',
               '--block-size=1', '--null', '--', *map(str, paths)]
    result = subprocess.run(command, capture_output=True, timeout=180)
    if result.returncode:
        raise ValueError('Measurement unavailable')
    sizes = {}
    for record in result.stdout.split(b'\0'):
        size, _, name = record.partition(b'\t')
        if size.isdigit() and Path(os.fsdecode(name)) in paths:
            sizes[os.fsdecode(name)] = int(size)
    if len(sizes) != len(paths):
        raise ValueError('Incomplete measurements')
    return [dict(path=path, size=size) for path, size in sorted(sizes.items(), key=lambda pair: -pair[1])]
