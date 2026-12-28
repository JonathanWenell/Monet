"""Resting the apps you've left: only those, only when memory runs low, never what's in use."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('monet_rest', str(ROOT / 'linux/libexec/monet-rest'))
spec = importlib.util.spec_from_loader(loader.name, loader)
rest = importlib.util.module_from_spec(spec)
loader.exec_module(rest)

GIB, MIB = rest.GIB, rest.MIB


def memory(total_gib, available_gib, swap_free_gib=4):
    return {'MemTotal': int(total_gib * GIB), 'MemAvailable': int(available_gib * GIB),
            'SwapTotal': 8 * GIB, 'SwapFree': int(swap_free_gib * GIB)}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.apps = base / 'cgroup/app.slice'
        self.proc = base / 'proc'
        self.apps.mkdir(parents=True)
        self.proc.mkdir()
        self.asked = []
        self.cpu = {}

    def unit(self, name, pids, anon_mib, cpu_usec=0):
        folder = self.apps / name
        folder.mkdir()
        (folder / 'cgroup.procs').write_text(''.join(f'{p}\n' for p in pids))
        (folder / 'memory.stat').write_text(f'anon {anon_mib * MIB}\nfile 1000\n')
        (folder / 'memory.current').write_text(f'{(anon_mib + 10) * MIB}\n')
        (folder / 'cpu.stat').write_text(f'usage_usec {cpu_usec}\nuser_usec 0\n')
        for pid in pids:
            (self.proc / str(pid)).mkdir()
            (self.proc / str(pid) / 'cgroup').write_text(
                f'0::/user.slice/user-1000.slice/user@1000.service/app.slice/{name}\n')
        return folder

    def process(self, pid, name, **environment):
        """What /proc says of a process: its name and the environment it started with."""
        folder = self.proc / str(pid)
        folder.mkdir(exist_ok=True)
        (folder / 'comm').write_text(name + '\n')
        (folder / 'environ').write_bytes(b''.join(f'{k}={v}\0'.encode() for k, v in
                                                  {'HOME': '/home/me', **environment}.items()))

    def look(self, state, now, mem, shown, playing=(set(), set()), asker=None, refresh=None):
        def record(folder, amount):
            self.asked.append((folder.name, amount))
            return True
        return rest.rest(mem, False, state, now, self.apps, list_windows=lambda: shown,
                         playing=lambda: playing, asker=asker or record, proc=self.proc, refresh=refresh)


class Resting(Fixture):
    def test_tiny_and_protected_apps_need_no_desktop_or_game_scan(self):
        self.unit('app-tray.service', [10], 20)
        self.unit('app-spectacle.service', [20], 320)
        file_cache = self.unit('app-cache.service', [30], 6)
        (file_cache / 'memory.current').write_text(str(900 * MIB))
        fail = lambda: self.fail('queried the desktop')
        with mock.patch.object(rest, 'game_running', side_effect=AssertionError('scanned processes')):
            rest.rest(memory(16, 1), False, {'windows_at': 900}, 1000, self.apps,
                      list_windows=fail, playing=fail, proc=self.proc)

    def test_visible_or_busy_apps_need_no_audio_check(self):
        self.unit('app-visible.service', [10], 900)
        self.unit('app-busy.service', [20], 900)
        state = {}
        self.look(state, 1000, memory(16, 1), [])
        (self.apps / 'app-busy.service/cpu.stat').write_text('usage_usec 90000000\n')
        visible = [{'pid': 10, 'active': True, 'minimized': False}]
        rest.rest(memory(16, 1), False, state, 1600, self.apps,
                  list_windows=lambda: visible, playing=lambda: self.fail('queried audio'),
                  proc=self.proc, asker=lambda *a: self.fail('reclaimed'))
        self.assertFalse(any('idle_since' in entry for entry in state['apps'].values()))

    def test_large_allocation_or_missing_reading_breaks_idle_time(self):
        folder = self.unit('app-editor.service', [10], 1000)
        low = memory(8, 1)
        for size in (20, 800, None):
            with self.subTest(size=size):
                stat = folder / 'memory.stat'
                stat.write_text(f'anon {800 * MIB}\n')
                state = {}
                self.look(state, 1000, low, [])
                stat.write_text('' if size is None else f'anon {size * MIB}\n')
                self.look(state, 1480, low, [])
                stat.write_text(f'anon {(864 if size == 800 else 800) * MIB}\n')
                self.assertEqual(self.look(state, 1600, low, []), {})
                self.assertEqual(state['apps'][folder.name]['idle_since'], 1600)
                self.assertIn(folder.name, self.look(state, 2200, low, []))

    def test_a_new_worker_busy_app_or_unreadable_subgroup_stops_the_next_chunk(self):
        for pid, change in enumerate(('game', 'busy', 'growth', 'missing workers'), start=20):
            with self.subTest(change=change):
                app = self.unit(f'app-launcher-{pid}.scope', [pid], 900)
                state, low = {}, memory(8, 1)
                self.look(state, 1000, low, [])

                def wake(folder, amount):
                    if change == 'busy':
                        (folder / 'cpu.stat').write_text('usage_usec 120000\n')
                    elif change == 'growth':
                        (folder / 'memory.current').write_text(str(1000 * MIB))
                    else:
                        child = folder / 'worker'
                        child.mkdir(exist_ok=True)
                        if change == 'game':
                            (child / 'cgroup.procs').write_text('11\n')
                    return True

                result = self.look(state, 1600, low, [], asker=wake)
                shutil.rmtree(app)
                self.assertEqual(result, {app.name: rest.CHUNK})
                self.assertNotIn('idle_since', state['apps'][app.name])

    def test_a_slow_audio_check_cannot_authorize_reclaim_from_old_windows(self):
        self.unit('app-editor.service', [10], 900)
        state, low = {}, memory(8, 1)
        self.look(state, 1000, low, [])
        now = [0]

        def late():
            now[0] += rest.SPEND + 1
            return set(), set()

        rest.rest(low, False, state, 1600, self.apps, list_windows=lambda: [], playing=late,
                  asker=lambda *a: self.fail('used stale window information'),
                  clock=lambda: now[0], proc=self.proc)
        self.assertEqual(self.look(state, 1720, low, []), {})

    def test_audio_clients_share_the_remaining_time_after_the_window_check(self):
        self.unit('app-chat.service', [10], 900)
        now = [0]

        def windows():
            now[0] += 1
            return []

        def client(*args, **kwargs):
            now[0] += 0.5
            return mock.Mock(returncode=0, stdout='[]')

        with mock.patch.object(rest.shutil, 'which', return_value='/usr/bin/pactl'), \
                mock.patch.object(rest.subprocess, 'run', side_effect=client) as query:
            rest.rest(memory(8, 1), False, {}, 1000, self.apps, list_windows=windows,
                      clock=lambda: now[0], proc=self.proc, asker=lambda *a: self.fail('reclaimed'))
        self.assertEqual([call.kwargs['timeout'] for call in query.call_args_list],
                         [rest.SPEND - 1, rest.SPEND - 1.5])

    def test_screenshot_service_stays_ready_under_memory_pressure(self):
        self.unit('app-org.kde.spectacle.service', [10], 300)
        state = {}
        for now in (1000, 2000, 3000): self.look(state, now, memory(16, 1), [])
        self.assertEqual(self.asked, [])
        self.assertNotIn('app-org.kde.spectacle.service', state)

    def test_plenty_free_does_nothing_and_asks_kwin_nothing(self):
        self.unit('app-discord-1.scope', [10], 800)
        state = {}
        result = rest.rest(memory(16, 10), False, state, 1000, self.apps,
                           list_windows=lambda: self.fail('KWin asked'), playing=lambda: self.fail('sound asked'),
                           asker=lambda *a: self.fail('reclaim asked'), proc=self.proc)
        self.assertEqual(result, {})
        self.assertEqual(state, {})

    def test_only_apps_left_long_enough_rest_longest_left_first(self):
        self.unit('app-org.kde.dolphin@1.service', [10], 300)        # on screen
        self.unit('app-flatpak-com.discordapp.Discord-2.scope', [20, 21], 900)   # minimized
        self.unit('app-flatpak-com.spotify.Client-3.scope', [30], 600)   # playing, in the tray
        self.unit('app-steam@autostart.service', [40], 500)            # in the tray, no window
        self.unit('app-tiny-5.scope', [50], 20)                        # too small to bother
        self.unit('monet-rest.service', [60], 900)                     # Monet's own
        self.unit('app-zen-6.scope', [70], 2000)                       # minimized but busy
        windows = [{'pid': 10, 'minimized': False, 'active': True},
                   {'pid': 20, 'minimized': True, 'active': False},
                   {'pid': 70, 'minimized': True, 'active': False}]
        playing = ({30}, set())
        state = {}
        low = memory(8, 0.2)  # short of more than both apps can give
        # First look: noted, nothing rests yet.
        self.assertEqual(self.look(state, 1000, low, windows, playing), {})
        self.assertEqual(self.asked, [])
        # Steam was left first; Discord a minute later.
        (self.apps / 'app-zen-6.scope/cpu.stat').write_text('usage_usec 30000000\n')  # 30 s of work in 10 min
        state['apps']['app-flatpak-com.discordapp.Discord-2.scope']['idle_since'] = 1060
        result = self.look(state, 1000 + rest.IDLE + 60, low, windows, playing)
        names = [name for name, _ in self.asked]
        self.assertEqual(list(dict.fromkeys(names)), ['app-steam@autostart.service',
                                                     'app-flatpak-com.discordapp.Discord-2.scope'])
        self.assertTrue(all(amount <= rest.CHUNK for _, amount in self.asked))
        self.assertEqual(result['app-steam@autostart.service'], int(500 * MIB * 0.75))
        self.assertEqual(result['app-flatpak-com.discordapp.Discord-2.scope'], int(900 * MIB * 0.75))
        for kept in ('app-org.kde.dolphin@1.service', 'app-flatpak-com.spotify.Client-3.scope', 'app-tiny-5.scope',
                     'monet-rest.service', 'app-zen-6.scope'):
            self.assertNotIn(kept, result)
        json.dumps(state)

    def test_it_asks_only_for_what_is_missing_and_not_again_soon(self):
        self.unit('app-a-1.scope', [10], 4000)
        self.unit('app-b-2.scope', [20], 4000)
        state, low = {}, memory(16, 3.0)  # 3.2 GB wanted (20%): 0.2 GB missing
        self.look(state, 1000, low, [])
        result = self.look(state, 1000 + rest.IDLE, low, [])
        want = rest.room_wanted(low, False)
        self.assertEqual(sum(result.values()), int((want - low['MemAvailable']) * 1.5))
        self.assertEqual(list(result), ['app-a-1.scope'])
        self.asked.clear()
        # Two minutes later, still low: what rested isn't asked again; the next one is.
        result = self.look(state, 1000 + rest.IDLE + 120, low, [])
        self.assertEqual(list(result), ['app-b-2.scope'])

    def test_an_app_coming_back_starts_its_wait_again(self):
        self.unit('app-a-1.scope', [10], 1000)
        state, low = {}, memory(8, 1.0)
        self.look(state, 1000, low, [{'pid': 10, 'minimized': True, 'active': False}])
        self.look(state, 1300, low, [{'pid': 10, 'minimized': False, 'active': True}])  # opened again
        self.assertEqual(self.look(state, 1000 + rest.IDLE + 1, low, [{'pid': 10, 'minimized': True, 'active': False}]), {})
        self.assertEqual(self.asked, [])

    def test_watching_starts_before_the_line_so_apps_are_ready_when_it_is_crossed(self):
        self.unit('app-a-1.scope', [10], 1000)
        state = {}
        near = memory(16, 4.0)  # 3.2 GB wanted: 4 GB is within half again of it
        self.assertEqual(self.look(state, 1000, near, []), {})
        self.assertIn('idle_since', state['apps']['app-a-1.scope'])
        self.assertEqual(self.asked, [])
        result = self.look(state, 1000 + rest.IDLE, memory(16, 3.0), [])
        self.assertIn('app-a-1.scope', result)

    def test_flatpak_sound_by_app_id_and_unknown_windows_rest_nothing(self):
        self.unit('app-flatpak-com.spotify.Client-3.scope', [30], 900)
        state, low = {}, memory(8, 1.0)
        playing = ({999}, {'com.spotify.Client'})  # the sandbox's own process number
        self.look(state, 1000, low, [], playing)
        self.assertEqual(self.look(state, 1000 + rest.IDLE, low, [], playing), {})
        # KWin can't be asked: which app is in front is unknown.
        self.assertEqual(rest.rest(low, False, {}, 5000, self.apps, list_windows=lambda: None,
                                   playing=lambda: (set(), set()), asker=lambda *a: self.fail('asked'),
                                   proc=self.proc), {})

    def test_not_allowed_here_stops_and_is_remembered(self):
        self.unit('app-a-1.scope', [10], 1000)
        state, low = {}, memory(8, 1.0)
        self.look(state, 1000, low, [])
        self.assertEqual(self.look(state, 1000 + rest.IDLE, low, [], asker=lambda folder, amount: None), {})
        self.assertEqual(state['unsupported_at'], 1000 + rest.IDLE)

    def test_a_full_compressed_swap_rests_nothing(self):
        self.unit('app-a-1.scope', [10], 1000)
        state, full = {}, memory(8, 1.0, swap_free_gib=0.01)
        self.look(state, 1000, full, [])
        self.assertEqual(self.look(state, 1000 + rest.IDLE, full, []), {})

    def test_bad_memory_sample_or_no_swap_skips_desktop_queries(self):
        self.unit('app-a.scope', [10], 900)
        for mem in ({}, {'MemTotal': 8 * GIB, 'SwapFree': GIB}, memory(8, 1, 0), memory(8, 9)):
            self.assertEqual(rest.rest(mem, False, {}, 1000, self.apps,
                                       list_windows=lambda: self.fail('queried KWin'), proc=self.proc), {})

    def test_restart_or_missing_cpu_sample_does_not_inherit_idle_time(self):
        name = 'app-chat.service'
        app = self.unit(name, [10], 900, 60000)
        low = memory(8, 1)
        for change in ('new unit', 'counter reset', 'missing counter'):
            with self.subTest(change=change):
                state = {}
                self.look(state, 1000, low, [])
                if change == 'new unit':
                    app.rename(self.apps / 'old')
                    app = self.unit(name, [20], 900, 60000)
                elif change == 'counter reset':
                    (app / 'cpu.stat').write_text('usage_usec 0\n')
                else:
                    (app / 'cpu.stat').unlink()
                self.assertEqual(self.look(state, 1600, low, []), {})
                self.assertEqual(self.look(state, 1720, low, []), {})
        self.assertFalse(self.asked)

    def test_restarted_app_is_left_alone_even_between_chunks(self):
        app = self.unit('app-chat.service', [10], 900)
        state, low = {}, memory(8, 1)
        self.look(state, 1000, low, [])

        def restart(folder, amount):
            self.asked.append(amount)
            app.rename(self.apps / 'old')
            self.unit(app.name, [11], 900)
            return True

        self.look(state, 1600, low, [], asker=restart)
        self.assertEqual(self.asked, [rest.CHUNK])

    def test_closed_app_does_not_disable_other_apps_for_a_day(self):
        self.unit('app-a.service', [10], 900)
        self.unit('app-b.service', [20], 900)
        state, low = {}, memory(8, 1)
        self.look(state, 1000, low, [])

        def closed(folder, amount):
            if folder.name == 'app-a.service':
                shutil.rmtree(folder)
                return None
            return True

        self.assertEqual(list(self.look(state, 1600, low, [], asker=closed)), ['app-b.service'])
        self.assertNotIn('unsupported_at', state)

    def test_stop_if_pressure_has_eased_or_swap_is_full(self):
        self.unit('app-a.service', [10], 900)
        self.unit('app-b.service', [20], 900)
        low = memory(8, 0.2)
        for sample in (memory(8, 6), memory(8, 0.2, 0), {}):
            state = {}
            self.look(state, 1000, low, [])
            check = mock.Mock(side_effect=[low, sample])
            self.asked.clear()
            result = self.look(state, 1600, low, [], refresh=check)
            self.assertEqual(self.asked, [('app-a.service', rest.CHUNK)])
            self.assertEqual(result, {'app-a.service': rest.CHUNK})
        state = {}
        self.look(state, 1000, low, [])
        almost = memory(8, 1.59)
        result = self.look(state, 1600, low, [], refresh=lambda: almost)
        self.assertEqual(sum(result.values()), int((rest.room_wanted(low, False) - almost['MemAvailable']) * 1.5))

    def test_incomplete_desktop_or_audio_check_breaks_idle_time(self):
        self.unit('app-chat.service', [10], 900)
        low = memory(8, 1)
        for shown in (None, [{}], [{'pid': 0, 'active': True, 'minimized': False}], []):
            state = {}
            self.look(state, 1000, low, [])
            playback = mock.Mock(returncode=0, stdout='[]')
            with mock.patch.object(rest.shutil, 'which', return_value='/usr/bin/pactl'), \
                    mock.patch.object(rest.subprocess, 'run', side_effect=[playback, OSError()]) as query:
                rest.rest(low, False, state, 1600, self.apps, list_windows=lambda: shown,
                          asker=lambda *a: self.fail('reclaimed'), proc=self.proc)
                self.assertEqual(query.call_count, 2 if shown == [] else 0)
            self.assertEqual(self.look(state, 1720, low, []), {})

    def test_visible_pid_stays_protected_if_proc_cgroup_cannot_be_read(self):
        self.unit('app-chat.service', [10], 900)
        (self.proc / '10/cgroup').unlink()
        state = {}
        for now in (1000, 1600):
            self.look(state, now, memory(8, 1), [{'pid': 10, 'active': True, 'minimized': False}])
        self.assertFalse(self.asked)


class ObservationHistory(Fixture):
    def setUp(self):
        super().setUp()
        self.path = Path(self.temp.name) / 'state/rest.json'
        self.enterContext(mock.patch.object(rest, 'STATE', self.path))
        self.app = self.unit('app-chat.service', [10], 900)
        self.low = memory(8, 0.25)

    def tick(self, now, awake=None):
        state = rest.load_state(now, now if awake is None else awake)
        self.look(state, now, self.low, [])
        rest.warn(self.low, state, now, self.apps, say=lambda *a: None)
        rest.save_state(state)
        return state

    def test_growth_breaks_idle_across_separate_runs(self):
        for now in range(1000, 1600, 120):
            self.tick(now)
        (self.app / 'memory.stat').write_text(f'anon {1100 * MIB}\n')
        (self.app / 'memory.current').write_text(str(1200 * MIB))
        state = self.tick(1600)
        self.assertEqual(state['apps'][self.app.name]['idle_since'], 1600)
        self.assertFalse(self.asked)

    def test_two_minute_checks_still_reclaim_and_preserve_warning_cooldown(self):
        for now in range(1000, 1600, 120):
            self.tick(now)
        self.assertFalse(self.asked)
        state = self.tick(1600)
        self.assertEqual(state['warned_at'], 1240)
        self.assertTrue(self.asked)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.asked.clear()
        for now in range(1900, 2501, 120):
            state = self.tick(now)
        self.assertEqual(state['warned_at'], 1240)
        self.assertFalse(self.asked)

    def test_missed_timer_sleep_reboot_and_clock_changes_restart_the_wait(self):
        for now, awake in ((1600, 1600), (1120, 1010), (1120, 1300), (990, 1120), (1120, 10)):
            self.path.unlink(missing_ok=True)
            self.tick(1000)
            state = self.tick(now, awake)
            self.assertEqual(state['apps'][self.app.name]['idle_since'], now)
            self.assertEqual(state['full_since'], now)
            self.assertNotIn('warned_at', state)
            self.assertFalse(self.asked)
        old = self.tick(2000)
        old.update(boot='previous', unsupported_at=2000)
        rest.save_state(old)
        self.assertNotIn('unsupported_at', self.tick(2120))

    def test_damaged_records_recover_and_failed_write_keeps_previous_sample(self):
        old = self.tick(1000)
        old.update(unsupported_at='lost', warned_at=[], full_since=False)
        old['apps'][self.app.name].update(idle_since='bad', cpu={}, rested_at=float('inf'))
        old['apps']['gone'] = None
        self.path.write_text(json.dumps(old))
        state = self.tick(1120)
        self.assertNotIn('unsupported_at', state)
        self.assertNotIn('warned_at', state)
        self.assertEqual(state['full_since'], 1120)
        self.assertEqual(state['apps'][self.app.name]['idle_since'], 1120)
        with mock.patch.object(rest.os, 'replace', side_effect=OSError()):
            self.tick(1240)
        self.assertEqual(json.loads(self.path.read_text()), state)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        for data in (b'{', b'[' * 5000, b'x' * (rest.STATE_LIMIT + 1), b'null'):
            self.path.write_bytes(data)
            self.assertEqual(self.tick(1600)['full_since'], 1600)

    def test_special_files_are_skipped(self):
        self.path.parent.mkdir()
        target = self.path.parent / 'other'
        target.write_text('unrelated')
        self.path.symlink_to(target)
        self.tick(1000)
        self.assertTrue(self.path.is_symlink())
        self.assertEqual(target.read_text(), 'unrelated')
        self.path.unlink()
        os.mkfifo(self.path)
        self.tick(1120)
        self.assertTrue(self.path.is_fifo())


class Games(Fixture):
    """A game minimized with Alt+Tab is never rested: once back, it would stutter for minutes."""

    def test_steam_with_a_game_in_it_never_rests_and_starts_its_wait_when_the_game_quits(self):
        steam = self.unit('app-steam@autostart.service', [40, 41, 42], 3000)
        self.process(40, 'steam')
        self.process(41, 'reaper', SteamAppId='1091500', SteamGameId='1091500')
        self.process(42, 'Cyberpunk2077.e', SteamAppId='1091500', STEAM_COMPAT_APP_ID='1091500')
        self.unit('app-a-1.scope', [10], 1000)
        minimized = [{'pid': 42, 'minimized': True, 'active': False}]  # Alt+Tabbed out of a fullscreen game
        state, low = {}, memory(8, 0.5)
        self.look(state, 1000, low, minimized)
        self.assertNotIn('idle_since', state['apps']['app-steam@autostart.service'])
        self.look(state, 1000 + rest.GAME_LOOK, memory(8, 2), minimized)
        result = self.look(state, 1000 + rest.IDLE * 2, low, minimized)
        self.assertEqual(list(result), ['app-a-1.scope'])  # Another app left: rested as before.
        self.assertNotIn('app-steam@autostart.service', [name for name, _ in self.asked])
        # The game quits; Steam, alone in the tray, is left from now on, not from before.
        (steam / 'cgroup.procs').write_text('40\n')
        for pid in (41, 42):
            shutil.rmtree(self.proc / str(pid))
        self.assertEqual(self.look(state, 2400, low, []), {})
        self.assertEqual(state['apps']['app-steam@autostart.service']['idle_since'], 2400)
        self.assertEqual(list(self.look(state, 2400 + rest.IDLE, low, [])), ['app-steam@autostart.service'])

    def test_what_counts_as_a_game(self):
        self.process(1, 'wineserver')                                  # any Windows game, whoever started it
        self.process(2, 'gamescope')
        self.process(3, 'hl2_linux', SteamAppId='0', SteamGameId='15426519127218675712')  # a non-Steam game in Steam
        self.process(4, 'Game.exe', STEAM_COMPAT_APP_ID='292030')     # Proton's own
        self.process(5, 'game.x86_64', LUTRIS_GAME_UUID='6d1e8c4e-3e64-4a5c-9b7e-1f0b4ed7ac35')
        self.process(6, 'steam', SteamAppId='0', SteamGameId='', STEAM_COMPAT_APP_ID='0')  # Steam itself
        self.process(7, 'fossilize_repla', SteamAppId='1091500')      # Steam processing shaders: not playing
        self.process(8, 'zen', MY_SteamAppId='5', NOT='SteamAppId=5')
        self.process(10, 'LocalGame.exe', MONET_GAME='1')
        for pid in (1, 2, 3, 4, 5, 10):
            self.assertTrue(rest.game(pid, self.proc), pid)
        for pid in (6, 7, 8, 99):  # 99: gone
            self.assertFalse(rest.game(pid, self.proc), pid)
        # One that quits between its name and its environment, or isn't this account's to read.
        self.process(9, 'Game.exe', SteamAppId='1091500')
        for file in ('comm', 'environ'):
            for error in (FileNotFoundError, PermissionError, ProcessLookupError):
                def refuse(path, *args, **kwargs):
                    if Path(path) == self.proc / '9' / file:
                        raise error()
                    return open(path, *args, **kwargs)
                with mock.patch.object(rest, 'open', refuse, create=True):
                    self.assertFalse(rest.game(9, self.proc))
                    self.assertFalse(rest.game_running([6, 9], self.proc))
        self.assertTrue(rest.game_running([6, 9], self.proc))

    def test_game_scan_reads_through_long_environments_and_refreshes_on_exec(self):
        self.process(42, 'game', LARGE='x' * 70000, SteamAppId='730')
        (self.proc / '42/comm').write_bytes(b'truncated-name\xe2\n')
        self.assertTrue(rest.game(42, self.proc, for_play=True))
        self.process(42, 'steam', LARGE='x' * 70000, SteamAppId='0')
        self.assertFalse(rest.game(42, self.proc, for_play=True))

    def test_only_a_confirmed_application_allows_normal_scans_and_it_keeps_its_memory(self):
        prefix = self.proc.parent / '.local/share/bottles/bottles/CAD'
        prefix.mkdir(parents=True)
        config = prefix / 'bottle.yml'
        config.write_text('Environment: Application\n')
        self.unit('app-bottles-1.scope', [50], 1000)
        self.process(50, 'wineserver', BOTTLE='CAD', WINEPREFIX=prefix)
        self.unit('app-left-2.scope', [51], 1000)
        self.process(51, 'editor')
        state = {}
        with mock.patch.object(Path, 'home', return_value=self.proc.parent):
            self.assertTrue(rest.game_running([50], self.proc))
            for now in range(1000, 1000 + rest.IDLE + 1, 120):
                result = self.look(state, now, memory(8, 0.5), [])
                self.assertEqual(state['windows_at'], now)
            self.assertEqual(list(result), ['app-left-2.scope'])
            self.assertEqual({name for name, _ in self.asked}, {'app-left-2.scope'})
            self.process(50, 'wineserver', BOTTLE='CAD', WINEPREFIX=prefix, MONET_GAME=1)
            self.assertTrue(rest.game_running(proc=self.proc, for_play=True))
            self.process(50, 'wineserver', BOTTLE='CAD', WINEPREFIX=prefix)
            for raw in ('Environment: Gaming\n', 'Environment: Application\nEnvironment: Gaming\n', ''):
                config.write_text(raw)
                self.assertTrue(rest.game_running(proc=self.proc, for_play=True))
            config.unlink()
            self.assertTrue(rest.game_running(proc=self.proc, for_play=True))

    def test_truncated_process_names_do_not_interrupt_a_game_scan(self):
        self.process(10, 'editor')
        (self.proc / '10/comm').write_bytes(b'0123456789abcd\xc3\n')
        self.assertFalse(rest.game_running([10], self.proc))
        (self.proc / '10/environ').write_bytes(b'SteamGameId=730\0')
        self.assertTrue(rest.game_running([10], self.proc))

    def test_an_environment_is_read_only_for_apps_otherwise_left(self):
        self.unit('app-on-screen-1.scope', [10], 1000)
        busy = self.unit('app-busy-2.scope', [20], 1000, cpu_usec=60 * 10 ** 6)  # a minute's work in two
        self.unit('app-sounding-3.scope', [30], 1000)
        self.unit('app-left-4.scope', [40, 41], 1000)
        asked = []
        state, low = {'apps': {busy.name: {'group': busy.stat().st_ino, 'cpu': 0, 'at': 880}}}, memory(8, 0.5)
        with mock.patch.object(rest, 'game', lambda pid, proc, **kw: asked.append(pid) or False):
            self.look(state, 1000, low, [{'pid': 10, 'minimized': False, 'active': True}], ({30}, set()))
        self.assertEqual(sorted(asked), [40, 41])
        self.assertEqual(sorted(name for name, entry in state['apps'].items() if 'idle_since' in entry),
                         ['app-left-4.scope'])

    def test_kwin_is_asked_every_ten_minutes_at_most_while_a_game_runs(self):
        self.unit('app-a-1.scope', [10], 1000)
        self.process(50, 'wineserver')  # A game, wherever it was started.
        asked = []
        windows = lambda: asked.append(True) or []
        state, low = {}, memory(8, 0.5)
        look = lambda now: rest.rest(low, False, state, now, self.apps, list_windows=windows,
                                     playing=lambda: (set(), set()), asker=lambda folder, amount: True, proc=self.proc)
        self.assertEqual(look(1000), {})
        for now in (1120, 1240, 1000 + rest.GAME_LOOK - 1):
            self.assertEqual(look(now), {})
        self.assertEqual(len(asked), 1)
        # Ten minutes on: asked, and the app left all along rests, the game or not.
        self.assertIn('app-a-1.scope', look(1000 + rest.GAME_LOOK))
        self.assertEqual(len(asked), 2)
        # The game over: every look again.
        shutil.rmtree(self.proc / '50')
        look(1000 + rest.GAME_LOOK + 120)
        look(1000 + rest.GAME_LOOK + 240)
        self.assertEqual(len(asked), 4)
        # A clock set back doesn't keep KWin from being asked.
        self.process(50, 'wineserver')
        look(500)
        self.assertEqual(len(asked), 5)

    def test_every_process_of_this_account_and_only_its_own(self):
        self.process(1, 'bash')
        self.process(2, 'wineserver')
        self.assertTrue(rest.game_running(proc=self.proc))  # These folders are this account's.
        self.assertFalse(rest.game_running(proc=self.proc, uid=os.getuid() + 1))  # Someone else's game.
        self.assertFalse(rest.game_running(proc=self.proc / 'missing'))
        (self.proc / '2').rename(self.proc / 'self')  # Not a process number.
        self.assertFalse(rest.game_running(proc=self.proc))


class Kernel(Fixture):
    def test_the_request_and_what_the_kernel_says(self):
        folder = self.unit('app-a-1.scope', [10], 100)
        (folder / 'memory.reclaim').write_text('')
        self.assertTrue(rest.ask(folder, 1234))
        self.assertIsNone(rest.ask(folder, 9999, group=folder.stat().st_ino + 1))
        self.assertEqual((folder / 'memory.reclaim').read_text(), '1234')
        with mock.patch.object(rest.os, 'write', side_effect=BlockingIOError(11, 'EAGAIN')):
            self.assertFalse(rest.ask(folder, 1))
        # Where there's no such file (an older kernel, no memory controller), none is made.
        (folder / 'memory.reclaim').unlink()
        self.assertIsNone(rest.ask(folder, 1))
        self.assertFalse((folder / 'memory.reclaim').exists())
        self.assertIsNone(rest.ask(self.apps / 'gone.scope', 1))

    def test_game_and_nested_workers_are_each_read_once(self):
        self.unit('app-steam.scope', [40], 1)
        unit = self.apps / 'app-steam.scope'
        worker = unit / 'game' / 'helpers'
        worker.mkdir(parents=True)
        (worker.parent / 'cgroup.procs').write_text('')
        (worker / 'cgroup.procs').write_text('41\n42\n')
        with mock.patch.object(rest, 'kernel_bytes', wraps=rest.kernel_bytes) as files:
            self.assertEqual(rest.pids_of(unit), {40, 41, 42})
        self.assertCountEqual([Path(c.args[0]) for c in files.call_args_list if Path(c.args[0]).name == 'cgroup.procs'],
                              [unit / 'cgroup.procs', worker.parent / 'cgroup.procs', worker / 'cgroup.procs'])

    def test_large_process_lists_are_complete_and_refreshed_each_worker_check(self):
        self.unit('app-steam.scope', [40], 1)
        unit = self.apps / 'app-steam.scope'
        child = unit / 'runtime'
        child.mkdir()
        members = child / 'cgroup.procs'
        workers = range(50000, 54000)
        members.write_text(''.join(f'{pid}\n' for pid in workers))
        self.assertEqual(rest.pids_of(unit, require_complete=True), {40, *workers})
        members.write_text('41\n')
        self.assertEqual(rest.pids_of(unit), {40, 41})
        members.unlink()
        self.assertIsNone(rest.pids_of(unit, require_complete=True))
        self.assertEqual(rest.pids_of(unit), {40})

    def test_skip_leaf_listing_only_while_kernel_reports_no_children(self):
        self.unit('app-steam.scope', [40], 1)
        unit = self.apps / 'app-steam.scope'
        info = unit / 'cgroup.stat'
        info.write_text('nr_descendants 0\nnr_dying_descendants 1\n')
        with mock.patch.object(rest.os, 'scandir', side_effect=AssertionError('listed a leaf')):
            self.assertEqual(rest.pids_of(unit), {40})
        child = unit / 'runtime'
        child.mkdir()
        (child / 'cgroup.procs').write_text('41\n')
        for value in ('nr_descendants 1', 'nr_descendants unknown', 'nr_dying_descendants 0'):
            info.write_text(value + '\n')
            self.assertEqual(rest.pids_of(unit), {40, 41})
        shutil.rmtree(child)
        self.assertEqual(rest.pids_of(unit), {40})

    def test_unreadable_process_list_does_not_hide_nested_workers_or_follow_links(self):
        self.unit('app-steam.scope', [40], 1)
        unit = self.apps / 'app-steam.scope'
        child = unit / 'runtime'
        child.mkdir()
        (child / 'cgroup.procs').write_text('41\n')
        self.unit('app-other.scope', [60], 1)
        (unit / 'link').symlink_to(self.apps / 'app-other.scope', target_is_directory=True)
        read = rest.kernel_bytes
        def guarded(path):
            if Path(path) == unit / 'cgroup.procs':
                raise PermissionError
            return read(path)
        with mock.patch.object(rest, 'kernel_bytes', guarded):
            self.assertEqual(rest.pids_of(unit), {41})
            self.assertIsNone(rest.pids_of(unit, require_complete=True))

    def test_room_older_pcs_keep_more_free(self):
        self.assertEqual(rest.room_wanted(memory(32, 0), False), int(32 * GIB * 0.20))
        self.assertEqual(rest.room_wanted(memory(8, 0), True), int(8 * GIB * 0.30))
        self.assertEqual(rest.room_wanted(memory(4, 0), False), int(1.5 * GIB))

    def test_units_and_which_one_a_process_is_in(self):
        self.unit('app-a-1.scope', [10], 100)
        self.unit('monet-backup.service', [11], 100)
        (self.apps / 'nested.slice').mkdir()
        (self.apps / 'app-link.scope').symlink_to(self.apps / 'app-a-1.scope', target_is_directory=True)
        (self.apps / 'app-file.service').touch()
        self.assertEqual(sorted(rest.units(self.apps)), ['app-a-1.scope'])
        self.assertEqual(rest.unit_of(10, self.proc), 'app-a-1.scope')
        self.assertEqual(rest.unit_of(12345, self.proc), '')

    def test_partial_audio_reads_are_not_reusable_snapshots(self):
        output = mock.Mock(returncode=0, stdout='[{"properties":{"application.process.id":"42"}}]')
        for missing in (mock.Mock(returncode=1, stdout="[]"), mock.Mock(returncode=0, stdout="{}"),
                        mock.Mock(returncode=0, stdout="[null]"),
                        mock.Mock(returncode=0, stdout='[{"properties":"bad"}]'),
                        mock.Mock(returncode=0, stdout='[{"properties":{}}]'),
                        mock.Mock(returncode=0, stdout='[{"properties":{"pipewire.sec.pid":"0"}}]'),
                        mock.Mock(returncode=0, stdout=""), OSError()):
            with mock.patch.object(rest.shutil, 'which', return_value='/usr/bin/pactl'), \
                    mock.patch.object(rest.subprocess, 'run', side_effect=[output, missing] * 2):
                self.assertIsNone(rest.sounding(require_complete=True))
                self.assertEqual(rest.sounding(), ({42}, set()))

    def test_sound_streams_from_pactl(self):
        streams = [{'corked': False, 'properties': {'application.process.id': '42', 'application.id': 'org.example.App'}},
                   {'corked': True, 'properties': {'application.process.id': '43'}},
                   {'corked': False, 'properties': {'pipewire.sec.pid': '44', 'pipewire.access.portal.app_id': 'com.spotify.Client'}}]
        done = mock.Mock(returncode=0, stdout=json.dumps(streams))
        with mock.patch.object(rest.shutil, 'which', return_value='/usr/bin/pactl'), \
                mock.patch.object(rest.subprocess, 'run', return_value=done):
            pids, ids = rest.sounding()
        self.assertEqual(pids, {42, 44})
        self.assertEqual(ids, {'org.example.App', 'com.spotify.Client'})


class Warning(Fixture):
    def test_nearly_full_for_a_while_names_the_biggest_apps_at_most_every_half_hour(self):
        data = Path(self.temp.name) / 'data'
        (data / 'applications').mkdir(parents=True)
        (data / 'applications/app.zen_browser.zen.desktop').write_text(
            '[Desktop Entry]\nName=Zen Browser\nName[sv]=Zen-webbläsaren\n[Desktop Action new]\nName=New window\n')
        self.unit('app-flatpak-app.zen_browser.zen-1.scope', [10], 8 * 1024)
        self.unit('true-borders.service', [20], 2 * 1024)
        self.unit('app-org.kde.dolphin@3.service', [30], 100)   # too small to name
        said, state = [], {}
        full, fine = memory(16, 0.4), memory(16, 6)
        with mock.patch.dict(os.environ, {'XDG_DATA_HOME': str(data), 'XDG_DATA_DIRS': str(data), 'LANGUAGE': '',
                                          'LC_ALL': '', 'LC_MESSAGES': '', 'LANG': 'C'}):
            look = lambda now, mem: rest.warn(mem, state, now, self.apps, say=lambda *a: said.append(a))
            self.assertFalse(look(1000, full))                 # just now: maybe a moment's peak
            self.assertFalse(look(1000 + rest.FULL_FOR - 1, full))
            self.assertTrue(look(1000 + rest.FULL_FOR, full))
            title, body = said[0]
            self.assertEqual(title, 'Memory is almost full')
            self.assertIn('Zen Browser (8.0 GB), true-borders (2.0 GB)', body)
            self.assertNotIn('dolphin', body.lower())
            self.assertFalse(look(1000 + rest.FULL_FOR + 60, full))  # not again so soon
            self.assertFalse(look(1500, fine))                       # room again: starts over
            self.assertNotIn('full_since', state)
            self.assertEqual(len(said), 1)
            with mock.patch.dict(os.environ, {'LANG': 'sv_SE.UTF-8'}):
                self.assertEqual(rest.app_name('app-flatpak-app.zen_browser.zen-1.scope'), 'Zen-webbläsaren')
        self.assertEqual(rest.app_name('app-org.example.Gone@4.service'), 'Gone')  # no menu entry any more
        self.assertEqual(rest.size(int(1.25 * GIB)), '1.2 GB')
        self.assertEqual(rest.size(300 * MIB), '300 MB')

    def test_the_notification_waits_in_its_own_unit_and_opens_task_manager(self):
        with mock.patch.object(rest.subprocess, 'run') as run:
            rest.notify('Memory is almost full', 'Using the most now: Zen (8 GB).')
        command = run.call_args.args[0]
        self.assertEqual(command[:4], ['systemd-run', '--user', '--collect', '--quiet'])
        self.assertIn('--action=open="$1" --wait', command[6])
        self.assertIn('monet-quick launch ' + b'org.kde.plasma-systemmonitor.desktop'.hex(), command[6])
        self.assertEqual(command[-3:], ['Open Task Manager', 'Memory is almost full', 'Using the most now: Zen (8 GB).'])


class Installed(unittest.TestCase):
    def test_only_clearly_healthy_readings_can_skip_the_full_check(self):
        with tempfile.TemporaryDirectory(prefix='memory check ') as folder:
            path = Path(folder)
            check = path / 'monet-rest-check'
            source = (ROOT / 'linux/libexec/monet-rest-check').read_text()
            check.write_text(source.replace('/proc/meminfo', 'meminfo'))
            check.chmod(0o755)
            fallback = path / 'monet-rest'
            fallback.write_text('#!/bin/sh\nexit 42\n')
            fallback.chmod(0o755)

            def result(data):
                (path / 'meminfo').write_text(data)
                return subprocess.run([check], cwd=path, timeout=3).returncode

            for total in (2, 4, 6, 8, 16, 64):
                total_kb = total * 1024 ** 2
                line = int(rest.room_wanted(memory(total, 0), True) * rest.WATCH / 1024)
                for available in (0, line - 1, line, total_kb // 2, total_kb):
                    with self.subTest(total=total, available=available):
                        data = f'MemTotal: {total_kb} kB\nMemFree: 1 kB\nMemAvailable: {available} kB\n'
                        # The fast path must never miss a watch or low-memory warning.
                        if rest.watching(memory(total, available / 1024 ** 2), True):
                            self.assertEqual(result(data), 42)
                        elif available >= max(total_kb // 2, 3 * 1024 ** 2):
                            self.assertEqual(result(data), 0)
            for sample in ('', 'MemAvailable: 6000000 kB\n', 'MemTotal: 7 GB\nMemAvailable: 4000000 kB\n',
                           'MemTotal: 6000000 kB\nMemAvailable: 7000000 kB\n',
                           'MemTotal: 6000000 kB\nMemAvailable: 3+4000000 kB\n'):
                self.assertEqual(result(sample), 42)

    def test_timer_unit_and_install(self):
        units = ROOT / 'linux/systemd/user'
        timer = (units / 'monet-rest.timer').read_text()
        self.assertIn('OnUnitActiveSec=2min', timer)
        self.assertIn('WantedBy=timers.target', timer)
        service = (units / 'monet-rest.service').read_text()
        self.assertIn('ExecStart=@LIBEXECDIR@/monet-rest-check\n', service)
        self.assertIn('Type=oneshot', service)
        install = (ROOT / 'linux/install.sh').read_text()
        self.assertIn('put 644 "$SRC/systemd/user/monet-rest.timer" "$USERUNITDIR/monet-rest.timer"', install)
        self.assertIn('systemctl --global enable monet-backup.timer monet-rest.timer monet-user-update.timer\n', install)  # the image
        self.assertIn('systemctl --global enable monet-backup.timer monet-rest.timer monet-user-update.timer >/dev/null', install)  # a system
        uninstall = (ROOT / 'linux/uninstall.sh').read_text()
        self.assertIn('/etc/systemd/user/monet-rest.timer', uninstall)
        for helper in ('monet-rest', 'monet-rest-check'):
            self.assertIn(helper, install.split('for tool in ', 1)[1].split('; do', 1)[0].split())
            self.assertIn(helper, uninstall.split('for tool in ', 1)[1].split('; do', 1)[0].split())
            self.assertTrue(os.access(ROOT / 'linux/libexec' / helper, os.X_OK))


if __name__ == '__main__':
    unittest.main()
