"""Use a disposable Bottles layout. Nothing here opens a Windows program."""
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from tests.test_store_downloads import store


fusion = store.fusion_module()


class FusionWindowCache(unittest.TestCase):
    def test_only_the_isolated_worker_limits_extensions_and_restores_them_on_exit(self):
        modules = [("XTEST", "xtest"), ("X-Resource", "res")]
        ext = SimpleNamespace(__extensions__=modules)
        display = SimpleNamespace(ext=ext, Display=Mock())
        error = SimpleNamespace(DisplayError=RuntimeError, ConnectionClosedError=EOFError, XError=ValueError)
        package = SimpleNamespace(display=display, error=error)
        seen = []

        def connect():
            seen.append(ext.__extensions__)
            if len(seen) == 2:
                raise RuntimeError("Display closed")
            return 42

        display.Display.side_effect = connect
        with patch.dict(sys.modules, {"Xlib": package}), patch.object(fusion, "__name__", "__main__"), \
                patch.object(fusion, "sys", SimpleNamespace(flags=SimpleNamespace(isolated=True),
                                                           implementation=sys.implementation)):
            with patch.object(fusion.Path, "is_dir", return_value=False):
                self.assertEqual(fusion.window_display(), 42)
                self.assertIs(ext.__extensions__, modules)
                with self.assertRaises(OSError):
                    fusion.window_display()
                self.assertIs(ext.__extensions__, modules)
                fusion.sys.flags.isolated = False
                self.assertEqual(fusion.window_display(), 42)
                fusion.sys.flags.isolated = True
                with patch.object(fusion, "__name__", "monet_fusion"):
                    self.assertEqual(fusion.window_display(), 42)
        self.assertEqual(seen, [[("X-Resource", "res")]] * 2 + [modules, modules])

    def test_isolated_worker_uses_checked_cache_and_recovers_without_touching_store(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        package = root / "system/Xlib"
        package.mkdir(parents=True)
        (package / "__init__.py").touch()
        (package / "error.py").touch()
        source = package / "display.py"
        source.write_text("def Display(): return 42\n")
        store = root / "store"
        store.mkdir()
        script = store / "fusion.py"
        script.write_bytes(Path(fusion.__file__).read_bytes())
        builder = Path(__file__).resolve().parents[1] / "linux/launchers/cache-fusion.py"
        setup = "import runpy, sys\nsys.path.insert(0, sys.argv[1])\n"

        def run(code, mode="worker"):
            return subprocess.check_output(
                [sys.executable, "-I", "-B", "-c", setup + code, package.parent, builder, store, script, mode],
                text=True, timeout=10).strip()

        run("from pathlib import Path\nrunpy.run_path(sys.argv[2])['prepare'](Path(sys.argv[3]))")
        cache, = store.rglob("display.*.pyc")
        probe = """
window = runpy.run_path(sys.argv[4])['window_display']
if sys.argv[5] == 'worker':
    window.__globals__['__name__'] = '__main__'
original = sys.pycache_prefix, sys.dont_write_bytecode
compiled = []
def audit(event, args):
    if event == 'compile' and str(args[1]).endswith('display.py'):
        compiled.append(True)
sys.addaudithook(audit)
print(window(), len(compiled))
assert original == (sys.pycache_prefix, sys.dont_write_bytecode)
"""
        self.assertEqual(run(probe), "42 0")
        self.assertEqual(run(probe, "store"), "42 1")
        original_time = source.stat().st_mtime_ns
        source.write_text("def Display(): return 43\n")
        os.utime(source, ns=(original_time, original_time))
        self.assertEqual(run(probe), "43 1")
        source.write_text("def Display(): return 42\n")
        cache.write_bytes(cache.read_bytes()[:16])
        self.assertEqual(run(probe), "42 1")
        self.assertEqual(cache.stat().st_size, 16)
        cache.unlink()
        self.assertEqual(run(probe), "42 1")
        self.assertFalse(cache.exists())


@unittest.skipUnless(sys.platform == "linux", "Linux per-thread timer policy")
class MinimizedFusion(unittest.TestCase):
    class Timer(BytesIO):
        """A procfs write replaces the number, even with a shorter value."""
        writes = 0

        def write(self, data):
            self.writes += 1
            self.truncate(0)
            return super().write(data)

        def close(self):
            if not self.closed:
                self.final = self.getvalue()
            super().close()

    def test_only_secondary_helpers_in_the_same_bottle_and_scope_qualify(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        proc, groups, root = home / "proc", home / "groups", fusion.bottle(home)
        uid = os.getuid()
        base = f"user.slice/user-{uid}.slice/user@{uid}.service/app.slice"
        scope = f"{base}/app-flatpak-com.usebottles.bottles-123.scope"
        group = groups / scope
        group.mkdir(parents=True)
        members = group / "cgroup.procs"
        members.write_text("10\n20\n30\n40\n50\n60\n")
        production = "C:/Program Files/Autodesk/webdeploy/production/" + "a" * 40
        device = "C:\\windows\\system32\\winedevice.exe"
        for number, name in [(10, production + "/Fusion360.exe"), (20, device), (30, device),
                             (40, production + "/Autodesk Identity Manager/AdskIdentityManager.exe"),
                             (50, "C:/test/winedevice.exe"), (60, device)]:
            folder = proc / str(number)
            (folder / "ns").mkdir(parents=True)
            (folder / "ns/pid").symlink_to("pid:[2]" if number == 30 else "pid:[1]")
            (folder / "cmdline").write_bytes(name.encode() + b"\0")
            prefix = root.parent if number == 60 else root
            (folder / "environ").write_bytes(os.fsencode("WINEPREFIX=" + str(prefix)) + b"\0")
            for tid in (number, number + 1):
                (folder / "task" / str(tid)).mkdir(parents=True)
        app = proc / "10/cgroup"
        app.write_text("0::/" + scope + "\n")
        def timers():
            return {t.parent.name for _, t, _ in fusion.helper_threads(root, "10", proc, groups)}
        self.assertEqual(timers(), {"21", "41"})
        # A name alone is insufficient. Verify the exact runner, sandbox
        # and namespace, then reject ambiguous pairs of live servers.
        for number in ("70", "80"):
            folder = proc / number
            (folder / "ns").mkdir(parents=True)
            (folder / "ns/pid").symlink_to("pid:[1]")
            (folder / "root").mkdir()
            (folder / "root/.flatpak-info").write_text("name=" + fusion.BOTTLES)
            (folder / "comm").write_text("wineserver")
            (folder / "cmdline").write_bytes(b"/app/bin/wineserver\0")
            (folder / "environ").write_bytes(os.fsencode("WINEPREFIX=" + str(root)))
            members.write_text(members.read_text() + number + "\n")
            self.assertNotIn(number, timers())
            (folder / "exe").symlink_to(root.parent.parent / "runners/test/bin/wineserver")
            self.assertEqual(timers(), {"21", "41", "70"} if number == "70" else {"21", "41"})
        members.write_text("20\n40\n")
        self.assertFalse(timers())
        app.write_text("0::/" + base + "/app-steam-123.scope\n")
        self.assertFalse(timers())

    def test_bottle_server_has_a_separate_budget_and_restores_on_exit(self):
        for editors, turns, usage, expected in [
                (1, 5100, 125_000_000, True), (1, 420, 10, False), (1, 5100, 210_000_000, False),
                (2, 5100, 210_000_000, True), (2, 1500, 210_000_000, False), (2, 5100, 300_000_000, False)]:
            with self.subTest(editors=editors, turns=turns, usage=usage), ExitStack() as stack:
                task, timer = MagicMock(), Mock()
                (task / "schedstat").read_bytes.side_effect = [b"0 0 0", f"{usage} 0 {turns}".encode()]
                handle = timer.open.return_value = self.Timer(b"50000")
                with patch.object(fusion.time, "monotonic", side_effect=[0, 1]):
                    jobs = fusion.idle_workers([(task, timer, fusion.SERVER_SLACK_NS)], stack,
                                               lambda _: False, set(), editors=editors)
                self.assertEqual(fusion.quiet_workers(jobs, stack), expected)
                if expected:
                    self.assertEqual(fusion.timer_value(handle), b"8000000" if editors > 1 else b"2000000")
            self.assertEqual(handle.final, b"50000")

    def test_idle_uses_each_scope_once_and_requires_all_editors(self):
        root = Path("/fixture")
        shared = (Path("server"), Path("timer"), fusion.SERVER_SLACK_NS)
        helper = (Path("worker"), Path("timer2"), fusion.MINIMIZED_SLACK_NS)
        with patch.object(fusion, "helper_threads", side_effect=[[], [shared, helper], [shared, helper]]):
            self.assertEqual(list(fusion.session_threads(root, ["2", "1", "3"])), [shared, helper])
        owners = {23, 42}
        with patch.object(fusion, "fusion_windows") as scan:
            scan.return_value = [("one", 23, False), ("other", 23, False)]
            self.assertFalse(fusion.design_windows(None, owners))
            scan.return_value.append(("two", 42, True))
            self.assertFalse(fusion.design_windows(None, owners))
            scan.return_value[-1] = ("two", 42, False)
            self.assertEqual(fusion.design_windows(None, owners), {"one", "other", "two"})
        with patch.object(fusion, "owns_fusion_window", return_value=True), \
                patch.object(Path, "readlink", side_effect=["ns1", "ns2"]), patch.object(fusion, "idle_workers") as workers:
            fusion.fusion_idle(root, root, "23 42")
            fusion.fusion_idle(root, root, "23 23")
            workers.assert_not_called()

    def test_idle_sampling_respects_existing_policy_and_restores_only_its_changes(self):
        threads, handles = [], []
        for value, usage, turns in [(50000, 0, 330), (50000, 200_000_000, 900),
                                    (50000, 0, 9), (20000, 0, 700), (4000000, 0, 480),
                                    (50000, 500, 300)]:
            task, timer = MagicMock(), Mock()
            (task / "schedstat").read_bytes.side_effect = [
                b"0 0 0", f"{usage} 0 {turns}".encode()]
            handle = self.Timer(str(value).encode())
            timer.open.return_value = handle
            handles.append(handle)
            threads.append((task, timer, fusion.MINIMIZED_SLACK_NS))
        with patch.object(fusion, "time", Mock()) as clock, ExitStack() as stack:
            clock.monotonic.side_effect = [0, 1.0]
            wait = Mock(return_value=False)
            selected = set()
            workers = fusion.idle_workers(threads, stack, wait, selected)
            wait.assert_called_once_with(1.0)
            self.assertEqual([h for h, _ in workers], [handles[0], handles[-1]])
            self.assertEqual(selected, {threads[0][0], threads[-1][0]})
            self.assertEqual([h.getvalue() for h, _ in workers], [b"50000", b"50000"])
            self.assertTrue(fusion.quiet_workers(workers, stack))
            self.assertEqual([int(h.final if h.closed else h.getvalue()) for h in handles],
                             [16000000, 50000, 50000, 20000, 4000000, 16000000])
            handles[-1].seek(0)
            handles[-1].write(b"100000")  # A newer request from the application.
            # A second pass must never revisit a timer the app reset itself.
            handles[0].seek(0)
            handles[0].write(b"50000")
            clock.monotonic.side_effect = [16]
            self.assertFalse(fusion.idle_workers([threads[0]], stack, wait, selected))
            threads[0][1].open.assert_called_once()
        self.assertEqual([int(h.final) for h in handles], [50000, 50000, 50000, 20000, 4000000, 100000])

    def test_cancelled_and_quiet_samples_never_load_x11_or_write_timers(self):
        for cancelled in (True, False):
            with self.subTest(cancelled=cancelled), ExitStack() as stack:
                task, timer = MagicMock(), Mock()
                stats = (task / "schedstat").read_bytes
                stats.side_effect = [b"0 0 0", b"1 0 1"]
                handle = timer.open.return_value = BytesIO(b"50000")
                handle.write = Mock()
                stack.enter_context(patch.object(fusion, "owns_fusion_window", return_value=True))
                stack.enter_context(patch.object(fusion, "helper_threads", return_value=[(task, timer, fusion.MINIMIZED_SLACK_NS)]))
                stack.enter_context(patch("signal.signal"))
                stack.enter_context(patch.dict(sys.modules, {"Xlib": None}))
                clock = stack.enter_context(patch.object(fusion, "time"))
                clock.monotonic.side_effect = [0, 1.0]
                wait = stack.enter_context(patch("select.select", return_value=(
                    [sys.stdin] if cancelled else [], [], [])))
                fusion.fusion_idle(Path("/fixture"), Path("/apps"), "123")
                wait.assert_called_once_with([sys.stdin], [], [], 1.0)
                self.assertEqual(stats.call_count, 1 if cancelled else 2)
                handle.write.assert_not_called()
                self.assertTrue(handle.closed)

    def test_policy_changed_while_checking_window_is_preserved(self):
        handle = BytesIO(b"100000")
        with ExitStack() as stack:
            self.assertFalse(fusion.quiet_workers([(handle, fusion.MINIMIZED_SLACK_NS)], stack))
        self.assertEqual(handle.getvalue(), b"100000")

    def test_interrupted_recheck_releases_unselected_handles_while_still_minimized(self):
        for cancelled in (True, False):
            with self.subTest(cancelled=cancelled), ExitStack() as stack:
                # A display event can interrupt the short sample without
                # bringing the window back. The monitor may live for hours.
                tasks = [MagicMock(), MagicMock()]
                (tasks[0] / "schedstat").read_bytes.side_effect = FileNotFoundError
                (tasks[1] / "schedstat").read_bytes.return_value = b"0 0 0"
                timers = [Mock(), Mock()]
                handles = [self.Timer(b"50000"), self.Timer(b"50000")]
                for path, handle in zip(timers, handles):
                    path.open.return_value = handle
                with patch.object(fusion.time, "monotonic", side_effect=[0, 3]):
                    self.assertFalse(fusion.idle_workers(zip(tasks, timers, [fusion.MINIMIZED_SLACK_NS] * 2), stack, lambda _: cancelled, set()))
                self.assertTrue(all(handle.closed for handle in handles))
                self.assertFalse(any(handle.writes for handle in handles))

    def test_denied_timer_reads_skip_sampling_and_display_setup(self):
        # Some environments allow opening the procfs file but deny the read.
        denied, unreadable = Mock(), Mock()
        denied.open.side_effect = PermissionError
        handle = unreadable.open.return_value = self.Timer(b"50000")
        handle.read = Mock(side_effect=PermissionError)
        threads = [(Path("1"), denied, fusion.SERVER_SLACK_NS), (Path("2"), unreadable, fusion.MINIMIZED_SLACK_NS)]
        with ExitStack() as stack:
            stack.enter_context(patch.object(fusion, "owns_fusion_window", return_value=True))
            stack.enter_context(patch.object(fusion, "helper_threads", return_value=threads))
            stack.enter_context(patch("signal.signal"))
            wait = stack.enter_context(patch("select.select"))
            display = stack.enter_context(patch.object(fusion, "window_display"))
            fusion.fusion_idle(Path("/fixture"), Path("/apps"), "123")
            wait.assert_not_called()
            display.assert_not_called()
        self.assertTrue(handle.closed)
        self.assertEqual(handle.writes, 0)

    def watch_handoff(self, interrupt=None, *, arrives=1):
        """Drive the real event loop without touching the desktop or a timer."""
        x = SimpleNamespace(IsUnmapped=0, MapNotify=19, DestroyNotify=17, PropertyNotify=28,
                            PropertyChangeMask=1, StructureNotifyMask=2)
        screen, window = MagicMock(), MagicMock()
        screen.intern_atom.side_effect = lambda name: name
        window.get_property.return_value.value = ["_NET_WM_STATE_HIDDEN"]
        window.get_attributes.return_value.map_state = x.IsUnmapped
        screen.pending_events.return_value = 0
        screen.next_event.return_value.type = x.MapNotify
        second = MagicMock()
        second.get_property.return_value.value = ["_NET_WM_STATE_HIDDEN"]
        second.get_attributes.return_value.map_state = x.IsUnmapped
        design = [(window, 123, False), (second, 123, False)]
        timer, late = self.Timer(b"50000"), self.Timer(b"50000")
        calls = []
        now = 0

        def wait(read, write, error, timeout):
            nonlocal now
            calls.append(timeout)
            self.assertLess(len(calls), 16)
            if timeout is None:
                # The helper is done sampling and should sleep indefinitely.
                self.assertEqual(fusion.timer_value(timer), fusion.MINIMIZED_SLACK_NS)
                self.assertEqual(fusion.timer_value(late), fusion.MINIMIZED_SLACK_NS)
                return [sys.stdin], [], []
            if timeout == 1 and screen in read and calls.count(1) == arrives + 1:
                if interrupt in ("title", "state"):
                    now += .25
                    screen.pending_events.return_value = 1

                    def event():
                        screen.pending_events.return_value = 0
                        atom = "_NET_WM_NAME"
                        if interrupt == "state":
                            atom = "_NET_WM_STATE"
                            second.get_property.return_value.value = []
                        return SimpleNamespace(type=x.PropertyNotify, atom=atom)

                    screen.next_event.side_effect = event
                    return [screen], [], []
                if interrupt == "restore":
                    screen.pending_events.return_value = 1
                    return [screen], [], []
                if interrupt == "disconnect":
                    return [sys.stdin], [], []
            if timeout == 0 and interrupt == "disconnect" and calls.count(1) == arrives + 1:
                return [sys.stdin], [], []
            now += timeout
            return [], [], []

        def sample(handle, turns=420):
            task, path = MagicMock(), Mock()
            (task / "schedstat").read_bytes.side_effect = [b"0 0 0", f"1000000 0 {turns}".encode()]
            path.open.return_value = handle
            return [(task, path, fusion.MINIMIZED_SLACK_NS)]

        initial = sample(timer)
        busy = sample(late)
        observations = [initial]
        for index in range(1, 4):
            # Quiet samples precede a handoff. Already selected workers
            # must never be resampled or have their timer reopened.
            observations.append(initial + (busy if index >= arrives else sample(self.Timer(b"50000"), 10)))
        ownership = [True] * 4
        ownership[arrives] = interrupt != "owner"
        designs = [design] * 4
        if interrupt == "second":
            designs[arrives] = design[:1]
        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {"Xlib": SimpleNamespace(X=x, Xatom=Mock())}))
            stack.enter_context(patch.object(fusion, "time", SimpleNamespace(monotonic=lambda: now)))
            stack.enter_context(patch("signal.signal"))
            stack.enter_context(patch("select.select", side_effect=wait))
            stack.enter_context(patch.object(fusion, "owns_fusion_window", side_effect=ownership))
            stack.enter_context(patch.object(fusion, "helper_threads", side_effect=observations))
            stack.enter_context(patch.object(fusion, "window_display", return_value=screen))
            stack.enter_context(patch.object(fusion, "fusion_windows", side_effect=designs))
            fusion.fusion_idle(Path("/fixture"), Path("/apps"), "123")
        second.change_attributes.assert_called_once()
        initial[0][1].open.assert_called_once()
        self.assertEqual(calls[:3], [1, 0, 8])
        self.assertEqual(timer.final, b"50000")
        if interrupt != "owner":
            self.assertEqual(late.final, b"50000")
        self.assertEqual(timer.writes, 2)
        screen.close.assert_called_once()
        return calls, late.writes

    def test_idle_handoff_is_bounded_and_skips_already_selected_threads(self):
        calls, writes = self.watch_handoff()
        self.assertEqual(calls, [1, 0, 8, 1, 0, 15, 0, 21, 0, None])
        self.assertEqual(writes, 2)

    def test_worker_still_quiet_during_first_two_checks_can_take_over_later(self):
        calls, writes = self.watch_handoff(arrives=3)
        self.assertEqual(calls, [1, 0, 8, 1, 0, 15, 1, 0, 20, 1, 0, None])
        self.assertEqual(writes, 2)

    def test_title_change_does_not_cancel_or_restart_last_handoff_sample(self):
        calls, writes = self.watch_handoff("title", arrives=3)
        self.assertIn(.75, calls)
        self.assertEqual(writes, 2)

    def test_idle_handoff_aborts_on_restore_disconnect_or_identity_change(self):
        for interruption in ("restore", "state", "disconnect", "owner", "second"):
            with self.subTest(interruption=interruption):
                for arrives in (1, 3):
                    calls, writes = self.watch_handoff(interruption, arrives=arrives)
                    self.assertNotIn(None, calls)
                    self.assertEqual(writes, 0)


class FusionStartupPower(unittest.TestCase):
    def setUp(self):
        self.state = dict(ActiveProfile="balanced", Profiles=[dict(Profile="performance")],
                          PerformanceDegraded="", ActiveProfileHolds=[])
        self.profiles, self.upower = Mock(), Mock()
        self.profiles.GetAll.return_value = self.state
        self.upower.Get.return_value = False
        self.bus = Mock()
        self.bus.get_object.side_effect = [self.profiles, self.upower]
        self.dbus = SimpleNamespace(SystemBus=Mock(return_value=self.bus), DBusException=OSError)
        self.enterContext(patch.dict(sys.modules, dbus=self.dbus))
        self.ac = self.enterContext(patch.object(fusion, "on_external_power", return_value=True))
        self.clock = 0
        self.enterContext(patch.object(fusion, "time", SimpleNamespace(monotonic=lambda: self.clock)))
        self.cancel = threading.Event()

        def acquire(*args, **kwargs):
            self.state["ActiveProfile"] = "performance"
            return 123

        def advance(seconds):
            self.clock += seconds
            return False

        self.profiles.HoldProfile.side_effect = acquire
        self.cancel.wait = Mock(side_effect=advance)

    def test_temporary_hold_expires_and_only_releases_its_own_cookie(self):
        fusion.startup_power(self.cancel, 40)
        self.dbus.SystemBus.assert_called_once_with(private=True)
        self.assertEqual(self.clock, 40)
        self.assertEqual(self.profiles.HoldProfile.call_args.args[0], "performance")
        self.assertEqual(self.profiles.ReleaseProfile.call_args.args, (123,))
        self.profiles.Set.assert_not_called()
        self.bus.close.assert_called_once()

    def test_splash_exit_releases_power_even_if_autodesk_helpers_remain(self):
        root = Path("/fixture")

        def program(path, prefix):
            self.assertEqual(prefix, root)
            if path.name == "42" and 3 <= self.clock <= 5:
                return b"360"
            if path.name == "47":
                return b"launcher"
            return None

        with patch.object(fusion, "bottle_pids", return_value=["47", "42", "51"]), \
                patch.object(fusion, "client_program", side_effect=program):
            fusion.startup_power(self.cancel, 40, root)
        self.assertEqual(self.clock, 7)
        self.profiles.HoldProfile.assert_called_once()
        self.profiles.ReleaseProfile.assert_called_once_with(
            123, dbus_interface="net.hadess.PowerProfiles", timeout=3)
        self.profiles.Set.assert_not_called()
        self.bus.close.assert_called_once()

    def test_a_single_missing_sample_and_a_new_editor_pid_keep_the_same_hold(self):
        def program(path, prefix):
            if self.clock == 5:
                raise ProcessLookupError
            if path.name == ("42" if self.clock < 5 else "43"):
                return b"360"

        with patch.object(fusion, "bottle_pids", return_value=["42", "43"]), \
                patch.object(fusion, "client_program", side_effect=program):
            fusion.startup_power(self.cancel, 12, Path("/fixture"))
        self.assertEqual(self.clock, 12)
        self.profiles.HoldProfile.assert_called_once()
        self.profiles.ReleaseProfile.assert_called_once()

    def test_slow_launch_without_a_verified_editor_keeps_the_deadline(self):
        with patch.object(fusion, "bottle_pids", return_value=[]):
            fusion.startup_power(self.cancel, 8, Path("/fixture"))
        self.assertEqual(self.clock, 8)
        self.profiles.ReleaseProfile.assert_called_once()

    def test_does_not_override_another_hold_a_user_choice_or_throttling(self):
        for state in [dict(ActiveProfileHolds=[{}]), dict(ActiveProfile="power-saver"),
                      dict(ActiveProfile="performance"), dict(PerformanceDegraded="high-operating-temperature"),
                      dict(PerformanceInhibited="lap-detected"), dict(Profiles=[])]:
            with self.subTest(state=state), patch.dict(self.state, state):
                self.bus.get_object.side_effect = [self.profiles, self.upower]
                fusion.startup_power(self.cancel, 40)
                self.profiles.HoldProfile.assert_not_called()

    def test_battery_unknown_power_or_cancelled_launch_does_not_request_a_hold(self):
        for value in (False, None):
            self.ac.return_value = value
            fusion.startup_power(self.cancel, 40)
        self.ac.return_value = True
        self.cancel.set()
        fusion.startup_power(self.cancel, 40)
        self.dbus.SystemBus.assert_not_called()
        self.cancel.clear()
        self.upower.Get.return_value = True
        fusion.startup_power(self.cancel, 40)
        self.profiles.HoldProfile.assert_not_called()

    def test_unplug_disengages_without_reacquiring(self):
        self.upower.Get.side_effect = [False, True]
        fusion.startup_power(self.cancel, 40)
        self.assertEqual(self.clock, 1)
        self.profiles.HoldProfile.assert_called_once()
        self.profiles.ReleaseProfile.assert_called_once()
        self.bus.close.assert_called_once()

    def test_manual_switch_ends_the_hold_and_never_resets_the_user_choice(self):
        self.profiles.GetAll.side_effect = [self.state, dict(self.state, ActiveProfile="power-saver")]
        fusion.startup_power(self.cancel, 40)
        self.assertEqual(self.clock, 1)
        self.profiles.HoldProfile.assert_called_once()
        self.profiles.Set.assert_not_called()
        self.bus.close.assert_called_once()

    def test_timeout_drops_the_private_connection(self):
        self.profiles.HoldProfile.side_effect = OSError("timeout")
        fusion.startup_power(self.cancel, 40)
        self.bus.close.assert_called_once()
        self.profiles.ReleaseProfile.assert_not_called()


class FusionHandoff(unittest.TestCase):
    def setUp(self):
        self.root = Path("/fixture")
        self.clock = 0
        self.process = Mock()
        self.process.wait.return_value = 0
        self.enterContext(patch.object(fusion, "time", SimpleNamespace(
            monotonic=lambda: self.clock, sleep=self.advance)))
        self.server = self.enterContext(patch.object(fusion, "wine_session", return_value="12"))
        self.clients = self.enterContext(patch.object(fusion, "fusion_clients", return_value={}))
        self.windows = self.enterContext(patch.object(fusion, "focus_targets"))
        self.activate = self.enterContext(patch.object(fusion, "focus_running"))
        self.main = {("wine", "101"): b"360"}

    def advance(self, seconds):
        self.assertGreater(seconds, 0)
        self.clock += seconds

    def test_detached_updater_can_restart_wine_before_showing_main_window(self):
        self.server.side_effect = [None, "12", None, "22", "22", "22"]
        self.clients.side_effect = [{}, {("old", "32"): b"launcher"}, {}, self.main, self.main, self.main]
        self.windows.side_effect = [OSError(), [("0x3", b"launcher")], [("0x5", b"360")]]
        fusion.wait_for_handoff(self.root, self.process, 25)
        self.assertEqual(self.windows.call_count, 3)
        self.clients.assert_called_with(self.root, "22")
        self.assertLess(self.clock, 4)
        self.activate.assert_not_called()

    def test_no_client_releases_the_reservation_for_a_manual_retry(self):
        with self.assertRaises(OSError):
            fusion.wait_for_handoff(self.root, self.process, 25)
        self.assertEqual(self.clock, 4)
        self.assertLess(self.clients.call_count, 10)
        self.windows.assert_not_called()

    def test_client_arriving_on_final_check_keeps_original_startup_budget(self):
        self.clients.side_effect = lambda *args: {} if self.clock < 4 else self.main
        self.windows.side_effect = [[], [("0x7", b"360")]]
        fusion.wait_for_handoff(self.root, self.process, 25)
        self.assertGreater(self.clock, 4)
        self.assertEqual(self.windows.call_count, 2)
        self.process.wait.assert_called_once()
        self.activate.assert_not_called()

    def test_recovery_opens_only_the_fusion_store_page_after_an_explicit_click(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = root / "libexec/monet-store"
            store.parent.mkdir()
            store.touch(mode=0o755)
            script = root / "share/monet/store-app/fusion.py"
            with patch.object(fusion, "__file__", str(script)), \
                    patch.object(subprocess, "run") as notify, patch.object(subprocess, "Popen") as start:
                notify.return_value = SimpleNamespace(returncode=0, stdout="\n")
                fusion.launch_problem()
                notify.return_value = SimpleNamespace(returncode=1, stdout="store\n")
                fusion.launch_problem()
                notify.side_effect = subprocess.TimeoutExpired("notify-send", 30)
                fusion.launch_problem()
                start.assert_not_called()
                notify.side_effect = None
                notify.return_value = SimpleNamespace(returncode=0, stdout="store\n")
                fusion.launch_problem()
                self.assertIn("--action=store=Open Store", notify.call_args.args[0])
                start.assert_called_once()
                self.assertEqual(start.call_args.args[0], [str(store), "search:Autodesk Fusion"])

    def test_existing_startup_budget_includes_time_in_the_cli(self):
        self.clients.return_value = self.main
        self.windows.return_value = []
        self.clock = 24.7
        fusion.wait_for_handoff(self.root, self.process, 25)
        self.assertEqual(self.clock, 25)
        self.assertGreater(self.windows.call_count, 0)
        self.activate.assert_not_called()

    def running_cli(self, timeout):
        self.advance(timeout)
        raise fusion.subprocess.TimeoutExpired("launch", timeout)

    def test_window_arriving_before_cli_exit_completes_handoff(self):
        self.process.wait.side_effect = self.running_cli
        self.clients.side_effect = [{}, self.main]
        self.windows.return_value = [("0x7", b"360")]
        fusion.wait_for_handoff(self.root, self.process, 25)
        self.assertAlmostEqual(self.clock, 0.3)
        self.activate.assert_not_called()

    def test_still_running_cli_keeps_the_original_deadline(self):
        self.process.wait.side_effect = self.running_cli
        fusion.wait_for_handoff(self.root, self.process, 25)
        self.assertEqual(self.clock, 25)
        self.assertLess(self.process.wait.call_count, 25)

    def test_updater_alone_cannot_hold_the_lock_indefinitely(self):
        self.clients.return_value = {("old", "32"): b"launcher"}
        fusion.wait_for_handoff(self.root, self.process, 25)
        self.assertEqual(self.clock, 25)
        self.assertLess(self.clients.call_count, 25)
        self.windows.assert_not_called()


@unittest.skipUnless(os.name == "posix", "Monet desktop")
class FusionSetup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.apps = self.home / ".local/share/applications"
        self.root = self.home / ".var/app/com.usebottles.bottles/data/bottles/bottles/Autodesk-Fusion-360"
        prod = self.root / "drive_c/Program Files/Autodesk/webdeploy/production"
        self.launch = prod / ("1" * 32) / "FusionLauncher.exe"
        self.build = prod / ("a" * 40)
        self.identity = self.build / "Autodesk Identity Manager/AdskIdentityManager.exe"
        for path in (self.launch, self.identity, self.build/"FusionLauncher.exe", self.build/"Fusion360.exe"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"MZfixture")
        self.ini = self.launch.with_suffix(".exe.ini")
        self.ini.write_text('[Launcher]\r\ncmd = ""C:\\Program Files\\Autodesk\\webdeploy\\production\\'
                            + self.build.name + '\\Fusion360.exe""\r\n', encoding="utf-16")
        self.config = self.root / "bottle.yml"
        self.initial = (b"Name: Autodesk Fusion 360\nEnvironment: Application\nPath: Autodesk-Fusion-360\n"
                        b"Arch: win64\nCustom_Path: false\nDLL_Overrides: {}\nNotes: keep\n")
        self.config.write_bytes(self.initial)
        self.fingerprint = fusion.inspect(self.home, self.apps)
        self.assertTrue(self.fingerprint)
        self.ps = self.enterContext(patch.object(fusion.subprocess, "check_output", return_value=""))
        self.update = self.enterContext(patch.object(fusion.subprocess, "run"))
        self.handler = self.enterContext(patch.object(fusion, "browser_handler", return_value=None))
        # The fake CLI has no real window. FusionHandoff exercises that wait.
        self.handoff = self.enterContext(patch.object(fusion, "handoff_status", return_value="ready"))

    def finish(self, browser=False):
        return fusion.finish(self.home, self.apps, self.fingerprint, browser)

    def test_setup_uses_the_updating_launcher_and_leaves_browser_alone_by_default(self):
        self.assertEqual(self.finish(), "ready")
        self.assertEqual(self.config.with_name("bottle.yml.before-monet-fusion").read_bytes(), self.initial)
        self.assertEqual(self.config.read_bytes(), self.initial.replace(b" {}", b"\n    bcp47langs: d"))
        entry = (self.apps / fusion.APP).read_text()
        self.assertIn(fusion.COMMAND, entry)
        self.assertNotIn(str(self.launch), entry)
        self.assertNotIn(str(self.build), entry)
        self.assertNotIn(".lnk", entry)
        self.assertIn("Terminal=false", entry)
        self.assertFalse((self.apps / fusion.IDENTITY).exists())
        self.handler.assert_not_called()
        self.assertFalse(fusion.inspect(self.home, self.apps))
        self.update.assert_called_once()

    def test_opt_in_only_registers_the_installed_identity_manager(self):
        self.assertEqual(self.finish(True), "ready")
        entry = (self.apps / fusion.IDENTITY).read_text()
        self.assertIn(fusion.HELPER + ' --return %u\n', entry)
        self.assertNotIn(str(self.identity), entry)
        self.assertIn("NoDisplay=true", entry)
        self.assertIn("MimeType=x-scheme-handler/adskidmgr;", entry)
        self.assertNotIn("monet-store", entry)

    def test_running_session_and_existing_association_are_protected(self):
        self.ps.return_value = "org.example.App\ncom.usebottles.bottles  \n"
        self.assertEqual(self.finish(), "busy")
        self.ps.return_value = ""
        self.handler.return_value = object()
        self.assertEqual(self.finish(True), "handler")
        self.assertEqual(self.config.read_bytes(), self.initial)
        self.assertFalse(self.apps.exists())

    def test_existing_backup_and_profile_edits_are_preserved(self):
        backup = self.config.with_name("bottle.yml.before-monet-fusion")
        backup.write_bytes(b"earlier profile")
        self.assertEqual(self.finish(), "changed")
        self.assertEqual(backup.read_bytes(), b"earlier profile")
        self.assertEqual(self.config.read_bytes(), self.initial)
        self.assertFalse((self.apps / fusion.APP).exists())
        self.config.write_bytes(self.initial + b"Comment: edited\n")
        self.assertEqual(self.finish(), "changed")
        self.assertTrue(self.config.read_bytes().endswith(b"Comment: edited\n"))

    def test_refresh_failure_leaves_the_completed_installation_intact(self):
        self.update.side_effect = FileNotFoundError
        self.assertEqual(self.finish(), "refresh")
        self.assertIn(b"bcp47langs: d", self.config.read_bytes())
        self.assertTrue((self.apps / fusion.APP).is_file())
        self.assertFalse(fusion.inspect(self.home, self.apps))

    def test_recheck_rejects_replaced_executable_and_custom_settings(self):
        self.launch.write_bytes(b"MZdifferent")
        self.assertEqual(self.finish(), "changed")
        self.config.write_bytes(self.initial.replace(b"{}", b"{d3d9: n}"))
        self.assertFalse(fusion.inspect(self.home, self.apps))
        self.assertFalse(self.apps.exists())

    def test_missing_stale_or_redirected_files_do_not_offer_setup(self):
        self.launch.unlink()
        self.assertFalse(fusion.inspect(self.home, self.apps))
        self.launch.symlink_to(self.build / "FusionLauncher.exe")
        self.assertFalse(fusion.inspect(self.home, self.apps))
        self.launch.unlink()
        self.launch.write_bytes(b"MZ")
        self.ini.write_text("placeholder", encoding="utf-16")
        self.assertFalse(fusion.inspect(self.home, self.apps))

    def test_partial_install_rolls_back_without_overwriting_other_shortcuts(self):
        self.apps.mkdir(parents=True)
        path = self.apps / fusion.IDENTITY
        path.symlink_to(self.home / "missing")
        self.assertEqual(self.finish(True), "failed")
        self.assertTrue(path.is_symlink())
        self.assertEqual(self.config.read_bytes(), self.initial)
        self.assertFalse((self.apps / fusion.APP).exists())
        self.update.assert_not_called()

    def standard_profile(self):
        raw = self.initial + (b"Environment_Variables: {}\nParameters:\n    custom_dpi: 96\n"
                              b"    dpi_scaling: default\n    dxvk: true\n    discrete_gpu: true\n"
                              b"    use_be_runtime: true\n    use_eac_runtime: true\n"
                              b"    use_runtime: false\n    wayland: false\n")
        self.config.write_bytes(raw)
        self.fingerprint = fusion.inspect(self.home, self.apps)
        return raw

    def test_graphics_pair_requires_two_accessible_render_nodes_and_intel_primary(self):
        sysfs, nodes = self.home / "drm", self.home / "dev"
        nodes.mkdir()
        def gpu(index, vendor, driver, primary):
            entry = "renderD" + str(index)
            (nodes / entry).touch()
            device = sysfs / entry / "device"
            device.mkdir(parents=True)
            (device / "vendor").write_text(vendor + "\n")
            (device / "driver").symlink_to(self.home / driver)
            if primary is not None:
                (device / "boot_vga").write_text(str(primary) + "\n")
            return device
        nvidia = gpu(128, "0x10de", "nvidia", None)
        self.assertFalse(fusion.graphics_pair(sysfs, nodes))
        intel = gpu(129, "0x8086", "i915", 1)
        self.assertTrue(fusion.graphics_pair(sysfs, nodes))
        (intel / "boot_vga").write_text("0")
        self.assertFalse(fusion.graphics_pair(sysfs, nodes))
        (intel / "boot_vga").write_text("1")
        (nvidia / "boot_vga").write_text("1")
        self.assertFalse(fusion.graphics_pair(sysfs, nodes))
        (nvidia / "boot_vga").unlink()
        (nodes / "renderD128").unlink()
        self.assertFalse(fusion.graphics_pair(sysfs, nodes))
        (nodes / "renderD128").touch()
        gpu(130, "0x10de", "nvidia", 0)
        self.assertFalse(fusion.graphics_pair(sysfs, nodes))

    def test_fusion_graphics_switch_is_reversible_and_only_changes_discrete_gpu(self):
        self.standard_profile()
        with patch.object(fusion, "graphics_pair", return_value=True):
            self.assertEqual(self.finish(True), "ready")
            profile = self.config.read_bytes()
            shortcuts = {p: p.read_bytes() for p in self.apps.iterdir()}
            for value in (False, True):
                settings = fusion.options(self.home, self.apps)
                self.assertIs(settings["dedicated"], not value)
                self.assertEqual(fusion.finish(self.home, self.apps, settings["fingerprint"], False,
                                               dedicated=value), "ready")
                self.assertIs(fusion.options(self.home, self.apps)["dedicated"], value)
                expected = profile if value else profile.replace(b"discrete_gpu: true", b"discrete_gpu: false")
                self.assertEqual(self.config.read_bytes(), expected)
            self.assertEqual(shortcuts, {p: p.read_bytes() for p in self.apps.iterdir()})
            self.assertEqual(self.config.with_name("bottle.yml.before-monet-display").read_bytes(), profile)

    def test_graphics_power_check_skips_device_batteries_and_handles_usb_chargers(self):
        supplies = self.home / "supplies"
        def add(name, **values):
            folder = supplies / name
            folder.mkdir(parents=True)
            for key, value in values.items():
                (folder / key).write_text(value + "\n")
            return folder

        self.assertIsNone(fusion.on_external_power(supplies))
        add("mouse", type="Battery", scope="Device")
        add("charger", type="Mains", online="0")
        self.assertIsNone(fusion.on_external_power(supplies))
        add("battery", type="Battery", present="1")
        add("peripheral", type="USB", online="1", scope="Device")
        self.assertIs(fusion.on_external_power(supplies), False)
        usb = add("usb-c", type="USB_PD", online="1")
        self.assertIs(fusion.on_external_power(supplies), True)
        (usb / "online").write_text("unknown")
        self.assertIsNone(fusion.on_external_power(supplies))
        (usb / "online").unlink()
        self.assertIsNone(fusion.on_external_power(supplies))

    def test_automatic_graphics_is_opt_in_and_keeps_manual_settings_across_updates(self):
        self.standard_profile()
        with patch.object(fusion, "graphics_pair", return_value=True), \
                patch.object(fusion, "wine_session", return_value=None), \
                patch.object(fusion, "on_external_power", return_value=False) as power:
            self.assertEqual(self.finish(True), "ready")
            before = self.config.read_bytes()
            entry = self.apps / fusion.APP
            identity = (self.apps / fusion.IDENTITY).read_bytes()
            settings = fusion.options(self.home, self.apps)
            self.assertFalse(settings["automatic"])
            self.assertIn("--command=bottles-cli", fusion.launch_command(self.home, apps=self.apps))
            power.assert_not_called()
            self.assertEqual(fusion.finish(self.home, self.apps, settings["fingerprint"], False,
                                           dedicated="automatic"), "ready")
            self.assertTrue(entry.read_bytes().endswith(fusion.AUTO_GRAPHICS))
            self.assertEqual(fusion.finish(self.home, self.apps, settings["fingerprint"], False,
                                           dedicated=False), "changed")
            command = fusion.launch_command(self.home, apps=self.apps)
            self.assertEqual(command[-3:], ["integrated", fusion.NAME, str(self.launch)])
            for state in (True, None):
                power.return_value = state
                self.assertIn("--command=bottles-cli", fusion.launch_command(self.home, apps=self.apps))
            fusion.refresh_shortcuts(self.apps, self.root, self.launch, self.identity, fusion.BOTTLES)
            settings = fusion.options(self.home, self.apps)
            self.assertTrue(settings["automatic"])
            self.assertTrue(settings["dedicated"])
            self.assertEqual((self.apps / fusion.IDENTITY).read_bytes(), identity)
            self.assertEqual(self.config.read_bytes(), before)
            self.assertEqual(fusion.finish(self.home, self.apps, settings["fingerprint"], False,
                                           dedicated=True), "ready")
            self.assertFalse(fusion.options(self.home, self.apps)["automatic"])
            self.assertEqual(self.config.read_bytes(), before)

    def test_automatic_graphics_ignores_changed_profiles_and_never_switches_a_live_session(self):
        self.standard_profile()
        with patch.object(fusion, "graphics_pair", return_value=True), \
                patch.object(fusion, "on_external_power", return_value=True) as power:
            self.assertEqual(fusion.finish(self.home, self.apps, self.fingerprint, False, dedicated=False), "ready")
            settings = fusion.options(self.home, self.apps)
            self.assertEqual(fusion.finish(self.home, self.apps, settings["fingerprint"], False,
                                           dedicated="automatic"), "ready")
            with patch.object(fusion, "wine_session", return_value="42"), \
                    patch.object(fusion, "fusion_clients", return_value={}):
                for args in ({"apps": self.apps}, {}):
                    command = fusion.launch_command(self.home, **args)
                    self.assertIn("--parent-pid=42", command)
                    self.assertIn("--command=bottles-cli", command)
            power.assert_not_called()
            self.assertEqual(fusion.launch_graphics(self.root, self.apps), ("dedicated", False))
            with patch.object(fusion, "graphics_pair", return_value=False):
                self.assertIsNone(fusion.launch_graphics(self.root, self.apps))
            raw = self.config.read_bytes()
            self.config.write_bytes(raw.replace(b"dxvk: true", b"dxvk: false"))
            self.assertIsNone(fusion.launch_graphics(self.root, self.apps))
            self.config.write_bytes(raw)
            entry = self.apps / fusion.APP
            entry.write_bytes(b"Name=Personal\n" + entry.read_bytes())
            self.assertIsNone(fusion.launch_graphics(self.root, self.apps))

    def test_managed_render_profile_survives_lingering_wine_without_switching_gpus(self):
        self.standard_profile()
        self.assertEqual(self.finish(), "ready")
        raw = self.config.read_bytes() + b"DXVK: dxvk-3.1.1\n"
        self.config.write_bytes(raw)
        with patch.object(fusion, "wine_session", return_value=None), \
                patch.object(fusion, "on_external_power") as power:
            cmd = fusion.launch_command(self.home, apps=self.apps)
            self.assertEqual(cmd[-4:], ["--render", "saved", fusion.NAME, str(self.launch)])
            power.assert_not_called()
            self.assertEqual(self.config.read_bytes(), raw)
        with patch.object(fusion, "wine_session", return_value="42"), \
                patch.object(fusion, "fusion_clients", return_value={}), \
                patch.object(fusion, "on_external_power") as power:
            entry = self.apps / fusion.APP
            entry.write_bytes(entry.read_bytes() + fusion.AUTO_GRAPHICS)
            cmd = fusion.launch_command(self.home, apps=self.apps)
            self.assertIn("--parent-pid=42", cmd)
            self.assertEqual(cmd[-4:], ["--render", "saved", fusion.NAME, str(self.launch)])
            power.assert_not_called()
            callback = fusion.launch_command(self.home)
            self.assertIn("--parent-pid=42", callback)
            self.assertNotIn("--render", callback)
            entry.write_bytes(entry.read_bytes().removesuffix(fusion.AUTO_GRAPHICS))
        for variant in (raw.replace(b"dxvk: true", b"dxvk: false"),
                        raw.replace(b"wayland: false", b"wayland: true"),
                        raw.replace(b"dxvk-3.1.1", b"dxvk-2.0"),
                        raw.replace(fusion.EMPTY, b"Environment_Variables:\n    DXVK_CONFIG: personal"),
                        raw + b"DXVK: dxvk-3.1.1\n", raw + b"Parameters: {}\n"):
            self.config.write_bytes(variant)
            self.assertIsNone(fusion.launch_graphics(self.root, self.apps))
        self.config.write_bytes(raw)
        for folder in (self.root, self.build, self.launch.parent, self.root / "drive_c"):
            custom = folder / "dxvk.conf"
            custom.write_text("dxgi.maxFrameLatency = 2")
            self.assertIsNone(fusion.launch_graphics(self.root, self.apps))
            custom.unlink()

    def test_graphics_executor_falls_back_only_before_dispatch(self):
        manager = Mock()
        executor = Mock()
        original = Mock()
        original.Parameters.discrete_gpu = True
        params = original.Parameters.copy.return_value
        params.discrete_gpu = True
        manager.return_value.local_bottles = {fusion.NAME: original}
        modules = {
            "gi": Mock(), "gi.repository": Mock(),
            "bottles.backend.managers.manager": SimpleNamespace(Manager=manager),
            "bottles.backend.wine.executor": SimpleNamespace(WineExecutor=executor),
            "bottles.frontend.params": SimpleNamespace(APP_ID=fusion.BOTTLES),
        }
        argv = ["-c", "integrated", fusion.NAME, str(self.launch)]
        with patch.dict(sys.modules, modules), patch.object(sys, "argv", argv), \
                patch.object(sys, "path", list(sys.path)), patch.object(os, "execv", side_effect=SystemExit) as fallback:
            run = executor.return_value.run_cli
            run.return_value = SimpleNamespace(ok=True)
            exec(fusion.GPU_LAUNCH, {})
            self.assertTrue(original.Parameters.discrete_gpu)
            self.assertFalse(params.discrete_gpu)
            executor.assert_called_once_with(original.copy.return_value, exec_path=str(self.launch), args="")
            run.return_value = SimpleNamespace(ok=False)
            with self.assertRaises(SystemExit) as error:
                exec(fusion.GPU_LAUNCH, {})
            self.assertEqual(error.exception.code, 1)
            run.side_effect = OSError("reply lost")
            with self.assertRaises(OSError):
                exec(fusion.GPU_LAUNCH, {})
            fallback.assert_not_called()
            original.Parameters.copy.return_value = original.Parameters
            with self.assertRaises(SystemExit):
                exec(fusion.GPU_LAUNCH, {})
            fallback.assert_called_once_with("/app/bin/bottles-cli",
                                             ["bottles-cli", "run", "-b", fusion.NAME, "-e", str(self.launch)])
            self.assertTrue(original.Parameters.discrete_gpu)
            self.assertEqual(run.call_count, 3)

    def test_render_settings_are_temporary_and_respect_web_choice_and_custom_overrides(self):
        manager, executor = Mock(), Mock()
        params = SimpleNamespace(discrete_gpu=True, dxvk=True, wayland=False)
        original = Mock()
        original.copy.return_value.DXVK = "dxvk-3.1.1"
        original.Parameters.copy.return_value = params
        manager.return_value.local_bottles = {fusion.NAME: original}
        modules = {
            "gi": Mock(), "gi.repository": Mock(),
            "bottles.backend.managers.manager": SimpleNamespace(Manager=manager),
            "bottles.backend.wine.executor": SimpleNamespace(WineExecutor=executor),
            "bottles.frontend.params": SimpleNamespace(APP_ID=fusion.BOTTLES),
        }
        argv = ["-c", "--render", "saved", fusion.NAME, str(self.launch)]
        web = {"WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": "--disable-gpu"}
        with patch.dict(sys.modules, modules), patch.object(sys, "argv", argv), \
                patch.object(sys, "path", list(sys.path)), patch.dict(os.environ, {}, clear=True), \
                patch.object(os, "cpu_count", return_value=20):
            for values in ({}, web, {"DXVK_CONFIG": "custom"}):
                original.copy.return_value.Environment_Variables = values.copy()
                exec(fusion.GPU_LAUNCH, {})
                self.assertEqual(original.copy.return_value.Environment_Variables, values)
                self.assertTrue(params.discrete_gpu)
                options = executor.call_args.kwargs
                if "DXVK_CONFIG" in values:
                    self.assertNotIn("environment", options)
                    continue
                env = options["environment"]
                self.assertIn("dxvk.numCompilerThreads=4", env["DXVK_CONFIG"])
                self.assertIn("dxvk.tearFree=True", env["DXVK_CONFIG"])
                self.assertIn("dxgi.maxFrameLatency=1", env["DXVK_CONFIG"])
                self.assertEqual(set(env), {"DXVK_CONFIG"})
            original.copy.return_value.Environment_Variables = web
            os.environ["DXVK_CONFIG_FILE"] = "custom"
            exec(fusion.GPU_LAUNCH, {})
            self.assertNotIn("environment", executor.call_args.kwargs)

    def test_graphics_switch_stays_out_of_custom_or_ambiguous_profiles(self):
        raw = self.standard_profile()
        gpu = b"    discrete_gpu: true\n"
        with patch.object(fusion, "graphics_pair", return_value=True):
            for custom in (raw.replace(gpu, b""), raw.replace(gpu, gpu * 2),
                           raw.replace(gpu, b"    discrete_gpu: 1\n"),
                           raw.replace(gpu, gpu + b"    discrete_gpu:\n"),
                           raw + b"Parameters: {}\n",
                           raw.replace(fusion.EMPTY, b"Environment_Variables:\n    DRI_PRIME: '1'"),
                           raw.replace(b"    dxvk: true", b"    dxvk: false"),
                           raw + b"Parameters:\n    discrete_gpu: false\n"):
                self.assertIsNone(fusion.controls(custom).get("dedicated"))
                with self.assertRaises(ValueError):
                    fusion.tuned(custom, 0, None, dedicated=True)
            with self.assertRaises(ValueError):
                fusion.tuned(raw, 0, None, dedicated=1)
        with patch.object(fusion, "graphics_pair", return_value=False):
            self.assertIsNone(fusion.options(self.home, self.apps).get("dedicated"))
            self.assertNotEqual(fusion.finish(self.home, self.apps, self.fingerprint, False, dedicated=False), "ready")
            self.assertEqual(self.config.read_bytes(), raw)
            self.assertFalse(self.apps.exists())

    def test_scale_uses_bottles_and_only_disables_unused_game_components(self):
        self.standard_profile()
        registry = self.root / "user.reg"
        registry.write_bytes(b'[Control Panel\\\\Desktop]\n"LogPixels"=dword:000000b6\n')
        self.assertEqual(fusion.finish(self.home, self.apps, self.fingerprint, False, dpi=182, web=True), "ready")
        args = self.update.call_args_list[0].args[0]
        self.assertEqual(args[5:9], ["reg", "-b", fusion.NAME, "add"])
        self.assertEqual(args[-6:], ["-v", "LogPixels", "-d", "182", "-t", "REG_DWORD"])
        raw = self.config.read_bytes()
        for row in (b"custom_dpi: 182", b"use_be_runtime: false", b"use_eac_runtime: false",
                    b"discrete_gpu: true", b"dxvk: true", fusion.WEB):
            self.assertIn(row, raw)
        self.assertNotIn(b"--no-sandbox", raw)
        self.assertTrue(fusion.options(self.home, self.apps)["web"])

    def test_migrate_direct_shortcut_and_restore_original_size_without_changing_handler(self):
        self.standard_profile()
        self.assertEqual(self.finish(True), "ready")
        app, handler = self.apps / fusion.APP, self.apps / fusion.IDENTITY
        original = handler.read_bytes()
        old = fusion.shortcut(self.launch, fusion.plan(self.home)[5], legacy=True)
        app.write_bytes(old + b"Comment=Open Autodesk Fusion in Bottles\n")
        review = fusion.options(self.home, self.apps)
        self.assertTrue(review["installed"])
        with patch.object(fusion, "set_dpi") as dpi:
            self.assertEqual(fusion.finish(self.home, self.apps, review["fingerprint"], False, dpi=182, web=True), "ready")
            dpi.assert_called_once_with(self.config, 182)
            self.assertIn(fusion.COMMAND, app.read_text())
            self.assertEqual(fusion.finish(self.home, self.apps, review["fingerprint"], False), "changed")
            new = fusion.options(self.home, self.apps)
            self.assertEqual(fusion.finish(self.home, self.apps, new["fingerprint"], False, dpi=96, web=False), "ready")
            dpi.assert_called_with(self.config, 96)
        self.assertIn(fusion.EMPTY, self.config.read_bytes())
        self.assertEqual(handler.read_bytes(), original)
        app.write_bytes(old + b"Actions=Custom;\n")
        self.assertEqual(fusion.options(self.home, self.apps), {})

    def test_custom_values_and_other_programs_stay_intact(self):
        raw = self.standard_profile().replace(fusion.EMPTY, b"Environment_Variables:\n    MY_SETTING: keep")
        raw = raw.replace(b"use_be_runtime: true", b"use_be_runtime: false")
        raw = raw.replace(b"dpi_scaling: default", b"dpi_scaling: application")
        self.assertEqual(fusion.tuned(raw, 0, None), raw)
        self.assertFalse(fusion.controls(raw)["canWeb"])
        for dpi, web in [(182, None), (0, True), (999, None)]:
            with self.assertRaises(ValueError):
                fusion.tuned(raw, dpi, web)

    def test_failed_display_change_does_not_publish_shortcuts_or_change_the_profile(self):
        original = self.standard_profile()
        with patch.object(fusion, "set_dpi", side_effect=[ValueError(), None]) as change:
            self.assertEqual(fusion.finish(self.home, self.apps, self.fingerprint, False, dpi=182), "failed")
            change.assert_called_with(self.config, 96)
        self.assertEqual(self.config.read_bytes(), original)
        self.assertFalse((self.apps / fusion.APP).exists())

    def client(self, number="118", name="Fusion360.exe", *, prefix=None):
        proc = self.home / "proc"
        pid = proc / "123/root/proc" / number
        pid.mkdir(parents=True, exist_ok=True)
        path = "C:\\Program Files\\Autodesk\\webdeploy\\production\\" + self.build.name + "\\" + name
        (pid / "cmdline").write_bytes(path.encode() + b"\0")
        (pid / "comm").write_text("OFU::loadCloudF\n")
        (pid / "environ").write_bytes(b"WINEPREFIX=" + os.fsencode(prefix or self.root) + b"\0")
        tick = int(fusion.time.clock_gettime(fusion.time.CLOCK_BOOTTIME) * os.sysconf("SC_CLK_TCK"))
        (pid / "stat").write_text(f"{number} (name with ) spaces) S " + "0 " * 18 + str(tick))
        return pid

    def running(self):
        self.enterContext(patch.object(fusion, "wine_session", return_value="123"))
        lookup = fusion.fusion_clients
        self.enterContext(patch.object(fusion, "fusion_clients",
                                       side_effect=lambda root, pid: lookup(root, pid, self.home / "proc")))
        self.update.return_value.returncode = 0
        launch = self.enterContext(patch.object(fusion.subprocess, "Popen"))
        launch.return_value.wait.return_value = 0
        return launch

    def test_second_window_joins_the_running_server_and_leaves_autodesk_in_control(self):
        self.assertEqual(self.finish(), "ready")
        launch = self.running()
        self.client()
        with patch.object(fusion, "owned_targets", return_value=[("0x8", b"360")]), \
                patch.object(fusion.time, "sleep", side_effect=lambda _: self.client("119", "FusionLauncher.exe")):
            self.assertIsNone(fusion.open_second_window(self.home, self.apps))
        launch.assert_called_once()
        command = launch.call_args.args[0]
        self.assertEqual(command[:4], ["/usr/bin/flatpak", "run", "--parent-pid=123", "--parent-share-pids"])
        self.assertEqual(command[-5:], ["run", "-b", fusion.NAME, "-e", str(self.launch)])
        self.assertTrue(fusion.open_second_window(self.home, self.apps))  # launcher still busy
        self.client("119")
        self.assertIn("already", fusion.open_second_window(self.home, self.apps))
        launch.assert_called_once()

    def test_second_window_requires_a_stable_editor_and_never_falls_back_to_cold_launch(self):
        self.assertEqual(self.finish(), "ready")
        launch = self.running()
        self.assertTrue(fusion.open_second_window(self.home, self.apps))
        self.client()
        with fusion.bottle_lock(self.root):
            self.assertTrue(fusion.open_second_window(self.home, self.apps))
        with patch.object(fusion, "owned_targets", return_value=None):
            self.assertTrue(fusion.open_second_window(self.home, self.apps))
        with patch.object(fusion, "owned_targets", return_value=[("0x8", b"360")]), \
                patch.object(fusion, "wine_session", side_effect=["123", "124"]):
            with self.assertRaisesRegex(ValueError, "session changed"):
                fusion.open_second_window(self.home, self.apps)
        launch.assert_not_called()

    def test_window_identity_requires_the_real_profile_and_managed_shortcut(self):
        pid = self.client()
        info = pid / "root/.flatpak-info"
        info.parent.mkdir()
        info.write_text("[Application]\nname=com.usebottles.bottles\n")
        def accepted(number="118"):
            return fusion.owns_fusion_window(self.home, self.apps, number, pid.parent)

        self.assertFalse(accepted())
        self.assertEqual(self.finish(), "ready")
        self.assertTrue(accepted())
        for invalid in ("", "118/.", "../118", "119", "0118", "0", "118\n"):
            self.assertFalse(accepted(invalid))
        info.write_text("name=other\n")
        self.assertFalse(accepted())
        info.write_text("name=com.usebottles.bottles\n")
        self.client(name="FusionLauncher.exe")
        self.assertFalse(accepted())
        self.client(prefix=self.home / "other")
        self.assertFalse(accepted())
        self.client()
        self.assertTrue(accepted())
        (self.apps / fusion.APP).write_bytes(b"Name=Personal\n")
        self.assertFalse(accepted())

    @unittest.skipUnless(sys.platform == "linux", "Linux desktop helper pipes")
    def test_window_burst_shares_display_and_revalidates_late_windows(self):
        for still_owned in (True, False):
            with self.subTest(still_owned=still_owned), ExitStack() as stack:
                reader, writer = os.pipe()
                updates = stack.enter_context(os.fdopen(reader, "rb"))
                notify = stack.enter_context(os.fdopen(writer, "wb", buffering=0))
                notify.write(b"....")  # Arrived while importing Xlib.
                connection = Mock()
                connect = stack.enter_context(patch.object(fusion, "window_display", return_value=connection))
                stack.enter_context(patch.object(fusion, "owns_fusion_window", side_effect=[True, still_owned]))
                scans = []

                def scan(display, pid):
                    scans.append((display, pid))
                    if len(scans) == 1:
                        notify.write(b"..")
                        notify.close()

                stack.enter_context(patch.object(fusion, "identify_windows", side_effect=scan))
                covered = fusion.identify(self.home, self.apps, "123", updates)
                self.assertEqual(covered, 7 if still_owned else 5)
                self.assertEqual(scans, [(connection, 123)] * (2 if still_owned else 1))
                connect.assert_called_once_with()
                connection.close.assert_called_once_with()

    def test_window_identity_uses_host_owner_and_skips_dialogs_and_other_apps(self):
        try:
            from Xlib import Xatom
        except ImportError:
            self.skipTest("Xlib required for XWayland window identity")
        display = Mock()
        display.intern_atom.side_effect = lambda name: name
        display.screen().root.get_property.return_value = SimpleNamespace(value=range(1, 8))
        display.res_query_client_ids.side_effect = lambda specs: SimpleNamespace(
            ids=[SimpleNamespace(value=[900 if specs[0]["client"] != 1 else 118])])
        windows = {}
        def properties(xid, prop):
            if prop == "_KDE_NET_WM_DESKTOP_FILE":
                return SimpleNamespace(value=b"personal") if xid == 2 else None
            if prop == "_NET_WM_WINDOW_TYPE":
                return SimpleNamespace(value=["_NET_WM_WINDOW_TYPE_" + ("DIALOG" if xid == 3 else "NORMAL")])
            if prop == "_NET_WM_STATE" and xid == 4:
                return SimpleNamespace(value=["_NET_WM_STATE_SKIP_TASKBAR"])
            return None

        for xid in range(1, 8):
            window = windows[xid] = Mock()
            window.get_property.side_effect = lambda prop, *args, xid=xid: properties(xid, prop)
            window.get_wm_class.return_value = ("other", "other") if xid == 5 else ("steam_proton", "steam_proton")
            window.get_wm_transient_for.return_value = xid == 6
        display.create_resource_object.side_effect = lambda kind, xid: windows[xid]
        display.has_extension.return_value = False
        fusion.identify_windows(display, 900)
        display.res_query_client_ids.assert_not_called()
        display.has_extension.return_value = True
        fusion.identify_windows(display, 900)
        for xid in range(1, 7):
            windows[xid].change_property.assert_not_called()
        windows[1].get_property.assert_not_called()
        windows[7].change_property.assert_called_once_with(
            "_KDE_NET_WM_DESKTOP_FILE", "UTF8_STRING", 8, b"monet-autodesk-fusion")
        display.screen().root.get_property.assert_called_once_with("_NET_CLIENT_LIST", Xatom.WINDOW, 0, 4096)

    def test_handoff_skips_prefix_work_for_unrelated_guests_and_rechecks_late_clients(self):
        proc = self.home / "proc"
        editor = self.client()
        for number in range(10, 58):
            self.client(str(number), "helper.exe")
        self.client("116", "FusionLauncher.exe")
        self.client("117", "Fusion360.exe.bak")
        self.client("119").joinpath("cmdline").unlink()  # Exited during discovery.
        with patch.object(os, "fsencode", wraps=os.fsencode) as encode:
            found = fusion.fusion_clients(self.root, "123", proc)
        self.assertEqual(found, {(None, "116"): b"launcher", (None, "118"): b"360"})
        prefix = "WINEPREFIX=" + str(self.root)
        self.assertLessEqual(sum(c.args == (prefix,) for c in encode.call_args_list), 2)

        # A later handoff check must read this PID's new profile and the new editor.
        (editor / "environ").write_bytes(b"WINEPREFIX=/other\0")
        self.client("120")
        self.assertEqual(fusion.fusion_clients(self.root, "123", proc),
                         {(None, "116"): b"launcher", (None, "120"): b"360"})
        with patch.object(os, "getuid", return_value=os.getuid() + 1):
            self.assertEqual(fusion.fusion_clients(self.root, "123", proc), {})

    def test_window_owner_must_match_guest_pid_and_namespace(self):
        guest = self.client()
        (guest / "ns").mkdir()
        (guest / "ns/pid").symlink_to("pid:[10]")
        proc = self.home / "proc"
        clients = fusion.fusion_clients(self.root, "123", proc)
        self.assertEqual(clients, {("pid:[10]", "118"): b"360"})
        for owner, ns in ((810, 10), (910, 11)):
            folder = proc / str(owner)
            (folder / "ns").mkdir(parents=True)
            (folder / "ns/pid").symlink_to(f"pid:[{ns}]")
            (folder / "status").write_text(f"Name:\tworker\nNSpid:\t{owner}\t118\n")
        self.assertEqual(fusion.owner_program(810, clients, proc), b"360")
        self.assertIsNone(fusion.owner_program(910, clients, proc))
        (proc / "810/status").write_text("NSpid:\t810\t119\n")
        self.assertIsNone(fusion.owner_program(810, clients, proc))
        (proc / "810/status").unlink()
        self.assertIsNone(fusion.owner_program(810, clients, proc))

    def test_desktop_focus_sends_only_matching_host_pid_and_respects_ambiguous_reply(self):
        clients = {("pid:[10]", "118"): b"360"}
        self.ps.side_effect = [b"i 1\n", b"i -1\n", b"i 0\n", FileNotFoundError]
        with patch.object(fusion, "wine_windows", return_value=[("0x3", "118", ""), ("0x4", "118", "")]), \
                patch.object(fusion, "bottle_pids", return_value=["118", "901"]), \
                patch.object(fusion, "owner_program", side_effect=lambda pid, _: b"360" if pid == "901" else None), \
                patch.object(fusion, "matching_windows", return_value=[]) as legacy:
            self.assertTrue(fusion.focus_running(clients))
            self.assertFalse(fusion.focus_running(clients))
            legacy.assert_not_called()
            for _ in range(2):
                self.assertFalse(fusion.focus_running(clients))
            self.assertEqual(legacy.call_count, 2)
        for call in self.ps.call_args_list:
            self.assertEqual(call.args[0][-3:], ["ActivateFusion", "s", "901"])
        self.update.assert_not_called()

    def test_desktop_focus_resolves_two_editors_to_distinct_host_pids(self):
        clients = {("ns", "118"): b"360", ("ns", "119"): b"360"}
        self.ps.return_value = b"i 1\n"
        with patch.object(fusion, "bottle_pids", return_value=["901", "901", "902"]), \
                patch.object(fusion, "owner_program", return_value=b"360"):
            self.assertTrue(fusion.focus_desktop(clients))
        self.assertEqual(self.ps.call_args.args[0][-3:], ["ActivateFusion", "s", "901 902"])

    def test_desktop_focus_skips_ambiguous_or_unverified_clients(self):
        for clients in ({(None, "118"): b"360"}, {("ns", "118"): b"launcher"},
                        {("ns", "118"): b"360", ("ns2", "119"): b"360"}):
            self.assertIsNone(fusion.focus_desktop(clients))
        self.ps.assert_not_called()

    def test_repeat_click_reuses_identified_main_window_with_no_title(self):
        self.ps.side_effect = ["0x3 0 118 steam_proton.steam_proton host\n",
                               b'_KDE_NET_WM_DESKTOP_FILE(UTF8_STRING) = "monet-autodesk-fusion"\n']
        self.update.return_value.returncode = 0
        with patch.object(fusion, "owned_targets") as lookup:
            self.assertTrue(fusion.focus_running({("pid:[10]", "118"): b"360"}))
        lookup.assert_not_called()
        self.update.assert_called_once_with(["/usr/bin/wmctrl", "-ia", "0x3"], timeout=1)

    def test_shared_guest_pid_prefers_the_host_owner_over_a_matching_title(self):
        self.ps.return_value = ("0x3 0 118 steam_proton.steam_proton host Autodesk Fusion\n"
                                "0x4 0 118 steam_proton.steam_proton host My project\n")
        self.update.return_value.returncode = 0
        clients = {("pid:[10]", "118"): b"360"}
        with patch.object(fusion, "owned_targets", return_value=[("0x4", b"360")]):
            self.assertTrue(fusion.focus_running(clients))
        self.update.assert_called_once_with(["/usr/bin/wmctrl", "-ia", "0x4"], timeout=1)
        self.update.reset_mock()
        with patch.object(fusion, "owned_targets", side_effect=[[], [("0x3", b"360"), ("0x4", b"360")]]):
            self.assertFalse(fusion.focus_running(clients))
            self.assertFalse(fusion.focus_running(clients))
        self.update.assert_not_called()

    def test_missing_window_pid_requires_host_owner_even_with_fusion_title(self):
        self.ps.return_value = ("0x3 0 0 steam_proton.steam_proton host Autodesk Fusion\n"
                                "0x4 0 0 fusion360.exe.fusion360.exe host Part 1\n")
        clients = {("pid:[10]", "118"): b"360"}
        self.update.return_value.returncode = 0
        with patch.object(fusion, "owned_targets", side_effect=[None, [], [("0x4", b"360")]]):
            self.assertFalse(fusion.focus_running(clients))
            self.assertFalse(fusion.focus_running(clients))
            self.update.assert_not_called()
            self.assertTrue(fusion.focus_running(clients))
        self.update.assert_called_once_with(["/usr/bin/wmctrl", "-ia", "0x4"], timeout=1)

    def test_differing_window_pid_must_be_verified_instead_of_skipping_a_design(self):
        clients = {("pid:[10]", "118"): b"360"}
        self.ps.return_value = "0x4 0 9301 steam_proton.steam_proton host Autodesk Fusion\n"
        with patch.object(fusion, "owned_targets", side_effect=[None, [], [("0x4", b"360")]]):
            self.assertEqual(fusion.focus_targets(clients), [])
            self.assertEqual(fusion.focus_targets(clients), [])
            self.assertEqual(fusion.focus_targets(clients), [("0x4", b"360")])
        self.update.assert_not_called()

    def test_other_wine_window_disables_the_guest_id_shortcut(self):
        clients = {("pid:[10]", "118"): b"360"}
        rows = ("0x3 0 118 steam_proton.steam_proton host Game - Autodesk Fusion\n"
                "0x4 0 9301 fusion360.exe.fusion360.exe host Part 1\n")
        self.ps.side_effect = [rows, b'_KDE_NET_WM_DESKTOP_FILE(UTF8_STRING) = "monet-autodesk-fusion"']
        with patch.object(fusion, "owned_targets", return_value=[("0x4", b"360")]) as lookup:
            self.assertEqual(fusion.focus_targets(clients), [("0x4", b"360")])
        lookup.assert_called_once_with(clients)
        self.assertEqual(self.ps.call_count, 1)
        self.ps.side_effect = [rows]
        with patch.object(fusion, "owned_targets", return_value=None):
            self.assertEqual(fusion.focus_targets(clients), [])

    def test_window_list_error_can_recover_using_only_verified_owners(self):
        clients = {("pid:[10]", "118"): b"360"}
        self.ps.side_effect = [subprocess.TimeoutExpired("wmctrl", 1), OSError()]
        with patch.object(fusion, "owned_targets", side_effect=[None, [("0x4", b"360")]]):
            self.assertEqual(fusion.focus_targets(clients), [])
            self.assertEqual(fusion.focus_targets(clients), [("0x4", b"360")])
        self.update.assert_not_called()

    def test_design_choice_uses_current_desktop_and_stacking_only_after_ownership(self):
        try:
            import Xlib
        except ImportError:
            self.skipTest("Xlib required for XWayland window selection")
        display = Mock()
        display.intern_atom.side_effect = lambda name: name
        props = {"_NET_CURRENT_DESKTOP": [1], "_NET_CLIENT_LIST_STACKING": [30, 20, 10, 99]}
        minimized = set()
        locations = {30: 1, 20: 1, 10: 2}

        def property_value(value):
            return SimpleNamespace(value=value, bytes_after=0)

        def flags(xid, prop):
            if prop == "_NET_WM_DESKTOP":
                return property_value([locations[xid]])
            return property_value(["_NET_WM_STATE_HIDDEN"] if xid in minimized else [])

        display.screen().root.get_property.side_effect = lambda name, *args: property_value(props[name])
        windows = []
        for xid in locations:
            window = Mock(id=xid)
            window.get_property.side_effect = lambda name, *args, xid=xid: flags(xid, name)
            windows.append((window, b"360", False))
        clients = {("pid:[10]", "118"): b"360"}
        self.ps.return_value = "0x63 1 0 steam_proton.steam_proton host Autodesk Fusion\n"
        self.update.return_value.returncode = 0
        with patch.object(fusion, "window_display", return_value=display), \
                patch.object(fusion, "fusion_windows", return_value=windows):
            self.assertEqual(fusion.focus_targets(clients), [(hex(20), b"360")])
            minimized.add(20)
            self.assertEqual(fusion.focus_targets(clients), [(hex(30), b"360")])
            minimized.add(30)
            self.assertEqual(fusion.focus_targets(clients), [(hex(20), b"360")])
            props["_NET_CURRENT_DESKTOP"] = [3]
            self.assertFalse(fusion.focus_running(clients))
            locations[10] = 0xffffffff
            self.assertEqual(fusion.focus_targets(clients), [(hex(10), b"360")])
            props["_NET_CLIENT_LIST_STACKING"] = [10, 99]  # Stale during a window change.
            self.assertFalse(fusion.focus_running(clients))
            self.update.assert_not_called()

    def test_wrong_shortcut_or_missing_xprop_cannot_overrule_ownership(self):
        rows = "0x3 0 118 steam_proton.steam_proton host Autodesk Fusion\n"
        self.ps.side_effect = [rows, b'_KDE_NET_WM_DESKTOP_FILE(UTF8_STRING) = "personal"', rows, FileNotFoundError]
        with patch.object(fusion, "owned_targets", return_value=[]) as lookup:
            for _ in range(2):
                self.assertFalse(fusion.focus_running({("pid:[10]", "118"): b"360"}))
            self.assertEqual(lookup.call_count, 2)
        self.update.assert_not_called()

    def test_repeated_click_raises_only_the_fusion_window(self):
        self.client()
        self.client("116", "FusionLauncher.exe")
        self.client("126", prefix=self.home / "other")
        launch = self.running()
        self.ps.return_value = ("0x01000000 0 116 steam_proton.steam_proton host Initializing - Autodesk Fusion\n"
                                "0x01000001 0 118 steam_proton.steam_proton host Some game\n"
                                "0x01000002 0 118 zen.zen host Autodesk Fusion - Browser\n"
                                "0x01000004 0 126 steam_proton.steam_proton host Autodesk Fusion\n"
                                "0x01000003 0 118 steam_proton.steam_proton host Part A – Autodesk Fusion 360\n")
        self.ini.unlink()  # A running design remains reachable while updating.
        fusion.open_fusion(self.home, self.apps)
        launch.assert_not_called()
        self.assertEqual(self.update.call_args.args[0], ["/usr/bin/wmctrl", "-ia", "0x01000003"])

    def test_late_window_gets_an_early_retry(self):
        self.client()
        launch = self.running()
        self.ps.side_effect = ["", "0x1234 0 118 fusion360.exe.fusion360.exe host Autodesk Fusion\n"]
        with patch.object(fusion.time, "sleep") as pause:
            fusion.open_fusion(self.home, self.apps)
        pause.assert_called_once()
        self.assertLess(pause.call_args.args[0], 0.15)
        launch.assert_not_called()
        self.update.assert_called_once_with(["/usr/bin/wmctrl", "-ia", "0x1234"], timeout=1)

    def test_window_that_misses_the_early_retry_still_gets_focus(self):
        self.client()
        launch = self.running()
        self.ps.side_effect = ["", "", "0x1234 0 118 fusion360.exe.fusion360.exe host Autodesk Fusion\n"]
        with patch.object(fusion.time, "sleep") as pause:
            fusion.open_fusion(self.home, self.apps)
        self.assertAlmostEqual(sum(call.args[0] for call in pause.call_args_list), 0.35)
        launch.assert_not_called()
        self.update.assert_called_once_with(["/usr/bin/wmctrl", "-ia", "0x1234"], timeout=1)

    def test_click_between_launcher_exit_and_main_process_does_not_launch_twice(self):
        launch = self.running()
        self.ps.return_value = "0x3 0 118 steam_proton.steam_proton host Autodesk Fusion\n"
        with patch.object(fusion.time, "sleep", side_effect=lambda _: self.client()):
            fusion.open_fusion(self.home, self.apps)
        launch.assert_not_called()
        self.update.assert_called_once_with(["/usr/bin/wmctrl", "-ia", "0x3"], timeout=1)

    def test_recheck_uses_the_replacement_server_when_the_launcher_restarts_wine(self):
        self.client("116", "FusionLauncher.exe")
        launch = self.running()
        self.ps.return_value = "0x3 0 118 steam_proton.steam_proton host Autodesk Fusion\n"
        def restarted(_):
            self.client()
            (self.home / "proc/123").rename(self.home / "proc/456")
            fusion.wine_session.return_value = "456"
        with patch.object(fusion.time, "sleep", side_effect=restarted):
            fusion.open_fusion(self.home, self.apps)
        launch.assert_not_called()
        self.update.assert_called_once_with(["/usr/bin/wmctrl", "-ia", "0x3"], timeout=1)

    def test_colliding_guest_pids_never_pick_an_arbitrary_window(self):
        self.client()
        launch = self.running()
        self.ps.return_value = ("0x3 0 118 steam_proton.steam_proton host One - Autodesk Fusion\n"
                                "0x4 0 118 steam_proton.steam_proton host Two - Autodesk Fusion\n")
        with patch.object(fusion.time, "sleep"):
            fusion.open_fusion(self.home, self.apps)
        launch.assert_not_called()
        self.update.assert_called_once()
        self.assertEqual(self.update.call_args.args[0][0], "/usr/bin/notify-send")

    def test_main_window_can_be_raised_while_first_click_still_holds_lock(self):
        launch = self.running()
        def while_starting(**kwargs):
            self.client()
            self.ps.return_value = "0x3 0 118 steam_proton.steam_proton host Autodesk Fusion\n"
            fusion.open_fusion(self.home, self.apps)
            return 0
        launch.return_value.wait.side_effect = while_starting
        fusion.open_fusion(self.home, self.apps)
        launch.assert_called_once()
        self.update.assert_called_once_with(["/usr/bin/wmctrl", "-ia", "0x3"], timeout=1)

    def test_no_second_launch_when_window_lookup_or_activation_fails(self):
        self.client()
        launch = self.running()
        self.ps.side_effect = FileNotFoundError
        with patch.object(fusion.time, "sleep"):
            fusion.open_fusion(self.home, self.apps)
            self.ps.side_effect = None
            self.ps.return_value = "0x3 0 118 steam_proton.steam_proton host Autodesk Fusion\n"
            self.update.return_value.returncode = 1
            fusion.open_fusion(self.home, self.apps)
        self.assertEqual(self.update.call_args.args[0][0], "/usr/bin/notify-send")
        launch.assert_not_called()

    def test_only_a_recent_launcher_holds_a_slow_start(self):
        pid = self.client("116", "FusionLauncher.exe")
        self.client("119", "AdskIdentityManager.exe")
        self.client("120", "Fusion360.exe.bak")
        self.client("121", prefix=self.home / "other")
        self.client("122").joinpath("environ").unlink()
        launch = self.running()
        with patch.object(fusion.time, "sleep"):
            fusion.open_fusion(self.home, self.apps)
        launch.assert_not_called()
        self.assertEqual(self.update.call_args.args[0][0], "/usr/bin/notify-send")
        (pid / "cmdline").write_bytes((pid / "cmdline").read_bytes() + b"Fusion360.exe\0")
        with patch.object(fusion.time, "clock_gettime", return_value=10**10):
            fusion.open_fusion(self.home, self.apps)
        launch.assert_called_once()
        self.assertIn("--parent-pid=123", launch.call_args.args[0])

    def test_close_during_recheck_allows_a_real_restart(self):
        pid = self.client()
        launch = self.running()
        with patch.object(fusion.time, "sleep", side_effect=lambda _: (pid / "cmdline").unlink(missing_ok=True)):
            fusion.open_fusion(self.home, self.apps)
        launch.assert_called_once()
        self.update.assert_not_called()

    def test_no_title_only_match_or_guest_scan_in_the_host_namespace(self):
        proc = self.home / "proc"
        (proc / "123/root").mkdir(parents=True)
        (proc / "123/root/proc").symlink_to(proc)
        self.assertEqual(fusion.fusion_clients(self.root, "123", proc), {})
        self.assertEqual(fusion.fusion_clients(self.root, "gone", proc), {})
        self.ps.return_value = "0x5 0 118 steam_proton.steam_proton host Autodesk Fusion\n"
        launch = self.running()
        fusion.open_fusion(self.home, self.apps)
        launch.assert_called_once()
        self.ps.assert_not_called()
        self.update.assert_not_called()

    def test_duplicate_click_during_startup_does_not_run_another_installer_or_wine(self):
        with patch.object(fusion.subprocess, "Popen") as launch:
            launch.return_value.wait.side_effect = lambda **_: fusion.open_fusion(self.home, self.apps)
            fusion.open_fusion(self.home, self.apps)
        launch.assert_called_once()
        self.assertEqual(launch.call_args.args[0][-2:], ["-e", str(self.launch)])

    def test_click_and_setup_after_detached_cli_exit_cannot_race_a_pending_window(self):
        def while_pending(root):
            self.assertEqual(root, self.root)
            self.assertEqual(self.finish(), "busy")
            fusion.open_fusion(self.home, self.apps)
            return "ready"

        self.handoff.side_effect = while_pending
        with patch.object(fusion, "wine_session", return_value=None), patch.object(fusion.subprocess, "Popen") as start:
            start.return_value.wait.return_value = 0
            fusion.open_fusion(self.home, self.apps)
            self.handoff.assert_called_once()
            start.assert_called_once()
            # A later explicit click can try again if no window appeared.
            fusion.open_fusion(self.home, self.apps)
            self.assertEqual(start.call_count, 2)

    def test_failed_cli_releases_locks_without_waiting_for_a_window(self):
        with patch.object(fusion, "wine_session", return_value=None), patch.object(fusion.subprocess, "Popen") as start:
            start.return_value.wait.side_effect = [1, 0]
            with self.assertRaises(OSError):
                fusion.open_fusion(self.home, self.apps)
            fusion.open_fusion(self.home, self.apps)
            self.assertEqual(start.call_count, 2)
            self.handoff.assert_called_once()

    def test_only_dispatched_managed_launch_gets_a_boost_and_failure_cancels_it(self):
        self.standard_profile()
        self.assertEqual(self.finish(), "ready")
        with patch.object(fusion, "wine_session", return_value=None), \
                patch.object(fusion.subprocess, "Popen") as start, patch.object(threading, "Thread") as worker:
            start.return_value.wait.side_effect = [0, 1, 0]
            fusion.open_fusion(self.home, self.apps)
            worker.assert_not_called()
            self.config.write_bytes(self.config.read_bytes() + b"DXVK: dxvk-3.1.1\n")
            with self.assertRaises(OSError):
                fusion.open_fusion(self.home, self.apps)
            self.assertIs(worker.call_args.kwargs["target"], fusion.startup_power)
            self.assertTrue(worker.call_args.kwargs["args"][0].is_set())
            self.assertEqual(worker.call_args.kwargs["args"][2], self.root)
            worker.return_value.start.side_effect = RuntimeError("unavailable")
            fusion.open_fusion(self.home, self.apps)
            self.assertEqual(start.call_count, 3)
            self.assertEqual(worker.call_count, 2)

    def test_long_lived_cli_releases_both_locks_once_the_window_is_ready(self):
        def wait(timeout):
            if not self.handoff.called:
                raise fusion.subprocess.TimeoutExpired("launch", timeout)
            for path in (self.root, self.root / "drive_c"):
                with fusion.bottle_lock(path) as acquired:
                    self.assertTrue(acquired)
            return 0

        with patch.object(fusion, "wine_session", return_value=None), patch.object(fusion.subprocess, "Popen") as start:
            start.return_value.returncode = None
            start.return_value.wait.side_effect = wait
            fusion.open_fusion(self.home, self.apps)
            self.assertEqual(start.return_value.wait.call_count, 2)
            self.handoff.assert_called_once()

    def test_error_after_splash_stops_the_hold_and_reports_once_outside_the_locks(self):
        self.standard_profile()
        self.assertEqual(self.finish(), "ready")
        self.config.write_bytes(self.config.read_bytes() + b"DXVK: dxvk-3.1.1\n")
        self.handoff.side_effect = ["ready", "empty", "empty"]

        def unlocked(seconds):
            self.assertGreater(seconds, 0)
            for path in (self.root, self.root / "drive_c"):
                with fusion.bottle_lock(path) as acquired:
                    self.assertTrue(acquired)

        with patch.object(fusion, "wine_session", return_value=None), \
                patch.object(fusion.subprocess, "Popen") as start, patch.object(threading, "Thread") as worker, \
                patch.object(fusion.time, "sleep", side_effect=unlocked) as pause:
            start.return_value.returncode = None
            start.return_value.wait.side_effect = [subprocess.TimeoutExpired("launch", .1), 1]
            with self.assertRaisesRegex(OSError, "Fusion launch failed"):
                fusion.open_fusion(self.home, self.apps)
            start.assert_called_once()
            pause.assert_called_once()
            self.assertTrue(worker.call_args.kwargs["args"][0].is_set())

    def test_late_cli_failure_allows_a_running_editor_or_replacement_updater(self):
        for remaining in (["ready"], ["starting"], ["empty", "starting"], ["empty", "ready"]):
            with self.subTest(remaining=remaining), patch.object(fusion, "wine_session", return_value=None), \
                    patch.object(fusion.subprocess, "Popen") as start, patch.object(fusion.time, "sleep") as pause:
                self.handoff.side_effect = ["ready", *remaining]
                start.return_value.returncode = None
                start.return_value.wait.side_effect = [subprocess.TimeoutExpired("launch", .1), 1]
                fusion.open_fusion(self.home, self.apps)
                start.assert_called_once()
                self.assertEqual(pause.call_count, len(remaining) - 1)

    def test_optional_startup_trace_keeps_only_the_cli_status_and_window_observation(self):
        timeout = subprocess.TimeoutExpired("private launch command", .1)
        for responses, expected, fails in (
                ([7], "window=unseen status=7", True),
                ([timeout, -9], "window=seen status=-9", True),
                ([timeout, 0], "window=seen status=0", False),
                ([timeout, timeout], "window=seen status=pending", False)):
            with self.subTest(expected), patch.dict(os.environ, MONET_FUSION_STARTUP_DIAGNOSTICS="1"), \
                    patch.object(fusion, "wine_session", return_value=None), \
                    patch.object(fusion.subprocess, "Popen") as start, patch.object(fusion.time, "sleep"), \
                    patch.object(fusion.os, "write") as write:
                self.handoff.side_effect = ["ready", "empty", "empty"]
                start.return_value.returncode = None
                start.return_value.wait.side_effect = responses
                if fails:
                    with self.assertRaises(OSError):
                        fusion.open_fusion(self.home, self.apps)
                else:
                    fusion.open_fusion(self.home, self.apps)
                write.assert_called_once_with(2, f"Monet Fusion launcher: {expected}\n".encode())
                start.assert_called_once()

    def test_startup_trace_is_optional_and_cannot_interrupt_the_launch(self):
        with patch.object(fusion, "wine_session", return_value=None), \
                patch.object(fusion.subprocess, "Popen") as start, \
                patch.object(fusion.os, "write", side_effect=BrokenPipeError) as write, \
                patch.dict(os.environ, MONET_FUSION_STARTUP_DIAGNOSTICS="0"):
            start.return_value.wait.return_value = start.return_value.returncode = 0
            fusion.open_fusion(self.home, self.apps)
            write.assert_not_called()
            os.environ["MONET_FUSION_STARTUP_DIAGNOSTICS"] = "1"
            fusion.open_fusion(self.home, self.apps)
            write.assert_called_once_with(2, b"Monet Fusion launcher: window=unseen status=0\n")
            self.assertEqual(start.call_count, 2)

    def test_running_cli_at_end_of_startup_budget_does_not_report_a_failure(self):
        with patch.object(fusion, "wine_session", return_value=None), patch.object(fusion.subprocess, "Popen") as start:
            start.return_value.returncode = None
            start.return_value.wait.side_effect = subprocess.TimeoutExpired("launch", .1)
            fusion.open_fusion(self.home, self.apps)
            start.assert_called_once()
            self.handoff.assert_called_once()
            self.assertEqual(start.return_value.wait.call_count, 2)

    def test_setup_cannot_write_while_the_launcher_is_starting(self):
        during = []
        def launching(**_):
            during.append(self.finish())
            return 0
        with patch.object(fusion, "wine_session", return_value=None), patch.object(fusion.subprocess, "Popen") as start:
            start.return_value.wait.side_effect = launching
            fusion.open_fusion(self.home, self.apps)
        self.assertEqual(during, ["busy"])
        self.assertEqual(self.config.read_bytes(), self.initial)
        self.assertFalse(self.apps.exists())
        self.assertEqual(self.finish(), "ready")

    def test_autodesk_update_during_scaling_rolls_back_before_publishing_shortcuts(self):
        raw = self.standard_profile()
        def while_saving(config, dpi):
            if dpi == 182:
                self.update_build()
        with patch.object(fusion, "set_dpi", side_effect=while_saving) as scale:
            result = fusion.finish(self.home, self.apps, self.fingerprint, True, dpi=182)
        self.assertEqual(result, "changed")
        self.assertEqual([call.args[1] for call in scale.call_args_list], [182, 96])
        self.assertEqual(self.config.read_bytes(), raw)
        self.assertFalse((self.apps / fusion.APP).exists())
        self.assertFalse((self.apps / fusion.IDENTITY).exists())

    def test_clicks_during_display_change_start_once_after_the_save(self):
        self.standard_profile()
        saving, release = threading.Event(), threading.Event()
        def while_saving(*_):
            saving.set()
            self.assertTrue(release.wait(5))
        def while_waiting(_):
            start.assert_not_called()
            # A second click while waiting for setup must not queue a launch.
            fusion.open_fusion(self.home, self.apps)
            release.set()
            self.assertEqual(result.result(timeout=3), "ready")
        with patch.object(fusion, "wine_session", return_value=None), \
                patch.object(fusion, "set_dpi", side_effect=while_saving), \
                patch.object(fusion.subprocess, "Popen") as start, ThreadPoolExecutor(1) as pool:
            start.return_value.wait.return_value = 0
            result = pool.submit(fusion.finish, self.home, self.apps, self.fingerprint, False, dpi=182)
            try:
                self.assertTrue(saving.wait(3))
                with patch.object(fusion.time, "sleep", side_effect=while_waiting) as pause:
                    fusion.open_fusion(self.home, self.apps)
                pause.assert_called_once()
                self.assertLess(pause.call_args.args[0], 0.05)
                start.assert_called_once()
                self.assertIn(b"custom_dpi: 182", self.config.read_bytes())
            finally:
                release.set()

    def test_stalled_setup_times_out_without_launching_or_losing_the_next_click(self):
        with patch.object(fusion, "wine_session", return_value=None), patch.object(fusion.subprocess, "Popen") as start:
            start.return_value.wait.return_value = 0
            with fusion.bottle_lock(self.root / "drive_c") as writing, patch.object(fusion.time, "sleep") as pause:
                self.assertTrue(writing)
                fusion.open_fusion(self.home, self.apps)
            self.assertEqual(sum(call.args[0] for call in pause.call_args_list), 60)
            self.assertEqual(self.update.call_args.args[0][0], "/usr/bin/notify-send")
            start.assert_not_called()
            fusion.open_fusion(self.home, self.apps)
            start.assert_called_once()

    def test_window_that_appears_during_discovery_wins_over_a_second_launch(self):
        start = self.running()
        fusion.wine_session.return_value = None
        self.ps.return_value = "0x3 0 118 steam_proton.steam_proton host Autodesk Fusion\n"
        def recovered(*_):
            self.client()
            fusion.wine_session.return_value = "123"
        with patch.object(fusion, "refresh_shortcuts", side_effect=recovered):
            fusion.open_fusion(self.home, self.apps)
        start.assert_not_called()
        self.update.assert_called_once_with(["/usr/bin/wmctrl", "-ia", "0x3"], timeout=1)

    def install_with_build_icon(self):
        icon = self.build / fusion.BUILD_ICON
        icon.parent.mkdir(parents=True)
        icon.write_bytes(b"\0\0\1\0fixture")
        self.standard_profile()
        self.assertEqual(self.finish(True), "ready")
        self.assertIn(str(icon), (self.apps / fusion.APP).read_text())

    def update_build(self):
        new = self.build.with_name("b" * 40)
        self.build.rename(new)
        contents = self.ini.read_text(encoding="utf-16").replace(self.build.name, new.name)
        self.ini.write_text(contents, encoding="utf-16")
        return new

    def test_build_update_keeps_settings_and_refreshes_only_the_icons_on_cold_launch(self):
        self.install_with_build_icon()
        self.handler.assert_called_once_with()  # Original opt-in only.
        self.handler.reset_mock()
        old = fusion.options(self.home, self.apps)
        previous = {p: p.read_bytes() for p in (self.apps / fusion.APP, self.apps / fusion.IDENTITY)}
        profile = self.config.read_bytes()
        new = self.update_build()
        review = fusion.options(self.home, self.apps)
        self.assertTrue(review["installed"])
        self.assertNotEqual(review["fingerprint"], old["fingerprint"])
        self.assertEqual(fusion.finish(self.home, self.apps, old["fingerprint"], False), "changed")
        self.assertEqual(previous, {p: p.read_bytes() for p in previous})
        with patch.object(fusion, "wine_session", return_value=None), patch.object(fusion.subprocess, "Popen") as start:
            start.return_value.wait.return_value = 0
            fusion.open_fusion(self.home, self.apps)
            start.assert_called_once()
            self.assertEqual(start.call_args.args[0][-1], str(self.launch))
            for path, data in previous.items():
                self.assertEqual(path.read_bytes(), data.replace(self.build.name.encode(), new.name.encode()))
            with patch.object(fusion, "save", side_effect=AssertionError("rewrote unchanged shortcuts")):
                fusion.open_fusion(self.home, self.apps)
        self.assertEqual(self.config.read_bytes(), profile)
        self.handler.assert_not_called()

    def preview_pair(self, layout="own-windows/share/monet/store-app"):
        self.install_with_build_icon()
        helper = self.apps.parent / "monet-desktop-preview" / layout / "fusion.py"
        helper.parent.mkdir(parents=True)
        helper.write_text("raise AssertionError('Do not execute the old helper')")
        generated = {}
        for name in (fusion.APP, fusion.IDENTITY):
            path = self.apps / name
            data = path.read_bytes()
            if name == fusion.APP:
                data += fusion.AUTO_GRAPHICS
            path.write_bytes(data.replace(fusion.HELPER.encode(), f'/usr/bin/python3 -I "{helper}"'.encode()))
            generated[path] = data
        return helper, generated

    def test_retired_preview_repaired_before_restore_without_launch_or_new_associations(self):
        helper, expected = self.preview_pair()
        original = {p: p.read_bytes() for p in expected}
        config = self.config.read_bytes()
        self.handler.reset_mock()
        self.update.reset_mock()
        with patch.object(fusion, "plan", side_effect=AssertionError("live preview")):
            fusion.repair_shortcuts(self.home, self.apps)
        self.assertEqual(original, {p: p.read_bytes() for p in expected})
        helper.unlink()
        with fusion.bottle_lock(self.root / "drive_c"):
            fusion.repair_shortcuts(self.home, self.apps)
        self.assertEqual(original, {p: p.read_bytes() for p in expected})
        fusion.repair_shortcuts(self.home, self.apps)
        self.assertEqual(expected, {p: p.read_bytes() for p in expected})
        self.assertTrue(fusion.options(self.home, self.apps)["automatic"])
        self.assertEqual(self.config.read_bytes(), config)
        self.handler.assert_not_called()
        self.update.assert_not_called()
        with patch.object(fusion, "plan", side_effect=AssertionError("unnecessary build lookup")):
            fusion.repair_shortcuts(self.home, self.apps)

    def test_retired_desktop_preview_recovers_across_a_build_change_and_respects_deletion(self):
        helper, _ = self.preview_pair("monet/store-app")
        app, handler = self.apps / fusion.APP, self.apps / fusion.IDENTITY
        previous = app.read_bytes()
        handler.unlink()
        helper.unlink()
        new = self.update_build()
        self.ini.rename(self.ini.with_suffix(".missing"))
        fusion.repair_shortcuts(self.home, self.apps)
        self.assertEqual(app.read_bytes(), previous)
        self.ini.with_suffix(".missing").rename(self.ini)
        fusion.repair_shortcuts(self.home, self.apps)
        self.assertEqual(app.read_bytes(), fusion.shortcut(self.launch, new / fusion.BUILD_ICON, automatic=True))
        self.assertFalse(handler.exists())

    def test_old_image_shortcuts_repaired_only_when_their_program_is_gone(self):
        self.install_with_build_icon()
        app, handler = self.apps / fusion.APP, self.apps / fusion.IDENTITY
        icon = self.build / fusion.BUILD_ICON
        app.write_bytes(fusion.shortcut(self.launch, icon, legacy=True))
        handler.write_bytes(fusion.shortcut(self.identity, icon, identity=True, legacy=True))
        old = app.read_bytes()
        with patch.object(fusion, "plan", side_effect=AssertionError("working launchers")):
            fusion.repair_shortcuts(self.home, self.apps)
        new = self.update_build()
        fusion.repair_shortcuts(self.home, self.apps)
        self.assertEqual(app.read_bytes(), old)
        self.assertEqual(handler.read_bytes(), fusion.shortcut(self.identity, new / fusion.BUILD_ICON, identity=True))
        self.launch.parent.rename(self.launch.parent.with_name("2" * 32))
        fusion.repair_shortcuts(self.home, self.apps)
        self.assertEqual(app.read_bytes(), fusion.shortcut(self.launch, new / fusion.BUILD_ICON))

    def test_shortcut_repair_skips_personal_edits_foreign_paths_links_and_racing_changes(self):
        helper, _ = self.preview_pair()
        helper.unlink()
        app, handler = self.apps / fusion.APP, self.apps / fusion.IDENTITY
        handler.write_bytes(handler.read_bytes().replace(b" %u", b" --custom %u"))
        original = app.read_bytes()
        with patch.object(fusion, "save", side_effect=AssertionError("changed personal file")):
            for entry in (original + b"Comment=Personal\n", original.replace(b"--open", b"--other"),
                          original.replace(os.fsencode(helper), b"/tmp/monet/store-app/fusion.py")):
                app.write_bytes(entry)
                fusion.repair_shortcuts(self.home, self.apps)
            other = self.home / "other"
            other.write_bytes(original)
            app.unlink()
            app.symlink_to(other)
            fusion.repair_shortcuts(self.home, self.apps)
            app.unlink()
            app.write_bytes(original)
            snapshot = fusion.plan(self.home)
            def edit(home):
                app.write_bytes(b"personal")
                return snapshot
            with patch.object(fusion, "plan", side_effect=edit):
                fusion.repair_shortcuts(self.home, self.apps)
        self.assertEqual(app.read_bytes(), b"personal")
        self.assertEqual(other.read_bytes(), original)

    def test_old_direct_shortcut_with_retired_launcher_and_icon_can_be_reviewed(self):
        self.install_with_build_icon()
        path = self.apps / fusion.APP
        old = fusion.shortcut(self.launch, self.build / fusion.BUILD_ICON, legacy=True)
        path.write_bytes(old)
        new = self.update_build()
        self.launch.parent.rename(self.launch.parent.with_name("2" * 32))
        review = fusion.options(self.home, self.apps)
        self.assertTrue(review["installed"])
        self.assertEqual(path.read_bytes(), old)
        self.assertEqual(fusion.finish(self.home, self.apps, review["fingerprint"], False), "ready")
        self.assertIn(fusion.COMMAND, path.read_text())
        self.assertIn(str(new / fusion.BUILD_ICON), path.read_text())

    def test_updater_gap_before_open_rechecks_the_whole_build_and_dispatches_once(self):
        self.install_with_build_icon()
        hidden = self.ini.with_suffix(".pending")
        self.ini.rename(hidden)
        def finish_update(_):
            hidden.rename(self.ini)
            self.update_build()
        with patch.object(fusion, "wine_session", return_value=None), \
                patch.object(fusion.time, "sleep", side_effect=finish_update) as pause, \
                patch.object(fusion.subprocess, "Popen") as start:
            start.return_value.wait.return_value = 0
            fusion.open_fusion(self.home, self.apps)
            pause.assert_called_once()
            start.assert_called_once()
            self.assertNotIn(self.build.name, (self.apps / fusion.APP).read_text())

    def test_ambiguous_production_directory_does_not_guess_at_a_build(self):
        other = self.build / self.ini.name
        other.write_bytes(self.ini.read_bytes())
        with patch.object(fusion, "wine_session", return_value=None), patch.object(fusion.time, "sleep") as pause, \
                patch.object(fusion.subprocess, "Popen") as start:
            with self.assertRaises(ValueError):
                fusion.open_fusion(self.home, self.apps)
            self.assertLessEqual(sum(call.args[0] for call in pause.call_args_list), 4)
            start.assert_not_called()

    def test_slow_update_recovers_without_restarting_the_launcher(self):
        target = self.build / "Fusion360.exe"
        staged = target.with_suffix(".pending")
        target.rename(staged)
        waited = []
        def advance(seconds):
            waited.append(seconds)
            if sum(waited) >= 1:
                staged.rename(target)
        with patch.object(fusion, "wine_session", return_value=None), \
                patch.object(fusion.time, "sleep", side_effect=advance), \
                patch.object(fusion.subprocess, "Popen") as start:
            start.return_value.wait.return_value = 0
            fusion.open_fusion(self.home, self.apps)
            self.assertLess(waited[0], 0.15)
            self.assertLessEqual(sum(waited), 2)
            start.assert_called_once()

    def test_switch_while_checking_executables_never_uses_retired_identity(self):
        program = fusion.program
        def checking(root, path):
            selected = program(root, path)
            if selected == self.identity:
                self.update_build()
            return selected
        with patch.object(fusion, "program", side_effect=checking), patch.object(fusion.time, "sleep"), \
                patch.object(fusion, "wine_session", return_value="321"), \
                patch.object(fusion.os, "dup2"), patch.object(fusion.os, "execv", side_effect=OSError()) as send:
            with self.assertRaises(OSError):
                fusion.return_to_fusion(self.home, "adskidmgr://fixture/return")
        send.assert_called_once()
        self.assertEqual(send.call_args.args[1][-3], str(fusion.installation(self.home)[3]))

    def test_switch_during_server_lookup_only_dispatches_to_the_new_identity(self):
        def switch(root):
            if self.build.is_dir():
                self.update_build()
            return "321"
        with patch.object(fusion, "wine_session", side_effect=switch), patch.object(fusion.time, "sleep"), \
                patch.object(fusion.os, "dup2"), patch.object(fusion.os, "execv", side_effect=OSError()) as send:
            with self.assertRaises(OSError):
                fusion.return_to_fusion(self.home, "adskidmgr://fixture/return")
        send.assert_called_once()
        self.assertEqual(send.call_args.args[1][-3], str(fusion.installation(self.home)[3]))

    def test_update_during_browser_return_only_hands_off_once_to_the_new_identity_manager(self):
        link = "adskidmgr://fixture/return"
        data = self.identity.read_bytes()
        self.identity.unlink()
        def finish_update(_):
            self.identity.write_bytes(data)
            self.update_build()
        with patch.object(fusion.time, "sleep", side_effect=finish_update) as pause, \
                patch.object(fusion, "wine_session", return_value="321"), \
                patch.object(fusion.os, "dup2"), patch.object(fusion.os, "execv", side_effect=OSError()) as send:
            with self.assertRaises(OSError):
                fusion.return_to_fusion(self.home, link)
            pause.assert_called_once()
            send.assert_called_once()
            self.assertEqual(send.call_args.args[1][-3:], [str(fusion.installation(self.home)[3]), "--", link])

    def test_personal_shortcuts_are_never_claimed_when_artwork_changes(self):
        self.install_with_build_icon()
        app, handler = self.apps / fusion.APP, self.apps / fusion.IDENTITY
        original = app.read_bytes()
        old = os.fsencode(self.build / fusion.BUILD_ICON)
        custom = handler.read_bytes() + b"Comment=Personal\n"
        handler.write_bytes(custom)
        self.update_build()
        for data in (original + b"Actions=Custom;\n", original.replace(old, b"personal-icon"),
                     original.replace(old, b"/other" + old), original.replace(b"--open", b"--different")):
            app.write_bytes(data)
            self.assertEqual(fusion.options(self.home, self.apps), {})
            with patch.object(fusion, "wine_session", return_value=None), patch.object(fusion.subprocess, "Popen") as start:
                start.return_value.wait.return_value = 0
                fusion.open_fusion(self.home, self.apps)
                start.assert_called_once()
            self.assertEqual(app.read_bytes(), data)
            self.assertEqual(handler.read_bytes(), custom)

    def test_unavailable_or_corrupt_icons_do_not_hide_settings_or_block_launch(self):
        self.install_with_build_icon()
        icon = self.root / "icons/fusion.png"
        icon.parent.mkdir()
        icon.write_bytes(b"x" * (1024 * 1024 + 1))
        self.assertEqual(fusion.plan(self.home)[5], self.build / fusion.BUILD_ICON)
        (self.build / fusion.BUILD_ICON).write_bytes(b"<html>")
        self.assertEqual(fusion.plan(self.home)[5], fusion.BOTTLES)
        icon.unlink()
        icon.symlink_to(self.config)
        self.assertTrue(fusion.options(self.home, self.apps)["installed"])
        with patch.object(fusion, "save", side_effect=PermissionError()), \
                patch.object(fusion, "wine_session", return_value=None), patch.object(fusion.subprocess, "Popen") as start:
            start.return_value.wait.return_value = 0
            fusion.open_fusion(self.home, self.apps)
            start.assert_called_once()

    def test_icon_directory_does_not_leak_a_descriptor_on_each_store_lookup(self):
        icon = self.root / "icons/fusion.png"
        icon.mkdir(parents=True)
        handle = os.open(icon, os.O_RDONLY)
        with patch.object(fusion.os, "open", return_value=handle):
            self.assertEqual(fusion.fusion_icon(self.root, self.build), fusion.BOTTLES)
        try:
            os.fstat(handle)
        except OSError:
            return
        os.close(handle)
        self.fail("Fusion left an invalid icon open")

    def test_upgrade_refreshes_only_an_existing_monet_handler(self):
        self.assertEqual(self.finish(True), "ready")
        handler = self.apps / fusion.IDENTITY
        handler.write_bytes(fusion.shortcut(self.identity, "icon", identity=True, legacy=True))
        new = self.build.with_name("b" * 40)
        self.build.rename(new)
        self.ini.write_text(self.ini.read_text(encoding="utf-16").replace(self.build.name, new.name), encoding="utf-16")
        target = new / self.identity.relative_to(self.build)
        with patch.object(fusion.subprocess, "Popen") as launch:
            launch.return_value.wait.return_value = 0
            fusion.open_fusion(self.home, self.apps)
            self.assertIn(fusion.HELPER + " --return %u", handler.read_text())
            self.assertEqual(fusion.installation(self.home)[3], target)
            self.assertNotIn(self.build.name, handler.read_text())
            handler.write_text("custom")
            fusion.open_fusion(self.home, self.apps)
            self.assertEqual(handler.read_text(), "custom")
            handler.unlink()
            fusion.open_fusion(self.home, self.apps)
            self.assertFalse(handler.exists())

    def test_bottles_scope_is_a_hint_and_never_replaces_server_validation(self):
        proc, apps = self.home / "proc", self.home / "app.slice"
        for number, prefix in (("100", self.root.parent), ("123", self.root)):
            server = proc / number
            (server / "root").mkdir(parents=True)
            (server / "comm").write_text("wineserver\n")
            (server / "root/.flatpak-info").write_text("name=com.usebottles.bottles\n")
            (server / "environ").write_bytes(b"WINEPREFIX=" + os.fsencode(prefix) + b"\0")
        scope = apps / "app-flatpak-com.usebottles.bottles-42.scope"
        scope.mkdir(parents=True)
        members = scope / "cgroup.procs"
        members.write_text("100\n123\n")
        with patch.object(os, "listdir", side_effect=AssertionError("unnecessary host scan")):
            self.assertEqual(fusion.wine_session(self.root, proc, apps=apps), "123")
        for contents in ("100\n", "125\n", ""):
            members.write_text(contents)
            self.assertEqual(fusion.wine_session(self.root, proc, apps=apps), "123")
        members.unlink()
        self.assertEqual(fusion.wine_session(self.root, proc, apps=apps), "123")
        self.assertIsNone(fusion.wine_session(self.home / "other", proc, apps=apps))

    def test_return_requires_same_bottles_profile_and_live_wine_server(self):
        proc = self.home / "proc"
        server = proc / "123"
        (server / "root").mkdir(parents=True)
        (server / "comm").write_text("wineserver\n")
        info = server / "root/.flatpak-info"
        info.write_text("name=com.example.other\n")
        environ = server / "environ"
        environ.write_bytes(b"WINEPREFIX=" + os.fsencode(self.root) + b"\0")
        self.assertIsNone(fusion.wine_session(self.root, proc))
        info.write_text("name=com.usebottles.bottles\n")
        self.assertIsNone(fusion.wine_session(self.root.parent, proc))
        (server / "comm").write_text("wineserver-test\n")
        self.assertIsNone(fusion.wine_session(self.root, proc))
        (server / "comm").write_text("wineserver\n")
        with patch.object(os, "getuid", return_value=os.getuid() + 1):
            self.assertIsNone(fusion.wine_session(self.root, proc))
        self.assertEqual(fusion.wine_session(self.root, proc), "123")
        with patch.object(fusion, "wine_session", return_value="123"):
            command = fusion.bottles_command(self.root, self.identity, returning=True)
            self.assertIn("--parent-pid=123", command)
            self.assertIn("--parent-share-pids", command)
            self.assertIn("--env=LOG_LEVEL=CRITICAL", command)
            self.assertEqual(command[-2:], ["-e", str(self.identity)])
        with patch.object(fusion, "wine_session", return_value=None):
            with self.assertRaises(ValueError):
                fusion.bottles_command(self.root, self.identity, returning=True)
            self.assertNotIn("--parent-share-pids", fusion.bottles_command(self.root, self.launch))

    def test_non_autodesk_links_are_not_forwarded(self):
        for invalid in ("https://example.test", "file:///example", "--help", "adskidmgr:\nextra"):
            with self.assertRaises(ValueError):
                fusion.return_to_fusion(self.home, invalid)

    def test_return_preserves_one_opaque_argument_and_uses_the_active_build(self):
        link = "adskidmgr://fixture/return?demo=one%20two&test=three"
        with (patch.object(fusion, "wine_session", return_value="321"),
              patch.object(fusion.os, "dup2"), patch.object(fusion.os, "execv") as execute):
            fusion.return_to_fusion(self.home, link)
        execute.assert_called_once()
        executable, argv = execute.call_args.args
        self.assertEqual(executable, "/usr/bin/flatpak")
        self.assertEqual(argv[-3:], [str(self.identity), "--", link])
        self.assertEqual(argv.count(link), 1)
        self.assertIn("--parent-pid=321", argv)
        self.assertNotIn("sh", argv)
