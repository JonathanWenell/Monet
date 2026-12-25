"""Bounded, on-demand filename search. The worker never loads Qt."""
from collections import deque
import json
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
from monet_files.desktop import group_name

SCAN_BUDGET = 60000
PATH_BUDGET = 8 * 1024 * 1024
FIRST_PAGE = 200


def folded(text):
    if text.isascii():
        return text.lower()
    return ''.join(c for c in unicodedata.normalize('NFD', text.casefold()) if not unicodedata.combining(c))


def matches_name(name, directory, words, kind):
    """Use the same literal name and type filters for both live and cached results."""
    if (kind == 'folders' and not directory) or (kind not in ('all', 'folders') and directory):
        return False
    label = folded(name)
    for word in words:
        if word not in label:
            return False
    return kind in ('all', 'folders', 'files') or group_name(name, False) == kind


def search(folder, query, recursive, kind, details=False, *, limit=FIRST_PAGE, budget=SCAN_BUDGET, seconds=4,
           preview=None, path_budget=PATH_BUDGET):
    """Prefer nearby results. Skip hidden entries, links and other filesystems."""
    words = folded(query).split()
    if not words:
        return [], 'empty'
    root = Path(folder)
    device = root.stat().st_dev
    queue = deque([root])
    started = time.monotonic()
    deadline = started + seconds
    matches, status = [], 'done'
    while queue:
        if time.monotonic() >= deadline:
            return matches, 'limit'
        path = queue.popleft()
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    budget -= 1
                    now = time.monotonic()
                    if budget < 0 or now >= deadline:
                        return matches, 'limit'
                    if preview and len(matches) >= FIRST_PAGE and now - started >= 0.12:
                        preview(matches[:FIRST_PAGE])
                        preview = None
                    if entry.name.startswith('.') or entry.is_symlink():
                        continue
                    try:
                        directory = entry.is_dir(follow_symlinks=False)
                        if directory and recursive:
                            if entry.stat(follow_symlinks=False).st_dev != device:
                                continue
                            queue.append(Path(entry.path))
                        # Filter before the result cap so unrelated matches
                        # cannot hide a document further down the tree.
                        if not matches_name(entry.name, directory, words, kind):
                            continue
                        info = entry.stat(follow_symlinks=False)
                        expected = stat.S_IFDIR if directory else stat.S_IFREG
                        if info.st_dev != device or stat.S_IFMT(info.st_mode) != expected:
                            continue
                        path_budget -= len(os.fsencode(entry.path))
                        if path_budget < 0 or len(matches) >= limit:
                            return matches, 'limit'
                        row = (entry.path, directory)
                        if details:
                            row += (None if directory else info.st_size, info.st_mtime_ns)
                        matches.append(row)
                    except OSError:
                        status = 'partial'
        except OSError:
            if path == root:
                raise
            status = 'partial'
    return matches, status


def natural(text):
    return tuple(int(part) if i % 2 else part for i, part in enumerate(re.split(r'(\d+)', text.casefold())))


def snapshot(folder, matches):
    """Sort near matches first. Compute natural sort ranks off the UI thread
    so changing a column is just an integer sort over the same snapshot."""
    prefix = os.path.join(str(Path(folder)), '')
    rows = []
    for path, directory, size, modified in matches:
        parent, _, name = path.removeprefix(prefix).rpartition(os.sep)
        rows.append([name, parent, directory, size, modified])
    for column in (0, 1):
        labels = sorted({row[column] for row in rows}, key=lambda text: (natural(text), text))
        ranks = {text: rank for rank, text in enumerate(labels)}
        for row in rows:
            row.append(ranks[row[column]])
    rows.sort(key=lambda row: (row[1].count(os.sep) if row[1] else -1, not row[2], row[5], row[6]))
    return rows


if __name__ == '__main__':
    try:
        os.nice(10)
        folder, query, recursive, kind = json.load(sys.stdin)

        def first_page(matches):
            print(json.dumps(['preview', snapshot(folder, matches)]), flush=True)

        matches, state = search(folder, query, recursive, kind, True, limit=SCAN_BUDGET, preview=first_page)
        # Bound each decode in the UI process. The preview stays usable
        # until the last batch arrives, with no row changes in between.
        rows = snapshot(folder, matches)
        for offset in range(0, len(rows), 512):
            print(json.dumps(['rows', rows[offset:offset + 512]]))
        print(json.dumps(['done', state]))
    except OSError:
        sys.exit(1)
