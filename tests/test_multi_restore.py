"""Independent windows/profiles keep their own receipts through partial recovery."""
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from tests.test_resume import r

b, f = r.browser_helper(), r.files_helper()
ONE = {"tabs": [{"folders": ["/one"], "active": 0}], "active": 0}
TWO = {"tabs": [{"folders": ["/two", "/three"], "active": 1}], "active": 0}


class GroupCapture(unittest.TestCase):
    def test_shared_process_windows_keep_exact_frames_and_fail_closed_without_identity(self):
        frames = [{"app": r.FILES, "pid": 42, "id": "{" + str(i) * 8 + "-1111-2222-3333-444444444444}"} for i in (1, 2)]
        states = [{"id": w["id"], "files": s} for w, s in zip(frames, (ONE, TWO))]
        with patch.object(f, "capture", return_value=list(reversed(states))) as capture:
            groups = r.checkpoint([r.FILES], frames)["groups"][r.FILES]
            self.assertEqual(groups, [{"files": s, "windows": [w]} for w, s in zip(frames, (ONE, TWO))])
            capture.assert_called_once_with(42, windows=True)
            capture.return_value = states[:1]
            self.assertEqual([g["files"] for g in r.checkpoint([r.FILES], frames)["groups"][r.FILES]], [None, None])

    def test_no_identified_browser_window_never_falls_back_to_default_profile(self):
        self.assertEqual(r.checkpoint([r.BROWSER], [])["browser"], {"mode": "skip"})

    def test_profiles_are_captured_independently_with_their_own_frames(self):
        frames = [{"app": r.BROWSER, "pid": pid, "id": str(i)} for i, pid in enumerate((1, 1, 2, 3))]
        def capture(own):
            return {"mode": "skip"} if own[0]["pid"] == 3 else {"mode": "native", "profile": str(own[0]["pid"])}
        with patch.object(b, "capture", side_effect=capture), patch.object(r.time, "sleep"):
            groups = r.checkpoint([r.BROWSER], frames)["groups"][r.BROWSER]
        self.assertEqual([g["browser"] for g in groups],
                         [{"mode": "native", "profile": "1"}, {"mode": "native", "profile": "2"}, {"mode": "skip"}])
        self.assertEqual([len(g["windows"]) for g in groups], [2, 1, 1])

    def test_fewer_native_windows_cannot_be_reported_as_full_recovery(self):
        with patch.object(b, "valid", return_value=True), patch.object(b, "profile_path", return_value=Path("/test")), \
                patch.object(b, "private_profile", return_value=False), patch.object(b, "native_enabled", return_value=True), \
                patch.object(b, "snapshot", return_value={"windows": 1, "tabs": 2, "session": 1, "updated": 3}):
            self.assertIsNone(b.prepare({"profile": "work", "session": 1, "updated": 2, "windows": 2}))


@unittest.skipIf(os.name == "nt", "Linux restore lock")
class IndependentRecovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "trip.json"; self.off = self.path.with_name("off")
        self.live, self.launches = [], []
        for owner, name, value in ((r, "boot_id", "new"), (r.time, "time", 110), (r.time, "sleep", None),
                                   (r, "place_windows", []), (f, "cleanup", None)):
            patcher = patch.object(owner, name, return_value=value); patcher.start(); self.addCleanup(patcher.stop)
        patcher = patch.object(r, "window_snapshot", side_effect=lambda: list(self.live))
        patcher.start(); self.addCleanup(patcher.stop)

    def save(self, app, groups):
        r.atomic_write(self.path, {"version": 2, "time": 100, "boot": "old", "apps": [app],
                                   "done": [], "groups": {app: copy.deepcopy(groups)}})

    def restore(self):
        return r.restore(self.path, self.off, lambda: [w["app"] for w in self.live], lambda _: True,
                         lambda _: self.fail("Generic launch cannot pick a profile or window group"))

    def test_files_and_zen_share_regular_poll_and_retry_one_busy_reply_together(self):
        apps = [r.FILES, r.BROWSER, "a.desktop"]
        groups = {r.FILES: [{"files": ONE}, {"files": TWO}],
                  r.BROWSER: [{"browser": {"mode": "native", "profile": "work"}}]}
        windows = [{"app": app, "pid": pid, "id": str(pid)} for pid, app in enumerate([r.FILES, *apps], 20)]
        sessions = [(Path("dolphin_monet-" + key * 32 + "_"), pid) for key, pid in (("a", 20), ("b", 21))]

        def snapshot():
            tick = r.time.sleep.call_count
            if tick == 0:
                return []
            if tick <= misses:
                raise OSError("compositor busy")
            return windows

        for misses in (0, 1, 2):
            r.atomic_write(self.path, {"version": 4, "time": 100, "boot": "old", "handed": {"session": "new:1"},
                                       "apps": apps, "groups": groups, "done": []})
            r.time.sleep.reset_mock()
            r.window_snapshot.reset_mock()
            r.window_snapshot.side_effect = snapshot
            launch = Mock(return_value=True)
            with self.subTest(misses=misses), patch.object(f, "start", side_effect=sessions) as files, \
                    patch.object(f, "capture", side_effect={20: ONE, 21: TWO}.get), patch.object(f, "alive", return_value=True), \
                    patch.object(b, "valid", return_value=True), patch.object(b, "owner", return_value=None), \
                    patch.object(b, "prepare", return_value={"restore": False}), patch.object(b, "profile_path", return_value=None), \
                    patch.object(b, "launch", return_value=22) as browser, patch.object(b, "process_start", return_value=1), \
                    patch.object(b, "ready", return_value=(22, False)):
                result = r.restore(self.path, self.off, lambda: [], lambda _: True, launch)
                self.assertEqual(result, apps if misses < 2 else [])
                self.assertEqual(r.window_snapshot.call_count, 2 if not misses else 3)
                self.assertEqual(files.call_count, 2)
                browser.assert_called_once()
                launch.assert_called_once_with("a.desktop")
                if misses == 2:
                    pending = r.read_state(self.path)["groups"]
                    self.assertEqual([g["files_launch"]["pid"] for g in pending[r.FILES]], [20, 21])
                    self.assertEqual(pending[r.BROWSER][0]["browser_launch"]["pid"], 22)
                    self.assertTrue(all(i["retry"] for i in r.return_status(self.path, self.off)["items"]))
                else:
                    self.assertFalse(self.path.exists())

    def test_an_open_profile_does_not_suppress_a_missing_profile_or_reopen_private(self):
        self.live = [{"id": "work", "pid": 11, "app": r.BROWSER}]
        owners = {"work": 11}
        self.save(r.BROWSER, [{"browser": {"mode": "native", "profile": name}} for name in ("work", "home")]
                  + [{"browser": {"mode": "skip"}}])
        def launch(state):
            self.launches.append(state["profile"]); owners[state["profile"]] = 22
            self.live.append({"id": "home", "pid": 22, "app": r.BROWSER})
            return 22
        with patch.object(b, "valid", side_effect=lambda s: s.get("mode") == "native"), \
                patch.object(b, "owner", side_effect=lambda name: owners.get(name)), \
                patch.object(b, "prepare", return_value={"restore": False}), patch.object(b, "process_start", return_value=1), \
                patch.object(b, "launch", side_effect=launch), patch.object(b, "ready", return_value=(22, False)), \
                patch.object(b, "profile_path", return_value=None):
            self.assertEqual(self.restore(), [r.BROWSER])
        self.assertEqual(self.launches, ["home"])
        self.assertEqual(self.live[0], {"id": "work", "pid": 11, "app": r.BROWSER})
        self.assertFalse(self.path.exists())
        self.assertEqual(r.read_state(r.return_path(self.path))["items"][r.BROWSER]["status"], "partly-restored")

    def test_browser_partial_return_reuses_pending_launch_without_replaying_completed_profile(self):
        self.save(r.BROWSER, [{"browser": {"mode": "native", "profile": n}} for n in ("work", "home")])
        owners, ready = {}, {"work"}
        def launch(state):
            name = state["profile"]; pid = 10 + len(owners); owners[name] = pid; self.launches.append(name)
            self.live.append({"id": name, "pid": pid, "app": r.BROWSER}); return pid
        with patch.object(b, "valid", return_value=True), patch.object(b, "owner", side_effect=lambda n: owners.get(n)), \
                patch.object(b, "launching", return_value=True), patch.object(b, "prepare", return_value={"restore": False}), \
                patch.object(b, "process_start", return_value=1), patch.object(b, "launch", side_effect=launch), \
                patch.object(b, "ready", side_effect=lambda s, *_: (owners[s["profile"]], False) if s["profile"] in ready else None), \
                patch.object(b, "profile_path", return_value=None):
            self.assertEqual(self.restore(), [])
            groups = r.read_state(self.path)["groups"][r.BROWSER]
            self.assertEqual([g["status"] for g in groups], ["browser-opened", "unconfirmed"])
            self.assertIn("browser_launch", groups[1])
            ready.add("home")
            self.assertEqual(self.restore(), [r.BROWSER])
        self.assertEqual(self.launches, ["work", "home"])
        self.assertFalse(self.path.exists())

    def test_files_partial_return_keeps_success_and_retries_only_missing_folders(self):
        self.save(r.FILES, [{"files": ONE}, {"files": TWO}])
        states, available = {}, [False]
        def start(state):
            if state == TWO and not available[0]:
                raise OSError("drive disconnected")
            pid = 20 + len(states); states[pid] = state; self.launches.append(state)
            self.live.append({"id": str(pid), "pid": pid, "app": r.FILES})
            return Path("dolphin_monet-" + "a" * 32 + "_"), pid
        with patch.object(f, "start", side_effect=start), patch.object(f, "capture", side_effect=lambda pid: states.get(pid)), \
                patch.object(f, "alive", return_value=True):
            self.assertEqual(self.restore(), [])
            self.assertEqual(r.read_state(self.path)["groups"][r.FILES][0]["status"], "folders-restored")
            available[0] = True
            self.assertEqual(self.restore(), [r.FILES])
        self.assertEqual(self.launches, [ONE, TWO])
        self.assertEqual(len(self.live), 2)

    def test_single_files_window_without_tabs_reopens_at_its_saved_frame(self):
        frame = {"id": "old", "pid": 42, "app": r.FILES, "rect": [10, 10, 500, 400]}
        self.save(r.FILES, [{"files": None, "windows": [frame]}])
        r.atomic_write(self.path, dict(r.read_state(self.path), windows=[frame]))
        reopened = dict(frame, id="new", pid=43, rect=[0, 0, 800, 600])

        def launch(app):
            self.launches.append(app)
            self.live.append(reopened)

        args = (self.path, self.off, lambda: [], lambda _: True, launch)
        self.assertEqual(r.restore(*args), [r.FILES])
        r.place_windows.assert_called_once_with([frame], [reopened], set())
        self.assertEqual(r.restore(*args), [])
        report = r.return_status(self.path, self.off)
        self.assertEqual(report["items"][0]["status"], "files-window-opened")
        self.assertFalse(report["retry"])
        self.assertEqual(self.launches, [r.FILES])

    def test_files_fallback_leaves_existing_windows_and_uncertain_groups_alone(self):
        frame = {"id": "old", "pid": 42, "app": r.FILES}
        self.save(r.FILES, [{"files": None, "windows": [frame]}])
        r.atomic_write(self.path, dict(r.read_state(self.path), windows=[frame]))
        self.live = [dict(frame, id="existing")]
        self.assertEqual(self.restore(), [])
        self.assertEqual(r.return_status(self.path, self.off)["items"][0]["status"], "already-running")
        r.place_windows.assert_not_called()

        self.live = []
        for groups in ([{"windows": [frame]}], [{"files": {}, "windows": [frame]}],
                       [{"files": None, "windows": [frame]}, {"files": None, "windows": []}]):
            with self.subTest(groups=groups):
                self.save(r.FILES, groups)
                r.atomic_write(self.path, dict(r.read_state(self.path), windows=[frame]))
                self.assertEqual(self.restore(), [])
                report = r.read_state(r.return_path(self.path))
                self.assertEqual(report["items"][r.FILES]["status"], "unconfirmed")

    def test_cancelled_switch_reopens_only_the_files_window_that_closed(self):
        self.save(r.FILES, [{"files": ONE}, {"files": TWO}])
        self.live = [{"id": "survived", "pid": 10, "app": r.FILES}]
        def start(state):
            self.assertEqual(state, TWO)
            self.live.append({"id": "restored", "pid": 20, "app": r.FILES})
            return Path("dolphin_monet-" + "a" * 32 + "_"), 20
        with patch.object(f, "start", side_effect=start) as launch, \
                patch.object(f, "capture", side_effect=lambda pid: ONE if pid == 10 else TWO), \
                patch.object(f, "alive", return_value=True):
            self.assertEqual(self.restore(), [r.FILES])
            launch.assert_called_once()
        self.assertEqual([w["id"] for w in r.place_windows.call_args.args[1]], ["restored"])
        self.assertEqual(self.live[0]["id"], "survived")

    def test_identical_saved_files_windows_count_separately(self):
        self.save(r.FILES, [{"files": ONE}, {"files": ONE}])
        self.live = [{"id": "existing", "pid": 10, "app": r.FILES}]
        def start(state):
            self.live.append({"id": "second", "pid": 20, "app": r.FILES})
            return Path("dolphin_monet-" + "a" * 32 + "_"), 20
        with patch.object(f, "start", side_effect=start) as launch, patch.object(f, "capture", return_value=ONE), \
                patch.object(f, "alive", return_value=True):
            self.assertEqual(self.restore(), [r.FILES])
            launch.assert_called_once()

    def test_existing_shared_process_windows_each_satisfy_one_group(self):
        self.save(r.FILES, [{"files": ONE}, {"files": ONE}])
        self.live = [{"id": name, "pid": 10, "app": r.FILES} for name in ("first", "second")]
        with patch.object(f, "capture", return_value=[{"id": w["id"], "files": ONE} for w in self.live]), \
                patch.object(f, "start") as start:
            self.assertEqual(self.restore(), [])
            self.assertFalse(self.path.exists())
            start.assert_not_called()
            r.place_windows.assert_not_called()

    def test_pending_receipt_reserves_its_window_before_identical_sibling_can_match(self):
        receipt = {"boot": "new", "pid": 20, "session": "dolphin_monet-" + "a" * 32 + "_"}
        self.save(r.FILES, [{"files": ONE}, {"files": ONE, "files_launch": receipt}])
        self.live = [{"id": "pending", "pid": 20, "app": r.FILES}]
        def start(state):
            self.live.append({"id": "new", "pid": 30, "app": r.FILES})
            return Path("dolphin_monet-" + "b" * 32 + "_"), 30
        with patch.object(f, "capture", return_value=ONE), patch.object(f, "alive", return_value=True), \
                patch.object(f, "start", side_effect=start) as launch:
            self.assertEqual(self.restore(), [r.FILES])
            launch.assert_called_once()
        self.assertEqual(len(self.live), 2)

    def test_retry_launches_other_apps_before_probing_pending_files_once(self):
        receipt = {"boot": "new", "pid": 20, "session": "dolphin_monet-" + "a" * 32 + "_"}
        apps = [r.FILES, "a.desktop"]
        groups = [{"files": TWO, "status": "folders-restored"}, {"files": ONE, "files_launch": receipt}]
        r.atomic_write(self.path, {"version": 4, "boot": "old", "time": 100, "handed": {"session": "new:1"},
                                   "apps": apps, "groups": {r.FILES: groups}})
        self.live = [{"app": r.FILES, "id": "pending", "pid": 20},
                     {"app": r.FILES, "id": "unrelated", "pid": 40}]
        events = []

        def launch(app):
            events.append(("launch", app))
            self.live.append({"app": app, "id": "new", "pid": 30})

        def capture(pid):
            events.append(("capture", pid))
            return ONE

        with patch.object(f, "capture", side_effect=capture), patch.object(f, "alive", return_value=True), \
                patch.object(f, "start") as start:
            self.assertEqual(r.restore(self.path, self.off, lambda: [r.FILES], lambda _: True, launch), apps)
            start.assert_not_called()
        self.assertEqual(events, [("launch", "a.desktop"), ("capture", 20)])
        self.assertFalse(self.path.exists())

    def test_existing_files_matches_do_not_wait_for_an_unrelated_busy_process(self):
        apps = [r.FILES, "a.desktop"]
        groups = [{"files": ONE}, {"files": TWO}]
        r.atomic_write(self.path, {"version": 4, "boot": "old", "time": 100, "handed": {"session": "new:1"},
                                   "apps": apps, "groups": {r.FILES: groups}})
        self.live = [{"app": r.FILES, "id": name, "pid": pid}
                     for name, pid in (("first", 10), ("second", 10), ("busy", 40))]
        events = []

        def capture(pid, *, windows=False):
            events.append(("capture", pid, windows))
            if pid == 10:
                return [{"id": "second", "files": TWO}, {"id": "first", "files": ONE}]

        def launch(app):
            events.append(("launch", app))
            self.live.append({"app": app, "id": "new", "pid": 30})

        with patch.object(f, "capture", side_effect=capture), patch.object(f, "start") as start:
            self.assertEqual(r.restore(self.path, self.off, lambda: [r.FILES], lambda _: True, launch), ["a.desktop"])
            start.assert_not_called()
        self.assertEqual(events, [("capture", 10, True), ("launch", "a.desktop")])
        self.assertFalse(self.path.exists())

    def test_existing_files_probe_reuses_a_later_groups_layout_and_stops_at_the_last_match(self):
        self.save(r.FILES, [{"files": ONE}, {"files": TWO}])
        self.live = [{"app": r.FILES, "id": str(pid), "pid": pid} for pid in (10, 20, 30)]
        with patch.object(f, "capture", side_effect={10: TWO, 20: ONE}.get) as capture, patch.object(f, "start") as start:
            self.assertEqual(self.restore(), [])
            self.assertEqual([call.args[0] for call in capture.call_args_list], [10, 20])
            start.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_existing_files_tabs_still_loading_do_not_trigger_duplicate_windows(self):
        for count in (1, 2):
            with self.subTest(windows=count):
                self.save(r.FILES, [{"files": state} for state in (ONE, TWO)[:count]])
                self.live = [{"app": r.FILES, "pid": 10, "id": "{%08d-1111-2222-3333-444444444444}" % i}
                             for i in range(count)]
                clock = 0.0

                def wait(delay):
                    nonlocal clock
                    clock += delay

                def native(pid, *, windows=False):
                    if clock < 0.080:
                        return True, None
                    states = [{"id": w["id"], "files": state} for w, state in zip(self.live, (ONE, TWO))]
                    return True, states if windows else ONE

                with patch.object(f.time, "monotonic", side_effect=lambda: clock), \
                        patch.object(f.time, "sleep", side_effect=wait), patch.object(f, "capture_native", side_effect=native), \
                        patch.object(f, "capture", side_effect=f.capture_ready) as capture, \
                        patch.object(f, "start", side_effect=OSError) as launch:
                    self.assertEqual(self.restore(), [])
                    launch.assert_not_called()
                    capture.assert_called_once_with(10, **({"windows": True} if count == 2 else {}))
                    self.assertFalse(self.path.exists())

    def test_slow_existing_files_window_does_not_duplicate_or_delay_another_app(self):
        r.atomic_write(self.path, {"version": 4, "boot": "old", "time": 100, "handed": {"session": "new:1"},
                                   "apps": [r.FILES, "a.desktop"], "groups": {r.FILES: [{"files": ONE}]}})
        self.live = [{"app": r.FILES, "pid": 10, "id": "existing"}]
        events = []

        def loading(pid, state):
            events.append(("probe", pid, state))
            yield
            yield
            events.append(("ready", pid))
            return True

        def launch(app):
            events.append(("launch", app))
            self.live.append({"app": app, "pid": 20, "id": "new"})

        with patch.object(f, "capture", return_value=None), patch.object(f, "settling_folder", side_effect=loading), \
                patch.object(f, "start", side_effect=OSError) as start:
            self.assertEqual(r.restore(self.path, self.off, lambda: [r.FILES], lambda _: True, launch), ["a.desktop"])
            start.assert_not_called()
        self.assertEqual(events, [("probe", 10, ONE), ("launch", "a.desktop"), ("ready", 10)])
        self.assertFalse(self.path.exists())

    def test_slow_folder_cannot_claim_a_changed_window_or_hide_an_unverified_restore(self):
        for outcome in ("closed", "changed-id", "changed-pid", "sibling", "unverified", "off"):
            with self.subTest(outcome=outcome):
                self.save(r.FILES, [{"files": ONE}])
                self.live = [{"app": r.FILES, "pid": 10, "id": "existing"}]

                def loading(pid, state):
                    yield
                    if outcome == "closed":
                        self.live.clear()
                    elif outcome == "changed-id":
                        self.live[0] = dict(self.live[0], id="replacement")
                    elif outcome == "changed-pid":
                        self.live[0] = dict(self.live[0], pid=11)
                    elif outcome == "sibling":
                        self.live.append(dict(self.live[0], id="second"))
                    elif outcome == "off":
                        self.off.touch()
                    return outcome != "unverified"

                with patch.object(f, "capture", return_value=None), patch.object(f, "settling_folder", side_effect=loading), \
                        patch.object(f, "start", side_effect=OSError) as start:
                    self.restore()
                    if outcome == "off":
                        start.assert_not_called()
                        self.assertFalse(self.path.exists())
                    else:
                        start.assert_called_once_with(ONE)
                        self.assertTrue(self.path.exists())

    def test_unclaimed_files_window_still_matches_beside_a_same_process_survivor(self):
        frames = [{"id": name, "app": r.FILES, "pid": 10} for name in ("survivor", "closed")]
        groups = [{"files": ONE, "windows": [frames[0]]}, {"files": TWO, "windows": [frames[1]]}]
        r.atomic_write(self.path, {"version": 4, "boot": "new", "time": 100, "handed": {"session": "new:1"},
                                   "apps": [r.FILES], "groups": {r.FILES: groups}})
        self.live = [frames[0], dict(frames[1], id="replacement")]
        # Both show the same folders now. The survivor is already taken by ID.
        views = [{"id": frame["id"], "files": TWO} for frame in self.live]
        with patch.object(f, "capture", return_value=views) as capture, patch.object(f, "start") as start:
            self.assertEqual(self.restore(), [])
            capture.assert_called_once_with(10, windows=True)
            start.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_completed_files_sibling_claims_its_matching_window_before_retry(self):
        self.save(r.FILES, [{"files": ONE}, {"files": ONE, "status": "folders-restored"}])
        self.live = [{"id": "completed", "app": r.FILES, "pid": 10}]
        with patch.object(f, "capture", return_value=ONE), patch.object(f, "start", side_effect=OSError("busy")) as start:
            self.assertEqual(self.restore(), [])
            start.assert_called_once_with(ONE)
        groups = r.read_state(self.path)["groups"][r.FILES]
        self.assertEqual([g["status"] for g in groups], ["unconfirmed", "folders-restored"])

    def test_retry_reserves_the_completed_files_window_after_its_tabs_change(self):
        for existing in (False, True):
            for other_open in (False, True):
                with self.subTest(existing=existing, other_open=other_open):
                    # The first window returns but the second cannot start yet.
                    # If both were identical, the user also opens a matching one before Retry.
                    second = ONE if other_open else TWO
                    self.save(r.FILES, [{"files": state, "windows": [{"app": r.FILES, "id": name}]}
                                        for state, name in ((ONE, "first"), (second, "second"))])
                    self.live = [{"app": r.FILES, "id": "returned", "pid": 10}] if existing else []
                    views = {10: ONE}
                    def start(state):
                        if self.live and not ready:
                            raise OSError("Files busy")
                        pid, name = (20, "later") if ready else (10, "returned")
                        views[pid] = state
                        self.live.append({"app": r.FILES, "id": name, "pid": pid})
                        return Path("dolphin_monet-" + "a" * 32 + "_"), pid
                    ready = False
                    with patch.object(f, "capture", side_effect=views.get) as capture, patch.object(f, "alive", return_value=True), \
                            patch.object(f, "start", side_effect=start) as launch:
                        self.assertEqual(self.restore(), [])
                        self.assertEqual(len(self.live), 1)
                        views[10] = TWO  # The user navigates the confirmed window elsewhere.
                        if other_open:
                            views[20] = ONE
                            self.live.append({"app": r.FILES, "id": "later", "pid": 20})
                        ready = True
                        capture.reset_mock(); launch.reset_mock(); r.place_windows.reset_mock()
                        self.restore()
                        self.assertEqual([w["id"] for w in self.live], ["returned", "later"])
                        capture.assert_called_once_with(20)
                        if other_open:
                            launch.assert_not_called()
                            r.place_windows.assert_not_called()
                        else:
                            launch.assert_called_once_with(second)
                            self.assertEqual(r.place_windows.call_args.args[0][0]["id"], "second")
                        self.assertFalse(self.path.exists())

    def test_closed_files_receipt_cannot_claim_an_unrelated_window_on_retry(self):
        for boot, pid, ident in (("new", 10, "changed"), ("new", 20, "returned"), ("earlier", 10, "returned")):
            with self.subTest(boot=boot, pid=pid, ident=ident):
                owner = {"boot": boot, "pid": 10, "id": "returned"}
                self.save(r.FILES, [{"files": ONE, "status": "folders-restored", "files_owner": owner}, {"files": ONE}])
                if boot == "earlier":  # An unfinished return survived another restart.
                    r.atomic_write(self.path, dict(r.read_state(self.path), version=4, handed={"session": "earlier:1"}))
                self.live = [{"app": r.FILES, "pid": pid, "id": ident}]
                with patch.object(f, "capture", return_value=ONE), patch.object(f, "start", side_effect=OSError) as launch:
                    self.restore()
                launch.assert_not_called()
                self.assertFalse(self.path.exists())

    def test_cancelled_trip_keeps_a_closed_survivor_from_claiming_its_replacement(self):
        survived = {"id": "stayed-open", "app": r.FILES, "pid": 10}
        self.save(r.FILES, [{"files": ONE, "windows": [survived]}, {"files": ONE}])
        r.atomic_write(self.path, dict(r.read_state(self.path), version=3, boot="new", cancelled_boot="new", id="a" * 32))
        self.live = [survived]
        with patch.object(f, "capture", return_value=ONE), patch.object(f, "start", side_effect=OSError) as launch:
            self.restore()
            launch.assert_called_once_with(ONE)
            self.live = [dict(survived, id="replacement")]
            self.restore()
            launch.assert_called_once()  # The replacement already satisfies the missing group.
        self.assertFalse(self.path.exists())

    def test_disabling_restore_during_a_slow_files_probe_prevents_a_launch(self):
        self.save(r.FILES, [{"files": ONE}])
        self.live = [{"app": r.FILES, "id": "existing", "pid": 10}]
        def capture(pid):
            self.off.touch()
            return TWO
        with patch.object(f, "capture", side_effect=capture), patch.object(f, "start", side_effect=OSError) as launch:
            self.assertEqual(self.restore(), [])
        launch.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_same_process_survivors_keep_changed_tabs_and_closed_sibling_reopens(self):
        frames = [{"id": name, "app": r.FILES, "pid": 10} for name in ("closed", "first", "second")]
        self.save(r.FILES, [{"files": ONE, "windows": [w]} for w in frames])
        state = r.read_state(self.path)
        state.update(version=3, boot="new", cancelled_boot="new", id="a" * 32)
        r.atomic_write(self.path, state)
        self.live = frames[1:]
        def capture(pid, **kwargs):
            return [{"id": w["id"], "files": TWO} for w in frames[1:]] if kwargs else ONE
        def start(state):
            self.live.append({"id": "restored", "pid": 20, "app": r.FILES})
            return Path("dolphin_monet-" + "a" * 32 + "_"), 20
        with patch.object(f, "capture", side_effect=capture) as probe, patch.object(f, "alive", return_value=True), \
                patch.object(f, "start", side_effect=start) as launch:
            self.assertEqual(self.restore(), [r.FILES])
            launch.assert_called_once()
            probe.assert_called_once_with(20)
        self.assertEqual([w["id"] for w in r.place_windows.call_args.args[0]], ["closed"])

    def test_cancelled_identical_folders_keep_the_survivors_identity_and_the_closed_windows_position(self):
        self.save(r.FILES, [{"files": ONE, "windows": [{"id": "closed", "app": r.FILES}]},
                            {"files": ONE, "windows": [{"id": "survived", "app": r.FILES}]}])
        state = r.read_state(self.path)
        state.update(version=3, boot="new", cancelled_boot="new", id="a" * 32)
        r.atomic_write(self.path, state)
        self.live = [{"id": "survived", "pid": 10, "app": r.FILES}]
        def start(state):
            self.live.append({"id": "restored", "pid": 20, "app": r.FILES})
            return Path("dolphin_monet-" + "a" * 32 + "_"), 20
        with patch.object(f, "start", side_effect=start) as launch, patch.object(f, "capture", return_value=ONE), \
                patch.object(f, "alive", return_value=True):
            self.assertEqual(self.restore(), [r.FILES]); launch.assert_called_once()
        self.assertEqual([w["id"] for w in r.place_windows.call_args.args[0]], ["closed"])

    def test_malformed_group_cannot_fall_back_to_a_default_profile(self):
        for groups in (None, [], [None], [{}] * (r.MAX_APPS + 1)):
            self.save(r.BROWSER, groups)
            with patch.object(b, "launch") as launch:
                self.assertEqual(self.restore(), [])
                launch.assert_not_called()

    def test_off_can_discard_malformed_files_groups(self):
        self.save(r.FILES, None)
        self.off.touch()
        self.assertEqual(self.restore(), [])
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
