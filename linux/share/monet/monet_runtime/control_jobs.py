"""Account-local, cancellable work for Settings; never needs a root helper."""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import uuid


class Problem(Exception):
    pass


def command(*args, timeout=15):
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=timeout, env=dict(os.environ, LC_ALL="C"))
    except FileNotFoundError:
        raise Problem(f"{args[0]} is not installed.") from None
    except subprocess.TimeoutExpired:
        raise Problem("The device or service did not respond in time. Refresh and try again.") from None
    if result.returncode:
        raise Problem((result.stderr.strip() or result.stdout.strip() or "The operation failed.")[:600])
    return result.stdout


def unhex(value):
    if not re.fullmatch(r"(?:[0-9a-f]{2}){1,8192}", value):
        raise Problem("Choose a valid file or device.")
    value = bytes.fromhex(value).decode("utf-8")
    if "\0" in value:
        raise Problem("Invalid path.")
    return value


def atomic_json(path, data):
    temp = path.with_suffix(".new-" + uuid.uuid4().hex)
    try:
        with temp.open("x", encoding="utf-8") as stream:
            os.chmod(temp, 0o600)
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class Jobs:
    def __init__(self, kind, root=None):
        if kind not in ("restore", "scan", "setup-usb"):
            raise Problem("Unknown operation.")
        self.kind = kind
        self.root = Path(root or Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "monet/settings-jobs") / kind
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.status_file = self.root / "status.json"

    def lock(self):
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NONBLOCK | os.O_NOFOLLOW
        fd = os.open(self.root / "worker.lock", flags, 0o600)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise OSError("Invalid worker lock")
        stream = os.fdopen(fd, "a")
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            stream.close()
            raise Problem("An operation is already running.") from None
        except OSError:
            stream.close()
            raise
        return stream

    def status(self):
        if self.kind == "setup-usb":
            return self.usb_status()
        try:
            data = json.loads(self.status_file.read_text())
        except (OSError, ValueError):
            return {"ok": True, "state": "idle"}
        if data.get("state") in ("running", "starting"):
            try:
                with self.lock():
                    # The worker may have finished between our read and lock.
                    data = json.loads(self.status_file.read_text())
                    if data.get("state") in ("running", "starting"):
                        self.cleanup_staging(data.get("staging"))
                        self.cleanup_pages(data.get("stagingDirectory"))
                        message = ("Interrupted. Installed apps are kept; retry unfinished apps."
                                   if data.get("operation") == "apps" else
                                   "Interrupted. Completed files are safe; you can preview and retry.")
                        data.update(state="interrupted", message=message)
                        atomic_json(self.status_file, data)
            except Problem:
                pass
        return dict(data, ok=True)

    def usb_status(self):
        """A missing progress file cannot establish that the stick is safe to remove."""
        try:
            lease = self.lock()
        except Problem:
            lease = None
        try:
            try:
                fd = os.open(self.status_file, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
                with os.fdopen(fd, "rb") as stream:
                    info = os.fstat(fd)
                    if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
                        raise ValueError()
                    data = json.loads(stream.read(65537))
                if not isinstance(data, dict) or not isinstance(data.get("message", ""), str):
                    raise ValueError()
            except FileNotFoundError:
                data = {"state": "idle"}
            except (OSError, ValueError, RecursionError):
                data = {}
            state = data.get("state")
            if lease is None:
                # The worker may still be starting or flushing its last update.
                if state in ("starting", "running"):
                    return dict(data, ok=True)
                return {"ok": True, "state": "running"}
            if state not in ("idle", "done", "failed", "interrupted"):
                from .setup_usb import tr
                data.update(state="interrupted", message=tr(
                    "Couldn’t finish checking the USB stick. Reconnect it and try Check & repair before booting."))
            return dict(data, ok=True)
        finally:
            if lease is not None:
                lease.close()

    def cleanup_staging(self, path):
        if not path:
            return
        path = Path(path)
        prefix = ".monet-restore-" if self.kind == "restore" else ".monet-scan-"
        if not path.is_absolute() or not path.name.startswith(prefix):
            return
        try:
            # A stale staging path never authorizes following a symlink or
            # removing another account's file after an interrupted operation.
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                info = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid():
                    os.unlink(path.name, dir_fd=fd)
            finally:
                os.close(fd)
        except OSError:
            pass

    def update(self, **data):
        atomic_json(self.status_file, dict(ok=True, **data))

    def cleanup_pages(self, path):
        if self.kind != "scan" or not path:
            return
        path = Path(path)
        if path.parent != self.root or not path.name.startswith(".monet-scan-pages-"):
            return
        try:
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid():
                shutil.rmtree(path)
        except OSError:
            pass

    def start(self, request, *, usb_worker=None):
        lock = self.lock()
        try:
            try:
                # A USB start never retries work or cleans up paths from saved state.
                previous = {} if self.kind == "setup-usb" else json.loads(self.status_file.read_text())
            except (OSError, ValueError):
                previous = {}
            if request.get("retryOf"):
                if previous.get("id") != request["retryOf"]:
                    raise Problem("The restore job changed. Refresh its status.")
            if previous.get("state") in ("running", "starting"):
                self.cleanup_staging(previous.get("staging"))
                self.cleanup_pages(previous.get("stagingDirectory"))
            request_id = uuid.uuid4().hex
            request = dict(request, id=request_id)
            if self.kind == "setup-usb":
                # The reviewed operation and one-use drive token go directly to
                # monet-quick. Never replay a disk operation from saved state.
                if not usb_worker:
                    raise Problem("Choose the USB stick again.")
                worker_args = usb_worker
            else:
                atomic_json(self.root / "request.json", request)
                worker_args = [str(Path(__file__).resolve()), self.kind, str(self.root.parent)]
            (self.root / "cancel").unlink(missing_ok=True)
            detail = {"operation": "apps", "apps": request["apps"], "total": len(request["apps"])} if request.get("operation") == "apps" else {}
            self.update(state="starting", message="Starting…", completed=0, id=request_id, **detail)
            # Inherit the held flock: status and a second Settings process cannot
            # race the worker's startup. No subprocess PID is used as authority.
            process = subprocess.Popen([sys.executable, *worker_args, str(lock.fileno())], pass_fds=(lock.fileno(),),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            threading.Thread(target=process.wait, daemon=True).start()
        finally:
            lock.close()
        return self.status()

    def cancel(self):
        (self.root / "cancel").touch(mode=0o600)
        return self.status()

    def check_cancel(self):
        if (self.root / "cancel").exists():
            raise Problem("Cancelled. Completed files are safe.")


def worker(kind, root, fd):
    jobs = Jobs(kind, root)
    # Keep the inherited lock until all publication/cleanup has finished.
    with os.fdopen(int(fd), "a"):
        try:
            request = json.loads((jobs.root / "request.json").read_text())
            if kind == "restore":
                if request.get("operation") == "apps":
                    from app_restore import restore
                else:
                    from guided_restore import restore
                result = restore(request, jobs)
            else:
                if request.get("operation") == "document":
                    from scan_document import scan
                else:
                    from printer_controls import scan
                result = scan(request, jobs)
            jobs.update(**dict(result, state=result.get("state", "done")))
        except Exception as exc:
            cancelled = (jobs.root / "cancel").exists()
            current = jobs.status()
            current.pop("ok", None)
            current.pop("staging", None)
            current.pop("stagingDirectory", None)
            jobs.update(**dict(current, state="cancelled" if cancelled else "failed", message=str(exc)[:600]))


if __name__ == "__main__":
    worker(*sys.argv[1:])
