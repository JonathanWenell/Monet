"""Native laptop previews reject changed runtimes and remain reversible."""
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / filename)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


class NativePreview(unittest.TestCase):
    def test_library_paintings_match_package_and_all_svg_wrappers_parse(self):
        p = load('grid_icons_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            p.DATA, p.CONFIG, p.PRIVATE = root / 'data', root / 'config', root / 'private'
            p.STATE, p.HELPERS, p.BIN = root / 'state', root / 'helpers', root / 'bin'
            sources = ROOT / 'linux/share/icons/Monet/apps/scalable'
            icons = root / 'package/apps'
            packed = root / 'package/games/paintings'
            icons.mkdir(parents=True)
            for svg in sources.glob('*.svg'):
                ElementTree.parse(svg)
                (icons / svg.name).write_bytes(svg.read_bytes())
            subprocess.run([sys.executable, str(ROOT / 'tools/prepare-window-icons.py'), str(icons),
                            '--library', str(packed)], check=True)
            assets = {path.name: path.read_bytes() for path in packed.glob('*.png')}
            self.assertIn('monet-discourse.png', assets)
            self.assertIn('org.kde.dolphin.png', assets)
            for name, image in assets.items():
                svg = (icons / Path(name).with_suffix('.svg')).read_bytes()
                self.assertIn(b'data:image/png;base64,' + base64.b64encode(image) + b'"', svg)
            # A clean build runner has no installed Monet data or helpers.
            share = root / 'system/share'
            (share / 'monet').mkdir(parents=True)
            for plan, directory, helper, theme_root in (
                (p.settings_plan(share, root / 'system/libexec'), p.PRIVATE / 'settings-preview/monet/paintings',
                 p.PRIVATE / 'settings-preview/libexec/monet_quick.py', share),
                (p.plan(), p.PRIVATE / 'monet/paintings', p.HELPERS / 'monet-quick', Path('/usr/share')),
            ):
                with self.subTest(helper=helper):
                    self.assertEqual({path.name: data for path, (data, _) in plan.items()
                                      if path.parent == directory}, assets)
                    self.assertIn(str(directory).encode(), plan[helper][0])
                    self.assertIn(str(theme_root / 'icons/Monet/apps/scalable').encode(), plan[helper][0])

    def test_window_icons_use_the_original_paintings_in_both_installers(self):
        p = load('window_icon_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            p.DATA = root / 'data'
            relative = Path('icons/Monet/apps/scalable')
            directory = root / 'package' / relative
            directory.mkdir(parents=True)
            icons = {'monet-settings', 'monet-store', 'monet-windows'}
            for name in icons:
                source = ROOT / 'linux/share' / relative / (name + '.svg')
                (directory / source.name).write_bytes(source.read_bytes())
            command = [sys.executable, str(ROOT / 'tools/prepare-window-icons.py'), str(directory)]
            subprocess.run(command, check=True)
            plan = p.window_icon_plan(root / 'system')
            self.assertEqual(set(plan), {p.DATA / relative / (name + '.png') for name in icons})
            for path, (data, mode) in plan.items():
                self.assertEqual(mode, 0o644)
                self.assertEqual(data, (directory / path.name).read_bytes())
                svg = (directory / path.with_suffix('.svg').name).read_bytes()
                self.assertIn(b'data:image/png;base64,' + base64.b64encode(data) + b'"', svg)
                self.assertTrue(data.startswith(b'\x89PNG\r\n\x1a\n'))
            self.assertEqual(p.window_icon_plan(root / 'package'), {})
            # A future painting with another layer cannot use just the embedded bitmap.
            for png in directory.glob('*.png'):
                png.unlink()
            svg = directory / 'monet-settings.svg'
            svg.write_bytes(svg.read_bytes().replace(b'</svg>', b'<circle r="4"/></svg>'))
            subprocess.run(command, check=True)
            self.assertFalse(svg.with_suffix('.png').exists())
            self.assertTrue((directory / 'monet-store.png').is_file())

    def test_window_icon_preview_leaves_overrides_and_broken_links_alone(self):
        p = load('window_icon_overrides', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            p.DATA = root / 'data'
            local = p.DATA / 'icons/Monet/apps/scalable'
            local.mkdir(parents=True)
            (local / 'monet-store.svg').write_text('custom')
            (local / 'monet-windows.png').symlink_to(root / 'absent')
            self.assertEqual(list(p.window_icon_plan(root)), [local / 'monet-settings.png'])
            (local / 'monet-settings.png').write_text('custom')
            self.assertEqual(p.window_icon_plan(root), {})
            (local / 'monet-settings.png').unlink()
            (p.DATA / 'icons/Monet/index.theme').touch()
            self.assertEqual(p.window_icon_plan(root), {})

    def test_full_preview_caches_rendered_apps_before_switching_commands(self):
        p = load('cached_desktop_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p.DATA, p.CONFIG, p.PRIVATE = root / 'data', root / 'config', root / 'private'
            p.STATE, p.HELPERS, p.BIN = root / 'state', root / 'local helpers', root / 'bin'
            files = p.plan()
            order = list(files)
            for name in ('monet-settings', 'monet-store', 'monet-games'):
                with self.subTest(name=name):
                    command = p.HELPERS / name
                    module = p.HELPERS / (name.replace('-', '_') + '.py')
                    cache = Path(importlib.util.cache_from_source(str(module)))
                    self.assertEqual(files[command], ((ROOT / 'linux/launchers' / name).read_bytes(), 0o755))
                    self.assertIn(str(p.PRIVATE).encode(), files[module][0])
                    self.assertEqual(files[cache][0][4:8], (3).to_bytes(4, 'little'))
                    self.assertEqual(files[cache][0][8:16], importlib.util.source_hash(files[module][0]))
                    self.assertLess(order.index(cache), order.index(command))
                    self.assertLess(order.index(module), order.index(command))

    def test_memory_timer_uses_the_preview_check_and_its_sibling_helper(self):
        p = load('native_preview_memory', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p.DATA, p.CONFIG, p.PRIVATE = root / 'data', root / 'config', root / 'private'
            p.STATE, p.HELPERS, p.BIN = root / 'state', root / 'local helpers', root / 'bin'
            files = p.plan()
            check = p.HELPERS / 'monet-rest-check'
            unit = p.CONFIG / 'systemd/user/monet-rest.service.d/30-desktop-preview.conf'
            self.assertIn(f'ExecStart="{check}"\n'.encode(), files[unit][0])
            self.assertEqual(files[check], ((ROOT / 'linux/libexec/monet-rest-check').read_bytes(), 0o755))
            self.assertEqual(files[p.HELPERS / 'monet-rest'][1], 0o755)
            previous = p.user_unit_state()
            unit.parent.mkdir(parents=True)
            unit.write_bytes(files[unit][0])
            self.assertNotEqual(p.user_unit_state(), previous)

    def test_menu_search_preview_shares_download_rules_and_preserves_the_installed_menu(self):
        import shlex
        p = load('menu_search_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            p.DATA = Path(tmp) / "User's data"
            p.PRIVATE = p.DATA / 'monet-desktop-preview'
            system = Path(tmp) / 'system'
            package = Path('plasma/plasmoids/org.monet.menu')
            ui = package / 'contents/ui'
            (system / ui).mkdir(parents=True)
            (system / package / 'metadata.json').write_text('{}')
            main = system / ui / 'main.qml'
            source = (ROOT / 'linux/share' / ui / 'main.qml').read_text()
            host = source.replace('@LIBEXECDIR@', '/usr/libexec')
            # An existing deployment has the layout but predates immediate
            # submission, cancellation and the guards on retained native rows.
            host = host.replace('enabled: !page.nativePending', 'enabled: !root.finder.querying')
            host = host.replace('root.expediteEveryday()', '/* older menu */')
            host = host.replace('const rows = priorityDelay.rows', '/* older menu */')
            host = host.replace('page.launchFirst(false)', 'page.launchFirst()')
            host = host.replace('root.cancelSearch()', '/* older menu */')
            host = host.replace('window.queuePositionUpdate()', '/* older menu */')
            host = host.replace('menuRetrySuggestions', '/* older menu */')
            host = host.replace('if (root.launchInstalled("monet-apps.desktop")) return', '/* older menu */')
            main.write_text('// installed layout\n' + host)
            (main.parent / 'ClockFormat.qml').write_text('shared')
            (main.parent / 'LaunchController.qml').write_text('old controller')
            (main.parent / 'AppRow.qml').write_text('old row')
            (main.parent / 'AppTile.qml').write_text('old tile')
            (main.parent / 'TaskManagerAction.qml').write_text('old shortcut')
            (main.parent / 'main.qmlc').write_text('stale')
            files = p.menu_search_plan(system)
            self.assertEqual(len(files), 8)
            for name in ('AppRow.qml', 'AppTile.qml'):
                self.assertEqual(files[p.DATA / ui / name], ((ROOT / 'linux/share' / ui / name).read_bytes(), 0o644))
            self.assertEqual(files[p.DATA / ui / 'ActionButton.qml'][0],
                             (ROOT / 'linux/share/monet/widgets/ActionButton.qml').read_bytes())
            self.assertEqual(files[p.DATA / ui / 'ClockFormat.qml'][0], b'shared')
            shortcut = files[p.DATA / ui / 'TaskManagerAction.qml'][0].decode()
            self.assertIn('function tryExisting()', shortcut)
            self.assertNotIn('@LIBEXECDIR@', shortcut)
            self.assertEqual(files[p.DATA / ui / 'LaunchController.qml'][0],
                             (ROOT / 'linux/share/monet/widgets/LaunchController.qml').read_bytes())
            preview = files[p.DATA / ui / 'main.qml'][0].decode()
            self.assertTrue(preview.startswith('// installed layout\n'))
            self.assertNotIn('/* older menu */', preview)
            self.assertIn('window.queuePositionUpdate()', preview)
            self.assertIn('menuRetrySuggestions', preview)
            self.assertEqual(preview.count('enabled: !page.nativePending'), 2)
            self.assertEqual(preview.count('page.launchFirst(false)'), 2)
            helper = shlex.quote(str(p.PRIVATE / 'settings-preview/libexec/monet-quick'))
            self.assertIn(json.dumps(helper + ' search-open system-monitor'), shortcut)
            self.assertIn('searchCommand: ' + json.dumps(helper + ' menu-search '), preview)
            self.assertIn('searchCommand + "quick "', preview)
            self.assertIn('source === root.deepSource', preview)
            self.assertNotIn('@LIBEXECDIR@', preview)
            self.assertIn('openingResult = ' + json.dumps(helper + ' '), preview)
            self.assertIn('root.launchInstalled("monet-apps.desktop")', preview)
            self.assertIn(json.dumps(helper + ' launch ' + b'monet-apps.desktop'.hex()), preview)
            self.assertIn('launcherGamesSource: ' + json.dumps(helper + ' menu-games'), preview)
            self.assertIn('recentDownloadsSource: ' + json.dumps(helper + ' recent-downloads'), preview)
            main.write_text('Item {}')
            with self.assertRaises(ValueError):
                p.menu_search_plan(system)

    def test_steam_preview_preserves_personal_shortcuts_and_rolls_back(self):
        preview = load('steam_shortcuts', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            preview.DATA = root / 'share'
            preview.STATE = root / 'state'
            helper = root / 'settings preview/libexec/monet-quick'
            apps = preview.DATA / 'applications'
            apps.mkdir(parents=True)
            personal = apps / 'steam.desktop'
            personal.write_text('Exec=my-steam %U\n')
            linked = apps / 'com.valvesoftware.Steam.desktop'
            linked.symlink_to(root / 'missing')
            big = apps / 'bazzite-steam-bpm.desktop'
            def stage(command, **kwargs):
                self.assertEqual(command[-3:-1], ['--preview-steam', str(helper)])
                for path in (personal, linked, big):
                    (Path(command[-1]) / path.name).write_text('Exec=preview\n')
            with patch.object(preview.subprocess, 'run', side_effect=stage):
                files = preview.steam_plan(helper)
            self.assertEqual(set(files), {big})
            with contextlib.redirect_stdout(io.StringIO()) as output:
                preview.apply(files)
            self.assertEqual(big.read_text(), 'Exec=preview\n')
            with contextlib.redirect_stdout(io.StringIO()):
                preview.restore(Path(json.loads(output.getvalue())['receipt']))
            self.assertFalse(big.exists())
            self.assertTrue(linked.is_symlink())
            self.assertEqual(personal.read_text(), 'Exec=my-steam %U\n')

    def test_files_launcher_keeps_the_native_name_searchable_and_actions_usable(self):
        preview = load('named_apps', 'install-desktop-preview.py')
        action = '[Desktop Action new]\nName=New Window\nExec=dolphin --new-window\n'
        entry = ('[Desktop Entry]\nType=Application\nName=Dolphin\nName[sv]=Dolphin\n'
                 'Exec=/home/test/bin/dolphin %u\nKeywords=explorer;\nActions=new;\n')
        result = preview.named_launcher(entry + action, 'Files')
        self.assertTrue(result.startswith('[Desktop Entry]\n'))
        for field in ('Name=Files', 'Name[sv]=Filer', 'Keywords=Dolphin;explorer;', 'Exec=/home/test/bin/dolphin %u', action):
            self.assertIn(field, result)

    def test_title_reload_waits_for_unload_and_starts_through_the_manager(self):
        p = load('titles_reload', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            p.PRIVATE = Path(folder)
            revision = '1234567890abcdef'
            source = p.PRIVATE / 'titles' / revision / 'contents/ui/main.qml'
            source.parent.mkdir(parents=True); source.write_text('import QtQuick\nItem {}\n')
            (p.PRIVATE / 'titles/current').write_text(revision + '\n')
            scripting = Mock()
            scripting.isScriptLoaded.side_effect = [True, True, False, True]
            scripting.unloadScript.return_value = True
            scripting.loadDeclarativeScript.return_value = 2  # May belong to another D-Bus object.
            with patch.object(p.time, 'sleep'):
                result = p.reload_titles(scripting)
            self.assertTrue(result['reloaded'])
            self.assertEqual(result['source'], str(source))
            scripting.start.assert_called_once_with()
            scripting.run.assert_not_called()
            self.assertEqual((p.PRIVATE / 'titles/current').read_text(), revision + '\n')

    def test_work_reload_changes_url_when_only_placement_logic_changes(self):
        p = load('native_work_reload', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            p.ROOT = Path(folder)
            p.DATA = p.ROOT / 'data'
            p.PRIVATE = p.DATA / 'monet-desktop-preview'
            src = p.ROOT / 'linux/share/kwin/scripts/monet-work/contents/ui'
            src.mkdir(parents=True)
            (src/'main.qml').write_text('import QtQuick\nItem {}\n')
            (src/'FusionPanels.qml').write_text('import QtQuick\nItem {}\n')
            marker = p.PRIVATE / 'work/current'
            for version in ('first', 'second'):
                (src/'WindowPlacement.qml').write_text(version)
                files = p.kwin_preview_plan('work')
                for path, (data, _) in files.items():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                revision = marker.read_text().strip()
                if version == 'first':
                    old = revision
            self.assertNotEqual(old, revision)
            scripting = Mock()
            scripting.isScriptLoaded.return_value = False
            self.assertFalse(p.reload_kwin_preview('work', scripting)['reloaded'])
            scripting.unloadScript.assert_not_called()
            scripting.isScriptLoaded.side_effect = [True, False, True]
            scripting.loadDeclarativeScript.return_value = 3
            result = p.reload_kwin_preview('work', scripting)
            ui = p.PRIVATE / 'work' / revision / 'contents/ui'
            self.assertEqual(result['source'], str(ui/'main.qml'))
            scripting.loadDeclarativeScript.assert_called_once_with(str(ui/'main.qml'), 'monet-work', signature='ss')
            scripting.start.assert_called_once_with()
            (ui/'WindowPlacement.qml').unlink()
            with self.assertRaises(ValueError):
                p.reload_kwin_preview('work', scripting)
            scripting.unloadScript.assert_called_once_with('monet-work')

    def test_title_reload_preserves_an_inactive_script_and_rejects_bad_sources(self):
        p = load('inactive_titles_reload', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            p.PRIVATE = Path(folder)
            revision = '1234567890abcdef'
            source = p.PRIVATE / 'titles' / revision / 'contents/ui/main.qml'
            source.parent.mkdir(parents=True); source.write_text('import QtQuick\nItem {}\n')
            marker = p.PRIVATE / 'titles/current'; marker.write_text(revision + '\n')
            scripting = Mock(); scripting.isScriptLoaded.return_value = False
            self.assertFalse(p.reload_titles(scripting)['reloaded'])
            scripting.unloadScript.assert_not_called(); scripting.start.assert_not_called()
            marker.write_text('../unrelated')
            with self.assertRaises(ValueError): p.reload_titles(scripting)
            marker.write_text(revision); source.unlink()
            with self.assertRaises(ValueError): p.reload_titles(scripting)
            scripting.loadDeclarativeScript.assert_not_called()

    def test_task_manager_preview_preserves_assets_and_scopes_its_helper(self):
        p = load('task_manager_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            base = Path(folder)
            p.DATA, p.HELPERS, p.STATE = base / 'data', base / 'helpers', base / 'state'
            p.PRIVATE = p.DATA / 'monet-desktop-preview'
            p.CONFIG = base / 'config'
            system = base / 'system'
            with self.assertRaises(ValueError): p.task_manager_plan(system)
            for name in ('applications', 'performance', 'processes', 'startup', 'totals'):
                package = system / 'ksysguard/sensorfaces' / ('org.monet.' + name)
                (package / 'contents/ui').mkdir(parents=True)
                (package / 'metadata.json').write_text('{}')
                (package / 'contents/ui/kept.svg').write_text('installed asset')
                (package / 'contents/ui/Startup.qmlc').write_text('old bytecode')
            files = p.task_manager_plan(system)
            destination = p.DATA / 'ksysguard/sensorfaces/org.monet.startup/contents/ui'
            self.assertEqual(files[destination / 'kept.svg'][0], b'installed asset')
            self.assertNotIn(destination / 'Startup.qmlc', files)
            self.assertIn(str(p.HELPERS / 'monet-startup').encode(), files[destination / 'Startup.qml'][0])
            names = p.DATA / 'ksysguard/sensorfaces/org.monet.performance/contents/ui/AppNames.qml'
            self.assertIn(b'/usr/libexec/monet-quick', files[names][0])
            quick = p.PRIVATE / 'settings-preview/libexec/monet-quick'
            quick.parent.mkdir(parents=True)
            quick.touch(mode=0o755)
            self.assertIn(b'/usr/libexec/monet-quick', p.task_manager_plan(system)[names][0])
            quick.with_name('monet_quick.py').touch()
            self.assertIn(json.dumps(str(quick)).encode(), p.task_manager_plan(system)[names][0])
            self.assertIn(names.with_name('ProcessNames.qml'), files)
            cell = p.DATA / 'ksysguard/sensorfaces/org.monet.processes/contents/ui/ProcessCell.qml'
            self.assertIn(b'Performance.ProcessNames', files[cell][0])
            self.assertEqual(files[p.HELPERS / 'monet-startup'][1], 0o755)
            helper = p.HELPERS / 'monet-graphics-use'
            override = p.CONFIG / 'environment.d/90-monet-graphics-preview.conf'
            self.assertIn(str(helper).encode(), files[override][0])
            self.assertIn(str(helper).encode(), files[names.with_name('SummaryReadings.qml')][0])
            self.assertTrue(all(path.is_relative_to(p.DATA / 'ksysguard/sensorfaces') or path in
                                (p.HELPERS / 'monet-startup', helper, override) for path in files))
            destination.mkdir(parents=True)
            old = destination / 'Startup.qml'; old.write_bytes(b'old startup')
            (destination / 'Startup.qmlc').write_bytes(b'cached old startup')
            p.apply(files)
            self.assertEqual(old.read_bytes(), files[old][0])
            self.assertFalse((destination / 'Startup.qmlc').exists())
            receipt = next((p.STATE / 'monet/desktop-preview').glob('*/receipt.json'))
            p.restore(receipt)
            self.assertEqual(old.read_bytes(), b'old startup')
            self.assertEqual((destination / 'Startup.qmlc').read_bytes(), b'cached old startup')

    def test_task_manager_uses_the_installed_binary_after_a_runtime_change(self):
        p = load('monitor_upgrade', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            p.HELPERS, p.PRIVATE = root / 'helpers', root / 'data'
            system = root / 'usr'
            installed = system / 'bin/plasma-systemmonitor'
            preview = p.HELPERS / 'plasma-systemmonitor'
            image = system / 'share/monet/task-manager/runtime.json'
            local = p.PRIVATE / 'task-manager/runtime.json'
            for path in (installed, image, local, preview):
                path.parent.mkdir(parents=True)
            installed.touch(mode=0o755)
            manifest = {'packages': ['qt6-qtdeclarative-6.11']}
            image.write_text(json.dumps(manifest))
            for key, path in [('binary', preview), ('page', p.HELPERS / 'libPlasmaSystemMonitorPage.so'),
                              ('core', p.HELPERS / 'monet-monitor/libmonet-processcore.so')]:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(key.encode())
                path.chmod(0o755)
                manifest[key] = hashlib.sha256(path.read_bytes()).hexdigest()
            local.write_text(json.dumps(manifest))
            raw = (f'[Desktop Entry]\nX-Monet=true\nName=Mine\nExec={preview} --page-id personal.page\n'
                   f'X-KDE-Shortcuts=Meta+T\n[Desktop Action test]\nExec={preview} custom\n').encode()
            def result(data=raw):
                return p.normalized_monitor(data, system=system)
            repaired = raw.replace(bytes(preview), bytes(installed), 1)
            self.assertEqual(result(), raw)
            image.write_text(json.dumps({'packages': ['qt6-qtdeclarative-6.12']}))
            self.assertEqual(result(), repaired)
            self.assertEqual(result(repaired), repaired)
            self.assertEqual(p.normalized_monitor(raw, installing_binary=True, system=system), raw)
            self.assertEqual(p.normalized_monitor(repaired, installing_binary=True, system=system), raw)
            for custom in (raw.replace(b'X-Monet=true\n', b''), raw.replace(bytes(preview), b'my-wrapper', 1)):
                self.assertEqual(result(custom), custom)
                self.assertEqual(p.normalized_monitor(custom, installing_binary=True, system=system), custom)
            image.write_text(json.dumps(manifest))
            preview.write_bytes(b'damaged')
            self.assertEqual(result(), repaired)
            local.write_text('{')
            self.assertEqual(result(), repaired)
            installed.unlink()
            self.assertEqual(result(), raw)

    def test_session_install_is_guarded_and_keeps_other_native_components(self):
        native = load('session_preview', 'desktop-preview-native.py')
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            p = SimpleNamespace(ROOT=ROOT, DATA=base/'data', PRIVATE=base/'private',
                                HELPERS=base/'helpers', BIN=base/'bin')
            p.HELPERS.mkdir()
            (p.HELPERS/'native-preview.json').write_text(json.dumps({'schema':1,'components':{'notifications':{'keep':True}}}))
            bundle = base/'bundle'; bundle.mkdir()
            for name in ('runtime.json','source.tar.xz','README.md','greeter','shutdown'):
                (bundle/name).write_text(name)
            originals = [base/'greeter', base/'shutdown']
            for path in originals: path.write_text('original')
            system = base/'system/dbus-1/services'; system.mkdir(parents=True)
            for name in ('org.kde.LogoutPrompt','org.kde.Shutdown'):
                (system/(name+'.service')).write_text('[D-BUS Service]\nName='+name+'\nExec=/original\n')
            module = SimpleNamespace(GREETER=originals[0], SHUTDOWN=originals[1],
                verified_binaries=lambda _: dict(zip(originals,[bundle/'greeter',bundle/'shutdown'])))
            with patch.object(native,'load',return_value=module), patch.object(native.subprocess,'check_output',return_value=''):
                files=native.session_plan(p,bundle,base/'system')
            manifest=json.loads(files[p.HELPERS/'native-preview.json'][0])
            self.assertEqual(manifest['components']['notifications'], {'keep':True})
            for name in ('logout','shutdown'):
                component=manifest['components'][name]
                self.assertTrue(component['runtime']); self.assertTrue(component['files'])
                self.assertIn(Path(component['executable']),files)
                self.assertIn('launch(',files[p.BIN/('monet-'+name)][0].decode())
            with patch.object(native,'load',side_effect=ValueError('runtime changed')), self.assertRaises(ValueError):
                native.session_plan(p,bundle,base/'system')

    def test_disk_usage_switches_preview_helpers_but_keeps_custom_commands(self):
        p = load('disk_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            p.DATA, p.PRIVATE, p.BIN = base / 'data', base / 'private', base / 'bin'
            system = base / 'system'
            menu = Path('kio/servicemenus/filelight.desktop')
            launcher = Path('applications/org.kde.filelight.desktop')
            for path in (menu, launcher):
                (system / path).parent.mkdir(parents=True)
                (system / path).write_text('[Desktop Entry]\nName=Filelight\nDBusActivatable=true\nExec=filelight %u\n')
            scoped = p.PRIVATE / 'settings-preview/libexec/monet-files'
            first = p.disk_usage_plan(scoped, system)
            self.assertEqual(first[p.DATA / menu][1], 0o755)
            for path, (data, mode) in first.items():
                self.assertIn(f'Exec="{scoped}" usage %u'.encode(), data)
                self.assertNotIn(b'DBusActivatable=true', data)
                path.parent.mkdir(parents=True)
                path.write_bytes(data)
            (p.DATA / launcher).write_text('[Desktop Entry]\nX-Monet=true\nExec=custom %u\n')
            full = p.disk_usage_plan(p.BIN / 'monet-files', system)
            self.assertNotIn(p.DATA / launcher, full)
            self.assertIn(f'Exec="{p.BIN}/monet-files" usage %u'.encode(), full[p.DATA / menu][0])

    def test_recovery_caches_load_once_read_fresh_state_and_fall_back_to_source(self):
        p = load('cached_recovery_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            p.STATE = root / 'state'
            helpers = root / 'helpers'
            plan = p.recovery_helpers(helpers, (ROOT / 'linux/libexec/monet-quick').read_bytes())
            with contextlib.redirect_stdout(io.StringIO()) as result:
                p.apply(plan)
            receipt = Path(json.loads(result.getvalue())['receipt'])
            caches = {}
            for path in plan:
                if path.name != 'monet-resume' and not path.name.endswith('-session'):
                    continue
                cache = Path(importlib.util.cache_from_source(str(path)))
                data = caches[cache] = cache.read_bytes()
                self.assertEqual(data[4:8], (3).to_bytes(4, 'little'))
                self.assertEqual(data[8:16], importlib.util.source_hash(path.read_bytes()))
            self.assertEqual(len(caches), 5)
            probe = """
import runpy, sys
from pathlib import Path
f = runpy.run_path(sys.argv[1])['resume_helper']
r = f()
assert f() is r
for reader in (r.files_helper, r.browser_helper, r.editor_helper, r.pdf_helper):
    assert reader() is reader()
state = Path(sys.argv[1]).with_name('work.json')
for n in (1, 2):
    r.atomic_write(state, {'version': 4, 'time': n})
    assert f().read_state(state)['time'] == n
"""
            for case in ('valid', 'truncated', 'missing', 'restored'):
                for path, data in caches.items():
                    if case == 'missing':
                        path.unlink()
                    else:
                        path.write_bytes(data[:16] if case == 'truncated' else data)
                        path.chmod(plan[path][1])
                subprocess.run([sys.executable, '-I', '-B', '-c', probe, helpers / 'monet-quick'],
                               check=True, timeout=10)
            with contextlib.redirect_stdout(io.StringIO()):
                p.restore(receipt)
            self.assertFalse(any(path.exists() for path in plan))

    def test_settings_preview_uses_checked_bytecode_and_restores_old_source_link(self):
        p = load('cached_settings_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            p.PRIVATE, p.STATE = root / 'private', root / 'state'
            share = root / 'share'
            (share / 'monet').mkdir(parents=True)
            helpers = root / 'helpers'
            helpers.mkdir()
            installed = helpers / 'monet_quick.py'
            installed.write_text('raise RuntimeError("installed deployment")')
            command = p.PRIVATE / 'settings-preview/libexec/monet-quick'
            source = command.with_name('monet_quick.py')
            cache = command.parent / '__pycache__' / Path(importlib.util.cache_from_source(str(source))).name
            command.parent.mkdir(parents=True)
            command.write_bytes(b'old preview')
            source.symlink_to(installed)
            plan = p.settings_plan(share, helpers)
            self.assertEqual(plan[command], ((ROOT / 'linux/launchers/monet-quick').read_bytes(), 0o755))
            for action in ('program-start', 'windows-app'):
                self.assertIn(f'Exec={helpers}/monet-quick {action} '.encode(), plan[source][0])
            self.assertEqual(plan[cache][0][4:8], (3).to_bytes(4, 'little'))
            with contextlib.redirect_stdout(io.StringIO()) as result:
                p.apply({f: entry for f, entry in plan.items() if f in (command, source, cache)})
            receipt = Path(json.loads(result.getvalue())['receipt'])
            self.assertFalse(source.is_symlink())
            self.assertEqual(cache.read_bytes()[8:16], importlib.util.source_hash(source.read_bytes()))
            self.assertEqual(subprocess.check_output([sys.executable, '-I', '-B', command, 'say', 'Ready'],
                                                     text=True, timeout=15).strip(), 'Ready')
            with contextlib.redirect_stdout(io.StringIO()):
                p.restore(receipt)
            self.assertEqual(command.read_bytes(), b'old preview')
            self.assertEqual(source.readlink(), installed)
            self.assertEqual(installed.read_text(), 'raise RuntimeError("installed deployment")')
            self.assertFalse(cache.exists())

    @unittest.skipUnless(sys.platform == 'linux', 'Linux Fusion window helper')
    def test_fusion_window_cache_is_source_checked_private_and_reversible(self):
        p = load('cached_fusion_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            p.STATE = Path(folder) / 'state'
            store = Path(folder) / 'store'
            store.mkdir()
            helper = store / 'fusion.py'
            helper.write_bytes(b'old helper')
            plan = p.store_ui_plan(store)
            self.assertEqual(plan[helper][0], (ROOT / 'linux/share/monet/store-app/fusion.py').read_bytes())
            self.assertIn(store / 'Store.qml', plan)
            caches = [f for f in plan if f.suffix == '.pyc']
            prefix = store / '__pycache__' / 'window'
            self.assertTrue(all(f.is_relative_to(prefix) for f in caches))
            if caches:  # Portable installs can lack python-xlib.
                self.assertTrue(any(f.parent.name == 'Xlib' and f.name.startswith('display.') for f in caches))
            for f in caches:
                data, mode = plan[f]
                self.assertEqual((int.from_bytes(data[4:8], 'little'), mode), (3, 0o644))
            with contextlib.redirect_stdout(io.StringIO()) as result:
                p.apply(plan)
            self.assertTrue(all(f.read_bytes() == plan[f][0] for f in plan))
            with contextlib.redirect_stdout(io.StringIO()):
                p.restore(Path(json.loads(result.getvalue())['receipt']))
            self.assertEqual(helper.read_bytes(), b'old helper')
            self.assertFalse(any(f.exists() for f in plan if f != helper))

    def test_store_launcher_recovers_from_a_missing_or_truncated_cache(self):
        self.check_cached_launcher('monet-store', 'Open in Store', ['--windows-program', 'Test one.exe'])

    def test_settings_launcher_recovers_from_a_missing_or_truncated_cache(self):
        self.check_cached_launcher('monet-settings', 'Open Settings', ['power#reopen'])

    def test_games_launcher_recovers_from_a_missing_or_truncated_cache(self):
        self.check_cached_launcher('monet-games', 'Open Apps', ['--apps'])

    def check_cached_launcher(self, name, shortcut, arguments):
        p = load('cached_store_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            p.STATE = root / 'state'
            command = root / name
            link = root / shortcut
            link.symlink_to(command)
            source = b'import sys\nprint(__file__, *sys.argv[1:])\n'
            plan = p.cached_command(root, name, source)
            cache = next(f for f in plan if f.suffix == '.pyc')
            self.assertEqual(plan[cache][0][4:8], (3).to_bytes(4, 'little'))
            self.assertEqual(plan[cache][0][8:16], importlib.util.source_hash(source))
            with contextlib.redirect_stdout(io.StringIO()):
                p.apply(plan)
            def invoke():
                return subprocess.check_output([sys.executable, '-I', '-B', link, *arguments],
                                               timeout=5, text=True).strip()
            expected = f'{link} {" ".join(arguments)}'
            self.assertEqual(invoke(), expected)
            cache.write_bytes(cache.read_bytes()[:16])
            self.assertEqual(invoke(), expected)
            cache.unlink()
            self.assertEqual(invoke(), expected)
            cache.write_bytes(plan[cache][0])
            (root / (name.replace('-', '_') + '.py')).write_text('print("refreshed")\n')
            self.assertEqual(invoke(), 'refreshed')

    def test_backup_preview_adds_the_config_check_only_on_older_images(self):
        p = load('backup_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            unit = Path('linux/systemd/user/monet-backup.service')
            old = root / unit.name
            old.write_text('[Service]\nExecStart=/usr/libexec/monet-quick backup-auto\n')
            helpers = root / 'Settings tools'
            command = f'[Service]\nExecStart=\nExecStart="{helpers}/monet-quick" backup-auto\n'.encode()
            check = b'[Unit]\nConditionPathExists=%E/monet/backup.json\n'
            self.assertEqual(p.backup_override(helpers, [old, ROOT / unit]), check + command)
            old.unlink()
            self.assertEqual(p.backup_override(helpers, [old, ROOT / unit]), command)

    def test_settings_refresh_preserves_only_an_existing_complete_window_preview(self):
        p = load('paired_settings_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p.DATA, p.CONFIG, p.PRIVATE = root / 'data', root / 'config', root / 'private'
            p.HELPERS = root / 'local helpers'
            p.HELPERS.mkdir()
            system = root / 'system'
            (system / 'monet').mkdir(parents=True)
            private = p.PRIVATE / 'settings-preview'
            assets = p.PRIVATE / 'own-windows/share/monet'
            links = {private / 'monet/widgets': assets / 'widgets-ui',
                     private / 'monet/games': assets / 'games'}
            (private / 'monet').mkdir(parents=True)
            for link, destination in links.items():
                destination.mkdir(parents=True)
                link.symlink_to(destination)
            (assets / 'widgets').symlink_to(assets / 'widgets-ui')
            for path in (ROOT / 'linux/share/monet/games').glob('*.qml'):
                (assets / 'games' / path.name).touch()
            for name in p.WINDOW_WIDGETS:
                (assets / 'widgets-ui' / name).touch()
            def refresh(**kwargs):
                return p.settings_plan(system, root / 'system-helpers', **kwargs)
            module = private / 'libexec/monet_settings.py'
            module.parent.mkdir()
            cache = Path(importlib.util.cache_from_source(str(module)))
            marker = b'monet_native_preview.prepare_process()'
            plain = refresh()
            self.assertNotIn(marker, plain[module][0])
            self.assertEqual({key: plain[key][0] for key in links}, links)
            paired = refresh(native_windows=True)
            source = paired[module][0]
            self.assertEqual(source.count(marker), 1)
            self.assertLess(source.index(b'instance = claim('), source.index(marker))
            self.assertLess(source.index(marker), source.index(b'from PySide6'))
            module.write_bytes(source + b'# old version')
            self.assertNotIn(marker, refresh()[module][0])
            (p.HELPERS / 'monet_native_preview.py').touch()
            preserved = refresh()
            self.assertEqual(preserved[module][0], source)
            self.assertEqual(preserved[cache][0][8:16], importlib.util.source_hash(source))
            (assets / 'widgets-ui/GlassSettings.qml').unlink()
            fallback = refresh()
            for link in links:
                self.assertEqual(fallback[link][0], system / 'monet' / link.name)

    def test_settings_preview_is_scoped_and_keeps_system_paths(self):
        p = load('settings_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            p.PRIVATE = base / 'private'; p.DATA = base / 'data'; p.HELPERS = base / 'helpers'
            system = base / 'system'; (system / 'monet').mkdir(parents=True)
            (system / 'monet/existing-resource').write_text('keep')
            (system / 'monet/release-notes.md').write_text('### New in 0.9.9-1')
            library = Path('monet/monet_runtime/libmonetdisplaypower.so')
            (system / library).parent.mkdir()
            (system / library).touch()
            helpers = base / 'system-helpers'; helpers.mkdir()
            (helpers / 'monet-resume').write_text('# installed sibling')
            (helpers / 'monet-store').touch()
            (helpers / 'monet_games.py').write_text('raise RuntimeError("installed deployment")')
            files = p.settings_plan(system, helpers)
            private = p.PRIVATE / 'settings-preview'
            module = (ROOT / 'linux/libexec/monet_window.py').read_bytes()
            self.assertEqual(files[private / 'libexec/monet_window.py'], (module, 0o644))
            windows = load('window_install', 'install-window-files-preview.py')
            launchers = windows.app_launchers(p, load('window_native', 'desktop-preview-native.py'))
            adjacent = p.PRIVATE / 'own-windows/libexec'
            self.assertEqual(launchers[adjacent / 'monet_window.py'], (module, 0o644))
            queue = (ROOT / 'linux/libexec/monet-store-jobs').read_bytes()
            for plan, folder, share in ((files, private / 'libexec', private),
                                        (launchers, adjacent, adjacent.parent / 'share')):
                cache = Path(importlib.util.cache_from_source(str(folder / 'monet_window.py')))
                self.assertEqual(plan[cache][0][4:8], (3).to_bytes(4, 'little'))
                self.assertEqual(plan[cache][0][8:16], importlib.util.source_hash(module))
                self.assertEqual(plan[folder / 'monet-store-jobs'],
                                 (queue.replace(b'@DATADIR@', str(share).encode()), 0o755))
            self.assertEqual(launchers[adjacent / 'monet-store'],
                             ((ROOT / 'linux/launchers/monet-store').read_bytes(), 0o755))
            for folder, plan in ((adjacent, launchers), (private / 'libexec', files)):
                self.assertEqual(plan[folder / 'monet-games'],
                                 ((ROOT / 'linux/launchers/monet-games').read_bytes(), 0o755))
                module = folder / 'monet_games.py'
                cache = Path(importlib.util.cache_from_source(str(module)))
                self.assertEqual(plan[cache][0][8:16], importlib.util.source_hash(plan[module][0]))
                self.assertLess(list(plan).index(module), list(plan).index(folder / 'monet-games'))
            for name in ('monet_games.py', 'monet_store.py'):
                script, mode = launchers[adjacent / name]
                self.assertEqual(mode, 0o644)
                self.assertLess(script.index(b'instance = '), script.index(b'monet_native_preview.prepare_process()'))
                compile(script, name, 'exec')
            store = private / 'libexec/monet-store'
            self.assertEqual(files[store][0], helpers / 'monet-store')
            paired = p.PRIVATE / 'own-windows/libexec/monet-store'
            paired.parent.mkdir(parents=True)
            store.parent.mkdir(parents=True)
            store.symlink_to(paired)
            self.assertEqual(p.settings_plan(system, helpers)[store][0], helpers / 'monet-store')
            paired.touch()
            self.assertEqual(p.settings_plan(system, helpers)[store][0], paired)
            self.assertIn(private / library, files)
            self.assertEqual(files[private / 'libexec/monet-game-keys'][0],
                             (ROOT / 'linux/libexec/monet-game-keys').read_bytes())
            self.assertEqual(files[private / 'monet/release-notes.md'][0], (ROOT / 'RELEASE_NOTES.md').read_bytes())
            catalog = Path('locale/sv/LC_MESSAGES/monet.mo')
            self.assertEqual(files[private / catalog][0], (ROOT / 'linux/share' / catalog).read_bytes())
            # Settings and its base class must agree on deferred launch
            # requests, the private translations and the matching helper.
            self.assertEqual(files[private / 'libexec/monet-settings'],
                             ((ROOT / 'linux/launchers/monet-settings').read_bytes(), 0o755))
            for name in ('monet_settings.py', 'monet_games.py'):
                data, mode = files[private / 'libexec' / name]
                self.assertEqual(mode, 0o644)
                self.assertIn(f'DATADIR = "{private}"'.encode(), data)
                self.assertIn(f'LIBEXECDIR = "{private}/libexec"'.encode(), data)
                compile(data, name, 'exec')
            for name in ('GuidedRestore.qml', 'VpnControls.qml', 'PrinterControls.qml', 'SettingsModal.qml'):
                self.assertEqual(files[private / 'monet/settings-app' / name][0],
                                 (ROOT / 'linux/share/monet/settings-app' / name).read_bytes())
            helper = files[private / 'libexec/monet_quick.py'][0].decode()
            self.assertIn(str(system / 'icons/Monet/apps/scalable'), helper)
            self.assertIn(str(p.PRIVATE / 'own-windows/share/monet/store-app/fusion.py'), helper)
            notice = p.CONFIG / 'systemd/user/monet-secure-boot-result.service'
            cleanup = notice.with_name('monet-search-compact.service')
            backup = notice.parent / 'monet-backup.service.d/monet-preview.conf'
            command = [b'[Service]', b'ExecStart=', f'ExecStart="{private}/libexec/monet-quick" backup-auto'.encode()]
            self.assertIn(files[backup][0].splitlines(),
                          (command, [b'[Unit]', b'ConditionPathExists=%E/monet/backup.json', *command]))
            self.assertIn(private / 'monet/monet_runtime/backup_status.py', files)
            worker = private / 'monet/monet_runtime/search_index.py'
            self.assertIn(worker, files)
            self.assertIn(f'"{worker}" --run', files[cleanup][0].decode())
            self.assertIn(b'ConditionPathExists=%S/monet/compact-search-index', files[cleanup][0])
            self.assertIn(b'Before=kde-baloo.service', files[cleanup][0])
            self.assertIn(b'Type=notify', files[cleanup][0])
            prepare = cleanup.with_name('monet-search-prepare.service')
            self.assertIn(f'"{worker}" --prepare --refresh-once', files[prepare][0].decode())
            self.assertIn(b'Type=exec', files[prepare][0])
            self.assertIn(b'PartOf=graphical-session.target', files[prepare][0])
            self.assertIn(b'ConditionPathExists=%S/monet/compact-search-index', files[prepare][0])
            self.assertIn(b'IOSchedulingClass=idle', files[prepare][0])
            self.assertNotIn(b'WantedBy=', files[prepare][0])
            baloo = files[notice.parent / 'kde-baloo.service.d/monet-search.conf'][0].decode()
            self.assertIn('[Unit]\nWants=monet-search-compact.service', baloo)
            self.assertIn(f'[Service]\nExecStartPre=-/usr/bin/python3 -I -B "{worker}" --isolate', baloo)
            self.assertIn(b'ConditionPathExists=%S/monet/secure-boot-request.json', files[notice][0])
            self.assertIn(f'ExecStart="{private}/libexec/monet-quick" secure-boot-result'.encode(), files[notice][0])
            self.assertEqual(files[notice.parent / 'graphical-session.target.wants' / notice.name], (notice, None))
            self.assertNotIn(b'secure-boot-apply', files[notice][0])
            self.assertIn('DATADIR = "' + str(private) + '"', helper)
            self.assertIn('LIBEXECDIR = "' + str(helpers) + '"', helper)
            self.assertEqual(files[private / 'libexec/monet-security-status.py'],
                             ((ROOT / 'linux/libexec/monet-secure').read_bytes(), 0o644))
            self.assertIn('with_name("monet-security-status.py")', helper)
            self.assertIn('ok("pkexec", f"{LIBEXECDIR}/monet-secure"', helper)
            self.assertIn('f"{LIBEXECDIR}/monet-secure", "capabilities"', helper)
            # The deployed Files helper can predate the menu's direct AppImage handoff.
            files_tool = private / 'libexec/monet-files-tools'
            self.assertIn(str(files_tool), helper)
            self.assertNotIn('{LIBEXECDIR}/monet-files-tools', helper)
            self.assertIn(b'"install-appimage"', files[files_tool][0])
            self.assertIn(f'Exec="{helpers}/monet-quick" native-run ', helper)
            self.assertNotIn(f'Exec="{private}/libexec/monet-quick" native-run ', helper)
            self.assertNotIn(str(p.HELPERS / 'monet-files-tools'), helper)
            self.assertNotIn(str(p.BIN / 'monet-files'), helper)
            self.assertIn(str(private / 'libexec/monet-quick'), helper)
            for name in ('monet-resume', 'monet-browser-session', 'monet-files-session', 'monet-editor-session'):
                self.assertEqual(files[private / 'libexec' / name][0], (ROOT / 'linux/libexec' / name).read_bytes())
            self.assertEqual(files[private / 'monet/monet_files/navigation.py'][0],
                             (ROOT / 'linux/share/monet/monet_files/navigation.py').read_bytes())
            self.assertIn(str(private / 'libexec/monet-quick').encode(),
                          files[private / 'monet/settings-app/MixerModel.qml'][0])
            for path, (data, _) in files.items():
                if isinstance(data, bytes):
                    self.assertFalse(any(token in data for token in (b'@DATADIR@', b'@LIBEXECDIR@', b'@BINDIR@')), path)
            self.assertEqual(files[private / 'monet/existing-resource'][0], system / 'monet/existing-resource')
            self.assertEqual(files[p.HELPERS / 'monet-settings'][0], private / 'libexec/monet-settings')
            self.assertEqual(files[p.HELPERS / 'layout-editor/monet-settings'][0], private / 'libexec/monet-settings')
            self.assertFalse(any('plasmoids' in str(path) for path in files))
            # Apps has a Spotify icon, but this preview must not modify the client.
            self.assertEqual([path for path in files if 'spotify' in str(path)],
                             [private / 'monet/paintings/com.spotify.Client.png'])

    def test_window_placement_preview_pairs_the_scheduler_with_its_game_detector_and_reader(self):
        p = load('native_preview_placement', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p.DATA, p.CONFIG, p.HELPERS = root/'data', root/'config', root/'helpers'
            p.PRIVATE = p.DATA/'monet-desktop-preview'
            store = p.PRIVATE/'own-windows/share/monet/store-ui'
            store.mkdir(parents=True)
            (store/'fusion.py').touch()
            system, config = root/'system', root/'system-config'
            system.mkdir(); (config/'autostart').mkdir(parents=True)
            (system/'monet-quick').write_text('from pathlib import Path\ndef reader(): return Path(__file__).with_name("monet-resume")\n')
            (system/'monet-work').write_text('# installed work helper\n')
            (system/'monet-resume').write_text('# installed reader\n')
            (system/'monet-files-session').write_text('# installed files adapter\n')
            session = '#!/bin/sh\n"$LIBEXECDIR/monet-quick" trip-apps-again\n"$LIBEXECDIR/monet-quick" other-work\n'
            (system/'monet-session').write_text(session)
            (config/'autostart/monet-session.desktop').write_text(f'[Desktop Entry]\nExec={system}/monet-session\nOnlyShowIn=KDE;\n')
            files = p.window_placement_plan(system, config)
            self.assertEqual(files[store/'fusion.py'][0], (ROOT/'linux/share/monet/store-app/fusion.py').read_bytes())
            self.assertEqual(files[store/'fusion_panels.py'][0],
                             (ROOT/'linux/share/monet/store-app/fusion_panels.py').read_bytes())
            snap = Path('kwin/scripts/monet-snap/contents/ui/main.qml')
            self.assertEqual(files[p.DATA/snap][0], (ROOT/'linux/share'/snap).read_bytes())
            helpers = p.HELPERS/'window-placement'
            for name in ('monet-rest', 'monet-work'):
                self.assertEqual(files[helpers/name], (p.render(ROOT/'linux/libexec'/name), 0o755))
            self.assertIn(str(p.PRIVATE/'own-windows/share/monet/store-app/fusion.py').encode(),
                          files[helpers/'monet-work'][0])
            self.assertIn(str(p.PRIVATE/'own-windows/share/monet/store-app/fusion.py').encode(),
                          files[helpers/'monet_quick.py'][0])
            self.assertIsInstance(files[helpers/'monet-quick'][0], bytes)
            self.assertIn(b'confirm_browser_return(', files[helpers/'monet_quick.py'][0])
            self.assertIn(str(system).encode(), files[helpers/'monet_quick.py'][0])
            # A standalone refresh must work before the OS ships the module.
            helpers.mkdir(parents=True)
            for name in ('monet-quick', 'monet_quick.py', 'monet_settings_reads.py'):
                (helpers/name).write_bytes(files[helpers/name][0])
            (p.CONFIG/'monet').mkdir(parents=True)
            (p.CONFIG/'monet/light').write_text('smoke\n')
            result = subprocess.check_output(
                [sys.executable, '-I', '-B', str(helpers/'monet-quick'), 'status', 'light'],
                env=dict(os.environ, XDG_CONFIG_HOME=str(p.CONFIG)), timeout=10)
            self.assertEqual(json.loads(result), {'light': 'smoke'})
            self.assertEqual(files[helpers/'monet-files-session'], ((ROOT/'linux/libexec/monet-files-session').read_bytes(), 0o755))
            self.assertEqual(files[helpers/'monet-editor-session'], ((ROOT/'linux/libexec/monet-editor-session').read_bytes(), 0o755))
            self.assertEqual(files[helpers/'monet-resume'][0], (ROOT/'linux/libexec/monet-resume').read_bytes())
            self.assertEqual(files[helpers/'monet-browser-session'][0], (ROOT/'linux/libexec/monet-browser-session').read_bytes())
            installed_session = files[helpers/'monet-session'][0].decode()
            self.assertIn(f'"{helpers}/monet-quick" trip-apps-again', installed_session)
            self.assertIn('"$LIBEXECDIR/monet-quick" other-work', installed_session)
            self.assertEqual((system/'monet-session').read_text(), session)
            (p.CONFIG/'autostart').mkdir(parents=True)
            (p.CONFIG/'autostart/monet-session.desktop').write_text('[Desktop Entry]\nExec=/custom/session\n')
            with self.assertRaises(ValueError): p.window_placement_plan(system, config)

    def test_window_shadow_preview_does_not_change_window_preferences(self):
        p = load('native_preview_window_frames', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            p.DATA = Path(tmp) / 'data'
            files = p.window_frames_plan()
            self.assertEqual({f.name for f in files}, {'decoration.svg', 'MonetBarerc', 'metadata.desktop'})
            self.assertTrue(all(f.parent == p.DATA / 'aurorae/themes/MonetBare' for f in files))
            for target, (data, mode) in files.items():
                self.assertEqual(mode, 0o644)
                self.assertEqual(data, (ROOT / 'linux/share/aurorae/themes/MonetBare' / target.name).read_bytes())

    def test_editor_preview_delivers_shared_editor_and_preserves_other_shell_files(self):
        p = load('native_preview_editor', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p.DATA=root/'data'; p.PRIVATE=root/'private'; p.HELPERS=root/'helpers'
            system=root/'system'
            shell=system/'plasma/shells/org.kde.plasma.desktop'
            (shell/'contents/configuration').mkdir(parents=True)
            (shell/'metadata.json').write_text('{}')
            (shell/'contents/configuration/PanelConfiguration.qml').write_text('native fallback')
            (shell/'contents/configuration/Unrelated.qml').write_text('preserved')
            (system/'monet/settings-app').mkdir(parents=True)
            (system/'monet/settings-app/MonetSettings.qml').write_text('installed settings')
            (system/'applications').mkdir()
            (system/'applications/monet-settings.desktop').write_text('[Desktop Entry]\nExec=/usr/libexec/monet-settings\n')
            for name in ('monet', 'monet-matte', 'monet-solid'):
                theme=system/'plasma/desktoptheme'/name
                (theme/'widgets').mkdir(parents=True)
                (theme/'metadata.json').write_text('{}')
                (theme/'widgets/panel-background.svg').write_text('installed panel')
            # A locally adjusted theme must survive an editor-only update.
            personal=p.DATA/'plasma/desktoptheme/monet'
            (personal/'widgets').mkdir(parents=True)
            (personal/'metadata.json').write_text('{"personal":true}')
            (personal/'widgets/panel-background.svg').write_text('personal panel')
            files=p.editor_plan(system)
            # Installing the editor after Settings (or the other way round)
            # must not point the menu or old launchers at older OS pages.
            settings=p.settings_plan(system)
            for combined in ({**settings, **files}, {**files, **settings}):
                destination=p.PRIVATE/'settings-preview'
                self.assertEqual(combined[p.HELPERS/'layout-editor/monet-settings'][0], destination/'libexec/monet-settings')
                self.assertIn(str(destination/'libexec/monet-settings').encode(), combined[p.DATA/'applications/monet-settings.desktop'][0])
                for name in ('SettingsNotifications.qml', 'NotificationPlacement.qml', 'GuidedRestore.qml', 'PrinterControls.qml'):
                    self.assertEqual(combined[destination/'monet/settings-app'/name][0], (ROOT/'linux/share/monet/settings-app'/name).read_bytes())
            config=p.DATA/'plasma/shells/org.kde.plasma.desktop/contents/configuration'
            self.assertEqual(files[config/'Unrelated.qml'][0],b'preserved')
            self.assertEqual(files[config/'KdePanelConfiguration.qml'][0],b'native fallback')
            self.assertIn(p.PRIVATE/'editor/monet/panel/NotchEditor.qml',files)
            self.assertIn(p.PRIVATE/'editor/monet/panel/ResizeGrip.qml',files)
            self.assertIn(p.PRIVATE/'editor/monet/panel/EditorWindowPlacement.qml',files)
            for name in ('EditorWindows.js','EditorHost.qml','EditorAppWindow.qml','PanelEditorWindow.qml','WidgetEditorWindow.qml','WindowControls.qml'):
                self.assertIn(p.PRIVATE/'editor/monet/panel'/name,files)
            self.assertIn(p.HELPERS/'layout-editor/monet-editor-window',files)
            self.assertEqual(files[p.PRIVATE/'editor/monet/window-buttons'][0], system/'monet/window-buttons')
            self.assertEqual(files[config.parent/'views/MonetDesktopEditMode.qml'][0],
                (ROOT/'linux/share/monet/editmode/MonetDesktopEditMode.qml').read_bytes())
            self.assertEqual(files[config.parent/'explorer/WidgetExplorer.qml'][0],
                (ROOT/'linux/share/monet/explorer/WidgetExplorer.qml').read_bytes().replace(b'@DATADIR@', str(p.PRIVATE/'editor').encode()))
            self.assertIn(b'widgetGalleryTitleDrag',files[config.parent/'explorer/MonetWidgetExplorer.qml'][0])
            self.assertEqual(files[personal/'widgets/panel-background.svg'][0], b'personal panel')
            for name in ('monet', 'monet-matte', 'monet-solid'):
                theme=Path('plasma/desktoptheme')/name
                self.assertEqual(files[p.DATA/theme/'widgets/margins-highlight.svg'][0],
                    (ROOT/'linux/share'/theme/'widgets/margins-highlight.svg').read_bytes())
            self.assertIn(p.DATA/'plasma/packages/org.kde.paneltoolbox/contents/ui/main.qml',files)
            self.assertEqual(files[p.HELPERS/'layout-editor/monet-quick'],
                             ((ROOT/'linux/launchers/monet-quick').read_bytes(), 0o755))
            helper=files[p.HELPERS/'layout-editor/monet_quick.py'][0].decode()
            self.assertIn(str(p.PRIVATE/'editor/monet/panel-notch.js'),helper)
            for name in ('MonetSettings.qml', 'SettingsUpdates.qml', 'SettingsAbout.qml',
                         'SettingsControls.qml', 'SettingsGames.qml', 'SettingsPower.qml'):
                self.assertEqual(files[p.PRIVATE/'editor/monet/settings-app'/name][0],
                                 (ROOT/'linux/share/monet/settings-app'/name).read_bytes())
            self.assertNotIn('package = notch_package()',helper)
            self.assertIn(str(p.PRIVATE/'editor/monet/panel/panel_items.py'),helper)
            self.assertIn(p.PRIVATE/'editor/monet/panel-items.js',files)
            for name in ('quick','sound','battery','wifi','bluetooth','brightness','nightlight','quiet'):
                applet=p.DATA/('plasma/plasmoids/org.monet.'+name)
                self.assertIn(applet/'contents/config/main.xml',files)
                self.assertIn(applet/'contents/ui/PanelCustomizeAction.qml',files)
                main=files[applet/'contents/ui/main.qml'][0]
                self.assertIn(b'PlasmoidItem {',main)
                self.assertNotIn(b'@LIBEXECDIR@',main)
            self.assertEqual(files[p.PRIVATE/'editor/monet/monet_runtime'][0],system/'monet/monet_runtime')
            self.assertFalse(any(f.is_relative_to(system) for f in files))
            self.assertFalse(any(f.suffix in {'.qmlc','.jsc'} for f in files))

    def setUp(self):
        self.runtime = load('native_preview_runtime_test', 'native-preview-runtime.py')
        self.plan = load('native_preview_plan_test', 'desktop-preview-native.py')

    def fixture(self, root):
        library, payload = root / 'library', root / 'plugin'
        library.write_bytes(b'original runtime'); payload.write_bytes(b'native plugin')
        return {'runtime': {str(library): self.runtime.identity(library)},
                'files': {str(payload): hashlib.sha256(payload.read_bytes()).hexdigest()},
                'qml': str(root / 'qml'), 'executable': str(payload)}, library, payload

    def test_changed_library_and_plugin_both_disable_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            component, library, payload = self.fixture(Path(tmp))
            self.assertTrue(self.runtime.valid(component))
            original = library.stat()
            library.write_bytes(b'altered! runtime')
            os.utime(library, ns=(original.st_atime_ns, original.st_mtime_ns))
            self.assertFalse(self.runtime.valid(component))
            component['runtime'][str(library)] = self.runtime.identity(library)
            self.assertTrue(self.runtime.valid(component))
            payload.write_bytes(b'broken plugin')
            self.assertFalse(self.runtime.valid(component))
            self.assertFalse(self.runtime.valid({'runtime': {}, 'files': {}}))

    def test_invalid_inherited_module_paths_are_removed_independently(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); good, _, _ = self.fixture(root)
            bad = dict(good, files={str(root / 'missing'): 'a' * 64}, qml=str(root / 'bad-qml'), plugins=str(root / 'bad-plugins'))
            manifest = {'schema': 1, 'components': {'good': good, 'bad': bad}}
            inherited = {key: bad['qml'] + ':/custom' for key in ('QML_IMPORT_PATH', 'QML2_IMPORT_PATH')}
            inherited['QT_PLUGIN_PATH'] = bad['plugins'] + ':/custom-plugins'
            with patch.object(self.runtime, 'read', return_value=manifest), patch.dict(os.environ, inherited, clear=True):
                self.runtime.prepare()
                for name in ('QML_IMPORT_PATH', 'QML2_IMPORT_PATH'):
                    self.assertEqual(os.environ[name], good['qml'] + ':/custom')
                self.assertEqual(os.environ['QT_PLUGIN_PATH'], '/custom-plugins')
            self.runtime._prepared = False
            with patch.object(self.runtime, 'read', return_value={'schema': 1, 'components': {'bad': bad}}), \
                    patch.dict(os.environ, {'QML_IMPORT_PATH': bad['qml'], 'QT_PLUGIN_PATH': bad['plugins']}, clear=True):
                self.runtime.prepare()
                self.assertNotIn('QML_IMPORT_PATH', os.environ)
                self.assertNotIn('QT_PLUGIN_PATH', os.environ)

    def test_changed_runtime_launches_system_app_with_original_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            component, library, _ = self.fixture(Path(tmp)); library.unlink()
            component['libraries'] = str(Path(tmp) / 'private-libraries')
            data = {'schema': 1, 'components': {'dolphin': component}}
            with patch.object(self.runtime, 'read', return_value=data), \
                    patch.dict(os.environ, LD_LIBRARY_PATH=component['libraries'] + ':/custom-libraries'), \
                    patch.object(self.runtime.os, 'execv', side_effect=SystemExit) as execute:
                with self.assertRaises(SystemExit): self.runtime.launch('dolphin', '/usr/bin/dolphin', ['--new-window', '/tmp/a b'])
                execute.assert_called_once_with('/usr/bin/dolphin', ['dolphin', '--new-window', '/tmp/a b'])
                self.assertEqual(os.environ['LD_LIBRARY_PATH'], '/custom-libraries')

    def test_unavailable_preview_retries_system_app_with_clean_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            component, _, payload = self.fixture(Path(tmp))
            component.update(plugins='/preview/plugins', libraries='/preview/lib')
            data = {'schema': 1, 'components': {'dolphin': component}}
            custom = {'LD_LIBRARY_PATH': '/custom-lib', 'QT_PLUGIN_PATH': '/custom-plugins',
                      'QML_IMPORT_PATH': '/custom-qml', 'QML2_IMPORT_PATH': '/custom-qml2'}
            argv = ['dolphin', '--new-window', '/tmp/a b']
            with patch.object(self.runtime, 'read', return_value=data) as read, \
                    patch.dict(os.environ, custom, clear=True), \
                    patch.object(self.runtime.os, 'execv', side_effect=[PermissionError(), SystemExit]) as execute:
                with self.assertRaises(SystemExit):
                    self.runtime.launch('dolphin', '/usr/bin/dolphin', argv[1:])
                read.assert_called_once_with()
                self.assertEqual(execute.call_args_list, [unittest.mock.call(str(payload), argv),
                                                        unittest.mock.call('/usr/bin/dolphin', argv)])
                self.assertEqual(dict(os.environ), custom)

    def test_broken_launch_records_cannot_replace_the_system_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            component, _, _ = self.fixture(Path(tmp))
            component.pop('qml')
            missing = component.copy()
            del missing['executable']
            for record in (missing, None, dict(component, executable=None), dict(component, qml={'bad': True}),
                           dict(component, executable='/unlisted'), dict(component, libraries='relative')):
                data = {'schema': 1, 'components': {'dolphin': record}}
                with self.subTest(record=record), patch.object(self.runtime, 'read', return_value=data), \
                        patch.dict(os.environ, {}, clear=True), \
                        patch.object(self.runtime.os, 'execv', side_effect=SystemExit) as execute:
                    with self.assertRaises(SystemExit):
                        self.runtime.launch('dolphin', '/usr/bin/dolphin', [])
                    execute.assert_called_once_with('/usr/bin/dolphin', ['dolphin'])
                    self.assertFalse(os.environ)

    def test_matching_system_dialogs_avoid_restart_and_clean_inherited_preview_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            component, _, _ = self.fixture(Path(tmp))
            component.pop('qml')
            preview = str(Path(tmp) / 'dialogs')
            portal = '/usr/libexec/xdg-desktop-portal-kde'
            component.update(libraries=preview, executable=portal, system_default=True)
            data = {'schema': 1, 'components': {'file-dialogs': component}}
            custom = {'LD_LIBRARY_PATH': '/custom'}
            with patch.object(self.runtime, 'read', return_value=data), \
                    patch.dict(os.environ, custom, clear=True), \
                    patch.object(self.runtime, 'valid', wraps=self.runtime.valid) as check, \
                    patch.object(self.runtime.os, 'execv') as execute:
                self.runtime.prepare_process()
                execute.assert_not_called()
                check.assert_not_called()
                self.assertEqual(dict(os.environ), custom)
                os.environ['LD_LIBRARY_PATH'] = preview + ':/custom'
                execute.side_effect = SystemExit
                with self.assertRaises(SystemExit):
                    self.runtime.launch('file-dialogs', portal, ['--replace'])
                execute.assert_called_once_with(portal, ['file-dialogs', '--replace'])
                self.assertEqual(dict(os.environ), custom)
                check.assert_not_called()
                # A different bundle still needs the validated private library.
                component['system_default'] = False
                self.assertTrue(self.runtime.prepare(data=data)['file-dialogs'])
                check.assert_called_once_with(component)
                self.assertEqual(os.environ['LD_LIBRARY_PATH'], preview + ':/custom')

    def test_dialog_library_aliases_share_a_hash_only_within_one_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            component, _, payload = self.fixture(Path(tmp))
            alias = Path(tmp) / 'soname'
            alias.symlink_to(payload)
            component['files'][str(alias)] = component['files'][str(payload)]
            component['executable'] = '/usr/bin/portal'
            data = {'schema': 1, 'components': {'file-dialogs': component}}
            with patch.object(self.runtime, 'read', return_value=data), patch.dict(os.environ, {}, clear=True), \
                    patch.object(hashlib, 'file_digest', wraps=hashlib.file_digest) as digest, \
                    patch.object(self.runtime.os, 'execv', side_effect=SystemExit):
                with self.assertRaises(SystemExit):
                    self.runtime.launch('file-dialogs', '/usr/bin/portal', [])
                self.assertEqual(digest.call_count, 1)
                component['files'][str(alias)] = '0' * 64
                self.assertFalse(self.runtime.valid(component))
                self.assertEqual(digest.call_count, 2)

    def test_pipe_as_preview_file_does_not_block_startup(self):
        with tempfile.TemporaryDirectory() as tmp:
            component, _, payload = self.fixture(Path(tmp))
            payload.unlink()
            os.mkfifo(payload)
            probe = (f'import runpy; r = runpy.run_path({self.runtime.__file__!r}); '
                     f'r["read"].__globals__["MANIFEST"] = {str(payload)!r}; '
                     f'assert not r["read"]()["components"] and not r["valid"]({component!r})')
            subprocess.run([sys.executable, '-c', probe], timeout=4, check=True)

    def test_files_unit_changes_only_reload_a_live_user_manager(self):
        p = load('files_reload_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_RUNTIME_DIR=tmp), \
                socket.socket(socket.AF_UNIX) as manager, patch.object(p.subprocess, 'run') as run:
            p.CONFIG = Path(tmp) / 'config'
            before = p.user_unit_state()
            dropin = p.CONFIG / 'systemd/user/plasma-dolphin.service.d/monet-native.conf'
            dropin.parent.mkdir(parents=True)
            dropin.write_text('[Service]')
            p.reload_user_units(before)
            endpoint = Path(tmp) / 'systemd/private'
            endpoint.parent.mkdir()
            manager.bind(str(endpoint))
            p.reload_user_units(p.user_unit_state())
            run.assert_not_called()
            p.reload_user_units(before)
            run.assert_called_once_with(['systemctl', '--user', 'daemon-reload'], check=True)
            run.side_effect = subprocess.CalledProcessError(1, 'systemctl')
            with self.assertRaises(subprocess.CalledProcessError):
                p.reload_user_units(before)

    def test_launcher_dropin_is_detected_on_install_and_restore(self):
        p = load('shell_reload_preview', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            p.CONFIG = Path(tmp) / 'config'
            before = p.user_unit_state()
            dropin = p.CONFIG / 'systemd/user/plasma-plasmashell.service.d/monet-native.conf'
            dropin.parent.mkdir(parents=True)
            dropin.write_text('[Service]')
            self.assertNotEqual(p.user_unit_state(), before)
            dropin.unlink()
            self.assertEqual(p.user_unit_state(), before)

    def test_corrupt_manifest_has_no_preview_components(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'native.json'
            with patch.object(self.runtime, 'MANIFEST', path):
                for text in ('not json', '[]', '{}', '{"schema":1,"components":[]}'):
                    path.write_text(text)
                    self.assertEqual(self.runtime.read()['components'], {})

    def test_archive_plugin_is_scoped_to_guarded_archives_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); component, _, payload = self.fixture(root)
            component.pop('qml')
            component.update(plugins=str(root/'ark-plugins'), executable=str(payload))
            data = {'schema':1, 'components':{'ark':component}}
            with patch.object(self.runtime, 'read', return_value=data), patch.dict(os.environ, {}, clear=True):
                self.runtime.prepare(include_dock=True)
                self.assertNotIn('QT_PLUGIN_PATH', os.environ)
                with patch.object(self.runtime.os, 'execv', side_effect=SystemExit):
                    with self.assertRaises(SystemExit): self.runtime.launch('ark', '/usr/bin/ark', [])
                self.assertEqual(os.environ['QT_PLUGIN_PATH'], component['plugins'])

    def test_app_preparation_checks_only_modules_it_can_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            component, _, _ = self.fixture(Path(tmp))
            dock = dict(component, qml='', plugins='/private/dock')
            executable = dict(component, qml='', executable='/private/dolphin')
            notifications = dict(component, qml='', plugins='/private/notifications')
            data = {'schema': 1, 'components': {'qml': component, 'dock': dock, 'notifications': notifications, 'dolphin': executable}}
            with patch.object(self.runtime, 'read', return_value=data), patch.object(self.runtime, 'valid', return_value=True) as verify, \
                    patch.dict(os.environ, {}, clear=True):
                self.runtime.prepare()
                self.assertEqual(verify.call_args_list, [unittest.mock.call(component)])
                self.assertNotIn('QT_PLUGIN_PATH', os.environ)
                verify.reset_mock(); self.runtime.prepare(include_dock=True)
                self.assertEqual(verify.call_args_list, [unittest.mock.call(component), unittest.mock.call(dock), unittest.mock.call(notifications)])
                self.assertEqual(os.environ['QT_PLUGIN_PATH'], '/private/dock:/private/notifications')

    def test_shell_keeps_older_guarded_dock_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            launcher = Path(tmp)/'preview.py'; launcher.write_text('# verified dock launcher')
            with patch.object(self.runtime, 'prepare') as prepare, \
                    patch.object(self.runtime, 'read', return_value={'legacy_dock':str(launcher)}), \
                    patch.object(self.runtime.os, 'execv', side_effect=SystemExit) as execute:
                with self.assertRaises(SystemExit): self.runtime.launch_shell()
                prepare.assert_called_once_with(include_dock=True)
                execute.assert_called_once_with(self.runtime.sys.executable,[self.runtime.sys.executable,str(launcher)])

    def test_bundle_validation_does_not_accept_mutated_corresponding_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); payload = root / 'source.tar.xz'; payload.write_bytes(b'source')
            manifest = {'files': {'source.tar.xz': self.plan.digest(payload)}}
            (root / 'runtime.json').write_text(json.dumps(manifest))
            class Bundle:
                def verify(self, value): self.manifest = value
            bundle = Bundle()
            self.plan.checked(root, bundle, ['source.tar.xz'])
            payload.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Damaged'): self.plan.checked(root, bundle, ['source.tar.xz'])
            with self.assertRaisesRegex(ValueError, 'Incomplete'): self.plan.checked(root, bundle, ['source.tar.xz', 'plugin'])

    def test_bootstrap_preserves_future_imports_and_runs_once_without_helpers(self):
        source = b'#!/usr/bin/python3\n"""Description."""\nfrom __future__ import annotations\nvalue = 3\n'
        result = self.plan.bootstrap(source)
        compile(result, '<preview>', 'exec')
        self.assertLess(result.index(b'from __future__'), result.index(b'import monet_native_preview'))
        self.assertLess(result.index(b'monet_native_preview.prepare()'), result.index(b'value = 3'))

    def test_installation_restore_preserves_new_personal_edits(self):
        p = load('native_preview_install_test', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp); p.STATE = root / 'state'
            p.DATA = root
            executable, config = root / 'executable', root / 'config'
            executable.write_text('old app'); config.write_text('personal choice')
            p.apply({executable: (b'new app', 0o755), config: (b'preview config', 0o600)})
            receipt = next((p.STATE / 'monet/desktop-preview').glob('*/receipt.json'))
            config.write_text('later personal choice')
            p.restore(receipt)
            self.assertEqual(executable.read_text(), 'old app')
            self.assertEqual(config.read_text(), 'later personal choice')

    def test_source_update_removes_stale_adjacent_bytecode_and_restores_both(self):
        p = load('native_preview_qml_cache', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp); p.STATE = root / 'state'
            source, cache = root / 'Scratchpad.qml', root / 'Scratchpad.qmlc'
            source.write_bytes(b'old editor'); cache.write_bytes(b'compiled old editor')
            # A copied package can contain stale bytecode even alongside new source.
            p.apply({source: (b'new editor', 0o644), cache: (b'compiled old editor', 0o644)})
            self.assertEqual(source.read_bytes(), b'new editor')
            self.assertFalse(cache.exists())
            receipt = next((p.STATE / 'monet/desktop-preview').glob('*/receipt.json'))
            p.restore(receipt)
            self.assertEqual(source.read_bytes(), b'old editor')
            self.assertEqual(cache.read_bytes(), b'compiled old editor')

    def test_notch_preview_uses_source_and_preserves_installed_shared_components(self):
        p = load('native_preview_notch_plan', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); p.DATA = root / 'data'; p.PRIVATE = root / 'private'; p.HELPERS = root / 'helpers'
            package = Path('plasma/plasmoids/org.monet.notch')
            installed = root / 'system' / package
            (installed / 'contents/ui').mkdir(parents=True)
            (installed / 'metadata.json').write_text('{}')
            (installed / 'contents/ui/Scratchpad.qmlc').write_bytes(b'old bytecode')
            (installed / 'contents/ui/VolumeMixer.qml').write_text('shared mixer')
            files = p.notch_plan(root / 'system')
            self.assertIn(p.DATA / package / 'contents/ui/CalendarNote.qml', files)
            self.assertIn(b'SetEnabled', files[p.PRIVATE / 'monet/monet_runtime/keep_awake.py'][0])
            service = p.HELPERS / 'monet-keep-awake'
            self.assertIn(str(p.PRIVATE).encode(), files[service][0])
            for unit in (p.CONFIG / 'systemd/user/monet-keep-awake.service',
                         p.DATA / 'dbus-1/services/org.monet.KeepAwake.service'):
                self.assertIn(str(service).encode(), files[unit][0])
            for name in ('NotchEditor.qml', 'NotchDesktopEdit.qml', 'NotchPagePreview.qml', 'PanelItemDragArea.qml'):
                self.assertEqual(files[p.PRIVATE/'notch/panel'/name][0],
                                 (ROOT/'linux/share/monet/panel'/name).read_bytes())
            self.assertFalse(any(path.suffix in {'.qmlc', '.jsc'} for path in files))
            self.assertEqual(files[p.DATA / package / 'contents/ui/VolumeMixer.qml'][0], b'shared mixer')
            self.assertIn(b'scratchpadTabs', files[p.DATA / package / 'contents/ui/Scratchpad.qml'][0])
            self.assertIn(str(p.PRIVATE / 'notch/utilities/agent_history.py').encode(), files[p.DATA / package / 'contents/ui/AgentHistory.qml'][0])
            self.assertIn(str(p.PRIVATE / 'notch/utilities/actions.py').encode(), files[p.DATA / package / 'contents/ui/ToolDirectory.qml'][0])
            self.assertIn(p.PRIVATE/'notch/utilities/notch_live_preview.py', files)
            self.assertIn(p.DATA/package/'contents/ui/NotchLivePreview.qml', files)
            self.assertIn(p.DATA/package/'contents/ui/ResizeGrip.qml', files)
            self.assertIn(p.DATA/package/'contents/ui/GraphicsPolicy.qml', files)
            for name in ('actions.py', 'links.py'):
                target = p.PRIVATE / 'notch/utilities' / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(files[target][0])
            catalog = json.loads(subprocess.check_output([sys.executable, str(p.PRIVATE / 'notch/utilities/actions.py')], text=True))
            inline = {row['key'] for row in catalog['rows'] if not row['immediate']}
            self.assertTrue({'emoji', 'record', 'plain', 'clean', 'snippets'} <= inline)
            self.assertIn(p.PRIVATE / 'notch/utilities/agent_pricing.py', files)
            self.assertIn(p.DATA / 'applications/monet-notch-settings.desktop', files)
            self.assertIn(p.PRIVATE / 'notch/utilities/favorites_wheel.py', files)
            radial = files[p.DATA / 'applications/org.monet.NotchRadial.desktop'][0]
            self.assertIn((str(p.HELPERS / 'monet-notch-utilities') + ' radial').encode(), radial)
            self.assertIn(b'X-KDE-Shortcuts=Ctrl+Shift+Space', radial)
            self.assertIn(str(p.HELPERS / 'monet-notch-utilities').encode(), files[p.DATA / 'applications/monet-notch-settings.desktop'][0])
            self.assertIn(str(root / 'system/monet/utilities').encode(), files[p.PRIVATE / 'notch/utilities/window.py'][0])
            self.assertIn(str(p.HELPERS / 'monet-notch-layout').encode(), files[p.PRIVATE / 'notch/utilities/notch_settings.py'][0])
            self.assertIn(str(p.PRIVATE / 'settings-preview/libexec/monet-quick').encode(),
                          files[p.PRIVATE / 'notch/utilities/compact_system.py'][0])
            self.assertIn(str(p.PRIVATE / 'notch/panel-notch.js').encode(), files[p.HELPERS / 'monet-notch-layout'][0])
            self.assertIn(p.PRIVATE / 'notch/panel/NotchEditor.qml', files)
            self.assertTrue({'text-tools', 'color-tools', 'display', 'sound', 'screenshot', 'color', 'ocr', 'watch'} <= inline)
            self.assertFalse({'files','homebrew','store'} & {row['key'] for row in catalog['rows']})
            for module in ('tool_pages.py', 'compact_capture.py', 'compact_system.py', 'inline_dialogs.py',
                           'notch_settings_style.py', 'capture.py', 'watch.py'):
                self.assertIn(p.PRIVATE / 'notch/utilities' / module,files)
            self.assertFalse(any(path.is_relative_to(root / 'system') for path in files))

    def test_installer_menu_pairs_the_preview_commands_and_preserves_a_personal_menu(self):
        p = load('native_preview_installer_menu', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            p.DATA = Path(tmp) / 'local data'
            launcher = p.DATA / 'preview helpers/monet-store'
            target = p.DATA / 'kio/servicemenus/monet-windows-program.desktop'
            data, mode = p.store_installers(launcher)[target]
            self.assertEqual(mode, 0o755)
            self.assertIn(f'Exec="{launcher}" --windows-options %f', data.decode())
            self.assertIn(f'Exec="{launcher.parent / "monet-quick"}" program-here %f', data.decode())
            target.parent.mkdir(parents=True)
            target.write_bytes(data)
            self.assertIn(target, p.store_installers(launcher))
            target.write_text("Personal action")
            self.assertNotIn(target, p.store_installers(launcher))

    def test_service_menu_mode_only_update_is_installed_and_reversible(self):
        p = load('native_preview_mode_test', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp); p.STATE = root / 'state'; p.DATA = root
            target = root / 'menu.desktop'; target.write_bytes(b'unchanged entry'); target.chmod(0o644)
            p.apply({target: (target.read_bytes(), 0o755)})
            receipt = next((p.STATE / 'monet/desktop-preview').glob('*/receipt.json'))
            self.assertEqual(len(json.loads(receipt.read_text())['files']), 1)
            self.assertEqual(target.stat().st_mode & 0o777, 0o755)
            changes, kept = p.retirement_plan()
            self.assertIn(target, changes)
            self.assertEqual(changes[target][1].stat().st_mode & 0o777, 0o644)
            p.restore(receipt)
            self.assertEqual(target.stat().st_mode & 0o777, 0o644)
            self.assertEqual(target.read_bytes(), b'unchanged entry')

    def test_restore_keeps_later_personal_permission_edits(self):
        p = load('native_preview_mode_conflict_test', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp); p.STATE = root / 'state'; p.DATA = root
            target = root / 'menu.desktop'; target.write_bytes(b'unchanged entry'); target.chmod(0o644)
            p.apply({target: (target.read_bytes(), 0o755)})
            receipt = next((p.STATE / 'monet/desktop-preview').glob('*/receipt.json'))
            target.chmod(0o700)
            changes, kept = p.retirement_plan()
            self.assertNotIn(target, changes); self.assertIn(str(target), map(str, kept))
            p.restore(receipt)
            self.assertEqual(target.stat().st_mode & 0o777, 0o700)

    def test_launcher_retirement_removes_dbus_activation_but_keeps_running_payload(self):
        p = load('native_preview_dbus_retirement', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp); p.STATE = root / 'state'; p.BIN = root / 'bin'
            p.DATA = root / 'data'; p.CONFIG = root / 'config'; p.HELPERS = root / 'helpers'
            launcher = p.BIN / 'monet-logout'
            service = p.DATA / 'dbus-1/services/org.kde.LogoutPrompt.service'
            payload = p.HELPERS / 'logout/greeter'
            personal = p.DATA / 'dbus-1/services/org.example.Personal.service'
            p.apply({launcher: (b'preview wrapper', 0o755),
                     service: (f'[D-BUS Service]\nName=org.kde.LogoutPrompt\nExec={launcher}\n'.encode(), 0o644),
                     payload: (b'running native payload', 0o755)})
            personal.write_text('personal service')
            p.retire(True, launchers_only=True)
            self.assertFalse(launcher.exists())
            self.assertFalse(service.exists())
            self.assertEqual(payload.read_bytes(), b'running native payload')
            self.assertEqual(personal.read_text(), 'personal service')

    def test_retirement_leaves_runtime_caches_alone_after_mixed_preview(self):
        p = load('native_preview_runtime_cache', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            p.STATE = root / 'state'
            p.BIN = root / 'bin'
            launcher = p.BIN / 'monet-files'
            caches = [root / '.cache/monet/windows-usb/ready', root / 'new-cache/ibus/bus/registry',
                      root / 'new-cache/ibus/bus/registry.monet']
            caches[0].parent.mkdir(parents=True)
            caches[0].write_bytes(b'stale download')
            p.apply({launcher: (b'preview', 0o755), **{path: (b'current', 0o600) for path in caches}})
            with patch.dict(os.environ, HOME=tmp, XDG_CACHE_HOME=str(root / 'new-cache')):
                self.assertEqual(set(p.recorded_previews()), {launcher})
                p.retire(True)
            self.assertFalse(launcher.exists())
            for path in caches:
                self.assertEqual(path.read_bytes(), b'current')

    def test_retirement_still_rejects_unmanaged_paths_and_parent_traversal(self):
        p = load('native_preview_receipt_scope', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp):
            root = Path(tmp)
            p.STATE = root / 'state'
            p.BIN = root / 'bin'
            receipt = p.STATE / 'monet/desktop-preview/20261227/receipt.json'
            receipt.parent.mkdir(parents=True)
            for path, backup in [(root / '.cache/ibus/bus/other', '0'),
                                 (p.BIN / '../outside', '0'), (p.BIN / 'monet-files', '../outside')]:
                receipt.write_text(json.dumps({'files': [{'path': str(path), 'backup': backup}]}))
                with self.subTest(path=path, backup=backup), self.assertRaises(ValueError):
                    p.recorded_previews()

    def test_retirement_preserves_changed_entry_types_and_skips_redirected_parents(self):
        p = load('native_preview_changed_type', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            p.STATE = root / 'state'
            p.DATA = root / 'data'
            old_link = p.DATA / 'monet_files'
            redirected = p.DATA / 'previous' / 'app'
            normal = p.DATA / 'current'
            p.apply({old_link: (p.DATA / 'files', 0o755), normal: (b'managed', 0o644),
                     redirected: (b'unchanged', 0o644)})
            old_link.unlink()
            old_link.mkdir()
            personal = old_link / 'personal'
            personal.write_text('keep')
            redirected.parent.rename(root / 'elsewhere')
            redirected.parent.symlink_to(root / 'elsewhere', target_is_directory=True)
            changes, kept = p.retirement_plan()
            self.assertEqual(set(changes), {normal})
            self.assertEqual(set(kept), {str(old_link), str(redirected)})
            p.retire(True)
            self.assertFalse(normal.exists())
            self.assertEqual(personal.read_text(), 'keep')
            self.assertEqual(redirected.read_bytes(), b'unchanged')

    def test_retirement_unwinds_legacy_binary_but_preserves_seeded_preferences(self):
        p = load('native_preview_legacy_test', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); p.STATE = root / 'state'; p.BIN = root / 'bin'; p.CONFIG = root / 'config'
            p.DATA = root / 'data'; p.HELPERS = root / 'helpers'
            binary = p.BIN / 'dolphin'; binary.parent.mkdir(); binary.write_text('latest preview')
            choice = p.CONFIG / 'user-dirs.dirs'; choice.parent.mkdir(); choice.write_text('chosen Desktop')
            legacy = p.STATE / 'monet/local-test-install/20261105/receipt.json'; legacy.parent.mkdir(parents=True)
            (legacy.parent / '0').write_text('system wrapper')
            legacy.write_text(json.dumps({'files': [
                {'path': str(binary), 'before': p.digest(legacy.parent / '0'), 'after': hashlib.sha256(b'first preview').hexdigest(), 'backup': '0'},
                {'path': str(choice), 'before': None, 'after': p.digest(choice), 'backup': 'config-0'}]}))
            latest = p.STATE / 'monet/desktop-preview/20261106/receipt.json'; latest.parent.mkdir(parents=True)
            (latest.parent / '0').write_text('first preview')
            latest.write_text(json.dumps({'files': [{'path': str(binary), 'before': p.digest(latest.parent / '0'), 'after': p.digest(binary), 'backup': '0'}]}))
            changes, kept = p.retirement_plan()
            self.assertEqual(set(changes), {binary})
            self.assertEqual(changes[binary][1].read_text(), 'system wrapper')
            self.assertEqual(choice.read_text(), 'chosen Desktop')
            self.assertNotIn(choice, p.recorded_previews())

    def test_private_games_relative_import_has_its_shared_widgets_directory(self):
        p = load('native_preview_shared_import', 'install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); p.DATA=root/'data'; p.PRIVATE=root/'private'; p.CONFIG=root/'config'
            p.STATE=root/'state'; p.HELPERS=root/'helpers'; p.BIN=root/'bin'
            files=p.plan()
            self.assertEqual(files[p.PRIVATE/'monet/widgets'][0],p.DATA/'monet/widgets')
            self.assertIn(p.DATA/'monet/widgets/ScrollInput.qml',files)
            self.assertEqual(files[p.DATA/'monet/widgets/GlassSettings.qml'][0],
                             (ROOT/'linux/share/monet/widgets/GlassSettings.qml').read_bytes())
            gallery = p.DATA / 'plasma/shells/org.kde.plasma.desktop/contents/explorer/MonetWidgetExplorer.qml'
            self.assertIn(str(p.BIN / 'monet-files').encode(), files[gallery][0])
            self.assertNotIn(b'@BINDIR@', files[gallery][0])
