#!/usr/bin/env python3
"""Expose the original paintings to KDE and Apps without reparsing SVG."""
import argparse
import base64
from pathlib import Path
import re


# Only the single unmodified PNG wrapper written by make-icons.py is
# interchangeable. Keep the SVG itself for explicit paths and other loaders.
PAINTING = re.compile(
    rb'<svg xmlns="http://www\.w3\.org/2000/svg" xmlns:xlink="http://www\.w3\.org/1999/xlink" viewBox="0 0 128 128">\n'
    rb'  <!-- [^<>\n]+ Painted by tools/make-icons\.py\. -->\n'
    rb'  <image width="128" height="128" xlink:href="data:image/png;base64,([A-Za-z0-9+/=]+)"/>\n</svg>\n'
)


def paintings(sources):
    for source in sources:
        if source.is_symlink():
            continue  # The library resolves aliases against the installed theme.
        match = PAINTING.fullmatch(source.read_bytes())
        if match:
            data = base64.b64decode(match[1], validate=True)
            if not data.startswith(b'\x89PNG\r\n\x1a\n'):
                raise ValueError(f'Invalid embedded PNG in {source}')
            yield source.with_suffix('.png'), data


def window_icons(directory):
    return paintings(directory / (name + '.svg') for name in ('monet-settings', 'monet-store', 'monet-windows'))


def library_icons(directory):
    return paintings(sorted(directory.glob('*.svg')))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--library', type=Path)
    args = parser.parse_args()
    for target, painting in window_icons(args.directory):
        with target.open('xb') as output:
            output.write(painting)
    if args.library:
        args.library.mkdir(parents=True, exist_ok=True)
        for path, painting in library_icons(args.directory):
            with (args.library / path.name).open('xb') as output:
                output.write(painting)
