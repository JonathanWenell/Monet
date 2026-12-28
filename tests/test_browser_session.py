"""Native browser recovery must never switch profiles or resurrect private data."""
import copy
import ctypes
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tests.test_resume import r

b = r.browser_helper()


def fixture():
    return {"session": {"startTime": 1000, "lastUpdate": 5000},
            "windows": [{"tabs": [{"entries": [{"url": "https://example.test/one"}], "index": 1, "pinned": True},
                                  {"entries": [{"url": "https://example.test/two"}], "index": 1}]}],
            "cookies": [{"value": "secret-cookie"}], "_closedWindows": [{"url": "closed-private-data"}]}


class BrowserSession(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "zen"
        self.profile = self.root / "work profile"
        self.profile.mkdir(parents=True)
        p = patch.object(b, "root", return_value=self.root)
        p.start(); self.addCleanup(p.stop)
        # These synthetic profile owners predate the fixture saves.
        p = patch.object(b, "process_start", return_value=1)
        self.started = p.start(); self.addCleanup(p.stop)
        self.saved = {"mode": "native", "profile": "work profile", "session": 1000, "updated": 5000, "windows": 1, "tabs": 2, "restore": True}

    def test_metadata_has_no_urls_cookies_titles_or_closed_tabs(self):
        state = b.summary(fixture())
        encoded = json.dumps(state)
        self.assertEqual(state["tabs"], 2)
        for secret in ("example.test", "secret-cookie", "closed-private-data"):
            self.assertNotIn(secret, encoded)
        changed = fixture()
        changed["windows"][0]["tabs"].reverse()
        self.assertNotEqual(state["digest"], b.summary(changed)["digest"])
        self.assertEqual(state["content_digest"], b.summary(changed)["content_digest"])

    def test_zen_placeholder_is_not_a_user_blank_tab(self):
        state = fixture()
        expected = b.summary(state)
        state["windows"][0]["tabs"].insert(1, {"entries": [{"url": "about:blank"}], "zenIsEmpty": True})
        self.assertEqual(b.summary(state), expected)
        state["windows"][0]["tabs"][1]["zenIsEmpty"] = False
        self.assertEqual(b.summary(state)["tabs"], expected["tabs"] + 1)
        state["windows"][0]["tabs"][1].update(zenIsEmpty=True, groupId="saved-split")
        self.assertEqual(b.summary(state)["tabs"], expected["tabs"] + 1)

    def test_private_or_unsupported_payload_never_enters_native_restore(self):
        for flag in ("isPrivate", "isZenUnsynced"):
            state = fixture(); state["windows"][0][flag] = True
            self.assertIsNone(b.summary(state))
        state = fixture(); state["windows"][0]["tabs"][0]["isPrivate"] = True
        self.assertIsNone(b.summary(state))
        for malformed in ({}, {"windows": None}, dict(fixture(), session={"startTime": float("nan"), "lastUpdate": 1})):
            self.assertIsNone(b.summary(malformed))

    def test_profiles_are_confined_and_missing_profiles_are_not_created(self):
        for name in ("../elsewhere", str(self.root), "", None, "missing", "bad\nprofile"):
            self.assertIsNone(b.profile_path(name))
        self.assertEqual(b.profile_path("work profile"), self.profile.resolve())
        if os.name != "nt":
            (self.root / "escape").symlink_to(self.root.parent, target_is_directory=True)
            self.assertIsNone(b.profile_path("escape"))

    def test_capture_rejects_previous_run_or_multiple_profiles(self):
        frames = [{"app": b.APP, "pid": 42}]
        state = dict(b.summary(fixture()), written=500)
        with patch.object(b, "profile_for_pid", return_value="work profile"), \
                patch.object(b, "private_start", return_value=False), \
                patch.object(b, "snapshot", return_value=state), patch.object(b, "process_start", return_value=400):
            self.assertEqual(b.capture(frames), self.saved)
            state["written"] = 300
            self.assertEqual(b.capture(frames), {"mode": "skip"})
            self.assertEqual(b.capture(frames + [{"app": b.APP, "pid": 43}]), {"mode": "skip"})

    def test_deleted_or_replaced_native_session_is_not_resurrected(self):
        with patch.object(b, "snapshot", return_value=None):
            self.assertIsNone(b.prepare(self.saved))
        state = b.summary(fixture())
        with patch.object(b, "snapshot", return_value=dict(state, session=2000)):
            self.assertIsNone(b.prepare(self.saved))
        with patch.object(b, "snapshot", return_value=state):
            self.assertEqual(b.prepare(self.saved)["digest"], state["digest"])

    def test_multiple_synced_windows_verify_what_zen_will_actually_restore(self):
        state = fixture(); state["windows"].append(copy.deepcopy(state["windows"][0]))
        state["windows"][1]["tabs"][1]["entries"][0]["url"] = "https://example.test/newer"
        sidebar = {"lastCollected": 6000, "tabs": state["windows"][1]["tabs"]}
        expected = copy.deepcopy(state)
        expected["windows"][0]["tabs"] = copy.deepcopy(sidebar["tabs"])
        with patch.object(b, "read_session", return_value=sidebar):
            self.assertEqual(b.restored_summary(self.profile, state), b.summary(state))
            (self.profile / "prefs.js").write_text('user_pref("zen.window-sync.sync-only-pinned-tabs", false);\n')
            self.assertEqual(b.restored_summary(self.profile, state)["digest"], b.summary(expected)["digest"])
            (self.profile / "user.js").write_text('user_pref("zen.window-sync.enabled", false);\n')
            self.assertEqual(b.restored_summary(self.profile, state), b.summary(state))
            (self.profile / "user.js").write_text('user_pref("zen.window-sync.sync-only-pinned-tabs", true);\n')
            self.assertEqual(b.restored_summary(self.profile, state), b.summary(state))
        for bad in (None, {"lastCollected": float("nan"), "tabs": []}, {"lastCollected": 1, "tabs": []},
                    {"lastCollected": 6000, "tabs": [{"isPrivate": True}]}):
            with patch.object(b, "read_session", return_value=bad):
                self.assertIsNone(b.restored_summary(self.profile, state))

    def test_regular_tabs_stay_in_their_own_window_and_unsynced_windows_keep_their_pins(self):
        state = fixture()
        state["windows"].append({"tabs": [{"entries": [{"url": "about:blank#second"}]}]})
        state["windows"].append({"tabs": [{"entries": [{"url": "about:blank#third"}], "pinned": True}],
                                 "isZenUnsynced": True})
        sidebar = {"lastCollected": 6000, "tabs": state["windows"][0]["tabs"]}
        expected = copy.deepcopy(state)
        expected["windows"][1]["tabs"].insert(0, sidebar["tabs"][0])
        with patch.object(b, "read_session", return_value=sidebar):
            self.assertEqual(b.restored_summary(self.profile, state), b.summary(expected, allow_unsynced=True))
            (self.profile / "user.js").write_text('user_pref("zen.session-store.restore-unsynced-windows", false);\n')
            self.assertIsNone(b.restored_summary(self.profile, state))
            (self.profile / "user.js").unlink()
            state["windows"][2]["isPrivate"] = True
            self.assertIsNone(b.restored_summary(self.profile, state))

    def test_start_preserves_browser_preferences_and_uses_original_profile(self):
        prefs = self.profile / "prefs.js"
        prefs.write_text('user_pref("browser.startup.page", 0);\n')
        original = prefs.read_bytes()
        self.assertEqual(b.prepare(self.saved), {"restore": False})
        with patch.object(b, "owner", return_value=None), patch.object(b.subprocess, "Popen") as start:
            start.return_value.pid = 42
            self.assertEqual(b.launch(self.saved), 42)
            self.assertEqual(start.call_args.args[0], ["flatpak", "run", b.FLATPAK, "--new-instance", "--profile", str(self.profile.resolve())])
            self.assertEqual(prefs.read_bytes(), original)
        with patch.object(b, "owner", return_value=42), patch.object(b.subprocess, "Popen") as start:
            with self.assertRaises(OSError): b.launch(self.saved)
            start.assert_not_called()

    def test_private_preference_and_startup_preference_override_are_respected(self):
        (self.profile / "prefs.js").write_text('user_pref("browser.startup.page", 0);\n')
        self.assertFalse(b.native_enabled(self.profile))
        (self.profile / "user.js").write_text('user_pref("browser.startup.page", 3);\n')
        self.assertTrue(b.native_enabled(self.profile))
        (self.profile / "user.js").write_text('user_pref("browser.privatebrowsing.autostart", true);\n')
        self.assertIsNone(b.prepare(self.saved))

    def test_unreadable_preferences_do_not_count_as_disabling_tab_restore(self):
        prefs = self.profile / "prefs.js"
        prefs.write_bytes(b"\xff")
        receipt = {"started": 500, "expected": b.summary(fixture())}
        with patch.object(b, "owner", return_value=42):
            checks = b.readiness(self.saved, receipt)
            self.assertIsNone(next(checks))
            prefs.write_text('user_pref("browser.startup.page", 0);\n')
            self.assertEqual(next(checks), (42, False))
            self.assertIsNone(b.ready(self.saved, dict(receipt, expected={"windows": 2})))

    def test_native_reordering_is_verified_without_accepting_missing_or_replaced_tabs(self):
        original = fixture()
        original['windows'][0]['tabs'].append(copy.deepcopy(original['windows'][0]['tabs'][0]))
        expected = b.summary(original)
        changed = copy.deepcopy(original); changed['windows'][0]['tabs'].reverse()
        receipt = {'started':600, 'expected':{k:expected[k] for k in ('digest','content_digest','windows','tabs')}}
        with patch.object(b, 'owner', return_value=42), patch.object(b, 'native_enabled', return_value=True):
            with patch.object(b, 'snapshot', return_value=dict(b.summary(changed), written=700)):
                self.assertEqual(b.ready(self.saved, receipt), (42, True))
            for state in [fixture(), copy.deepcopy(changed)]:
                if len(state['windows'][0]['tabs']) == 3:
                    state['windows'][0]['tabs'][0] = copy.deepcopy(state['windows'][0]['tabs'][1])
                with patch.object(b, 'snapshot', return_value=dict(b.summary(state), written=700)):
                    self.assertIsNone(b.ready(self.saved,receipt))

    def test_verification_does_not_merge_separate_windows_with_the_same_total_tabs(self):
        state = fixture()
        state['windows'] = [{'tabs':[state['windows'][0]['tabs'][0]]}, {'tabs':[state['windows'][0]['tabs'][1]]}]
        expected = b.summary(state)
        receipt = {'started':600,'expected':{k:expected[k] for k in ('digest','content_digest','windows','tabs')}}
        with patch.object(b, 'owner', return_value=42), patch.object(b, 'native_enabled', return_value=True), \
                patch.object(b, 'snapshot', return_value=dict(b.summary(fixture()), written=700)):
            self.assertIsNone(b.ready(self.saved,receipt))

    def test_ready_requires_new_native_write_and_matching_tabs(self):
        state = dict(b.summary(fixture()), written=600)
        receipt = {"started": 500, "expected": state}
        with patch.object(b, "owner", return_value=42), patch.object(b, "snapshot", return_value=state):
            self.assertEqual(b.ready(self.saved, receipt), (42, True))
            self.assertIsNone(b.ready(self.saved, dict(receipt, started=700)))
            self.assertIsNone(b.ready(self.saved, dict(receipt, expected={"digest": "wrong"})))

    def test_waiting_skips_repeated_decodes_but_not_file_replacements_or_owner_changes(self):
        recovery = self.profile / "sessionstore-backups/recovery.jsonlz4"
        recovery.parent.mkdir()
        recovery.touch()
        with patch.object(b.time, "monotonic", return_value=0) as clock, \
                patch.object(b, "ready", side_effect=[None, None, (42, True), None]) as ready:
            checks = b.readiness(self.saved, {})
            for _ in range(5):
                self.assertIsNone(next(checks))
            self.assertEqual(ready.call_count, 1)
            (self.profile / "new").touch()
            (self.profile / "new").replace(recovery)
            self.assertIsNone(next(checks))
            self.assertEqual(ready.call_count, 2)
            clock.return_value = 2
            self.assertEqual(next(checks), (42, True))
            self.assertIsNone(next(checks))  # Success isn't cached.

    def test_replacement_owner_needs_its_own_write_before_placement(self):
        recovery = self.profile / "sessionstore-backups/recovery.jsonlz4"
        recovery.parent.mkdir()
        recovery.touch()
        written = recovery.stat().st_mtime
        receipt = {"started": written - 5, "expected": b.summary(fixture())}
        with patch.object(b, "owner", return_value=42) as owner, patch.object(b, "read_session", return_value=fixture()):
            checks = b.readiness(self.saved, receipt)
            self.assertEqual(next(checks), (42, True))
            owner.return_value = 43
            self.started.return_value = written + 1
            self.assertIsNone(next(checks))
            os.utime(recovery, (written + 2, written + 2))
            self.assertEqual(next(checks), (43, True))
            self.started.return_value = 0
            self.assertIsNone(next(checks))

    def test_waiting_for_placement_reuses_the_summary_but_rechecks_the_owner(self):
        recovery = self.profile / "sessionstore-backups/recovery.jsonlz4"
        recovery.parent.mkdir()
        recovery.touch()
        receipt = {"started": 500, "expected": b.summary(fixture())}
        original = copy.deepcopy(receipt)
        with patch.object(b, "owner", return_value=42) as owner, patch.object(b, "read_session", return_value=fixture()) as read:
            checks = b.readiness(self.saved, receipt)
            for _ in range(14):  # Twelve caption checks and two stable frames.
                self.assertEqual(next(checks), (42, True))
            owner.return_value = None
            self.assertIsNone(next(checks))
            self.assertEqual(owner.call_count, 15)
            read.assert_called_once_with(recovery)
            self.assertEqual(receipt, original)
            # Another launch gets its own fresh verification.
            owner.return_value = 43
            self.assertEqual(next(b.readiness(self.saved, receipt)), (43, True))
            self.assertEqual(read.call_count, 2)

    def test_placement_checks_the_live_lock_first_and_rescans_if_the_pid_changes_profile(self):
        recovery = self.profile / "sessionstore-backups/recovery.jsonlz4"
        recovery.parent.mkdir()
        recovery.touch()
        processes = [Path("/proc") / str(pid) for pid in (10, 20, 30)]
        for restore in (True, False):
            receipt = {"started": 500, "expected": b.summary(fixture()) if restore else {"restore": False}}
            locks = {30: "work profile"}
            with self.subTest(restore=restore), patch.object(b.Path, "iterdir", return_value=processes) as scans, \
                    patch.object(b, "profile_for_pid", side_effect=locks.get) as profile, \
                    patch.object(b, "read_session", return_value=fixture()):
                checks = b.readiness(self.saved, receipt)
                self.assertEqual(next(checks), (30, restore))
                profile.reset_mock()
                self.assertEqual(next(checks), (30, restore))
                profile.assert_called_once_with(30)
                self.assertEqual(scans.call_count, 1)
                # The PID is still live but now belongs to another profile.
                locks.update({30: "different", 10: "work profile"})
                self.assertEqual(next(checks), (10, restore))
                self.assertEqual(scans.call_count, 2)
                locks.clear()
                self.assertIsNone(next(checks))
                self.assertEqual(scans.call_count, 3)

    def test_placement_rechecks_replaced_tabs_preferences_and_deleted_saves(self):
        recovery = self.profile / "sessionstore-backups/recovery.jsonlz4"
        recovery.parent.mkdir()
        recovery.touch()
        receipt = {"started": 500, "expected": b.summary(fixture())}
        with patch.object(b, "owner", return_value=42), patch.object(b, "read_session", return_value=fixture()) as read:
            checks = b.readiness(self.saved, receipt)
            self.assertEqual(next(checks), (42, True))
            replacement = self.profile / "new"
            replacement.touch()
            stamp = recovery.stat().st_mtime_ns
            os.utime(replacement, ns=(stamp, stamp))
            replacement.replace(recovery)  # Same length and timestamp, different file.
            read.return_value["windows"][0]["tabs"].pop()
            self.assertIsNone(next(checks))
            prefs = self.profile / "user.js"
            prefs.write_text('user_pref("browser.startup.page", 0);\n')
            self.assertEqual(next(checks), (42, False))  # Normal launch without tab restoration.
            prefs.unlink()
            self.assertIsNone(next(checks))
            read.return_value = fixture()
            recovery.write_bytes(b"updated")
            self.assertEqual(next(checks), (42, True))
            recovery.unlink()
            self.assertIsNone(next(checks))

    def test_incomplete_decode_retries_and_a_cached_summary_still_needs_a_fresh_save(self):
        recovery = self.profile / "sessionstore-backups/recovery.jsonlz4"
        recovery.parent.mkdir()
        recovery.touch()
        receipt = {"started": 500, "expected": b.summary(fixture())}
        with patch.object(b, "owner", return_value=42), patch.object(b.time, "monotonic", return_value=0) as clock, \
                patch.object(b, "read_session", side_effect=[None, fixture()]):
            checks = b.readiness(self.saved, receipt)
            self.assertIsNone(next(checks))
            clock.return_value = 2
            self.assertEqual(next(checks), (42, True))
            receipt["started"] = recovery.stat().st_mtime + 1
            self.assertIsNone(next(checks))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "Unix profile files")
    def test_stale_session_and_preference_pipes_never_block_login(self):
        os.mkfifo(self.profile / "sessionstore.jsonlz4")
        os.mkfifo(self.profile / "prefs.js")
        # Bound the regression itself: a blocking open would hang the suite.
        check = """
import runpy, sys
from pathlib import Path
browser = runpy.run_path(sys.argv[1])
profile = Path(sys.argv[2])
assert browser["snapshot"](profile) is None
assert browser["private_profile"](profile) is True
assert browser["native_enabled"](profile) is False
"""
        try:
            subprocess.run([sys.executable, "-I", "-B", "-c", check, b.__file__, self.profile], check=True, timeout=4)
        except subprocess.TimeoutExpired:
            self.fail("A browser file blocked waiting for a writer")
        # Normal linked preferences still take precedence over defaults.
        (self.profile / "prefs.js").unlink()
        linked = self.profile / "custom.js"
        linked.write_text('user_pref("browser.startup.page", 0);\n')
        (self.profile / "prefs.js").symlink_to(linked)
        self.assertFalse(b.private_profile(self.profile))
        self.assertFalse(b.native_enabled(self.profile))

    def test_a_replacement_cannot_give_stale_contents_a_new_timestamp(self):
        path = self.profile / "sessionstore.jsonlz4"
        path.touch()
        def replaced(source):
            newer = self.profile / "new"
            newer.touch()
            newer.replace(source)
            return fixture()
        with patch.object(b, "read_session", side_effect=replaced):
            self.assertIsNone(b.snapshot(self.profile))

    def test_jsonlz4_limits_corruption_and_real_round_trip(self):
        path = self.profile / "sessionstore.jsonlz4"
        for data in (b"not lz4", b"mozLz40\0" + struct.pack("<I", b.LIMIT + 1),
                     b"mozLz40\0" + struct.pack("<I", 10) + b"invalid"):
            path.write_bytes(data); self.assertIsNone(b.read_session(path))
        try: library = ctypes.CDLL("liblz4.so.1")
        except OSError: self.skipTest("Linux LZ4 runtime")
        source = json.dumps(fixture()).encode()
        output = ctypes.create_string_buffer(len(source) * 2)
        compress = library.LZ4_compress_default
        compress.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        size = compress(source, output, len(source), len(output))
        self.assertGreater(size, 0)
        path.write_bytes(b"mozLz40\0" + struct.pack("<I", len(source)) + output.raw[:size])
        self.assertEqual(b.read_session(path), fixture())


@unittest.skipIf(os.name == "nt", "Linux restore lock")
@unittest.skipUnless(sys.platform == 'linux', 'native Linux process/profile descriptors')
class ProfileIdentity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'host' / '.zen'; self.root.mkdir(parents=True)
        self.patch = patch.object(b, 'root', return_value=self.root); self.patch.start(); self.addCleanup(self.patch.stop)

    def opened(self, name, linked=True, *, busy_fds=0):
        profile = self.root / name; profile.mkdir(parents=True)
        lock = profile / '.parentlock'; lock.touch()
        # A bind mount exposes the same file under another path inside Flatpak.
        # A hard link reproduces that path/inode relationship without a mount.
        namespace = Path(self.temp.name) / 'sandbox' / '.zen' / name
        namespace.mkdir(parents=True)
        visible = namespace / '.parentlock'
        if linked: os.link(lock, visible)
        else: visible.touch()
        process = subprocess.Popen(['zen', '-u', '-c',
            'import os, sys; held=[os.open(os.devnull, os.O_RDONLY) for _ in range(int(sys.argv[2]))]; '
            'f=open(sys.argv[1], "rb"); print("ready", flush=True); sys.stdin.buffer.read()', str(visible), str(busy_fds)],
            executable=sys.executable, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        def cleanup():
            process.kill(); process.communicate(timeout=3)
        self.addCleanup(cleanup)
        self.assertEqual(process.stdout.readline(), b'ready\n')
        return process, visible

    def test_flatpak_visible_profile_path_matches_the_actual_open_file(self):
        process, _ = self.opened('work profile')
        self.assertEqual(b.profile_for_pid(process.pid), 'work profile')
        self.assertEqual(b.owner('work profile'), process.pid)

    def test_capture_rejects_a_save_just_before_the_browser_started(self):
        (self.root / "work").mkdir()
        frames = [{"app": b.APP, "pid": 42}]
        records = {"/proc/42/stat": "42 (zen) S " + "0 " * 18 + "1250", "/proc/stat": "btime 1000"}
        state = dict(b.summary(fixture()), written=1013.15)
        # Boot was at 1000.75. The browser's first tick covers 1013.25–1013.26.
        with patch.object(b.Path, "read_text", lambda path: records[str(path)]), \
                patch.object(b.os, "sysconf", return_value=100), patch.object(b.time, "time", return_value=1061), \
                patch.object(b.time, "clock_gettime", return_value=60.25), \
                patch.object(b, "profile_for_pid", return_value="work"), patch.object(b, "private_start", return_value=False), \
                patch.object(b, "snapshot", return_value=state):
            self.assertEqual(b.process_start(42), 1012.5)  # Existing launch receipt identity.
            self.assertEqual(b.capture(frames), {"mode": "skip"})
            state["written"] = 1013.255  # The same tick cannot prove the writer.
            self.assertEqual(b.capture(frames), {"mode": "skip"})
            state["written"] = 1013.5
            self.assertEqual(b.capture(frames)["mode"], "native")

    def test_busy_browser_with_a_high_profile_lock_still_saves_its_windows(self):
        import resource
        limit = resource.getrlimit(resource.RLIMIT_NOFILE)[0]
        if limit != resource.RLIM_INFINITY and limit < 640:
            self.skipTest("Test process needs room for 600 open files")
        process, visible = self.opened('busy', busy_fds=600)
        frames = [{"app": b.APP, "pid": process.pid}] * 2
        session = fixture()
        session["windows"].append({"tabs": [session["windows"][0]["tabs"].pop()]})
        with patch.object(b, "snapshot", return_value=dict(b.summary(session), written=b.process_start(process.pid) + 2)):
            saved = b.capture(frames)
            self.assertEqual(saved["mode"], "native")
            self.assertEqual((saved["profile"], saved["windows"]), ("busy", 2))
            visible.unlink()
            self.assertEqual(b.capture(frames), {"mode": "skip"})

    def test_nested_profile_names_are_confined_and_identified(self):
        process, _ = self.opened('profiles/work profile')
        self.assertEqual(b.profile_for_pid(process.pid), 'profiles/work profile')

    def test_a_same_named_lock_with_a_different_inode_is_not_the_profile(self):
        process, _ = self.opened('work profile', linked=False)
        self.assertIsNone(b.profile_for_pid(process.pid))

    def test_an_unlinked_browser_lock_is_not_resurrected(self):
        process, visible = self.opened('work profile')
        visible.unlink()
        self.assertIsNone(b.profile_for_pid(process.pid))


class BrowserReceipt(unittest.TestCase):
    def setUp(self):
        self.launching = b.launching
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "trip.json"; self.off = self.path.with_name("off")
        self.state = {"version": 2, "time": 100, "boot": "old", "apps": [b.APP], "done": [],
                      "browser": {"mode": "native", "profile": "work"}}
        for owner, name, value in ((r, "boot_id", "new"), (r.time, "time", 110), (r.time, "sleep", None),
                                   (r, "window_snapshot", []), (b, "valid", True), (b, "launching", False),
                                   (b, "process_start", 110), (b, "prepare", {"digest": "expected"}),
                                   (b, "launch", 42)):
            p = patch.object(owner, name, return_value=value); p.start(); self.addCleanup(p.stop)
        r.atomic_write(self.path, self.state)

    def restore(self):
        return r.restore(self.path, self.off, lambda: [], lambda _: True, lambda _: self.fail("generic browser launch"))

    def test_slow_launch_keeps_receipt_and_retry_does_not_launch_twice(self):
        with patch.object(b, "ready", return_value=None):
            self.assertEqual(self.restore(), [])
        self.assertTrue(self.path.exists()); b.launch.assert_called_once()
        b.launching.return_value = True
        r.window_snapshot.return_value = [{"id": "new", "app": b.APP, "pid": 42}]
        with patch.object(b, "ready", return_value=(42, True)):
            self.assertEqual(self.restore(), [b.APP])
        b.launch.assert_called_once(); self.assertFalse(self.path.exists())

    def test_interrupted_launch_only_checks_the_owner_once_per_dispatch_decision(self):
        b.launching.side_effect = self.launching
        for version in (2, 3, 4):
            with self.subTest(version=version):
                apps = [b.APP, "next.desktop"]
                receipt = {"boot": "new", "started": 100, "expected": {"digest": "expected"}}
                saved = dict(self.state, apps=apps, version=version, browser_launch=receipt)
                if version == 3:
                    saved.update(boot="new", cancelled_boot="new", id="a" * 32)
                if version == 4:
                    saved.update(handed={"session": "new:1"})
                if version >= 3:
                    saved["groups"] = {b.APP: [{"browser": saved.pop("browser"), "browser_launch": saved.pop("browser_launch")}]}
                r.atomic_write(self.path, saved)
                windows = [{"id": "existing", "app": b.APP, "pid": 42}]
                r.window_snapshot.side_effect = lambda: list(windows)
                events = []

                def launch(app):
                    events.append(app)
                    windows.append({"id": "next", "app": app, "pid": 43})

                with patch.object(b, "owner", side_effect=lambda name: events.append(name) or 42), \
                        patch.object(b, "ready", return_value=(42, True)) as checked, \
                        patch.object(b, "profile_path", return_value=Path(self.temp.name)):
                    self.assertEqual(r.restore(self.path, self.off, lambda: [b.APP], lambda _: True, launch), apps)
                    checked.assert_called_once()
                b.launch.assert_not_called()
                # Sign-in also checks for a live receipt before considering a plain launch.
                self.assertEqual(events, ["work"] * (2 if version == 4 else 1) + ["next.desktop"])
                self.assertFalse(self.path.exists())

    def test_a_transient_launch_miss_is_rechecked_before_starting_another_browser(self):
        receipt = {"boot": "new", "started": 100, "expected": {"digest": "expected"}}
        r.atomic_write(self.path, dict(self.state, browser_launch=receipt))
        # The Flatpak launcher can be identified before Zen takes the profile lock.
        b.launching.side_effect = [False, True]
        r.window_snapshot.side_effect = [[], [{"id": "window", "pid": 42, "app": b.APP}]]
        with patch.object(b, "owner", return_value=None), patch.object(b, "ready", return_value=(42, True)), \
                patch.object(b, "profile_path", return_value=Path(self.temp.name)):
            self.assertEqual(self.restore(), [b.APP])
        b.launch.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_private_only_checkpoint_does_not_open_default_profile(self):
        self.state["browser"] = {"mode": "skip"}; r.atomic_write(self.path, self.state)
        self.assertEqual(self.restore(), []); b.launch.assert_not_called()
        self.assertFalse(self.path.exists())
        self.assertEqual(r.return_status(self.path, self.off)["items"][0]["status"], "browser-skipped")

    def test_summary_distinguishes_verified_tabs_from_normal_browser_startup(self):
        with patch.object(b, "snapshot", return_value={"digest": "expected", "written": 111}), \
                patch.object(b, "owner", side_effect=lambda _, hint=None: 42 if b.launch.called else None), \
                patch.object(b, "profile_path", return_value=Path(self.temp.name)), \
                patch.object(b, "native_enabled", return_value=True) as enabled:
            for preference, expected, status in ((True, {"digest": "expected"}, "browser-restored"),
                                                (False, {"digest": "expected"}, "browser-opened"),
                                                (True, {"restore": False}, "browser-opened")):
                b.launch.reset_mock()
                enabled.reset_mock()
                enabled.return_value = preference; b.prepare.return_value = expected
                r.window_snapshot.side_effect = [[], [{"id": "browser", "app": b.APP, "pid": 42}]]
                r.atomic_write(self.path, self.state)
                self.assertEqual(self.restore(), [b.APP])
                self.assertEqual(r.return_status(self.path, self.off)["items"][0]["status"], status)
                self.assertEqual(enabled.call_count, 0 if expected.get("restore") is False else 1)

    def test_preference_change_while_waiting_for_kwin_cannot_confirm_unchecked_tabs(self):
        profile = Path(self.temp.name) / "work"
        profile.mkdir()
        prefs = profile / "prefs.js"
        self.state["browser"]["windows"] = 2
        b.prepare.return_value = {"digest": "expected", "windows": 2}
        r.atomic_write(self.path, self.state)

        def launch(_state):
            prefs.write_text('user_pref("browser.startup.page", 0);\n')
            return 42

        def windows():
            if not b.launch.called:
                return []
            # The preference comes back while the compositor is answering.
            prefs.write_text('user_pref("browser.startup.page", 3);\n')
            return [{"id": name, "app": b.APP, "pid": 42} for name in ("left", "right")]

        b.launch.side_effect = launch
        r.window_snapshot.side_effect = windows
        with patch.object(b, "root", return_value=profile.parent), \
                patch.object(b, "owner", side_effect=lambda _, hint=None: 42 if b.launch.called else None), \
                patch.object(b, "snapshot", return_value=None) as snapshot, patch.object(r, "remember_placement") as place:
            self.assertEqual(self.restore(), [b.APP])
            b.launch.assert_called_once()
            snapshot.assert_not_called()
            place.assert_not_called()
            self.assertEqual(r.read_return(self.path)["items"][b.APP]["status"], "browser-opened")

    def test_user_opened_browser_is_not_restarted(self):
        r.window_snapshot.return_value = [{"id": "existing", "app": b.APP, "pid": 12}]
        with patch.object(b, "owner", return_value=12):
            self.assertEqual(self.restore(), [])
        b.launch.assert_not_called()

    def test_single_window_placement_waits_for_late_native_geometry_and_compositor_apply(self):
        self.state['browser']['windows'] = 1
        self.state['windows'] = [{'id': 'old', 'app': b.APP, 'rect': {'x': 90, 'y': 60, 'width': 850, 'height': 600},
                                 'fullscreen': True}]
        small = {'id': 'new', 'pid': 42, 'app': b.APP, 'rect': {'x': 0, 'y': 0, 'width': 640, 'height': 480}}
        resized = dict(small, rect={'x': 20, 'y': 20, 'width': 1000, 'height': 700})
        settled = dict(resized, area={'x': 0, 'y': 0, 'width': 1366, 'height': 722})
        r.window_snapshot.side_effect = [[small], [resized], [settled], [copy.deepcopy(settled)]]
        with patch.object(b, 'ready', return_value=(42, True)), patch.object(b, 'native_enabled', return_value=True), \
                patch.object(b, 'profile_path', return_value=Path('/test-profile')), patch.object(r, 'remember_placement') as place:
            job = r.restore_browser(self.path, self.state, self.off)
            next(job)  # Launch and durable receipt.
            next(job)  # Initial frame.
            next(job)  # Browser's later configure.
            next(job)  # The panel takes its share of the work area.
            place.assert_not_called()
            next(job)  # Two matching observations: apply the saved frame.
            place.assert_called_once_with(self.state, self.state['windows'], [settled], set())
            self.assertIn('browser_launch', self.state)
            with self.assertRaises(StopIteration) as done: next(job)
            self.assertTrue(done.exception.value)
            self.assertNotIn('browser_launch', self.state)

    def test_multiple_window_placement_waits_for_restored_caption_identities(self):
        self.state['browser']['windows'] = 2
        self.state['windows'] = [{'id': 'old-' + key, 'app': b.APP, 'browserIdentity': key * 64,
                                 'rect': {'x': 90, 'y': 60, 'width': 850, 'height': 600}}
                                for key in ('a', 'b')]
        early = [{'id': 'new-' + key, 'pid': 42, 'app': b.APP,
                  'rect': {'x': 0, 'y': 0, 'width': 640, 'height': 480}} for key in ('b', 'a')]
        settled = [dict(w, browserIdentity=w['id'][-1] * 64) for w in early]
        r.window_snapshot.side_effect = [early, early, settled, copy.deepcopy(settled)]
        with patch.object(b, 'ready', return_value=(42, True)), patch.object(b, 'native_enabled', return_value=True), \
                patch.object(b, 'profile_path', return_value=Path('/test-profile')), patch.object(r, 'remember_placement') as place:
            job = r.restore_browser(self.path, self.state, self.off)
            for _ in range(4): next(job)
            place.assert_not_called()
            next(job)
            place.assert_called_once_with(self.state, self.state['windows'], settled, set(),
                                          {'old-a': 'new-a', 'old-b': 'new-b'})
            with self.assertRaises(StopIteration) as done: next(job)
            self.assertTrue(done.exception.value)

    def test_late_two_window_save_does_not_time_out_on_unmatchable_saved_frames(self):
        self.state["browser"]["windows"] = 2
        b.prepare.return_value = {"digest": "expected", "windows": 2}
        current = [{"id": key, "pid": 42, "app": b.APP, "browserIdentity": key * 64} for key in ("a", "b")]
        r.window_snapshot.return_value = current
        for reason in ("duplicate", "missing", "no-bounds"):
            with self.subTest(reason=reason):
                frames = [dict(w, id="old-" + w["id"], rect={"width": 800}) for w in current]
                if reason == "duplicate":
                    frames[1]["browserIdentity"] = frames[0]["browserIdentity"]
                else:
                    for frame in frames:
                        frame.pop("browserIdentity" if reason == "missing" else "rect")
                state = dict(self.state, windows=frames)
                clock = [0]
                r.window_snapshot.reset_mock()
                with patch.object(r.time, "monotonic", side_effect=lambda: clock[0]), \
                        patch.object(b, "ready", side_effect=lambda *_: (42, True) if clock[0] >= 22 else None), \
                        patch.object(b, "profile_path", return_value=Path("/test-profile")), \
                        patch.object(b, "native_enabled", return_value=True), patch.object(r, "remember_placement") as place:
                    job = r.restore_browser(self.path, state, self.off)
                    with self.assertRaises(StopIteration) as done:
                        for tick in range(66):
                            clock[0] = tick * 0.4
                            next(job)
                    self.assertTrue(done.exception.value)
                    self.assertNotIn("browser_launch", state)
                    self.assertTrue(state["browser_tabs_restored"])
                    r.window_snapshot.assert_called_once()
                    place.assert_not_called()

    def test_duplicate_saved_captions_do_not_delay_the_unique_window(self):
        self.state["browser"]["windows"] = 3
        b.prepare.return_value = {"digest": "expected", "windows": 3}
        frames = [{"id": str(i), "app": b.APP, "rect": {"width": 800}, "browserIdentity": key * 64}
                  for i, key in enumerate(("a", "a", "b"))]
        self.state["windows"] = frames
        early = [dict(w, id="new-" + w["id"], pid=42) for w in reversed(frames)]
        settled = copy.deepcopy(early)
        early[0].pop("browserIdentity")
        transient = copy.deepcopy(early)
        transient[1]["browserIdentity"] = "b" * 64
        r.window_snapshot.side_effect = [early, transient, settled, copy.deepcopy(settled)]
        with patch.object(b, "ready", return_value=(42, True)), patch.object(b, "native_enabled", return_value=True), \
                patch.object(b, "profile_path", return_value=Path("/test-profile")), patch.object(r, "remember_placement") as place:
            job = r.restore_browser(self.path, self.state, self.off)
            for _ in range(4):
                next(job)
            place.assert_not_called()
            next(job)
            place.assert_called_once_with(self.state, frames, settled, set(), {"2": "new-2"})
            with self.assertRaises(StopIteration) as done:
                next(job)
            self.assertTrue(done.exception.value)

    def test_late_sign_in_does_not_fail_verified_tabs_while_waiting_for_placement(self):
        frames = [{"id": "old-" + key, "app": b.APP, "browserIdentity": key * 64, "rect": {"width": 800}}
                  for key in ("a", "b")]
        profile = dict(self.state["browser"], windows=2, tabs=4)
        work = dict(version=4, kind="work", handed={"session": "new:3"}, boot="old", time=100,
                    apps=[b.APP], windows=frames, groups={b.APP: [dict(browser=profile, windows=frames)]}, done=[])
        b.prepare.return_value = {"digest": "expected", "windows": 2, "tabs": 4}
        # A redirect changed the second caption. Only the first window can
        # still be placed, and only if there is time to confirm its geometry.
        current = [dict(w, id="new-" + w["id"][-1], pid=42) for w in reversed(frames)]
        current[0]["browserIdentity"] = "c" * 64
        for ready_at, count, placed in ((22, 2, True), (24.8, 2, False), (22, 1, False)):
            with self.subTest(ready_at=ready_at, count=count):
                r.atomic_write(self.path, work)
                b.launch.reset_mock()
                clock = [0]
                def advance(dt):
                    clock[0] = round(clock[0] + dt, 1)

                r.time.sleep.side_effect = advance
                r.window_snapshot.side_effect = lambda: current[:count] if b.launch.called else []
                checks = ((42, True) if clock[0] >= ready_at else None for _ in range(66))
                with patch.object(r.time, "monotonic", side_effect=lambda: clock[0]), \
                        patch.object(b, "owner", return_value=None), patch.object(b, "readiness", return_value=checks), \
                        patch.object(b, "profile_path", return_value=Path(self.temp.name)), \
                        patch.object(b, "native_enabled", return_value=True), patch.object(r, "remember_placement") as place:
                    opened = self.restore()
                b.launch.assert_called_once_with(profile)
                if count < 2:
                    self.assertEqual(opened, [])
                    self.assertIn("browser_launch", r.read_state(self.path)["groups"][b.APP][0])
                else:
                    self.assertEqual(opened, [b.APP])
                    self.assertEqual(r.read_return(self.path)["items"][b.APP]["status"], "browser-restored")
                    self.assertLessEqual(clock[0], 25)
                if placed:
                    place.assert_called_once()
                    self.assertEqual(place.call_args.args[-1], {"old-a": "new-a"})
                else:
                    place.assert_not_called()

    def test_missing_window_breaks_consecutive_placement_observations(self):
        self.state["browser"]["windows"] = 1
        self.state["windows"] = [{"id": "old", "app": b.APP, "rect": {"width": 800}}]
        frame = {"id": "new", "app": b.APP, "pid": 42, "rect": {"width": 800}}
        r.window_snapshot.side_effect = [[frame], [], [frame], [frame]]
        with patch.object(b, "ready", return_value=(42, True)), patch.object(b, "native_enabled", return_value=True), \
                patch.object(b, "profile_path", return_value=Path(self.temp.name)), patch.object(r, "remember_placement") as place:
            job = r.restore_browser(self.path, self.state, self.off)
            for _ in range(4):
                next(job)
            place.assert_not_called()
            next(job)
            place.assert_called_once()
            with self.assertRaises(StopIteration) as done:
                next(job)
            self.assertTrue(done.exception.value)

    def test_bad_launch_receipt_cannot_confirm_a_missing_window_or_abort_retry(self):
        self.state["browser"]["windows"] = 2
        b.launching.return_value = True
        r.window_snapshot.return_value = [{"id": "only", "app": b.APP, "pid": 42}]
        for expected in (None, {"windows": "2"}, {"windows": 0}, {"windows": 1}, {"digest": "old"}):
            with self.subTest(expected=expected), patch.object(b, "owner", return_value=42), \
                    patch.object(b, "ready", return_value=(42, True)), patch.object(r, "remember_placement") as place:
                receipt = {"boot": "new", "started": 110, "expected": expected}
                r.atomic_write(self.path, dict(self.state, browser_launch=receipt))
                self.assertEqual(self.restore(), [])
                self.assertEqual(r.read_state(self.path)["browser_launch"], receipt)
                self.assertTrue(r.return_status(self.path, self.off)["retry"])
                b.launch.assert_not_called()
                place.assert_not_called()

    def test_browser_restore_disabled_still_allows_one_normal_window(self):
        self.state["browser"]["windows"] = 2
        r.atomic_write(self.path, self.state)
        b.prepare.return_value = {"restore": False}
        r.window_snapshot.side_effect = [[], [{"id": "only", "app": b.APP, "pid": 42}]]
        with patch.object(b, "owner", return_value=None), patch.object(b, "ready", return_value=(42, False)), \
                patch.object(r, "remember_placement") as place:
            self.assertEqual(self.restore(), [b.APP])
            self.assertEqual(r.read_return(self.path)["items"][b.APP]["status"], "browser-opened")
            place.assert_not_called()

    def test_retry_after_switching_to_normal_startup_needs_only_one_window(self):
        profile = Path(self.temp.name) / "work"
        profile.mkdir()
        (profile / "user.js").write_text('user_pref("browser.startup.page", 0);\n')
        self.state["browser"]["windows"] = 2
        receipt = {"boot": "new", "started": 110, "expected": {"digest": "expected", "windows": 2}}
        r.atomic_write(self.path, dict(self.state, browser_launch=receipt))
        b.launching.return_value = True
        r.window_snapshot.return_value = [{"id": "only", "app": b.APP, "pid": 42}]
        with patch.object(b, "root", return_value=profile.parent), patch.object(b, "owner", return_value=42), \
                patch.object(r, "remember_placement") as place:
            self.assertEqual(self.restore(), [b.APP])
            self.assertEqual(r.read_return(self.path)["items"][b.APP]["status"], "browser-opened")
            b.launch.assert_not_called()
            place.assert_not_called()
            self.assertLessEqual(r.time.sleep.call_count, 1)

    def test_private_and_multiple_windows_keep_native_browser_placement(self):
        for captured_count, restored_count in [(2, 1), (2, 2), (1, 2)]:
            self.state['browser']['windows'] = 1
            self.state['windows'] = [{'id': str(i), 'app': b.APP,
                                     'rect': {'x':90,'y':60,'width':850,'height':600}} for i in range(captured_count)]
            r.window_snapshot.side_effect = None
            r.window_snapshot.return_value = [{'id': 'new' + str(i), 'pid': 42, 'app': b.APP} for i in range(restored_count)]
            with patch.object(b, 'ready', return_value=(42, True)), patch.object(b, 'native_enabled', return_value=True), \
                    patch.object(b, 'profile_path', return_value=Path('/test-profile')), patch.object(r, 'remember_placement') as place:
                job = r.restore_browser(self.path, self.state, self.off)
                next(job)
                with self.assertRaises(StopIteration) as done: next(job)
                self.assertTrue(done.exception.value)
                place.assert_not_called()

    def test_a_browser_without_saved_bounds_keeps_native_placement_without_an_extra_wait(self):
        self.state['browser']['windows'] = 1
        self.state['windows'] = [{'id': 'old', 'app': b.APP}]
        r.window_snapshot.return_value = [{'id': 'new', 'app': b.APP, 'pid': 42}]
        with patch.object(b, 'ready', return_value=(42, True)), patch.object(b, 'native_enabled', return_value=True), \
                patch.object(b, 'profile_path', return_value=Path('/test-profile')), patch.object(r, 'remember_placement') as place:
            job = r.restore_browser(self.path, self.state, self.off)
            next(job)
            with self.assertRaises(StopIteration) as done: next(job)
            self.assertTrue(done.exception.value)
            place.assert_not_called()

    def test_late_native_save_still_has_time_to_restore_its_window(self):
        self.state['browser']['windows'] = 1
        self.state['windows'] = [{'id':'old','app':b.APP,'rect':{'x':90,'y':60,'width':850,'height':600}}]
        r.window_snapshot.return_value = [{'id':'new','pid':42,'app':b.APP,'rect':{'x':0,'y':0,'width':640,'height':480}}]
        clock = [0]
        with patch.object(r.time, 'monotonic', side_effect=lambda: clock[0]), \
                patch.object(b, 'ready', side_effect=lambda *_: (42, True) if clock[0]>=22 else None), \
                patch.object(b, 'profile_path', return_value=Path('/test-profile')), \
                patch.object(b, 'native_enabled', return_value=True), patch.object(r, 'remember_placement') as place:
            job = r.restore_browser(self.path,self.state,self.off)
            next(job)
            result = None
            for tick in range(1,66):
                clock[0] = tick*.4
                try: next(job)
                except StopIteration as done:
                    result = done.value; break
            self.assertTrue(result)
            self.assertLess(clock[0],25)
            place.assert_called_once()

    def test_off_stops_restore_without_launch(self):
        self.off.touch(); self.assertEqual(self.restore(), []); b.launch.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_disabling_reopen_while_reading_the_session_prevents_a_launch(self):
        def prepare(_state):
            self.off.touch()
            return {"digest": "expected"}
        b.prepare.side_effect = prepare
        with patch.object(b, "owner", return_value=None):
            self.assertEqual(self.restore(), [])
        b.launch.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_disabling_reopen_during_sign_in_prevents_a_plain_launch_too(self):
        state = self.state.pop("browser")
        self.state.update(version=4, handed={"session": "new:1"}, groups={b.APP: [{"browser": state}]})
        r.atomic_write(self.path, self.state)
        b.prepare.side_effect = lambda _: self.off.touch()
        self.assertEqual(self.restore(), [])
        b.launch.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_disabling_reopen_while_the_second_frame_settles_skips_placement(self):
        self.state["browser"]["windows"] = 1
        self.state["windows"] = [{"id": "old", "app": b.APP, "rect": {"width": 800}}]
        r.atomic_write(self.path, self.state)

        def windows():
            if not b.launch.called:
                return []
            if r.time.sleep.call_count == 2:
                self.off.touch()
            return [{"id": "new", "app": b.APP, "pid": 42, "rect": {"width": 800}}]

        r.window_snapshot.side_effect = windows
        with patch.object(b, "owner", return_value=None), patch.object(b, "ready", return_value=(42, True)), \
                patch.object(b, "profile_path", return_value=Path(self.temp.name)), patch.object(r, "remember_placement") as place:
            self.restore()
            self.assertTrue(self.off.exists())
            place.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_browser_deleted_its_session_and_launcher_failure(self):
        b.prepare.return_value = None
        self.assertEqual(self.restore(), []); b.launch.assert_not_called()
        self.assertFalse(self.path.exists())
        r.atomic_write(self.path, self.state); b.prepare.return_value = {"digest": "expected"}
        b.launch.side_effect = OSError("unavailable")
        self.assertEqual(self.restore(), []); self.assertTrue(self.path.exists())


@unittest.skipIf(os.name == "nt", "Linux restore lock")
class LateBrowserSave(unittest.TestCase):
    """The sign-in notice can verify a late native save but must never replay it."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path, self.off = self.root / "work-return.json", self.root / "off"
        self.profile = self.root / "work"
        self.recovery = self.profile / "sessionstore-backups/recovery.jsonlz4"
        self.recovery.parent.mkdir(parents=True)
        self.clock = 1025
        self.ident = "a" * 32
        expected = b.summary(fixture())
        state = dict(mode="native", profile="work", restore=True,
                     **{k: expected[k] for k in ("windows", "tabs", "session", "updated")})
        self.group = dict(status="unconfirmed", browser=state,
                          browser_launch=dict(boot="new", started=1000, expected=expected))
        self.saved = dict(version=4, time=980, id=self.ident, boot="old", kind="work",
                          handed={"session": "new:3"}, automatic=True, apps=[b.APP, "other.desktop"],
                          done=["other.desktop"], groups={b.APP: [self.group]})
        for owner, name, value in ((r, "boot_id", "new"), (b, "root", self.root), (b, "owner", 42),
                                   (b, "profile_for_pid", "work"), (b, "process_start", 999.4),
                                   (b, "private_start", False), (b, "read_session", fixture()),
                                   (r, "window_snapshot", [{"pid": 42, "app": b.APP}]),
                                   (b, "launch", None), (r, "remember_placement", None)):
            p = patch.object(owner, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        for name, effect in (("monotonic", lambda: self.clock), ("sleep", self.advance)):
            p = patch.object(r.time, name, side_effect=effect)
            p.start()
            self.addCleanup(p.stop)
        self.save()

    def save(self):
        report = r.initial_return(self.saved)
        report["items"][b.APP]["status"] = "unconfirmed"
        r.save_return(self.path, self.saved, report)

    def advance(self, seconds):
        self.clock += seconds
        if self.clock > 1300:
            self.fail("unbounded wait")

    def confirm(self, **kwargs):
        r.confirm_browser_return(self.path, self.off, self.ident, "new:3", **kwargs)
        r.remember_placement.assert_not_called()
        b.launch.assert_not_called()

    def test_write_after_two_minutes_resolves_without_interfering_with_the_desktop(self):
        def write_late(seconds):
            self.assertFalse(r.restoring(self.path))
            self.advance(seconds)
            if self.clock >= 1123:
                self.recovery.touch()
        r.time.sleep.side_effect = write_late
        self.confirm()
        self.assertLess(self.clock, 1127)
        self.assertFalse(self.path.exists())
        self.assertFalse(r.return_path(self.path).exists())
        b.read_session.assert_called_once()
        r.window_snapshot.assert_called_once()

    def two_windows(self):
        state = fixture()
        state["windows"].append({"tabs": [state["windows"][0]["tabs"].pop()]})
        b.read_session.return_value = state
        self.group["browser"].update(windows=2)
        self.group["browser_launch"]["expected"] = b.summary(state)
        self.save()
        self.recovery.touch()
        return [{"pid": 42, "app": b.APP, "id": name} for name in ("left", "right")]

    def test_late_two_window_save_survives_a_busy_compositor_and_a_delayed_second_window(self):
        windows = self.two_windows()
        r.window_snapshot.side_effect = [OSError("busy"), windows[:1], windows]
        self.confirm()
        self.assertFalse(self.path.exists())
        self.assertFalse(r.return_path(self.path).exists())
        self.assertEqual(r.window_snapshot.call_count, 3)
        self.assertAlmostEqual(self.clock, 1025 + 2 * r.RESTORE_POLL)

    def test_late_second_window_cannot_outlive_a_replacement_or_dismissal(self):
        for action in ("tabs", "process", "dismiss"):
            with self.subTest(action=action):
                b.process_start.return_value = 999.4
                windows = self.two_windows()
                r.window_snapshot.side_effect = [windows[:1], windows]

                def change(seconds):
                    self.assertFalse(r.restoring(self.path))
                    self.advance(seconds)
                    if action == "tabs":
                        b.read_session.return_value = fixture()
                        self.recovery.write_bytes(b"replacement")
                    elif action == "process":
                        b.process_start.return_value = 1001
                    else:
                        self.assertTrue(r.clear_return(self.path, self.off, self.ident))

                r.time.sleep.side_effect = change
                self.confirm()
                if action == "dismiss":
                    self.assertFalse(self.path.exists())
                else:
                    self.assertEqual(r.read_state(self.path), self.saved)

    def test_extra_window_checks_stop_after_two_retries_or_the_original_deadline(self):
        windows = self.two_windows()
        r.window_snapshot.return_value = windows[:1] + [dict(windows[1], pid=43)]
        for wait, checks in ((150, 3), (r.RESTORE_POLL / 2, 1)):
            with self.subTest(wait=wait):
                r.window_snapshot.reset_mock()
                self.confirm(wait=wait)
                self.assertEqual(r.window_snapshot.call_count, checks)
                self.assertEqual(r.read_state(self.path), self.saved)

    def test_trip_keeps_its_verified_summary_and_completed_sibling(self):
        self.saved.update(version=3, trip_return={"id": self.ident, "boot": "old", "returned_boot": "new"})
        self.saved["groups"][b.APP].append({"status": "already-running"})
        self.save()
        self.recovery.touch()
        self.confirm()
        self.assertFalse(self.path.exists())
        items = r.read_return(self.path)["items"]
        self.assertEqual(items[b.APP]["status"], "browser-restored")
        self.assertEqual(items["other.desktop"]["status"], "opened")
        b.owner.assert_called_with("work", None)

    def test_waiting_for_a_second_profile_cannot_confirm_a_superseded_first_save(self):
        other = copy.deepcopy(self.group)
        other["browser"]["profile"] = "home"
        self.saved["groups"][b.APP].append(other)
        later = self.root / "home/sessionstore-backups/recovery.jsonlz4"
        later.parent.mkdir(parents=True)
        b.owner.side_effect = {"work": 42, "home": 43}.get
        b.profile_for_pid.side_effect = {42: "work", 43: "home"}.get
        r.window_snapshot.return_value = [{"app": b.APP, "pid": pid} for pid in (42, 43)]
        for change in ("none", "tabs", "deleted"):
            with self.subTest(change=change):
                self.save()
                later.unlink(missing_ok=True)
                self.recovery.touch()

                def read(path):
                    data = fixture()
                    if change == "tabs" and path == self.recovery and later.exists():
                        data["windows"][0]["tabs"].pop()
                    return data

                def write_late(seconds):
                    self.advance(seconds)
                    if change == "deleted":
                        self.recovery.unlink()
                    elif change == "tabs":
                        self.recovery.write_bytes(b"new session")
                    later.touch()

                b.read_session.side_effect = read
                r.time.sleep.side_effect = write_late
                self.confirm()
                if change == "none":
                    self.assertFalse(self.path.exists())
                else:
                    self.assertEqual(r.read_state(self.path), self.saved)

    def test_stale_mismatched_or_missing_tabs_keep_retry_available(self):
        self.recovery.touch()
        os.utime(self.recovery, (500, 500))
        self.confirm(wait=5)
        b.read_session.assert_not_called()
        self.recovery.touch()
        bad = fixture()
        bad["windows"][0]["tabs"].pop()
        b.read_session.return_value = bad
        self.confirm(wait=5)
        b.read_session.assert_called_once()
        r.window_snapshot.assert_not_called()
        self.assertEqual(r.read_state(self.path), self.saved)

    def test_window_count_profile_and_original_process_must_still_match(self):
        self.recovery.touch()
        r.window_snapshot.return_value = [{"pid": 43, "app": b.APP}]
        self.confirm()
        self.assertEqual(r.read_state(self.path), self.saved)
        r.window_snapshot.return_value = [{"pid": 42, "app": b.APP}]
        for owner, name, value in ((b, "process_start", 1100), (b, "private_start", True),
                                   (b, "owner", None), (b, "profile_for_pid", "new"),
                                   (b, "native_enabled", False), (r, "boot_id", "later")):
            with patch.object(owner, name, return_value=value):
                self.confirm()
                self.assertEqual(r.read_state(self.path), self.saved)
        r.time.sleep.assert_not_called()

    def test_dismissal_disabled_recovery_or_a_retry_wins_during_the_wait(self):
        for action in ("dismiss", "off", "retry", "exit"):
            with self.subTest(action=action):
                self.off.unlink(missing_ok=True)
                self.recovery.unlink(missing_ok=True)
                self.save()
                b.process_start.return_value = 999.4
                def intervene(seconds):
                    self.advance(seconds)
                    self.recovery.touch()
                    if action == "dismiss":
                        self.assertTrue(r.clear_return(self.path, self.off, self.ident))
                    elif action == "off":
                        self.off.touch()
                    elif action == "retry":
                        r.atomic_write(self.path, dict(self.saved, manual=True))
                    else:
                        b.process_start.return_value = 0
                r.time.sleep.side_effect = intervene
                self.confirm()
                if action == "dismiss":
                    self.assertFalse(self.path.exists())
                else:
                    self.assertEqual(r.read_state(self.path), dict(self.saved, manual=True) if action == "retry" else self.saved)
        r.window_snapshot.assert_not_called()
