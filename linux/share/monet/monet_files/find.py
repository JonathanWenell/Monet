"""Bounded, on-demand filename search. The worker never loads Qt."""
from collections import deque
from contextlib import contextmanager
import errno
from functools import lru_cache
from operator import itemgetter
import os
from pathlib import Path
import re
import stat
import sys
import time
import unicodedata

if __name__ == '__main__':
    # The isolated worker has no current-directory or user site imports.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SCAN_BUDGET = 60000
PATH_BUDGET = 8 * 1024 * 1024
FIRST_PAGE = 200
SCAN_SECONDS = 4
NATIVE_RANK_MIN = 4096


def folded(text):
    if text.isascii():
        return text.lower()
    return ''.join(c for c in unicodedata.normalize('NFD', text.casefold()) if not unicodedata.combining(c))


@lru_cache(maxsize=128)
def file_type(suffix):
    # Most searches don't filter by type. Load the desktop's extension
    # rules only when needed and avoid classifying the same suffix per row.
    from monet_files.desktop import group_name
    return group_name('file' + suffix, False)


def matches_name(name, directory, words, kind):
    """Use the same literal name and type filters for both live and cached results."""
    if (kind == 'folders' and not directory) or (kind not in ('all', 'folders') and directory):
        return False
    label = folded(name)
    for word in words:
        if word not in label:
            return False
    return kind in ('all', 'folders', 'files') or file_type(os.path.splitext(name)[1].lower()) == kind


@contextmanager
def directory_entries(path, device, inode, *, root):
    # A queued folder may have been replaced. Follow an explicitly chosen
    # root only, and check the opened directory before reading any children.
    flags = os.O_DIRECTORY | os.O_RDONLY
    fd = os.open(path, flags if root else flags | os.O_NOFOLLOW)
    try:
        opened = os.fstat(fd)
        if opened.st_dev != device or opened.st_ino != inode:
            raise OSError(errno.ESTALE, 'Folder changed during search')
        with os.scandir(fd) as entries:
            yield entries
    finally:
        os.close(fd)


def search(folder, query, recursive, kind, details=False, *, limit=FIRST_PAGE, budget=SCAN_BUDGET, seconds=SCAN_SECONDS,
           preview=None, path_budget=PATH_BUDGET):
    """Prefer nearby results. Skip hidden entries, links and other filesystems."""
    words = folded(query).split()
    if not words:
        return [], 'empty'
    started = time.monotonic()
    deadline = started + seconds
    root = str(Path(folder))
    origin = os.stat(root)
    device = origin.st_dev
    queue = deque([(root, origin.st_ino)])
    matches, status = [], 'done'

    def finish(state):
        if not os.path.samestat(origin, os.stat(root)):
            raise OSError(errno.ESTALE, 'Folder changed during search')
        return matches, state

    while queue:
        if time.monotonic() >= deadline:
            return finish('limit')
        path, inode = queue.popleft()
        # Send nearby hits before a slow child can delay even a single
        # result. Keep the preview stable until the full snapshot arrives.
        if preview and path != root and matches:
            preview(matches[:FIRST_PAGE])
            preview = None
        try:
            with directory_entries(path, device, inode, root=path == root) as entries:
                for entry in entries:
                    budget -= 1
                    now = time.monotonic()
                    if budget < 0 or now >= deadline:
                        return finish('limit')
                    if preview and matches and now - started >= (.12 if len(matches) >= FIRST_PAGE else .25):
                        preview(matches[:FIRST_PAGE])
                        preview = None
                    if entry.name.startswith('.') or entry.is_symlink():
                        continue
                    try:
                        directory = entry.is_dir(follow_symlinks=False)
                        match = matches_name(entry.name, directory, words, kind)
                        if not match and not (directory and recursive):
                            continue
                        info = entry.stat(follow_symlinks=False)
                        expected = stat.S_IFDIR if directory else stat.S_IFREG
                        if info.st_dev != device or stat.S_IFMT(info.st_mode) != expected:
                            continue
                        name = os.path.join(path, entry.name)
                        if directory and recursive:
                            queue.append((name, info.st_ino))
                        if not match:
                            continue
                        path_budget -= len(os.fsencode(name))
                        if path_budget < 0 or len(matches) >= limit:
                            return finish('limit')
                        row = (name, directory)
                        if details:
                            row += (None if directory else info.st_size, info.st_mtime_ns)
                        matches.append(row)
                    except OSError as error:
                        if error.errno in (errno.ENODEV, errno.ENXIO):
                            raise
                        status = 'partial'
        except OSError as error:
            if path == root or error.errno in (errno.ENODEV, errno.ENXIO):
                raise
            status = 'partial'
    return finish(status)


def natural(text):
    return tuple(int(part) if i % 2 else part for i, part in enumerate(re.split(r'(\d+)', text.casefold())))


@lru_cache(maxsize=1)
def _native_ranker():
    # Only load the library shipped beside this worker, never from the
    # folder being searched. Older or source-only installations still work.
    try:
        import ctypes
        rank = ctypes.CDLL(str(Path(__file__).resolve().with_name('libmonet_find.so'))).monet_find_ranks_v1
    except (ImportError, OSError, AttributeError):
        return None
    rank.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_uint32), ctypes.c_size_t]
    rank.restype = ctypes.c_bool
    return rank


def _ranks(labels):
    # Keep previews and small searches free of native loading costs.
    if len(labels) >= NATIVE_RANK_MIN and (rank := _native_ranker()) is not None:
        import ctypes
        ordered = sorted(labels)  # Original spelling breaks ties in the stable sort.
        text = '\0'.join(ordered).casefold()
        if not text.isascii():
            # Match Python's \d and int() for mixed decimal scripts too.
            text = re.sub(r'[^\D0-9]', lambda m: str(unicodedata.decimal(m[0])), text)
        data = text.encode('utf-8', 'surrogatepass')
        ranks = (ctypes.c_uint32 * len(ordered))()
        if rank(data, len(data), ranks, len(ranks)):
            return dict(zip(ordered, ranks))
    return {text: i for i, text in enumerate(sorted(labels, key=lambda text: (natural(text), text)))}


def snapshot(folder, matches):
    """Sort near matches first. Compute natural sort ranks off the UI thread
    so changing a column is just an integer sort over the same snapshot."""
    prefix = os.path.join(str(Path(folder)), '')
    rows = []
    for path, directory, size, modified in matches:
        parent, _, name = path.removeprefix(prefix).rpartition(os.sep)
        rows.append([name, parent, directory, size, modified])
    names = _ranks({row[0] for row in rows})
    locations = _ranks({row[1] for row in rows})
    for row in rows:
        row.append(names[row[0]])
        row.append(locations[row[1]])
    if len(locations) == 1 and len(names) == len(rows):
        # In a single folder the name ranks already form a permutation.
        # Reuse it, then keep directories first without building tuple keys.
        ordered = [None] * len(rows)
        for row in rows:
            ordered[row[5]] = row
        ordered.sort(key=itemgetter(2), reverse=True)
        return ordered
    rows.sort(key=lambda row: (row[1].count(os.sep) if row[1] else -1, not row[2], row[5], row[6]))
    return rows


if __name__ == '__main__':
    import json
    try:
        os.nice(10)
        folder, query, recursive, kind = json.load(sys.stdin)

        def first_page(matches):
            print(json.dumps(['preview', snapshot(folder, matches)]), flush=True)

        matches, state = search(folder, query, recursive, kind, True, limit=SCAN_BUDGET, preview=first_page)
        # Bound each decode in the reader. The preview stays usable
        # until the last batch arrives, with no row changes in between.
        rows = snapshot(folder, matches)
        for offset in range(0, len(rows), 512):
            print(json.dumps(['rows', rows[offset:offset + 512]]))
        print(json.dumps(['done', state]))
    except OSError as error:
        print(json.dumps(['error', error.errno]))
        sys.exit(1)
