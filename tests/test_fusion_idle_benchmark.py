"""Verify the Fusion benchmark without accessing a running app."""
import json
from pathlib import Path
import runpy
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


bench = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/bench-fusion-idle.py"))


class IdleBenchmark(unittest.TestCase):
    def test_device_accounting_uses_one_layer_and_all_scopes(self):
        with tempfile.TemporaryDirectory() as tmp:
            scopes = []
            for name in ('first', 'second'):
                scope = Path(tmp) / name
                scope.mkdir()
                (scope / 'io.stat').write_text('259:0 rbytes=1024 wbytes=4096 rios=1 wios=2\n'
                                               '252:0 rbytes=1024 wbytes=4096 rios=1 wios=2\n')
                scopes.append(scope)
            self.assertEqual(bench['device_bytes'](scopes, '259:0'), dict(rbytes=2048, wbytes=8192))

    def test_background_requires_mapped_editors_and_stops_on_focus(self):
        connection, window = Mock(), Mock(id=51)
        active = connection.screen.return_value.root.get_property.return_value
        xlib = SimpleNamespace(X=SimpleNamespace(IsViewable=2), Xatom=Mock())
        with patch.dict(sys.modules, {'Xlib': xlib}):
            active.value = [50]
            window.get_attributes.return_value.map_state = 2
            bench['background_check'](connection, [window])
            active.value = [51]
            with self.assertRaisesRegex(RuntimeError, 'background'):
                bench['background_check'](connection, [window])
            active.value = [50]
            window.get_attributes.return_value.map_state = 0
            with self.assertRaisesRegex(RuntimeError, 'mapped'):
                bench['background_check'](connection, [window])

    def test_webview_gpu_policy_comes_from_the_fusion_host_only(self):
        policy = bench["webview_policy"]
        host = (b"msedgewebview2.exe\0--webview-exe-name=Fusion360.exe\0"
                b"--embedded-browser-webview=1\0")
        self.assertEqual(policy(host + b"--disable-gpu\0"), "disabled")
        self.assertEqual(policy(host + b"--url=--disable-gpu\0"), "default")
        self.assertIsNone(policy(host + b"--type=gpu-process\0"))
        self.assertIsNone(policy(host + b"--type=renderer\0--disable-gpu\0"))
        self.assertIsNone(policy(host.replace(b"Fusion360", b"AnotherApp")))
        self.assertIsNone(policy(host + b"--disable-"))
        self.assertIsNone(policy(host + b"x" * 65536 + b"\0"))

    def test_snapshot_distinguishes_browser_policy_from_helper_arguments(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "cgroup.procs").write_text("1\n2\n")
        (root / "cpu.stat").write_text("usage_usec 0\n")
        host = (b"msedgewebview2.exe\0--webview-exe-name=Fusion360.exe\0"
                b"--embedded-browser-webview=1\0" + b"x" * 600 + b"\0")
        for pid in ("1", "2"):
            (root / pid).mkdir()
            (root / pid / "stat").write_text(pid + " (webview) " + "0 " * 20)
        (root / "2/cmdline").write_bytes(host + b"--type=renderer\0--disable-gpu\0")
        policies = set()
        (root / "1/cmdline").write_bytes(host)
        bench["snapshot"](root, root, policies=policies)
        self.assertEqual(policies, {"default"})
        (root / "1/cmdline").write_bytes(host + b"--disable-gpu\0")
        bench["snapshot"](root, root, policies=policies)
        self.assertEqual(policies, {"disabled", "default"})

    def test_role_costs_exclude_command_lines_and_recycled_processes(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        scope = root / "scope"
        scope.mkdir()
        (scope / "cgroup.procs").write_text("1\n2\n3\n4\n5\n")

        def capture(cpu, ticks, born):
            (scope / "cpu.stat").write_text(f"usage_usec {cpu}\nuser_usec 123\n")
            for pid, program in enumerate([b"MSedgeWebView2.exe\0--type=renderer", b"AdskIdentityManager.exe",
                                           b"/usr/bin/wineserver64", b"other.exe"], 1):
                folder = root / str(pid)
                folder.mkdir(exist_ok=True)
                (folder / "cmdline").write_bytes(b"C:\\Private\\" + program + b"\0private-argument\0")
                fields = [0] * 20
                fields[11], fields[12], fields[19] = ticks * pid, ticks, born if pid == 4 else 42
                (folder / "stat").write_text(f"{pid} (a ) b) " + " ".join(map(str, fields)))
            return bench["snapshot"](scope, root)

        with patch.object(bench["time"], "monotonic", side_effect=[0, 3]):
            readings = [capture(100, 4, 101), capture(1_200_100, 10, 102)]
        result = bench["report"](readings, 100)
        self.assertEqual(result["mean"], dict(total=40, webview2=4, identity=6, wine_server=8))
        self.assertEqual(result["webview2_mean_by_role"], {"renderer": 4})
        self.assertEqual(bench["webview_role"](b"msedgewebview2.exe\0--type=gpu-process\0"),
                         "webview2.graphics")
        self.assertEqual(bench["webview_role"](b"msedgewebview2.exe\0--url=--type=renderer\0"),
                         "webview2.other")
        self.assertNotIn("private", json.dumps(result).lower())
        self.assertEqual(bench["role"](b"Fusion360.exe\0"), "editor")
        self.assertEqual(bench["role"](b"QtWebEngineProcess.exe"), "qt_web")
        self.assertEqual(bench["role"](b"something\0Fusion360.exe"), "other")

    def test_mean_accounts_for_sample_length_and_missing_processes(self):
        task = ("20", b"3", "editor")
        samples = [(1, 0, {task: 50}), (3.5, 500_000, {task: 60}), (7, 3_000_000, {})]
        result = bench["report"](samples, 100)
        self.assertEqual(result["mean"], dict(total=50, editor=1.67))
        self.assertEqual(result["peak_3s"], dict(total=71.43, editor=4))
        self.assertEqual(len(result["samples_3s"]), 2)
        with self.assertRaises(ValueError):
            bench["interval"](samples[1], (4, 0, {}), 100)

    def test_sums_distinct_scopes_without_double_counting_the_server(self):
        first = (0, 62000, {("26", b"4", "wine_server"): 2})
        second = (0, 31000, {("27", b"8", "webview2.renderer"): 3})
        read = bench["scope_snapshot"]
        with patch.dict(read.__globals__, snapshot=Mock(side_effect=[first, second, first, first])):
            _, total, tasks = read({"scope1", "scope2"}, set())
            self.assertEqual(total, 93000)
            self.assertEqual(tasks, {**first[2], **second[2]})
            with self.assertRaisesRegex(RuntimeError, "changed Bottles scopes"):
                read({"scope1", "scope2"}, set())

    def test_requires_all_owners_and_stops_on_brief_restore(self):
        connection, window = Mock(), Mock()
        window.get_property.return_value.value = [42]
        window.get_attributes.return_value.map_state = 0
        connection.intern_atom.return_value = 42
        connection.pending_events.return_value = 1
        connection.next_event.return_value.type = 19
        x = SimpleNamespace(StructureNotifyMask=1, IsUnmapped=0, MapNotify=19, DestroyNotify=17)
        api = dict(client_program=lambda *_: b"360", bottle_pids=lambda _: [],
                   application_scopes=lambda: Path("/sys/fs/cgroup/app.slice"),
                   fusion_windows=lambda _, match: [(window, match(26), False)] if match(26) else [])
        with patch.dict(sys.modules, {"Xlib": SimpleNamespace(X=x, Xatom=Mock())}), \
                patch.dict(bench["fusion"], api), patch.object(Path, "read_text") as read, \
                patch.dict(bench["fusion"]["design_windows"].__globals__, api) as discovery:
            with self.assertRaisesRegex(RuntimeError, "one running"):
                bench["measure"](30, connection)
            bench["fusion"]["bottle_pids"] = lambda _: ["26"]
            read.return_value = "0::/other.slice/bottle.scope\n"
            with self.assertRaisesRegex(RuntimeError, "scope"):
                bench["measure"](30, connection)
            read.return_value = "0::/app.slice/bottle.scope\n"
            with self.assertRaisesRegex(RuntimeError, "scope"):
                bench["measure"](30, connection)
            read.return_value = "0::/app.slice/app-flatpak-com.usebottles.bottles-123.scope\n"
            with self.assertRaisesRegex(RuntimeError, "reopened"):
                bench["measure"](30, connection)
            other = Mock()
            other.get_property.return_value.value = [42]
            other.get_attributes.return_value.map_state = 0
            bench["fusion"]["bottle_pids"] = lambda _: ["26", "27"]
            with self.assertRaisesRegex(RuntimeError, "every editor"):
                bench["measure"](30, connection)
            discovery["fusion_windows"] = lambda _, match: [(window, match(26), False), (other, match(27), False)]
            with self.assertRaisesRegex(RuntimeError, "reopened"):
                bench["measure"](30, connection)
            other.change_attributes.assert_called_once()
            other.get_attributes.return_value.map_state = 2
            with self.assertRaisesRegex(RuntimeError, "minimized"):
                bench["measure"](30, connection)
