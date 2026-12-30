"""Exercise the installed preview, KIO cache, information panel and multi-plate Space preview."""
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageGrab, ImageOps

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.test import private_session, stop
from tests.native_archive_session import desktop
from tests.test_print_preview import project, print_preview


def gear(teeth, thickness):
    count = teeth * 4

    def point(index, outside, top):
        radius = (8 if index % 4 < 2 else 6.7) if outside else 3.2
        angle = index * math.tau / count
        return radius * math.cos(angle), radius * math.sin(angle), thickness if top else 0

    for i in range(count):
        for a, b in ((0, 1), (1, 3), (3, 2), (2, 0)):
            p, q, r, s = [point(j, k & 1, k & 2) for j, k in ((i, a), (i, b), (i+1, b), (i+1, a))]
            yield p, q, r
            yield p, r, s


def print_art(colour, teeth):
    image = print_preview.draw(gear(teeth, 4), 480)
    painted = ImageOps.colorize(image.getchannel('B'), '#241438', colour)
    painted.putalpha(image.getchannel('A'))
    out = io.BytesIO()
    painted.save(out, 'PNG')
    return out.getvalue()


def mesh_build():
    faces = list(gear(6, 2))
    vertices = {v: i for i, v in enumerate(dict.fromkeys(v for face in faces for v in face))}
    points = ''.join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in vertices)
    triangles = ''.join(f'<triangle v1="{vertices[a]}" v2="{vertices[b]}" v3="{vertices[c]}"/>'
                        for a, b, c in faces)
    return ('<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
            f'<resources><object id="1"><mesh><vertices>{points}</vertices><triangles>{triangles}</triangles>'
            '</mesh></object></resources><build><item objectid="1"/></build></model>')


def samples(folder):
    folder.mkdir()
    amber, pink = print_art('#ffad22', 13), print_art('#ef408f', 8)
    project(folder/'Brass gears.3mf', {'Metadata/plate_1.png': amber, 'Metadata/plate_2.png': pink})
    items = list(gear(7, 5))
    with (folder/'Drive wheel.stl').open('wb') as stream:
        stream.write(bytes(80) + struct.pack('<I', len(items)))
        for a, b, c in items:
            stream.write(struct.pack('<12x9f2x', *a, *b, *c))
    encoded = base64.b64encode(pink)
    (folder/'Filament test.gcode').write_bytes(f'; thumbnail begin 480x480 {len(encoded)}\n; '.encode() +
                                               encoded + b'\n; thumbnail end\n')
    # Exercise exporters that use ZIP64 even for small builds without artwork.
    with patch('zipfile.ZIP64_LIMIT', 64):
        project(folder/'Mount.3mf', {'3D/3dmodel.model': mesh_build()})
    (folder/'Reference.png').write_bytes(print_art('#28e1a8', 10))


def wait(check, timeout=16):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(.08)
    raise AssertionError('Timed out waiting for ' + check.__name__)


def run(output):
    import dbus
    output.mkdir(exist_ok=False)
    descriptor = Path.home()/'.local/share/thumbnailers/monet-print.thumbnailer'
    with private_session() as env, patch.dict(os.environ, env, clear=True), desktop('1280x900x24'):
        home, config, data, cache = [Path(os.environ[k]) for k in ('HOME', 'XDG_CONFIG_HOME',
                                                                   'XDG_DATA_HOME', 'XDG_CACHE_HOME')]
        os.environ.update(QT_QPA_PLATFORMTHEME='kde', QT_STYLE_OVERRIDE='Breeze', LANG='C.UTF-8',
                          XDG_CURRENT_DESKTOP='KDE', LC_ALL='C.UTF-8', LANGUAGE='en_US:en')
        (data/'thumbnailers').mkdir()
        bus = dbus.SessionBus()
        shutil.copyfile(descriptor, data/'thumbnailers'/descriptor.name)
        (config/'dolphinrc').write_text('[General]\nGlobalViewProps=true\n[Monet]\nExplorerLayout=true\n')
        scheme = 'BreezeDark' if '--dark' in sys.argv else 'BreezeLight'
        shutil.copyfile('/usr/share/color-schemes/'+scheme+'.colors', config/'kdeglobals')
        folder = home/'Prints'
        samples(folder)
        sources = {p.name: p.read_bytes() for p in folder.iterdir()}
        expected = {hashlib.md5(p.as_uri().encode()).hexdigest()+'.png': p.name for p in folder.iterdir()}

        def command(*args):
            return subprocess.run(['xdotool', *args], text=True, capture_output=True, timeout=4).stdout.splitlines()

        def cached():
            return {p: p.stat().st_mtime_ns for p in cache.rglob('*.png') if p.name in expected}

        def panes():
            state = json.loads(bus.call_blocking(f'org.kde.dolphin-{app.pid}', '/dolphin/Dolphin_1',
                'org.kde.dolphin.MainWindow', 'monetFilesState', '', (), timeout=2))
            return state['tabs'][0]['folders'] if state else []

        def capture(name, colour, minimum, region=None):
            def visible():
                image = ImageGrab.grab(xdisplay=os.environ['DISPLAY']).crop((0, 0, 1160, 780))
                crop = image.crop(region) if region else image
                r, g, b = np.asarray(crop, dtype=np.int16).transpose(2, 0, 1)[:3]
                mask = {'amber': (r > 160) & (g > 95) & (g < 185) & (r > g+50) & (b < 54) & (g > b+68),
                        'pink': (r > 145) & (b > g+27) & (r > b+25),
                        'blue': (b > g+23) & (g > r+46)}[colour]
                if mask.sum() >= minimum:
                    image.save(output/(name+'.png'))
                    return True
            wait(visible)

        with (output/'files.log').open('w') as log:
            app = subprocess.Popen(['dolphin', '--new-window', str(folder)], start_new_session=True,
                                   stdout=log, stderr=log)
            try:
                win = wait(lambda: command('search', '--onlyvisible', '--pid', str(app.pid)))[0]
                command('windowmove', win, '0', '0')
                command('windowsize', win, '1160', '780')
                command('windowfocus', '--sync', win)
                wait(lambda: {expected[p.name] for p in cached()} == set(sources))
                capture('details', 'amber', 250, (215, 173, 287, 246))
                command('key', 'Down', 'Home')
                command('key', 'alt+p')
                capture('panel', 'amber', 3000, (975, 137, 1160, 440))
                command('key', 'Down')
                capture('second', 'blue', 3000, (975, 137, 1160, 440))
                command('key', 'alt+p', 'ctrl+1')
                capture('icons', 'pink', 400, (440, 145, 630, 248))
                command('key', 'Home', 'space')
                capture('plate-1', 'amber', 45000)
                preview, = command('search', '--onlyvisible', '--name', 'Brass gears')
                command('windowfocus', '--sync', preview)
                command('key', 'Right')
                capture('plate-2', 'pink', 45000)
                command('key', 'Left')
                capture('plate-1-return', 'amber', 45000)
                command('key', 'Escape')
                wait(lambda: not command('search', '--onlyvisible', '--name', 'Brass gears'))
                command('windowfocus', '--sync', win)
                command('key', 'ctrl+3')
                capture('details-return', 'amber', 250, (215, 173, 287, 246))
                command('key', 'ctrl+shift+d')
                wait(lambda: panes() == [str(folder), str(folder)])
                # Let the split animation and both asynchronous batches finish.
                time.sleep(.6)
                capture('split', 'amber', 250, (675, 145, 1160, 246))
                capture('split-loaded', 'pink', 350, (675, 285, 1160, 362))
                command('key', 'F3')
                wait(lambda: panes() == [str(folder)])
                command('key', 'ctrl+q')
                assert app.wait(timeout=10) == 0
                before = cached()
                app = subprocess.Popen(['dolphin', '--new-window', str(folder)], start_new_session=True,
                                       stdout=log, stderr=log)
                win = wait(lambda: command('search', '--onlyvisible', '--pid', str(app.pid)))[0]
                command('windowmove', win, '0', '0')
                command('windowsize', win, '1160', '780')
                command('windowfocus', '--sync', win)
                capture('reopened', 'amber', 250, (215, 173, 287, 246))
                command('key', 'ctrl+q')
                assert app.wait(timeout=10) == 0
                after = cached()
                assert all(after.get(p) == stamp for p, stamp in before.items())
                assert sources == {p.name: p.read_bytes() for p in folder.iterdir()}
                result = dict(cached=sorted(sources), unchanged_on_reopen=True, panel_follows_selection=True,
                              pages=2, theme=scheme, files_unchanged=True, split_shortcuts=True)
                (output/'result.json').write_text(json.dumps(result, indent=2)+'\n')
                print(json.dumps(result))
            finally:
                stop(app)


if __name__ == '__main__':
    run(Path(sys.argv[1]).resolve())
