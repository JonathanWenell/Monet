#!/usr/bin/env python3
"""Read historical session timings without logging out or launching an editor.

The journal markers measure logind to the graphical session target. Fusion's
own timers start inside the application. Neither establishes first usable
input, and prior launches need not have the same build, power or cache state.
Only durations and sample counts are exported.
"""
import argparse
import json
import os
from pathlib import Path
import pwd
import re
import runpy
import statistics
import subprocess


ROOT = Path(__file__).resolve().parents[1]
PHASES = ('initializeGUI2', 'finishingSetup', 'StartupCompleteTask')
TIMING = re.compile(rb'\(total (\d+(?:\.\d+)?)s diff [\d.]+s\) PERF: '
                    rb'(initializeGUI2|finishingSetup|StartupCompleteTask) [\d.eE+-]+ END\.')


def session_delay(starts, targets):
    """Use a single unambiguous pair from the same boot, in monotonic time."""
    if len(starts) != 1 or len(targets) != 1 or starts[0]['_BOOT_ID'] != targets[0]['_BOOT_ID']:
        return None
    usec = int(targets[0]['__MONOTONIC_TIMESTAMP']) - int(starts[0]['__MONOTONIC_TIMESTAMP'])
    if usec > 0:
        return {'session_ms': round(usec / 1000, 3)}


def journal(boot, *options):
    result = subprocess.run(['journalctl', '--no-pager', '-o', 'json', '--output-fields=_BOOT_ID',
                             '-b', str(-boot), *options], capture_output=True, timeout=20)
    if result.returncode:
        return []
    return [json.loads(line) for line in result.stdout.splitlines() if line.startswith(b'{')]


def login_history(samples):
    account = re.escape(pwd.getpwuid(os.getuid()).pw_name)
    for boot in range(samples):
        starts = journal(boot, '-u', 'systemd-logind', '-g',
                         rf"New session .*of user '{account}' with class 'user' and type 'wayland'")
        targets = journal(boot, '--user', '_COMM=systemd', '-g', r'^Reached target graphical-session\.target\b')
        delay = session_delay(starts, targets)
        if delay:
            yield delay


def startup_times(lines):
    times = {}
    for line in lines:
        match = TIMING.search(line)
        if match:
            name = match[2].decode()
            if name != PHASES[len(times)]:
                return None
            value = float(match[1])
            if value < max(times.values(), default=0):
                return None
            times[name] = value
            if len(times) == len(PHASES):
                return {key + '_ms': round(sec * 1000, 3) for key, sec in times.items()}


def fusion_history(bottle, samples):
    """One record per log. Wine can expose the same user directory via aliases."""
    pattern = 'drive_c/users/*/AppData/Local/Autodesk/Autodesk Fusion 360/*/logs/*.log'
    files = {}
    for path in bottle.glob(pattern):
        try:
            if path.is_file() and path.resolve().is_relative_to(bottle):
                info = path.stat()
                files[info.st_dev, info.st_ino] = (info.st_mtime_ns, path)
        except (OSError, RuntimeError):
            continue
    for _, path in sorted(files.values(), reverse=True)[:samples]:
        try:
            with path.open('rb') as stream:
                result = startup_times(stream.read(4 * 1024 * 1024).splitlines())
            if result:
                yield result
        except OSError:
            continue


def summary(rows):
    values = list(rows)
    return dict(count=len(values), samples=values,
                timings={key: dict(median_ms=round(statistics.median(v[key] for v in values), 3),
                                   max_ms=max(v[key] for v in values))
                         for key in (values[0] if values else {})})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=5, metavar='1-30',
                        help='Recent boots and log files to inspect, newest first')
    parser.add_argument('--include-fusion', action='store_true', help='Read local Fusion performance markers')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.samples <= 30:
        parser.error('samples must be between 1 and 30')
    report = dict(scope=__doc__, requested=args.samples, login=summary(login_history(args.samples)))
    if args.include_fusion:
        fusion = runpy.run_path(str(ROOT / 'linux/share/monet/store-app/fusion.py'))
        report['fusion'] = summary(fusion_history(fusion['bottle'](Path.home()), args.samples))
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    for name in ('login', 'fusion'):
        if name in report:
            print(name, report[name]['count'], report[name]['timings'])
    return int(any(not report[name]['count'] for name in ('login', 'fusion') if name in report))


if __name__ == '__main__':
    raise SystemExit(main())
