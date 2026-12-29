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


def running(paths):
    """Match executable paths, never process names or an arbitrary argument."""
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
    """Compare again after review and bind each signal to a live PID handle."""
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
        for sig in (signal.SIGTERM, signal.SIGKILL):
            live = running(paths)
            if not live:
                return True
            if any(pid not in handles or matches.get(pid) != row for pid, row in live.items()):
                return False
            if sig == signal.SIGKILL and (not confirm or not confirm(live, True)):
                return False
            if sig == signal.SIGKILL and running(paths) != live:
                return not running(paths)
            pending = set()
            for pid in live:
                try:
                    signal.pidfd_send_signal(handles[pid], sig)
                    pending.add(handles[pid])
                except ProcessLookupError:
                    pass
                except OSError:
                    return False
            deadline = time.monotonic() + timeout
            while pending and time.monotonic() < deadline:
                ready, _, _ = select.select(list(pending), [], [], max(0, deadline - time.monotonic()))
                pending.difference_update(ready)
            if not pending:
                break
    return not running(paths)


def prepare(paths, parent=None):
    """The native caller still owns deletion, undo and Trash confirmation."""
    app = None
    cancelled = False
    paths = list(map(Path, paths))

    def identities():
        return [file_key(path.lstat()) for path in paths]

    def review(matches, force):
        nonlocal app, cancelled
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication(['monet-files'])
        dialog = QMessageBox(parent)
        dialog.setWindowTitle(tr('Files'))
        dialog.setTextFormat(Qt.PlainText)
        dialog.setText(tr('Force quit these apps?') if force else tr('Close these apps to continue?'))
        rows = sorted({name + '  ·  ' + str(target) for _, _, name, target in matches.values()})
        dialog.setInformativeText('\n'.join(rows[:8]) + '\n\n' + tr('Save your work first. Unsaved changes may be lost.'))
        if len(rows) > 8:
            dialog.setDetailedText('\n'.join(rows))
        accept = dialog.addButton(tr('Force quit') if force else tr('Close and continue'), QMessageBox.AcceptRole)
        dialog.addButton(QMessageBox.Cancel)
        dialog.setDefaultButton(QMessageBox.Cancel)
        dialog.exec()
        cancelled = dialog.clickedButton() != accept
        return not cancelled

    try:
        before = identities()
        if close_programs(paths, review) and before == identities():
            return True
    except OSError:
        pass
    if not cancelled:
        from PySide6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication(['monet-files'])
        QMessageBox.warning(parent, tr('Item was kept'), tr('An app is still running or the selection changed. Refresh and try again.'))
    return False
