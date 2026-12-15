"""Exercise the image's offline desktop checks against staged package data."""
from pathlib import Path
import json
import runpy
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROOT / 'image/check-desktop-package.py'))


class DesktopPackage(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.share = self.work / 'usr/share'
        self.entries = self.share / 'applications'
        self.entries.mkdir(parents=True)
        for name in ('monet-archive.desktop', 'monet-office.desktop'):
            source = (ROOT / 'linux/share/applications' / name).read_text()
            (self.entries / name).write_text(source.replace('@BINDIR@', '/usr/bin').replace('@LIBEXECDIR@', '/usr/libexec'))

    def test_preview_must_turn_the_page(self):
        def render(command, **kwargs):
            launcher, option, deck, page = command
            self.assertEqual((launcher, option), ('/usr/bin/monet-files', '--preview-data'))
            with ZipFile(deck) as package:
                self.assertIn(f'ppt/slides/slide{int(page) + 1}.xml', package.namelist())
            return json.dumps(dict(kind='image', slides=2, image='image-' + page))

        with patch('subprocess.check_output', side_effect=render):
            CHECK['check_office'](self.share, self.work)
        with patch('subprocess.check_output', return_value=json.dumps(dict(kind='image', slides=2, image='same'))):
            with self.assertRaisesRegex(RuntimeError, 'repeated'):
                CHECK['check_office'](self.share, self.work)

    def test_presentation_cannot_also_be_an_archive(self):
        entry = self.entries / 'monet-archive.desktop'
        entry.write_text(entry.read_text().replace('MimeType=', 'MimeType=application/vnd.openxmlformats-officedocument.presentationml.presentation;'))
        with patch('subprocess.check_output') as run:
            with self.assertRaisesRegex(RuntimeError, 'overlap'):
                CHECK['check_office'](self.share, self.work)
            run.assert_not_called()

    def test_shipped_spotify_sources_must_match_their_revision(self):
        source = self.share / 'monet/spotify/source'
        builder = runpy.run_path(str(ROOT / 'tools/prepare-spotify-theme.py'))
        builder['bundle_source'](source)
        CHECK['check_spotify'](self.share)
        (source / 'linux/share/monet/spotify/home.js').write_text('stale')
        with self.assertRaisesRegex(RuntimeError, 'revision'):
            CHECK['check_spotify'](self.share)
