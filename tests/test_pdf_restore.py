"""Durable PDF return, exact-window retry and preservation of newer live work."""
import copy
import os
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch

from tests.test_resume import r


class PDFReturn(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path, self.off = self.root / "trip.json", self.root / "off"
        self.present, self.late = self.root / "Present.pdf", self.root / "Late.pdf"
        self.present.touch()
        self.helper = r.pdf_helper()
        self.native_discover = self.helper.discover
        self.windows, self.states, self.launches, self.sessions, self.requests = [], {}, [], {}, {}
        self.state = {"tabs": [{"path": str(self.present), "page": 3, "modified": False},
                              {"path": str(self.late), "page": 2, "modified": False},
                              {"path": str(self.present), "page": 4, "modified": False}], "active": 2}
        env = patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root / "config"))
        env.start(); self.addCleanup(env.stop)
        for target, name, replacement in (
                (r, "boot_id", lambda: "new"), (r.time, "time", lambda: 110), (r.time, "sleep", lambda _: None),
                (r, "window_snapshot", lambda: copy.deepcopy(self.windows)), (r, "place_windows", lambda *a: []),
                (self.helper, "capture_windows", self.capture), (self.helper, "discover", self.discover),
                (self.helper, "launching", lambda _: False), (self.helper, "start", self.start),
                (self.helper, "append", self.append)):
            spy = patch.object(target, name, side_effect=replacement)
            spy.start(); self.addCleanup(spy.stop)

    def window(self, pid):
        return {"id": "{" + str(uuid.uuid4()) + "}", "pid": pid, "app": r.PDF, "normal": True}

    def save(self, states=None, boot="old"):
        self.groups = [{"pdf": copy.deepcopy(state), "windows": [self.window(10+i)]}
                       for i, state in enumerate(states or [self.state])]
        r.atomic_write(self.path, {"version": 3 if boot == "new" else 2, "id": uuid.uuid4().hex, "time": 100, "boot": boot,
            "cancelled_boot": "new" if boot == "new" else None, "apps": [r.PDF], "done": [], "groups": {r.PDF: self.groups}})

    def add_live(self, state, pid=88, frame=None):
        frame = frame or self.window(pid)
        self.windows.append(frame)
        self.states[frame["id"]] = copy.deepcopy(state)
        return frame

    def capture(self, pid, frames):
        return {w["id"]: copy.deepcopy(self.states[w["id"]]) for w in self.windows if w["pid"] == pid}

    def discover(self, receipt, *, scan=None):
        pid = self.sessions.get(receipt.get("session"))
        return pid if any(w["pid"] == pid for w in self.windows) else None

    def start(self, receipt):
        stored = r.read_state(self.path)["groups"][r.PDF]
        self.assertTrue(any(g.get("pdf_launch") == receipt for g in stored), "Persist the launch identity before starting")
        self.launches.append(copy.deepcopy(receipt))
        pid = 100 + len(self.launches)
        self.sessions[receipt["session"]] = pid
        self.add_live(receipt["expected"], pid)
        return pid

    def append(self, pid, request):
        stored = r.read_state(self.path)["groups"][r.PDF]
        self.assertTrue(any(g.get("pdf_retry", {}).get("request") == request for g in stored))
        token = request["attempt"]
        if token not in self.requests:
            self.assertEqual(self.states[request["window"]], request["before"])
            self.states[request["window"]]["tabs"].append(copy.deepcopy(request["tab"]))
            self.requests[token] = copy.deepcopy(request)
        else:
            self.assertEqual(self.requests[token], request)
        return "opened"

    def restore(self, manual=False):
        return r.restore(self.path, self.off, lambda: [w["app"] for w in self.windows], lambda _: True,
                         lambda _: self.fail("Supported PDFs must use their private session"),
                         selected=r.PDF if manual else None)

    def process_table(self):
        table, scans = self.root / "processes", []
        table.mkdir()

        def private_path(value):
            if value == "/proc":
                scans.append(r.time.sleep.call_count)
            if str(value).startswith("/proc/") or value == "/proc":
                return table / Path(value).relative_to("/proc")
            return Path(value)

        def start(receipt):
            pid = self.start(receipt)
            token = receipt["session"][len("okular_"):-1].encode("ascii")
            (table / str(pid)).mkdir()
            (table / str(pid) / "cmdline").write_bytes(b"/usr/bin/okular\0--session\0" + token + b"\0")
            return pid

        redirect = patch.object(self.helper, "Path", private_path)
        redirect.start()
        self.addCleanup(redirect.stop)
        self.helper.start.side_effect = start
        self.helper.discover.side_effect = self.native_discover
        return table, scans

    def test_share_only_one_process_scan_per_poll_and_recheck_each_live_owner(self):
        self.late.touch()
        self.save([self.state] * 3)
        table, scans = self.process_table()
        second = table / "102/cmdline"
        checks = []

        def capture(pid, frames):
            checks.append((r.time.sleep.call_count, pid))
            if pid == 101:
                # PID reused between the first and second confirmation.
                self.original = second.read_bytes()
                second.write_bytes(b"other\0--session\0unrelated\0")
            elif pid == 103:
                second.write_bytes(self.original)
            return self.capture(pid, frames)

        self.helper.capture_windows.side_effect = capture
        self.assertEqual(self.restore(), [r.PDF])
        self.assertEqual(checks, [(1, 101), (1, 103), (2, 102)])
        self.assertEqual([tick for tick in scans if tick], [1, 2])
        self.assertEqual(len(self.launches), 3)
        self.assertFalse(self.path.exists())

    def test_ambiguous_process_blocks_only_its_own_pdf_session(self):
        self.late.touch()
        self.save([self.state] * 2)
        table, _ = self.process_table()
        duplicate = table / "999"

        def poll(_):
            if not duplicate.exists():
                duplicate.mkdir()
                (duplicate / "cmdline").write_bytes((table / "101/cmdline").read_bytes())

        r.time.sleep.side_effect = poll
        self.assertEqual(self.restore(), [])
        groups = r.read_state(self.path)["groups"][r.PDF]
        self.assertIn("pdf_launch", groups[0])
        self.assertNotIn("pdf_launch", groups[1])
        self.assertEqual([c.args[0] for c in self.helper.capture_windows.call_args_list], [102])
        (duplicate / "cmdline").unlink()
        self.assertEqual(self.restore(manual=True), [r.PDF])
        self.assertEqual(len(self.launches), 2)
        self.assertFalse(self.path.exists())

    def test_available_duplicate_tabs_keep_late_file_pending_and_explicit_retry_preserves_newer_work(self):
        self.save()
        self.restore()
        self.assertEqual(len(self.launches), 1)
        self.assertEqual([t["page"] for t in self.launches[0]["expected"]["tabs"]], [3, 4])
        group = r.read_state(self.path)["groups"][r.PDF][0]
        self.assertEqual(group["pending"], [1])
        report = r.read_return(self.path)["items"][r.PDF]
        self.assertEqual((report["documents"], report["missingCount"], report["status"]), (2, 1, "documents-missing"))
        current = self.states[self.windows[0]["id"]]
        current["tabs"][0].update(page=9, modified=True)
        current["active"] = 0
        self.late.touch()
        self.restore()
        self.assertEqual(len(current["tabs"]), 2)
        self.restore(manual=True)
        self.assertEqual(len(self.launches), 1)
        self.assertEqual(len(current["tabs"]), 3)
        self.assertEqual(current["tabs"][0], {"path": str(self.present), "page": 9, "modified": True})
        self.assertEqual(current["active"], 0)
        self.assertFalse(self.path.exists())
        self.restore(manual=True)
        self.assertEqual(len(self.requests), 1)

    def test_identical_siblings_get_independent_launches_and_reserve_manual_windows(self):
        self.late.touch()
        self.save([self.state, self.state, self.state])
        frame = self.add_live(dict(self.state, active=0))
        before = copy.deepcopy(self.states[frame["id"]])
        self.restore()
        self.assertEqual(len(self.launches), 2)
        self.assertEqual(len(self.windows), 3)
        self.assertEqual(self.states[frame["id"]], before)
        self.assertFalse(self.path.exists())

    def test_matching_reads_each_process_once_and_verifies_each_window_separately(self):
        self.late.touch()
        second = {"tabs": [self.state["tabs"][1]], "active": 0}
        self.save([second, self.state])
        first_frame = self.add_live(self.state)
        second_frame = self.add_live(second)
        self.add_live(self.state, pid=80)
        self.restore()
        # The same two surface IDs must accompany each read. An unrelated
        # process must not be queried once both matches have been found.
        probes = [call.args for call in self.helper.capture_windows.call_args_list]
        self.assertEqual(probes, [(88, [first_frame, second_frame])] * 3)
        self.assertFalse(self.launches)
        self.assertFalse(self.path.exists())

    def test_pdf_windows_share_files_poll_and_retry_one_busy_compositor_reply(self):
        self.late.touch()
        files = r.files_helper()
        folders = {"tabs": [{"folders": [str(self.root)], "active": 0}], "active": 0}
        apps = [r.PDF, r.FILES]

        def start_files(state):
            self.windows.append({"app": r.FILES, "pid": 88, "id": "files"})
            return Path("dolphin_monet-" + "a" * 32 + "_"), 88

        def snapshot():
            if 0 < r.time.sleep.call_count <= misses:
                raise OSError("KWin busy")
            return copy.deepcopy(self.windows)

        for misses in (0, 1, 2):
            self.windows.clear()
            self.launches.clear()
            self.helper.capture_windows.reset_mock()
            r.window_snapshot.reset_mock()
            r.window_snapshot.side_effect = snapshot
            r.time.sleep.reset_mock()
            self.save([self.state] * 3)
            groups = {r.PDF: self.groups, r.FILES: [{"files": folders}]}
            r.atomic_write(self.path, dict(r.read_state(self.path), apps=apps, groups=groups))
            with self.subTest(misses=misses), patch.object(files, "start", side_effect=start_files) as start, \
                    patch.object(files, "capture", return_value=folders), patch.object(files, "alive", return_value=True):
                result = self.restore()
                self.assertEqual(result, apps if misses < 2 else [])
                start.assert_called_once()
                self.assertEqual(len(self.launches), 3)
                self.assertEqual(r.window_snapshot.call_count, 2 if not misses else 3)
                if misses == 2:
                    pending = r.read_state(self.path)["groups"]
                    self.assertEqual([g["pdf_launch"] for g in pending[r.PDF]], self.launches)
                    self.assertEqual(pending[r.FILES][0]["files_launch"]["pid"], 88)
                    self.helper.capture_windows.assert_not_called()
                else:
                    self.assertFalse(self.path.exists())
                    probes = [call.args for call in self.helper.capture_windows.call_args_list]
                    self.assertEqual(probes, [(w["pid"], [w]) for w in self.windows if w["app"] == r.PDF])

    def test_pdf_poll_refreshes_after_a_late_window_and_verifies_its_own_pages(self):
        self.late.touch()
        self.save([self.state] * 2)

        def snapshot():
            # Only the first window has mapped during the first poll.
            if r.time.sleep.call_count == 1:
                return copy.deepcopy(self.windows[:1])
            return copy.deepcopy(self.windows)

        def capture(pid, frames):
            current = self.capture(pid, frames)
            if r.time.sleep.call_count == 2:
                current[frames[0]["id"]]["tabs"][0]["page"] = 1
            return current

        r.window_snapshot.side_effect = snapshot
        self.helper.capture_windows.side_effect = capture
        self.assertEqual(self.restore(), [r.PDF])
        first, second = self.windows
        self.assertEqual(r.time.sleep.call_count, 3)
        self.assertEqual(r.window_snapshot.call_count, 4)
        self.assertEqual([call.args for call in self.helper.capture_windows.call_args_list],
                         [(w["pid"], [w]) for w in (first, second, second)])
        self.assertEqual([call.args[1] for call in r.place_windows.call_args_list], [[first], [second]])
        self.assertFalse(self.path.exists())

    def test_cancelled_original_window_keeps_newer_unsaved_tabs(self):
        self.save(boot="new")
        frame = self.add_live({"tabs": [{"path": str(self.late), "page": 1, "modified": True}], "active": 0}, frame=self.groups[0]["windows"][0])
        before = copy.deepcopy(self.states[frame["id"]])
        self.restore()
        self.assertEqual(self.states[frame["id"]], before)
        self.assertEqual(self.launches, [])
        self.helper.capture_windows.assert_not_called()
        self.assertEqual(r.read_return(self.path)["items"][r.PDF]["status"], "already-running")

    def test_interrupted_launch_only_checks_its_own_tabs_after_the_next_app_starts(self):
        self.late.touch()
        self.save()

        def interrupted(receipt):
            self.start(receipt)
            raise OSError("Lost launch reply")

        with patch.object(self.helper, "start", side_effect=interrupted):
            self.restore()
        apps = [r.PDF, "next.desktop"]
        r.atomic_write(self.path, dict(r.read_state(self.path), apps=apps))
        pid = self.windows[0]["pid"]
        self.add_live(self.state, pid=80)
        events = []

        def capture(process, frames):
            events.append(("capture", process))
            return self.capture(process, frames)

        def launch(app):
            events.append(("launch", app))
            self.windows.append(dict(self.window(82), app=app))

        with patch.object(self.helper, "capture_windows", side_effect=capture):
            self.assertEqual(r.restore(self.path, self.off, lambda: [r.PDF], lambda _: True, launch), apps)
        self.assertEqual(events, [("launch", "next.desktop"), ("capture", pid)])
        self.assertEqual(len(self.launches), 1)
        self.assertFalse(self.path.exists())

    def test_disabling_reopen_during_a_pdf_probe_prevents_a_launch_or_placement(self):
        for existing in (False, True):
            with self.subTest(existing=existing):
                self.off.unlink(missing_ok=True)
                self.windows.clear()
                self.launches.clear()
                r.place_windows.reset_mock()
                self.save()
                if existing:
                    self.add_live({"tabs": [], "active": -1})

                def stop(pid, frames):
                    self.off.touch()
                    return self.capture(pid, frames)

                with patch.object(self.helper, "capture_windows", side_effect=stop):
                    self.restore()
                self.assertEqual(len(self.launches), 0 if existing else 1)
                r.place_windows.assert_not_called()
                self.assertFalse(self.path.exists())
                self.assertFalse(list((self.root / "config/session").glob("okular_monet-*")))

    def test_interruption_after_start_before_confirmation_rediscovers_same_process(self):
        self.save()
        def interrupted(receipt):
            self.start(receipt)
            raise OSError("Controller lost its reply")
        with patch.object(self.helper, "start", side_effect=interrupted):
            self.restore()
        self.assertIn("pdf_launch", r.read_state(self.path)["groups"][r.PDF][0])
        self.states[self.windows[0]["id"]]["tabs"][0].update(page=17, modified=True)
        with patch.object(r, "place_windows") as place:
            self.restore()
            place.assert_not_called()
        self.assertEqual(len(self.launches), 1)
        self.assertEqual(self.states[self.windows[0]["id"]]["tabs"][0]["page"], 17)
        self.assertEqual(r.read_state(self.path)["groups"][r.PDF][0]["pending"], [1])

    def test_disabling_reopen_during_process_discovery_stops_before_starting(self):
        self.save()
        with patch.object(self.helper, "discover", side_effect=lambda _: self.off.touch()):
            self.restore()
        self.assertFalse(self.launches)
        self.assertFalse(self.path.exists())
        self.assertFalse(list((self.root / "config/session").glob("okular_monet-*")))

    def test_pending_launch_lock_never_starts_another_process(self):
        self.save()
        with patch.object(self.helper, "launching", return_value=True), patch.object(self.helper, "start") as launch:
            self.restore()
            launch.assert_not_called()
        self.assertIn("pdf_launch", r.read_state(self.path)["groups"][r.PDF][0])

    def test_unconfirmed_window_closed_before_retry_is_not_automatically_resurrected(self):
        self.save()
        def interrupted(receipt):
            self.start(receipt)
            raise OSError("Lost launch reply")
        with patch.object(self.helper, "start", side_effect=interrupted):
            self.restore()
        self.windows.clear()
        self.helper.discover.reset_mock()
        self.restore()
        self.helper.discover.assert_called_once()  # No existing window to reserve in a separate process scan.
        self.assertEqual(len(self.launches), 1)
        self.restore(manual=True)
        self.assertEqual(len(self.launches), 2)

    def test_lost_append_reply_reuses_persisted_attempt_across_controller_runs(self):
        self.save(); self.restore(); self.late.touch()
        def interrupted(pid, request):
            self.append(pid, request)
            raise OSError("Lost append result")
        with patch.object(self.helper, "append", side_effect=interrupted):
            self.restore(manual=True)
        pending = r.read_state(self.path)["groups"][r.PDF][0]["pdf_retry"]
        self.restore()
        self.assertEqual(list(self.requests), [pending["request"]["attempt"]])
        self.assertEqual(len(self.states[self.windows[0]["id"]]["tabs"]), 3)
        self.assertFalse(self.path.exists())

    def test_closed_recovered_tab_is_not_appended_again_after_lost_reply(self):
        self.save(); self.restore(); self.late.touch()
        def interrupted(pid, request):
            self.append(pid, request)
            raise OSError("Lost reply")
        with patch.object(self.helper, "append", side_effect=interrupted):
            self.restore(manual=True)
        self.states[self.windows[0]["id"]]["tabs"].pop()
        with patch.object(self.helper, "append", return_value="closed") as retry:
            self.restore()
            self.assertEqual(retry.call_count, 1)
        self.assertEqual(len(self.states[self.windows[0]["id"]]["tabs"]), 2)
        self.assertFalse(self.path.exists())

    def test_closed_owner_retry_only_opens_remaining_tabs_and_never_reuses_a_sibling(self):
        self.save([self.state, self.state]); self.restore()
        closed = self.windows.pop(0)
        sibling = self.windows[0]
        original = copy.deepcopy(self.states[sibling["id"]])
        self.late.touch()
        self.restore(manual=True)
        self.assertEqual(len(self.launches), 3)
        self.assertEqual(self.launches[-1]["expected"]["tabs"], [self.state["tabs"][1]])
        self.assertNotEqual(self.windows[-1]["id"], closed["id"])
        self.assertEqual(self.states[sibling["id"]]["tabs"][:2], original["tabs"])
        self.assertFalse(self.path.exists())

    def test_manually_reopened_missing_file_is_reused_after_owner_closed(self):
        self.save(); self.restore(); self.windows.clear(); self.late.touch()
        self.add_live({"tabs": [dict(self.state["tabs"][1], page=8, modified=True)], "active": 0})
        self.restore(manual=True)
        self.assertEqual(len(self.launches), 1)
        self.assertEqual(self.requests, {})
        self.assertFalse(self.path.exists())

    def test_failed_checkpoint_write_never_starts_a_private_session(self):
        self.save()
        original = r.atomic_write
        def write(path, state):
            if path == self.path and any(g.get("pdf_launch") for g in state.get("groups", {}).get(r.PDF, [])):
                raise OSError("Disk full")
            original(path, state)
        with patch.object(r, "atomic_write", side_effect=write), self.assertRaises(OSError):
            self.restore()
        self.assertEqual(self.launches, [])
        self.assertFalse(list((self.root / "config/session").glob("okular_monet-*")))

    def test_malformed_pending_and_retry_metadata_never_launch_or_append(self):
        for pending in ([True], [-1], [3], [1, 1], [2, 0]):
            self.save()
            data = r.read_state(self.path); data["groups"][r.PDF][0]["pending"] = pending
            r.atomic_write(self.path, data)
            self.restore(manual=True)
        self.assertEqual(self.launches, [])
        self.assertEqual(self.requests, {})

    def test_dismiss_cleans_private_launch_metadata_without_touching_documents(self):
        self.save()
        with patch.object(self.helper, "launching", return_value=True):
            self.restore()
        receipt = r.read_state(self.path)["groups"][r.PDF][0]["pdf_launch"]
        self.assertTrue(self.helper.session_path(receipt).exists())
        self.off.touch(); self.restore()
        self.assertFalse(self.helper.session_path(receipt).exists())
        self.assertTrue(self.present.exists())


if __name__ == "__main__":
    unittest.main()
