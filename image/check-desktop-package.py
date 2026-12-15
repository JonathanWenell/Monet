#!/usr/bin/env python3
"""Check the installed desktop entry points in a disposable OS image."""
import configparser
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import tempfile
from zipfile import ZipFile


def check_office(share, work):
    def desktop(name):
        entry = configparser.ConfigParser(interpolation=None)
        entry.read(share / 'applications' / name, encoding='utf-8')
        return entry['Desktop Entry']

    office = desktop('monet-office.desktop')
    viewer = shlex.split(office['Exec'])
    if viewer != ['/usr/bin/monet-files', 'office', '%f']:
        raise RuntimeError(f'Unexpected Office fallback command: {viewer}')
    documents = set(office['MimeType'].split(';')) - {''}
    archives = set(desktop('monet-archive.desktop')['MimeType'].split(';'))
    for kind in ('presentationml.presentation', 'spreadsheetml.sheet', 'wordprocessingml.document'):
        if 'application/vnd.openxmlformats-officedocument.' + kind not in documents:
            raise RuntimeError(f'Missing Office file handler for {kind}')
    if documents & archives or 'application/zip' not in archives:
        raise RuntimeError('Office and archive file handlers overlap or ZIP is missing')

    # Run the actual launcher, including its substituted import path. The
    # second slide requires both the new worker argument and Office module.
    deck = work / 'Two slides.pptx'
    with ZipFile(deck, 'w') as package:
        package.writestr('ppt/presentation.xml',
            '<presentation xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sldIdLst><sldId r:id="a"/><sldId r:id="b"/></sldIdLst></presentation>')
        package.writestr('ppt/_rels/presentation.xml.rels',
            '<Relationships><Relationship Id="a" Target="slides/slide1.xml"/>'
            '<Relationship Id="b" Target="slides/slide2.xml"/></Relationships>')
        for number in (1, 2):
            package.writestr(f'ppt/slides/slide{number}.xml',
                f'<sld><spTree><sp><spPr/><txBody><p><r><t>Slide {number}</t></r></p></txBody></sp></spTree></sld>')
    images = set()
    for page in ('0', '1'):
        result = json.loads(subprocess.check_output([viewer[0], '--preview-data', deck, page], timeout=15))
        if result.get('slides') != 2 or result.get('kind') != 'image' or not result.get('image'):
            raise RuntimeError(f'Packaged Files could not preview slide {int(page) + 1}')
        images.add(result['image'])
    if len(images) != 2:
        raise RuntimeError('Packaged Files repeated the first slide')


def check_spotify(share):
    # A missing input here would only surface on first launch after an
    # update. Verify offline, with no user profile or installed Spotify.
    source = share / 'monet/spotify/source'
    builder = runpy.run_path(str(source / 'tools/prepare-spotify-theme.py'))
    if builder['source_revision']() != (source / 'revision').read_text().strip():
        raise RuntimeError('Spotify rebuild inputs do not match the shipped revision')


def main():
    share = Path('/usr/share')
    with tempfile.TemporaryDirectory(prefix='monet-desktop-check-') as directory:
        os.environ.update(HOME=directory, XDG_RUNTIME_DIR=directory, QT_QPA_PLATFORM='offscreen',
                          XDG_CACHE_HOME=directory + '/cache', PYTHONDONTWRITEBYTECODE='1')
        check_office(share, Path(directory))
        check_spotify(share)
        version = subprocess.check_output(['/usr/bin/monet', '--version'], text=True, timeout=10).split()[1]
        notes = json.loads(subprocess.check_output(['/usr/libexec/monet-quick', 'whats-new'], timeout=15))
        if notes.get('version') != version or not notes.get('items'):
            raise RuntimeError(f'Settings has no matching release notes for Monet {version}')
        subprocess.run(['systemctl', '--global', 'is-enabled', '--quiet', 'monet-user-update.timer'],
                       check=True, timeout=10)
        print(f'Monet {version} desktop package passed its offline checks.')


if __name__ == '__main__':
    main()
