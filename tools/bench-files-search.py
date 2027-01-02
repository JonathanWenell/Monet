#!/usr/bin/env python3
"""Time the isolated Files worker through its final output on warm, synthetic folders."""
import argparse
import json
from pathlib import Path
import resource
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = 'libmonet_find.so'
SCRIPT = ROOT / 'linux/share/monet/monet_files/find.py'


def worker(root, source, library=None):
    directory = root / ('rust' if library else 'python')
    directory.mkdir()
    script = directory / 'find.py'
    shutil.copyfile(source, script)
    if library:
        shutil.copyfile(library, directory / LIBRARY)
        # A missing dependency would silently benchmark the fallback twice.
        subprocess.run([sys.executable, '-I', '-S', '-c',
                        "import runpy,sys; sys.exit(runpy.run_path(sys.argv[1])['_native_ranker']() is None)",
                        str(script)], check=True)
    return [sys.executable, '-I', '-S', str(script)]


def child_cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def sample(command, request, count):
    cpu = child_cpu()
    start = time.perf_counter_ns()
    output = subprocess.run(command, input=request, stdout=subprocess.PIPE, timeout=12, check=True).stdout
    elapsed = (time.perf_counter_ns() - start) / 1e6
    used = (child_cpu() - cpu) * 1000
    # Preview length depends on scheduling. Compare every final row including
    # metadata and ranks. A time-limited scan is not a comparable result.
    records = [json.loads(line) for line in output.splitlines()]
    rows = [row for tag, batch in records if tag == 'rows' for row in batch]
    if records[-1] != ['done', 'done'] or len(rows) != count:
        raise RuntimeError(f'Incomplete scan of {count} files')
    return elapsed, used, rows


def measure(root, commands, count, repeats):
    folder = root / 'photos'
    folder.mkdir(exist_ok=True)
    for i in range(len(list(folder.iterdir())), count):
        (folder / f'Foto {i} - edit {i % 7}.jpg').touch()
    request = json.dumps([str(folder), 'foto', True, 'all']).encode()
    wall = {name: [] for name in commands}
    cpu = {name: [] for name in commands}
    expected = None
    for run in range(repeats + 1):
        for name in (commands if run % 2 == 0 else reversed(commands)):
            duration, used, rows = sample(commands[name], request, count)
            if expected is None:
                expected = rows
            elif rows != expected:
                raise RuntimeError(f'Different results for {name} with {count} files')
            if run:  # Warm up both implementations before alternating timed pairs.
                wall[name].append(round(duration, 2))
                cpu[name].append(round(used, 2))
    return dict(files=count, median_ms={k: median(v) for k, v in wall.items()},
                median_cpu_ms={k: median(v) for k, v in cpu.items()}, samples_ms=wall, cpu_ms=cpu)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', type=Path, default=ROOT / 'target/release' / LIBRARY)
    parser.add_argument('--baseline-worker', type=Path, default=SCRIPT,
                        help='Earlier find.py for comparison. Defaults to the current Python fallback.')
    parser.add_argument('--repeats', type=int, default=7)
    parser.add_argument('--counts', type=int, nargs='+', default=[200, 2000, 4096, 10000, 60000])
    args = parser.parse_args()
    if args.repeats < 1 or not all(1 <= n <= 60000 for n in args.counts):
        parser.error('Use positive repeats and 1 to 60000 files.')
    with tempfile.TemporaryDirectory(prefix='monet-find-bench-') as tmp:
        root = Path(tmp)
        commands = dict(baseline=worker(root, args.baseline_worker), candidate=worker(root, SCRIPT, args.library))
        for count in sorted(set(args.counts)):
            print(json.dumps(measure(root, commands, count, args.repeats)), flush=True)


if __name__ == '__main__':
    main()
