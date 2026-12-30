"""A fresh download is found without index entries, executable bits or first launch."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from tests.test_look import quick_helper


class MenuLocations(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.q = quick_helper()
        self.home = self.q.HOME = self.q.CONFIG = Path(temp.name).resolve()
        self.downloads = self.home / 'Downloads'
        self.desktop = self.home / 'Desktop'
        self.docs = self.home / 'Documents'
        for folder in (self.downloads, self.desktop, self.docs):
            folder.mkdir()

    def search(self, query, quick=False):
        args = ['menu-search', *(['quick'] if quick else []), query.encode().hex()]
        installed = [('fusion.desktop', dict(Type='Application', Name='Autodesk Fusion', Keywords='Fusion 360;'))]
        with patch.object(self.q, 'menu_entries', return_value=installed), \
                patch.object(self.q, 'everyday_search', return_value=[]), patch.object(self.q, 'emit') as emit:
            self.q.main(args)
            return emit.call_args.args[0]

    def test_exact_product_is_immediate_then_only_checks_download_locations(self):
        (self.docs / 'Fusion Setup.exe').touch()
        (self.downloads / 'Fusion 360.msi').touch()
        (self.desktop / 'Hidden').mkdir()
        (self.desktop / 'Hidden' / 'Fusion.exe').touch()
        for query in ('Fusion', 'Fusion 360', 'Fusion360'):
            with patch.object(self.q, 'downloaded_apps', side_effect=AssertionError('accessed downloads')):
                first = self.search(query, quick=True)
            self.assertTrue(first['more'])
            self.assertEqual([x['name'] for x in first['results']], ['Autodesk Fusion'])
            with patch.object(os, 'scandir', wraps=os.scandir) as scan, \
                    patch.object(self.q, 'download_folder_rules', return_value={self.desktop / 'Hidden': False}):
                second = self.search(query)
            self.assertEqual([x['name'] for x in second['results']], ['Autodesk Fusion', 'Fusion 360.msi'])
            self.assertEqual({Path(c.args[0]) for c in scan.call_args_list}, {self.downloads, self.desktop})
        for query in ('fusion setup', 'fusion setup.exe', 'fus'):
            self.assertIn('Fusion Setup.exe', [x['name'] for x in self.search(query)['results']])

    def test_recent_skips_broken_link_and_does_not_expand_a_home_alias(self):
        (self.desktop / 'Valid.exe').touch()
        (self.home / 'Elsewhere.exe').touch()
        self.downloads.rmdir()
        for target in (self.downloads, self.home):
            self.downloads.symlink_to(target)
            with patch.object(self.q, 'emit') as emit:
                self.q.main(['recent-downloads'])
            self.assertEqual([x['name'] for x in emit.call_args.args[0]['results']], ['Valid.exe'])
            self.downloads.unlink()

    def test_linked_folder_preferences_and_recovery_from_a_bad_read(self):
        destination = self.home / 'Hämtat'
        destination.mkdir()
        config = self.home / 'folders'
        (self.home / 'user-dirs.dirs').symlink_to(config)
        for raw in (b'\xff', b'XDG_DOWNLOAD_DIR="/bad\0path"', b'x' * 65537):
            config.write_bytes(raw)
            self.assertEqual(self.q.downloaded_app_roots(scope='recent'), [self.downloads, self.desktop])
        config.write_text('XDG_DOWNLOAD_DIR="$HOME/Hämtat"\n')
        self.assertEqual(self.q.downloaded_app_roots(scope='recent'), [destination, self.desktop, self.downloads])

    def test_recent_limits_directory_only_trees_even_without_a_continuation(self):
        for n in range(10):
            (self.desktop / str(n)).mkdir()
        with patch.object(os, 'scandir', wraps=os.scandir) as scan:
            self.q.downloaded_apps('', roots=[self.desktop], budget=3, recent=True)
        scan.assert_called_once_with(str(self.desktop))


class DownloadedApps(unittest.TestCase):
    def setUp(self):
        self.q = quick_helper()
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.q.CONFIG = self.root
        self.roots = [self.root / 'Desktop', self.root / 'My downloads']
        for folder in self.roots: folder.mkdir()
        mock = patch.object(self.q, 'downloaded_app_roots', return_value=self.roots)
        mock.start(); self.addCleanup(mock.stop)
        locations = patch.object(self.q, 'downloaded_app_locations', return_value=self.roots)
        locations.start(); self.addCleanup(locations.stop)

    def file(self, name, folder=1):
        path = self.roots[folder] / name; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'MZfixture'); path.chmod(0o600)
        return path

    @unittest.skipUnless(shutil.which("kreadconfig6"), "requires KDE's configuration reader")
    def test_fedora_indexing_default_is_not_an_explicit_download_exclusion(self):
        app = self.file("Demo.exe")
        defaults = self.root / "system"
        defaults.mkdir()
        (defaults / "baloofilerc").write_text("[General]\nexclude folders[$e]=$HOME\n")
        account = self.root / "baloofilerc"
        with patch.dict(os.environ, HOME=str(self.root), XDG_CONFIG_HOME=str(self.root),
                        XDG_CONFIG_DIRS=str(defaults)):
            self.assertEqual(self.q.kread("baloofilerc", "General", "exclude folders"), str(self.root))
            self.assertEqual(self.q.downloaded_apps('demo')[0]['name'], app.name)
            account.write_text("[General]\ndbVersion=2\n")
            self.assertEqual(self.q.downloaded_apps('demo')[0]['name'], app.name)
            account.write_text("[General]\nexclude folders[$e]=$HOME/My downloads/\n")
            self.assertEqual(self.q.downloaded_apps('demo'), [])

    def test_explicit_exclusions_apply_to_all_passes_and_stale_results(self):
        private = self.file("Test, Builds/CS2 private.exe")
        allowed = self.file("Test, Builds More/CS2.exe")
        opted_in = self.file("Test, Builds/Résumé/CS2 demo.exe")
        self.file("Test, Builds/Résumé/old/CS2 old.exe")
        self.file("CS2 desktop.exe", 0)
        token = self.q.downloaded_apps('cs2 private')[0]['id'][9:]
        (self.root / 'baloofilerc').touch()
        def encode(*paths):
            return ','.join(str(p).replace('\\', '\\\\').replace(',', '\\,') + '/' for p in paths)
        settings = {'exclude folders': encode(private.parent, self.roots[0], opted_in.parent / 'old'),
                    'folders': encode(opted_in.parent)}
        with patch.object(self.q, 'kread', side_effect=lambda file, group, key, strict: settings[key]), \
                patch.object(os, 'scandir', wraps=os.scandir) as scan:
            for options in ({}, {'budget': 600}, {'recent': True, 'budget': 2000}):
                rows = self.q.downloaded_apps('cs2', **options)
                self.assertCountEqual([row['name'] for row in rows], [allowed.name, opted_in.name])
            scanned = {Path(call.args[0]) for call in scan.call_args_list}
            self.assertEqual(scanned, {self.roots[1], allowed.parent, opted_in.parent})
            with patch.object(self.q.subprocess, 'Popen') as launch:
                self.assertFalse(self.q.open_downloaded_app(token))
                launch.assert_not_called()

    def test_opt_in_keeps_download_bundles_without_extending_search_scope(self):
        app = self.file('Private/Example App/bin/Setup.exe')
        private = self.roots[1] / 'Private'
        hidden = self.file('Private/.hidden/Example hidden.exe')
        outside = self.root / 'other'
        outside.mkdir()
        (outside / 'Example external.exe').touch()
        (private / 'link').symlink_to(outside, target_is_directory=True)
        rules = {private: False, app.parent.parent: True, hidden.parent: True,
                 self.root: False, outside: True, private / 'link': True}
        with patch.object(self.q, 'download_folder_rules', return_value=rules):
            rows = self.q.downloaded_apps('example')
            self.assertEqual([row['name'] for row in rows], ['Example App · Setup.exe'])

    def test_unreadable_or_invalid_exclusions_do_not_expose_downloads(self):
        self.file("Example.exe")
        (self.root / 'baloofilerc').touch()
        for value in (None, 'relative/', '/incomplete\\'):
            with self.subTest(value=value), patch.object(self.q, 'kread', return_value=value):
                self.assertEqual(self.q.downloaded_apps('example'), [])

    def test_unopened_exe_msi_and_appimage_are_found_and_never_executed(self):
        exe = self.file('ChatGPT Setup.EXE')
        self.file('nested/App.MSI'); self.file('stack/Applications/Portable.AppImage', 0)
        with patch.object(self.q.subprocess, 'Popen') as launch:
            rows = self.q.downloaded_apps('chatgpt')
            self.assertEqual(rows[0]['name'], exe.name)
            self.assertIn('Windows installer', rows[0]['detail'])
            self.assertIn('My downloads', rows[0]['detail'])
            self.assertEqual(bytes.fromhex(rows[0]['id'][9:]).decode(), str(exe))
            self.assertTrue(self.q.downloaded_apps('app msi'))
            self.assertTrue(self.q.downloaded_apps('portable'))
            launch.assert_not_called()

    def test_hidden_partial_links_and_folders_are_not_apps(self):
        self.file('ChatGPT.exe.part'); self.file('.ChatGPT.exe')
        self.file('.hidden/ChatGPT.exe')
        outside = self.root / 'ChatGPT.exe'; outside.write_bytes(b'MZfixture')
        (self.roots[0] / 'ChatGPT.exe').symlink_to(outside)
        (self.roots[0] / 'ChatGPT-copy.exe').mkdir()
        self.assertEqual(self.q.downloaded_apps('chatgpt'), [])

    def test_case_accents_duplicate_roots_and_exact_name_first(self):
        old = self.file('Éditor.exe', 0); new = self.file('Editor setup.exe')
        os.utime(old, (1, 1)); os.utime(new, (2, 2))
        rows = self.q.downloaded_apps('EDITOR', roots=[*self.roots, self.roots[0]])
        self.assertEqual([row['name'] for row in rows], [old.name, new.name])
        self.assertEqual(len(self.q.downloaded_apps('editor', limit=1)), 1)
        self.assertEqual(self.q.downloaded_apps('editor', budget=0), [])
        self.assertEqual(self.q.downloaded_apps('e'), [])

    def test_deep_prefilter_preserves_the_bounded_pass_matches(self):
        self.file("Éd-itor Pro.EXE")
        self.file("Pro-Editor.AppImage")
        self.file("Editor Pro tools/bin/Setup.exe")
        self.file("document.txt")
        for query in ("pro editor", "EDITORPRO", "éditeur", "editor pro", "ed itor"):
            with self.subTest(query=query):
                self.assertEqual(self.q.downloaded_apps(query),
                                 self.q.downloaded_apps(query, budget=600))

    def test_click_uses_existing_windows_prompt_with_literal_path(self):
        exe = self.file('ChatGPT $(touch BAD) `%U` å.exe')
        token = self.q.downloaded_apps('chatgpt')[0]['id'][9:]
        with patch.object(self.q.subprocess, 'Popen') as open_app:
            self.assertTrue(self.q.open_downloaded_app(token))
            open_app.assert_called_once_with([f"{self.q.LIBEXECDIR}/monet-store", "--windows-program", str(exe)], start_new_session=True)
        self.assertFalse((self.root / 'BAD').exists())

    def test_appimage_offers_install_until_executable_then_uses_kde_trust_prompt(self):
        image = self.file('Imager %F $(touch BAD).AppImage')
        image.write_bytes(b'\x7fELF\x02\x01\x01\x00AI\x02')
        row = self.q.downloaded_apps('imager')[0]
        self.assertIn('Install AppImage', row['detail'])
        token = row['id'][9:]
        with patch.object(self.q.subprocess, 'Popen') as launch, patch.object(self.q, 'ok', return_value=True) as kde:
            self.assertTrue(self.q.open_downloaded_app(token))
            launch.assert_called_once_with([f"{self.q.LIBEXECDIR}/monet-files-tools", "install-appimage", str(image)],
                                           start_new_session=True)
            kde.assert_not_called()
            self.assertFalse(os.access(image, os.X_OK))
            image.chmod(0o700)
            self.assertTrue(self.q.open_downloaded_app(token))
            kde.assert_called_once_with("kioclient", "exec", image.as_uri())
            self.assertEqual(launch.call_count, 1)

    def test_stale_and_replaced_results_fail_without_launching(self):
        exe = self.file('ChatGPT.exe'); token = str(exe).encode().hex()
        exe.unlink()
        outside = self.root / 'outside.exe'; outside.write_bytes(b'MZfixture')
        with patch.object(self.q.subprocess, 'Popen') as open_app:
            self.assertFalse(self.q.open_downloaded_app(token))
            exe.symlink_to(outside)
            self.assertFalse(self.q.open_downloaded_app(token))
            self.assertFalse(self.q.open_downloaded_app(str(outside).encode().hex()))
            for token in ('ff', '00', '../escape', 'ab' * 10000):
                self.assertFalse(self.q.open_downloaded_app(token))
            open_app.assert_not_called()

    def test_downloaded_rpm_offers_extraction_without_running_the_package(self):
        package = self.file("ChatGPT.x86_64.rpm")
        exe = self.file("ChatGPT Setup.exe")
        rows = self.q.downloaded_apps("chatgpt")
        self.assertEqual([row["name"] for row in rows], [exe.name, package.name])
        self.assertIn("Linux package", rows[1]["detail"])
        with patch.object(self.q.subprocess, "Popen") as launch:
            self.assertTrue(self.q.open_downloaded_app(rows[1]["id"][9:]))
            launch.assert_called_once_with([f"{self.q.LIBEXECDIR}/monet-files-tools", "unpack", str(package)],
                                           start_new_session=True)

    def test_large_desktop_does_not_starve_downloads(self):
        for n in range(10): self.file(f'document-{n}.txt', 0)
        self.file('ChatGPT.exe')
        self.assertEqual(self.q.downloaded_apps('chatgpt', budget=2)[0]['name'], 'ChatGPT.exe')

    def test_deep_executables_are_found_beyond_the_old_budget(self):
        crowded = self.roots[0] / 'bundle'
        crowded.mkdir()
        for n in range(2005):
            (crowded / f'asset-{n}.txt').touch()
        exe = self.file('bundle/tools/windows/bin/Chat GPT Setup.exe', 0)
        opened = self.q.downloaded_apps('chatgpt')
        self.assertEqual(opened[0]['name'], exe.name)
        self.assertIn('bundle/tools/windows/bin', opened[0]['detail'])

    def test_bounded_menu_pass_defers_directory_trees_and_full_search_keeps_nested_results(self):
        for n in range(650):
            (self.roots[0] / f'folder-{n}').mkdir()
        self.file('folder-649/ChatGPT.exe', 0)
        self.file('ChatGPT Setup.exe')
        query = 'chatgpt'.encode().hex()
        with patch.object(self.q, 'installed_app_matches', side_effect=lambda query: []), \
                patch.object(self.q, 'everyday_search', return_value=[]), patch.object(self.q, 'emit') as emit:
            self.q.main(['menu-search', 'quick', query])
            quick = emit.call_args.args[0]
            self.assertTrue(quick['more'])
            self.assertEqual([app['name'] for app in quick['results']], ['ChatGPT Setup.exe'])
            self.q.main(['menu-search', query])
            deep = emit.call_args.args[0]
            self.assertNotIn('more', deep)
            self.assertEqual([app['name'] for app in deep['results']], ['ChatGPT.exe', 'ChatGPT Setup.exe'])

    def test_bundle_name_finds_a_generic_executable_through_nested_folders(self):
        exe = self.file('Chat GPT - 2.0/win64/bin/Setup.exe')
        self.file('Chat GPT - 2.0/win64/bin/unins000.exe')
        self.file('Chat GPT - 2.0/assets/setup.exe.part')
        exact = self.file('ChatGPT.exe', 0)

        rows = self.q.downloaded_apps('chatgpt')
        self.assertEqual([row['name'] for row in rows], [exact.name, 'Chat GPT - 2.0 · Setup.exe'])
        self.assertIn('Chat GPT - 2.0/win64/bin', rows[1]['detail'])
        with patch.object(self.q.subprocess, 'Popen') as start:
            self.assertTrue(self.q.open_downloaded_app(rows[1]['id'][9:]))
            start.assert_called_once_with([f"{self.q.LIBEXECDIR}/monet-store", "--windows-program", str(exe)], start_new_session=True)
        self.assertEqual(self.q.downloaded_apps('unins')[0]['name'], 'unins000.exe')

    def test_home_export_folders_still_require_matching_filenames(self):
        docs = self.root / 'Documents'
        (docs / 'ChatGPT').mkdir(parents=True)
        (docs / 'ChatGPT' / 'Setup.exe').write_bytes(b'MZfixture')
        other = docs / 'ChatGPT' / 'ChatGPT.exe'
        other.write_bytes(b'MZfixture')
        with patch.object(self.q, 'downloaded_app_locations', return_value=[self.root]), \
                patch.object(self.q, 'HOME', self.root):
            rows = self.q.downloaded_apps('chatgpt', roots=[docs, self.root])
        self.assertEqual([row['name'] for row in rows], [other.name])

    def test_unpacked_linux_app_is_found_without_registration(self):
        app = self.file('chatgpt.x86_64/usr/lib/chatgpt/ChatGPT', 0)
        app.write_bytes(b'\x7fELFfixture'); app.chmod(0o700)
        artwork = self.file('chatgpt.svg', 0)
        artwork.write_text('<svg/>'); artwork.chmod(0o700)
        rows = self.q.downloaded_apps('chat gpt')
        self.assertEqual([row['name'] for row in rows], ['ChatGPT'])
        token = rows[0]['id'][9:]
        with patch.object(self.q, 'ok', return_value=False), patch.object(self.q, 'native_run') as launch:
            self.assertTrue(self.q.open_downloaded_app(token))
            launch.assert_not_called()
        with patch.object(self.q, 'ok', return_value=True), patch.object(self.q, 'native_run', return_value=True) as launch:
            self.assertTrue(self.q.open_downloaded_app(token))
            launch.assert_called_once_with(token)
