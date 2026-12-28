"""Repeated app-icon maintenance avoids theme walks without keeping stale icons."""
from contextlib import contextmanager
import json
import os
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tests.test_look import quick_helper


@unittest.skipUnless(os.name == 'posix', 'Linux icon-theme maintenance')
class IconIndex(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.home, self.system = self.root/'home', self.root/'system'
        self.q = quick_helper()
        self.q.data_dirs = lambda: [self.home, self.system]
        self.q.ICON_FILE_CACHE = self.root/'cache/icons.json'
        self.q.MENU_CACHE = self.root/'cache/menu.json'
        self.apps = self.system/'icons/hicolor/scalable/apps'
        self.apps.mkdir(parents=True)
        self.icon = self.apps/'sample.svg'
        self.icon.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><rect width="64" height="64" fill="#111111"/></svg>')

    def test_summary_follows_exports_and_ignores_actions_and_localized_duplicates(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        exported = self.root/'export'
        exported.write_bytes(b" [Desktop Entry]\r\n Type = Application\r\nName=One\r\nName[sv]=Ett\r\n"
                             b"Name=Two\r\n\tIcon = sample\r\nHidden=false\r\nNoDisplay=false\r\n"
                             b"OnlyShowIn=KDE;\r\nNotShowIn=GNOME;\r\nTryExec=sh\r\n"
                             b"[Desktop Action Extra]\r\nName=Extra\r\nIcon=other\r\nHidden=true\r\n")
        (apps/'one.desktop').symlink_to(exported)
        (apps/'gone.desktop').symlink_to(self.root/'gone')
        full = dict(self.q.menu_entries())['one.desktop']
        self.assertEqual(full.pop('Name[sv]'), 'Ett')
        self.assertEqual(self.q.menu_entries(summary=True), [('one.desktop', full)])
        self.assertEqual([app['name'] for app in self.q.installed_app_matches('one')], ['One'])

    def test_summary_is_reused_by_search_and_frames_but_never_supplies_launch_commands(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        path = apps/'one.desktop'
        path.write_text('[Desktop Entry]\nType=Application\nName=One\nIcon=sample\nExec=private-command\n')
        self.q.DATADIR = str(Path(__file__).resolve().parents[1]/'linux/share')
        self.q.menu_entries(summary=True)
        cache = self.q.MENU_CACHE
        self.assertNotIn('private-command', cache.read_text())
        self.assertEqual(cache.stat().st_mode & 0o777, 0o600)
        with patch.object(self.q, 'desktop_entry', side_effect=AssertionError('reparsed launcher')), \
                patch.object(self.q, 'run'):
            self.assertEqual(self.q.installed_app_matches('one')[0]['name'], 'One')
            self.assertEqual(self.q.frames(), ['sample'])
        self.assertEqual(dict(self.q.menu_entries())['one.desktop']['Exec'], 'private-command')

    def test_product_names_and_shortcut_aliases_survive_a_cache_upgrade(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        path = apps/'drawing.desktop'
        path.write_text('[Desktop Entry]\nType=Application\nName=Áutodesk Fusion\n'
                        'Keywords=Fusion 360;CAD;Image editor;\nExec=private-command\n'
                        '[Desktop Action Other]\nKeywords=Fusion 123;\n')
        self.q.menu_entries(summary=True)
        cache = json.loads(self.q.MENU_CACHE.read_text())
        del cache['fields']
        del cache['entries'][str(path)][1]['Keywords']
        self.q.MENU_CACHE.write_text(json.dumps(cache))
        for query in ('Fusion 360', 'fusion360', 'fusion', 'autodesk fusion'):
            with self.subTest(query=query):
                hits = self.q.installed_app_matches(query)
                self.assertEqual([x['name'] for x in hits], ['Áutodesk Fusion'])
                self.assertTrue(hits[0]['exact'])
        self.assertNotIn('private-command', self.q.MENU_CACHE.read_text())
        for query in ('cad', 'image editor', 'fusion123', 'usion'):
            self.assertFalse(self.q.installed_app_matches(query))
        for query in ('fus', 'fusion3', 'fusion 36'):
            self.assertFalse(self.q.installed_app_matches(query)[0]['exact'])
        path.write_text('[Desktop Entry]\nType=Application\nName=Autodesk Fusion\n')
        self.assertFalse(self.q.installed_app_matches('Fusion 360'))

    def test_exact_name_precedes_later_words_and_hidden_or_missing_apps_stay_hidden(self):
        def candidate(key, name, extra=None):
            return key + '.desktop', dict({'Type': 'Application', 'Name': name}, **(extra or {}))
        entries = [candidate('hidden', 'Fusion', {'Hidden': 'true'}), candidate('hidden', 'Fusion'),
                   candidate('missing', 'Fusion', {'TryExec': '/nonexistent/fixture'}),
                   candidate('other', 'Tool', {'TryExec': 'unrelated'}), candidate('vendor', 'Acme Fusion'),
                   candidate('preview', 'Fusion Preview'), candidate('exact', 'Fusion')]
        with patch.object(self.q, 'menu_entries', return_value=entries), patch.object(
                self.q.shutil, 'which', return_value=None) as check:
            hits = self.q.installed_app_matches('fusion')
            self.assertEqual([row['name'] for row in hits], ['Fusion', 'Acme Fusion', 'Fusion Preview'])
            check.assert_called_once_with('/nonexistent/fixture')

    def test_summary_rechecks_contents_order_additions_removals_and_export_links(self):
        local = self.home/'applications'
        vendor = self.system/'applications'
        local.mkdir(parents=True)
        vendor.mkdir()
        def app(title):
            return f'[Desktop Entry]\nType=Application\nName=App {title}\n'
        def titles():
            return [match['name'] for match in self.q.installed_app_matches('app')]
        path = vendor/'app.desktop'
        path.write_text(app('One'))
        (vendor/'second.desktop').write_text(app('Two'))
        self.assertEqual(titles(), ['App One', 'App Two'])
        original = path.stat()
        path.write_text(app('New'))
        os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
        with patch.object(self.q, 'desktop_entry', wraps=self.q.desktop_entry) as parsed:
            self.assertEqual(titles(), ['App New', 'App Two'])
            self.assertEqual(parsed.call_count, 1)
        link = local/'app.desktop'
        exported = self.root/'export'
        exported.write_text(app('Hidden') + 'Hidden=true\n')
        link.symlink_to(exported)
        self.assertEqual(titles(), ['App Two'])
        replacement = self.root/'next'
        replacement.write_text(app('First'))
        replacement.replace(exported)
        self.assertEqual(titles(), ['App First', 'App Two'])
        other = self.root/'other'
        other.write_text(app('Other'))
        link.unlink()
        link.symlink_to(other)
        self.assertEqual(titles(), ['App Other', 'App Two'])
        link.unlink()
        (vendor/'second.desktop').unlink()
        self.assertEqual(titles(), ['App New'])

    def test_summary_rechecks_tryexec_and_never_reuses_another_boot(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        helper = self.root/'app'
        (apps/'app.desktop').write_text(f'[Desktop Entry]\nType=Application\nName=Sample\nTryExec={helper}\n')
        self.assertFalse(self.q.installed_app_matches('sample'))
        helper.touch(mode=0o700)
        self.assertTrue(self.q.installed_app_matches('sample'))
        helper.unlink()
        self.assertFalse(self.q.installed_app_matches('sample'))
        with patch.object(self.q, 'icon_boot_identity', return_value='another-boot'), \
                patch.object(self.q, 'desktop_entry', wraps=self.q.desktop_entry) as parsed:
            self.q.menu_entries(summary=True)
            parsed.assert_called_once()

    def test_summary_recovers_from_a_bad_cache_or_an_unwritable_cache_directory(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        path = apps/'one.desktop'
        path.write_text('[Desktop Entry]\nType=Application\nName=One\n')
        expected = self.q.menu_entries(summary=True)
        cache = self.q.MENU_CACHE
        broken = json.loads(cache.read_text())
        for value in (['not a name'], '\udcfe', 'nul\x00value'):
            broken['entries'][str(path)][1]['Name'] = value
            cache.write_text(json.dumps(broken))
            self.assertEqual(self.q.menu_entries(summary=True), expected)
        with patch.object(self.q, 'write_private', side_effect=PermissionError()):
            for data in (b'{', b'[]', b'[' * 5000):
                cache.write_bytes(data)
                self.assertEqual(self.q.menu_entries(summary=True), expected)

    def test_changed_during_read_is_not_persisted(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        path = apps/'one.desktop'
        path.write_text('[Desktop Entry]\nType=Application\nName=One\n')
        parse = self.q.desktop_entry
        def updating(text, **kwargs):
            path.write_text(text.replace('One', 'Updated'))
            return parse(text, **kwargs)
        with patch.object(self.q, 'desktop_entry', side_effect=updating):
            self.assertFalse(self.q.menu_entries(summary=True))
        self.assertFalse(self.q.MENU_CACHE.exists())
        self.assertEqual(self.q.installed_app_matches('updated')[0]['name'], 'Updated')

    def test_malformed_launcher_does_not_take_down_matching_apps(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        content = b'[Desktop Entry]\r\nType=Application\r\nName=Sample\r\n'
        for name in ('good.desktop', 'bad-\udcfe.desktop'):
            (apps/name).write_bytes(content)
        (apps/'null.desktop').write_bytes(content + b'TryExec=app\x00bad\n')
        with (apps/'too-large.desktop').open('wb') as stream:
            stream.write(content)
            stream.truncate(self.q.ENTRY_LIMIT + 1)
        for _ in range(2):
            self.assertEqual([row['name'] for row in self.q.installed_app_matches('sam')], ['Sample'])

    def test_frame_update_survives_failed_publish_and_does_not_replace_a_custom_link(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        (apps/'one.desktop').write_text('[Desktop Entry]\nType=Application\nIcon=sample\n')
        self.q.DATADIR = str(Path(__file__).resolve().parents[1]/'linux/share')
        out = self.home/'icons/Monet/apps/scalable'
        frame = out/'sample.svg'
        with patch.object(self.q, 'run') as notify:
            self.q.frames()
            original = frame.read_bytes()
            self.icon.write_text(self.icon.read_text().replace('#111111', '#222222'))
            with patch.object(self.q.os, 'replace', side_effect=OSError('full disk')):
                self.q.frames()
            self.assertEqual(frame.read_bytes(), original)
            self.assertEqual(list(out.iterdir()), [frame])
            self.assertEqual(notify.call_count, 1)
            frame.write_bytes(original[:90] + b'\xff')
            self.q.frames()
            self.assertIn('#222222', frame.read_text())
            self.assertEqual(notify.call_count, 2)
            custom = self.root/'custom.svg'
            frame.rename(custom)
            frame.symlink_to(custom)
            before = custom.read_bytes()
            self.icon.write_text(self.icon.read_text().replace('#222222', '#333333'))
            self.q.frames()
            self.assertTrue(frame.is_symlink())
            self.assertEqual(custom.read_bytes(), before)
            self.assertEqual(notify.call_count, 2)

    def test_invalid_deflate_block_does_not_interrupt_other_icons(self):
        broken = self.apps/'broken.svgz'
        broken.write_bytes(bytes.fromhex('1f8b0800000000000003ff0000000000000000'))
        self.assertEqual(self.q.icon_data(broken), b'')

    def test_icon_changed_while_reading_is_skipped(self):
        fstat = os.fstat
        def while_open(fd):
            before = fstat(fd)
            if before.st_size > 6:
                self.icon.write_bytes(b'<svg/>')
            return before
        with patch.object(self.q.os, 'fstat', side_effect=while_open):
            self.assertEqual(self.q.icon_data(self.icon), b'')

    def test_invalid_viewbox_does_not_replace_a_good_frame(self):
        for box in ('nan 0 64 64', '0 0 inf 12', '0 0 1e-320 1e-320'):
            self.assertIsNone(self.q.framed_svg(f'<svg viewBox="{box}"><rect/></svg>'))

    def test_interrupted_icon_update_keeps_last_frame_until_replaced_or_uninstalled(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        launcher = apps/'one.desktop'
        launcher.write_text('[Desktop Entry]\nType=Application\nIcon=sample\n')
        self.q.DATADIR = str(Path(__file__).resolve().parents[1]/'linux/share')
        frame = self.home/'icons/Monet/apps/scalable/sample.svg'
        source = self.icon.read_text()
        with patch.object(self.q, 'run') as notify:
            self.q.frames()
            original = frame.read_bytes()
            self.icon.unlink()
            self.q.frames()
            self.assertEqual(frame.read_bytes(), original)
            self.icon.write_text('<svg')
            self.q.frames()
            self.assertEqual(frame.read_bytes(), original)
            self.assertEqual(notify.call_count, 1)
            self.icon.write_text(source.replace('#111111', '#222222'))
            self.q.frames()
            self.assertIn('#222222', frame.read_text())
            launcher.unlink()
            self.q.frames()
            self.assertFalse(frame.exists())
            self.assertEqual(notify.call_count, 3)

    def test_reuse_checks_icon_output_textures_and_boot(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        (apps/'app.desktop').write_text('[Desktop Entry]\nType=Application\nIcon=sample\n')
        textures = self.system/'monet/textures'
        textures.mkdir(parents=True)
        for layer in ('canvas', 'relief'):
            (textures/f'frame-{layer}.png').write_bytes(b'test')
        self.q.DATADIR = str(self.system)
        frame = self.home/'icons/Monet/apps/scalable/sample.svg'
        with patch.object(self.q, 'run') as notify:
            self.q.frames()
            original = frame.read_bytes()
            with patch.object(self.q, 'frame_svg', side_effect=AssertionError('Rebuilt unchanged frame')), \
                    patch.object(self.q, 'write_private', side_effect=AssertionError('Redundant write')):
                self.assertEqual(self.q.frames(), ['sample'])
            self.assertEqual(notify.call_count, 1)
            frame.write_bytes(original[:90])
            self.q.frames()
            self.assertEqual(frame.read_bytes(), original)
            (textures/'frame-canvas.png').write_bytes(b'changed')
            self.q.frames()
            self.assertNotEqual(frame.read_bytes(), original)
            with patch.object(self.q, 'icon_boot_identity', return_value='next-boot'), \
                    patch.object(self.q, 'frame_svg', wraps=self.q.frame_svg) as render:
                self.q.frames()
                render.assert_called_once()
            self.assertEqual(notify.call_count, 3)

    def test_custom_icon_added_during_render_is_preserved(self):
        apps = self.home/'applications'
        apps.mkdir(parents=True)
        (apps/'app.desktop').write_text('[Desktop Entry]\nType=Application\nIcon=sample\n')
        self.q.DATADIR = str(Path(__file__).resolve().parents[1]/'linux/share')
        frame = self.home/'icons/Monet/apps/scalable/sample.svg'
        def custom(*args):
            frame.parent.mkdir(parents=True)
            frame.write_bytes(b'custom')
            return 'generated'
        with patch.object(self.q, 'frame_svg', side_effect=custom), patch.object(self.q, 'run') as notify:
            self.q.frames()
        self.assertEqual(frame.read_bytes(), b'custom')
        notify.assert_not_called()

    def test_changing_requests_share_hits_and_misses_without_leaking_other_names(self):
        (self.apps/'other.PNG').write_bytes(b'other')
        self.q.icon_files({'sample', 'unknown'})
        self.assertEqual(set(self.q.icon_files({'other'})), {'other'})
        with patch.object(self.q.os, 'scandir', side_effect=AssertionError('Index evicted')), \
                patch.object(self.q, 'write_private', side_effect=AssertionError('Redundant write')):
            self.assertEqual(set(self.q.icon_files({'sample'})), {'sample'})
            self.assertEqual(self.q.icon_files({'unknown'}), {})
            self.assertEqual(set(self.q.icon_files({'sample', 'unknown', 'other'})), {'sample', 'other'})

    def test_theme_scan_preserves_file_links_without_traversing_directory_links(self):
        (self.apps/'linked.svg').symlink_to(self.icon)
        outside = self.root/'outside'
        outside.mkdir()
        (outside/'hidden.svg').write_text('<svg/>')
        (self.apps/'linked-folder').symlink_to(outside, target_is_directory=True)
        (self.apps/'loop').symlink_to(self.apps, target_is_directory=True)
        (self.apps/'wrong.svg').symlink_to(outside, target_is_directory=True)
        (self.apps/'cycle.svg').symlink_to(self.apps/'cycle.svg')
        self.assertEqual(set(self.q.icon_files({'linked', 'hidden', 'wrong', 'cycle'})), {'linked'})

    def test_unchanged_inputs_reuse_paths_without_enumerating_any_directory(self):
        cold = self.q.icon_files({'sample'})
        self.assertEqual(self.q.own_icon(cold['sample']), self.icon)
        with patch.object(self.q.os, 'scandir', side_effect=AssertionError('Repeated theme walk')):
            self.assertEqual(self.q.icon_files({'sample'}), cold)
        self.assertEqual(self.q.ICON_FILE_CACHE.stat().st_mode & 0o777, 0o600)

    def test_no_unpainted_names_need_no_theme_walk_or_cache(self):
        with patch.object(self.q.os, 'scandir', side_effect=AssertionError('Empty theme walk')):
            self.assertEqual(self.q.icon_files(set()), {})
        self.assertFalse(self.q.ICON_FILE_CACHE.exists())

    def test_new_boot_rebuilds_even_when_image_directory_metadata_is_unchanged(self):
        self.q.icon_files({'sample'})
        scan = self.q.os.scandir
        with patch.object(self.q, 'icon_boot_identity', return_value='next-boot'):
            with patch.object(self.q.os, 'scandir', wraps=scan) as scanned:
                self.assertIn('sample', self.q.icon_files({'sample'}))
                self.assertTrue(scanned.called)
            with patch.object(self.q.os, 'scandir', side_effect=AssertionError('Repeated theme walk')):
                self.assertIn('sample', self.q.icon_files({'sample'}))

    def test_unavailable_boot_identity_still_finds_icons_without_persisting_an_index(self):
        with patch.object(self.q, 'icon_boot_identity', return_value=''):
            self.assertIn('sample', self.q.icon_files({'sample'}))
        self.assertFalse(self.q.ICON_FILE_CACHE.exists())

    def test_new_better_theme_and_resolution_are_detected(self):
        self.q.icon_files({'sample'})
        png = self.system/'icons/hicolor/256x256/apps/sample.png'
        png.parent.mkdir(parents=True)
        png.write_bytes(b'fixture')
        self.assertEqual(self.q.own_icon(self.q.icon_files({'sample'})['sample']), png)
        preferred = self.home/'icons/breeze/scalable/apps/sample.svg'
        preferred.parent.mkdir(parents=True)
        preferred.write_text('<svg/>')
        self.assertEqual(self.q.own_icon(self.q.icon_files({'sample'})['sample']), preferred)

    def test_added_and_removed_files_are_detected_even_with_restored_directory_mtime(self):
        self.q.icon_files({'sample', 'new'})
        before = self.apps.stat()
        added = self.apps/'new.svg'
        added.write_text('<svg/>')
        os.utime(self.apps, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertIn('new', self.q.icon_files({'sample', 'new'}))
        self.icon.unlink()
        self.assertNotIn('sample', self.q.icon_files({'sample', 'new'}))

    def test_reused_paths_still_read_updated_icon_pixels(self):
        found = self.q.icon_files({'sample'})
        before = self.q.frame_svg('sample', self.q.own_icon(found['sample']), ['YQ==', 'Yg=='])
        self.icon.write_text(self.icon.read_text().replace('#111111', '#222222'))
        with patch.object(self.q.os, 'scandir', side_effect=AssertionError('Unnecessary theme walk')):
            found = self.q.icon_files({'sample'})
        after = self.q.frame_svg('sample', self.q.own_icon(found['sample']), ['YQ==', 'Yg=='])
        self.assertNotEqual(before, after)
        self.assertIn('#222222', after)

    def test_search_roots_invalidate_the_index(self):
        self.q.icon_files({'sample'})
        self.assertIn('sample', self.q.icon_files({'sample', 'extra'}))
        self.q.data_dirs = lambda: [self.home]
        self.assertEqual(self.q.icon_files({'sample'}), {})

    def test_corrupt_or_unwritable_cache_does_not_prevent_icons(self):
        self.q.ICON_FILE_CACHE.parent.mkdir()
        self.q.ICON_FILE_CACHE.write_bytes(b'partial JSON')
        with patch.object(self.q, 'write_private', side_effect=PermissionError('Read-only cache')):
            self.assertIn('sample', self.q.icon_files({'sample'}))
        self.assertIn('sample', self.q.icon_files({'sample'}))
        saved = json.loads(self.q.ICON_FILE_CACHE.read_text())
        saved['found']['sample'][0][2] = str(self.root/'outside.svg')
        self.q.ICON_FILE_CACHE.write_text(json.dumps(saved))
        self.assertEqual(self.q.own_icon(self.q.icon_files({'sample'})['sample']), self.icon)

    def test_a_concurrent_install_cannot_publish_an_incomplete_index(self):
        scan = self.q.os.scandir
        added = self.apps/'new.svg'
        @contextmanager
        def installing(folder):
            with scan(folder) as entries:
                yield entries
            if Path(folder) == self.apps and not added.exists():
                added.write_text('<svg/>')
        with patch.object(self.q.os, 'scandir', installing):
            self.q.icon_files({'sample', 'new'})
        self.assertFalse(self.q.ICON_FILE_CACHE.exists())
        self.assertIn('new', self.q.icon_files({'sample', 'new'}))

    @unittest.skipUnless(hasattr(os, 'mkfifo'), 'POSIX named pipes')
    def test_non_regular_cache_cannot_block_icon_maintenance(self):
        self.q.ICON_FILE_CACHE.parent.mkdir()
        os.mkfifo(self.q.ICON_FILE_CACHE)
        os.mkfifo(self.q.MENU_CACHE)
        (self.home/'applications').mkdir(parents=True)
        os.mkfifo(self.home/'applications/pipe.desktop')
        os.mkfifo(self.apps/'pipe.svg')
        source = Path(__file__).resolve().parents[1]/'linux/libexec/monet-quick'
        script = '''import importlib.machinery,importlib.util,sys
from pathlib import Path
loader=importlib.machinery.SourceFileLoader('icon_fifo',sys.argv[1])
q=importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name,loader));loader.exec_module(q)
q.data_dirs=lambda:[Path(sys.argv[2]),Path(sys.argv[3])]
q.ICON_FILE_CACHE=Path(sys.argv[4])
q.MENU_CACHE=q.ICON_FILE_CACHE.with_name('menu.json')
assert not q.menu_entries(summary=True)
apps=Path(sys.argv[2])/'applications'
(apps/'sample.desktop').write_text('[Desktop Entry]\\nType=Application\\nName=Sample\\nExec=sample\\n')
assert not q.launcher_games()
assert [item['name'] for item in q.app_library([apps], {})]==['Sample']
assert q.app_names(['missing','sample'],dirs=[apps],games=[],flatpak_icons=())=={'sample':{'name':'Sample','icon':''}}
q.CONFIG=apps.parent
q.os.mkfifo(q.CONFIG/'user-dirs.dirs')
assert q.downloaded_app_locations(scope='recent')[0]==q.HOME/'Downloads'
(q.CONFIG/'autostart').symlink_to(apps)
assert not q.starts_anyway('pipe.desktop')
assert q.starts_anyway('sample.desktop')
(apps/'pipe.desktop').rename(apps/'app730.desktop')
assert q.game_names(apps, {}, set())=={'written':[], 'removed':[]}
assert q.game_names(apps, {'app730.desktop':'unused'}, set())=={'written':[], 'removed':[]}
assert (apps/'app730.desktop').is_fifo()
menu=apps.parent/q.SHARED_START_MENU
menu.mkdir(parents=True)
q.os.mkfifo(menu/'sample.lnk')
saved=apps/'monet-program-sample.desktop'
saved.write_text('saved')
assert not q.program_menu(apps.parent,apps)
assert saved.read_text()=='saved'
saved.unlink()
q.os.mkfifo(saved)
assert not q.sync_windows_launchers(apps,q.PROGRAM_ENTRY,{'monet-program-sample.desktop':'unused'})
assert (apps/'monet-program-sample.desktop').is_fifo()
assert not q.icon_data(Path(sys.argv[3])/'icons/hicolor/scalable/apps/pipe.svg')
assert 'sample' in q.icon_files({'sample'})
'''
        subprocess.run([sys.executable, '-c', script, str(source), str(self.home), str(self.system),
                        str(self.q.ICON_FILE_CACHE)], check=True, timeout=5)
        self.assertTrue(self.q.ICON_FILE_CACHE.is_file())
