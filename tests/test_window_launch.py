"""One real listener for simultaneous opens, including during upgrades."""
import os
from pathlib import Path
import runpy
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

LIBEXEC = Path(__file__).resolve().parents[1] / "linux/libexec"
if sys.platform != "linux":
    raise unittest.SkipTest("Linux local sockets")
from linux.libexec import monet_window
try:
    from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer, Signal
except ImportError:
    raise unittest.SkipTest("PySide6 required")


class Receiver(QObject):
    wanted = Signal(str)


class WindowLaunch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runtime = Path(temp.name)
        legacy = self.runtime / "old"
        legacy.mkdir()
        env = patch.dict(os.environ, XDG_RUNTIME_DIR=temp.name, TMPDIR=str(legacy), XDG_ACTIVATION_TOKEN="")
        env.start()
        self.addCleanup(env.stop)
        self.receiver = Receiver()
        self.requests = []
        self.receiver.wanted.connect(lambda page: self.requests.append((page, os.environ.get("XDG_ACTIVATION_TOKEN"))))

    def listen(self, instance):
        server = instance.listen(self.receiver)
        self.addCleanup(server.close)

    def launch(self, program, *args, token="test-token"):
        # No site-packages. A repeat open must arrive before even importing Qt.
        child = subprocess.Popen([sys.executable, "-S", str(LIBEXEC / program), *args],
                                 env=dict(os.environ, XDG_ACTIVATION_TOKEN=token),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        def finish():
            if child.poll() is None:
                child.kill()
            child.communicate()
        self.addCleanup(finish)
        return child

    def delivered(self, children, expected):
        for child in children:
            _, err = child.communicate(timeout=6)
            self.assertEqual(child.returncode, 0, err)
        deadline = time.monotonic() + 3
        while len(self.requests) < len(expected) and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(.005)
        self.app.processEvents()
        self.assertCountEqual(self.requests, expected)

    def test_starts_during_setup_deliver_each_page_and_activation_token_once(self):
        instance = monet_window.claim("settings")
        expected = [(page, f"token-{n}") for n, page in enumerate(
            ("bluetooth", "wifi", "display", "sound", "power", "storage#usb"))]
        children = [self.launch("monet-settings", page, token=token) for page, token in expected]
        time.sleep(.15)
        self.assertTrue(all(child.poll() is None for child in children))
        self.listen(instance)
        self.delivered(children, expected)

    def test_wait_for_startup_times_out_and_leaves_existing_alarms_alone(self):
        # Exercise the real kernel lock and timer in a separate launcher.
        instance = monet_window.claim("settings")
        script = """
import os, signal, sys
import monet_window

fd = os.open(sys.argv[1], os.O_RDWR)
def timeout():
    try:
        monet_window._reserve(fd, "settings", 0.06)
    except TimeoutError:
        return
    raise AssertionError("took the other launcher's lock")

signal.signal(signal.SIGALRM, signal.SIG_DFL)
signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGALRM])
sleep = monet_window.time.sleep
monet_window.time.sleep = lambda _: sys.exit("unexpected polling")
timeout()
assert signal.getsignal(signal.SIGALRM) == signal.SIG_DFL
assert signal.getitimer(signal.ITIMER_REAL) == (0, 0)
monet_window.time.sleep = sleep
signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGALRM])
timeout()
assert signal.SIGALRM in signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGALRM])
def original(*args):
    sys.exit("existing timer was shortened")
signal.signal(signal.SIGALRM, original)
signal.setitimer(signal.ITIMER_REAL, 20)
timeout()
assert signal.getsignal(signal.SIGALRM) == original
assert 0 < signal.getitimer(signal.ITIMER_REAL)[0] < 20
"""
        try:
            subprocess.run([sys.executable, "-S", "-c", script, instance.path + ".lock"],
                           cwd=LIBEXEC, check=True, timeout=4)
        finally:
            os.close(instance.lock)
        self.listen(monet_window.claim("settings"))
        self.delivered([self.launch("monet-settings", "power")], [("power", "test-token")])

    def test_request_without_a_token_does_not_reuse_the_previous_token(self):
        self.listen(monet_window.claim("settings"))
        first = ("power", "test-token")
        self.delivered([self.launch("monet-settings", "power")], [first])
        self.delivered([self.launch("monet-settings", "sound", token="")], [first, ("sound", None)])

    def test_quitting_app_releases_listener_before_cleanup_finishes(self):
        # Keep the first Qt server alive after its event loop stops. A launch
        # must not disappear into that server while the process tears down.
        old = monet_window.claim("settings").listen(self.receiver)
        self.addCleanup(old.close)
        QTimer.singleShot(0, self.app.quit)
        self.app.exec()
        self.assertFalse(old.isListening())
        new = monet_window.claim("settings", "display")
        self.assertIsNotNone(new)
        self.listen(new)
        old.close()
        self.delivered([self.launch("monet-settings", "storage#usb")], [("storage#usb", "test-token")])

    def test_immediate_reopen_during_last_window_closed_claims_a_new_listener(self):
        source = """
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QWindow
import monet_window
class Receiver(QObject):
    wanted = Signal(str)
app = QGuiApplication([])
window = QWindow()
window.show()
receiver = Receiver()
old = monet_window.claim("store").listen(receiver)
owners = []
def reopen():
    pending = monet_window.claim("store")
    if pending:
        owners.append(pending.listen(receiver))
app.lastWindowClosed.connect(reopen)
QTimer.singleShot(10, window.close)
QTimer.singleShot(1000, app.quit)
app.exec()
assert len(owners) == 1
"""
        subprocess.run([sys.executable, "-c", source], cwd=LIBEXEC, check=True, timeout=5,
                       env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))

    def test_listener_disappearing_before_first_byte_allows_a_new_start(self):
        with patch.object(monet_window.socket, "socket") as make:
            peer = make.return_value
            peer.getsockopt.return_value = struct.pack("3i", os.getpid(), os.getuid(), os.getgid())
            peer.connect.side_effect = [ConnectionResetError(), None, None]
            peer.send.side_effect = [BrokenPipeError(), ConnectionResetError()]
            for _ in range(3):
                self.assertFalse(monet_window._forward("path", "power"))
            self.assertEqual(peer.close.call_count, 3)

    def test_partial_store_request_never_replays_even_if_connection_breaks(self):
        with patch.object(monet_window.socket, "socket") as make:
            peer = make.return_value
            peer.getsockopt.return_value = struct.pack("3i", os.getpid(), os.getuid(), os.getgid())
            peer.send.return_value = 3
            peer.sendall.side_effect = BrokenPipeError()
            with self.assertRaises(BrokenPipeError):
                monet_window.claim("store", "one\ntwo.flatpakref")
            peer.sendall.assert_called_once_with(b"e\ntwo.flatpakref\n")
            self.assertEqual(make.call_count, 1)

    def test_interrupted_opens_do_not_activate_or_change_the_page(self):
        instance = monet_window.claim("settings")
        self.listen(instance)
        for data in (b"", b"token\n", b"token\nstor", b"bad\0token\nstorage\n"):
            with socket.socket(socket.AF_UNIX) as client:
                client.connect(instance.path)
                client.sendall(data)
        self.delivered([self.launch("monet-settings", "sound")], [("sound", "test-token")])

    def test_fragmented_store_request_preserves_file_name_and_token(self):
        instance = monet_window.claim("store")
        self.listen(instance)
        with socket.socket(socket.AF_UNIX) as client:
            client.connect(instance.path)
            client.sendall(b"token\n/tmp/first\n")
            for _ in range(5):
                self.app.processEvents()
            self.assertEqual(self.requests, [])
            client.sendall(b"second.flatpakref\n")
        self.delivered([], [("/tmp/first\nsecond.flatpakref", "token")])

    def test_idle_launcher_is_released_without_activating(self):
        instance = monet_window.claim("settings")
        self.listen(instance)
        with socket.socket(socket.AF_UNIX) as client:
            client.connect(instance.path)
            self.app.processEvents()
            timer = self.receiver.findChild(QTimer)
            self.assertIsNotNone(timer)
            timer.start(0)
            self.app.processEvents()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)
            client.settimeout(1)
            self.assertEqual(client.recv(1), b"")
        self.delivered([self.launch("monet-settings", "power")], [("power", "test-token")])

    def test_preview_repeat_opens_skip_native_setup_even_through_a_shortcut(self):
        tools = LIBEXEC.parents[1] / "tools"
        windows = runpy.run_path(str(tools / "install-window-files-preview.py"))
        preview = windows["load"](tools / "install-desktop-preview.py", "preview")
        native = windows["load"](tools / "desktop-preview-native.py", "native")
        preview.PRIVATE = self.runtime / "private"
        preview.HELPERS = self.runtime / "helpers"
        preview.HELPERS.mkdir()
        (preview.HELPERS / "monet_native_preview.py").write_text('raise RuntimeError("unexpected native setup")')
        folder = preview.PRIVATE / "own-windows/libexec"
        files = windows["app_launchers"](preview, native)
        settings = windows["bootstrap"]((LIBEXEC / "monet-settings").read_bytes(), preview, native)
        files.update(preview.cached_command(folder, "monet-settings", settings))
        for path, (data, mode) in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(mode)
        shortcut = preview.HELPERS / "monet-store"
        shortcut.symlink_to(folder / "monet-store")
        settings_link = preview.HELPERS / "monet-settings"
        settings_link.symlink_to(folder / "monet-settings")
        for kind in ("apps", "games", "settings", "store"):
            self.listen(monet_window.claim(kind))
        game_link = preview.HELPERS / "monet-games"
        game_link.symlink_to(folder / "monet-games")
        children = [self.launch(game_link, "--apps", token="apps"),
                    self.launch(game_link, token="games"),
                    self.launch(settings_link, "storage#usb", token="settings"),
                    self.launch(shortcut, "search:Fusion", token="store")]
        self.delivered(children, [("", "apps"), ("", "games"), ("storage#usb", "settings"), ("search:Fusion", "store")])

    def test_apps_games_and_store_have_separate_windows(self):
        for kind in ("apps", "games", "store"):
            self.listen(monet_window.claim(kind))
        children = [self.launch("monet-games", "--apps", token="apps"),
                    self.launch("monet-games", token="games"),
                    self.launch("monet-store", "search:Grön", token="store")]
        self.delivered(children, [("", "apps"), ("", "games"), ("search:Grön", "store")])

    def test_a_failed_start_and_a_stale_socket_both_recover(self):
        subprocess.run([sys.executable, "-S", "-c", 'import monet_window; monet_window.claim("settings")'],
                       cwd=LIBEXEC, check=True, timeout=5)
        path = self.runtime / f"monet-settings-{os.getuid()}"
        with socket.socket(socket.AF_UNIX) as old:
            old.bind(str(path))
        self.listen(monet_window.claim("settings"))
        self.delivered([self.launch("monet-settings", "bluetooth")], [("bluetooth", "test-token")])

    def test_quick_open_delivers_only_allowed_pages_before_loading_other_controls(self):
        shortcut = self.runtime / "monet-quick"
        source = (LIBEXEC / "monet-quick").read_text().replace("@LIBEXECDIR@", str(LIBEXEC))
        shortcut.write_text(source)
        # A shortcut doesn't need the translated controls or their catalog.
        (self.runtime / "gettext.py").write_text("def translation(*args, **kwargs): raise SystemExit(73)")
        self.listen(monet_window.claim("settings"))
        self.delivered([self.launch(shortcut, "open", "games#eac")], [("games#eac", "test-token")])
        (self.runtime / "gettext.py").unlink()
        rejected = self.launch(shortcut, "open", "games#unknown")
        rejected.communicate(timeout=6)
        self.assertEqual(rejected.returncode, 1)
        self.app.processEvents()
        self.assertEqual(len(self.requests), 1)

    def test_quick_settings_reuses_the_listener_before_starting_a_scope(self):
        from tests.test_look import quick_helper
        quick = quick_helper()
        # A panel preview may point to a Settings launcher in another folder.
        shortcut = self.runtime / "monet-settings"
        shortcut.symlink_to(LIBEXEC / "monet-settings")
        with patch.object(quick, "LIBEXECDIR", str(self.runtime)), \
                patch.object(quick.shutil, "which", return_value="/usr/bin/systemd-run"), \
                patch.object(quick.subprocess, "Popen") as start:
            quick.open_settings("wifi#lan")
            self.assertEqual(start.call_args.args[0], ["systemd-run", "--user", "--scope", "--collect",
                "--quiet", "--slice=app.slice", str(shortcut), "wifi#lan"])
            start.reset_mock()
            self.listen(monet_window.claim("settings"))
            with patch.dict(os.environ, XDG_ACTIVATION_TOKEN="panel-token"):
                quick.open_settings("wifi#lan")
            start.assert_not_called()
            self.delivered([], [("wifi#lan", "panel-token")])
            with patch.dict(os.environ, XDG_ACTIVATION_TOKEN=""):
                quick.open_settings("")
            start.assert_not_called()
            self.delivered([], [("wifi#lan", "panel-token"), ("", None)])

    def test_quick_settings_can_still_start_an_older_installation(self):
        from tests.test_look import quick_helper
        quick = quick_helper()
        launcher = self.runtime / "monet-settings"
        launcher.touch(mode=0o700)
        helper = self.runtime / "monet_window.py"
        with patch.object(quick, "LIBEXECDIR", str(self.runtime)), \
                patch.object(quick.shutil, "which", return_value=None), \
                patch.object(quick.subprocess, "Popen") as start:
            for source in (None, "def claim(kind, page): pass", "raise ImportError"):
                with self.subTest(source=source):
                    if source is not None:
                        helper.write_text(source)
                    quick.open_settings("power")
                    self.assertEqual(start.call_count, 1)
                    self.assertEqual(start.call_args.args[0], [str(launcher), "power"])
                    start.reset_mock()

    def test_old_window_receives_an_open_without_replacing_its_socket(self):
        path = Path(os.environ["TMPDIR"]) / f"monet-settings-{os.getuid()}"
        with socket.socket(socket.AF_UNIX) as old:
            old.settimeout(2)
            old.bind(str(path))
            old.listen()
            child = self.launch("monet-settings", "power")
            with old.accept()[0] as client:
                self.assertEqual(client.recv(512), b"test-token\npower\n")
            self.assertEqual(child.wait(timeout=3), 0)
            self.assertFalse((self.runtime / path.name).exists())

    def test_isolated_session_without_tmpdir_never_probes_the_host_window(self):
        os.environ.pop("TMPDIR")
        # No real shared socket is needed, even if Settings is running.
        with patch.object(os, "lstat", wraps=os.lstat) as lookup, patch.object(monet_window, "_forward", return_value=False):
            instance = monet_window.claim("settings", "power")
        self.addCleanup(os.close, instance.lock)
        self.assertNotIn(f"/tmp/monet-settings-{os.getuid()}", [call.args[0] for call in lookup.call_args_list])

    def test_never_remove_a_non_socket(self):
        path = self.runtime / f"monet-store-{os.getuid()}"
        path.write_text("untouched")
        with self.assertRaises(OSError):
            monet_window.claim("store").listen(self.receiver)
        self.assertEqual(path.read_text(), "untouched")
