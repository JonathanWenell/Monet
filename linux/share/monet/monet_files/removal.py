"""Close only the current account's verified users of selected local items."""
from contextlib import ExitStack
import os
from pathlib import Path
import select
import signal
import stat
import time

from .strings import tr


def file_key(info):
    return info.st_dev, info.st_ino


def locks(files):
    """Advisory write locks held by processes on specifically selected files."""
    result = {}
    try:
        for line in Path('/proc/locks').read_text().splitlines():
            fields = line.split()
            if len(fields) < 6 or fields[3] != 'WRITE' or not fields[4].isdigit():
                continue
            major, minor, inode = fields[5].split(':')
            key = os.makedev(int(major, 16), int(minor, 16)), int(inode)
            if key in files:
                result[int(fields[4])] = key
    except (OSError, ValueError):
        pass
    return result


def writing(proc, candidates):
    """Include open writers without advisory locks. Never open a selected document."""
    try:
        with os.scandir(proc / 'fd') as handles:
            for handle in handles:
                try:
                    match = candidates.get(os.readlink(handle.path))
                    if not match:
                        continue
                    path, identity = match
                    with (proc / 'fdinfo' / handle.name).open() as details:
                        flags = next(line for line in details if line.startswith('flags:'))
                    if int(flags.split()[1], 8) & os.O_ACCMODE and file_key(handle.stat()) == identity:
                        return path
                except (OSError, StopIteration, ValueError, IndexError):
                    continue  # The descriptor may already have closed.
    except OSError:
        pass
    return None


def running(paths, *, writers=False):
    """Match file identities, never process names or an arbitrary argument."""
    files, folders = {}, {}
    for path in paths:
        try:
            info = path.lstat()
            if info.st_uid != os.getuid() or stat.S_ISLNK(info.st_mode):
                continue
            if stat.S_ISREG(info.st_mode):
                files[file_key(info)] = path
            elif stat.S_ISDIR(info.st_mode) and path not in (Path.home(), Path('/')):
                folders[path.resolve(strict=True)] = file_key(info)
        except (OSError, RuntimeError):
            continue
    locked = locks(files) if files else {}
    if not (files or folders):
        return {}
    candidates = {str(path): (path, key) for key, path in files.items()} if writers else {}
    matches = {}
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or int(proc.name) in (1, os.getpid(), os.getppid()):
            continue
        pid = int(proc.name)
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            exe = Path(os.readlink(proc / 'exe'))
            if not exe.is_absolute():
                continue
            key = file_key((proc / 'exe').stat())
            target = files.get(locked.get(pid)) or files.get(key)
            if not target and candidates:
                target = writing(proc, candidates)
            if not target and folders:
                target = next((p for p in exe.parents if p in folders and file_key(p.stat()) == folders[p]), None)
            if not target and any(parent.name.startswith('.mount_') for parent in exe.parents):
                # AppImages run the program inside a temporary FUSE mount.
                # Ignore inherited APPIMAGE variables in unrelated children.
                with (proc / 'environ').open('rb') as stream:
                    env = dict(pair.split(b'=', 1) for pair in stream.read(131072).split(b'\0')
                               if pair.startswith((b'APPIMAGE=', b'APPDIR=')))
                if env.get(b'APPIMAGE') and env.get(b'APPDIR'):
                    image = Path(os.fsdecode(env[b'APPIMAGE']))
                    mount = Path(os.fsdecode(env[b'APPDIR']))
                    if (mount.name.startswith('.mount_') and mount in exe.parents and image.is_absolute()
                            and image in files.values() and os.access(image, os.X_OK)):
                        target = files.get(file_key(image.stat()))
            if not target and files and (exe.name in ('sh', 'bash', 'dash', 'node', 'perl', 'ruby')
                                         or exe.name.startswith('python')):
                # Interpreter scripts must be the program operand, never a document.
                with (proc / 'cmdline').open('rb') as stream:
                    argv = stream.read(8192).split(b'\0')
                if len(argv) > 1 and argv[1].startswith(b'/'):
                    script = Path(os.fsdecode(argv[1]))
                    if script in files.values() and os.access(script, os.X_OK):
                        target = files.get(file_key(script.stat()))
            if target:
                started = (proc / 'stat').read_text(errors='replace').rsplit(')', 1)[1].split()[19]
                matches[pid] = (started, key, exe.name, target)
        except (OSError, IndexError):
            continue
    return matches


def close_programs(paths, confirm=None, timeout=4):
    """Portable-app uninstall only. Files requests a window close in prepare()."""
    paths = list(map(Path, paths))
    matches = running(paths)
    if not matches:
        return True
    if confirm and not confirm(matches, False):
        return False
    with ExitStack() as stack:
        handles = {}
        for pid in matches:
            try:
                handles[pid] = os.pidfd_open(pid)
                stack.callback(os.close, handles[pid])
            except ProcessLookupError:
                continue
            except (OSError, AttributeError):
                return False
        live = running(paths)
        if any(pid not in handles or matches.get(pid) != row for pid, row in live.items()):
            return False
        pending = set()
        for pid in live:
            try:
                signal.pidfd_send_signal(handles[pid], signal.SIGTERM)
                pending.add(handles[pid])
            except ProcessLookupError:
                pass
            except OSError:
                return False
        deadline = time.monotonic() + timeout
        while pending and time.monotonic() < deadline:
            ready, _, _ = select.select(list(pending), [], [], max(0, deadline - time.monotonic()))
            pending.difference_update(ready)
    return not running(paths)


def owner_window(libexec, pid, expected=None):
    """Use Monet's existing KWin bridge. Never guess which of several windows to close."""
    import json
    import runpy
    if libexec is None:
        return None
    try:
        script = runpy.run_path(str(libexec / 'monet-resume'))['kwin_script']
        return script("""
const owners = workspace.windowList().filter(w => !w.deleted && w.pid === %d
    && (w.normalWindow || w.dialog));
const w = owners.length === 1 ? owners[0] : null;
const id = w && w.normalWindow && !w.transient && !w.dialog && w.closeable ? String(w.internalId) : null;
if (id && id === %s) w.closeWindow();
reply(id);
""" % (int(pid), json.dumps(expected)))
    except (OSError, RuntimeError, KeyError, ImportError):
        return None  # The owner can still be closed manually and checked again.


def review_removal(paths, review, window):
    """Retry the original selection only. A window close never implies consent to discard."""
    def identities():
        return [file_key(path.lstat()) for path in paths]

    initial = identities()
    owners = running(paths, writers=True)
    requested = False
    while owners:
        pid = next(iter(owners)) if len(owners) == 1 else None
        handle = window(pid) if pid and not requested else None
        choice = review(owners, bool(handle))
        if choice not in ('close', 'retry') or identities() != initial:
            return False
        live = running(paths, writers=True)
        if any(owners.get(key) != row for key, row in live.items()):
            return False
        if choice == 'close' and handle and pid in live:
            # KWin rechecks the exact window ID, PID and any open dialog.
            # Leave Save/Discard/Cancel to the app. Retry never sends a second close.
            window(pid, handle)
            requested = True
        owners = live
    return identities() == initial


def prepare(paths, parent=None, *, libexec=None):
    """The native caller still owns deletion, undo and Trash confirmation."""
    app = None
    cancelled = False

    def application():
        nonlocal app
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(['monet-files'])

    def review(matches, can_close):
        nonlocal cancelled
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox
        application()
        dialog = QMessageBox(parent)
        dialog.setWindowTitle(tr('Files'))
        dialog.setTextFormat(Qt.PlainText)
        dialog.setText(tr('An app is using the selection'))
        rows = sorted({f'{name} (PID {pid})  ·  {target}' for pid, (_, _, name, target) in matches.items()})
        hint = (tr('Close the app normally, or save your work and close the file yourself. Then retry.')
                if can_close else tr('Finish saving or closing the file in the app, then retry.'))
        dialog.setInformativeText('\n'.join(rows[:8]) + '\n\n' + hint)
        if len(rows) > 8:
            dialog.setDetailedText('\n'.join(rows))
        close = dialog.addButton(tr('Close app'), QMessageBox.ActionRole) if can_close else None
        retry = dialog.addButton(QMessageBox.Retry)
        cancel = dialog.addButton(QMessageBox.Cancel)
        dialog.setDefaultButton(cancel)
        dialog.setEscapeButton(cancel)
        dialog.exec()
        if close and dialog.clickedButton() == close:
            return 'close'
        if dialog.clickedButton() == retry:
            return 'retry'
        cancelled = True
        return 'cancel'

    try:
        def window(pid, expected=None):
            application()
            return owner_window(libexec, pid, expected)
        if review_removal(list(map(Path, paths)), review, window):
            return True
    except OSError:
        pass
    if not cancelled:
        from PySide6.QtWidgets import QMessageBox
        application()
        QMessageBox.warning(parent, tr('Item was kept'), tr('An app is still running or the selection changed. Refresh and try again.'))
    return False
