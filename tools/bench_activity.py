"""Optional post-readiness accounting shared by the private desktop benchmarks."""
import os
from pathlib import Path
import time


def run_order(variants, index):
    """Rotate first position every round, including two-way comparisons."""
    names = list(variants)
    offset = index % len(names)
    return names[offset:] + names[:offset]


def power_state():
    paths = {
        'platform': Path('/sys/firmware/acpi/platform_profile'),
        'cpu_preference': Path('/sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference'),
    }
    for supply in Path('/sys/class/power_supply').glob('*'):
        try:
            if (supply / 'type').read_text().strip() == 'Mains':
                paths[supply.name + '_online'] = supply / 'online'
        except OSError:
            continue
    result = {}
    for key, path in paths.items():
        try:
            result[key] = path.read_text().strip()
        except OSError:
            pass
    return result


def counters(pid, proc=Path('/proc')):
    folder = proc / str(pid)
    # stat fields 14–17 and 22. The command field can contain ')' and spaces.
    fields = (folder / 'stat').read_bytes().rsplit(b') ', 1)[1].split()
    io = dict(line.split(': ') for line in (folder / 'io').read_text().splitlines())
    return (time.monotonic(), int(fields[19]), sum(map(int, fields[11:15])),
            int(io['read_bytes']), int(io['write_bytes']))


def interval(first, last, hz):
    elapsed = last[0] - first[0]
    if elapsed <= 0 or first[1] != last[1] or any(b < a for a, b in zip(first[2:], last[2:])):
        raise ValueError('Process changed or counters reset during idle sample')
    return dict(seconds=round(elapsed, 4), cpu_percent=round(100 * (last[2] - first[2]) / hz / elapsed, 3),
                read_bytes=last[3] - first[3], write_bytes=last[4] - first[4])


def idle(process, seconds):
    """A quiet window after a one-second settling period. No polling of the UI."""
    time.sleep(1)
    first = counters(process.pid)
    time.sleep(seconds)
    last = counters(process.pid)
    if process.poll() is not None:
        raise RuntimeError('Application exited during idle measurement')
    return interval(first, last, os.sysconf('SC_CLK_TCK'))


def add_options(parser):
    parser.add_argument('--idle-seconds', type=int, default=0, choices=range(61), metavar='0-60',
                        help='Measure CPU and storage I/O of the ready process and reaped children after 1 s')
    parser.add_argument('--prime-cache', action='store_true',
                        help='Run one extra unmeasured launch per variant before --reuse-cache samples')
