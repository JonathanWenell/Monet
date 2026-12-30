"""Small per-window summaries of direct children. No second directory walk or on-disk history."""
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path


ROOTS = 8
ENTRIES = 4096
PER_DIRECTION = 20
GROWTH_BYTES = 500_000_000
GROWTH_PERCENT = 25


@dataclass(frozen=True, slots=True)
class Mount:
    path: Path
    key: str
    device: str
    kind: str


@dataclass(frozen=True, slots=True)
class Scope:
    root: Path
    mount: Mount
    generation: str
    directory: tuple
    excluded: frozenset


@dataclass(frozen=True, slots=True)
class Sample:
    scope: Scope
    finished: float
    total: int
    skipped: int
    limited: bool
    entries: tuple
    watched: tuple = ()


@dataclass(frozen=True, slots=True)
class Change:
    path: Path
    folder: bool
    before: int | None
    after: int | None

    @property
    def delta(self):
        return (self.after or 0) - (self.before or 0)


@dataclass(frozen=True, slots=True)
class Comparison:
    finished: float
    previous: float | None = None
    previous_skipped: int = 0
    limited: bool = False
    net: int | None = None
    changes: tuple = ()
    alerts: tuple = ()


def growth_alerts(previous, current):
    """Two known values from the same complete walks, even outside the top listings."""
    earlier = {(item.path, item.folder): item.size for item in previous.watched}
    for item in current.watched:
        before = earlier.get((item.path, item.folder))
        if before is not None:
            growth = item.size - before
            if growth >= GROWTH_BYTES and growth * 100 >= before * GROWTH_PERCENT:
                yield Change(item.path, item.folder, before, item.size)


def compare(previous, current):
    """Rank increases and decreases separately. Unknown sizes never become zero."""
    if previous is None or previous.scope != current.scope:
        return Comparison(current.finished, limited=current.limited)
    old = {name: (size, folder) for name, size, folder in previous.entries}
    changes = []
    root = current.scope.root
    for name, size, folder in current.entries:
        prior = old.pop(name, None)
        if prior is None and (previous.limited or previous.skipped):
            continue
        before = prior[0] if prior else None
        if size is None or (prior and before is None) or (before or 0) == size:
            continue
        changes.append(Change(root / name, folder, before, size))
    if not current.limited and not current.skipped:
        changes.extend(Change(root / name, folder, size, None)
                       for name, (size, folder) in old.items() if size)
    changes.sort(key=lambda row: (-abs(row.delta), row.path.name.casefold()))
    increases = [entry for entry in changes if entry.delta > 0][:PER_DIRECTION]
    decreases = [entry for entry in changes if entry.delta < 0][:PER_DIRECTION]
    ranked = sorted(increases + decreases, key=lambda row: -abs(row.delta))
    net = None if previous.skipped or current.skipped else current.total - previous.total
    alerts = tuple(growth_alerts(previous, current)) if net is not None else ()
    return Comparison(current.finished, previous.finished, previous.skipped, previous.limited or current.limited,
                      net, tuple(ranked), alerts)


class ScanHistory:
    """Only the window accepts results. A cancelled or retired reader cannot publish a sample."""
    def __init__(self):
        self.samples = OrderedDict()

    def baselines(self):
        # A partial scan can help on a permanently restricted volume, but
        # should never displace a complete baseline for the same scope.
        return {root: next((s for s in reversed(pair) if not s.skipped), pair[-1])
                for root, pair in self.samples.items()}

    @staticmethod
    def prepare(report, scope, baselines, finished):
        if not report.complete or scope is None or report.folder != scope.root:
            return None, None
        # The scanner already sorted the root listing by allocated size.
        # Keep names and counts only, never reports or compressed scan pages.
        entries = tuple((item.path.name, None if item.partial else item.size, item.folder)
                        for item in report.items[:ENTRIES])
        current = Sample(scope, finished, report.size, report.skipped, len(report.items) > ENTRIES, entries,
                         report.watched)
        prior = baselines.get(scope.root)
        return current, compare(prior, current)

    def accept(self, sample):
        root = sample.scope.root
        previous = self.baselines().get(root)
        self.samples[root] = (previous, sample) if previous and previous.scope == sample.scope else (sample,)
        self.samples.move_to_end(root)
        while len(self.samples) > ROOTS:
            self.samples.popitem(last=False)
