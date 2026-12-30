#!/usr/bin/env python3
"""Measure Fusion on Linux while minimized or, on request, open in the background.

The total covers each distinct Fusion Bottles scope once. Role estimates use processes
present at both ends of a sample. Short-lived work remains in the total.
No window, account or scheduler changes.
"""
import argparse
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import re
import runpy
import statistics
import time


ROOT = Path(__file__).resolve().parents[1]
fusion = runpy.run_path(str(ROOT / "linux/share/monet/store-app/fusion.py"))


def role(program):
    # Wine threads can change names while serving a request. Never include
    # a path, window title or command-line argument in the report.
    name = program.partition(b"\0")[0].replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower()
    return {
        b"fusion360.exe": "editor",
        b"adskidentitymanager.exe": "identity",
        b"msedgewebview2.exe": "webview2",
        b"qtwebengineprocess.exe": "qt_web",
        b"wineserver": "wine_server",
        b"wineserver64": "wine_server",
    }.get(name, "other")


def webview_role(command):
    # These are process roles. Even with software rendering, WebView2 can
    # run a graphics process. Its CPU time is not GPU utilization.
    args = command.split(b"\0")[1:]
    if b"--type=renderer" in args:
        return "webview2.renderer"
    if b"--type=gpu-process" in args:
        return "webview2.graphics"
    return "webview2.other"


def webview_policy(command):
    """Report only the observed override. A GPU process alone proves nothing."""
    if len(command) > 65536 or not command.endswith(b"\0"):
        return None  # The end of the command may contain more switches.
    args = command.lower().split(b"\0")[1:]
    if b"--webview-exe-name=fusion360.exe" not in args or b"--embedded-browser-webview=1" not in args:
        return None
    if any(arg.startswith(b"--type=") for arg in args):
        return None
    return "disabled" if b"--disable-gpu" in args else "default"


def snapshot(scope, proc=Path("/proc"), *, policies=None):
    now = time.monotonic()
    counters = dict(line.split() for line in (scope / "cpu.stat").read_text().splitlines())
    if "usage_usec" not in counters:
        raise RuntimeError("CPU accounting is unavailable for this Bottles scope")
    total = int(counters["usage_usec"])
    ticks = {}
    for pid in (scope / "cgroup.procs").read_text().split():
        if not pid.isdecimal():
            continue
        folder = proc / pid
        try:
            with (folder / "cmdline").open("rb") as stream:
                prefix = stream.read(512)
                category = role(prefix)
                if category == "webview2":
                    command = prefix + stream.read(65537 - len(prefix))
                    category = webview_role(command)
                    if policies is not None and category == "webview2.other":
                        policy = webview_policy(command)
                        if policy:
                            policies.add(policy)
            # stat fields 14, 15 and 22. Pair by start time as well as PID.
            fields = (folder / "stat").read_bytes().rsplit(b") ", 1)[1].split()
            ticks[pid, fields[19], category] = int(fields[11]) + int(fields[12])
        except (OSError, ValueError, IndexError):
            continue
    return now, total, ticks


def interval(first, last, hz):
    start, before, previous = first
    end, after, current = last
    seconds = end - start
    if seconds <= 0 or after < before:
        raise ValueError("Invalid sample or restarted Bottles scope")
    costs = Counter(total=(after - before) / 10000 / seconds)
    for key in previous.keys() & current.keys():
        if current[key] >= previous[key]:
            percent = (current[key] - previous[key]) * 100 / hz / seconds
            costs[key[2]] += percent
            if key[2].startswith("webview2."):
                costs["webview2"] += percent
    return costs


def report(readings, hz):
    samples = []
    weighted = Counter()
    web = Counter()
    for previous, current in zip(readings, readings[1:]):
        costs = interval(previous, current, hz)
        samples.append({k: round(v, 2) for k, v in costs.items() if not k.startswith("webview2.")})
        for key, percent in costs.items():
            cpu = percent * (current[0] - previous[0])
            if key.startswith("webview2."):
                web[key.removeprefix("webview2.")] += cpu
            else:
                weighted[key] += cpu
    duration = readings[-1][0] - readings[0][0]
    return dict(seconds=round(duration, 2), units="percent of one logical CPU",
                mean={k: round(v / duration, 2) for k, v in weighted.items()},
                webview2_mean_by_role={k: round(v / duration, 2) for k, v in web.items()},
                median_total=round(statistics.median(s["total"] for s in samples), 2),
                peak_3s={k: max(s.get(k, 0) for s in samples) for k in weighted},
                samples_3s=samples)


def scope_snapshot(scopes, policies):
    # An editor may start in its own scope despite sharing the Wine server.
    # Reject process migration during a sample instead of double counting.
    ticks = {}
    total = 0
    start = time.monotonic()
    for scope in scopes:
        _, usage, tasks = snapshot(scope, policies=policies)
        if ticks.keys() & tasks.keys():
            raise RuntimeError("A process changed Bottles scopes")
        total += usage
        ticks.update(tasks)
    return start, total, ticks


def device_bytes(groups, device):
    """Use one device only. A mapped volume and its physical disk can report the same I/O."""
    totals = dict(rbytes=0, wbytes=0)
    for group in groups:
        for line in (group / 'io.stat').read_text().splitlines():
            name, *fields = line.split()
            if name == device:
                counters = dict(field.split('=', 1) for field in fields)
                for key in totals:
                    totals[key] += int(counters[key])
    return totals


def background_check(connection, windows):
    from Xlib import X, Xatom
    active = connection.screen().root.get_property(connection.intern_atom('_NET_ACTIVE_WINDOW'),
                                                   Xatom.WINDOW, 0, 1)
    if not active or len(active.value) != 1 or any(w.id == active.value[0] for w in windows):
        raise RuntimeError("Keep the Fusion editor in the background during measurement")
    if any(w.get_attributes().map_state != X.IsViewable for w in windows):
        raise RuntimeError("Background measurement requires mapped editor windows")


def measure(seconds, connection, *, background=False, device=None):
    from Xlib import X, Xatom

    root = fusion["bottle"](Path.home())
    scopes = fusion["application_scopes"]()
    # The installed shortcut references the preview or image helper, never
    # this checkout. Identify the running executable and prefix directly.
    def running():
        owners = {}
        for candidate in fusion["bottle_pids"](scopes):
            try:
                if fusion["client_program"](Path("/proc", candidate), root) != b"360":
                    continue
                group = Path("/proc", candidate, "cgroup").read_text().strip()
            except OSError:
                continue
            scope = scopes / Path(group).name
            if (group != "0::/" + str(scope.relative_to("/sys/fs/cgroup"))
                    or not re.fullmatch(rf"app-flatpak-{re.escape(fusion['BOTTLES'])}-[0-9]+\.scope", scope.name)):
                raise RuntimeError("Unexpected Bottles scope")
            owners[int(candidate)] = scope
        return owners

    owners = running()
    if not owners:
        raise RuntimeError("Expected at least one running Monet Fusion instance")
    groups = set(owners.values())
    windows = fusion["design_windows"](connection, owners.keys())
    if not windows:
        raise RuntimeError("Expected identified Fusion design windows for every editor")
    state = connection.intern_atom("_NET_WM_STATE")
    minimized = connection.intern_atom("_NET_WM_STATE_HIDDEN")
    for window in windows:
        mask = X.StructureNotifyMask | (X.FocusChangeMask if background else 0)
        window.change_attributes(event_mask=mask)

    def check():
        if running() != owners or fusion["design_windows"](connection, owners.keys()) != windows:
            raise RuntimeError("The set of Fusion windows changed during measurement")
        if background:
            background_check(connection, windows)
        else:
            for window in windows:
                flags = window.get_property(state, Xatom.ATOM, 0, 64)
                if not flags or minimized not in flags.value or window.get_attributes().map_state != X.IsUnmapped:
                    raise RuntimeError("Keep all Fusion windows minimized during measurement")
        while connection.pending_events():
            event = connection.next_event().type
            if background and event in (X.UnmapNotify, X.FocusIn):
                raise RuntimeError("Background editor focus or visibility changed")
            if event in (X.MapNotify, X.DestroyNotify):
                raise RuntimeError("Fusion reopened or exited during measurement")

    hz = os.sysconf("SC_CLK_TCK")
    check()
    policies = set()
    readings = [scope_snapshot(groups, policies)]
    storage = [device_bytes(groups, device)] if device else []
    for elapsed in range(3, seconds + 1, 3):
        time.sleep(max(0, readings[0][0] + elapsed - time.monotonic()))
        check()
        current = scope_snapshot(groups, policies)
        if abs(current[0] - readings[0][0] - elapsed) > 1:
            raise RuntimeError("Measurement interrupted. Retry with the computer awake.")
        readings.append(current)
        if device:
            storage.append(device_bytes(groups, device))
    check()
    result = report(readings, hz)
    result.update(windows=len(windows), editors=len(owners), scopes=len(groups))
    result['window_state'] = 'mapped-background' if background else 'minimized'
    if device:
        result['io_device'] = device
        result['io_samples_3s'] = []
        for first, last in zip(storage, storage[1:]):
            delta = {key: last[key] - value for key, value in first.items()}
            if min(delta.values()) < 0:
                raise RuntimeError('Storage counters reset during measurement')
            result['io_samples_3s'].append(delta)
    result["webview2_gpu_policy"] = (next(iter(policies)) if len(policies) == 1
                                     else "mixed" if policies else "unknown")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=90, help="Multiple of 30, from 30 to 600")
    parser.add_argument("--background", action="store_true", help="Require a mapped, unfocused editor instead of a minimized one")
    parser.add_argument("--io-device", help="Also sample one block device by major:minor, e.g. 259:0")
    args = parser.parse_args()
    if not 30 <= args.seconds <= 600 or args.seconds % 30:
        parser.error("--seconds must be a multiple of 30 from 30 to 600")
    if args.io_device is not None and (not re.fullmatch(r'[0-9]+:[0-9]+', args.io_device)
                                       or not (Path('/sys/dev/block') / args.io_device).exists()):
        parser.error("--io-device requires an existing block device in major:minor form")
    try:
        from Xlib import error as xerror
    except ImportError:
        raise SystemExit("Install python3-xlib to measure the Fusion window.")
    try:
        with closing(fusion["window_display"]()) as connection:
            print(json.dumps(measure(args.seconds, connection, background=args.background, device=args.io_device),
                             sort_keys=True, indent=2))
    except (xerror.DisplayError, xerror.ConnectionClosedError, xerror.XError):
        raise SystemExit("Fusion closed or the desktop connection was lost.")
    except (OSError, RuntimeError, ValueError) as error:
        raise SystemExit(str(error))
