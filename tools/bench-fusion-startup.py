#!/usr/bin/env python3
"""Observe one manually controlled Fusion launch in a clean test session.

This never launches, raises, closes or sends events to an application.
Window presence and the operator's first successful response are separate clocks.
"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import runpy
import time

ROOT = Path(__file__).resolve().parents[1]
fusion = runpy.run_path(str(ROOT / 'linux/share/monet/store-app/fusion.py'))
power = runpy.run_path(str(ROOT / 'tools/bench_activity.py'))['power_state']
EVENTS = ('start', 'prompt', 'returned', 'no-prompt', 'responded', 'abort')


def clock():
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def mark(folder, event):
    if event not in EVENTS or not (folder / 'armed').is_file() or (folder / 'result.json').exists():
        raise ValueError('Trial is not armed or has finished')
    stamp = clock()
    if event not in ('abort', 'start') and not (folder / 'start').exists():
        raise ValueError('Mark the launch first')
    # Publish only a complete timestamp, never replace an existing event.
    tmp = folder / f'.{event}-{stamp}'
    with tmp.open('x') as out:
        out.write(str(stamp))
    try:
        os.link(tmp, folder / event)
    finally:
        tmp.unlink()


def stamps(folder):
    events = {key: int((folder/key).read_text()) for key in EVENTS if (folder/key).exists()}
    if 'abort' in events:
        raise ValueError('Stopped by observer')
    return events


def owners():
    scopes = fusion['application_scopes']()
    prefix = fusion['bottle'](Path.home())
    result = set()
    for pid in fusion['bottle_pids'](scopes):
        directory = Path('/proc') / pid
        try:
            if fusion['client_program'](directory, prefix) == b'360':
                ticks = int((directory/'stat').read_bytes().rsplit(b') ', 1)[1].split()[19])
                result.add((int(pid), ticks))
        except (FileNotFoundError, ProcessLookupError):
            continue
    return result


def view(connection, pids):
    from Xlib import X, error
    windows = fusion['design_windows'](connection, {pid for pid, _ in pids})
    try:
        return {window.id for window in windows if window.get_attributes().map_state == X.IsViewable}
    except error.BadWindow:
        # A splash may disappear between XRes identification and this read.
        # Discard the whole sample and recheck ownership on the next poll.
        return set()


def summarize(events, process, visible):
    start, ready = events['start'], events['responded']
    if not start <= process <= visible <= ready:
        raise ValueError('Require a fresh editor and a visible window before response')
    def millis(delta):
        return round(delta / 1e6, 3)
    result = dict(first_process_seen_ms=millis(process-start),
                  first_visible_ms=millis(visible-start),
                  operator_response_ms=millis(ready-start),
                  authentication='unobserved', prompt_to_return_ms=None)
    if 'prompt' in events or 'returned' in events:
        if ('no-prompt' in events or 'returned' not in events or 'prompt' not in events
                or not start <= events['prompt'] <= events['returned'] <= ready):
            raise ValueError('Incomplete, contradictory or reversed sign-in observations')
        result.update(authentication='prompted', prompt_ms=millis(events['prompt']-start),
                      returned_ms=millis(events['returned']-start),
                      prompt_to_return_ms=millis(events['returned']-events['prompt']))
    elif 'no-prompt' in events:
        if not start <= events['no-prompt'] <= ready:
            raise ValueError('Out of order authentication observation')
        result['authentication'] = 'no prompt observed'
    return result


def watch(folder, connection):
    prefix = fusion['bottle'](Path.home())
    server = fusion['wine_session'](prefix)
    if owners() or fusion['fusion_clients'](prefix, server):
        raise ValueError('A Fusion editor or launcher already exists. Leave it untouched.')
    baseline = power()
    folder.mkdir(mode=0o700)
    (folder/'armed').touch(exist_ok=False)
    try:
        return sample(folder, connection, baseline, server)
    finally:
        (folder/'armed').unlink(missing_ok=True)


def transient_children(connection, identity, current):
    """Wine briefly forks with the editor command line before launching a helper."""
    if not identity or not identity < current:
        return False
    (parent, _), = identity
    extra = current - identity
    for pid, born in extra:
        try:
            stat = Path('/proc', str(pid), 'stat').read_bytes().rsplit(b') ', 1)[1].split()
        except (FileNotFoundError, ProcessLookupError):
            # Check XRes below even if the task vanished between the reads.
            continue
        if int(stat[19]) != born or int(stat[1]) != parent:
            return False
    pids = {pid for pid, _ in extra}
    matches = fusion['fusion_windows'](connection, lambda pid: pid if pid in pids else None)
    return not any(matches)


def sample(folder, connection, baseline, server):
    print('Armed for one external launch', flush=True)
    identity = process = visible = previous = None
    samples = gap = transient_samples = 0
    pending_since = None
    power_changes = []
    last_power = baseline
    deadline = clock() + 600_000_000_000
    while clock() < deadline:
        current = owners()
        events = stamps(folder)
        if 'start' not in events:
            if current:
                raise ValueError('Editor appeared before launch marker')
            time.sleep(.05)
            continue
        # A normal AC launch can borrow performance mode and return to
        # balanced before the first input. Retain both edges of that hold.
        state = power()
        if state != last_power:
            elapsed = round((clock() - events['start']) / 1e6, 3)
            power_changes.append(dict(at_ms=elapsed, state=state))
            last_power = state
        # Do not accept a response while a second process is unresolved.
        # Require the original PID and birth time throughout the grace period.
        if identity and identity < current:
            pending_since = pending_since or clock()
            if (clock() - pending_since > 2_000_000_000 or 'responded' in events
                    or not transient_children(connection, identity, current)):
                raise ValueError('Unexpected second editor')
            transient_samples += 1
            time.sleep(.05)
            continue
        pending_since = None
        if identity and not current:
            # Keep incomplete observations separate from successful samples.
            # Losing sight of a process does not tell us its exit code or cause.
            start = events['start']
            failure = dict(outcome='editor-disappeared',
                           last_observation='mapped-window' if visible is not None else 'process',
                           first_process_seen_ms=round((process - start) / 1e6, 3),
                           first_visible_ms=None if visible is None else round((visible - start) / 1e6, 3),
                           first_missing_ms=round((clock() - start) / 1e6, 3))
            with (folder / 'failure.json').open('x') as stream:
                json.dump(failure, stream, indent=2)
                stream.write('\n')
        if len(current) > 1 or (identity and current != identity):
            raise ValueError('Unexpected editor exit, restart or second editor')
        if current and not identity:
            identity = current
            process = clock()
            if next(iter(current))[1] < events['start'] * os.sysconf('SC_CLK_TCK') // 1_000_000_000:
                raise ValueError('Editor process predates the launch')
            print('Observed new editor process', flush=True)
        windows = view(connection, current) if current else set()
        now = clock()
        gap = max(gap, now - (previous or events['start']))
        previous = now
        if windows and visible is None:
            visible = now
            print('Observed a mapped Fusion window. Confirm a response separately.', flush=True)
        samples += 1
        if 'responded' in events:
            if len(windows) != 1:
                raise ValueError('Require exactly one visible editor at response check')
            result = summarize(events, process, visible)
            result.update(transient_samples=transient_samples, power=baseline, power_changes=power_changes,
                          power_unchanged=bool(baseline) and not power_changes, samples=samples,
                          wine_server_before_launch=bool(server), max_poll_gap_ms=round(gap / 1e6, 3))
            return result
        time.sleep(.2)
    raise ValueError('Timed out before operator confirmation')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial', type=Path)
    parser.add_argument('action', choices=('watch', *EVENTS))
    args = parser.parse_args()
    if args.action != 'watch':
        mark(args.trial, args.action)
        return
    with closing(fusion['window_display']()) as connection:
        result = watch(args.trial, connection)
        with (args.trial/'result.json').open('x') as stream:
            json.dump(result, stream, indent=2)
            stream.write('\n')
        print(json.dumps(result))


if __name__ == '__main__':
    main()
