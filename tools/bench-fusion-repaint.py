#!/usr/bin/env python3
"""Sample a foreground Fusion test design on X11 without saving images or sending input.

Use only with a disposable design. Dark samples are clues, not proof of a fault.
The observer cannot see effects added by the compositor or the physical display.
"""
import argparse
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import runpy
import time

startup = runpy.run_path(str(Path(__file__).with_name('bench-fusion-startup.py')))
fusion = startup['fusion']
PERIOD = .05
MAX_GAP_MS = 250
DARK = {'canvas_dark', 'both_dark'}


def identify(connection, expected=None):
    """Pin one editor, including its process birth time and XRes-owned window."""
    processes = startup['owners']()
    if len(processes) != 1:
        raise ValueError('Require one running Fusion editor')
    identity, = processes
    windows = fusion['design_windows'](connection, {identity[0]})
    if len(windows) != 1:
        raise ValueError('Require one verified Fusion window')
    window, = windows
    if expected is not None and (identity, window.id) != expected:
        raise ValueError('Editor or window changed during observation')
    return identity, window


def surface(connection, window):
    from Xlib import X, Xatom
    root = connection.screen().root
    if window.get_attributes().map_state != X.IsViewable:
        return 'hidden'
    active = root.get_property(connection.intern_atom('_NET_ACTIVE_WINDOW'), Xatom.WINDOW, 0, 1)
    if not active or list(active.value) != [window.id]:
        return 'background'
    g = window.get_geometry()
    at = root.translate_coords(window, 0, 0)
    screen = root.get_geometry()
    if (g.width < 640 or g.height < 480 or at.x < 0 or at.y < 0
            or at.x + g.width > screen.width or at.y + g.height > screen.height):
        return 'clipped'
    return g.width, g.height, at.x, at.y


class CanvasReference:
    """Keep the first verified lit canvas strips in memory for this observation."""

    def __init__(self):
        self.size = self.pixels = None

    def compare(self, state, size, strips):
        if self.size is None:
            if state != 'lit':
                return None
            self.size, self.pixels = size, strips
            return 'reference'
        if self.size != size:
            return 'other_size'
        return 'same' if strips == self.pixels else 'different'


def bands(window, width, height, strips=None):
    """Read three narrow strips, excluding the title, sidebar and bottom controls."""
    from Xlib import X
    from PIL import Image, ImageChops
    top, end = height // 28, height * 3 // 4
    toolbar, canvas = [], []
    for x in (width // 3, width // 2, width * 2 // 3):
        data = window.get_image(x, top, 4, end - top, X.ZPixmap, 0xffffffff)
        if data.depth not in (24, 32) or len(data.data) != 16 * (end - top):
            raise ValueError('Unsupported window pixel format')
        # All three colour channels must be below 16. Ignore the padding/alpha byte.
        rgb = Image.frombytes('RGB', (4, end - top), data.data, 'raw', 'BGRX')
        if strips is not None:
            strips.append(rgb.crop((0, height // 4 - top, 4, end - top)).tobytes())
        r, g, b = rgb.split()
        peak = ImageChops.lighter(r, ImageChops.lighter(g, b))
        for scores, start, stop in ((toolbar, top, height // 10), (canvas, height // 4, end)):
            histogram = peak.crop((0, start - top, 4, stop - top)).histogram()
            scores.append(sum(histogram[:16]) / sum(histogram))
    if min(canvas) >= .95:
        if min(toolbar) >= .95:
            return 'both_dark'
        if max(toolbar) <= .2:
            return 'canvas_dark'
    if max(canvas) <= .2 and max(toolbar) <= .2:
        return 'lit'
    return 'mixed'


def sample(connection, expected, reference=None):
    from Xlib import error
    _, window = identify(connection, expected)
    try:
        before = surface(connection, window)
        if isinstance(before, str):
            return dict(state=before)
        width, height = before[:2]
        strips = [] if reference is not None else None
        state = bands(window, width, height, strips)
        if surface(connection, window) != before:
            return dict(state='changed')
        identify(connection, expected)
        row = dict(state=state, width=width, height=height)
        if reference is not None:
            comparison = reference.compare(state, (width, height), strips)
            if comparison is not None:
                row['canvas'] = comparison
        return row
    except (error.BadWindow, error.BadMatch):
        return dict(state='changed')


def summarize(rows):
    """A gap or a resize ends the observation, never infer recovery across it."""
    spans = []
    current = last = None
    gap = 0
    for row in rows:
        delta = row['ms'] - last['ms'] if last else 0
        gap = max(gap, delta)
        if current:
            same = (delta <= MAX_GAP_MS and
                    (row.get('width'), row.get('height')) == (last['width'], last['height']))
            if same and row['state'] == current['state']:
                current['last_ms'] = row['ms']
                current['samples'] += 1
                last = row
                continue
            if same and row['state'] == 'lit':
                current['next_lit_ms'] = row['ms']
            current = None
        if row['state'] in DARK:
            current = dict(state=row['state'], start_ms=row['ms'], last_ms=row['ms'],
                           next_lit_ms=None, samples=1)
            spans.append(current)
        last = row
    return dict(counts=dict(Counter(r['state'] for r in rows)), max_gap_ms=round(gap, 3), spans=spans)


def observe(connection, seconds, stream, compare_canvas=False):
    from Xlib import X
    if connection.display.info.image_byte_order != X.LSBFirst:
        raise ValueError('Require a little-endian X11 display')
    identity, window = identify(connection)
    expected = identity, window.id
    reference = CanvasReference() if compare_canvas else None
    rows = []
    start = time.clock_gettime(time.CLOCK_BOOTTIME)
    while True:
        now = time.clock_gettime(time.CLOCK_BOOTTIME)
        if now - start >= seconds:
            break
        row = sample(connection, expected, reference)
        end = time.clock_gettime(time.CLOCK_BOOTTIME)
        row.update(ms=round((end - start) * 1000, 3), read_ms=round((end - now) * 1000, 3))
        rows.append(row)
        print(json.dumps(row), file=stream, flush=True)
        time.sleep(max(0, PERIOD - (end - now)))
    if not any(row['state'] in DARK | {'lit', 'mixed'} for row in rows):
        raise ValueError('No eligible foreground samples')
    result = summarize(rows)
    if reference is not None:
        if reference.size is None:
            raise ValueError('No lit foreground sample for the canvas reference')
        result['canvas_counts'] = dict(Counter(r['canvas'] for r in rows if 'canvas' in r))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial', type=Path)
    parser.add_argument('--seconds', default=30, type=int)
    parser.add_argument('--compare-canvas', action='store_true',
                        help='Compare sampled strips with the first lit view. Begin with a correct, still design.')
    args = parser.parse_args()
    if not 1 <= args.seconds <= 300:
        parser.error('Choose a duration from 1 to 300 seconds')
    os.umask(0o077)
    args.trial.mkdir(mode=0o700)
    with closing(fusion['window_display']()) as connection, (args.trial/'samples.jsonl').open('x') as out:
        result = observe(connection, args.seconds, out, args.compare_canvas)
    with (args.trial/'result.json').open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(result['counts']))


if __name__ == '__main__':
    main()
