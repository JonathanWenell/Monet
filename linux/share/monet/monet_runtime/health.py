"""Read-only evidence for the on-demand Settings check. Keep names out of results."""
import json
import math
import os
import re

from . import backup_status

DAY = 86400


def service_state(services, area):
    states = {s["state"] for s in services if s["area"] == area}
    return next((state for state in ("failed", "running", "unavailable") if state in states), "ready")


def backup(path, services, now):
    state = service_state(services, "backups")
    try:
        prefs = backup_status.preferences(path, strict=True)
        last = prefs.get("last") or 0
        if state == "failed" or prefs.get("error"):
            state = "failed"
        elif backup_status.active(path):
            state = "running"
        elif prefs.get("pid"):
            state = "failed"
        elif not prefs.get("drive"):
            state = "unconfigured" if state != "unavailable" else state
        elif last > now:
            state = "unavailable"
        elif not last:
            state = "never"
        elif now - last > DAY:
            state = "overdue"
        elif state == "ready":
            state = "recent"
        return dict(state=state, last=last * 1000 if 0 < last <= now else None)
    except (OSError, ValueError):
        return dict(state="failed" if state == "failed" else "unavailable", last=None)


def updates(history, services, now):
    """Update History supplies timestamps in milliseconds."""
    state = service_state(services, "updates")
    items = history.get("items")
    latest = items[0] if isinstance(items, list) and items else None
    stamp = latest.get("time") if isinstance(latest, dict) else None
    outcome = latest.get("result") if isinstance(latest, dict) else None
    known = history.get("ok") is True and outcome in ("done", "skipped", "failed")
    if type(stamp) is not int or not 0 < stamp <= now * 1000:
        stamp = None
    if state == "failed" or (known and outcome == "failed"):
        state = "failed"
    elif state == "ready":
        if not known or stamp is None:
            state = "unavailable"
        elif now * 1000 - stamp > 7 * DAY * 1000:
            state = "stale"
        else:
            state = outcome
    return dict(state=state, last=stamp if known else None, result=outcome if known else None)


def app_failures(run, app_of_unit):
    """Count distinct dumps for a single desktop entry without retaining its ID."""
    raw = run("journalctl", "--quiet", "--no-pager", "--output=json", "--lines=200",
              "--since=-24h", "--output-fields=COREDUMP_USER_UNIT,_SYSTEMD_UNIT",
              "SYSLOG_IDENTIFIER=systemd-coredump", f"COREDUMP_UID={os.getuid()}", timeout=3)
    unknown = dict(state="unavailable", count=None)
    if not raw or not raw.strip():
        # A restricted journal can return an empty query with exit status 0.
        return unknown
    groups = {}
    seen = set()
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            return unknown
        if not isinstance(row, dict):
            return unknown
        record = row.get("_SYSTEMD_UNIT")
        unit = row.get("COREDUMP_USER_UNIT")
        if not isinstance(record, str) or not re.fullmatch(r"systemd-coredump@[^/]+\.service", record):
            continue
        if not isinstance(unit, str) or record in seen:
            continue
        seen.add(record)
        app = app_of_unit(unit)
        if app:
            groups[app] = groups.get(app, 0) + 1
    if not groups:
        return unknown
    count = max(groups.values())
    return dict(state="repeated" if count >= 2 else "observed", count=count)


def averages(path, kind):
    """Use the same kernel stall readings as Monitor Alerts, with a longer window."""
    try:
        for line in path.read_text().splitlines():
            fields = line.split()
            if fields[:1] == [kind]:
                values = dict(item.split("=", 1) for item in fields[1:])
                readings = tuple(float(values[key]) for key in ("avg10", "avg60"))
                if all(math.isfinite(v) and 0 <= v <= 100 for v in readings):
                    return readings
    except (OSError, KeyError, ValueError):
        pass
    return None


def pressure(proc):
    memory = averages(proc / "pressure/memory", "full")
    cpu = averages(proc / "pressure/cpu", "some")
    # Require both windows to be elevated. A busy CPU alone need not block apps.
    if memory and min(memory) >= 10:
        state = "memory"
    elif cpu and min(cpu) >= 50:
        state = "cpu"
    else:
        state = "normal" if memory and cpu else "unavailable"
    return dict(state=state, memory=memory and memory[1], cpu=cpu and cpu[1])
