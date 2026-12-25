"""Who gets the PC first (monet-priority): Steam's shader processing at background priority, every
thread of it and nothing else, nearly free while Steam isn't running; and a game in front ahead
of the apps behind it, put back exactly as they were. A pretend /proc, cgroup tree and systemd:
nothing's priority really changes here."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('monet_priority', str(ROOT / 'linux/libexec/monet-priority'))
priority = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(priority)
rest = priority.load('monet-rest')

ME, SOMEONE = 1000, 1001
STEAM = '/home/me/.local/share/Steam'


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.proc = Path(self.temp.name) / 'proc'
        self.proc.mkdir()
        self.cpu, self.io, self.said = [], [], []
        self.watch = priority.Shaders(self.proc, uid=ME, processor=self.cpu.append, disk=self.io.append,
                                     say=self.said.append)

    def process(self, pid, name, threads=(), uid=ME, exe=None, parent=1, start=1000, command=None):
        """What /proc says of a process: its name, parent, start, user, program and threads."""
        folder = self.proc / str(pid)
        folder.mkdir()
        fields = ['S', str(parent)] + ['0'] * 17 + [str(start)] + ['0'] * 30
        (folder / 'stat').write_text(f'{pid} ({name}) {" ".join(fields)}\n')
        (folder / 'status').write_text(f'Name:\t{name}\nUmask:\t0022\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n')
        os.symlink(exe or f'{STEAM}/ubuntu12_64/fossilize_replay', folder / 'exe')
        (folder / 'cmdline').write_bytes(b'\0'.join(w.encode() for w in command or [exe or name]) + b'\0')
        (folder / 'task').mkdir()
        for tid in threads or (pid,):
            (folder / 'task' / str(tid)).mkdir()
        return folder

    def done(self):
        cpu, io = sorted(self.cpu), sorted(self.io)
        self.cpu.clear()
        self.io.clear()
        self.assertEqual(cpu, io)  # The processors and the disk, always both.
        return cpu


class Background(Fixture):
    def test_match_and_cooling_resize_only_owned_workers_and_restore_voice_pool(self):
        steam = self.process(50, "steam", threads=[50, 51], exe=STEAM + "/ubuntu12_32/steam")
        (steam / "task/51/comm").write_text("Depot Download\n")
        (steam / "task/51/stat").write_text((steam / "stat").read_text().replace("steam", "Depot Download"))
        compiler = self.process(500, priority.NAME, threads=[500, 501])
        for tid in (500, 501):
            (compiler / f"task/{tid}/stat").write_text((compiler / "stat").read_text())
        normal, small = frozenset(range(4, 20)), frozenset(range(12, 20))
        masks = {0: set(range(20)), 50: set(range(20)), 51: set(range(20)), 500: normal, 501: normal}
        with mock.patch.object(priority.os, 'sched_getaffinity', side_effect=masks.__getitem__), \
                mock.patch.object(priority.os, 'sched_setaffinity', side_effect=masks.__setitem__), \
                mock.patch.object(priority, "shader_cpus", side_effect=lambda cpus, gaming=False: small if gaming else normal):
            self.watch.set_gaming(True)
            self.watch.look()
            self.watch.voice = True
            self.watch.look()
            self.assertEqual(len(masks[51]), 4)
            self.assertEqual(masks[500], small)
            self.watch.voice = False
            self.watch.look()
            self.assertEqual(masks[51], small)
            masks[501] = {13}  # User changed this after admission.
            for level, count in ((1, 4), (2, 2), (1, 4), (0, 8)):
                self.watch.set_pressure(level)
                self.assertEqual(masks[51], masks[500])
                self.assertEqual(len(masks[500]), count)
                self.assertTrue(masks[500] <= small)
                self.assertEqual(masks[501], {13})
                self.assertEqual(masks[50], masks[0])
            self.watch.set_gaming(False)
            self.assertEqual(masks[500], normal)
            self.assertEqual(masks[51], masks[0])

    def test_only_steam_depot_threads_yield_and_recover_with_their_original_identity(self):
        threads = {50: "steam", 51: "Depot Download", 52: "CFileWriterThre", 53: "Steam Audio",
                   54: "Depot Download", 55: "Depot Download", 56: "Depot Download"}
        masks = {tid: set(range(20)) for tid in (0, *threads, 61, 71)}
        masks[54] = {0, 1}
        for pid, uid, exe, workers in [(50, ME, STEAM + "/ubuntu12_32/steam", threads),
                                      (60, SOMEONE, STEAM + "/ubuntu12_32/steam", {61: "Depot Download"}),
                                      (70, ME, "/games/cs2", {71: "Depot Download"})]:
            folder = self.process(pid, "steam", threads=workers, uid=uid, exe=exe)
            for tid, name in workers.items():
                (folder / "task" / str(tid) / "comm").write_text(name + "\n")
                (folder / "task" / str(tid) / "stat").write_text((folder / "stat").read_text().replace("steam", name))
        with mock.patch.object(priority.os, 'sched_getaffinity', side_effect=masks.__getitem__), \
                mock.patch.object(priority.os, 'sched_setaffinity', side_effect=masks.__setitem__), \
                mock.patch.object(priority, 'shader_cpus', return_value=frozenset(range(12, 20))):
            self.watch.look()
            self.assertEqual(masks[51], masks[0])
            self.watch.set_gaming(True)
            self.watch.look()
            self.assertEqual({tid for tid, mask in masks.items() if len(mask) == 8}, {51, 52, 55, 56})
            masks[52] = {7}
            new = self.proc / "50/task/55/stat"
            new.write_text(new.read_text().replace("1000", "9999"))
            reused = self.proc / "50/task/56/stat"
            reused.write_text(reused.read_text().replace("Depot Download", "Steam Audio"))
            self.watch.look()
            self.assertEqual(masks[56], masks[0])
            self.watch.set_gaming(False)
            self.assertEqual(masks[51], masks[0])
            self.assertEqual(masks[52], {7})
            self.assertEqual(masks[54], {0, 1})
            self.assertEqual(len(masks[55]), 8)
            self.assertEqual(self.done(), [])

    def test_partial_look_catches_downloads_before_the_next_full_scan(self):
        folder = self.process(50, "steam", exe=STEAM + "/ubuntu12_32/steam")
        allowed, small = frozenset(range(20)), frozenset(range(12, 20))
        masks = {0: allowed}

        def thread(tid, name):
            task = folder / "task" / str(tid)
            task.mkdir(exist_ok=True)
            (task / "comm").write_text(name + "\n")
            (task / "stat").write_text((folder / "stat").read_text().replace("steam", name))
            masks.setdefault(tid, allowed)

        for tid in range(100, 170):
            thread(tid, "Other")
        with mock.patch.object(priority.os, "sched_getaffinity", side_effect=masks.__getitem__), \
                mock.patch.object(priority.os, "sched_setaffinity", side_effect=masks.__setitem__), \
                mock.patch.object(priority, "shader_cpus", return_value=small), \
                mock.patch.object(priority, "read", wraps=priority.read) as read:
            self.watch.set_gaming(True)
            self.watch.look(spread=True)
            self.assertFalse(any(c.args[0].endswith("/stat") for c in read.call_args_list))
            thread(200, "Depot Download")
            thread(201, "steam")  # Hasn't set its name yet.
            thread(202, "Depot Download")
            masks[202] = {0}
            read.reset_mock()
            self.watch.look({50})
            self.assertEqual((masks[200], masks[201], masks[202]), (small, allowed, {0}))
            self.assertLessEqual(sum(c.args[0].endswith("/comm") for c in read.call_args_list), 13)
            thread(201, "CFileSectionChu")
            thread(200, "Steam Audio")
            self.watch.look(set())  # A separate group still gets checked.
            self.assertEqual((masks[200], masks[201]), (allowed, small))
            thread(101, "CFileWriterThre")
            self.watch.look(spread=True)  # Catch up after missed ticks.
            self.assertEqual(masks[101], small)
            shutil.rmtree(folder / "task/101")
            self.watch.look({50})
            self.assertNotIn((50, 101), self.watch.depots)
            self.watch.set_gaming(False)
            self.assertEqual((masks[201], masks[202]), (allowed, {0}))
            self.assertFalse(self.watch.client_threads)
            self.assertFalse(self.watch.depots)

    def test_in_game_fallback_spreads_only_old_processes_and_handles_missed_ticks(self):
        for pid in range(100, 170):
            self.process(pid, 'app', exe='/usr/bin/app')
        folder = self.process(200, priority.NAME)
        self.watch.set_gaming(True)
        scan = lambda: priority.turn(self.watch, steam=lambda: True)
        scan()
        self.assertEqual(self.done(), [200])
        self.process(300, priority.NAME)
        (folder / 'task/201').mkdir()
        with mock.patch.object(self.watch, 'shader_tool', wraps=self.watch.shader_tool) as tool:
            scan()
            self.assertEqual(self.done(), [201, 300])  # known compiler and new process
            self.assertEqual([call.args[0] for call in tool.call_args_list], [200, 300])
            # A long-lived PID can exec a compiler outside the Steam cgroup.
            shutil.rmtree(self.proc / '169')
            self.process(169, priority.NAME)
            for _ in range(7):
                tool.reset_mock()
                self.watch.look({200})
                self.assertLessEqual(tool.call_count, 11)
                self.assertIn(mock.call(200), tool.call_args_list)
            self.assertEqual(self.done(), [169])
            self.assertFalse(self.watch.pending)
            scan()
            self.assertTrue(self.watch.pending)
            tool.reset_mock()
            scan()  # Delayed event loop. Finish any unchecked PIDs.
            self.assertIn(mock.call(100), tool.call_args_list)
        self.watch.set_gaming(False)
        self.assertFalse(self.watch.previous)
        self.assertFalse(self.watch.pending)

    def test_partial_look_catches_late_workers_without_forgetting_other_groups(self):
        self.process(500, priority.NAME)
        self.watch.look()
        self.assertEqual(self.done(), [500])
        self.watch.limited[500, 500] = (1000, {1, 2}, {2})
        worker = self.process(601, priority.NAME, threads=(601, 602))
        self.process(610, priority.NAME, uid=SOMEONE)
        self.process(620, 'cs2', exe='/games/cs2')
        with mock.patch.object(self.watch, 'shader_tool', wraps=self.watch.shader_tool) as tool:
            self.watch.look({620, 610, 601})
            self.assertEqual([call.args[0] for call in tool.call_args_list], [601, 610, 620])
        self.assertEqual(self.done(), [601, 602])
        (worker / 'task/603').mkdir()
        self.watch.look({601})
        self.assertEqual(self.done(), [603])
        self.assertIn((500, 500), self.watch.limited)
        self.assertIn(500, self.watch.known)
        shutil.rmtree(self.proc / '500')
        self.watch.look()
        self.assertFalse(self.watch.limited)
        self.assertEqual(set(self.watch.known), {601})

    def test_only_managed_workers_narrow_for_play_and_restore_with_same_identity(self):
        folder = self.process(500, priority.NAME, threads=(500, 501, 502))
        def thread(tid):
            stat = folder / 'task' / str(tid) / 'stat'
            stat.parent.mkdir(exist_ok=True)
            stat.write_text((folder / 'stat').read_text())
            return stat
        for tid in (500, 501, 502, 505):
            thread(tid)
        normal, small = frozenset(range(4, 20)), frozenset(range(12, 20))
        masks = {0: set(range(20)), 500: normal, 501: normal, 502: {2, 5}, 505: small}
        def pools(available, *, gaming=False):
            return small if gaming else normal
        with mock.patch.object(priority.os, 'sched_getaffinity', side_effect=masks.__getitem__), \
                mock.patch.object(priority.os, 'sched_setaffinity', side_effect=masks.__setitem__), \
                mock.patch.object(priority, 'shader_cpus', side_effect=pools):
            self.watch.look()
            self.watch.set_gaming(True)
            self.assertEqual((masks[500], masks[501], masks[502]), (small, small, {2, 5}))
            # A helper inherits the limit. One thread is reused and one mask is
            # changed by the user before the game loses focus.
            masks.update({503: small, 504: normal})
            thread(503)
            recycled = thread(504)
            self.watch.look()
            self.assertEqual(masks[504], small)
            recycled.write_text(recycled.read_text().replace('1000', '2000'))
            masks[501] = {17}
            # A second compiler process starts just before Alt+Tab. Another
            # one with a matching custom mask has no managed parent.
            for pid, parent in ((510, 500), (520, 400)):
                child = self.process(pid, priority.NAME, parent=parent, start=1500)
                (child / 'task' / str(pid) / 'stat').write_text((child / 'stat').read_text())
                masks[pid] = small
            self.watch.set_gaming(False)
            self.assertEqual((masks[500], masks[501], masks[502], masks[503], masks[504]),
                             (normal, {17}, {2, 5}, normal, small))
            self.assertEqual((masks[505], masks[510], masks[520]), (small, normal, small))
            self.assertFalse(self.watch.limited)

    def test_every_thread_of_steams_shader_processes_and_nothing_else(self):
        self.process(400, 'steam', [400, 401], exe=f'{STEAM}/ubuntu12_32/steam')
        self.process(500, 'fossilize_repla', [500, 501, 502], parent=400)
        self.process(510, 'fossilize_repla', [510, 511], parent=500)            # a helper it started
        self.process(520, 'fossilize_repla', [520], parent=500)
        self.process(600, 'fossilize_repla', [600, 601], uid=SOMEONE)            # another account's
        self.process(700, 'kate', [700], exe='/usr/bin/kate')
        self.process(710, 'fossilize_repla', [710], exe='/opt/other/fossilize_repla')  # only the name
        self.process(720, 'Game.exe', [720], exe='/usr/bin/wine64-preloader')
        self.watch.look()
        self.assertEqual(self.done(), [500, 501, 502, 510, 511, 520])
        self.assertEqual(sorted(self.watch.known), [500, 510, 520])
        self.assertEqual(self.said, ["Steam's shader processing (process 500) runs at background priority"])

    def test_nothing_is_done_twice_and_threads_started_later_are_caught(self):
        self.process(500, 'fossilize_repla', [500, 501])
        self.watch.look()
        self.assertEqual(self.done(), [500, 501])
        self.watch.look()
        self.assertEqual(self.done(), [])
        # A compiler can rename its main thread without changing executable.
        info = self.proc / '500/stat'
        info.write_text(info.read_text().replace('fossilize_repla', 'compiler'))
        (self.proc / '500/task/503').mkdir()   # A new thread,
        self.process(510, 'fossilize_repla', [510], parent=500)  # and a new helper.
        self.watch.look()
        self.assertEqual(self.done(), [503, 510])
        (self.proc / '500/task/501').rmdir()   # A thread ends: forgotten, not asked again.
        self.watch.look()
        self.assertEqual(self.done(), [])
        self.assertEqual(self.watch.known[500][1], {500, 503})
        self.assertEqual(len(self.said), 1)

    def test_a_number_given_to_another_process_is_looked_at_again(self):
        self.process(500, 'fossilize_repla', [500], start=1000)
        self.watch.look()
        self.assertEqual(self.done(), [500])
        # It ends, and its number goes to Kate: not touched, and forgotten.
        (self.proc / '500').rename(self.proc / 'gone')
        self.process(500, 'kate', [500, 504], exe='/usr/bin/kate', start=2000)
        self.watch.look()
        self.assertEqual(self.done(), [])
        self.assertNotIn(500, self.watch.known)
        # Then to the next shader run, whose threads have the same numbers as the first's.
        (self.proc / '500').rename(self.proc / 'gone-too')
        self.process(500, 'fossilize_repla', [500], start=3000)
        self.watch.look()
        self.assertEqual(self.done(), [500])
        self.assertEqual(self.watch.known[500][0], 3000)
        # Same number, a later start, never seen ending in between: looked at again all the same.
        (self.proc / '500/stat').write_text((self.proc / '500/stat').read_text().replace(' 3000 ', ' 3100 '))
        self.watch.look()
        self.assertEqual(self.done(), [500])
        self.assertEqual(len(self.said), 3)

    def test_a_process_that_ends_while_it_is_looked_at(self):
        self.process(500, 'fossilize_repla', [500, 501, 502])
        self.process(510, 'fossilize_repla', [510])
        self.process(520, 'fossilize_repla', [520])
        (self.proc / '510/stat').unlink()                    # gone before its name was read
        (self.proc / '520/exe').unlink()                     # gone before its program was
        thread_ended = ProcessLookupError(3, 'No such process')

        def processor(tid):
            if tid == 501:
                raise thread_ended                           # a thread gone before it was set
            self.cpu.append(tid)
        self.watch.processor = processor
        self.watch.look()
        self.assertEqual(sorted(self.cpu), [500, 502])
        self.assertEqual(sorted(self.io), [500, 502])
        self.assertEqual(sorted(self.watch.known), [500])
        self.assertEqual(self.watch.known[500][1], {500, 502})  # 501 not counted as done
        # The whole process gone between its name and its threads: forgotten, nothing asked.
        self.process(530, 'fossilize_repla', [530])
        os.rename(self.proc / '530/task', self.proc / '530/ended')
        self.cpu.clear()
        self.io.clear()
        self.watch.look()
        self.assertNotIn(530, self.watch.known)
        self.assertEqual(self.cpu, [])
        # And gone altogether: forgotten too.
        (self.proc / '500').rename(self.proc / 'gone')
        self.watch.look()
        self.assertEqual(self.watch.known, {})

    def test_what_the_kernel_refuses_is_said_once_and_not_asked_again(self):
        self.process(500, 'fossilize_repla', [500])

        def refuse(tid):
            raise PermissionError(1, 'Operation not permitted')
        self.watch.disk = refuse
        self.watch.look()
        self.watch.look()
        self.assertEqual(self.cpu, [500])
        self.assertEqual(self.said[-1], "Steam's shader processing (thread 500) stays as it is: "
                                        "[Errno 1] Operation not permitted")
        self.assertEqual(len(self.said), 2)

    def test_names_with_spaces_and_brackets_are_read_whole(self):
        self.process(500, 'my (odd) fossilize_repla', [500])
        self.process(510, 'fossilize_repla', [510])
        self.assertEqual(priority.process(500, self.proc), ('my (odd) fossilize_repla', 1, 1000))
        self.watch.look()
        self.assertEqual(self.done(), [510])
        self.assertIsNone(priority.process(999, self.proc))
        (self.proc / '510/stat').write_text('510 (fossilize_repla) S\n')  # cut short
        self.assertIsNone(priority.process(510, self.proc))


class WorkerRecovery(Fixture):
    def setUp(self):
        super().setUp()
        self.saved = self.proc.parent / "steam-workers.json"
        self.client = self.process(50, "steam", threads=[50, 51, 52], exe=STEAM + "/ubuntu12_32/steam")
        for tid in (51, 52):
            task = self.client / f"task/{tid}"
            (task / "comm").write_text("Depot Download\n")
            (task / "stat").write_text((self.client / "stat").read_text().replace("steam", "Depot Download"))
        self.compiler = self.process(500, priority.NAME, threads=[500, 501])
        for tid in (500, 501):
            (self.compiler / f"task/{tid}/stat").write_text((self.compiler / "stat").read_text())
        self.all = frozenset(range(20))
        self.normal = priority.shader_cpus(self.all)
        self.small = priority.shader_cpus(self.all, gaming=True)
        self.original = {0: self.all, 50: self.all, 51: self.all, 52: self.all, 500: self.normal, 501: self.normal}
        self.masks = self.original.copy()
        self.enterContext(mock.patch.object(priority.os, "sched_getaffinity", side_effect=self.masks.__getitem__))
        self.write = self.enterContext(mock.patch.object(priority.os, "sched_setaffinity",
                                                          side_effect=self.masks.__setitem__))
        self.watch = self.controller()
        self.watch.recover()

    def controller(self):
        return priority.Shaders(self.proc, uid=ME, processor=self.cpu.append, disk=self.io.append,
                                say=self.said.append, saved=self.saved)

    def start(self):
        self.watch.set_gaming(True)
        self.watch.look()
        self.assertEqual(self.masks, {**self.original, **dict.fromkeys((51, 52, 500, 501), self.small)})

    def test_records_only_changed_batches_and_recovers_both_pools_without_steam_pid(self):
        with mock.patch.object(priority, "runtime_record", wraps=priority.runtime_record) as records:
            self.start()
            self.assertEqual(records.call_count, 2)
            self.assertEqual(self.saved.stat().st_mode & 0o777, 0o600)
            self.assertEqual(len(json.loads(self.saved.read_text())), 4)
            for _ in range(10):
                self.watch.look({50, 500})
            self.assertEqual(records.call_count, 2)
        self.watch.set_pressure(2)
        self.assertEqual(len(self.masks[51]), 2)
        self.assertEqual(len(self.masks[501]), 2)
        priority.turn(self.controller(), steam=lambda: False)
        self.assertEqual(self.masks, self.original)
        self.assertFalse(self.saved.exists())

    def test_restart_mid_resize_recovers_workers_on_either_side_of_the_change(self):
        self.start()
        def interrupt(tid, mask):
            self.masks[tid] = mask
            raise RuntimeError("interrupted")
        self.write.side_effect = interrupt
        # Stop just after the first syscall, before updating the in-memory record.
        with self.assertRaises(RuntimeError):
            self.watch.set_pressure(2)
        self.assertEqual(sorted(len(self.masks[tid]) for tid in (500, 501)), [2, len(self.small)])
        self.write.side_effect = self.masks.__setitem__
        self.controller().recover()
        self.assertEqual(self.masks, self.original)
        self.assertFalse(self.saved.exists())

    def test_restore_failure_and_incomplete_scan_retry_on_next_turn(self):
        self.start()
        with mock.patch.object(priority.os, "readlink", side_effect=BlockingIOError()):
            self.watch.look()
            self.watch.set_gaming(False)
        self.assertEqual(len(self.watch.returning), 4)
        with mock.patch.object(priority.os, "sched_setaffinity", side_effect=BlockingIOError()):
            priority.turn(self.watch, steam=lambda: True)
        self.assertEqual(len(json.loads(self.saved.read_text())), 4)
        self.masks[51] = {13}
        priority.turn(self.watch, steam=lambda: True)
        self.assertEqual(self.masks, {**self.original, 51: {13}})
        self.assertFalse(self.saved.exists())

    def test_restart_ignores_changed_mask_reused_task_unrelated_exe_and_other_owner(self):
        self.start()
        self.masks[501] = {13}
        stat = self.client / "task/52/stat"
        stat.write_text(stat.read_text().replace("1000", "9999"))
        self.write.reset_mock()
        self.controller().recover()
        self.assertEqual({call.args[0] for call in self.write.call_args_list}, {51, 500})
        self.assertEqual(self.masks, {**self.original, 501: {13}, 52: self.small})
        self.watch = self.controller()
        self.watch.recover()
        self.masks.update(self.original)
        self.start()
        (self.client / "exe").unlink()
        (self.client / "exe").symlink_to("/game/cs2")
        (self.compiler / "status").write_text(f"Uid:\t{SOMEONE}\t{SOMEONE}\n")
        self.write.reset_mock()
        self.controller().recover()
        self.write.assert_not_called()
        self.assertFalse(self.saved.exists())

    def test_unavailable_or_unreadable_runtime_record_blocks_new_limits(self):
        self.saved.mkdir()
        self.watch.set_gaming(True)
        self.watch.look()
        self.write.assert_not_called()
        self.assertEqual(list(self.saved.parent.glob(".priority-*")), [])
        self.watch = self.controller()
        self.watch.recover()
        self.watch.set_gaming(True)
        self.watch.look()
        self.write.assert_not_called()
        self.saved.rmdir()
        priority.turn(self.watch, steam=lambda: True)
        self.assertEqual(self.masks[51], self.small)
        self.assertEqual(self.masks[500], self.small)

    def test_failed_cleanup_retries_without_reapplying_a_released_mask(self):
        self.start()
        with mock.patch.object(priority, "runtime_record", return_value=False):
            self.watch.set_gaming(False)
        self.assertEqual(self.masks, self.original)
        self.assertTrue(self.saved.exists())
        self.masks[51] = self.small
        self.write.reset_mock()
        priority.turn(self.watch, steam=lambda: True)
        self.write.assert_not_called()
        self.assertFalse(self.saved.exists())

    def test_inherited_mask_is_saved_even_when_the_leader_is_already_limited(self):
        self.start()
        task = self.compiler / "task/502"
        task.mkdir()
        (task / "stat").write_text((self.compiler / "stat").read_text())
        self.masks[502] = self.small
        self.watch.look({500})
        self.controller().recover()
        self.assertEqual(self.masks, {**self.original, 502: self.normal})
        self.assertFalse(self.saved.exists())

    def test_malformed_records_cannot_release_the_client_or_widen_a_custom_pool(self):
        self.masks[50] = self.masks[51] = self.small
        row = ["depot", 50, 51, 1000, sorted(self.all), sorted(self.small)]
        junk = [None, [], {}, ["other", *row[1:]], ["depot", 50, 50, *row[3:]],
                [*row[:2], -1, *row[3:]], [*row[:3], True, *row[4:]],
                [*row[:4], [1], row[5]], [*row[:5], [None]], [*row[:5], [1000000000]]]
        self.saved.write_text(json.dumps(junk))
        self.controller().recover()
        self.write.assert_not_called()
        self.assertFalse(self.saved.exists())


class OnlyWhileSteamRuns(Fixture):
    def setUp(self):
        super().setUp()
        self.pid_file = Path(self.temp.name) / 'steam.pid'

    def test_steam_is_the_process_its_pid_file_names(self):
        running = lambda: priority.steam_running(self.pid_file, self.proc, uid=ME)
        self.assertFalse(running())                                     # never started
        self.pid_file.write_text('4321\n')
        self.assertFalse(running())                                     # ended without saying so
        self.process(4321, 'steam.sh', command=['/usr/bin/bash', f'{STEAM}/steam.sh', '-silent'])
        self.assertTrue(running())
        (self.proc / '4321').rename(self.proc / 'gone')
        self.process(4321, 'steam', exe=f'{STEAM}/ubuntu12_32/steam')   # the client itself
        self.assertTrue(running())
        (self.proc / '4321').rename(self.proc / 'gone-too')
        self.process(4321, 'kate', exe='/usr/bin/kate')                 # its number given to another
        self.assertFalse(running())
        self.pid_file.write_text('4322\n')
        self.process(4322, 'steam', exe=f'{STEAM}/ubuntu12_32/steam', uid=SOMEONE)  # someone else's
        self.assertFalse(running())
        for junk in ('', 'steam\n', '-1\n'):
            self.pid_file.write_text(junk)
            self.assertFalse(running())

    def test_without_steam_it_sleeps_and_looks_at_nothing(self):
        self.process(500, 'fossilize_repla', [500])
        self.watch.known[1] = (5, {1})
        with mock.patch.object(self.watch, 'look', side_effect=AssertionError('looked')):
            self.assertEqual(priority.turn(self.watch, steam=lambda: False), priority.REST)
        self.assertEqual(self.watch.known, {})  # What Steam ran is over.
        self.assertEqual(self.cpu, [])
        self.assertEqual(priority.turn(self.watch, steam=lambda: True), priority.LOOK)
        self.assertEqual(self.done(), [500])
        self.assertEqual((priority.LOOK, priority.REST), (2, 5))

    def test_flatpak_steam_uses_the_host_scope_and_only_reads_matching_process_stats(self):
        apps = Path(self.temp.name) / "app.slice"
        def scope(app, instance):
            folder = apps / f"app-flatpak-{app}-{instance}.scope"
            folder.mkdir(parents=True)
            events = folder / "cgroup.events"
            events.write_text("populated 1\nfrozen 0\n")
            return events
        scope("com.valvesoftware.SteamLink", 1)
        steam = scope("com.valvesoftware.Steam", 2)
        steam.unlink()
        self.assertFalse(priority.flatpak_steam(apps))
        live = scope("com.valvesoftware.Steam", 3)
        self.process(100, 'steam', exe='/app/bin/steam')
        self.process(200, 'fossilize_repla', exe='/app/bin/not_fossilize_replay')
        self.process(300, 'fossilize_repla', exe='/app/bin/fossilize_replay (deleted)')
        with mock.patch.object(priority, "process", wraps=priority.process) as stats:
            self.assertEqual(priority.turn(self.watch, steam=lambda: False, apps=apps), priority.LOOK)
            self.assertEqual([call.args[0] for call in stats.call_args_list], [300])
        self.assertEqual(self.done(), [300])
        live.write_text("populated 0\nfrozen 0\n")
        self.assertEqual(priority.turn(self.watch, steam=lambda: False, apps=apps), priority.REST)
        self.assertFalse(self.watch.known)



class Kernel(unittest.TestCase):
    def test_playing_reserves_whole_sibling_pairs_on_a_hybrid_cpu(self):
        with tempfile.TemporaryDirectory() as folder:
            topology = Path(folder)
            for cpu in range(20):
                group = topology / f'cpu{cpu}/topology'
                group.mkdir(parents=True)
                (group / 'thread_siblings_list').write_text(str(cpu // 2 if cpu < 12 else cpu))
            cpus = frozenset(range(20))
            self.assertEqual(priority.shader_cpus(cpus, topology), set(range(4, 20)))
            self.assertEqual(priority.shader_cpus(cpus, topology, gaming=True), set(range(12, 20)))
            for n in range(1, 21):
                pool = frozenset(range(n))
                self.assertTrue(priority.shader_cpus(pool, topology, gaming=True))
                self.assertLessEqual(priority.shader_cpus(pool, topology, gaming=True),
                                     priority.shader_cpus(pool, topology))

    def test_shader_workers_leave_whole_cores_free_on_smt_and_hybrid_cpus(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for cpu in range(20):
                path = root / f"cpu{cpu}/topology/thread_siblings_list"
                path.parent.mkdir(parents=True)
                path.write_text(f"{cpu // 2 * 2}-{cpu // 2 * 2 + 1}" if cpu < 12 else str(cpu))
            self.assertEqual(priority.shader_cpus(frozenset(range(20)), root), set(range(4, 20)))
            for count, remaining in [(1, 1), (2, 2), (3, 2), (4, 3), (8, 6), (16, 13)]:
                self.assertEqual(len(priority.shader_cpus(frozenset(range(count)), root)), remaining)
            self.assertEqual(priority.shader_cpus(frozenset([3, 6, 8, 11]), root / "gone"), {6, 8, 11})

    def test_shader_helpers_never_narrow_an_inherited_or_custom_mask_twice(self):
        all_cpus = set(range(8))
        for mask in (all_cpus, {2, 3}, set(range(1, 8))):
            with mock.patch.object(priority.os, 'getpriority', return_value=0), \
                    mock.patch.object(priority.os, 'setpriority'), \
                    mock.patch.object(priority.os, 'sched_getaffinity', side_effect=[all_cpus, mask]), \
                    mock.patch.object(priority.os, 'sched_setaffinity') as setmask:
                priority.background_processor(4242)
                if mask == all_cpus:
                    self.assertEqual(setmask.call_args.args[0], 4242)
                    self.assertEqual(len(setmask.call_args.args[1]), 6)
                else:
                    setmask.assert_not_called()

    def test_the_processor_and_the_disk_are_asked_for_one_thread_each(self):
        for current, expected in ((0, 5), (5, 5), (12, 12)):
            with self.subTest(current=current), mock.patch.object(priority.os, 'getpriority', return_value=current), \
                    mock.patch.object(priority.os, 'setpriority') as setpriority, \
                    mock.patch.object(priority.os, 'sched_getaffinity', side_effect=PermissionError):
                priority.background_processor(4242)
                setpriority.assert_called_once_with(os.PRIO_PROCESS, 4242, expected)
        libc = mock.Mock()
        libc.syscall.return_value = 0
        with mock.patch.object(priority, 'libc', return_value=libc), mock.patch.object(priority, 'IOPRIO_SET', 251):
            priority.background_disk(4242)
            self.assertEqual([a.value for a in libc.syscall.call_args.args], [251, 1, 4242, (2 << 13) | 7])
            libc.syscall.return_value = -1
            with mock.patch.object(priority.ctypes, 'get_errno', return_value=3), \
                    self.assertRaises(ProcessLookupError):
                priority.background_disk(4242)
        with mock.patch.object(priority, 'IOPRIO_SET', None), \
                mock.patch.object(priority, 'libc', side_effect=AssertionError('asked')):
            priority.background_disk(4242)  # Elsewhere than x86-64 and Arm: the processors alone.
        if os.uname().machine == 'x86_64':
            self.assertEqual(priority.IOPRIO_SET, 251)


STEAM_UNIT, CHROMIUM, ZEN = 'app-steam@autostart.service', 'app-flatpak-org.chromium.Chromium-4242.scope', 'app-zen-7.scope'


class Systemd:
    """systemctl --user, pretend: each unit's weights as `show` prints them."""

    def __init__(self):
        self.units, self.calls = {}, []

    def __call__(self, *args):
        self.calls.append(args)
        if args[0] == 'show':
            names = args[args.index('--') + 1:]
            return '\n\n'.join(f'Id={n}\n' + '\n'.join(f'{k}={self.units.get(n, {}).get(k, "[not set]")}'
                                                         for k in ('CPUWeight', 'IOWeight')) for n in names) + '\n'
        if args[:2] == ('set-property', '--runtime') and args[2] in self.units:
            for setting in args[3:]:
                key, _, value = setting.partition('=')
                self.units[args[2]][key] = value or '[not set]'
            return ''
        return None

    def sets(self):
        found = [c[2:] for c in self.calls if c[0] == 'set-property']
        self.calls.clear()
        return found


class GamesFirstFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.apps, self.proc, self.saved = base / 'cgroup/app.slice', base / 'proc', base / 'run/monet/priority.json'
        self.apps.mkdir(parents=True)
        self.proc.mkdir()
        self.systemd, self.said, self.playing = Systemd(), [], (set(), set())
        self.first = self.games_first()
        self.unit(STEAM_UNIT, {40: 'steam', 41: 'reaper', 42: 'REPO.exe'}, game=(41, 42))
        self.unit(CHROMIUM, {10: 'chromium', 11: 'chromium'})
        self.unit(ZEN, {30: 'zen'})

    def games_first(self):
        return priority.GamesFirst(rest, apps=self.apps, proc=self.proc, run=self.systemd, saved=self.saved,
                                   playing=lambda: self.playing, say=self.said.append)

    def unit(self, name, processes, game=(), weights=None):
        folder = self.apps / name
        folder.mkdir()
        (folder / 'cgroup.procs').write_text(''.join(f'{p}\n' for p in processes))
        for pid, comm in processes.items():
            (self.proc / str(pid)).mkdir()
            (self.proc / str(pid) / 'cgroup').write_text(f'0::/user.slice/user-1000.slice/user@1000.service/app.slice/{name}\n')
            (self.proc / str(pid) / 'comm').write_text(comm + '\n')
            (self.proc / str(pid) / 'environ').write_bytes(b'HOME=/home/me\0' + (b'SteamAppId=3241660\0' if pid in game else b''))
        self.systemd.units[name] = dict(weights or {})

    def front(self, now, active=0, full=()):
        return self.first.report(json.dumps({'active': active, 'full': list(full)}), now)

    def lowered(self, *names):
        return [(n, f'CPUWeight={priority.SHARE}', f'IOWeight={priority.SHARE}') for n in names]


class GamesFirst(GamesFirstFixture):
    def test_arrivals_only_recheck_an_actual_new_app_in_the_same_game(self):
        first = self.first
        arrived = 'app-import.scope'
        self.front(0, active=42)
        first.step(priority.SETTLE)
        first.playing = mock.Mock(return_value=({85}, set()))
        self.unit('app-discord-2.scope', {82: 'discord'})
        self.unit('app-kwin-3.scope', {83: 'kwin'})
        first.arrivals(rest.units(self.apps))
        first.playing.assert_not_called()
        self.unit(arrived, {85: 'browser'})
        first.arrivals(rest.units(self.apps))
        self.assertNotIn(arrived, first.lowered)
        first.arrivals(rest.units(self.apps))
        first.playing.assert_called_once()
        # A new group with the same unit name is a new arrival.
        (self.apps / arrived).rename(self.apps / 'expired')
        self.unit(arrived, {86: 'import'})
        first.arrivals(rest.units(self.apps))
        self.assertIn(arrived, first.lowered)
        self.assertEqual(first.playing.call_count, 2)
        # A late event must not give new apps lower priority after the game exits.
        (self.proc / '42/comm').unlink()
        self.unit('app-late.scope', {87: 'late'})
        first.arrivals(rest.units(self.apps))
        self.assertNotIn('app-late.scope', first.lowered)
        self.assertEqual(first.playing.call_count, 2)
        self.front(7, active=30)
        self.assertFalse(first.background)

    def test_gpu_probe_discards_late_answers_and_stops_after_success(self):
        stat = self.proc / "42/stat"
        fields = ["S", "40"] + ["0"] * 17
        stat.write_text(f'42 (cs2) {" ".join(fields)} 100\n')
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        self.assertTrue(self.first.cs2)
        def gone(_):
            stat.write_text(f'42 (cs2) {" ".join(fields)} 200\n')
            return "Old GPU"
        probe = priority.GameGraphics(gone)
        probe.check(self.first)
        probe.thread.join(1)
        self.assertFalse(probe.label)
        self.first.step(5)
        probe.measure = mock.Mock(return_value="Intel Graphics")
        probe.check(self.first)
        probe.thread.join(1)
        probe.check(self.first)
        probe.measure.assert_called_once_with(42)
        self.assertEqual(probe.label, "Intel Graphics")

    def test_slow_launch_and_focus_events_do_not_exhaust_gpu_checks(self):
        fields = ["S", "40"] + ["0"] * 17
        (self.proc / "42/stat").write_text(f'42 (cs2) {" ".join(fields)} 100\n')
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        calls = []

        def delayed(pid):
            calls.append(now)
            return "Intel Graphics" if now >= 9 else None

        probe = priority.GameGraphics(delayed, clock=lambda: now)
        for now in range(2, 132):
            for _ in range(3):  # Steam timer, focus report and a recheck at the same time.
                probe.check(self.first)
                probe.thread.join(1)
        self.assertEqual(probe.label, "Intel Graphics")
        self.assertLessEqual(calls[-1], 16)
        self.assertEqual(len(calls), len(set(calls)))
        self.assertEqual(sum(t >= 9 for t in calls), 1)

    def test_gpu_sampling_stays_bounded_without_a_result(self):
        fields = ["S", "40"] + ["0"] * 17
        (self.proc / "42/stat").write_text(f'42 (cs2) {" ".join(fields)} 100\n')
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        for reading in (None, ""):
            samples = []
            probe = priority.GameGraphics(lambda pid: samples.append(now) or reading, clock=lambda: now)
            for now in range(2, 601, 2):
                probe.check(self.first)
                probe.thread.join(1)
            self.assertFalse(probe.label)
            if reading is None:
                self.assertGreaterEqual(samples[-1], 90)
                self.assertLessEqual(len(samples), 10)
            else:
                self.assertGreaterEqual(samples[-1], 20)
                self.assertEqual(len(samples), 3)
            self.assertLess(samples[-1], 180)

    def test_overlapping_games_never_share_a_gpu_label(self):
        self.unit("app-other.scope", {43: "other"}, game=(43,))
        for pid in (42, 43):
            fields = ["S", "40"] + ["0"] * 17
            (self.proc / f"{pid}/stat").write_text(f'{pid} (game) {" ".join(fields)} 100\n')
        probe = priority.GameGraphics(lambda pid: f"Card for {pid}")
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        probe.check(self.first)
        probe.thread.join(1)
        self.assertEqual(probe.label, "Card for 42")
        self.front(4, active=42, full=[43])
        probe.check(self.first)
        self.assertFalse(probe.for_game(self.first))
        self.front(5, active=43)
        probe.check(self.first)
        probe.thread.join(1)
        self.assertEqual(probe.for_game(self.first), "Card for 43")

    def test_silent_voice_chat_survives_focus_changes_and_crash(self):
        name = "app-flatpak-com.discordapp.Discord-8.scope"
        self.unit(name, {20: 'Discord'})
        cpu, io = (self.apps / name / key for key in ("cpu.weight", "io.weight"))
        cpu.write_text("100\n")
        io.write_text("default 100\n")
        self.assertTrue(self.first.protect_voice())
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        self.first.observe(priority.Shaders(self.proc), None)
        self.assertIn("voice", self.first.session)
        self.assertNotIn(name, self.first.lowered)
        self.front(5, active=20)
        self.assertEqual(cpu.read_text(), "250\n")
        self.assertEqual(io.read_text(), "default 250\n")
        cpu.write_text("375\n")
        self.games_first().recover()
        self.assertEqual(cpu.read_text(), "375\n")
        self.assertEqual(io.read_text(), "default 100\n")
        self.assertFalse(self.saved.exists())

    def test_voice_weights_respect_user_policy_and_unrelated_apps(self):
        name = "app-dev.vencord.Vesktop@autostart.service"
        self.unit(name, {70: "vesktop"})
        folder = self.apps / name
        (folder / "cpu.weight").write_text("175\n")
        (folder / "io.weight").write_text("default 100\n8:0 40\n")
        self.assertTrue(self.first.protect_voice())
        self.assertFalse(self.first.voices)
        self.assertFalse(priority.budget_app("app-flatpak-dev.vencord.Vesktop-4.scope"))
        self.assertFalse(priority.voice_app("app-discordance-42.scope"))
        self.assertFalse(priority.voice_app("app-discord/../other.scope"))
        self.assertFalse(self.saved.exists())

    def test_audio_watch_follows_focus_and_does_not_lower_on_an_incomplete_read(self):
        audio = self.first.audio = mock.Mock()
        audio.current.return_value = ({10}, set())
        self.front(0, active=42)
        audio.current.assert_not_called()
        self.first.step(priority.SETTLE)
        audio.current.assert_called_once_with(self.first.playing, self.first.resume_lower)
        self.assertEqual(self.systemd.sets(), self.lowered(ZEN))
        audio.current.return_value = None
        self.first.step(12)
        self.assertEqual(self.systemd.sets(), [])  # No churn during a routine refresh.
        self.first.resume_lower(None)
        self.assertEqual(self.systemd.sets(), [(ZEN, 'CPUWeight=', 'IOWeight=')])
        self.front(13, active=40)
        audio.stop.assert_called_once()
        self.assertFalse(self.first.lowered)

    def test_last_game_keeps_only_observed_actions_and_resets_on_pid_reuse(self):
        stat = self.proc / "42/stat"
        def game(start):
            fields = ["S", "40"] + ["0"] * 17 + [str(start)] + ["0"] * 30
            stat.write_text(f'42 (cs2) {" ".join(fields)}\n')
        game(701)
        shaders = priority.Shaders(self.proc)
        power = priority.GamePower()
        self.front(0, active=42)
        self.first.observe(shaders, power)
        self.assertFalse(self.first.session)
        self.first.step(priority.SETTLE)
        self.first.observe(shaders, power)
        self.assertEqual(self.first.session, {"tracked"})  # No confirmed power hold yet.
        power.set_hold(("service", 17))
        shaders.depots[51, 52] = (1, {0, 1}, {0})
        self.first.observe(shaders, power)
        self.front(4, active=30)
        shaders.limited[100, 100] = (1, {0, 1}, {0})
        self.first.observe(shaders, power)
        self.assertEqual(self.first.session, {"tracked", "boost", "downloads"})
        self.front(5, active=42)
        self.first.step(5 + priority.SETTLE)
        self.first.observe(shaders, power)
        self.assertEqual(self.first.session, {"tracked", "boost", "downloads", "shaders"})
        self.assertNotIn("tracked", self.saved.read_text())
        game(702)
        self.first.step(10)
        self.assertEqual(self.first.session, {"tracked"})

    def test_only_the_same_game_can_request_power_early_on_return(self):
        def cs2(start):
            fields = ['S', '40'] + ['0'] * 17 + [str(start)] + ['0'] * 30
            (self.proc / '42/stat').write_text(f'42 (cs2) {" ".join(fields)}\n')
            (self.proc / '42/comm').write_text('cs2\n')
            (self.proc / '42/environ').write_bytes(b'SteamAppId=730\0')
        cs2(123)
        self.front(0, active=42)
        self.assertFalse(self.first.boost)
        self.front(1, active=30)
        self.front(2, active=42)
        self.assertFalse(self.first.boost)  # Passing through never qualifies.
        self.first.step(2 + priority.SETTLE)
        self.assertTrue(self.first.boost)
        self.front(5, active=40)
        self.assertFalse(self.first.boost)  # Steam's library.
        self.assertEqual(self.front(6, active=42), priority.SETTLE)
        self.assertTrue(self.first.boost)
        self.assertFalse(self.first.gaming)
        self.assertFalse(self.first.lowered)
        self.front(7, active=30)
        self.assertFalse(self.first.boost)
        cs2(456)  # Same scope, recycled PID.
        self.front(8, active=42)
        self.assertFalse(self.first.boost)
        self.front(9, active=30)
        (self.proc / '42/stat').unlink()
        self.front(10, active=42)
        self.assertFalse(self.first.boost)

    def test_fast_shader_checks_cover_separate_steam_scopes_and_nested_games(self):
        client = 'app-flatpak-com.valvesoftware.Steam-123.scope'
        title = 'app-game-730.scope'
        self.unit(client, {60: 'steam'})
        self.unit('app-flatpak-com.valvesoftware.SteamLink-42.scope', {61: 'steamlink'})
        self.unit(title, {70: 'cs2'}, game=(70,))
        nested = self.apps / client / 'runtime'
        nested.mkdir()
        (nested / 'cgroup.procs').write_text('71\n72\n')
        self.front(0, active=70)
        groups = self.first.shader_groups()
        self.assertEqual({group.name for group in groups}, {STEAM_UNIT, client, title})
        self.assertEqual(set().union(*(rest.pids_of(group) for group in groups)), {40, 41, 42, 60, 70, 71, 72})

    def test_a_game_in_front_has_the_others_give_way_after_a_moment_and_back_after(self):
        self.assertEqual(self.front(0, active=42), priority.SETTLE)  # Alt+Tab may only pass by.
        self.assertFalse(self.first.gaming)
        self.assertEqual(self.systemd.calls, [])
        self.assertEqual(self.first.step(priority.SETTLE), priority.RECHECK)
        self.assertTrue(self.first.gaming)
        self.assertEqual(self.systemd.sets(), self.lowered(CHROMIUM, ZEN))  # Never Steam's: the game is in it.
        self.assertEqual(self.systemd.units[CHROMIUM], {'CPUWeight': '20', 'IOWeight': '20'})
        self.assertTrue(self.saved.exists())
        # Zen to the front: everything back at once, as it was.
        self.assertIsNone(self.front(5, active=30))
        self.assertFalse(self.first.gaming)
        self.assertEqual(sorted(self.systemd.sets()), [(CHROMIUM, 'CPUWeight=', 'IOWeight='), (ZEN, 'CPUWeight=', 'IOWeight=')])
        self.assertEqual(self.systemd.units[ZEN], {'CPUWeight': '[not set]', 'IOWeight': '[not set]'})
        self.assertFalse(self.saved.exists())
        self.assertIsNone(self.front(6, active=30))
        self.assertEqual(self.systemd.calls, [])  # Nothing to put back twice.
        # And back in the game: another moment first.
        self.assertEqual(self.front(10, active=42), priority.SETTLE)
        self.assertEqual(self.systemd.calls, [])

    def test_a_game_full_screen_on_another_screen_counts_until_it_quits(self):
        self.front(0, active=30, full=[42])
        self.first.step(priority.SETTLE)
        self.assertEqual(self.systemd.sets(), self.lowered(CHROMIUM))  # Zen is the one in front.
        self.assertEqual(self.first.step(priority.SETTLE + priority.RECHECK), priority.RECHECK)
        self.assertEqual(self.systemd.calls, [])  # Looked at again: nothing new to do.
        # The game quits; its window's process is gone before KWin says so.
        (self.apps / STEAM_UNIT / 'cgroup.procs').write_text('40\n')
        self.assertIsNone(self.first.step(30))
        self.assertEqual(self.systemd.sets(), [(CHROMIUM, 'CPUWeight=', 'IOWeight=')])

    def test_who_never_gives_way(self):
        self.unit('app-com.discordapp.Discord-1.scope', {20: 'Discord'})                        # in a call
        self.unit('app-flatpak-com.spotify.Client-2.scope', {50: 'spotify'})                     # playing music
        self.unit('app-polkit\\x2dkde\\x2dauthentication\\x2dagent\\x2d1@autostart.service', {60: 'polkit-kde'})
        self.unit('app-org.kde.plasma\\x2dbrowser\\x2dintegration\\x2dhost-3.scope', {61: 'host'})
        self.unit('app-xdg\\x2duser\\x2ddirs@autostart.service', {62: 'xdg-user-dirs'})
        self.unit('monet-backup.service', {63: 'monet-quick'})                                     # Monet's own
        self.unit('app-gone-4.scope', {})                                                         # nothing left in it
        self.unit('app-quiet-5.scope', {64: 'calm'}, weights={'CPUWeight': '10', 'IOWeight': 'idle'})  # lower already
        self.unit('app-half-6.scope', {65: 'half'}, weights={'CPUWeight': '10', 'IOWeight': '80'})
        self.playing = ({20}, {'com.spotify.Client'})
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        self.assertEqual(sorted(self.systemd.sets()), sorted(self.lowered(CHROMIUM, ZEN) + [('app-half-6.scope', 'IOWeight=20')]))
        self.first.restore()
        self.assertEqual(sorted(self.systemd.sets()), sorted([('app-half-6.scope', 'IOWeight=80'),
                                                              (CHROMIUM, 'CPUWeight=', 'IOWeight='), (ZEN, 'CPUWeight=', 'IOWeight=')]))
        self.assertEqual(self.systemd.units['app-half-6.scope'], {'CPUWeight': '10', 'IOWeight': '80'})

    def test_apps_that_start_end_or_make_a_sound_while_the_game_is_in_front(self):
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        self.systemd.sets()
        self.unit('app-player-8.scope', {80: 'Player'})  # started
        shutil.rmtree(self.apps / ZEN)                     # closed
        del self.systemd.units[ZEN]
        self.first.step(12)
        self.assertEqual(self.systemd.sets(), self.lowered('app-player-8.scope'))
        self.assertNotIn(ZEN, self.first.lowered)
        self.playing = ({80}, set())  # music begins: back at once
        self.first.step(22)
        self.assertEqual(self.systemd.sets(), [('app-player-8.scope', 'CPUWeight=', 'IOWeight=')])
        self.first.restore()
        self.assertEqual(self.systemd.sets(), [(CHROMIUM, 'CPUWeight=', 'IOWeight=')])

    def test_steam_gives_way_to_a_game_of_its_own_unit(self):
        self.unit('app-net.lutris.Lutris-9.scope', {90: 'lutris', 91: 'wineserver', 92: 'Game.exe'})
        self.front(0, active=92)
        self.first.step(priority.SETTLE)
        self.assertIn(self.lowered(STEAM_UNIT)[0], self.systemd.sets())  # Steam's, with no game in front in it.
        # Returning to the library must release the boost, even if the
        # minimized game is still in Steam's unit.
        self.front(5, active=40, full=[])
        self.assertFalse(self.first.gaming)
        self.assertFalse(self.first.games())

    def test_library_and_compiler_never_borrow_a_minimized_games_priority(self):
        for launcher in ('steam', 'steamwebhelper', 'fossilize_repla', 'lutris', 'heroic', 'bottles'):
            (self.proc / '40/comm').write_text(launcher)
            self.assertIsNone(self.front(0, active=40))
            self.assertFalse(self.first.gaming)
            self.assertEqual(self.front(1, active=40, full=[42]), priority.SETTLE)
            self.first.step(1 + priority.SETTLE)
            self.assertTrue(self.first.gaming)
            self.assertIsNone(self.front(5, active=40))
            self.assertFalse(self.first.gaming)

    def test_application_bottle_releases_game_boost_but_keeps_memory_protection(self):
        unit = 'app-flatpak-com.usebottles.bottles-42.scope'
        self.unit(unit, {90: 'bottles-cli', 91: 'wineserver', 92: 'CrBrowserMain'})
        home = self.proc.parent
        prefix = home / '.var/app/com.usebottles.bottles/data/bottles/bottles/CAD'
        prefix.mkdir(parents=True)
        config = prefix / 'bottle.yml'
        config.write_text('Environment: Application\n')
        (self.proc / '91/environ').write_bytes(b'BOTTLE=CAD\0WINEPREFIX=' + os.fsencode(prefix) + b'\0')
        with mock.patch.object(Path, 'home', return_value=home):
            self.front(0, active=42)
            self.first.step(priority.SETTLE)
            self.assertTrue(self.first.boost)
            self.assertIsNone(self.front(4, active=92))
            self.assertFalse(self.first.boost)
            self.assertFalse(self.first.lowered)
            self.assertTrue(rest.game_running([91], self.proc))
            (self.proc / '92/environ').write_bytes(b'MONET_GAME=1\0')
            self.assertEqual(self.front(6, active=92), priority.SETTLE)
            (self.proc / '92/environ').write_bytes(b'')
            config.write_text('Environment: Gaming\n')
            self.assertEqual(self.first.games(), {unit: 92})
            config.unlink()
            os.mkfifo(config)
            self.assertEqual(self.first.games(), {unit: 92})

    def test_direct_game_does_not_read_other_process_environments(self):
        with mock.patch.object(rest, 'game_running', side_effect=AssertionError('unnecessary unit scan')):
            self.assertEqual(self.front(0, active=42), priority.SETTLE)
            self.first.step(priority.SETTLE)
        self.assertTrue(self.first.gaming)

    def test_live_custom_weights_win_on_focus_change_and_recovery(self):
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        self.systemd.units[CHROMIUM]["CPUWeight"] = "75"
        self.playing = ({10}, set())
        self.first.release_audio(self.playing)
        self.assertEqual(self.systemd.units[CHROMIUM], {"CPUWeight": "75", "IOWeight": "[not set]"})
        self.systemd.units[ZEN]["IOWeight"] = "300"
        self.games_first().recover()
        self.assertEqual(self.systemd.units[ZEN], {"CPUWeight": "[not set]", "IOWeight": "300"})
        self.assertFalse(self.saved.exists())

    def test_fresh_group_reusing_a_name_is_not_restored(self):
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        folder = self.apps / CHROMIUM
        folder.rename(self.apps / 'old-group')
        folder.mkdir()
        self.systemd.sets()
        self.games_first().recover()
        self.assertEqual(self.systemd.sets(), [(ZEN, "CPUWeight=", "IOWeight=")])
        self.assertFalse(self.saved.exists())

    def test_interrupted_weight_batch_restores_only_completed_changes(self):
        self.front(0, active=42)
        change = self.first.set_weights
        def interrupt(name, values):
            if name == ZEN:
                raise InterruptedError()
            return change(name, values)
        with mock.patch.object(self.first, 'set_weights', side_effect=interrupt), self.assertRaises(InterruptedError):
            self.first.step(priority.SETTLE)
        self.assertEqual(self.systemd.sets(), self.lowered(CHROMIUM))
        self.games_first().recover()
        self.assertEqual(self.systemd.sets(), [(CHROMIUM, 'CPUWeight=', 'IOWeight=')])
        self.assertFalse(self.saved.exists())

    def test_no_weight_changes_without_a_recovery_record(self):
        self.front(0, active=42)
        with mock.patch.object(self.first, 'keep', return_value=False):
            self.first.step(priority.SETTLE)
        self.assertEqual(self.systemd.sets(), [])
        self.assertFalse(self.first.lowered)

    def test_existing_voice_check_retries_failed_restores_after_leaving_game(self):
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        self.systemd.sets()
        with mock.patch.object(self.first, 'set_weights', return_value=False):
            self.front(4, active=10)
        self.assertTrue(self.saved.exists())
        self.systemd.units[ZEN]["IOWeight"] = "51"
        self.first.protect_voice()
        self.first.protect_voice()
        self.assertEqual(self.systemd.sets(), [(CHROMIUM, 'CPUWeight=', 'IOWeight='), (ZEN, 'CPUWeight=')])
        self.assertFalse(self.saved.exists())

    def test_kernel_overrides_survive_even_if_only_one_controller_is_available(self):
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        self.systemd.sets()
        for name in (CHROMIUM, ZEN):
            (self.apps / name / "cpu.weight").write_text("110\n")
        (self.apps / ZEN / "io.weight").write_text("default 20\n8:0 40\n")
        self.first.restore()
        self.assertEqual(self.systemd.sets(), [(CHROMIUM, 'IOWeight='), (ZEN, 'IOWeight=')])
        self.assertFalse(self.saved.exists())

    def test_incomplete_weight_reports_and_invalid_group_receipts_do_not_trigger_writes(self):
        for value in ("", "IOWeight=unknown"):
            self.first.run = mock.Mock(return_value=f"Id={ZEN}\nCPUWeight=125\n{value}\n")
            self.assertEqual(self.first.weights([ZEN]), {})
        self.saved.parent.mkdir(parents=True)
        for groups in (None, {}, {ZEN: False}, {ZEN: 12}):
            self.saved.write_text(json.dumps({ZEN: {"CPUWeight": "85"}, "weight-groups": groups}))
            self.games_first().recover()
            self.assertFalse(self.saved.exists())
            self.assertEqual(self.systemd.calls, [])

    def test_session_manager_uses_runtime_weights_for_scopes_and_services(self):
        try:
            from gi.repository import GLib
        except ImportError:
            self.skipTest("PyGObject unavailable")
        manager = self.first.manager = priority.UserWeights()
        names = [CHROMIUM, STEAM_UNIT]
        rows = [(n, "", "loaded", "active", "running", "", f"/unit{i}", 0, "", "/") for i, n in enumerate(names)]
        replies = [GLib.Variant("(a(ssssssouso))", (rows,))]
        replies.extend(GLib.Variant("(v)", (GLib.Variant("t", v),)) for v in (0, manager.UNSET, 80, 60))
        replies.append(GLib.Variant("()", ()))
        with mock.patch.object(manager, "call", side_effect=replies) as call:
            self.assertEqual(self.first.weights(names), {
                CHROMIUM: {"CPUWeight": "idle", "IOWeight": ""},
                STEAM_UNIT: {"CPUWeight": "80", "IOWeight": "60"}})
            self.assertTrue(self.first.set_weights(CHROMIUM, {"CPUWeight": "70", "IOWeight": ""}))
        self.assertEqual(self.systemd.calls, [])
        self.assertEqual(call.call_args_list[0].args[1].unpack(), (names,))
        self.assertEqual([(c.args[1].unpack(), c.args[3]) for c in call.call_args_list[1:-1]],
                         [((manager.SERVICE + kind, key), f"/unit{i}")
                          for i, kind in enumerate((".Scope", ".Service")) for key in priority.WEIGHTS])
        method, parameters, reply = call.call_args.args
        self.assertEqual((method, parameters.get_type_string(), reply), ("SetUnitProperties", "(sba(sv))", "()"))
        self.assertEqual(parameters.unpack(), (CHROMIUM, True, [("CPUWeight", 70), ("IOWeight", manager.UNSET)]))

    def test_manager_error_uses_systemctl_for_read_and_write(self):
        try:
            from gi.repository import GLib
        except ImportError:
            self.skipTest("PyGObject unavailable")
        manager = self.first.manager = priority.UserWeights()
        with mock.patch.object(manager, "call", side_effect=GLib.Error("unavailable")):
            self.assertEqual(self.first.weights([ZEN]), {ZEN: {"CPUWeight": "", "IOWeight": ""}})
            self.assertTrue(self.first.set_weights(ZEN, {"IOWeight": "95"}))
        self.assertEqual(self.systemd.sets(), [(ZEN, "IOWeight=95")])

    def test_a_stop_or_a_crash_puts_everything_back(self):
        self.systemd.units[ZEN] = {'CPUWeight': '50'}
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        self.systemd.sets()
        self.assertEqual(json.loads(self.saved.read_text())[ZEN], {'CPUWeight': '50', 'IOWeight': ''})
        # Crashed: the next start finds what was lowered and puts it back.
        after = self.games_first()
        after.recover()
        self.assertEqual(sorted(self.systemd.sets()), [(CHROMIUM, 'CPUWeight=', 'IOWeight='), (ZEN, 'CPUWeight=50', 'IOWeight=')])
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.systemd.units[ZEN], {'CPUWeight': '50', 'IOWeight': '[not set]'})
        # Nothing to put back, or a note that isn't one: nothing asked.
        for text in ('', 'not json', '[1, 2]', json.dumps({'-x.service': {'CPUWeight': '5'}, '../x': {}, ZEN: 'no'})):
            self.saved.parent.mkdir(parents=True, exist_ok=True)
            self.saved.write_text(text)
            self.games_first().recover()
            self.assertEqual(self.systemd.calls, [], text)
            self.assertFalse(self.saved.exists(), text)

    def test_kwins_word_and_systemds(self):
        for text in ('', 'nonsense', '[]', '{"active": "42"}', '{"active": 42.0, "full": 7}', '{"full": ["x", -1, 0]}'):
            self.first.report(text, 0)
            self.assertEqual(self.first.front, [], text)
        self.first.report('{"active": 30, "full": [42, 0]}', 0)
        self.assertEqual(self.first.front, [30, 42])
        self.assertEqual([priority.weight(t) for t in ('[not set]', '18446744073709551615', 'idle', '50', ' 100\n', '0', None)],
                         ['', '', 'idle', '50', '100', '', ''])
        self.assertTrue(priority.unit_name('app-polkit\\x2dkde@autostart.service'))
        for bad in ('-.slice', '--runtime.service', 'a b.scope', 'x/../y.scope', 'app.slice', ''):
            self.assertFalse(priority.unit_name(bad), bad)


class BackgroundBudget(GamesFirstFixture):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(priority.os, 'sched_getaffinity', return_value=set(range(20)))
        self.affinity = patcher.start()
        self.addCleanup(patcher.stop)
        self.max = self.apps / CHROMIUM / 'cpu.max'
        self.max.write_text('max 100000\n')
        self.thermal = self.proc / 'package_throttle_total_time_ms'
        sensor = mock.patch.object(priority, 'THROTTLE_TIME', self.thermal)
        sensor.start()
        self.addCleanup(sensor.stop)
        self.usage(0)

    def usage(self, seconds, name=CHROMIUM):
        (self.apps / name / 'cpu.stat').write_text(f'usage_usec {int(seconds * 1e6)}\n')

    def start(self):
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        self.first.sample(2)

    def busy(self):
        self.start()
        self.usage(16)
        self.first.sample(4)
        self.assertEqual(self.max.read_text().strip(), '20000 5000')

    def indexer(self, quota='max 100000'):
        folder = self.apps.parent / 'background.slice/kde-baloo.service'
        folder.mkdir(parents=True)
        limit = folder / 'cpu.max'
        limit.write_text(quota + '\n')
        (folder / 'cpu.stat').write_text('usage_usec 0\n')
        return limit

    def test_only_busy_indexing_yields_and_releases_when_quiet_or_tabbed_away(self):
        quota = self.indexer()
        self.start()
        usage = quota.with_name('cpu.stat')
        usage.write_text('usage_usec 100000\n')
        self.first.sample(4)
        self.assertEqual(quota.read_text().strip(), 'max 100000')
        usage.write_text('usage_usec 1750000\n')
        self.first.sample(6)
        self.assertEqual(quota.read_text().strip(), '1200 10000')
        self.assertFalse(self.first.limits)
        usage.write_text('usage_usec 1960000\n')
        self.first.sample(8)
        self.assertEqual(quota.read_text().strip(), '1200 10000')
        self.first.sample(10)
        self.assertEqual(quota.read_text().strip(), 'max 100000')
        usage.write_text('usage_usec 3500000\n')
        self.first.sample(12)
        self.assertEqual(quota.read_text().strip(), '1200 10000')
        self.front(13, active=10)
        self.assertEqual(quota.read_text().strip(), 'max 100000')
        self.assertFalse(self.saved.exists())

    def test_indexer_respects_custom_quota_and_unavailable_recovery(self):
        quota = self.indexer('25000 100000')
        self.start()
        usage = quota.with_name('cpu.stat')
        usage.write_text('usage_usec 1800000\n')
        self.first.sample(4)
        self.assertEqual(quota.read_text().strip(), '25000 100000')
        quota.write_text('max 100000\n')
        usage.write_text('usage_usec 3200000\n')
        with mock.patch.object(self.first, 'keep', return_value=False):
            self.first.sample(6)
        self.assertEqual(quota.read_text().strip(), 'max 100000')
        usage.write_text('usage_usec 5100000\n')
        self.first.sample(8)
        self.assertEqual(quota.read_text().strip(), '1200 10000')
        quota.write_text('40000 100000\n')
        self.first.clear_limits()
        self.assertEqual(quota.read_text().strip(), '40000 100000')

    def test_restart_recovers_the_indexer_only_in_its_original_cgroup(self):
        quota = self.indexer()
        self.start()
        quota.with_name('cpu.stat').write_text('usage_usec 1800000\n')
        self.first.sample(4)
        self.assertEqual(quota.read_text().strip(), '1200 10000')
        saved = self.saved.read_text()
        self.games_first().recover()
        self.assertEqual(quota.read_text().strip(), 'max 100000')
        self.assertFalse(self.saved.exists())
        self.saved.write_text(saved)
        quota.parent.rename(quota.parent.with_name('retired'))
        self.indexer('1200 10000')
        self.games_first().recover()
        self.assertEqual(quota.read_text().strip(), '1200 10000')
        self.assertFalse(self.saved.exists())

    def test_failed_indexer_restore_retries_after_boost_has_stopped(self):
        quota = self.indexer()
        self.start()
        quota.with_name('cpu.stat').write_text('usage_usec 1700000\n')
        self.first.sample(4)
        with mock.patch.object(self.first, 'change_quota', return_value=None):
            self.first.clear_limits()
        self.assertEqual(quota.read_text().strip(), '1200 10000')
        self.assertEqual(json.loads(self.saved.read_text())['indexer'], quota.parent.stat().st_ino)
        self.first.protect_voice()
        self.assertEqual(quota.read_text().strip(), 'max 100000')
        self.assertNotIn('indexer', json.loads(self.saved.read_text()))

    def test_only_new_package_throttling_reduces_the_background_limit_temporarily(self):
        self.thermal.write_text('2711\n')
        self.busy()
        self.assertIn("budget", self.first.session)
        self.assertNotIn("heat", self.first.session)
        self.thermal.write_text('2726\n')
        self.usage(24)
        self.first.sample(6)
        self.assertIn("heat", self.first.session)
        self.assertEqual(self.max.read_text().strip(), '10000 5000')
        self.assertEqual(json.loads(self.saved.read_text())['cpu.max'][CHROMIUM][1], 2)
        self.thermal.write_text('2730\n')
        self.usage(28)
        self.first.sample(8)
        self.usage(28 + 2 * (priority.COOL_DOWN - 1))
        self.first.sample(8 + priority.COOL_DOWN - 1)
        self.assertEqual(self.max.read_text().strip(), '10000 5000')
        self.usage(28 + 2 * priority.COOL_DOWN)
        self.first.sample(8 + priority.COOL_DOWN)
        self.assertEqual(self.max.read_text().strip(), '20000 5000')
        self.first.clear_limits()
        self.assertEqual(self.max.read_text().strip(), 'max 100000')
        self.assertIsNone(self.first.throttle_time)
        self.assertEqual(self.first.hot_until, 0)

    def test_heat_report_without_power_hold_excludes_time_away_and_never_touches_limits(self):
        fields = ["S", "40"] + ["0"] * 17 + ["101"] + ["0"] * 30
        (self.proc / "42/stat").write_text(f'42 (cs2) {" ".join(fields)}\n')
        self.thermal.write_text("11\n")
        self.front(0, active=42)
        self.first.step(priority.SETTLE)
        self.front(4, active=30)
        self.thermal.write_text("21\n")
        self.front(6, active=42)
        self.first.step(6 + priority.SETTLE)
        self.thermal.write_text("1\n")
        self.first.step(9)
        self.assertNotIn("heat", self.first.session)
        self.thermal.write_text("2\n")
        self.front(10, active=30)
        self.assertEqual(self.first.session, {"tracked", "heat"})
        self.assertEqual(self.max.read_text().strip(), "max 100000")
        self.assertFalse(self.first.hot_until)

    def test_missing_and_reset_counters_and_custom_limits_survive_heat(self):
        self.busy()
        for i, reading in enumerate(('180', '0', 'unavailable', '500'), 1):
            self.thermal.write_text(reading)
            self.usage(16 + 8 * i)
            self.first.sample(4 + 2 * i)
            self.assertEqual(self.max.read_text().strip(), '20000 5000')
        self.max.write_text('75000 100000\n')
        self.thermal.write_text('510')
        self.usage(56)
        self.first.sample(14)
        self.first.restore()
        self.assertEqual(self.max.read_text().strip(), '75000 100000')

    def test_hot_previous_game_does_not_report_heat_for_the_next_game(self):
        stat = self.proc / "42/stat"
        fields = ["S", "40"] + ["0"] * 17
        stat.write_text(f'42 (cs2) {" ".join(fields)} 100\n')
        self.thermal.write_text("0\n")
        self.start()
        self.thermal.write_text("5\n")
        stat.write_text(f'42 (cs2) {" ".join(fields)} 200\n')
        self.first.step(3)
        self.first.sample(4)
        self.assertNotIn("heat", self.first.session)
        self.thermal.write_text("7\n")
        self.first.sample(6)
        self.assertIn("heat", self.first.session)

    def test_new_call_is_exempt_even_when_the_thermal_budget_changes(self):
        self.thermal.write_text('0')
        self.busy()
        def call_started():
            self.assertEqual(self.max.read_text().strip(), '20000 5000')
            return {11}, set()
        self.first.playing = call_started
        self.thermal.write_text('10')
        self.usage(24)
        self.first.sample(6)
        self.assertEqual(self.max.read_text().strip(), 'max 100000')
        self.assertFalse(self.first.limits)

    def test_only_sustained_heavy_use_then_release_when_quiet(self):
        self.start()
        self.usage(10)  # Five CPUs over two seconds is still within the threshold.
        with mock.patch.object(self.first, 'playing', side_effect=AssertionError('idle audio query')):
            self.first.sample(4)
        self.assertFalse(self.first.limits)
        self.usage(22)
        self.first.sample(6)
        self.assertEqual(self.max.read_text().strip(), '20000 5000')
        self.usage(30)
        self.first.sample(8)
        self.assertIn(CHROMIUM, self.first.limits)
        self.usage(31)
        self.first.sample(10)
        self.assertEqual(self.max.read_text().strip(), 'max 100000')
        self.assertFalse(self.first.limits)
        self.assertNotIn('cpu.max', json.loads(self.saved.read_text()))

    def test_busy_apps_share_one_budget_and_quiet_apps_get_their_time_back(self):
        other = self.apps / ZEN / 'cpu.max'
        other.write_text('max 100000\n')
        self.usage(0, ZEN)
        self.thermal.write_text("0")
        self.start()
        self.usage(16)
        self.usage(16, ZEN)
        self.first.sample(4)
        self.assertEqual([p.read_text().strip() for p in (self.max, other)], ["10000 5000"] * 2)
        self.thermal.write_text("4")
        self.usage(20)
        self.usage(20, ZEN)
        self.first.sample(6)
        self.assertEqual([p.read_text().strip() for p in (self.max, other)], ["5000 5000"] * 2)
        self.usage(22)
        self.first.sample(8)
        self.assertEqual(self.max.read_text().strip(), "10000 5000")
        self.assertEqual(other.read_text().strip(), "max 100000")
        self.first.restore()
        self.assertEqual(self.max.read_text().strip(), "max 100000")

    def test_combined_load_triggers_one_budget_and_idle_workers_leave_it(self):
        other = self.apps / ZEN / 'cpu.max'
        other.write_text('max 100000\n')
        self.usage(0, ZEN)
        self.start()
        # Four CPUs each, below the five-CPU threshold individually.
        for name in (CHROMIUM, ZEN):
            self.usage(8, name)
        self.first.sample(4)
        self.assertEqual([p.read_text().strip() for p in (self.max, other)], ['10000 5000'] * 2)
        for name in (CHROMIUM, ZEN):
            self.usage(12, name)
        self.first.sample(6)
        self.assertEqual([p.read_text().strip() for p in (self.max, other)], ['10000 5000'] * 2)
        self.usage(16)
        self.first.sample(8)
        self.assertEqual(self.max.read_text().strip(), '20000 5000')
        self.assertEqual(other.read_text().strip(), 'max 100000')
        self.first.sample(10)
        self.assertFalse(self.first.limits)

    def test_exempt_workers_cannot_push_a_moderate_app_over_the_threshold(self):
        custom = self.apps / ZEN / 'cpu.max'
        custom.write_text('75000 100000\n')
        self.usage(0, ZEN)
        self.start()
        for name in (CHROMIUM, ZEN):
            self.usage(8, name)
        self.first.sample(4)
        self.assertFalse(self.first.limits)
        self.assertEqual(custom.read_text().strip(), '75000 100000')
        custom.write_text('max 100000\n')
        self.playing = ({30}, set())
        for name in (CHROMIUM, ZEN):
            self.usage(16, name)
        self.first.sample(6)
        self.assertFalse(self.first.limits)
        self.playing = (set(), set())
        self.usage(24)
        self.usage(19, ZEN)  # 1.5 CPUs, below the floor for new admissions.
        with mock.patch.object(self.first, 'playing', side_effect=AssertionError('idle audio query')):
            self.first.sample(8)
        self.assertFalse(self.first.limits)

    def test_switching_windows_and_a_new_call_release_the_limit(self):
        self.busy()
        self.front(5, active=10, full=[42])
        self.assertTrue(self.first.gaming)
        self.assertEqual(self.max.read_text().strip(), 'max 100000')
        self.front(6, active=42)
        self.first.sample(6)
        self.usage(32)
        self.first.sample(8)
        self.assertIn(CHROMIUM, self.first.limits)
        self.playing = ({11}, set())
        self.first.step(10)
        self.assertEqual(self.max.read_text().strip(), 'max 100000')
        self.front(11, active=30)
        self.assertFalse(self.first.samples)
        self.assertFalse(self.saved.exists())

    def test_other_games_audio_custom_limits_and_services_are_exempt(self):
        cases = ['app-discord-3.scope', 'app-obsproject-3.scope', 'app-steam-1.scope',
                 'app-settings@autostart.service', 'helper.service', 'app-game-51.scope',
                 'app-record-1.scope', 'app-personal-1.scope', 'app-custom-2.scope']
        for i, name in enumerate(cases, 100):
            self.unit(name, {i: 'app'}, game=(i,) if 'game' in name else (),
                      weights={'CPUWeight': '45'} if 'personal' in name else None)
            self.usage(0, name)
            (self.apps / name / 'cpu.max').write_text('max 100000\n')
        custom = self.apps / cases[-1] / 'cpu.max'
        custom.write_text('75000 100000\n')
        self.start()
        self.playing = ({106}, set())  # A recording started after the first sample.
        for name in cases:
            self.usage(20, name)
        self.first.sample(4)
        self.assertFalse(self.first.limits)
        self.assertEqual(custom.read_text().strip(), '75000 100000')

    def test_small_pc_and_missing_recovery_storage_leave_apps_unlimited(self):
        self.affinity.return_value = set(range(6))
        self.start()
        self.usage(10)
        self.first.sample(4)
        self.assertFalse(self.first.limits)
        self.affinity.return_value = set(range(20))
        self.first.sample(5)
        self.usage(30)
        with mock.patch.object(self.first, 'keep', return_value=False):
            self.first.sample(7)
        self.assertFalse(self.first.limits)
        self.assertEqual(self.max.read_text().strip(), 'max 100000')

    def test_app_check_retries_failed_quota_restore_after_switching_away(self):
        self.busy()
        with mock.patch.object(self.first, 'change_limit', return_value=None):
            self.front(7, active=30)
            self.first.protect_voice()
        self.assertEqual(self.first.retry_limits, {CHROMIUM})
        self.assertEqual(self.max.read_text().strip(), '20000 5000')
        self.assertTrue(self.saved.exists())
        self.first.protect_voice()
        self.assertEqual(self.max.read_text().strip(), 'max 100000')
        self.assertFalse(self.first.retry_limits)
        self.assertFalse(self.saved.exists())

    def test_retry_after_a_call_starts_keeps_a_new_custom_cpu_limit(self):
        self.busy()
        with mock.patch.object(self.first, 'change_limit', return_value=None):
            self.first.release_audio(({11}, set()))
        self.assertNotIn(CHROMIUM, self.first.lowered)
        self.assertIn(CHROMIUM, self.first.retry_limits)
        self.max.write_text('80000 100000\n')
        self.first.protect_voice()
        self.assertEqual(self.max.read_text().strip(), '80000 100000')
        self.assertFalse(self.first.retry_limits)
        self.assertFalse(self.first.limits)

    def test_restart_recovers_only_the_unchanged_limit_in_the_same_cgroup(self):
        self.busy()
        saved = self.saved.read_text()
        self.games_first().recover()
        self.assertEqual(self.max.read_text().strip(), 'max 100000')
        self.assertFalse(self.saved.exists())
        self.saved.write_text(saved)
        self.max.write_text('30000 10000\n')
        self.games_first().recover()
        self.assertEqual(self.max.read_text().strip(), '30000 10000')
        self.max.parent.rename(self.apps / 'expired.scope')
        self.max.parent.mkdir()
        self.max.write_text('20000 5000\n')
        self.saved.write_text(saved)
        self.games_first().recover()
        self.assertEqual(self.max.read_text().strip(), '20000 5000')


class GamePower(unittest.TestCase):
    def setUp(self):
        try:
            from gi.repository import GLib
        except ImportError:
            self.skipTest("GIO power service runtime")
        self.enabled = True
        self.control = priority.GamePower(lambda: self.enabled)
        self.control.power = mock.Mock()
        self.control.profiles = mock.Mock()
        self.control.power.get_name_owner.return_value = ':1.1'
        self.control.profiles.get_name_owner.return_value = ':1.2'
        self.values = dict(OnBattery=False, ActiveProfile='balanced', Profiles=[{'Profile': 'performance'}])
        self.control.value = lambda proxy, key: self.values.get(key)
        self.calls = []
        self.cookie = GLib.Variant('(u)', (3456789012,))

        def client():
            connection = mock.Mock()
            connection.call_finish.return_value = self.cookie
            def call(owner, path, iface, name, args, reply, flags, timeout, cancel, callback, data):
                self.calls.append((name, args.unpack()))
                callback(connection, None, data)
            connection.call.side_effect = call
            return connection
        self.control.open_client = client

    def test_leaving_before_a_slow_reply_drops_only_the_old_request(self):
        slow = mock.Mock()
        with mock.patch.object(self.control, 'open_client', return_value=slow):
            self.control.update(True)
            self.control.update(True)
            slow.call.assert_called_once()
            self.assertIsNone(self.control.hold)
            self.control.update(False)
            slow.close.assert_called_once()
        self.control.update(True)
        current = self.control.hold
        self.control.acquired(slow, None, ':1.2')
        slow.call_finish.assert_not_called()
        self.assertEqual(self.control.hold, current)
        self.control.update(False)

    def test_only_automatic_mode_and_enabled_accounts(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp)
            self.assertTrue(priority.boost_enabled(config))
            for mode in ('balanced', 'power-saver', 'performance'):
                (config / 'powerdevilrc').write_text('[Monet]\nPowerMode=' + mode)
                self.assertFalse(priority.boost_enabled(config))
            (config / 'powerdevilrc').write_text('[AC][Performance]\nPowerProfile=power-saver')
            self.assertFalse(priority.boost_enabled(config))
            (config / 'powerdevilrc').write_text('[AC][Performance]\nPowerProfile=balanced\n[Monet]\nPowerMode=automatic')
            self.assertTrue(priority.boost_enabled(config))
            (config / 'monet').mkdir()
            (config / 'monet/game-boost-off').touch()
            self.assertFalse(priority.boost_enabled(config))

    def test_one_hold_per_game_unplug_replug_and_disable(self):
        changes = []
        self.control.on_hold_changed = lambda: changes.append(bool(self.control.hold))
        self.control.update(True)
        self.control.update(True)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][1][0], 'performance')
        self.values['OnBattery'] = True
        self.control.power_changed(None, mock.Mock(unpack=lambda: {'OnBattery': True}), [])
        self.assertEqual(changes, [True, False])
        self.assertEqual(self.calls[-1], ('ReleaseProfile', self.cookie.unpack()))
        self.values['OnBattery'] = False
        self.control.power_changed(None, mock.Mock(unpack=lambda: {}), ['OnBattery'])
        self.enabled = False
        self.control.update(True)
        self.control.update(False)
        self.assertEqual([c[0] for c in self.calls], ['HoldProfile', 'ReleaseProfile'] * 2)

    def test_manual_profile_switch_wins_until_next_game(self):
        self.control.update(True)
        self.control.profile_signal(None, ':1.3', 'ProfileReleased', self.cookie)
        self.assertIsNotNone(self.control.hold)
        self.control.profile_signal(None, ':1.2', 'ProfileReleased', self.cookie)
        self.control.update(True)
        self.control.update(False)
        self.assertEqual(len(self.calls), 1)
        self.control.update(True)
        self.control.update(False)
        self.assertEqual([c[0] for c in self.calls], ['HoldProfile', 'HoldProfile', 'ReleaseProfile'])

    def test_mid_match_warning_drops_only_our_hold_and_delays_reboost(self):
        changes = []
        self.control.on_hold_changed = lambda: changes.append(bool(self.control.hold))
        with mock.patch.object(priority.time, 'monotonic', return_value=100) as clock:
            self.control.update(True)
            self.values.update(ActiveProfile='performance', PerformanceDegraded='high-operating-temperature')
            self.control.restrictions_changed(None, mock.Mock(unpack=lambda: self.values), [])
            self.assertEqual(changes, [True, False])
            self.assertEqual(self.calls[-1], ('ReleaseProfile', self.cookie.unpack()))
            self.values.update(ActiveProfile='balanced', PerformanceDegraded='')
            self.control.restrictions_changed(None, mock.Mock(unpack=lambda: self.values), [])
            self.control.update(False)
            clock.return_value += priority.COOL_DOWN - 1
            self.control.update(True)  # Alt+Tab must not bypass cooling.
            self.assertEqual(len(self.calls), 2)
            clock.return_value += 1
            self.control.update(True)
            self.assertEqual(changes, [True, False, True])
            self.assertEqual([c[0] for c in self.calls], ['HoldProfile', 'ReleaseProfile', 'HoldProfile'])

    def test_restriction_cancels_pending_boost_and_does_not_override_battery_policy(self):
        slow = mock.Mock()
        with mock.patch.object(priority.time, 'monotonic', return_value=200) as clock:
            with mock.patch.object(self.control, 'open_client', return_value=slow):
                self.control.update(True)
                self.values['PerformanceInhibited'] = 'lap-detected'
                self.control.restrictions_changed(None, mock.Mock(unpack=lambda: {}), ['PerformanceInhibited'])
            slow.close.assert_called_once()
            self.control.acquired(slow, None, ':1.2')
            self.assertIsNone(self.control.hold)
            clock.return_value += priority.COOL_DOWN + 1
            self.values.update(OnBattery=True, PerformanceInhibited='')
            self.control.update(True)
            self.values.update(OnBattery=False, ActiveProfile='power-saver')
            self.control.update(True)
            self.assertFalse(self.calls)

    def test_no_boost_on_battery_saver_unsupported_or_degraded_hardware(self):
        for key, value in [('OnBattery', True), ('OnBattery', None), ('ActiveProfile', 'power-saver'),
                           ('ActiveProfile', 'performance'), ('PerformanceDegraded', 'high-operating-temperature'),
                           ('PerformanceInhibited', 'lap-detected'), ('Profiles', [])]:
            with mock.patch.dict(self.values, {key: value}):
                self.control.update(True)
                self.control.update(False)
                self.assertEqual(self.calls, [], (key, value))
        self.control.power.get_name_owner.return_value = None
        self.control.update(True)
        self.assertFalse(self.calls)


@unittest.skipIf(os.name == 'nt' or not os.environ.get('DBUS_SESSION_BUS_ADDRESS'), 'a private session bus')
class OnTheBus(unittest.TestCase):
    """KWin's word reaches games first through the session bus; and the service, stopped, puts
    back what an earlier run left lowered, before and as it goes."""

    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtCore import QCoreApplication
            from PySide6.QtDBus import QDBusConnection
        except ImportError:
            raise unittest.SkipTest('Qt D-Bus required')
        cls.app = QCoreApplication.instance() or QCoreApplication([])
        cls.Bus = QDBusConnection

    def stop_launch_checks(self, timers):
        # A later test runs in the same Qt event loop. Disconnect the
        # directory watch before deleting its temporary app.slice.
        from PySide6.QtCore import QFileSystemWatcher, QTimer
        watcher = timers['looks'].findChild(QFileSystemWatcher)
        paths = watcher.files() + watcher.directories()
        if paths:
            watcher.removePaths(paths)
        for timer in timers['looks'].findChildren(QTimer):
            timer.stop()
        for name in ('looks', 'workers', 'budget', 'steps'):
            timers[name].stop()

    def wait(self, condition, seconds=5):
        from PySide6.QtCore import QCoreApplication, QEventLoop
        deadline = time.monotonic() + seconds
        while not condition() and time.monotonic() < deadline:
            QCoreApplication.processEvents(QEventLoop.AllEvents, 50)
            time.sleep(0.01)
        return condition()

    def test_first_audio_lookup_does_not_block_or_lower_after_losing_focus(self):
        from PySide6.QtCore import QTimer
        game = GamesFirstFixture()
        game.setUp()
        self.addCleanup(game.doCleanups)
        first = game.first
        first.audio = priority.GameAudio()
        first.audio.watch.setProgram('/usr/bin/cat')
        first.audio.watch.setArguments([])
        self.addCleanup(first.audio.watch.close)
        self.addCleanup(first.restore)
        started, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        def delayed(*, require_complete):
            started.set()
            release.wait(2)
            return set(), set()
        first.playing = mock.Mock(side_effect=delayed)
        game.front(0, active=42)
        first.step(priority.SETTLE)
        self.assertTrue(first.audio.watch.waitForStarted(2000))
        first.audio.watch.write(b'{"on":"client"}\n')
        self.assertTrue(self.wait(started.is_set))
        self.assertTrue(first.audio.reading)
        ticks = []
        QTimer.singleShot(0, lambda: ticks.append(True))
        self.assertTrue(self.wait(lambda: ticks, 1))
        self.assertFalse(first.lowered)
        first.step(3)
        first.playing.assert_called_once_with(require_complete=True)
        game.front(4, active=10)
        release.set()
        self.assertTrue(self.wait(lambda: not first.audio.reading))
        self.assertFalse(first.lowered)
        self.assertFalse(game.saved.exists())
        self.assertEqual(game.systemd.sets(), [])

    def test_audio_queries_follow_playback_and_recording_events(self):
        audio = priority.GameAudio()
        # Send the same JSON lines as pactl without using the desktop's audio.
        audio.watch.setProgram('/usr/bin/cat')
        audio.watch.setArguments([])
        self.addCleanup(audio.watch.close)
        query = mock.Mock(return_value=({42}, set()))
        received = []
        self.assertIsNone(audio.current(query, received.append))
        self.assertTrue(audio.watch.waitForStarted(2000))
        self.assertIsNone(audio.cached)  # No subscription event yet.

        def event(kind):
            audio.watch.write((json.dumps({'on': kind}) + '\n').encode())
            self.assertTrue(audio.watch.waitForReadyRead(2000))

        event('client')
        self.assertTrue(self.wait(lambda: received == [({42}, set())]))
        self.assertEqual(audio.current(query), ({42}, set()))
        query.reset_mock()
        for kind in ('client', 'sink', 'client'):
            event(kind)
            audio.current(query)
        query.assert_not_called()
        for kind in ('sink-input', 'source-output', 'server'):
            event(kind)
            self.assertIsNone(audio.cached)
            received.clear()
            self.assertIsNone(audio.current(query, received.append))
            self.assertTrue(self.wait(lambda: received == [({42}, set())]))
            query.assert_called_once_with(require_complete=True)
            query.reset_mock()
        audio.expires = 0
        query.side_effect = [None, ({12}, set())]
        received.clear()
        self.assertIsNone(audio.current(query, received.append))
        self.assertTrue(self.wait(lambda: received == [None]))
        self.assertIsNone(audio.current(query, received.append))
        self.assertTrue(self.wait(lambda: received == [None, ({12}, set())]))
        self.assertEqual(audio.current(query), ({12}, set()))
        audio.watch.kill()
        self.assertTrue(audio.watch.waitForFinished(2000))
        self.assertFalse(audio.ready)
        self.assertIsNone(audio.cached)
        query.side_effect = None
        received.clear()
        audio.current(query, received.append)
        self.assertTrue(audio.watch.waitForStarted(2000))
        event('client')
        self.assertTrue(self.wait(lambda: received == [({42}, set())]))
        query.assert_called_with(require_complete=True)
        audio.stop()
        self.assertTrue(audio.watch.waitForFinished(2000))

    def listening_game(self):
        game = BackgroundBudget()
        game.setUp()
        self.addCleanup(game.doCleanups)
        first = game.first
        audio = first.audio = priority.GameAudio()
        audio.watch.setProgram('/usr/bin/cat')
        audio.watch.setArguments([])
        self.addCleanup(audio.watch.close)
        self.addCleanup(first.restore)
        first.playing = mock.Mock(return_value=(set(), set()))
        game.front(0, active=42)
        first.step(priority.SETTLE)
        self.assertTrue(audio.watch.waitForStarted(2000))
        audio.watch.write(b'{"on":"client"}\n')
        self.assertTrue(self.wait(lambda: CHROMIUM in first.lowered))
        first.sample(2)
        game.usage(16)
        first.sample(4)
        self.assertEqual(game.max.read_text().strip(), '20000 5000')
        first.playing.reset_mock()
        return game

    def test_call_restores_weight_and_quota_before_the_next_focus_check(self):
        game = self.listening_game()
        first = game.first
        first.playing.return_value = ({11}, set())
        first.audio.watch.write(b'{"on":"client"}\n' + b'{"on":"source-output"}\n' * 6)
        self.assertTrue(self.wait(lambda: CHROMIUM not in first.lowered, 2))
        first.playing.assert_called_once_with(require_complete=True)
        self.assertTrue(first.gaming)
        self.assertIn(ZEN, first.lowered)
        self.assertNotIn(CHROMIUM, first.samples)
        self.assertEqual(game.max.read_text().strip(), 'max 100000')
        self.assertNotIn(CHROMIUM, json.loads(game.saved.read_text()))
        # Incomplete stream metadata must never keep another call throttled.
        first.playing.return_value = None
        first.audio.watch.write(b'{"on":"sink-input"}\n')
        self.assertTrue(self.wait(lambda: not first.lowered, 2))
        self.assertFalse(game.saved.exists())

    def test_expired_audio_snapshot_does_not_toggle_weights_every_minute(self):
        game = self.listening_game()
        first = game.first
        game.systemd.sets()
        first.audio.expires = 0
        first.step(65)
        self.assertTrue(self.wait(lambda: first.audio.cached is not None))
        first.playing.assert_called_once_with(require_complete=True)
        self.assertEqual(game.systemd.sets(), [])
        self.assertIn(CHROMIUM, first.limits)

    def test_audio_completion_seeds_budget_only_while_boost_is_active(self):
        for enabled in (True, False):
            game = BackgroundBudget()
            game.setUp()
            self.addCleanup(game.doCleanups)
            first = game.first
            audio = first.audio = priority.GameAudio()
            audio.watch.setProgram('/usr/bin/cat')
            audio.watch.setArguments([])
            self.addCleanup(audio.watch.close)
            self.addCleanup(first.restore)
            first.playing = mock.Mock(return_value=({30}, set()))
            game.start()
            self.assertFalse(first.samples)
            if not enabled:
                first.clear_limits()
            self.assertTrue(audio.watch.waitForStarted(2000))
            audio.watch.write(b'{"on":"client"}\n')
            self.assertTrue(self.wait(lambda: CHROMIUM in first.lowered))
            self.assertEqual(set(first.samples), {CHROMIUM} if enabled else set())
            self.assertNotIn(ZEN, first.lowered)
            first.restore()
            audio.watch.close()

    def test_unresponsive_audio_query_releases_limits_until_next_focus_check(self):
        game = self.listening_game()
        first = game.first
        release = threading.Event()
        self.addCleanup(release.set)
        def delayed(**kwargs):
            release.wait(4)
            return set(), set()
        first.playing.side_effect = delayed
        first.audio.watch.write(b'{"on":"source-output"}\n')
        self.assertTrue(self.wait(lambda: first.audio.reading))
        self.assertTrue(self.wait(lambda: not first.lowered, 1.5))
        self.assertEqual(game.max.read_text().strip(), 'max 100000')
        release.set()
        self.assertTrue(self.wait(lambda: not first.audio.reading))
        self.assertFalse(first.lowered)

    def test_interrupted_listener_gives_applications_their_priority_back(self):
        game = self.listening_game()
        audio = game.first.audio
        audio.watch.write(b'{"on":"client"}\n')
        self.assertTrue(self.wait(lambda: audio.ready))
        game.first.playing.assert_not_called()
        self.assertIn(CHROMIUM, game.first.limits)
        audio.watch.kill()
        self.assertTrue(audio.watch.waitForFinished(2000))
        self.assertFalse(game.first.lowered)
        self.assertFalse(game.saved.exists())
        self.assertEqual(game.max.read_text().strip(), 'max 100000')

    def test_budget_tick_during_call_burst_restores_weights_too(self):
        game = self.listening_game()
        first = game.first
        first.playing.return_value = ({11}, set())
        first.audio.watch.write(b'{"on":"source-output"}\n')
        self.assertTrue(first.audio.watch.waitForReadyRead(2000))
        game.usage(24)
        first.sample(6)
        self.assertEqual(game.max.read_text().strip(), 'max 100000')
        self.assertTrue(self.wait(lambda: CHROMIUM not in first.lowered))
        self.assertIn(ZEN, first.lowered)
        self.assertFalse(first.audio.refresh.isActive())
        first.playing.assert_called_once_with(require_complete=True)

    def test_slow_stream_reply_cannot_override_a_newer_event_or_focus_change(self):
        game = self.listening_game()
        first, audio = game.first, game.first.audio
        started, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        def delayed(**kwargs):
            started.set()
            release.wait(3)
            return {11}, set()
        first.playing.side_effect = delayed
        audio.watch.write(b'{"on":"source-output"}\n')
        self.assertTrue(self.wait(started.is_set))
        first.playing.side_effect = None
        first.playing.return_value = ({30}, set())
        audio.watch.write(b'{"on":"sink-input"}\n')
        self.assertTrue(audio.watch.waitForReadyRead(2000))
        release.set()
        self.assertTrue(self.wait(lambda: ZEN not in first.lowered))
        self.assertIn(CHROMIUM, first.lowered)
        self.assertEqual(first.playing.call_count, 2)
        release.clear()
        started.clear()
        first.playing.side_effect = delayed
        audio.watch.write(b'{"on":"server"}\n')
        self.assertTrue(self.wait(started.is_set))
        game.front(5, active=30)
        self.assertFalse(game.saved.exists())
        release.set()
        self.assertTrue(self.wait(lambda: not audio.reading))
        self.assertIsNone(audio.cached)
        self.assertFalse(first.lowered)

    def test_front_on_the_bus(self):
        from PySide6.QtDBus import QDBusMessage
        address = os.environ['DBUS_SESSION_BUS_ADDRESS']
        bus, kwin = (self.Bus.connectToBus(address, name) for name in ('priority-under-test', 'pretend-kwin-priority'))
        self.addCleanup(lambda: [self.Bus.disconnectFromBus(n) for n in ('priority-under-test', 'pretend-kwin-priority')])
        first = mock.Mock()
        first.since = 0.0
        first.session = {"tracked", "voice"}
        first.gaming = False
        first.report.return_value = 0.1
        first.step.return_value = None
        shaders, turns = priority.Shaders('/nonexistent', processor=lambda tid: None, disk=lambda tid: None), []
        with mock.patch.object(priority, 'turn', side_effect=lambda s, apps: turns.append(s) or 0.05):
            alive = priority.serve(shaders, first, bus=bus)
            self.assertIsNotNone(alive)
            self.assertTrue(self.wait(lambda: len(turns) >= 3))  # Each look after the time the last one said.
        self.assertTrue(all(s is shaders for s in turns))
        alive['looks'].stop()
        query = QDBusMessage.createMethodCall(priority.NAME_ON_BUS, priority.PATH_ON_BUS, priority.NAME_ON_BUS, 'LastGame')
        reply = kwin.asyncCall(query, 2000)
        self.assertTrue(self.wait(reply.isFinished))
        self.assertEqual(reply.reply().arguments(), [["tracked", "voice"]])
        message = QDBusMessage.createMethodCall(priority.NAME_ON_BUS, priority.PATH_ON_BUS, priority.NAME_ON_BUS, 'Front')
        message.setArguments(['{"active": 42, "full": []}'])
        with mock.patch.object(priority, 'turn', return_value=priority.REST) as scan:
            pending = kwin.asyncCall(message, 2000)
            self.assertTrue(self.wait(lambda: scan.called))
            self.assertTrue(shaders.gaming)
            self.assertFalse(first.gaming)
            self.assertEqual(scan.call_count, 1)
            first.since = None
        self.assertTrue(self.wait(pending.isFinished))
        self.assertFalse(pending.isError(), pending.error().message())
        self.assertEqual(first.report.call_args.args[0], '{"active": 42, "full": []}')
        self.assertTrue(self.wait(lambda: first.step.called))  # As report asked, a moment later.
        self.assertFalse(shaders.gaming)
        alive['looks'].stop()
        again = self.Bus.connectToBus(address, 'second-priority')
        self.addCleanup(lambda: self.Bus.disconnectFromBus('second-priority'))
        self.assertIsNone(priority.serve(shaders, first, bus=again))  # One per sign-in.

    def test_voice_chat_keeps_compiler_protection_on_alt_tab_without_requesting_game_power(self):
        bus = self.Bus.connectToBus(os.environ['DBUS_SESSION_BUS_ADDRESS'], 'voice-compiler')
        self.addCleanup(lambda: self.Bus.disconnectFromBus('voice-compiler'))
        first, power = mock.Mock(), mock.Mock()
        first.gaming = first.boost = False
        first.since = None
        first.report.return_value = None
        first.protect_voice.return_value = True
        first.shader_groups.return_value = ["steam"]
        shaders = priority.Shaders('/nonexistent')
        with mock.patch.object(priority, "turn", return_value=priority.LOOK):
            timers = priority.serve(shaders, first, bus=bus, power=power)
            for name in ("looks", "workers", "steps"):
                self.addCleanup(timers[name].stop)
            self.assertTrue(self.wait(lambda: timers["workers"].isActive()))
            self.assertTrue(shaders.gaming)
            timers["service"].Front('{"active":0}')
            power.update.assert_called_once_with(False)
            self.assertTrue(timers["workers"].isActive())
            self.assertFalse(timers["budget"].isActive())
            first.protect_voice.return_value = False
            timers["looks"].start(0)
            self.assertTrue(self.wait(lambda: not shaders.gaming))
            self.assertFalse(timers["workers"].isActive())

    def test_during_play_check_for_compilers_between_full_looks(self):
        bus = self.Bus.connectToBus(os.environ['DBUS_SESSION_BUS_ADDRESS'], 'shader-windows')
        self.addCleanup(lambda: self.Bus.disconnectFromBus('shader-windows'))
        first, power = mock.Mock(), mock.Mock()
        first.since = 1.0
        first.gaming = False
        first.boost = True  # A returning game, before the general weight delay.
        first.report.return_value = None
        first.shader_groups.return_value = ['game', 'steam']
        first.rest.pids_of.side_effect = lambda name: {42} if name == 'game' else {45, 50}
        shaders = priority.Shaders('/nonexistent')
        with mock.patch.object(priority, 'turn', return_value=priority.LOOK) as full, \
                mock.patch.object(shaders, 'look') as partial:
            timers = priority.serve(shaders, first, bus=bus, power=power)
            for name in ('looks', 'workers', 'steps'):
                self.addCleanup(timers[name].stop)
            timers['service'].Front('{"active":42}')
            power.update.assert_called_once_with(True)
            self.assertTrue(self.wait(lambda: partial.called, seconds=1.5))
            self.assertEqual(full.call_count, 1)
            partial.assert_called_with({42, 45, 50})
            # One compiler is still inside Steam, the launcher moved
            # the other to its own scope. Both can add threads mid-game.
            shaders.known.update({45: (100, {45}), 60: (101, {60})})
            partial.reset_mock()
            self.assertTrue(self.wait(lambda: partial.called, seconds=1))
            self.assertEqual(full.call_count, 1)
            partial.assert_called_with({42, 45, 50, 60})
            first.since, first.boost = None, False
            timers['service'].Front('{"active":0}')
            self.assertFalse(timers['workers'].isActive())
            power.update.assert_called_with(False)
            full.return_value = priority.REST
            first.since = 2.0
            timers['service'].Front('{"active":42}')
            self.assertTrue(self.wait(lambda: full.call_count == 2))
            self.assertFalse(timers['workers'].isActive())

    def test_game_launch_burst_and_voice_only_do_not_wait_for_the_poll(self):
        bus = self.Bus.connectToBus(os.environ['DBUS_SESSION_BUS_ADDRESS'], 'app-arrivals')
        self.addCleanup(lambda: self.Bus.disconnectFromBus('app-arrivals'))
        game = GamesFirstFixture()
        game.setUp()
        self.addCleanup(game.doCleanups)
        first = game.first
        self.addCleanup(first.restore)
        self.addCleanup(first.protect_voice, stop=True)
        shaders = priority.Shaders('/nonexistent')
        with mock.patch.object(priority, "turn", return_value=priority.LOOK) as scan, \
                mock.patch.object(priority, 'SETTLE', 0), mock.patch.object(first, 'arrivals', wraps=first.arrivals) as check:
            timers = priority.serve(shaders, first, bus=bus)
            self.addCleanup(self.stop_launch_checks, timers)
            self.assertTrue(self.wait(lambda: scan.called))
            chat = 'app-flatpak-com.discordapp.Discord-2.scope'
            game.unit(chat, {80: 'discord'})
            cpu = game.apps / chat / 'cpu.weight'
            cpu.write_text('100\n')
            self.assertTrue(self.wait(lambda: cpu.read_text().strip() == '250', 1.4))
            self.assertTrue(self.wait(lambda: timers['workers'].isActive()))
            self.assertFalse(first.gaming)
            self.assertFalse(first.lowered)
            self.assertTrue(shaders.voice)
            check.assert_not_called()
            timers['service'].Front('{"active":42}')
            self.assertTrue(self.wait(lambda: scan.call_count >= 3))
            scans = scan.call_count
            game.playing = ({81}, set())
            for tid, name in enumerate(('app-call.scope', 'app-export.scope', 'app-import.scope'), 81):
                game.unit(name, {tid: 'app'})
            self.assertTrue(self.wait(lambda: 'app-export.scope' in first.lowered, 1.4))
            self.assertIn('app-import.scope', first.lowered)
            self.assertNotIn('app-call.scope', first.lowered)
            self.assertNotIn(chat, first.lowered)
            check.assert_called_once()
            self.assertEqual(scan.call_count, scans)
            # Switch away before the coalesced callback. Don't reapply app weights.
            game.unit('app-after.scope', {84: 'app'})
            timers['service'].Front('{"active":30}')
            self.assertFalse(self.wait(lambda: 'app-after.scope' in first.lowered, .4))
            check.assert_called_once()
            self.assertFalse(first.lowered)
            self.assertTrue(shaders.voice)
            first.protect_voice(stop=True)
            self.assertEqual(cpu.read_text().strip(), '100')
            self.assertFalse(game.saved.exists())

    def test_steam_starting_during_voice_chat_gets_native_and_flatpak_launch_checks(self):
        from PySide6.QtCore import QFileSystemWatcher
        bus = self.Bus.connectToBus(os.environ['DBUS_SESSION_BUS_ADDRESS'], 'voice-then-steam')
        self.addCleanup(lambda: self.Bus.disconnectFromBus('voice-then-steam'))
        game = GamesFirstFixture()
        game.setUp()
        self.addCleanup(game.doCleanups)
        game.unit('app-discord-1.scope', {80: 'discord'})
        pid = game.apps.parent / 'steam/steam.pid'
        pid.parent.mkdir()
        pid.write_text('0')
        steam = game.apps / 'app-flatpak-com.valvesoftware.Steam-123.scope'
        first = game.first
        shaders = priority.Shaders('/nonexistent')
        def detect(shaders, apps):
            return priority.LOOK if pid.read_text() == '123' or priority.flatpak_steam(apps) else priority.REST
        with mock.patch.object(priority, "STEAM_PID", pid), mock.patch.object(priority, 'turn', side_effect=detect) as scan:
            timers = priority.serve(shaders, first, bus=bus)
            self.addCleanup(self.stop_launch_checks, timers)
            watcher = timers['looks'].findChild(QFileSystemWatcher)
            self.assertTrue(self.wait(lambda: shaders.voice))
            self.assertFalse(timers['workers'].isActive())
            self.assertEqual(timers['looks'].interval(), priority.REST * 1000)
            self.assertIn(str(pid), watcher.files())
            pid.write_text('123')
            self.assertTrue(self.wait(lambda: timers['workers'].isActive(), 1.4))
            self.assertNotIn(str(pid), watcher.files())
            self.assertIn(str(game.apps), watcher.directories())
            pid.write_text('0')
            timers['looks'].timeout.emit()
            self.assertFalse(timers['workers'].isActive())
            before = scan.call_count
            game.unit('app-unrelated-2.scope', {85: 'tool'})
            self.assertFalse(self.wait(lambda: scan.call_count != before, .35))
            steam.mkdir()
            (steam / 'cgroup.events').write_text('populated 1\n')
            self.assertTrue(self.wait(lambda: timers['workers'].isActive(), 1.4))
            self.assertTrue(shaders.voice)
            self.assertFalse(first.lowered)

    def test_idle_uses_events_for_native_steam_rewrites_and_new_app_scopes(self):
        bus = self.Bus.connectToBus(os.environ['DBUS_SESSION_BUS_ADDRESS'], 'idle-launch')
        self.addCleanup(lambda: self.Bus.disconnectFromBus('idle-launch'))
        with tempfile.TemporaryDirectory() as root:
            apps = Path(root) / 'app.slice'
            apps.mkdir()
            pid = Path(root) / 'steam.pid'
            pid.write_text('1')
            first = mock.Mock(gaming=False, since=None, apps=apps)
            first.protect_voice.return_value = False
            with mock.patch.object(priority, 'STEAM_PID', pid), \
                    mock.patch.object(priority, 'turn', return_value=priority.REST) as scan:
                timers = priority.serve(priority.Shaders('/nonexistent'), first, bus=bus)
                self.addCleanup(timers['looks'].stop)
                self.assertTrue(self.wait(lambda: scan.call_count == 1))
                self.assertEqual(timers['looks'].interval(), priority.IDLE * 1000)
                pid.write_text('2')
                self.assertTrue(self.wait(lambda: scan.call_count == 2))
                first.protect_voice.return_value = True
                (apps / 'app-discord.scope').mkdir()
                self.assertTrue(self.wait(lambda: scan.call_count == 3))
                self.assertEqual(timers['looks'].interval(), priority.REST * 1000)
                self.stop_launch_checks(timers)

    def test_budget_follows_a_confirmed_hold_and_settled_game_only(self):
        bus = self.Bus.connectToBus(os.environ['DBUS_SESSION_BUS_ADDRESS'], 'budget-hold')
        self.addCleanup(lambda: self.Bus.disconnectFromBus('budget-hold'))
        first = mock.Mock(gaming=False, since=1.0, boost=True, cs2=True, hot_until=0)
        first.report.return_value = None
        power = priority.GamePower()
        power.update = mock.Mock()
        shaders = priority.Shaders('/nonexistent')
        timers = priority.serve(shaders, first, bus=bus, power=power)
        for name in ('looks', 'workers', 'budget', 'steps'):
            self.addCleanup(timers[name].stop)
        power.set_hold(('power', 1))
        self.assertFalse(timers['budget'].isActive())
        first.gaming = True
        timers['service'].Front('{"active":42}')
        self.assertTrue(timers['budget'].isActive())
        self.assertEqual(shaders.pressure, 1)
        first.sample.assert_called_once()
        first.hot_until = time.monotonic() + 10
        timers['budget'].timeout.emit()
        self.assertEqual(shaders.pressure, 2)
        power.disconnect()
        self.assertEqual(shaders.pressure, 0)
        first.clear_limits.assert_called_once_with()
        self.assertFalse(timers['budget'].isActive())
        timers['service'].Front('{"active":42}')
        self.assertFalse(timers['budget'].isActive())

    def test_stopped_it_puts_back_what_was_left_lowered(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / 'bin').mkdir()
        log = folder / 'systemctl.log'
        fake = folder / 'bin/systemctl'
        fake.write_text(f'#!/bin/sh\necho "$*" >> "{log}"\n')
        fake.chmod(0o755)
        saved = Path(os.environ['XDG_RUNTIME_DIR']) / 'monet/priority.json'
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps({ZEN: {'CPUWeight': '50', 'IOWeight': ''}}))
        self.addCleanup(saved.unlink, True)
        workers = saved.with_name("steam-workers.json")
        workers.write_text("[]")
        self.addCleanup(workers.unlink, True)
        env = dict(os.environ, PATH=f'{folder / "bin"}:{os.environ.get("PATH", "")}')
        process = subprocess.Popen([sys.executable, str(ROOT / 'linux/libexec/monet-priority')], env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(lambda: process.poll() is None and process.kill())
        self.assertTrue(self.wait(lambda: log.exists() and not saved.exists() or process.poll() is not None, 15),
                        'the service never started')
        self.assertIsNone(process.poll(), process.stdout.read() if process.poll() is not None else '')
        self.assertFalse(workers.exists())
        self.assertEqual(log.read_text(), f'--user set-property --runtime {ZEN} CPUWeight=50 IOWeight=\n')
        process.send_signal(signal.SIGTERM)
        self.assertEqual(process.wait(5), 0)
        self.assertIn('the other apps are back as they were', process.stdout.read())


class Installed(unittest.TestCase):
    def test_a_user_service_on_for_everyone(self):
        unit = (ROOT / 'linux/systemd/user/monet-priority.service').read_text()
        for line in ('ExecStart=@LIBEXECDIR@/monet-priority', 'PartOf=graphical-session.target',
                     'WantedBy=graphical-session.target', 'Restart=on-failure', 'Slice=background.slice'):
            self.assertIn(line, unit)
        install = (ROOT / 'linux/install.sh').read_text()
        self.assertIn(' monet-priority ', install.split('for tool in ', 1)[1].split('; do', 1)[0] + ' ')
        self.assertIn('put 644 "$SRC/systemd/user/monet-priority.service" "$USERUNITDIR/monet-priority.service"', install)
        self.assertIn('    systemctl --global enable monet-priority.service\n', install)  # the image
        self.assertIn('    systemctl --global enable monet-priority.service >/dev/null 2>&1 || true\n', install)  # a system
        uninstall = (ROOT / 'linux/uninstall.sh').read_text()
        self.assertIn(' monet-priority ', uninstall.split('for tool in ', 1)[1].split('; do', 1)[0] + ' ')
        self.assertIn('systemctl --global disable monet-priority.service', uninstall)
        self.assertIn('/etc/systemd/user/monet-priority.service', uninstall)
        self.assertTrue(os.access(ROOT / 'linux/libexec/monet-priority', os.X_OK))
        self.assertIn('linux/libexec/monet-priority ', (ROOT / '.github/workflows/build.yml').read_text())


if __name__ == '__main__':
    unittest.main()
