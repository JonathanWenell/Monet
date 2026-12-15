"""Installer-only scheduling and read-only health samples; no firmware changes."""
import os
from pathlib import Path
import time


class WriteSpeed:
    """Sample writes to the selected Monet partition, excluding other drives."""

    def __init__(self):
        self.previous = None

    def sample(self, device):
        try:
            number = os.stat(device).st_rdev
            counters = Path(f'/sys/dev/block/{os.major(number)}:{os.minor(number)}/stat')
            # The kernel's seventh counter is sectors written, in 512-byte units
            # even on drives with a different logical block size.
            written = int(counters.read_text().split()[6]) * 512
        except (OSError, ValueError, IndexError):
            self.previous = None
            return None
        now = time.monotonic()
        previous = self.previous
        self.previous = number, written, now
        if previous is None:
            return None
        source, before, start = previous
        if source != number or written < before or now <= start:
            return None
        return int((written - before) / (now - start))


def gentler():
    """The worker and its children use at most two available logical CPUs."""
    available = sorted(os.sched_getaffinity(0))
    if not available:
        raise OSError('No CPUs are available to the installer')
    selected = available[:2]
    os.sched_setaffinity(0, selected)
    os.nice(10)
    os.environ['RAYON_NUM_THREADS'] = str(len(selected))
    os.environ['OMP_NUM_THREADS'] = str(len(selected))
    return len(selected)


def sample(thermal=Path('/sys/class/thermal'), memory=Path('/proc/meminfo')):
    temperatures = []
    for path in thermal.glob('thermal_zone*/temp'):
        try:
            value = int(path.read_text().strip()) / 1000
            if 0 < value < 150:
                temperatures.append(value)
        except (OSError, ValueError):
            pass
    available = None
    try:
        for line in memory.read_text().splitlines():
            if line.startswith('MemAvailable:'):
                available = max(0, int(line.split()[1])) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return dict(temperature=max(temperatures) if temperatures else None, available=available)
