"""One window per Monet app and login, with a Qt-free path for repeat opens."""
import fcntl
import os
import stat
import struct
import time

# A repeat launch only needs a local stream. Avoid loading the high-level
# networking, DNS and selector helpers in each short-lived process.
try:
    import _socket as socket
except ImportError:
    import socket


def _forward(path, page):
    """Use the existing QLocalSocket wire format. Never replay a partial send."""
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        client.settimeout(0.5)
        try:
            client.connect(path)
        except (FileNotFoundError, ConnectionRefusedError, ConnectionResetError):
            return False
        # Older versions listened in the shared temporary directory.
        _, uid, _ = struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != os.getuid():
            return False
        token = os.environ.get("XDG_ACTIVATION_TOKEN", "")
        data = (token + "\n" + page + "\n").encode()
        try:
            sent = client.send(data)
        except (BrokenPipeError, ConnectionResetError):
            return False  # The old window quit before accepting any bytes.
        if not sent:
            return False
        if sent < len(data):
            # A failure here must not launch a second installer review.
            client.sendall(data[sent:])
        return True
    finally:
        client.close()


def _reserve(fd, kind, timeout=10):
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    except BlockingIOError:
        pass

    # A previous click is starting Qt. Let Linux wake waiting launchers
    # on lock release, rather than racing their independent polling timers.
    # This runs on the main thread of the standalone launcher, before Qt.
    try:
        import _signal as signal  # Already loaded by the CPython launcher.
    except ImportError:
        import signal

    def expired(*_):
        raise TimeoutError(f"Timed out opening Monet {kind}")

    if (signal.getsignal(signal.SIGALRM) == signal.SIG_DFL
            and signal.getitimer(signal.ITIMER_REAL) == (0, 0)
            and signal.SIGALRM not in signal.pthread_sigmask(signal.SIG_BLOCK, ())):
        try:
            previous = signal.signal(signal.SIGALRM, expired)
        except ValueError:
            pass  # An embedded caller on a worker thread.
        else:
            try:
                signal.setitimer(signal.ITIMER_REAL, timeout)
                fcntl.flock(fd, fcntl.LOCK_EX)
                return
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, previous)

    # Leave an existing alarm, handler or signal mask alone.
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            expired()
        time.sleep(min(0.025, remaining))
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            pass


def _address(kind):
    name = f"monet-{kind}-{os.getuid()}"
    temp = os.environ.get("TMPDIR") or "/tmp"
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    directory = runtime or os.path.join(temp, f"monet-{os.getuid()}")
    os.makedirs(directory, mode=0o700, exist_ok=True)
    info = os.lstat(directory)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Monet needs a private runtime directory")
    return os.path.join(directory, name), temp, runtime


def forward_running(kind, page):
    """Try the current session only. Leave startup and legacy sockets to claim()."""
    path, _, _ = _address(kind)
    return _forward(path, page)


def claim(kind, page=""):
    """Forward to a ready window or reserve its place until the UI can receive requests."""
    path, temp, runtime = _address(kind)
    if _forward(path, page):
        return None
    # Hold the lock only through startup. A failed launch releases it on exit,
    # so another pending start can take over without removing a live socket.
    fd = os.open(path + ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        _reserve(fd, kind)
        if _forward(path, page):
            return None
        legacy = os.path.join(temp, os.path.basename(path))
        # A nested desktop can inherit the same uid and lose TMPDIR when
        # its compositor starts. Never send its requests to the host's /tmp.
        shared = os.path.normpath(temp) == "/tmp"
        if legacy != path and (not shared or not runtime or os.path.normpath(runtime) == f"/run/user/{os.getuid()}"):
            try:
                old = os.lstat(legacy)
            except OSError:
                old = None
            if old and stat.S_ISSOCK(old.st_mode) and old.st_uid == os.getuid() and _forward(legacy, page):
                return None
        start = PendingWindow(path, fd)
        fd = None
        return start
    finally:
        if fd is not None:
            os.close(fd)


class PendingWindow:
    def __init__(self, path, lock):
        self.path = path
        self.lock = lock

    def listen(self, helper):
        """Publish the socket only after the QML window has connected its signals."""
        from PySide6.QtCore import QCoreApplication, QTimer
        from PySide6.QtNetwork import QLocalServer, QLocalSocket
        server = QLocalServer(helper)
        server.setSocketOptions(QLocalServer.UserAccessOption)

        def receive():
            client = server.nextPendingConnection()

            def read():
                data = bytes(client.readAll())
                client.deleteLater()
                # Both lines must be terminated, even for an empty token and
                # page. A file name in the second field can itself span lines.
                if not data.endswith(b"\n") or b"\n" not in data[:-1] or b"\0" in data:
                    return
                token, _, page = data.decode(errors="replace").partition("\n")
                if token.strip():
                    os.environ["XDG_ACTIVATION_TOKEN"] = token.strip()
                else:
                    os.environ.pop("XDG_ACTIVATION_TOKEN", None)
                helper.wanted.emit(page.strip())

            if client.state() == QLocalSocket.UnconnectedState:
                read()
            else:
                client.disconnected.connect(read)
                # A launcher normally sends once and closes immediately.
                # Bound the lifetime of a stalled connection.
                client.setReadBufferSize(512 * 1024)
                timeout = QTimer(client)
                timeout.setSingleShot(True)
                timeout.timeout.connect(client.deleteLater)
                timeout.start(3000)

        server.newConnection.connect(receive)
        try:
            # Only a refused socket in our private directory can be stale.
            if os.path.lexists(self.path):
                if not stat.S_ISSOCK(os.lstat(self.path).st_mode):
                    raise FileExistsError(self.path)
                QLocalServer.removeServer(self.path)
            if not server.listen(self.path):
                raise OSError(server.errorString())
            # The Qt objects can outlive the event loop. Stop accepting
            # clicks before teardown leaves them queued with no receiver.
            app = QCoreApplication.instance()
            app.aboutToQuit.connect(server.close)
            # A second launch can arrive between closing the last window
            # and quitting Qt. At that point the old app can still accept
            # a connection, but it may never dispatch another socket event.
            if hasattr(app, "lastWindowClosed") and app.quitOnLastWindowClosed():
                app.lastWindowClosed.connect(server.close)
        finally:
            os.close(self.lock)
        return server
