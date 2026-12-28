"""On-demand cleanup candidates; no personal file is deleted by a scan."""
import hashlib
import heapq
import json
import os
from pathlib import Path
import stat
import subprocess
import time
from urllib.parse import quote_from_bytes


def local_url(path):
    """Encode local paths without loading the HTTP client in the scan worker."""
    return 'file://' + quote_from_bytes(os.fsencode(Path(path).absolute()))


def unused_refs():
    try:
        import gi
        gi.require_version('Flatpak', '1.0')
        from gi.repository import Flatpak
        installations = [('user', Flatpak.Installation.new_user(None))]
        for installation in Flatpak.get_system_installations(None):
            ident = installation.get_id()
            installations.append(('system' if not ident or ident == 'default' else ident, installation))
        rows = []
        for name, installation in installations:
            for ref in installation.list_unused_refs(None, None):
                if ref.get_kind() != Flatpak.RefKind.RUNTIME: continue
                rows.append(dict(installation=name, ref=ref.format_ref(), name=ref.get_name(), size=ref.get_installed_size()))
        return rows
    except (ImportError, ValueError, RuntimeError):
        return None
    except Exception:
        # GError is not available without GI. Unknown is distinct from no candidates.
        return None


def token(rows):
    return hashlib.sha256(json.dumps(sorted(rows, key=lambda row: (row['installation'], row['ref'])), sort_keys=True).encode()).hexdigest()


def support_files():
    rows = unused_refs()
    return dict(unused=rows if rows is not None else [], unusedKnown=rows is not None,
                token=token(rows) if rows else '')


def older_downloads(downloads, now=None):
    largest = []
    complete = True
    limited = False
    now = time.time() if now is None else now
    try:
        with os.scandir(downloads) as entries:
            for index, entry in enumerate(entries):
                if index >= 5000:
                    limited = True
                    break
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue  # A browser can finish and rename a download mid-scan.
                except OSError:
                    complete = False
                    continue
                if stat.S_ISREG(info.st_mode) and now - info.st_mtime >= 90 * 86400:
                    # Preserve directory order on ties. Build URLs only for
                    # the 30 rows the review can show.
                    row = (info.st_size, -index, entry.name, entry.path)
                    if len(largest) < 30:
                        heapq.heappush(largest, row)
                    else:
                        heapq.heappushpop(largest, row)
    except FileNotFoundError:
        # A fresh profile may not have a Downloads folder yet.
        return dict(downloads='', oldDownloads=[], downloadsKnown=True)
    except OSError:
        complete = False
    return dict(downloads=local_url(downloads), downloadsKnown=complete, downloadsLimited=limited,
                oldDownloads=[dict(name=name, size=size, url=local_url(path))
                              for size, _, name, path in sorted(largest, reverse=True)])


def app_cache(cache):
    cache = Path(cache)
    cache_size = None
    try:
        if stat.S_ISDIR(cache.stat().st_mode):
            out = subprocess.run(['nice', '-n', '15', 'du', '-sx', '-B1', '--', str(cache)],
                                 capture_output=True, text=True, timeout=4)
            if out.returncode == 0: cache_size = int(out.stdout.split()[0])
    except FileNotFoundError as error:
        if error.filename == str(cache):
            return dict(cache='', cacheSize=0)
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        pass
    return dict(cache=local_url(cache), cacheSize=cache_size)


def scan(home, downloads, cache, now=None):
    return dict(ok=True, home=local_url(home), **support_files(),
                **older_downloads(downloads, now), **app_cache(cache))


def sections(requested, downloads_dir, cache, index_review):
    """Report independent reads as they finish, using one short-lived helper."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    checks = {
        'index': lambda: dict(searchIndex=index_review()),
        'apps': support_files,
        'downloads': lambda: older_downloads(downloads_dir()),
        'cache': lambda: app_cache(cache),
    }
    with ThreadPoolExecutor(max_workers=len(checks)) as pool:
        tasks = {pool.submit(check): key for key, check in checks.items() if key in requested}
        for task in as_completed(tasks):
            try:
                result = dict(ok=True, **task.result())
            except Exception:
                # A failed check must never suppress unrelated results.
                result = dict(ok=False)
            yield tasks[task], result


def cleanup(expected, run):
    rows = unused_refs()
    if rows is None: return dict(ok=False, problem='unavailable')
    if token(rows) != expected: return dict(ok=False, problem='changed')
    for installation in sorted({row['installation'] for row in rows}):
        scope = '--' + installation if installation in ('user', 'system') else '--installation=' + installation
        # Let Flatpak re-evaluate usage within its own transaction. Never force
        # removal of a reviewed ref that an app started using since the scan.
        if run('flatpak', 'uninstall', scope, '--unused', '--noninteractive', '-y', timeout=600) is None:
            return dict(ok=False, problem='cleanup')
    after = unused_refs()
    remaining = {(row['installation'], row['ref']) for row in after} if after is not None else None
    return dict(ok=remaining is not None and not any((row['installation'], row['ref']) in remaining for row in rows))
