"""Offline sun-driven light changes, including polar and date-line locations."""
from datetime import datetime, timedelta, timezone
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('daylight', str(ROOT/'linux/libexec/monet-daylight'))
spec = importlib.util.spec_from_loader(loader.name, loader)
daylight = importlib.util.module_from_spec(spec); loader.exec_module(daylight)

class Daylight(unittest.TestCase):
    def light(self, stamp, where=(59.32938, 18.06871)):
        return daylight.light_at(datetime.fromisoformat(stamp), where)

    def test_scheduled_alarms_match_minute_checks_over_complete_days(self):
        for date, where in [
                ('2026-03-29', (59.3, 18.1)), ('2026-10-25', (59.3, 18.1)),
                ('2026-02-02', (0, 179)), ('2026-07-14', (0, -179)),
                ('2026-12-21', (78, 15)), ('2026-06-22', (78, 15)),
                ('2026-12-21', (67.3, 24.7)), ('2028-02-29', None)]:
            with self.subTest(date=date, where=where):
                start = datetime.fromisoformat(date).replace(tzinfo=timezone.utc)
                expected, scheduled = [], []
                previous = daylight.light_at(start.astimezone(), where)
                for n in range(1, 1441):
                    instant = start + timedelta(minutes=n)
                    current = daylight.light_at(instant.astimezone(), where)
                    if previous != current:
                        expected.append(instant)
                    previous = current
                for n in range(0, 1440, 360):
                    check = start + timedelta(minutes=n)
                    edges = daylight.transitions(check.astimezone(), where)
                    scheduled.extend(t for t in edges if t <= check + timedelta(hours=6))
                self.assertEqual(scheduled, expected)

    def test_alarm_overlap_covers_the_next_check_and_uses_utc(self):
        noon = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
        edge, = daylight.transitions(noon, (59.3, 18.1))
        start = (edge - timedelta(hours=6, minutes=4)).astimezone(ZoneInfo('Pacific/Auckland'))
        self.assertIn(edge, list(daylight.transitions(start, (59.3, 18.1))))
        self.assertEqual(edge.tzinfo, timezone.utc)
        self.assertEqual((edge.second, edge.microsecond), (0, 0))
    def test_stockholm_october_sunset_precedes_old_five_pm_change(self):
        self.assertEqual(self.light('2026-10-30T15:45:00+01:00'), 'mist')
        self.assertEqual(self.light('2026-10-30T16:15:00+01:00'), 'smoke')
        self.assertEqual(self.light('2026-10-30T06:30:00+01:00'), 'smoke')
        self.assertEqual(self.light('2026-10-30T07:15:00+01:00'), 'mist')
    def test_polar_day_and_night_do_not_fall_back_to_clock_hours(self):
        for hour in [0,6,12,18]:
            self.assertEqual(self.light(f'2026-06-21T{hour:02}:00:00+02:00',(78.2,15.6)), 'mist')
            self.assertEqual(self.light(f'2026-12-21T{hour:02}:00:00+01:00',(78.2,15.6)), 'smoke')
    def test_same_instant_across_timezones_dst_and_date_line(self):
        for where in [(59.3,18.1),(-36.85,174.76),(0,-179),(0,179)]:
            for stamp in ['2026-10-25T01:30:00+00:00','2026-03-29T01:30:00+00:00','2026-06-21T20:30:00+00:00']:
                now=datetime.fromisoformat(stamp)
                expected=daylight.light_at(now,where)
                for zone in ['Europe/Stockholm','Pacific/Auckland','America/Los_Angeles']:
                    self.assertEqual(daylight.light_at(now.astimezone(ZoneInfo(zone)),where),expected)
        self.assertEqual(self.light('2026-06-22T12:00:00+12:00',(-36.85,174.76)),'mist')
        self.assertEqual(self.light('2026-06-22T00:00:00+12:00',(-36.85,174.76)),'smoke')
    def test_location_validation_timezone_fallback_and_no_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            config=Path(tmp);(config/'monet').mkdir();file=config/'monet/weather.json'
            file.write_text(json.dumps(dict(place='Stockholm',latitude=59.3,longitude=18.1)))
            self.assertEqual(daylight.location(config,'Europe/London'),(59.3,18.1))
            for bad in ['{}','null','{',json.dumps(dict(place='Bad',latitude=float('nan'),longitude=0))]:
                file.write_text(bad)
                self.assertAlmostEqual(daylight.location(config,'Europe/Stockholm')[0],59.333333,places=4)
                self.assertIsNone(daylight.location(config,'Unknown/Zone'))
            self.assertEqual(daylight.light_at(datetime(2026,1,1,12,tzinfo=timezone.utc),None),'mist')

class Schedule(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = dict(HOME=str(self.home), XDG_CONFIG_HOME=str(self.home),
                        XDG_RUNTIME_DIR=str(self.home), PATH=f"{self.home}:/usr/bin:/bin",
                        DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent")
        self.log = self.home / "calls"
        self.choice = self.home / "monet/light"
        self.choice.parent.mkdir()
        (self.home / "kdeglobals").write_text("[General]\nColorScheme=Personal\n")
        light = (ROOT / 'linux/libexec/monet-light').read_text()
        self.light = self.home / "monet-light"
        self.light.write_text(light.replace("@LIBEXECDIR@", str(self.home)))
        self.tool("systemctl", 'echo "$*" >> "$HOME/calls"')
        self.tool("systemd-run", 'printf "%s\\n" "$@" >> "$HOME/calls"; test ! -f "$HOME/fail"')
        self.tool("monet-daylight", """
            if [ "$1" = --transitions ]; then
                cat "$HOME/changes"
            else
                echo mist
            fi""")

    def tool(self, name, script):
        path = self.home / name
        path.write_text("#!/bin/sh\n" + script + "\n")
        path.chmod(0o755)

    def schedule(self, changes):
        self.log.write_text("")
        (self.home / "changes").write_text(changes)
        subprocess.run(["bash", self.light, "schedule"], env=self.env, check=True, timeout=5)
        return self.log.read_text().splitlines()

    def test_manual_and_polar_days_clear_alarms_and_writes_arm_each_transition(self):
        stop = ["--user stop monet-light-sun.timer", "--user stop monet-light-retry.timer"]
        events = "2026-03-20 04:00:00 UTC\n2026-03-20 04:05:00 UTC\n"
        for choice in ("mist\n", "smoke"):
            self.choice.write_text(choice)
            self.assertEqual(self.schedule(events), stop)
        self.choice.unlink()
        self.assertEqual(self.schedule(""), stop)
        calls = self.schedule(events)
        self.assertEqual(calls[:2], stop)
        self.assertEqual([x for x in calls if x.startswith("--on-calendar")],
                         ["--on-calendar=" + t for t in events.splitlines()])
        self.assertEqual(calls[-2:], [str(self.light), "auto"])

    def test_timer_failure_retries_without_changing_the_preference(self):
        self.choice.write_text("hours\n")
        (self.home / "fail").touch()
        calls = self.schedule("2026-03-20 04:05:00 UTC")
        self.assertEqual(calls[-1], "--user --no-block start monet-light-retry.timer")
        self.assertEqual(self.choice.read_text(), "hours\n")

    def test_choice_written_while_arming_an_alarm_cancels_the_alarm(self):
        self.choice.write_text("hours\n")
        self.tool("systemd-run", 'echo armed >> "$HOME/calls"; echo smoke > "$HOME/monet/light"')
        calls = self.schedule("2026-03-20 04:05:00 UTC")
        self.assertEqual(calls.count("armed"), 1)
        self.assertEqual(calls[-2:], ["--user stop monet-light-sun.timer",
                                     "--user stop monet-light-retry.timer"])

    def test_install_watches_only_preferences_and_location(self):
        units = ROOT / "linux/systemd/user"
        watch = (units / "monet-light.path").read_text()
        self.assertEqual([line for line in watch.splitlines() if line.startswith("PathChanged=")],
                         ["PathChanged=%E/monet/light", "PathChanged=%E/monet/weather.json"])
        self.assertIn("Unit=monet-light.service", watch)
        for name in ("monet-light.path", "monet-light-retry.timer"):
            self.assertIn("PartOf=monet-light.timer", (units / name).read_text())
            for path in ("linux/install.sh", "linux/uninstall.sh", "tools/install-desktop-preview.py"):
                self.assertIn(name, (ROOT / path).read_text())


if __name__ == '__main__': unittest.main()
