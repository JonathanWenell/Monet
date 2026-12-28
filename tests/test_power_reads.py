"""Foreground power reads retain native KConfig policy and bound their work."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from tests.test_look import quick_helper

READER = os.environ.get("MONET_POWER_READER_FIXTURE")


class PowerReads(unittest.TestCase):
    def test_overview_keeps_working_when_another_read_stalls_or_fails(self):
        q = quick_helper()
        published = threading.Event()
        rows = []

        def capture(line, *, flush):
            self.assertTrue(flush)
            rows.append(json.loads(line))
            if rows[-1]["section"] == "keep-awake-status":
                published.set()

        def policy():
            return {"received": published.wait(2)}

        with patch.object(q, "power_state", side_effect=policy) as read, \
                patch.object(q, "keep_awake_status", return_value={"active": False}), \
                patch.object(q, "return_status", side_effect=OSError), \
                patch.object(q, "program_igpu_available", return_value=False), \
                patch.object(q, "print", create=True, side_effect=capture):
            for args in ([], ["power", "keep-awake"], ["program-graphics", "on"]):
                self.assertEqual(q.main(["power-overview", *args]), 1)
            read.assert_not_called()
            self.assertEqual(q.main(["power-overview", "power", "keep-awake-status", "power",
                                     "return-status", "program-graphics"]), 0)
            read.assert_called_once_with()
        self.assertEqual(len(rows), 4)
        self.assertEqual({row.pop("section"): row for row in rows}, {
            "power": {"received": True}, "keep-awake-status": {"active": False},
            "return-status": {"failed": True}, "program-graphics": {"failed": True}})

    def test_power_overview_reports_an_unavailable_worker_per_read(self):
        q = quick_helper()
        with patch.object(threading.Thread, "start", side_effect=RuntimeError), \
                patch.object(q, "power_state", side_effect=RuntimeError), \
                patch.object(q, "return_status", return_value={"enabled": True}), \
                patch.object(q, "print", create=True) as output:
            self.assertEqual(q.power_overview(["return-status", "power"]), 0)
        self.assertEqual([json.loads(call.args[0]) for call in output.call_args_list], [
            {"section": "power", "failed": True},
            {"section": "return-status", "enabled": True}])

    def test_incomplete_or_invalid_power_reads_fall_back_as_one_request(self):
        q = quick_helper()
        requests = q.POWER_POLICY_KEYS
        expected = [item[-1] for item in requests]
        with patch.object(q, "POWER_READER", Path(__file__)), \
                patch.object(q, "kread_values", return_value=expected) as fallback, \
                patch.object(q, "run") as run:
            for output in (None, "", "{", "{}", '["automatic"]', json.dumps([None] * len(requests))):
                with self.subTest(output=output):
                    run.return_value = output
                    fallback.reset_mock()
                    self.assertEqual(q.power_values(requests), expected)
                    fallback.assert_called_once_with(requests)
            run.return_value = json.dumps(expected)
            fallback.reset_mock()
            self.assertEqual(q.power_values(requests), expected)
            fallback.assert_not_called()

    @unittest.skipUnless(READER, "built Monet power reader")
    def test_native_snapshot_matches_individual_queries_and_sees_next_edit(self):
        q = quick_helper()
        with tempfile.TemporaryDirectory() as tmp:
            config, system = Path(tmp)/"user", Path(tmp)/"system"
            config.mkdir()
            system.mkdir()
            (system/"powerdevilrc").write_text(
                "[AC][Display][$i]\nTurnOffDisplayIdleTimeoutSec=888\n"
                "[Battery][Performance]\nPowerProfile=power-saver\n"
                "[BatteryManagement]\nBatteryLowLevel=37\n")
            (config/"powerdevilrc").write_text(
                "[AC][Display]\nTurnOffDisplayIdleTimeoutSec=999\n"
                "[Battery][SuspendAndShutdown]\nAutoSuspendAction=0\n"
                "[Monet]\nAutomaticBatterySaver=false\n")
            (config/"kdeglobals").write_text("[Daemon]\nLockOnResume=false\n")
            locker = config/"kscreenlockerrc"
            with patch.dict(os.environ, XDG_CONFIG_HOME=str(config), XDG_CONFIG_DIRS=str(system)), \
                    patch.object(q, "virtual_machine", return_value=False), \
                    patch.object(q, "power_mode", return_value=("balanced", ["balanced"])):
                for minutes in (11, 19):
                    locker.write_text(f"[Daemon]\nTimeout={minutes}\nAutolock=true\n")
                    with patch.object(q, "POWER_READER", config/"absent"):
                        expected = q.power_state()
                    with patch.object(q, "POWER_READER", Path(READER)), \
                            patch.object(q, "kread_values", side_effect=AssertionError("unexpected fallback")), \
                            patch.object(q, "run", wraps=q.run) as run:
                        actual = q.power_state()
                        self.assertEqual(run.call_count, 1)
                        self.assertEqual(actual, expected)
                        self.assertEqual(actual["ac"]["screen"], 888)
                        self.assertEqual(actual["lockAfter"], minutes)
                        self.assertEqual(actual["batterySaverThreshold"], 37)
                        self.assertTrue(actual["lockOnResume"])
                        self.assertEqual(q.power_policy()["batteryMode"], "power-saver")
                for invalid in ("[]", "broken", '[["other","A","B",""]]'):
                    self.assertIsNone(q.run(READER, invalid))

    def test_foreground_workers_are_bounded_and_results_keep_request_order(self):
        q = quick_helper()
        active = peak = 0
        gate = threading.Lock()

        def read(_file, _group, key, _default):
            nonlocal active, peak
            with gate:
                active += 1
                peak = max(active, peak)
            try:
                time.sleep(.01 * (4 - int(key) % 4))
                return key
            finally:
                with gate: active -= 1

        requests = [('powerdevilrc', 'AC', str(i), '') for i in range(13)]
        with patch.object(q, 'kread', side_effect=read):
            self.assertEqual(q.kread_values(requests), [str(i) for i in range(13)])
        self.assertGreater(peak, 1)
        self.assertLessEqual(peak, 4)
        self.assertEqual(active, 0)

    @unittest.skipUnless(shutil.which('kreadconfig6'), 'native KConfig reader')
    def test_native_inheritance_locked_groups_and_changes_between_requests(self):
        q = quick_helper()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); config = root/'config'; system = root/'defaults'
            config.mkdir(); system.mkdir()
            (system/'powerdevilrc').write_text(
                '[AC][Display][$i]\nTurnOffDisplayWhenIdle=true\nTurnOffDisplayIdleTimeoutSec=888\n'
                '[AC][SuspendAndShutdown]\nAutoSuspendIdleTimeoutSec=1234\n'
                '[Battery][Display]\nTurnOffDisplayIdleTimeoutSec=432\n')
            power = config/'powerdevilrc'
            power.write_text('[AC][Display]\nTurnOffDisplayWhenIdle=false\nTurnOffDisplayIdleTimeoutSec=9\n'
                '[Battery][SuspendAndShutdown]\nAutoSuspendAction=0\n')
            locker = config/'kscreenlockerrc'
            locker.write_text('[Daemon]\nAutolock=false\nTimeout=17\nLockOnResume=false\n')
            with patch.dict(os.environ, XDG_CONFIG_HOME=str(config), XDG_CONFIG_DIRS=str(system)), \
                    patch.object(q, 'virtual_machine', return_value=False), \
                    patch.object(q, 'power_mode', return_value=('balanced', ['balanced'])):
                first = q.power_state()
                self.assertEqual(first['ac'], dict(screen=888, sleep=1234))
                self.assertEqual(first['battery'], dict(screen=432, sleep=0))
                self.assertEqual(first['lockAfter'], 0)
                self.assertIs(first['lockOnResume'], False)
                # No process-wide snapshot: the next foreground request sees edits.
                locker.write_text('[Daemon]\nAutolock=true\nTimeout=19\nLockOnResume=true\n')
                second = q.power_state()
                self.assertEqual(second['lockAfter'], 19)
                self.assertIs(second['lockOnResume'], True)
                with patch.object(q, 'kread_values', side_effect=lambda requests: [q.kread(*r) for r in requests]):
                    self.assertEqual(q.power_state(), second)

    def test_malformed_policy_values_retain_existing_defaults(self):
        q = quick_helper()
        with patch.object(q, 'kread', return_value='invalid'), \
                patch.object(q, 'virtual_machine', return_value=False), \
                patch.object(q, 'power_mode', return_value=('', [])):
            state = q.power_state()
        for name, (_, screen, sleep) in q.POWER_STATES.items():
            self.assertEqual(state[name], dict(screen=screen, sleep=sleep))
        self.assertEqual(state['button'], q.ASK)
        self.assertEqual(state['lidAction'], q.SLEEP)
        self.assertEqual(state['lockAfter'], 5)
