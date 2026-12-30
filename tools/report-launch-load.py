#!/usr/bin/env python3
"""Check that each launch had one outcome and background work covered every click."""
import argparse
import json
from pathlib import Path
import statistics


def coverage(records, first, last):
    if (len(records) < 2 or records[0]['time'] > first or records[-1]['time'] < last
            or any(not 0 < b['time'] - a['time'] < 3 or b['count'] <= a['count']
                   for a, b in zip(records, records[1:]))):
        raise ValueError('Load progress does not cover the click series')
    a, b = records[0], records[-1]
    elapsed = b['time'] - a['time']
    return dict(per_second=round((b['count'] - a['count']) / elapsed, 3),
                cpu_percent=round(100 * (b['cpu'] - a['cpu']) / elapsed, 2))


def review(data, pairs):
    rows = data['samples']
    power = data['power_before']
    if not power or power != data['power_after'] or any(r['power'] != power for r in rows):
        raise ValueError('Power changed or unavailable')
    if not rows or any(a['click'] >= b['click'] for a, b in zip(rows, rows[1:])):
        raise ValueError('Missing or unordered click series')
    events = data['events']
    summary = {}
    for entry in ['dock', 'menu']:
        series = [r for r in rows if r['entry'] == entry]
        stats = dict(clicks=len(series), missed=sum(any(not r[k] for k in ('processes', 'windows', 'activations'))
                                                    for r in series),
                     duplicate=sum(any(r[k] > 1 for k in ('processes', 'windows', 'activations')) for r in series),
                     failed=sum(not r['ok'] for r in series),
                     over_6s=sum(r['ok'] and r['elapsed_ms'] > 6000 for r in series))
        for action in ['start', 'activate']:
            group = [r for r in series if r['action'] == action]
            values = [r['elapsed_ms'] for r in group if r['ok']]
            stats[action] = dict(count=len(group), median_ms=round(statistics.median(values), 2) if values else None,
                                 max_ms=max(values, default=None))
        summary[entry] = stats
    order = [(i, entry, action) for i in range(pairs)
             for entry in (('menu', 'dock') if i % 2 else ('dock', 'menu')) for action in ('start', 'activate')]
    complete = order == [(r['pair'], r['entry'], r['action']) for r in rows]
    # Check the whole log too. Late process starts can fall between click observation windows.
    starts = [e for e in events if e['event'] == 'start']
    active = [e for e in events if e['event'] == 'active']
    ok = (complete and len(starts) == pairs * 2 and len(active) == pairs * 4
          and all([a['pid'] for a in active[i*2:i*2+2]] == [e['pid'], e['pid']] for i, e in enumerate(starts))
          and all(not any(s[k] for k in ('missed', 'duplicate', 'failed')) for s in summary.values()))
    return dict(ok=ok, complete=complete, entries=summary, starts=len(starts), activations=len(active))


def report(path, pairs):
    data = json.loads((path / 'result.json').read_text())
    result = review(data, pairs)
    if 'client' in data:
        result['client'] = data['client']
    samples = data['samples']
    if data.get('loaded'):
        last = samples[-1]
        workers = {}
        for i, name in enumerate(('voice', 'transfer', 'shader', 'shader', 'shader', 'shader')):
            key = f'{name}-{i}'
            records = [json.loads(line) for line in (path / (key + '.jsonl')).read_text().splitlines()]
            workers[key] = coverage(records, samples[0]['click'], last['click'] + (last['elapsed_ms'] or 0) / 1000)
        result['workers'] = workers
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--pairs', type=int, default=10)
    args = parser.parse_args()
    result = report(args.path, args.pairs)
    print(json.dumps(result, indent=2))
    raise SystemExit(not result['ok'])
