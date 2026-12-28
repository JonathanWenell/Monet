"""Task Manager's graphics use per app: every driver's report, read and named right."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('monet_graphics_use', str(ROOT / 'linux/libexec/monet-graphics-use'))
spec = importlib.util.spec_from_loader(loader.name, loader)
use = importlib.util.module_from_spec(spec)
loader.exec_module(use)

# nvidia-smi pmon before 2023, and since: two more columns (jpg, ofa) before the name.
OLD_PMON = '''# gpu        pid  type    sm   mem   enc   dec   command
# Idx          #   C/G     %     %     %     %   name
    0       1201     G     6     1     -     -   kwin_wayland
    0       2400     G     -     -     -     -   zen
'''
NEW_PMON = '''# gpu         pid   type     sm    mem    enc    dec    jpg    ofa    command
# Idx           #    C/G      %      %      %      %      %      %    name
    0       1201     G      7      2      -      -      -      -    kwin_wayland
    0       3300     G     41     12      -      -      -      -    Cyberpunk2077.e
    1       3300     G     12      3      -      -      -      -    Cyberpunk2077.e
'''


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.proc = Path(self.temp.name) / 'proc'
        self.proc.mkdir()
        data = Path(self.temp.name) / 'data'
        (data / 'applications').mkdir(parents=True)
        (data / 'applications/app.zen_browser.zen.desktop').write_text(
            '[Desktop Entry]\nName=Zen Browser\nName[sv]=Zen-webbläsaren\nExec=zen\n[Desktop Action new]\nName=New window\n')
        (data / 'applications/steam.desktop').write_text('[Desktop Entry]\nName=Steam\n')
        environment = mock.patch.dict(os.environ, {'XDG_DATA_HOME': str(data), 'XDG_DATA_DIRS': str(data),
                                                   'LANGUAGE': '', 'LC_ALL': '', 'LC_MESSAGES': '', 'LANG': 'C'})
        environment.start()
        self.addCleanup(environment.stop)

    def process(self, pid, comm, cmdline, unit, ppid=1, fds=()):
        """A process in the fake /proc: its names, systemd unit, parent, and open DRM clients."""
        folder = self.proc / str(pid)
        (folder / 'fd').mkdir(parents=True)
        (folder / 'fdinfo').mkdir()
        (folder / 'comm').write_text(comm + '\n')
        (folder / 'cmdline').write_text('\0'.join(cmdline) + '\0')
        (folder / 'cgroup').write_text(f'0::/user.slice/user-1000.slice/user@1000.service/app.slice/{unit}\n')
        (folder / 'stat').write_text(f'{pid} ({comm}) S {ppid} {pid} {pid} 0 -1\n')
        for number, (target, info) in enumerate(fds, start=3):
            os.symlink(target, folder / 'fd' / str(number))
            (folder / 'fdinfo' / str(number)).write_text(info)
        return folder

    def client(self, client, engines, pdev='0000:03:00.0', driver='amdgpu'):
        lines = [f'pos:\t0', f'drm-driver:\t{driver}', f'drm-pdev:\t{pdev}', f'drm-client-id:\t{client}']
        lines += [f'{key}:\t{value}' for key, value in engines.items()]
        return '\n'.join(lines) + '\n'


class Drivers(Fixture):
    def card(self, address, vendor, state="active"):
        gpu = self.proc / "cards" / address
        (gpu / "power").mkdir(parents=True)
        (gpu / "vendor").write_text(vendor)
        (gpu / "device").write_text("0x0123")
        (gpu / "class").write_text("0x030000")
        (gpu / "power/runtime_status").write_text(state)
        return gpu

    def test_selected_gpu_matches_pci_address_and_does_not_query_other_drivers(self):
        intel = self.card("0000:00:02.0", "0x8086")
        amd = self.card("0000:02:00.0", "0x1002")
        nvidia = self.card("0000:03:00.0", "0x10de", "suspended")
        def client(card, ticks):
            return self.client(7, {"drm-engine-render": f"{ticks} ns"}, pdev=card.name)
        proc = self.process(100, "game", ["game"], "steam", fds=[
            ("/dev/dri/renderD128", client(intel, 0)), ("/dev/dri/renderD129", client(amd, 0))])
        def wait(_):
            (proc / "fdinfo/3").write_text(client(intel, 200000000))
            (proc / "fdinfo/4").write_text(client(amd, 950000000))

        with mock.patch.object(use, 'nvidia_report') as nvidia_query:
            data = use.device_report("gpu0", intel.parent, self.proc, wait=wait, clock=iter([10, 10, 11]).__next__)
            self.assertEqual(data, {"version": 1, "device": "gpu0", "ok": True,
                                    "apps": [{"name": "game", "part": "", "percent": 20.0}]})
            self.assertEqual(use.device_report("gpu2", intel.parent, self.proc),
                             {"version": 1, "device": "gpu2", "ok": True, "apps": []})
            self.assertFalse(use.device_report("gpu4", intel.parent, self.proc)["ok"])
            nvidia_query.assert_not_called()
        (nvidia / "power/runtime_status").write_text("active")
        with mock.patch.object(use, "drm_clients") as drm, mock.patch.object(
                use, "nvidia_report", return_value=OLD_PMON):
            data = use.device_report("gpu2", intel.parent, self.proc)
            self.assertEqual(data["apps"][0]["percent"], 6)
            drm.assert_not_called()

    def test_nvidia_driver_order_is_independent_and_unselected_cards_can_sleep(self):
        first = self.card("0000:03:00.0", "0x10de")
        second = self.card("0000:0a:00.0", "0x10de")
        def sample():
            return use.device_report("gpu1", first.parent, self.proc)
        # A Mesa-only test image has neither the driver nor its CLI. Model
        # discovery as well as both driver responses in this NVIDIA fixture.
        with mock.patch.object(use.shutil, "which", return_value="/usr/bin/nvidia-smi"), \
                mock.patch.object(use.subprocess, "run") as call:
            call.side_effect = [subprocess.CompletedProcess([], 0, stdout="1, 00000000:0A:00.0\n0, 00000000:03:00.0"),
                                subprocess.CompletedProcess([], 0, stdout=NEW_PMON)]
            self.assertEqual(sample()["apps"], [{"name": "3300", "part": "", "percent": 12.0}])
            self.assertEqual(call.call_args.args[0][-2:], ["-i", "1"])
            call.side_effect = [subprocess.CompletedProcess([], 0, stdout="0, 00000000:03:00.0")]
            self.assertFalse(sample()["ok"])
            call.reset_mock()
            (first / "power/runtime_status").write_text("suspended")
            self.assertFalse(sample()["ok"])
            (second / "power/runtime_status").write_text("suspended")
            self.assertTrue(sample()["ok"])
            call.assert_not_called()

    def test_missing_nvidia_tool_does_not_report_idle_on_an_active_card(self):
        card = self.card("0000:03:00.0", "0x10de")
        with mock.patch.object(use.shutil, "which", return_value=None), \
                mock.patch.object(use.subprocess, "run") as call:
            self.assertEqual(use.device_report("gpu0", card.parent, self.proc),
                             {"version": 1, "device": "gpu0", "ok": False, "apps": []})
            call.assert_not_called()

    def test_game_requires_render_progress_from_its_own_pid(self):
        card = self.proc / "0000:03:00.0"
        card.mkdir()
        (card / "class").write_text("0x030000")
        (card / "vendor").write_text("0x1002")
        def info(render, copy):
            return self.client(1, {"drm-engine-gfx": render, "drm-engine-copy": copy})
        folder = self.process(42, "game", [], "steam", fds=[("/dev/dri/renderD128", info(0, 0))])
        self.process(43, "other", [], "steam", fds=[("/dev/nvidia0", "")])
        report = mock.Mock()
        for render, expected in ((0, ""), (30, "AMD Radeon Graphics")):
            def wait(_):
                (folder / "fdinfo/3").write_text(info(render, 123))
            self.assertEqual(use.game_gpu(42, self.proc, self.proc, wait=wait, report=report, files=()), expected)
        report.assert_not_called()

    def test_game_does_not_wake_nvidia_or_guess_from_open_descriptors(self):
        card = self.proc / "0000:03:00.0"
        (card / "power").mkdir(parents=True)
        (card / "class").write_text("0x030200")
        (card / "vendor").write_text("0x10de")
        state = card / "power/runtime_status"
        state.write_text("suspended")
        self.process(1201, "cs2", [], "steam", fds=[("/dev/nvidia0", "")])
        report = mock.Mock(return_value=OLD_PMON)
        sample = lambda: use.game_gpu(1201, self.proc, self.proc, report=report, files=())
        self.assertIsNone(sample())
        state.write_text("resuming")
        self.assertIsNone(sample())
        self.assertIsNone(use.game_gpu(999, self.proc, self.proc, report=report, files=()))
        report.assert_not_called()
        state.write_text("active")
        self.assertEqual(sample(), "NVIDIA graphics")
        report.return_value = OLD_PMON.replace("1201", "1202")
        self.assertEqual(sample(), "")

    def test_nvidia_columns_are_found_by_name_in_old_and_new_reports(self):
        self.assertEqual(use.nvidia_use(OLD_PMON), {1201: 6.0})  # "-": no work in this sample
        # The busiest card counts for a program on two.
        self.assertEqual(use.nvidia_use(NEW_PMON), {1201: 7.0, 3300: 41.0})
        self.assertEqual(use.nvidia_use(''), {})
        self.assertEqual(use.nvidia_use('No running processes found\n'), {})

    def test_amd_and_intel_engine_counters(self):
        # amdgpu and i915: nanoseconds busy; i915 has two video engines that are busy together.
        amd = use.drm_client(self.client(7, {'drm-engine-gfx': '2000000000 ns', 'drm-engine-compute': '0 ns',
                                             'drm-memory-vram': '1024 KiB'}))
        self.assertEqual(amd, ('0000:03:00.0', '7', {'gfx': (2000000000, None, 1), 'compute': (0, None, 1)}))
        intel = use.drm_client(self.client(9, {'drm-engine-video': '500 ns', 'drm-engine-capacity-video': '2'},
                                           driver='i915'))
        self.assertEqual(intel[2], {'video': (500, None, 2)})
        # xe: cycles of work against cycles passed.
        xe = use.drm_client(self.client(3, {'drm-cycles-rcs': '100', 'drm-total-cycles-rcs': '1000'}, driver='xe'))
        self.assertEqual(xe[2], {'rcs': (100, 1000, 1)})
        self.assertIsNone(use.drm_client('pos:\t0\nflags:\t02\n'))  # not a DRM client

        before = {('a', '7'): (10, {'gfx': (1_000_000_000, None, 1), 'compute': (0, None, 1)}),
                  ('a', '9'): (20, {'video': (0, None, 2)}),
                  ('a', '3'): (30, {'rcs': (100, 1000, 1)})}
        after = {('a', '7'): (10, {'gfx': (1_250_000_000, None, 1), 'compute': (100_000_000, None, 1)}),
                 ('a', '9'): (20, {'video': (1_000_000_000, None, 2)}),
                 ('a', '3'): (30, {'rcs': (400, 2000, 1)}),
                 ('a', '5'): (40, {'gfx': (9_000_000_000, None, 1)})}  # new since the first reading: not counted
        found = use.drm_use(before, after, 1.0)
        self.assertEqual(found, {10: 25.0, 20: 50.0, 30: 30.0})

    def test_a_client_open_in_a_parent_and_its_child_counts_once(self):
        info = self.client(7, {'drm-engine-gfx': '5 ns'})
        self.process(100, 'zen', ['/app/bin/zen'], 'app-flatpak-app.zen_browser.zen-1234.scope',
                     fds=[('/dev/dri/renderD128', info), ('/home/me/notes.txt', 'pos:\t0\n')])
        self.process(101, 'zen', ['/app/bin/zen', '-contentproc'], 'app-flatpak-app.zen_browser.zen-1234.scope',
                     ppid=100, fds=[('/dev/dri/renderD128', info)])
        self.process(102, 'zen', ['/app/bin/zen', '-contentproc'], 'app-flatpak-app.zen_browser.zen-1234.scope',
                     ppid=100, fds=[('/dev/dri/card1', self.client(8, {'drm-engine-gfx': '9 ns'}))])
        found = use.drm_clients(self.proc)
        self.assertEqual(found, {('0000:03:00.0', '7'): (100, {'gfx': (5, None, 1)}),
                                 ('0000:03:00.0', '8'): (102, {'gfx': (9, None, 1)})})

    def test_two_readings_a_second_apart_and_nvidia_in_the_same_second(self):
        folder = self.process(100, 'zen', ['/app/bin/zen'], 'app-flatpak-app.zen_browser.zen-1234.scope',
                              fds=[('/dev/dri/renderD128', self.client(7, {'drm-engine-gfx': '0 ns'}))])
        times, waited = iter([10.0, 10.2, 11.0]), []

        def nvidia():
            # The DRM reading is a second old by the time the second one is taken.
            (folder / 'fdinfo/3').write_text(self.client(7, {'drm-engine-gfx': '400000000 ns'}))
            return NEW_PMON

        self.process(1201, 'kwin_wayland', ['/usr/bin/kwin_wayland', '--wayland-fd', '7'],
                     'plasma-kwin_wayland.service')
        self.process(3300, 'Cyberpunk2077.e', ['C:\\Games\\Cyberpunk 2077\\bin\\x64\\Cyberpunk2077.exe'],
                     'app-steam@autostart.service')
        result = use.measure(self.proc, nvidia=nvidia, clock=lambda: next(times), wait=waited.append)
        self.assertEqual(waited, [near(0.8)])
        self.assertEqual(result, {'version': 1, 'ok': True, 'apps': [
            {'name': 'Cyberpunk2077', 'part': '', 'percent': 41.0},
            {'name': 'Zen Browser', 'part': '', 'percent': 40.0},
            {'name': 'kwin_wayland', 'part': 'windows', 'percent': 7.0}]})
        json.dumps(result)

    def test_without_any_report_it_says_so(self):
        self.process(100, 'zen', ['/app/bin/zen'], 'app-flatpak-app.zen_browser.zen-1234.scope')
        result = use.measure(self.proc, nvidia=lambda: '', clock=lambda: 0.0, wait=self.fail)
        self.assertEqual(result, {'version': 1, 'ok': False, 'apps': []})

    def test_aggregate_sample_skips_sleeping_laptop_gpu_but_keeps_other_cards(self):
        task = self.process(100, 'zen', ['zen'], 'app', fds=[
            ('/dev/dri/renderD128', self.client(7, {'drm-engine-render': '0 ns'}))])
        def wait(_):
            (task / "fdinfo/3").write_text(self.client(7, {"drm-engine-render": "400000000 ns"}))
        with mock.patch.object(use, "desktop_policy", return_value={"sleepingDevices": ["gpu1"]}) as policy, \
                mock.patch.object(use, "nvidia_awake", return_value=False) as awake, \
                mock.patch.object(use, "nvidia_report", return_value=OLD_PMON) as reader:
            result = use.measure(self.proc, clock=iter([10, 10, 11]).__next__, wait=wait)
            self.assertEqual(result["apps"][0]["percent"], 40.0)
            reader.assert_not_called()
            awake.return_value = True
            use.measure(self.proc, gap=0)
            reader.assert_called_once_with()
            policy.return_value = {"sleepingDevices": []}
            awake.reset_mock()
            use.measure(self.proc, gap=0)
            self.assertEqual(reader.call_count, 2)
            awake.assert_not_called()

    def test_second_sample_revisits_only_clients_with_a_baseline(self):
        self.process(100, 'game', ['game'], 'steam', fds=[
            ('/dev/dri/renderD128', self.client(7, {'drm-engine-gfx': '0 ns'})), ('/tmp/a', '')])
        self.process(101, 'editor', ['editor'], 'app', fds=[('/tmp/b', ''), ('/tmp/c', '')])
        with mock.patch.object(use.os, "readlink", wraps=os.readlink) as link:
            use.measure(self.proc, nvidia=lambda: '', wait=lambda _: link.reset_mock())
        self.assertEqual([call.args[0] for call in link.call_args_list], ['3'])

    def test_shared_client_switching_owners_needs_a_fresh_baseline(self):
        before = {('gpu', '1'): (201, {'gfx': (0, None, 1)})}
        after = {('gpu', '1'): (202, {'gfx': (400000000, None, 1)})}
        self.assertEqual(use.drm_use(before, after, 1), {})


class Watching(Fixture):
    def test_only_graphics_handles_are_remembered_and_are_checked_again(self):
        client = self.client(7, {"drm-engine-gfx": "9 ns"})
        task = self.process(100, 'game', ['game'], 'steam',
                            fds=[('/dev/dri/renderD128', client), ('/tmp/document', ''), ('/dev/nvidia0', '')])
        cache, users = {}, set()
        clients = use.drm_clients(self.proc, users, cache=cache)
        self.assertEqual(len(clients), 1)
        self.assertEqual(users, {100})
        self.assertNotIn('document', repr(cache))
        (task / "fdinfo/3").write_text(self.client(7, {"drm-engine-gfx": "100000009 ns"}))
        with mock.patch.object(use.os, "readlink", wraps=os.readlink) as link:
            later = use.drm_clients(self.proc, cache=cache)
        self.assertEqual({call.args[0] for call in link.call_args_list}, {"3", "5"})
        self.assertEqual(use.drm_use(clients, later, 1.0), {100: 10.0})
        # A graphics fd can move while the descriptor count stays the same.
        (task / "fd/3").unlink()
        (task / "fd/3").symlink_to("/tmp/other")
        (task / "fd/5").unlink()
        (task / "fd/5").symlink_to("/dev/dri/renderD129")
        (task / "fdinfo/5").write_text(self.client(12, {"drm-engine-gfx": "7 ns"}))
        users.clear()
        next_clients = use.drm_clients(self.proc, users, cache=cache)
        self.assertFalse(users)
        self.assertEqual(list(next_clients), [('0000:03:00.0', '12')])
        (task / "fd").rename(task / "gone")
        self.assertFalse(use.drm_clients(self.proc, cache=cache))
        self.assertFalse(cache)

    def test_unchanged_count_cannot_permanently_hide_a_new_graphics_client(self):
        task = self.process(102, "browser", ["browser"], "app", fds=[('/tmp/old', '')])
        readings = []
        seen = []
        def wait(_):
            number = len(readings) + 1
            if number == 1:
                (task / "fd/3").unlink()
                (task / "fd/3").symlink_to("/dev/dri/renderD128")
            ticks = number * 200000000
            (task / "fdinfo/3").write_text(self.client(8, {"drm-engine-gfx": f"{ticks} ns"}))
        def write(line):
            readings.append(json.loads(line))
            if readings[-1]["ok"]:
                seen.append(len(readings))
        with mock.patch.object(use, "desktop_policy", return_value={"sleepingDevices": ["gpu1"]}):
            use.watch(write, self.proc, clock=iter([0., 2., 4., 6., 8.]).__next__, wait=wait, rounds=4)
        self.assertLessEqual(seen[0], 3)
        self.assertEqual(readings[-1]["pids"], {"102": 10.0})

    def test_new_process_and_replaced_process_are_scanned_immediately(self):
        cache = {}
        self.assertFalse(use.drm_clients(self.proc, cache=cache))
        task = self.process(105, "editor", ["editor"], "app", fds=[('/tmp/old', '')])
        self.assertFalse(use.drm_clients(self.proc, cache=cache))
        task.rename(self.proc / 'gone')
        self.process(105, "game", ["game"], "steam", fds=[('/dev/nvidia0', '')])
        users = set()
        use.drm_clients(self.proc, users, cache=cache)
        self.assertEqual(users, {105})

    def test_large_changing_tables_check_new_and_known_handles_and_rotate_replacements(self):
        task = self.process(102, "server", ["server"], "app")
        folder = task / "fd"
        for n in range(600):
            (folder / str(n)).symlink_to("/private/document")
        cache = {}
        stat = os.fstat

        def scan(group):
            users = set()
            # Use procfs counts even on filesystems reporting a fixed directory size.
            with mock.patch.object(use.os, "readlink", wraps=os.readlink) as link, \
                    mock.patch.object(use.os, "fstat", side_effect=lambda fd: SimpleNamespace(
                        st_ino=stat(fd).st_ino, st_size=len(os.listdir(fd)))):
                use.drm_clients(self.proc, users, cache=cache, refresh=group)
            return users, {call.args[0] for call in link.call_args_list}

        users, checked = scan(0)
        self.assertFalse(users)
        self.assertEqual(len(checked), 600)
        self.assertNotIn("document", repr(cache))
        (folder / "601").symlink_to("/dev/nvidia0")
        (folder / "3").unlink()
        (folder / "3").symlink_to("/dev/nvidia1")
        users, checked = scan(1)
        self.assertEqual(users, {102})
        self.assertLess(len(checked), 210)
        self.assertNotIn("3", checked)
        (folder / "601").unlink()
        (folder / "601").symlink_to("/private/document")
        users, checked = scan(2)
        self.assertIn("601", checked)
        self.assertFalse(users)
        (folder / "602").symlink_to("/private/document")
        self.assertEqual(scan(0)[0], {102})
        # A stable table must also revisit every slot, even when its
        # process always falls in a different refresh group.
        (folder / "5").unlink()
        (folder / "5").symlink_to("/dev/nvidia0")
        self.assertNotIn("5", scan(1)[1])
        self.assertIn("5", scan(2)[1])
        self.assertIn("5", scan(0)[1])

    def test_nvidia_stream_keeps_each_programs_newest_share(self):
        now = [100.0]
        with mock.patch.object(use.shutil, 'which', return_value=None):
            stream = use.NvidiaStream(clock=lambda: now[0])
        self.assertIsNone(stream.process)  # no NVIDIA driver: nothing started
        stream.read(iter(OLD_PMON.splitlines(True)))
        self.assertEqual(stream.use(), {1201: 6.0})
        now[0] = 102.0
        stream.read(iter(NEW_PMON.splitlines(True)))  # the newer format, from a later driver
        self.assertEqual(stream.use(), {1201: 7.0, 3300: 41.0})
        now[0] = 106.0  # nothing since: those programs have stopped or closed
        self.assertEqual(stream.use(), {})
        self.assertFalse(stream.latest)
        stream.stop()

    def test_idle_reading_replaces_busy_immediately_on_that_card_only(self):
        with mock.patch.object(use.shutil, 'which', return_value=None):
            stream = use.NvidiaStream()
        stream.read(NEW_PMON.splitlines())
        stream.read(['# gpu pid sm', '0 3300 -', '0 1201 0'])
        self.assertEqual(stream.use(), {3300: 12.0})
        self.assertEqual(set(stream.latest), {('1', 3300)})

    def test_driver_dies_even_when_task_manager_kills_the_reader(self):
        # A driver sitting idle need never notice its broken output pipe.
        driver = Path(self.temp.name) / "nvidia-smi"
        driver.write_text(f"""#!{sys.executable}
import os, sys, time
assert sys.argv[1:] == ['pmon', '-s', 'u', '-d', '2']
print('# gpu pid sm', flush=True)
print('0', os.getpid(), 41, flush=True)
time.sleep(15)
""")
        driver.chmod(0o755)
        code = """
import runpy, sys, time
stream = runpy.run_path(sys.argv[1])['NvidiaStream']()
while not stream.use():
    time.sleep(.01)
print(next(iter(stream.use())), flush=True)
time.sleep(15)
"""
        with subprocess.Popen([sys.executable, "-c", code, use.__file__], stdout=subprocess.PIPE,
                              env=dict(os.environ, PATH=self.temp.name)) as reader:
            try:
                self.assertTrue(select.select([reader.stdout], [], [], 5)[0])
                pid = int(reader.stdout.readline())
                fd = os.pidfd_open(pid)
                try:
                    reader.kill()  # The plugin uses QProcess.kill(), bypassing finally.
                    reader.wait(timeout=2)
                    if not select.select([fd], [], [], 2)[0]:
                        signal.pidfd_send_signal(fd, signal.SIGKILL)
                        self.fail("nvidia-smi outlived the graphics column")
                finally:
                    os.close(fd)
            finally:
                reader.kill()

    def test_idle_driver_is_healthy_but_silence_or_exit_is_detected(self):
        now = [0]
        with mock.patch.object(use.shutil, 'which', return_value=None):
            stream = use.NvidiaStream(clock=lambda: now[0])
        self.assertFalse(stream.failed())  # No driver is not a reason to keep probing.
        stream.process = mock.Mock()
        stream.process.poll.return_value = None
        now[0] = 6
        stream.read(['# gpu pid sm', '0 - -'])
        now[0] = 10
        self.assertFalse(stream.failed())
        now[0] = 16
        self.assertTrue(stream.failed())
        stream.read(NEW_PMON.splitlines())
        stream.process.poll.return_value = 1
        self.assertTrue(stream.failed())

    def test_failed_reader_retries_once_and_drops_old_shares(self):
        original, retry = mock.Mock(), mock.Mock()
        original.failed.side_effect = [False, False, True]
        original.use.return_value = {101: 40}
        retry.failed.return_value = True
        retry.use.return_value = {}
        results = []
        with mock.patch.object(use, 'NvidiaStream', return_value=retry) as start:
            use.watch(lambda line: results.append(json.loads(line)), self.proc, original,
                      wait=lambda _: None, rounds=6)
            start.assert_called_once_with()
        original.stop.assert_called_once()
        retry.stop.assert_called_once()
        self.assertEqual([r['pids'] for r in results], [{'101': 40}, {}, {}, {}, {}, {}])
        self.assertFalse(results[-1]['ok'])

    def test_open_laptop_handle_does_not_start_reader_on_sleeping_gpu(self):
        self.process(102, "game", ["game"], "steam", fds=[("/dev/nvidia0", "")])
        gpu = self.proc / "cards/0000:03:00.0"
        (gpu / "power").mkdir(parents=True)
        (gpu / "class").write_text("0x030200")
        (gpu / "vendor").write_text("0x10de")
        (gpu / "power/runtime_status").write_text("suspended")
        awake = use.nvidia_awake
        with mock.patch.object(use, 'desktop_policy', return_value={'sleepingDevices':['gpu1']}), \
                mock.patch.object(use, 'nvidia_awake', lambda: awake(gpu.parent)), \
                mock.patch.object(use, 'NvidiaStream') as monitor:
            results = []
            monitor.return_value.failed.return_value = False
            monitor.return_value.use.return_value = {102: 70, 999: 40}
            def wait(_):
                monitor.assert_not_called()
                (gpu / "power/runtime_status").write_text("active")
            use.watch(results.append, self.proc, wait=wait, rounds=1)
            monitor.assert_called_once_with()
            monitor.return_value.stop.assert_called_once()
            self.assertEqual(json.loads(results[0])["pids"], {"102": 70})

    def test_laptop_watch_never_wakes_nvidia_for_itself_or_control_handles(self):
        self.process(101, 'nvidia-smi', ['nvidia-smi'], 'monitor', fds=[('/dev/nvidia0', '')])
        game = self.process(102, 'cs2', ['cs2'], 'steam', fds=[('/dev/nvidiactl', '')])
        node = game / 'fd/4'
        events = []
        class Stream:
            process = True
            def __init__(self): events.append('start')
            def failed(self): return False
            def use(self): return {102: 90}
            def stop(self): events.append('stop')
        def wait(_):
            if node.exists() or node.is_symlink(): node.unlink()
            else: node.symlink_to('/dev/nvidia0')
        # procfs reports the open descriptor count. A fixture on ext4 can
        # stay at 4096 bytes as handles appear and disappear between scans.
        fstat = os.fstat
        def proc_fd_stat(fd):
            return SimpleNamespace(st_ino=fstat(fd).st_ino, st_size=len(os.listdir(fd)))
        with mock.patch.object(use, 'desktop_policy', return_value={'sleepingDevices':['gpu1']}), \
                mock.patch.object(use.os, 'fstat', side_effect=proc_fd_stat), \
                mock.patch.object(use, 'nvidia_awake', return_value=True), \
                mock.patch.object(use, 'NvidiaStream', Stream):
            result = []
            use.watch(lambda line: result.append(json.loads(line)['pids']), self.proc,
                      wait=wait, rounds=2)
        self.assertEqual(events, ['start', 'stop'])
        self.assertEqual(result, [{'102': 90}, {}])

    def test_watch_prints_each_process_share_every_round_until_reading_stops(self):
        folder = self.process(100, 'zen', ['/app/bin/zen'], 'app-flatpak-app.zen_browser.zen-1234.scope',
                              fds=[('/dev/dri/renderD128', self.client(7, {'drm-engine-gfx': '0 ns'}))])
        times = iter([0.0, 2.0, 4.0])
        busy = iter(['500000000 ns', '1500000000 ns'])

        class Stream:
            process, stopped = True, False
            def failed(self): return False
            def use(self):
                return {3300: 41.0, 4400: 0.01}  # too small to show
            def stop(self):
                Stream.stopped = True

        def wait(seconds):
            (folder / 'fdinfo/3').write_text(self.client(7, {'drm-engine-gfx': next(busy)}))

        lines = []
        use.watch(lines.append, self.proc, Stream(), clock=lambda: next(times), wait=wait, rounds=2)
        self.assertEqual([json.loads(line) for line in lines], [
            {'version': 1, 'ok': True, 'pids': {'100': 25.0, '3300': 41.0}},
            {'version': 1, 'ok': True, 'pids': {'100': 50.0, '3300': 41.0}}])
        self.assertTrue(Stream.stopped)

        def gone(line):
            raise BrokenPipeError()
        Stream.stopped = False
        times, busy = iter([0.0, 2.0]), iter(['0 ns'])
        use.watch(gone, self.proc, Stream(), clock=lambda: next(times), wait=wait)  # returns, never raises
        self.assertTrue(Stream.stopped)


def near(value):
    """Equal to a float within a millionth."""
    class Near(float):
        def __eq__(self, other):
            return abs(other - value) < 1e-6
        __hash__ = float.__hash__
    return Near(value)


class Names(Fixture):
    def test_apps_by_their_menu_name_in_the_session_language(self):
        self.process(100, 'zen', ['/app/bin/zen'], 'app-flatpak-app.zen_browser.zen-1234.scope')
        self.assertEqual(use.owner(100, self.proc), ('app.zen_browser.zen.desktop', 'Zen Browser', ''))
        with mock.patch.dict(os.environ, {'LANG': 'sv_SE.UTF-8'}):
            self.assertEqual(use.owner(100, self.proc)[1], 'Zen-webbläsaren')

    def test_monets_desktop_parts_and_steam_games_and_helpers(self):
        self.process(1201, 'kwin_wayland', ['/usr/bin/kwin_wayland'], 'plasma-kwin_wayland.service')
        self.process(1300, 'plasmashell', ['/usr/bin/plasmashell'], 'plasma-plasmashell.service')
        self.process(1400, 'Xwayland', ['/usr/bin/Xwayland', ':0'], 'plasma-kwin_wayland.service', ppid=1201)
        self.assertEqual(use.owner(1201, self.proc), ('part:windows', 'kwin_wayland', 'windows'))
        self.assertEqual(use.owner(1300, self.proc)[2], 'desktop')
        self.assertEqual(use.owner(1400, self.proc)[2], 'xwayland')
        # Steam itself is Steam; a game it started is named for itself, a Windows one without .exe.
        self.process(500, 'steam', ['/home/me/.local/share/Steam/ubuntu12_32/steam'], 'app-steam@autostart.service')
        self.process(600, 'GameThread', ['/home/me/Games/Hollow Knight/hollow_knight.x86_64'],
                     'app-steam@autostart.service', ppid=500)
        self.process(700, 'Cyberpunk2077.e', ['Z:\\home\\me\\Cyberpunk2077.EXE', '--launcher-skip'],
                     'app-steam@autostart.service', ppid=500)
        self.assertEqual(use.owner(500, self.proc)[1], 'Steam')
        self.assertEqual(use.owner(600, self.proc)[1], 'hollow_knight.x86_64')
        self.assertEqual(use.owner(700, self.proc)[1], 'Cyberpunk2077')
        # A web view's renderer counts as the app that opened it, here a service of its own.
        self.process(800, 'TrueBorders', ['/home/me/True Borders/TrueBorders'], 'true-borders.service')
        self.process(801, 'QtWebEngineProc', ['/usr/lib64/qt6/libexec/QtWebEngineProcess', '--type=zygote'],
                     'true-borders.service', ppid=800)
        self.process(802, 'QtWebEngineProc', ['/usr/lib64/qt6/libexec/QtWebEngineProcess', '--type=gpu-process'],
                     'true-borders.service', ppid=801)
        self.assertEqual(use.owner(802, self.proc), ('program:TrueBorders', 'TrueBorders', ''))
        # Gone already: still a name, never an error.
        self.assertEqual(use.owner(9999, self.proc), ('program:9999', '9999', ''))

    def test_the_helper_prints_its_json_contract(self):
        done = subprocess.run([sys.executable, str(ROOT / 'linux/libexec/monet-graphics-use')], capture_output=True,
                              text=True, timeout=30, env=dict(os.environ, PATH='/nonexistent'))
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual(result['version'], 1)
        self.assertIsInstance(result['ok'], bool)
        self.assertIsInstance(result['apps'], list)


@unittest.skipUnless(os.environ.get('MONET_GRAPHICS_FIXTURE'), 'compiled Graphics column (the desktop test image)')
class NativeColumn(unittest.TestCase):
    def test_kdes_own_process_model_shows_each_processs_share(self):
        fixture = Path(os.environ['MONET_GRAPHICS_FIXTURE'])
        done = subprocess.run(['sh', str(fixture.with_name('run.sh')), str(fixture)], capture_output=True, text=True,
                              timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class GraphicsColumn(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('graphics_bundle', ROOT / 'image/graphics/bundle.py')
        self.bundle = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.bundle)

    def test_the_process_library_is_found_by_whichever_major_version_is_here(self):
        with tempfile.TemporaryDirectory() as folder:
            lib = Path(folder)
            for name in ('libprocesscore.so.10', 'libprocesscore.so.10.6.8', 'libprocesscore.so'):
                (lib / name).write_text('')
            self.assertEqual(self.bundle.libraries(lib), ('libQt6Core.so.6', 'libKF6CoreAddons.so.6', 'libKF6I18n.so.6',
                                                          'libprocesscore.so.10'))
            (lib / 'libprocesscore.so.11').write_text('')
            with self.assertRaises(ValueError):
                self.bundle.libraries(lib)  # two at once: which one the plugin was built for is unclear
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(ValueError):
            self.bundle.libraries(Path(folder))

    def test_pages_show_it_beside_cpu_and_memory_and_it_is_built_and_tested(self):
        pages = ROOT / 'linux/share/plasma-systemmonitor'
        for page, face, first in (('monet-applications.page', '94920553440704', 'appName'),
                                  ('monet-processes.page', '94051759765872', 'name')):
            text = (pages / page).read_text()
            # KDE's face controller uses its plugin ID as the configuration group.
            plugin = 'org.monet.' + page.removeprefix('monet-').removesuffix('.page')
            group = text.split(f'[Face-{face}][{plugin}][General]\n', 1)[1].split('\n[', 1)[0]
            settings = dict(line.split('=', 1) for line in group.splitlines() if '=' in line)
            columns = settings['sortedColumns'].split(',')
            self.assertEqual(columns[:4], [first, 'usage', 'memory', 'monetGraphics'], page)
            widths = [float(w) for w in settings['columnWidths'].split(',')]
            self.assertEqual(len(widths), len(columns), page)
            self.assertAlmostEqual(sum(widths), 1.0, places=6)
            self.assertEqual(set(json.loads(settings['columnDisplay'])), set(columns), page)
        source = (ROOT / 'image/graphics/monetgraphics.cpp').read_text()
        self.assertIn('QStringLiteral("monetGraphics"), i18nd("monet", "Graphics")', source)
        self.assertIn('m_watch->setArguments({QStringLiteral("--watch")});', source)
        self.assertIn('"/usr/libexec/monet-graphics-use"', (ROOT / 'image/graphics/CMakeLists.txt').read_text())
        image = (ROOT / 'image/Containerfile').read_text()
        self.assertIn('FROM native-base AS graphics\nCOPY image/graphics /src/graphics', image)
        self.assertIn('python3 /tmp/monet-graphics/bundle.py install /tmp/monet-graphics', image)
        tests = (ROOT / 'tests/Containerfile').read_text()
        self.assertIn('RUN MONET_GRAPHICS_TESTING=1 sh /src/graphics/build.sh /out', tests)
        self.assertIn('ENV MONET_GRAPHICS_FIXTURE=/opt/monet-test-graphics/graphics-column-test', tests)
        self.assertIn('image/graphics', (ROOT / 'tools/make-translations.py').read_text())


class TaskManager(unittest.TestCase):
    def test_the_graphics_page_lists_apps_only_while_in_view(self):
        ui = ROOT / 'linux/share/ksysguard/sensorfaces/org.monet.performance/contents/ui'
        page = (ui / 'Performance.qml').read_text()
        self.assertIn('GraphicsApps {', page)
        self.assertIn('visible: dashboard.section === 2', page)
        self.assertIn('sampling: visible && dashboard.monitoringActive && !dashboard.paused', page)
        apps = (ui / 'GraphicsApps.qml').read_text()
        self.assertIn('property string helper: "@LIBEXECDIR@/monet-graphics-use"', apps)
        self.assertIn('Timer { interval: 2000; repeat: true; running: use.sampling; onTriggered: use.refresh() }', apps)
        self.assertIn('if (busy || !sampling) return', apps)
        for part in ('"windows"', '"desktop"', '"xwayland"'):
            self.assertIn('app.part === ' + part, apps)
        install = (ROOT / 'linux/install.sh').read_text()
        uninstall = (ROOT / 'linux/uninstall.sh').read_text()
        self.assertRegex(install, r'for tool in [^\n]* monet-graphics-use [^\n]*; do\n    put 755 "\$SRC/libexec/\$tool"')
        self.assertRegex(uninstall, r'for tool in [^\n]* monet-graphics-use ')
        self.assertTrue(os.access(ROOT / 'linux/libexec/monet-graphics-use', os.X_OK))
        self.assertIn("'monet-graphics-use'", (ROOT / 'tools/install-desktop-preview.py').read_text())
        self.assertTrue(re.search(r'fill "\$DATADIR"/ksysguard/sensorfaces/org\.monet\.\*/contents/ui/\*\.qml', install))


PCI_IDS = """# The PCI ID list's own form: vendors, their devices indented, subsystems twice.
1002  Advanced Micro Devices, Inc. [AMD/ATI]
\t13c0  Granite Ridge [Radeon Graphics]
\t164e  Raphael
\t15bf  Phoenix1 [Radeon 780M]
\t744c  Navi 31 [Radeon RX 7900 XT/7900 XTX/7900M]
\t\t1002 0e3b  Radeon RX 7900 GRE
10de  NVIDIA Corporation
\t2c02  GB203 [GeForce RTX 5080]
\t1e87  TU104M [GeForce RTX 2080 Mobile]
8086  Intel Corporation
\t3e9b  CoffeeLake-H GT2 [UHD Graphics 630]
\t56a0  DG2 [Arc A770]
C 03  Display controller
"""


class Devices(unittest.TestCase):
    """Task Manager's device list names each graphics device as KDE counts them, so the graphics
    built into the processor isn't just "GPU 2"."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.ids = self.root / 'pci.ids'
        self.ids.write_text(PCI_IDS)
        (self.root / 'bus').mkdir()

    def device(self, path, vendor, device, kind='0x030000'):
        folder = self.root / 'devices' / path
        folder.mkdir(parents=True)
        for name, value in (('vendor', vendor), ('device', device), ('class', kind)):
            (folder / name).write_text(value + '\n')
        (self.root / 'bus' / folder.name).symlink_to(folder)

    def named(self):
        return use.devices(self.root / 'bus', (self.ids,))

    def test_a_desktop_with_an_nvidia_card_and_the_processors_own_graphics(self):
        # KDE's order is the devices' place in /sys/devices: the card on 00:01.1 before 00:08.1.
        self.device('pci0000:00/0000:00:08.1/0000:7c:00.0', '0x1002', '0x164e')
        self.device('pci0000:00/0000:00:01.1/0000:01:00.0', '0x10de', '0x2c02')
        self.device('pci0000:00/0000:00:14.3', '0x8086', '0x51f0', '0x028000')  # Wi-Fi: not graphics
        self.assertEqual(self.named(), [
            {'id': 'gpu0', 'maker': 'NVIDIA', 'name': 'NVIDIA GeForce RTX 5080', 'builtIn': False},
            {'id': 'gpu1', 'maker': 'AMD', 'name': 'AMD Radeon Graphics', 'builtIn': True}])

    def test_a_laptop_with_intel_graphics_and_an_nvidia_chip(self):
        self.device('pci0000:00/0000:00:02.0', '0x8086', '0x3e9b')
        self.device('pci0000:00/0000:00:01.0/0000:01:00.0', '0x10de', '0x1e87', '0x030200')
        self.assertEqual(self.named(), [
            {'id': 'gpu0', 'maker': 'NVIDIA', 'name': 'NVIDIA GeForce RTX 2080 Mobile', 'builtIn': False},
            {'id': 'gpu1', 'maker': 'Intel', 'name': 'Intel UHD Graphics 630', 'builtIn': True}])

    def test_cards_and_built_in_graphics_are_told_apart(self):
        self.device('pci0000:00/0000:00:01.1/0000:01:00.0/0000:02:00.0/0000:03:00.0', '0x1002', '0x744c')
        self.device('pci0000:00/0000:00:01.2/0000:04:00.0', '0x8086', '0x56a0')
        self.device('pci0000:00/0000:00:08.1/0000:c5:00.0', '0x1002', '0x15bf')
        self.device('pci0000:00/0000:00:08.1/0000:c6:00.0', '0x1002', '0x13c0')
        self.device('pci0000:00/0000:00:09.0/0000:07:00.0', '0x1a03', '0x2000')  # a server's own: KDE skips it
        self.assertEqual([(d['name'], d['builtIn']) for d in self.named()], [
            ('AMD Radeon RX 7900 XT/7900 XTX/7900M', False), ('Intel Arc A770', False),
            ('AMD Radeon 780M', True), ('AMD Radeon Graphics', True)])

    def test_a_device_the_list_does_not_know_is_named_for_its_maker(self):
        self.device('pci0000:00/0000:00:08.1/0000:7c:00.0', '0x1002', '0x9999')
        self.ids.unlink()
        self.assertEqual(self.named(), [{'id': 'gpu0', 'maker': 'AMD', 'name': 'AMD Radeon Graphics', 'builtIn': True}])

    def test_the_helper_prints_them(self):
        shown = subprocess.run([sys.executable, str(ROOT / 'linux/libexec/monet-graphics-use'), '--devices'],
                               capture_output=True, text=True, timeout=30)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        result = json.loads(shown.stdout)
        self.assertEqual(result['version'], 1)
        self.assertIsInstance(result['devices'], list)


class DeviceList(unittest.TestCase):
    """The device list leaves out KDE's sum of all devices and names each from the helper."""

    page = (ROOT / 'linux/share/ksysguard/sensorfaces/org.monet.performance/contents/ui/Performance.qml').read_text()

    def test_the_sum_of_all_devices_is_not_a_device(self):
        self.assertIn(r'/^gpu\/(?!all\/)[^/]+\/usage$/', self.page)
        self.assertIn('namer.connectSource("\'" + helper.replace(', self.page)
        self.assertIn("' --devices\")", self.page)
        self.assertIn('displayText: dashboard.graphicsLabel(currentIndex, gpuName.value)', self.page)
        self.assertIn('text: dashboard.graphicsLabel(index, deviceName.value)', self.page)

    def test_each_device_is_labelled_as_people_know_it(self):
        try:
            from PySide6.QtCore import QCoreApplication
            from PySide6.QtQml import QJSEngine
        except ImportError:
            self.skipTest('requires PySide6')
        self.app = QCoreApplication.instance() or QCoreApplication([])
        body = re.search(r'    function graphicsMaker\(name\).*?    function graphicsLabel\(index, kdeName\) \{\n.*?\n    \}\n', self.page, re.S)[0]
        engine = QJSEngine()
        engine.evaluate('function i18nd(domain, text, value) { return text.replace("%1", value) }')
        def label(graphics, named, index, kde):
            script = ('(function() { const graphics = %s; const graphicsNamed = %s;\n%s\nreturn graphicsLabel(%d, %s) })()'
                      % (json.dumps(graphics), json.dumps(named), body, index, json.dumps(kde)))
            value = engine.evaluate(script)
            self.assertFalse(value.isError(), value.toString())
            return value.toString()
        desktop = ['gpu/gpu0/usage', 'gpu/gpu1/usage']
        named = [{'id': 'gpu0', 'maker': 'NVIDIA', 'name': 'NVIDIA GeForce RTX 5080', 'builtIn': False},
                 {'id': 'gpu1', 'maker': 'AMD', 'name': 'AMD Radeon Graphics', 'builtIn': True}]
        self.assertEqual(label(desktop, named, 0, 'NVIDIA GeForce RTX 5080'), 'NVIDIA GeForce RTX 5080')
        self.assertEqual(label(desktop, named, 1, 'GPU 2'), 'AMD Radeon Graphics (built into the processor)')
        self.assertEqual(label(desktop, named, 1, 'Raphael'), 'AMD Radeon Graphics (built into the processor)')
        # Until the helper answers, or where it counted another way, KDE's own names stand.
        self.assertEqual(label(desktop, [], 1, 'GPU 2'), 'GPU 2')
        self.assertEqual(label(desktop, named[:1], 1, 'GPU 2'), 'GPU 2')
        swapped = [dict(named[1], id='gpu0'), dict(named[0], id='gpu1')]
        self.assertEqual(label(desktop, swapped, 0, 'NVIDIA GeForce RTX 5080'), 'NVIDIA GeForce RTX 5080')
        self.assertEqual(label(desktop, [], 0, ''), 'Graphics device 1')
        engine.evaluate(body)
        for inventory, name, expected in ((named, "GPU 1", "gpu0"),
                                          (swapped, "NVIDIA GeForce RTX 5080", "gpu1"),
                                          (named[:1], "GPU 1", ""),
                                          (named[:1], "NVIDIA", "gpu0"),
                                          ([named[1], named[1]], "NVIDIA", "")):
            engine.evaluate("var graphics = " + json.dumps(desktop) + ", graphicsNamed = " + json.dumps(inventory))
            result = engine.evaluate('appDevice("gpu/gpu0", ' + json.dumps(name) + ')')
            self.assertFalse(result.isError(), result.toString())
            self.assertEqual(result.toString(), expected)


if __name__ == '__main__':
    unittest.main()


class PassiveDesktop(unittest.TestCase):
    def test_only_the_monitors_startup_inventory_can_skip_a_sleeping_card(self):
        query = ["--query-gpu=pci.bus_id,index,memory.total", "--format=csv,noheader,nounits"]
        monitor = "plasma-systemmonitor"
        with mock.patch.object(use, "desktop_policy", return_value={"sleepingDevices": ["gpu1"]}) as policy, \
                mock.patch.object(use, "nvidia_awake", return_value=False) as awake:
            self.assertFalse(use.skip_monitor_inventory(query, "other"))
            self.assertFalse(use.skip_monitor_inventory(query, ""))
            self.assertFalse(use.skip_monitor_inventory(["pmon", "-s", "u"], monitor))
            self.assertFalse(use.skip_monitor_inventory(query + ["-i", "0"], monitor))
            policy.assert_not_called()
            self.assertTrue(use.skip_monitor_inventory(query, monitor))
            awake.return_value = True
            self.assertFalse(use.skip_monitor_inventory(query, monitor))
            policy.return_value = {"sleepingDevices": []}
            awake.reset_mock()
            self.assertFalse(use.skip_monitor_inventory(query, monitor))
            awake.assert_not_called()

    def test_inventory_never_queries_driver_and_only_gates_laptop_nvidia(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); supplies = root/'power'; supplies.mkdir()
            inventory = [dict(id='gpu0', maker='Intel'), dict(id='gpu1', maker='NVIDIA')]
            with mock.patch.object(use, 'devices', return_value=inventory), mock.patch.object(use.subprocess, 'run', side_effect=AssertionError('GPU query')):
                self.assertEqual(use.desktop_policy(root/'pci', supplies)['sleepingDevices'], [])
                bat = supplies/'BAT0'; bat.mkdir(); (bat/'type').write_text('Battery')
                self.assertEqual(use.desktop_policy(root/'pci', supplies)['sleepingDevices'], ['gpu1'])
                self.assertEqual(use.desktop_policy(root/'pci', supplies)['summaryGpu'], 'gpu/gpu0')
                inventory.pop(0)
                self.assertEqual(use.desktop_policy(root/'pci', supplies)['summaryGpu'], '')
                (bat/'scope').write_text('Device')
                self.assertEqual(use.desktop_policy(root/'pci', supplies)['summaryGpu'], 'gpu/all')
                self.assertEqual(use.desktop_policy(root/'pci', supplies)['sleepingDevices'], [])
