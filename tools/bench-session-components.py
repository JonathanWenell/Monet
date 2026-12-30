#!/usr/bin/env python3
"""Measure isolated components without signing in or opening another Wine session.

The greeter runs with mock authentication. The Fusion measurement covers the
palette worker starting and clipping a synthetic X11 panel, never the editor.
"""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import runpy
import statistics
import subprocess
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import bench_activity as activity
from tools.test import private_session, stop
from tests.native_archive_session import desktop


def elapsed(start):
    return round((time.monotonic() - start) * 1000, 3)


def greeter(binary, connection, cache, boot, capture=None):
    from PIL import Image
    from Xlib import X, XK, error
    from Xlib.ext import xtest
    root = connection.screen().root
    pid_atom = connection.intern_atom('_NET_WM_PID')
    key = connection.keysym_to_keycode(XK.string_to_keysym('a'))
    env = dict(os.environ, XDG_CACHE_HOME=str(cache))
    start = time.monotonic()
    process = subprocess.Popen([binary, '--test'], env=env, start_new_session=True)
    visible = None
    try:
        while time.monotonic() - start < 10:
            if process.poll() is not None:
                raise RuntimeError('Test greeter exited early')
            if visible is None:
                window = None
                for item in root.query_tree().children:
                    try:
                        if item.get_attributes().map_state != X.IsViewable:
                            continue
                        owner = item.get_full_property(pid_atom, X.AnyPropertyType)
                        size = item.get_geometry()
                        if owner and list(owner.value) == [process.pid] and (size.width, size.height) == (1280, 800):
                            window = item
                            break
                    except error.BadWindow:
                        continue  # Short-lived toolkit windows may vanish during discovery.
                if window:
                    pixels = root.get_image(0, 0, 1280, 800, X.ZPixmap, 0xffffffff)
                    image = Image.frombytes('RGB', (1280, 800), pixels.data, 'raw', 'BGRX')
                    if boot['focused_controls'](image) and boot['login_clock'](image) and not boot['password_bullet'](image):
                        visible = elapsed(start)
                        window.set_input_focus(X.RevertToParent, X.CurrentTime)
                        xtest.fake_input(connection, X.KeyPress, key)
                        xtest.fake_input(connection, X.KeyRelease, key)
                        connection.flush()
            else:
                pixels = root.get_image(800, 430, 300, 58, X.ZPixmap, 0xffffffff)
                image.paste(Image.frombytes('RGB', (300, 58), pixels.data, 'raw', 'BGRX'), (800, 430))
                if boot['password_bullet'](image):
                    accepted = elapsed(start)
                    if capture:
                        image.crop((800, 430, 1100, 488)).save(capture)
                    return dict(visible_ms=visible, key_accepted_ms=accepted)
            time.sleep(.005)
        raise TimeoutError('No verified greeter controls or masked key echo')
    finally:
        stop(process)


def panel(module):
    from tests import test_fusion_panels
    from Xlib.ext import shape
    from Xlib import X
    case = test_fusion_panels.EditorPalettes()
    try:
        case.setUp()
        tool = case.panel()
        marker = case.d.intern_atom('_MONET_FUSION_PANEL_SHAPE')
        with patch.object(test_fusion_panels, 'STORE', module.parent):
            start = time.monotonic()
            case.start()
            case.layout(None)
            while not tool.shape_query_extents().bounding_shaped:
                if case.worker.poll() is not None or time.monotonic() - start > 5:
                    raise RuntimeError('No response from palette worker')
                time.sleep(.002)
            if tool.shape_get_rectangles(shape.SK.Bounding).rectangles:
                raise RuntimeError('Unexpected palette region')
            ready = elapsed(start)
            case.worker.stdin.close()
            if case.worker.wait(5):
                raise RuntimeError('Palette worker failed')
            return dict(first_clip_ms=ready, restored=not tool.shape_query_extents().bounding_shaped
                        and tool.get_full_property(marker, X.AnyPropertyType) is None)
    finally:
        case.doCleanups()


def compare(variants, count, sample):
    rows = []
    for index in range(count):
        for position, name in enumerate(activity.run_order(variants, index)):
            before = activity.power_state()
            row = sample(name, index)
            rows.append(dict(row, variant=name, pair=index, position=position,
                             power_before=before, power_after=activity.power_state()))
    summary = {}
    for name in variants:
        group = [r for r in rows if r['variant'] == name]
        stats = {k: dict(median_ms=round(statistics.median(r[k] for r in group), 3),
                         max_ms=max(r[k] for r in group)) for k in group[0] if k.endswith('_ms')}
        if 'restored' in group[0]:
            stats['restore_failures'] = sum(not r['restored'] for r in group)
        summary[name] = stats
    return dict(samples=rows, summary=summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('component', choices=('greeter', 'panel'))
    parser.add_argument('--baseline', required=True, type=Path)
    parser.add_argument('--candidate', required=True, type=Path)
    parser.add_argument('--samples', type=int, default=6)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.samples <= 50:
        parser.error('Choose 1 to 50 samples')
    paths = dict(baseline=args.baseline.resolve(), candidate=args.candidate.resolve())
    if args.component == 'panel' and any(p.name != 'fusion_panels.py' for p in paths.values()):
        parser.error('Supply two fusion_panels.py files')
    def hashes():
        return {key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in paths.items()}
    report = dict(component=args.component, scope=__doc__, sha256=hashes())
    args.output.mkdir(parents=True, exist_ok=False)
    with private_session() as env, patch.dict(os.environ, env, clear=True):
        if args.component == 'panel':
            report['process'] = compare(paths, args.samples, lambda name, i: panel(paths[name]))
        else:
            from Xlib import display
            boot = runpy.run_path(str(ROOT / 'tools/bench-boot.py'))
            with desktop('1280x800x24'), closing(display.Display()) as connection:
                def run(name, index):
                    cache = Path(env['XDG_CACHE_HOME']) / name / (str(index) if mode == 'fresh' else 'warm')
                    cache.mkdir(parents=True, exist_ok=True)
                    capture = args.output / f'{mode}-{name}.png' if index == 0 else None
                    return greeter(paths[name], connection, cache, boot, capture)
                for mode in ('fresh', 'warm'):
                    if mode == 'warm':
                        report['priming'] = {name: run(name, -1) for name in paths}
                    report[mode] = compare(paths, args.samples, run)
    if hashes() != report['sha256']:
        raise RuntimeError('Benchmark inputs changed during measurement')
    (args.output / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    for section in ('fresh', 'warm', 'process'):
        if section in report:
            print(section, report[section]['summary'])


if __name__ == '__main__':
    main()
