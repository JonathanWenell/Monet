"""Monet Health checks use local fixtures. Never touch the account or real system journal."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.test_look import quick_helper


class MonetHealth(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.now = 1800000000
        self.q = quick_helper()
        self.q.HOME = self.home
        self.q.BACKUP = self.home / "backup.json"
        self.q.BACKUP.write_text(json.dumps(dict(drive="private-device", label="/home/person",
                                                last=self.now - 3600)))
        self.commands = []
        self.free = 20 * 1024**3
        self.latest = dict(result="done", time=(self.now - 20) * 1000)
        self.crashes = ""
        self.failed = set()
        self.proc = self.home / "proc"
        (self.proc / "pressure").mkdir(parents=True)
        self.set_pressure(0, 0)
        self.enterContext(patch.object(self.q.time, "time", return_value=self.now))
        self.enterContext(patch.object(self.q, "run", side_effect=self.run_command))
        self.enterContext(patch.object(self.q, "storage_capacity",
                                       side_effect=lambda: dict(total=100 * 1024**3, free=self.free)))
        self.enterContext(patch.object(self.q, "update_history",
                                       side_effect=lambda: dict(ok=True, items=[self.latest], state="idle")))
        self.enterContext(patch.object(self.q, "snapshot_names", return_value=["/home/person"]))

    def set_pressure(self, short, sustained):
        for kind, field in (("memory", "full"), ("cpu", "some")):
            (self.proc / "pressure" / kind).write_text(
                f"{field} avg10={short} avg60={sustained} avg300=0.00 total=50000\n")

    def run_command(self, *args, **kwargs):
        self.commands.append(args)
        if args[:2] == ("bootc", "status"):
            return '{"status":{"rollback":null}}'
        if args[0] == "journalctl":
            self.assertIn("COREDUMP_UID=" + str(self.q.os.getuid()), args)
            self.assertIn("--since=-24h", args)
            self.assertNotIn("MESSAGE", "".join(args))
            return self.crashes
        self.assertEqual(args[0], "systemctl")
        self.assertIn("show", args)
        if any(name in self.failed for name in args):
            return "LoadState=loaded\nActiveState=failed\nResult=exit-code\n"
        return "LoadState=loaded\nActiveState=inactive\nResult=success\n"

    def check_health(self):
        before = self.q.BACKUP.read_bytes()
        result = self.q.troubleshooting(proc=self.proc)
        self.assertEqual(before, self.q.BACKUP.read_bytes())
        self.assertEqual(result["checked"], self.now * 1000)
        self.assertTrue(result["ok"])
        self.assertNotIn("/home/", json.dumps(result))
        self.assertNotIn("private", json.dumps(result))
        self.assertNotIn(self.home.name, json.dumps(result))
        return result

    def test_on_demand_readings_do_not_write_or_disclose_the_backup_destination(self):
        result = self.check_health()
        self.assertEqual(result["backup"]["state"], "recent")
        self.assertEqual(result["updates"]["state"], "done")
        self.assertEqual(result["pressure"]["state"], "normal")
        self.assertEqual(result["apps"], dict(state="unavailable", count=None))
        self.assertEqual(result["free"], self.free)
        self.assertEqual(result["total"], 100 * 1024**3)
        self.assertTrue(result["volume"])
        self.assertIn("Monet Health", result["report"])

    def test_bad_history_or_space_cannot_be_reported_as_healthy(self):
        self.latest = dict(result="/home/private", time=self.now * 1000)
        self.free = -1
        self.crashes = "not json"
        self.q.BACKUP.write_text("invalid")
        self.set_pressure("nan", 0)
        result = self.check_health()
        for key in ("backup", "updates", "apps", "pressure"):
            self.assertEqual(result[key]["state"], "unavailable", key)
        self.assertIsNone(result["free"])
        self.assertIsNone(result["low"])
        self.assertNotIn("Low disk space: no", result["report"])

    def test_no_backup_drive_and_old_or_interrupted_copy_are_distinct(self):
        for prefs, state in (({}, "unconfigured"), (dict(drive="private"), "never"),
                             (dict(drive="private", last=self.now-86401), "overdue"),
                             (dict(drive="private", last=self.now+5), "unavailable"),
                             (dict(drive="private", pid=42), "failed")):
            with self.subTest(state=state):
                self.q.BACKUP.write_text(json.dumps(prefs))
                self.assertEqual(self.check_health()["backup"]["state"], state)

    def test_old_update_cannot_hide_a_current_failure(self):
        self.latest["time"] -= 9 * 86400 * 1000
        self.assertEqual(self.check_health()["updates"]["state"], "stale")
        self.failed.update(["monet-update.service", "monet-backup.service"])
        result = self.check_health()
        self.assertEqual(result["updates"]["state"], "failed")
        self.assertEqual(result["backup"]["state"], "failed")

    def test_only_repeat_failures_from_the_same_application_count(self):
        def event(name, ident):
            return json.dumps(dict(_SYSTEMD_UNIT=f"systemd-coredump@{ident}.service",
                                   COREDUMP_USER_UNIT=f"app-flatpak-private{name}-{ident}.scope"))
        self.crashes = "\n".join([event("A", 1), event("B", 2), event("A", 1)])
        self.assertEqual(self.check_health()["apps"]["count"], 1)
        self.crashes += "\n" + event("A", 3)
        apps = self.check_health()["apps"]
        self.assertEqual(apps, dict(state="repeated", count=2))

    def test_pressure_requires_short_and_sustained_evidence(self):
        self.set_pressure(80, 0)
        self.assertEqual(self.check_health()["pressure"]["state"], "normal")
        self.set_pressure(15, 11)
        result = self.check_health()["pressure"]
        self.assertEqual(result["state"], "memory")
        self.assertEqual(result["memory"], 11)
        self.set_pressure(65, 60)
        (self.proc / "pressure/memory").unlink()
        self.assertEqual(self.check_health()["pressure"]["state"], "cpu")
