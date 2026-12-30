#!/usr/bin/env python3
"""Install the tested desktop UI for this account, without changing the OS image.

Default: show the plan. --apply: back up and install. --restore RECEIPT: undo
unchanged installed files, preserving files edited since installation.
--retire: plan removal of all recorded previews before an OS upgrade;
--retire --apply: back up and retire them, preserving later personal edits.
"""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import py_compile
import re
import runpy
import shlex
import stat
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share'))
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config'))
STATE = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state'))
HELPERS = Path.home() / '.local/libexec/monet-desktop-preview'
PRIVATE = DATA / 'monet-desktop-preview'
BIN = Path.home() / '.local/bin'
LOCAL = {'monet-game-keys', 'monet-quick', 'monet-settings', 'monet-games', 'monet-store', 'monet-store-jobs', 'monet-files-tools', 'monet-system-info', 'monet-graphics-use', 'monet-weather', 'monet-light', 'monet-daylight'}
LOCAL |= {'monet-resume', 'monet-files-session', 'monet-browser-session', 'monet-editor-session', 'monet-pdf-session'}
LOCAL |= {'monet-session', 'monet-passwords', 'monet-passwords-browser', 'monet-keep-awake', 'monet-brightness'}
LOCAL |= {'monet-look', 'monet-fresh', 'monet-region', 'monet-files', 'monet-file-jobs'}
LOCAL |= {'monet-priority', 'monet-rest', 'monet-rest-check', 'monet-steam-game'}


def digest(path):
    if path.is_symlink():
        return 'link:' + os.readlink(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def status_preview(data):
    """Use a locally staged build for the no-argument status probe only."""
    status = PRIVATE / 'status-preview/monet'
    if status.is_symlink() or not status.is_file() or not os.access(status, os.X_OK):
        return data
    return data.replace(b'STATUS_PROGRAM = f"{BINDIR}/monet"', ('STATUS_PROGRAM = ' + repr(str(status))).encode())


def render(source, *, private_data=False, local_helpers=False, bindir='/usr/bin'):
    text = source.read_text()
    # Keep privileged and image-bound helpers at their installed system paths.
    # Route only these user-facing helpers to the preview, including self calls.
    if not local_helpers:
        for name in LOCAL:
            text = text.replace('{LIBEXECDIR}/' + name, str(HELPERS / name))
            text = text.replace('"$LIBEXECDIR/' + name + '"', '"' + str(HELPERS / name) + '"')
    preview_files = str(BIN / 'monet-files')
    text = text.replace('/usr/bin/monet-files', preview_files)
    text = text.replace('@BINDIR@/monet-files', preview_files)
    text = text.replace('"$BINDIR/monet-files"', '"' + preview_files + '"')
    if source.name == 'monet-files':
        text = text.replace('@DATADIR@', str(DATA))
        if (PRIVATE / 'settings-preview/libexec/monet-files-tools').is_file():
            text = text.replace('@LIBEXECDIR@', str(PRIVATE / 'settings-preview/libexec'))
    if source.name == 'monet-quick':
        text = text.replace('@DATADIR@/monet/games/paintings', str(PRIVATE / 'monet/paintings'))
    if source.name == 'monet-work':
        # Match the helper path used by the local Store's Fusion shortcut.
        text = text.replace('@DATADIR@/monet/store-app/fusion.py',
                            str(PRIVATE / 'own-windows/share/monet/store-app/fusion.py'))
    data = (text.replace('@BINDIR@', str(bindir))
            .replace('@DATADIR@', str(PRIVATE) if private_data else '/usr/share')
            .replace('@LIBEXECDIR@', str(HELPERS) if local_helpers else '/usr/libexec')).encode()
    if source.name in ('monet-games', 'monet-quick') and str(bindir) == '/usr/bin':
        return status_preview(data)
    return data


def cli_prefix(requested=None):
    """Keep a tested CLI preview attached to every desktop entry point."""
    marker = STATE / 'monet/desktop-preview/cli-prefix'
    prefix = requested or (Path(marker.read_text().strip()) if marker.exists() else None)
    if prefix is None:
        return None
    prefix = Path(prefix).resolve(strict=True)
    required = [prefix / 'bin/monet', prefix / 'libexec/monet-leave', prefix / 'libexec/monet-quick',
                prefix / 'libexec/monet-prepare-windows']
    siblings = (prefix / 'libexec/monet-quick').resolve(strict=True).parent
    required += [siblings / name for name in ('monet-resume', 'monet-files-session', 'monet-browser-session',
                                             'monet-editor-session', 'monet-pdf-session')]
    for path in required:
        path = path.resolve(strict=True)
        for part in (path, *path.parents):
            info = part.stat()
            if info.st_uid != 0 or info.st_mode & 0o022:
                raise ValueError(f'CLI preview must be root-owned and not writable by other users: {part}')
        if not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError(f'CLI preview helper is not executable: {path}')
    return prefix


def standalone_settings_reads():
    """Supply the read-only settings module for helpers using system data."""
    return (ROOT / 'linux/share/monet/monet_runtime/settings_reads.py').read_bytes(), 0o644


def notch_plan(system_share=Path('/usr/share')):
    """Update the island together with its matching Keep awake interface."""
    files = {}
    package = Path('plasma/plasmoids/org.monet.notch')
    installed = system_share / package
    if not (installed / 'metadata.json').is_file():
        raise ValueError('Install Monet before applying a notch-only preview')
    destination = DATA / package
    override = PRIVATE / 'notch/utilities'
    # A package is resolved as a unit. Preserve its installed shared components,
    # but never import image-built bytecode: Qt may prefer it to edited source.
    for folder in (installed, ROOT / 'linux/share' / package):
        for source in folder.rglob('*'):
            if not source.is_file() or source.suffix in {'.qmlc', '.jsc'} or '__pycache__' in source.parts:
                continue
            data = source.read_bytes()
            if source.suffix in {'.qml', '.js'}:
                data = data.replace(b'@DATADIR@/monet/utilities/agent_history.py', str(override / 'agent_history.py').encode())
                data = data.replace(b'@DATADIR@/monet/utilities/player.py', str(override / 'player.py').encode())
                data = data.replace(b'@DATADIR@/monet/utilities/actions.py', str(override / 'actions.py').encode())
                data = (data.replace(b'@LIBEXECDIR@', b'/usr/libexec')
                        .replace(b'@DATADIR@', str(system_share).encode()).replace(b'@BINDIR@', b'/usr/bin'))
            files[destination / source.relative_to(folder)] = (data, 0o644)
    for name in ('Month.qml', 'NoteStore.qml', 'NoteLogic.js'):
        files[destination / 'contents/ui' / name] = (
            (ROOT / 'linux/share/monet/widgets' / name).read_bytes(), 0o644)
    # Older images only support SetDuration. Keep the two activation paths
    # and the toggle in sync without replacing other desktop helpers.
    for name in ('__init__.py', 'awake_session.py', 'awake_apps.py', 'awake_rules.py', 'keep_awake.py'):
        files[PRIVATE / 'monet/monet_runtime' / name] = (
            (ROOT / 'linux/share/monet/monet_runtime' / name).read_bytes(), 0o644)
    files[HELPERS / 'monet-keep-awake'] = (
        render(ROOT / 'linux/libexec/monet-keep-awake', private_data=True), 0o755)
    files[DATA / 'dbus-1/services/org.monet.KeepAwake.service'] = (
        render(ROOT / 'linux/share/dbus-1/services/org.monet.KeepAwake.service', local_helpers=True), 0o644)
    files[CONFIG / 'systemd/user/monet-keep-awake.service'] = (
        render(ROOT / 'linux/systemd/user/monet-keep-awake.service', local_helpers=True), 0o644)
    files[destination / 'contents/ui/GraphicsPolicy.qml'] = ((ROOT/'linux/share/monet/widgets/GraphicsPolicy.qml').read_bytes(),0o644)
    files[destination / 'contents/ui/ResizeGrip.qml'] = ((ROOT/'linux/share/monet/panel/ResizeGrip.qml').read_bytes(),0o644)
    files[destination / 'contents/ui/SessionActivity.qml'] = (
        (ROOT / 'linux/share/monet/widgets/SessionActivity.qml').read_bytes(), 0o644)
    for name in ('player.py', 'player_details.py', 'scratchpads.py', 'notch_tools.py', 'notch_live_preview.py', 'notch_embedded_tools.py', 'notch_pages.py', 'notch_style.py', 'monitor_page.py', 'command_search.py', 'NotchPlacement.qml', 'actions.py', 'links.py', 'agent_history.py', 'agent_pricing.py', 'notch_preferences.py', 'quick_text_colors.py', 'NotchSettingsLayout.qml', 'tool_pages.py', 'compact_system.py', 'compact_capture.py', 'notch_settings_style.py', 'screen_selection.py', 'inline_dialogs.py', 'script_page.py', 'calendars.py', 'quit_protection.py', 'quit_on_close.py', 'compress_page.py', 'link_settings.py', 'network_page.py', 'mouse_exceptions.py', 'ports.py', 'wallpaper_page.py', 'fan_page.py', 'capture.py', 'watch.py', 'window_interaction.py', 'notch_overview.py', 'radial_preview.py', 'radial_art.py', 'wheel_emoji.py', 'settings_sections.py', 'settings_controls.py', 'settings-chevron.svg', 'radial_actions.py', 'radial_editor.py', 'favorites_wheel.py', 'wheel_profiles.py', 'pointer_shortcuts.py', 'shortcut_capture.py', 'shortcut_catalog.py', 'shortcuts_page.py', 'wheel_shortcuts.py', 'wheel_editor.py'):
        files[override / name] = ((ROOT / 'linux/share/monet/utilities' / name).read_bytes(), 0o644)
    window = (ROOT / 'linux/share/monet/utilities/window.py').read_text().replace('MODULES = Path(__file__).resolve().parent', 'MODULES = Path(' + repr(str(system_share / 'monet/utilities')) + ')')
    files[override / 'window.py'] = (window.encode(),0o644)
    files[override / 'notch_settings_chrome.py'] = ((ROOT / 'linux/share/monet/utilities/notch_settings_chrome.py').read_bytes(),0o644)
    settings = (ROOT / 'linux/share/monet/utilities/notch_settings.py').read_text().replace('BACKEND = None', 'BACKEND = ' + repr(str(HELPERS / 'monet-notch-layout')))
    files[override / 'notch_settings.py'] = (settings.encode(),0o644)
    # Share the Settings preview's single BlueZ snapshot when installed.
    # Keep every change to a device on the normal system helper.
    compact = override / 'compact_system.py'
    files[compact] = (files[compact][0].replace(b'BLUETOOTH_READER = None',
                      ('BLUETOOTH_READER = ' + repr(str(PRIVATE / 'settings-preview/libexec/monet-quick'))).encode()), 0o644)
    for name in ('NotchEditor.qml','NotchDesktopEdit.qml','NotchPagePreview.qml','PanelItemDragArea.qml','ResizeGrip.qml','IslandGlyph.qml','IslandSymbols.js'):
        files[override.parent / 'panel' / name] = ((ROOT/'linux/share/monet/panel'/name).read_bytes(),0o644)
    layout_js = override.parent / 'panel-notch.js'
    files[layout_js] = ((ROOT/'linux/share/monet/panel-notch.js').read_bytes(),0o644)
    quick = (ROOT/'linux/libexec/monet-quick').read_text().replace('@DATADIR@',str(system_share)).replace('@LIBEXECDIR@','/usr/libexec').replace('@BINDIR@','/usr/bin')
    quick = quick.replace('(Path(DATADIR) / "monet/panel-notch.js")', 'Path('+repr(str(layout_js))+')')
    quick = quick.replace('folder = Path(DATADIR) / "monet/utilities"', 'folder = Path('+repr(str(override))+')')
    quick = quick.replace('package = notch_package() if choice in ("add", "compact", "wide") else "org.monet.notch"', 'package = '+repr(str(destination)))
    files[HELPERS / 'monet_settings_reads.py'] = standalone_settings_reads()
    files[HELPERS / 'monet-notch-layout'] = (quick.encode(),0o755)
    # Keep Utilities' timer choices paired with the preview's command vocabulary.
    awake = (ROOT / 'linux/share/monet/utilities/awake_page.py').read_text()
    files[override / 'awake_page.py'] = (awake.replace("self.owner.helpers / 'monet-quick'",
        repr(str(HELPERS / 'monet-notch-layout'))).encode(), 0o644)
    launcher = HELPERS / 'monet-notch-utilities'
    shortcuts = (ROOT / 'linux/share/monet/utilities/notch_shortcuts.py').read_text().replace('LAUNCHER = None', 'LAUNCHER = ' + repr(str(launcher)))
    files[override / 'notch_shortcuts.py'] = (shortcuts.encode(), 0o644)
    text = (ROOT / 'linux/libexec/monet-utilities').read_text().replace('@DATADIR@', str(system_share)).replace('@LIBEXECDIR@', '/usr/libexec')
    needle = 'sys.path.insert(0, str(modules))'
    if text.count(needle) != 1:
        raise ValueError('Utilities launcher has changed; review the notch override')
    text = text.replace(needle, needle + '\n# Account-local notch modules; other resources retain their installed paths.\nsys.path.insert(0, ' + repr(str(override)) + ')')
    files[launcher] = (text.encode(), 0o755)
    desktop = (ROOT/'linux/share/applications/monet-notch-settings.desktop').read_text().replace('@LIBEXECDIR@/monet-utilities',str(launcher))
    files[DATA/'applications/monet-notch-settings.desktop'] = (desktop.encode(),0o644)
    radial = (ROOT/'linux/share/applications/org.monet.NotchRadial.desktop').read_text().replace('@LIBEXECDIR@/monet-utilities',str(launcher))
    files[DATA/'applications/org.monet.NotchRadial.desktop'] = (radial.encode(),0o644)
    hide = (ROOT/'linux/share/applications/org.monet.NotchHide.desktop').read_text().replace('@LIBEXECDIR@/monet-utilities',str(launcher))
    files[DATA/'applications/org.monet.NotchHide.desktop'] = (hide.encode(),0o644)
    files[DATA / 'dbus-1/services/org.monet.Utilities.service'] = (
        ('[D-BUS Service]\nName=org.monet.Utilities\nExec=' + str(launcher) + ' --pad-service\n').encode(), 0o644)
    return files


def pointer_preview_plan(bundle):
    """Install only a verified in-process extension, with a guarded login loader."""
    import importlib.util
    source=ROOT/'image/window-identity/pointer-preview.py'
    spec=importlib.util.spec_from_file_location('pointer_preview',source)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    binary=module.verify(bundle)
    folder=PRIVATE/'pointer-shortcuts'
    files={folder/module.BINARY:(binary.read_bytes(),0o755),
           folder/'pointer-runtime.json':((bundle/'pointer-runtime.json').read_bytes(),0o644),
           folder/'pointer-preview.py':(source.read_bytes(),0o755),
           folder/'qmldir':(b'module org.monet.pointerpreview\nplugin monet_pointer_shortcuts_qml\n',0o644),
           folder/'main.qml':(b'import QtQuick\nimport "." as Monet\nItem { Monet.PointerShortcuts {} }\n',0o644)}
    # Include corresponding source alongside the binary in this account's preview.
    for source in (ROOT/'image/window-identity').iterdir():
        if source.is_file():files[folder/'source'/source.name]=(source.read_bytes(),0o644)
    files[folder/'source/LICENSE']=((ROOT/'LICENSE').read_bytes(),0o644)
    from gi.repository import GLib
    entry=GLib.KeyFile()
    for key,value in (('Type','Application'),('Name','Monet mouse shortcuts'),
                      ('Exec','/usr/bin/python3 "'+str(folder/'pointer-preview.py')+'" start'),
                      ('OnlyShowIn','KDE;'),('NoDisplay','true')):entry.set_string('Desktop Entry',key,value)
    files[CONFIG/'autostart/monet-pointer-shortcuts-preview.desktop']=(entry.to_data()[0].encode(),0o644)
    return files


def kwin_preview_plan(name):
    folder = Path('kwin/scripts') / ('monet-' + name)
    root = ROOT / 'linux/share' / folder
    payloads = {source.relative_to(root): source.read_bytes().replace(b'@DATADIR@', b'/usr/share')
                for source in sorted(root.rglob('*')) if source.is_file() and source.suffix not in {'.qmlc', '.jsc'}}
    # KWin caches QML by URL, even across an unload. Give the entry point
    # and its sibling components a fresh directory whenever either changes.
    revision = hashlib.sha256()
    for path, data in payloads.items():
        revision.update(str(path).encode() + b'\0' + hashlib.sha256(data).digest())
    tag = revision.hexdigest()[:16]
    files = {}
    for path, data in payloads.items():
        files[DATA / folder / path] = (data, 0o644)
        files[PRIVATE / name / tag / path] = (data, 0o644)
    files[PRIVATE / name / 'current'] = (tag.encode() + b'\n', 0o644)
    return files


def titles_plan():
    return kwin_preview_plan('titles')


def zen_notch_plan(system_extension=Path('/var/lib/flatpak/extension'), architecture=None):
    """Install the read-only native-header integration without editing profiles."""
    import platform
    from gi.repository import GLib
    arch=architecture or platform.machine()
    if arch not in ('x86_64','aarch64'): raise ValueError('Unsupported Zen Flatpak architecture')
    private=PRIVATE/'zen-notch'
    relative=Path('app.zen_browser.zen.systemconfig')/arch/'stable'
    extension=DATA/'flatpak/extension'/relative
    for existing in (extension,system_extension/relative):
        if not existing.exists() and not existing.is_symlink(): continue
        if existing.is_symlink() and existing.readlink() in (private/'systemconfig',Path('/usr/share/monet/zen/systemconfig'),Path('/usr/local/share/monet/zen/systemconfig')): continue
        raise ValueError('Preserving an existing Zen administrator configuration: '+str(existing))
    files={}
    for source in (ROOT/'linux/share/monet/zen/systemconfig').rglob('*'):
        if source.is_file(): files[private/'systemconfig'/source.relative_to(ROOT/'linux/share/monet/zen/systemconfig')]=(source.read_bytes(),0o644)
    files[extension]=(private/'systemconfig',0o755)
    files[DATA/'user-tmpfiles.d/monet-notch.conf']=((ROOT/'linux/share/user-tmpfiles.d/monet-notch.conf').read_bytes(),0o644)
    for name in ('__init__.py','notch_access.py'):
        files[private/'monet/monet_runtime'/name]=((ROOT/'linux/share/monet/monet_runtime'/name).read_bytes(),0o644)
    files[HELPERS/'monet-notch-access']=((ROOT/'linux/libexec/monet-notch-access').read_bytes().replace(b'@DATADIR@',str(private).encode()),0o755)
    for source,target in ((ROOT/'linux/share/dbus-1/services/org.monet.NotchAccess.service',DATA/'dbus-1/services/org.monet.NotchAccess.service'),
                          (ROOT/'linux/systemd/user/monet-notch-access.service',CONFIG/'systemd/user/monet-notch-access.service')):
        files[target]=(source.read_bytes().replace(b'@LIBEXECDIR@',str(HELPERS).encode()),0o644)
    root=ROOT/'linux/share/kwin/scripts/monet-notch-access'
    tag=hashlib.sha256(b''.join(p.read_bytes() for p in sorted(root.rglob('*')) if p.is_file())).hexdigest()[:16]
    for source in root.rglob('*'):
        if source.is_file():
            files[DATA/'kwin/scripts/monet-notch-access'/source.relative_to(root)]=(source.read_bytes(),0o644)
            files[private/'kwin'/tag/source.relative_to(root)]=(source.read_bytes(),0o644)
    files[private/'kwin/current']=(tag.encode()+b'\n',0o644)
    override=DATA/'flatpak/overrides/app.zen_browser.zen'
    entry=GLib.KeyFile()
    if override.exists():
        data=override.read_text();entry.load_from_data(data,len(data.encode()),GLib.KeyFileFlags.KEEP_COMMENTS|GLib.KeyFileFlags.KEEP_TRANSLATIONS)
    try: permissions=list(entry.get_string_list('Context','filesystems'))
    except GLib.Error: permissions=[]
    permissions=[value for value in permissions if value not in ('!xdg-run/monet-notch','xdg-run/monet-notch:ro')]
    if 'xdg-run/monet-notch' not in permissions and 'xdg-run/monet-notch:rw' not in permissions: permissions.append('xdg-run/monet-notch:ro')
    entry.set_string_list('Context','filesystems',permissions)
    files[override]=(entry.to_data()[0].encode(),0o644)
    return files


def reload_titles(scripting=None):
    return reload_kwin_preview('titles', scripting)


def reload_kwin_preview(name, scripting=None):
    """Refresh only an active script, without trusting KWin's numeric IDs."""
    if name not in ('titles', 'work'):
        raise ValueError('Unknown KWin preview')
    plugin = 'monet-' + name
    tag = (PRIVATE / name / 'current').read_text().strip()
    if not re.fullmatch('[0-9a-f]{16}', tag):
        raise ValueError(f'Invalid installed {name} revision')
    source = PRIVATE / name / tag / 'contents/ui/main.qml'
    if not source.is_file() or (name == 'work' and any(not source.with_name(part).is_file()
            for part in ('WindowPlacement.qml', 'FusionPanels.qml'))):
        raise ValueError(f'The installed {name} preview is incomplete')
    if scripting is None:
        import dbus
        scripting = dbus.Interface(dbus.SessionBus().get_object('org.kde.KWin', '/Scripting'),
                                   'org.kde.kwin.Scripting')
    if not scripting.isScriptLoaded(plugin):
        return dict(reloaded=False, reason=f'{plugin} is not active')
    if not scripting.unloadScript(plugin):
        raise RuntimeError(f'KWin could not unload {plugin}')
    deadline = time.monotonic() + 3
    while scripting.isScriptLoaded(plugin):
        if time.monotonic() >= deadline:
            raise RuntimeError(f'KWin did not finish unloading {plugin}')
        time.sleep(.02)
    try:
        ident = scripting.loadDeclarativeScript(str(source), plugin, signature='ss')
    finally:
        # Numeric IDs can collide after removal. Start through the manager
        # and allow it to restore enabled scripts if registration failed.
        scripting.start()
    if ident < 0 or not scripting.isScriptLoaded(plugin):
        raise RuntimeError(f'KWin could not register {plugin}')
    return dict(reloaded=True, source=str(source))


def named_launcher(text, name, icon=None):
    """Apply the same menu labels to the local build without changing its command."""
    entry, *actions = re.split(r"(?m)(?=^\[Desktop Action )", text)
    old = re.search(r"(?m)^Name=(.*)$", entry)
    if not old:
        return text
    labels = ['Name=' + name]
    for line in (ROOT / 'linux/share/monet/names.tsv').read_text().splitlines():
        english, language, translated = line.split('\t')
        if english == name:
            labels.append(f'Name[{language}]={translated}')
    entry = re.sub(r"(?m)^(?:Name\[.*?\]|GenericName[^=]*)=.*\n", "", entry)
    entry = re.sub(r"(?m)^Name=.*$", lambda _: '\n'.join(labels), entry, count=1)
    if 'X-Monet=true' not in entry:
        entry = entry.replace('[Desktop Entry]', '[Desktop Entry]\nX-Monet=true')
    if icon:
        entry = re.sub(r"(?m)^Icon=.*$", 'Icon=' + icon, entry)
    if old[1] != name:
        if 'Keywords=' in entry:
            entry = re.sub(r"(?m)^Keywords(?:\[.*?\])?=", lambda m: m[0] + old[1] + ';', entry)
        else:
            entry += f'Keywords={old[1]};\n'
    return entry + ''.join(actions)


def utility_launchers(system_share=Path('/usr/share')):
    files = {}
    for stem, name, icon in (('kfind', 'File Search', 'preferences-desktop-search'),
                             ('krdc', 'Remote Desktop', 'preferences-system-network-remote'),
                             ('krfb', 'Screen Sharing', 'preferences-desktop-display'),
                             ('kjournaldbrowser', 'System Logs', 'applications-system')):
        relative = Path('applications') / f'org.kde.{stem}.desktop'
        source = system_share / relative
        target = DATA / relative
        if source.is_file() and not target.exists() and not target.is_symlink():
            files[target] = (named_launcher(source.read_text(), name, icon).encode(), 0o644)
    return files


def normalized_monitor(raw, *, installing_binary=False, system=Path('/usr')):
    profile = runpy.run_path(str(ROOT / 'linux/libexec/monet-profile'))
    raw = profile['normalize_launcher'](raw)
    if installing_binary:
        # A newly verified bundle is still staged. Keep custom launchers and
        # action groups, and carry the selected start page across both swaps.
        entry = profile['fields'](raw)
        key = '[Desktop Entry]\nExec'
        command = entry.get(key, '')
        installed = str(system / 'bin/plasma-systemmonitor')
        if entry.get('[Desktop Entry]\nX-Monet') == 'true' and (command == installed or command.startswith(installed + ' ')):
            preview = HELPERS / 'plasma-systemmonitor'
            wanted = f'[Desktop Entry]\nExec={preview}{command[len(installed):]}\n'.encode()
            return profile['merge'](raw, wanted, {key: command})
        return raw
    return profile['monitor_launcher'](raw, HELPERS, PRIVATE, system)


def graphics_preview(system_share=Path('/usr/share')):
    # Keep the canonical Task Manager executable for KWin's window access.
    # Its process provider already supports an account-specific helper path.
    helper = HELPERS / 'monet-graphics-use'
    quick = runpy.run_path(str(ROOT / 'linux/libexec/monet-quick'))
    hidden = quick['kread']('systemmonitorrc', 'General', 'hiddenPages').split(',')
    history = quick['idle_history_defaults'](DATA / 'plasma-systemmonitor', hidden, system_share)
    return {
        **{page: (data, 0o644) for page, data in history.items()},
        helper: ((ROOT / 'linux/libexec/monet-graphics-use').read_bytes(), 0o755),
        CONFIG / 'environment.d/90-monet-graphics-preview.conf': (
            ('MONET_GRAPHICS_USE=' + json.dumps(str(helper), ensure_ascii=False) + '\n').encode(), 0o644),
    }


def task_manager_plan(system_share=Path('/usr/share')):
    """Install Task Manager views and account-scoped helpers."""
    files = graphics_preview(system_share)
    quick = PRIVATE / 'settings-preview/libexec/monet-quick'
    paired = quick.is_file() and os.access(quick, os.X_OK) and quick.with_name('monet_quick.py').is_file()
    for name in ('applications', 'performance', 'processes', 'startup', 'totals'):
        package = Path('ksysguard/sensorfaces') / ('org.monet.' + name)
        installed = system_share / package
        if not (installed / 'metadata.json').is_file():
            raise ValueError('Install Monet before applying a Task Manager preview')
        # A face is resolved as a package; retain installed supporting assets.
        for folder in (installed, ROOT / 'linux/share' / package):
            for source in folder.rglob('*'):
                if not source.is_file() or source.suffix in {'.qmlc', '.jsc', '.pyc'} or '__pycache__' in source.parts:
                    continue
                data = source.read_bytes()
                if source.suffix in {'.qml', '.js'}:
                    if paired and source.name == 'AppNames.qml':
                        data = data.replace(b'"@LIBEXECDIR@/monet-quick"', json.dumps(str(quick)).encode())
                    data = data.replace(b'@LIBEXECDIR@/monet-startup', str(HELPERS / 'monet-startup').encode())
                    data = data.replace(b'@LIBEXECDIR@/monet-graphics-use', str(HELPERS / 'monet-graphics-use').encode())
                    data = data.replace(b'@LIBEXECDIR@', b'/usr/libexec').replace(b'@BINDIR@', b'/usr/bin')
                    data = data.replace(b'@DATADIR@', str(system_share).encode())
                files[DATA / package / source.relative_to(folder)] = (data, 0o644)
    monitor = DATA / 'applications/org.kde.plasma-systemmonitor.desktop'
    if monitor.is_file() and not monitor.is_symlink() and b'X-Monet=true' in monitor.read_bytes():
        files[monitor] = (normalized_monitor(monitor.read_bytes()), stat.S_IMODE(monitor.stat().st_mode))
    files[HELPERS / 'monet-startup'] = ((ROOT / 'linux/libexec/monet-startup').read_bytes(), 0o755)
    return files


def panel_editor_preview_plan(bundle):
    import importlib.util
    source = ROOT / 'image/panel-editor/bundle.py'
    spec = importlib.util.spec_from_file_location('panel_editor_bundle', source)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    manifest = json.loads((bundle / 'runtime.json').read_text())
    module.verify(manifest)
    if set(manifest.get('files', {})) != set(module.FILES) or any(module.digest(bundle / name) != value for name, value in manifest['files'].items()):
        raise ValueError('Damaged panel editor bundle')
    module.compatible(bundle, manifest)
    folder = PRIVATE / 'editor/monet/panel/native'
    return {folder / name: ((bundle / name).read_bytes(), 0o755 if name == module.PLUGIN else 0o644)
            for name in (*module.FILES, 'runtime.json')}


def editor_plan(system_share=Path('/usr/share')):
    """Install the visual editor and Settings entry point for this account."""
    files = {}
    private = PRIVATE / 'editor'
    helpers = HELPERS / 'layout-editor'
    def put(target, data, mode=0o644):
        files[target] = (data, mode)
    def qml(source):
        return (source.read_text().replace('@DATADIR@', str(private))
                .replace('@LIBEXECDIR@', str(helpers)).replace('@BINDIR@', '/usr/bin')).encode()
    # Keep native edit-mode guides from surrounding the live bar. Theme lookup
    # resolves a package at a time, so preserve all other installed theme assets.
    for name in ('monet', 'monet-matte', 'monet-solid'):
        package = Path('plasma/desktoptheme') / name
        existing = DATA / package if (DATA / package / 'metadata.json').is_file() else system_share / package
        if not (existing / 'metadata.json').is_file():
            continue
        for source in existing.rglob('*'):
            if source.is_file():
                put(DATA / package / source.relative_to(existing), source.read_bytes())
        put(DATA / package / 'widgets/margins-highlight.svg',
            (ROOT / 'linux/share' / package / 'widgets/margins-highlight.svg').read_bytes())
    toolbox = Path('plasma/packages/org.kde.paneltoolbox')
    for source in (ROOT / 'linux/share' / toolbox).rglob('*'):
        if source.is_file():
            put(DATA / toolbox / source.relative_to(ROOT / 'linux/share' / toolbox), source.read_bytes())
    # Preserve the complete installed shell: Plasma resolves this as a package.
    package = Path('plasma/shells/org.kde.plasma.desktop')
    existing = DATA / package if (DATA / package / 'metadata.json').is_file() else system_share / package
    for source in existing.rglob('*'):
        if source.is_file() and source.suffix not in {'.qmlc', '.jsc'}:
            put(DATA / package / source.relative_to(existing), source.read_bytes())
    configuration = DATA / package / 'contents/configuration'
    views = DATA / package / 'contents/views'
    if not (existing / 'contents/views/KdeDesktopEditMode.qml').is_file():
        original = existing / 'contents/views/DesktopEditMode.qml'
        if original.is_file():
            put(views / 'KdeDesktopEditMode.qml', original.read_bytes())
    for name in ('DesktopEditMode.qml', 'MonetDesktopEditMode.qml'):
        put(views / name, qml(ROOT / 'linux/share/monet/editmode' / name))
    explorer = DATA / package / 'contents/explorer'
    if not (existing / 'contents/explorer/KdeWidgetExplorer.qml').is_file():
        original = existing / 'contents/explorer/WidgetExplorer.qml'
        if original.is_file():
            put(explorer / 'KdeWidgetExplorer.qml', original.read_bytes())
    for name in ('WidgetExplorer.qml', 'MonetWidgetExplorer.qml'):
        put(explorer / name, qml(ROOT / 'linux/share/monet/explorer' / name))
    if not (existing / 'contents/configuration/KdePanelConfiguration.qml').is_file():
        put(configuration / 'KdePanelConfiguration.qml', (existing / 'contents/configuration/PanelConfiguration.qml').read_bytes())
    page = qml(ROOT / 'linux/share/monet/panel/MonetPanelConfiguration.qml')
    shared = qml(ROOT / 'linux/share/monet/panel/NotchEditor.qml')
    grip = qml(ROOT / 'linux/share/monet/panel/ResizeGrip.qml')
    placement = qml(ROOT / 'linux/share/monet/panel/EditorWindowPlacement.qml')
    glyph = qml(ROOT / 'linux/share/monet/panel/IslandGlyph.qml')
    symbols = qml(ROOT / 'linux/share/monet/panel/IslandSymbols.js')
    revision = hashlib.sha256(page + shared + grip + placement + glyph + symbols).hexdigest()
    entry = 'monet-editor/' + revision + '/MonetPanelConfiguration.qml'
    put(configuration / entry, page)
    put(configuration / 'MonetPanelConfiguration.qml', page)
    wrapper = qml(ROOT / 'linux/share/monet/panel/PanelConfiguration.qml').replace(b'@PANEL_EDITOR@', entry.encode())
    put(configuration / 'PanelConfiguration.qml', wrapper)
    put(configuration / 'monet-editor-entry/PanelConfiguration.qml', wrapper)
    put(configuration / 'MonetPanelEditor.ini', ('[Editor]\nPage=' + entry + '\n').encode())
    for name in ('EditorWindows.js', 'EditorHost.qml', 'EditorAppWindow.qml', 'PanelEditorWindow.qml', 'WidgetEditorWindow.qml', 'WindowControls.qml', 'PanelItemsModel.qml', 'PanelItemsEditor.qml', 'PanelItemPicker.qml', 'PanelItemDragArea.qml', 'LayoutHistory.qml', 'SavedLayouts.qml', 'WidgetOptions.qml'):
        put(private / 'monet/panel' / name, qml(ROOT / 'linux/share/monet/panel' / name))
    put(private / 'monet/panel/PanelInk.qml', qml(ROOT / 'linux/share/monet/widgets/PanelInk.qml'))
    put(private / 'monet/panel/InlineWidgetSettings.qml', qml(ROOT / 'linux/share/monet/panel/InlineWidgetSettings.qml')
        .replace(b'import org.monet.panel 1.0', b'import "native" as NativePanel').replace(b'WidgetSettings {', b'NativePanel.WidgetSettings {'))
    put(private / 'monet/panel/NativeLayoutState.qml', qml(ROOT / 'linux/share/monet/panel/NativeLayoutState.qml')
        .replace(b'import org.monet.panel 1.0', b'import "native" as NativePanel').replace(b'LayoutState {', b'NativePanel.LayoutState {'))
    put(private / 'monet/panel/NotchDesktopEdit.qml', qml(ROOT / 'linux/share/monet/panel/NotchDesktopEdit.qml'))
    put(private / 'monet/panel/NotchEditor.qml', shared)
    put(private / 'monet/panel/NotchPagePreview.qml', qml(ROOT / 'linux/share/monet/panel/NotchPagePreview.qml'))
    put(private / 'monet/panel/ResizeGrip.qml', grip)
    put(private / 'monet/panel/EditorWindowPlacement.qml', placement)
    put(private / 'monet/panel/IslandGlyph.qml', glyph)
    put(private / 'monet/panel/IslandSymbols.js', symbols)
    put(private / 'monet/desktop-layouts.js', (ROOT / 'linux/share/monet/desktop-layouts.js').read_bytes())
    put(private / 'monet/panel/desktop_layouts.py', (ROOT / 'linux/share/monet/monet_runtime/desktop_layouts.py').read_bytes())
    put(private / 'monet/panel-items.js', (ROOT / 'linux/share/monet/panel-items.js').read_bytes())
    put(private / 'monet/panel/panel_items.py', (ROOT / 'linux/share/monet/monet_runtime/panel_items.py').read_bytes())
    put(private / 'monet/panel-notch.js', (ROOT / 'linux/share/monet/panel-notch.js').read_bytes())
    for name in ('actions.py', 'links.py'):
        put(private / 'monet/utilities' / name, (ROOT/'linux/share/monet/utilities'/name).read_bytes())
    quick = (ROOT / 'linux/libexec/monet-quick').read_text().replace('@DATADIR@', str(system_share)).replace('@LIBEXECDIR@', '/usr/libexec').replace('@BINDIR@', '/usr/bin')
    quick = quick.replace("Path(DATADIR) / 'monet/monet_runtime/panel_items.py'", 'Path(' + repr(str(private / 'monet/panel/panel_items.py')) + ')')
    quick = quick.replace("Path(DATADIR) / 'monet/monet_runtime/desktop_layouts.py'", 'Path(' + repr(str(private / 'monet/panel/desktop_layouts.py')) + ')')
    quick = quick.replace("args, busjson, DATADIR, _", 'args, busjson, ' + repr(str(private)) + ', _')
    quick = quick.replace('(Path(DATADIR) / "monet/panel-notch.js")', 'Path(' + repr(str(private / 'monet/panel-notch.js')) + ')')
    quick = quick.replace('folder = Path(DATADIR) / "monet/utilities"', 'folder = Path('+repr(str(private/'monet/utilities'))+')')
    quick = quick.replace('package = notch_package() if choice in ("add", "compact", "wide") else "org.monet.notch"',
                          'package = ' + repr(str(DATA / 'plasma/plasmoids/org.monet.notch')))
    quick = quick.replace('app = f"{LIBEXECDIR}/monet-settings"', 'app = ' + repr(str(HELPERS / 'monet-settings')))
    put(helpers / 'monet_settings_reads.py', *standalone_settings_reads())
    files.update(cached_command(helpers, 'monet-quick', quick.encode()))
    put(helpers / 'monet-game-keys', (ROOT / 'linux/libexec/monet-game-keys').read_bytes(), 0o755)
    put(helpers / 'monet-editor-window', (ROOT/'linux/libexec/monet-editor-window').read_bytes().replace(b'@LIBEXECDIR@', b'/usr/libexec'), 0o755)
    # Keep any still-open legacy editor Settings host consistent, too. New
    # launches below use the single complete Settings preview, in either order.
    for source in (ROOT / 'linux/share/monet/settings-app').rglob('*'):
        if source.is_file() and source.suffix not in {'.qmlc', '.jsc'}:
            put(private / 'monet/settings-app' / source.relative_to(ROOT / 'linux/share/monet/settings-app'), source.read_bytes())
    for name in ('widgets', 'games', 'window-buttons', 'monet_runtime', 'settings', 'textures'):
        put(private / 'monet' / name, system_share / 'monet' / name)
    # Complete user-scoped packages: Plasma resolves applets package by package.
    common = ROOT / 'linux/share/monet/widgets'
    applets = ROOT / 'linux/share/plasma/plasmoids'
    controls = ('battery', 'wifi', 'bluetooth', 'brightness', 'nightlight', 'quiet')
    for name in ('quick', 'sound') + controls:
        package = Path('plasma/plasmoids/org.monet.' + name)
        for source in (applets / ('org.monet.' + name)).rglob('*'):
            if source.is_file() and source.suffix not in {'.qmlc', '.jsc'}:
                put(DATA / package / source.relative_to(applets / ('org.monet.' + name)), qml(source) if source.suffix in {'.qml', '.js'} else source.read_bytes())
        ui = DATA / package / 'contents/ui'
        for part in ('PanelInk.qml','PanelFit.qml','ClockFormat.qml','TaskManagerAction.qml','SessionActivity.qml','ActionButton.qml'):
            put(ui / part, qml(common / part))
        put(ui / 'PanelCustomizeAction.qml', qml(ROOT / 'linux/share/monet/panel/PanelCustomizeAction.qml'))
        if name != 'sound':
            put(ui / 'DisplayBrightness.qml', qml(ROOT / 'linux/share/monet/settings-app/DisplayBrightness.qml'))
        for part in ('MixerModel.qml', 'VolumeMixer.qml'):
            put(ui / part, qml(ROOT / 'linux/share/monet/settings-app' / part))
        if name in controls:
            put(ui / 'main.qml', qml(applets / 'org.monet.quick/contents/ui/main.qml'))
            for part in ('QuickOptions.qml', 'QuickTools.qml', 'NetworkEvents.qml', 'BluetoothEvents.qml', 'WindowsProgram.qml'):
                put(ui / part, qml(applets / 'org.monet.quick/contents/ui' / part))
    files.update(settings_plan(system_share))
    return files


def disk_usage_plan(helper, system_share=Path('/usr/share')):
    """Keep translated names, existing pins and any custom commands."""
    files = {}
    helpers = (BIN / 'monet-files', PRIVATE / 'settings-preview/libexec/monet-files', Path('/usr/bin/monet-files'))
    managed = {'Exec=filelight %u'} | {f'Exec="{path}" usage %u' for path in helpers}
    for relative, mode in [('applications/org.kde.filelight.desktop', 0o644),
                           ('kio/servicemenus/filelight.desktop', 0o755)]:
        target = DATA / relative
        source = target if target.exists() else system_share / relative
        if target.is_symlink() or not source.is_file():
            continue
        text = source.read_text()
        if target.exists() and 'X-Monet=true' not in text.splitlines():
            continue
        if not target.exists():
            text = text.replace('[Desktop Entry]', '[Desktop Entry]\nX-Monet=true', 1)
            text = text.replace('Name=Filelight\n', 'Name=Disk Usage\n', 1)
        # A settings-only preview and a full desktop preview use different
        # helpers. Switch only commands we installed ourselves.
        commands = [line for line in text.splitlines() if line.startswith('Exec=')]
        if len(commands) != 1 or commands[0] not in managed:
            continue
        text = text.replace(commands[0], f'Exec="{helper}" usage %u').replace('DBusActivatable=true', 'DBusActivatable=false')
        files[target] = (text.encode(), mode)
    return files


def boot_result_plan(helpers):
    name = 'monet-secure-boot-result.service'
    unit = CONFIG / 'systemd/user' / name
    source = (ROOT / 'linux/systemd/user' / name).read_text()
    return {
        unit: (source.replace('@LIBEXECDIR@', str(helpers)).encode(), 0o644),
        unit.parent / 'graphical-session.target.wants' / name: (unit, None),
    }


def menu_search_plan(system_share=Path('/usr/share')):
    """Pair the installed Applications menu with the Settings preview's search catalog."""
    package = Path('plasma/plasmoids/org.monet.menu')
    installed = system_share / package
    main = installed / 'contents/ui/main.qml'
    if not (installed / 'metadata.json').is_file() or not main.is_file():
        raise ValueError('Install the Monet Applications menu before previewing its search')
    # Keep both search passes and the Enter/selection guards in sync.
    # Keep the host layout and native runner. Pair the app shortcuts with
    # their matching LaunchController, including the native rejection path.
    helper = shlex.quote(str(PRIVATE / 'settings-preview/libexec/monet-quick'))
    text = main.read_text()
    text = text.replace(json.dumps("'/usr/libexec/monet-quick' menu-games"), json.dumps(helper + ' menu-games'))
    template = (ROOT / 'linux/share' / package / 'contents/ui/main.qml').read_text()
    for start, end in (('    readonly property string recentDownloadsSource:', '    readonly property Kicker.RootModel apps:'),
                       ('            if (source === root.recentDownloadsSource)', '            } else if (source === root.launcherGamesSource)'),
                       ('        readonly property var supplementalResults:', '        readonly property TaskManager.TasksModel runningTasks:'),
                       ('        readonly property string windowActivation:', '        // Typing anywhere'),
                       ('            function onEverydayReady()', '            function onExpandedChanged()'),
                       ('                onTextChanged: {', '\n                background: Rectangle {'),
                       ('                    id: appLibrary\n', '                    implicitWidth: libraryLabel.'),
                       ('                                id: applicationRow', '                        text: i18n("Nothing here by that name.")')):
        if any(s.count(start) != 1 or s.count(end) != 1 or s.index(start) >= s.index(end) for s in (text, template)):
            raise ValueError('The installed menu does not support this search preview')
        section = template[template.index(start):template.index(end)]
        for suffix in (' recent-downloads', ' menu-search ', ' ', ' launch ' + b'monet-apps.desktop'.hex()):
            section = section.replace(json.dumps("'@LIBEXECDIR@/monet-quick'" + suffix), json.dumps(helper + suffix))
        text = text[:text.index(start)] + section + text[text.index(end):]
    files = {}
    for source in installed.rglob('*'):
        if not source.is_file() or source.suffix in {'.qmlc', '.jsc', '.pyc'}:
            continue
        data = text.encode() if source == main else source.read_bytes()
        files[DATA / package / source.relative_to(installed)] = (data, 0o644)
    # Keep launch feedback in search, All apps and pinned apps in sync.
    for delegate in ('AppRow.qml', 'AppTile.qml'):
        relative = package / 'contents/ui' / delegate
        files[DATA / relative] = ((ROOT / 'linux/share' / relative).read_bytes(), 0o644)
    controller = ROOT / 'linux/share/monet/widgets/LaunchController.qml'
    files[DATA / package / 'contents/ui/LaunchController.qml'] = (controller.read_bytes(), 0o644)
    files[DATA / package / 'contents/ui/ActionButton.qml'] = (controller.with_name('ActionButton.qml').read_bytes(), 0o644)
    # A standalone Settings preview only installs its private helper.
    action = controller.with_name('TaskManagerAction.qml').read_text()
    action = action.replace(json.dumps("'@LIBEXECDIR@/monet-quick' search-open system-monitor"),
                            json.dumps(helper + ' search-open system-monitor'))
    files[DATA / package / 'contents/ui/TaskManagerAction.qml'] = (action.encode(), 0o644)
    return files


def recovery_helpers(helpers, quick):
    """Match the sign-in and Retry readers to the code that handles their notices."""
    files = {}
    for name in ('monet-pdf-session', 'monet-resume', 'monet-browser-session', 'monet-files-session', 'monet-editor-session'):
        files.update(cached_source(helpers / name, (ROOT / 'linux/libexec' / name).read_bytes(), 0o755))
    files.update(cached_command(helpers, 'monet-quick', quick))
    return files


def store_ui_plan(store):
    """Keep both Store previews on the same sources and checked window cache."""
    root = ROOT / 'linux/share/monet/store-app'
    files = {store / source.relative_to(root): (source.read_bytes(), 0o644)
             for source in sorted(root.rglob('*')) if source.is_file()
             and '__pycache__' not in source.parts and source.suffix not in ('.qmlc', '.jsc', '.pyc')}
    # Build for the interpreter used by the desktop shortcut and Monet Work.
    with tempfile.TemporaryDirectory(prefix='monet-fusion-cache-') as tmp:
        subprocess.run(['/usr/bin/python3', '-I', '-B', ROOT / 'linux/launchers/cache-fusion.py', tmp],
                       check=True, timeout=30)
        for file in sorted(Path(tmp).rglob('*.pyc')):
            files[store / file.relative_to(tmp)] = (file.read_bytes(), 0o644)
    return files


def cached_source(module, source, mode):
    """Compile the rendered source away from installed files and symlinks."""
    files = {}
    cache = module.parent / '__pycache__' / Path(importlib.util.cache_from_source(str(module))).name
    with tempfile.TemporaryDirectory(prefix='monet-command-cache-') as tmp:
        staged = Path(tmp) / module.name
        staged.write_bytes(source)
        compiled = py_compile.compile(str(staged), cfile=str(Path(tmp) / cache.name), dfile=str(module),
                                      doraise=True, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
        files[cache] = (Path(compiled).read_bytes(), 0o644)
    files[module] = (source, mode)
    return files


def cached_command(helpers, name, source):
    # Stage both before switching the public command.
    module = helpers / (name.replace('-', '_') + '.py')
    files = cached_source(module, source, 0o644)
    files[helpers / name] = ((ROOT / 'linux/launchers' / name).read_bytes(), 0o755)
    return files


def window_launcher(helpers):
    """Keep the repeat-click path precompiled alongside every app host."""
    return cached_source(helpers / 'monet_window.py', (ROOT / 'linux/libexec/monet_window.py').read_bytes(), 0o644)


WINDOW_WIDGETS = ('ScrollInput.qml', 'GlassSettings.qml')


def library_icon_plan(directory):
    """Keep the original paintings outside the theme and any games link to /usr."""
    icons = runpy.run_path(str(ROOT / 'tools/prepare-window-icons.py'))['library_icons']
    return {directory / icon.name: (data, 0o644)
            for icon, data in icons(ROOT / 'linux/share/icons/Monet/apps/scalable')}


def window_icon_plan(system_share=Path('/usr/share')):
    """Preview the package's fast window icons without hiding personal artwork."""
    relative = Path('icons/Monet/apps/scalable')
    local = DATA / relative
    if local.resolve() != local or (DATA / 'icons/Monet/index.theme').exists():
        return {}
    icons = runpy.run_path(str(ROOT / 'tools/prepare-window-icons.py'))['window_icons']
    files = {}
    for source, data in icons(ROOT / 'linux/share' / relative):
        target = local / source.name
        if (system_share / relative / source.name).exists():
            continue
        if any(os.path.lexists(target.with_suffix(suffix)) for suffix in ('.png', '.svg', '.svgz', '.xpm')):
            continue
        files[target] = (data, 0o644)
    return files


def window_widgets(directory):
    """Relative imports from the shared frame must match its QML revision."""
    return {directory / name: ((ROOT / 'linux/share/monet/widgets' / name).read_bytes(), 0o644)
            for name in WINDOW_WIDGETS}


def backup_override(helpers, units):
    """Keep the scheduled check on the preview helper even on older images."""
    backup = str(helpers / 'monet-quick').replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%')
    condition = 'ConditionPathExists=%E/monet/backup.json'
    base = next((path for path in units if path.is_file()), None)
    prefix = '' if base and condition in base.read_text().splitlines() else f'[Unit]\n{condition}\n'
    return f'{prefix}[Service]\nExecStart=\nExecStart="{backup}" backup-auto\n'.encode()


def existing_window_setup(helpers):
    """Keep the native guard only for hosts already using the standalone preview."""
    if not (HELPERS / 'monet_native_preview.py').is_file():
        return False
    for name in ('monet_settings.py', 'monet-settings'):
        host = helpers / name
        if host.is_file() and not host.is_symlink():
            with host.open('rb') as stream:
                return b'\nmonet_native_preview.prepare_process()\n' in stream.read(4096)
    return False


def settings_plan(system_share=Path('/usr/share'), system_helpers=Path('/usr/libexec'), *, native_windows=None):
    """Refresh only Settings and its user-scoped backend, with rollback receipts."""
    files = {}
    private = PRIVATE / 'settings-preview'
    helpers = private / 'libexec'
    files.update(boot_result_plan(helpers))
    def put(path, data, mode=0o644):
        files[path] = (data, mode)
    # Scheduled and manual copies must agree on drive checks and the same lock.
    unit = 'systemd/user/monet-backup.service'
    put(CONFIG / 'systemd/user/monet-backup.service.d/monet-preview.conf',
        backup_override(helpers, (CONFIG / unit, Path('/etc') / unit, system_share.parent / 'lib' / unit)))
    for unit in ('monet-search-compact.service', 'monet-search-prepare.service',
                 'kde-baloo.service.d/monet-search.conf'):
        source = (ROOT / 'linux/systemd/user' / unit).read_text()
        directory = str(private).replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$')
        put(CONFIG / 'systemd/user' / unit, source.replace('@DATADIR@', directory).encode())
    for source in (ROOT / 'linux/share/locale').glob('*/LC_MESSAGES/monet.mo'):
        put(private / source.relative_to(ROOT / 'linux/share'), source.read_bytes())
    for folder in ('widgets', 'games', 'window-buttons', 'settings', 'textures'):
        put(private / 'monet' / folder, system_share / 'monet' / folder)
    # Keep the frame and its relative imports together on a scoped refresh.
    # A missing component sends both links back to the installed OS.
    assets = PRIVATE / 'own-windows/share/monet'
    links = {private / 'monet/widgets': assets / 'widgets-ui',
             private / 'monet/games': assets / 'games'}
    frame = ('MonetWindow', 'WindowGlass', 'WindowNotch', 'LibraryStatus', 'Glyph', 'MouseScroll', 'ScrollInput')
    if (all(link.is_symlink() and link.readlink() == dest for link, dest in links.items())
            and all((assets / 'games' / (name + '.qml')).is_file() for name in frame)
            and (assets / 'widgets').is_symlink() and (assets / 'widgets').readlink() == assets / 'widgets-ui'
            and all((assets / 'widgets-ui' / name).is_file() for name in WINDOW_WIDGETS)):
        for link, dest in links.items():
            put(link, dest)
    for folder in ('settings-app', 'monet_runtime', 'monet_files'):
        for source in (ROOT / 'linux/share/monet' / folder).rglob('*'):
            if source.is_file() and source.suffix not in ('.pyc', '.qmlc', '.jsc'):
                data = source.read_bytes()
                if source.suffix in ('.qml', '.js'):
                    data = data.replace(b'@LIBEXECDIR@/monet-quick', str(helpers / 'monet-quick').encode())
                    data = data.replace(b'@DATADIR@', str(private).encode()).replace(b'@LIBEXECDIR@', str(system_helpers).encode()).replace(b'@BINDIR@', b'/usr/bin')
                put(private / 'monet' / folder / source.relative_to(ROOT / 'linux/share/monet' / folder), data)
    # The display power protocol is compiled into the OS image.
    library = Path('monet/monet_runtime/libmonetdisplaypower.so')
    if (system_share / library).is_file() and private / library not in files:
        put(private / library, system_share / library)
    # Other quick-helper resources continue to resolve to the installed OS.
    for source in (system_share / 'monet').iterdir():
        target = private / 'monet' / source.name
        if source.suffix not in ('.qmlc', '.jsc', '.pyc') and source.name not in ('settings-app', 'monet_runtime', 'monet_files', 'widgets', 'games', 'window-buttons', 'settings', 'textures'):
            put(target, source)
    # Preview the same What's New section that tools/package.sh ships,
    # even when this account is testing Settings on an older deployment.
    put(private / 'monet/release-notes.md', (ROOT / 'RELEASE_NOTES.md').read_bytes())
    # These scripts are consumed by the matching Settings helper/controller.
    for name in ('panel-notch.js', 'panel-layout.js', 'panel-items.js', 'desktop-layouts.js'):
        put(private / 'monet' / name, (ROOT / 'linux/share/monet' / name).read_bytes())
    # Quick also imports a few sibling helpers by __file__. Keep those installed
    # implementations available without requiring an unrelated desktop preview.
    for source in system_helpers.glob('monet*'):
        if source.name not in ('monet-quick', 'monet_quick.py', 'monet-games', 'monet_games.py',
                               'monet-settings', 'monet_settings.py') and source.is_file():
            put(helpers / source.name, source)
    # A Settings-only refresh should preserve the paired download dialog
    # installed by install-window-files-preview, including its review checks.
    store = helpers / 'monet-store'
    paired = PRIVATE / 'own-windows/libexec/monet-store'
    if store.is_symlink() and store.readlink() == paired and paired.is_file():
        put(store, paired)
    quick = status_preview((ROOT / 'linux/libexec/monet-quick').read_bytes())
    # The preview uses the installed icon theme, including its aliases.
    quick = quick.replace(b'@DATADIR@/icons/Monet/apps/scalable',
                          str(system_share / 'icons/Monet/apps/scalable').encode())
    paintings = private / 'monet/paintings'
    files.update(library_icon_plan(paintings))
    quick = quick.replace(b'@DATADIR@/monet/games/paintings', str(paintings).encode())
    quick = quick.replace(b'@DATADIR@/monet/store-app/fusion.py',
                          str(PRIVATE / 'own-windows/share/monet/store-app/fusion.py').encode())
    # Import the preview's read-only status methods. Capability checks and
    # all pkexec calls still target the installed system helper.
    put(helpers / 'monet-security-status.py', (ROOT / 'linux/libexec/monet-secure').read_bytes())
    quick = quick.replace(b'with_name("monet-secure")', b'with_name("monet-security-status.py")')
    usage = helpers / 'monet-files'
    put(usage, (ROOT / 'linux/libexec/monet-files').read_bytes().replace(b'@DATADIR@', str(private).encode())
        .replace(b'@LIBEXECDIR@', str(helpers).encode()), 0o755)
    menu = Path('kio/servicemenus/monet-folder-tools.desktop')
    put(DATA / menu, (ROOT / 'linux/share' / menu).read_bytes().replace(b'@LIBEXECDIR@', str(helpers).encode()), 0o755)
    # Transfers and the extraction dialog load their queues by sibling path.
    # The Store and Files controls must understand the same request tokens.
    for name in ('monet-files-tools', 'monet-file-jobs', 'monet-store-jobs'):
        source = (ROOT / 'linux/libexec' / name).read_bytes()
        put(helpers / name, source.replace(b'@DATADIR@', str(private).encode())
            .replace(b'@BINDIR@', str(helpers).encode()), 0o755)
    files.update(disk_usage_plan(usage, system_share))
    quick = quick.replace(b'@BINDIR@/monet-files', str(usage).encode())
    quick = quick.replace(b'@DATADIR@', str(private).encode()).replace(b'@LIBEXECDIR@', str(system_helpers).encode()).replace(b'@BINDIR@', b'/usr/bin')
    # Saved app shortcuts must still open after the preview is removed.
    quick = quick.replace(b'Exec={LIBEXECDIR}/monet-quick ', b'Exec=' + str(system_helpers / 'monet-quick').encode() + b' ')
    quick = quick.replace(b'Exec="{LIBEXECDIR}/monet-quick" native-run ',
                          b'Exec="' + str(system_helpers / 'monet-quick').encode() + b'" native-run ')
    for name in ('monet-quick', 'monet-settings', 'monet-store', 'monet-files-tools'):
        quick = quick.replace(('{LIBEXECDIR}/' + name).encode(), str(helpers / name).encode())
    files.update(recovery_helpers(helpers, quick))
    # The preview checks the current drive layout without elevation.
    # Only the OS-installed CLI can prepare the disk after approval.
    put(helpers / 'monet-windows-inspect', (ROOT / 'linux/libexec/monet-prepare-windows').read_bytes(), 0o755)
    put(helpers / 'monet-windows-repair', (ROOT / 'tools/repair-beta3-windows.py').read_bytes(), 0o755)
    put(helpers / 'monet-windows-usb', (ROOT / 'linux/libexec/monet-windows-usb').read_bytes(), 0o755)
    shortcut = ROOT / 'linux/share/applications/monet-windows.desktop'
    put(DATA / 'applications' / shortcut.name, shortcut.read_text().replace('@LIBEXECDIR@', str(helpers)).encode())
    put(helpers / 'monet-game-keys', (ROOT / 'linux/libexec/monet-game-keys').read_bytes(), 0o755)
    put(helpers / 'monet-steam-game', (ROOT / 'linux/libexec/monet-steam-game').read_bytes(), 0o755)
    # Settings subclasses the Games request handler. A different version
    # from the installed OS can lose the entire first batch on resume.
    for name in ('monet-games', 'monet-settings'):
        source = (ROOT / 'linux/libexec' / name).read_bytes()
        source = source.replace(b'@DATADIR@', str(private).encode()).replace(b'@LIBEXECDIR@', str(helpers).encode())
        source = status_preview(source.replace(b'@BINDIR@', b'/usr/bin'))
        if name == 'monet-settings':
            if native_windows is None:
                native_windows = existing_window_setup(helpers)
            if native_windows:
                native = runpy.run_path(str(ROOT / 'tools/desktop-preview-native.py'))
                source = native['bootstrap'](source, helpers=HELPERS)
        files.update(cached_command(helpers, name, source))
    files.update(window_launcher(helpers))
    desktop = (ROOT / 'linux/share/applications/monet-settings.desktop').read_text().replace('@LIBEXECDIR@/monet-settings', str(helpers / 'monet-settings'))
    put(DATA / 'applications/monet-settings.desktop', desktop.encode())
    # Existing launch paths (notch, keyboard shortcut, CLI) enter the same host.
    put(HELPERS / 'monet-settings', helpers / 'monet-settings')
    # Existing taskbar/editor launchers can keep this URL across preview installs.
    put(HELPERS / 'layout-editor/monet-settings', helpers / 'monet-settings')
    return files


def steam_plan(helper):
    """Stage the image's hybrid Steam launchers without taking over a personal shortcut."""
    files = {}
    if any(c in str(helper) for c in '"$%`\\\r\n'):
        raise ValueError('Unsupported Steam preview path')
    with tempfile.TemporaryDirectory() as stage:
        subprocess.run(['bash', str(ROOT/'linux/libexec/monet-look'), '--preview-steam', str(helper), stage],
                       check=True, timeout=15)
        for source in Path(stage).glob('*.desktop'):
            target = DATA / 'applications' / source.name
            if target.is_symlink() or target.exists():
                continue
            files[target] = (source.read_bytes(), 0o644)
    return files


def window_frames_plan():
    """Override the active Monet shadow theme without changing window preferences."""
    folder = Path('aurorae/themes/MonetBare')
    return {DATA / folder / source.name: (source.read_bytes(), 0o644)
            for source in (ROOT / 'linux/share' / folder).iterdir() if source.is_file()}


def window_placement_plan(system_helpers=Path('/usr/libexec'), system_config=Path('/etc/xdg')):
    """Update window preferences and restart checkpoints without replacing the OS image."""
    helpers = HELPERS / 'window-placement'
    files = kwin_preview_plan('work')
    # Pair an existing window preview with the palette worker even if the
    # Store itself isn't being refreshed during this placement update.
    store = PRIVATE / 'own-windows/share/monet/store-ui'
    if not store.is_symlink() and (store / 'fusion.py').is_file():
        for name in ('fusion.py', 'fusion_panels.py'):
            worker = ROOT / 'linux/share/monet/store-app' / name
            files[store / name] = (worker.read_bytes(), 0o644)
    folder = ROOT / 'linux/share/kwin/scripts/monet-snap'
    for source in folder.rglob('*'):
        if source.is_file():
            files[DATA / source.relative_to(ROOT / 'linux/share')] = (source.read_bytes(), 0o644)
    # Keep unrelated adapters at their installed revision. recovery_helpers
    # supplies the paired browser, Files, editor and placement readers below.
    for source in system_helpers.glob('monet*'):
        if source.is_file():
            files[helpers / source.name] = (source, None)
    # The checkpoint scheduler and game detector use the same scan policy.
    for name in ('monet-rest', 'monet-work'):
        files[helpers / name] = (render(ROOT / 'linux/libexec' / name), 0o755)
    quick = (ROOT / 'linux/libexec/monet-quick').read_bytes()
    # Use the same Store as Monet Work when repairing pre-upgrade shortcuts.
    quick = quick.replace(b'@DATADIR@/monet/store-app/fusion.py',
                          str(PRIVATE / 'own-windows/share/monet/store-app/fusion.py').encode())
    quick = quick.replace(b'@LIBEXECDIR@', str(system_helpers).encode()).replace(b'@DATADIR@', b'/usr/share')
    files[helpers / 'monet_settings_reads.py'] = standalone_settings_reads()
    files.update(recovery_helpers(helpers, status_preview(quick.replace(b'@BINDIR@', b'/usr/bin'))))
    session = (system_helpers / 'monet-session').read_text()
    restore = '"$LIBEXECDIR/monet-quick" trip-apps-again'
    if session.count(restore) != 1:
        raise ValueError('The installed session does not have the expected restart entry point')
    files[helpers / 'monet-session'] = (session.replace(restore, f'"{helpers / "monet-quick"}" trip-apps-again').encode(), 0o755)
    desktop_path = Path('autostart/monet-session.desktop')
    desktop = CONFIG / desktop_path
    if not desktop.is_file(): desktop = system_config / desktop_path
    lines = desktop.read_text().splitlines(keepends=True)
    commands = [i for i, line in enumerate(lines) if line.startswith('Exec=')]
    if len(commands) != 1 or lines[commands[0]].strip() not in (
            f'Exec={system_helpers / "monet-session"}', f'Exec="{helpers / "monet-session"}"'):
        raise ValueError('Keep the custom session launcher; its restart entry point needs review')
    lines[commands[0]] = f'Exec="{helpers / "monet-session"}"\n'
    files[CONFIG / desktop_path] = (''.join(lines).encode(), 0o644)
    files[CONFIG / 'systemd/user/monet-work.service.d/monet-placement.conf'] = (
        f'[Service]\nExecStart=\nExecStart="{helpers / "monet-work"}"\n'.encode(), 0o644)
    return files


def store_installers(launcher):
    """Keep downloads using the preview even on an OS whose default was Bazaar."""
    entries = {}
    launcher = Path(launcher)
    source = ROOT / 'linux/share/applications'
    program = DATA / 'applications/monet-windows-program.desktop'
    if not program.exists() or any(line.startswith(('Exec=/usr/libexec/monet-quick windows-program ',
            'Exec=/usr/libexec/monet-store --windows-program ', f'Exec={launcher} --windows-program '))
            for line in program.read_text().splitlines()):
        entry = (source / program.name).read_text().replace('@LIBEXECDIR@/monet-store', str(launcher))
        entries[program] = (entry.encode(), 0o644)
    menu = DATA / 'kio/servicemenus' / program.name
    entry = (ROOT / 'linux/share/kio/servicemenus' / menu.name).read_text()
    for helper in ('monet-store', 'monet-quick'):
        entry = entry.replace(f'Exec=@LIBEXECDIR@/{helper} ', f'Exec="{launcher.parent / helper}" ')
    if not menu.is_symlink() and (not menu.exists() or menu.read_text() == entry):
        entries[menu] = (entry.encode(), 0o755)
    for name in ('io.github.kolunmi.Bazaar.desktop', 'org.kde.discover.desktop'):
        alias = DATA / 'applications' / name
        if not alias.is_file() or alias.is_symlink():
            continue
        lines = alias.read_text().splitlines()
        if 'X-Monet=true' not in lines or 'Exec=/usr/libexec/monet-store %u' not in lines:
            continue
        lines[lines.index('Exec=/usr/libexec/monet-store %u')] = f'Exec={launcher} %u'
        entries[alias] = (('\n'.join(lines) + '\n').encode(), 0o644)
    return entries


def plan(monitor_bundle=None, monet_prefix=None, dock_bundle=None, native_bundles=None):
    import importlib.util
    spec = importlib.util.spec_from_file_location('connector_package', ROOT / 'browser/monet-passwords/package.py')
    connector = importlib.util.module_from_spec(spec); spec.loader.exec_module(connector)
    connector_data = connector.verify(ROOT)
    files = {}
    prefix = cli_prefix(monet_prefix)
    bindir = prefix / 'bin' if prefix else Path('/usr/bin')
    def render(source, **kwargs):
        kwargs.setdefault('bindir', bindir)
        return globals()['render'](source, **kwargs)
    monitor_binary = None
    if monitor_bundle:
        import importlib.util
        spec = importlib.util.spec_from_file_location('monitor_bundle', ROOT / 'image/task-manager/bundle.py')
        bundle = importlib.util.module_from_spec(spec); spec.loader.exec_module(bundle)
        monitor_binary = bundle.verified_binary(monitor_bundle)

    def add(target, data, mode=0o644):
        files[target] = (data, mode)
    if dock_bundle:
        import importlib.util
        spec = importlib.util.spec_from_file_location('dock_bundle', ROOT / 'image/dock/bundle.py')
        bundle = importlib.util.module_from_spec(spec); spec.loader.exec_module(bundle)
        plugins = bundle.verified_binaries(Path(dock_bundle))
        dock = PRIVATE / 'dock'
        for plugin in plugins:
            add(dock / 'plugins/plasma/applets' / plugin.name, plugin.read_bytes(), 0o755)
        add(dock / 'runtime.json', (Path(dock_bundle) / 'runtime.json').read_bytes())
        for name in ('preview.py', 'bundle.py'):
            add(dock / name, (ROOT / 'image/dock' / name).read_bytes())
        add(CONFIG / 'systemd/user/plasma-plasmashell.service.d/monet-dock.conf',
            ('[Service]\nExecStart=\nExecStart=/usr/bin/python3 "' + str(dock / 'preview.py') + '"\n').encode())
    if prefix:
        add(STATE / 'monet/desktop-preview/cli-prefix', (str(prefix) + '\n').encode(), 0o600)
        shortcut = Path('applications/monet-windows.desktop')
        source = DATA / shortcut if (DATA / shortcut).exists() else Path('/usr/share') / shortcut
        if source.exists():
            lines = source.read_text().splitlines(keepends=True)
            for i, line in enumerate(lines):
                if line.startswith('Exec=') and ' windows' in line:
                    command, args = line.split(' windows', 1)
                    if command.endswith('/monet') or command == 'Exec=monet':
                        lines[i] = f'Exec={bindir}/monet windows{args}'
            add(DATA / shortcut, ''.join(lines).encode())
    if monitor_binary:
        add(HELPERS / 'plasma-systemmonitor', monitor_binary.read_bytes(), 0o755)
        add(HELPERS / 'monet-monitor/nvidia-smi', HELPERS / 'monet-graphics-use')
        add(HELPERS / 'monet-monitor/libmonet-processcore.so', (monitor_bundle / 'libmonet-processcore.so').read_bytes())
        add(HELPERS / 'libPlasmaSystemMonitorPage.so', (monitor_bundle / 'libPlasmaSystemMonitorPage.so').read_bytes(), 0o755)
        for name in ('runtime.json', 'source.tar.xz', 'README.md'):
            add(PRIVATE / 'task-manager' / name, (monitor_bundle / name).read_bytes())
    files.update(window_launcher(HELPERS))
    files.update(library_icon_plan(PRIVATE / 'monet/paintings'))
    for name in LOCAL:
        add(HELPERS / name, render(ROOT / 'linux/libexec' / name,
            private_data=name in {'monet-settings', 'monet-games', 'monet-store', 'monet-passwords', 'monet-passwords-browser', 'monet-keep-awake', 'monet-brightness'},
            local_helpers=name in {'monet-settings', 'monet-games', 'monet-store', 'monet-light', 'monet-passwords', 'monet-passwords-browser'}), 0o755)
    # Status probes use the new reader. Privileged actions still use the system helper.
    add(HELPERS / 'monet-secure', (ROOT / 'linux/libexec/monet-secure').read_bytes())
    for source in (ROOT / 'linux/share/monet/monet_runtime').glob('*.py'):
        add(PRIVATE / 'monet/monet_runtime' / source.name, source.read_bytes())
    library = Path('/usr/share/monet/monet_runtime/libmonetdisplaypower.so')
    if library.is_file():
        add(PRIVATE / 'monet/monet_runtime' / library.name, library)
    add(HELPERS / 'monet_region.py', (ROOT / 'setup/monet_setup/region.py').read_bytes())
    add(BIN / 'monet-files', HELPERS / 'monet-files')
    files.update(disk_usage_plan(BIN / 'monet-files'))
    for source in (ROOT / 'linux/share/monet/monet_files').glob('*.py'):
        add(DATA / 'monet/monet_files' / source.name, source.read_bytes())
    for name in ('stacks.js', 'transfers.js', 'bar-defaults.js'):
        add(DATA / 'monet' / name, render(ROOT / 'linux/share/monet' / name, local_helpers=True))
    add(DATA / 'applications/monet-archive.desktop', render(ROOT / 'linux/share/applications/monet-archive.desktop', local_helpers=True))
    add(DATA / 'applications/monet-find-files.desktop', render(ROOT / 'linux/share/applications/monet-find-files.desktop', bindir=BIN))
    add(DATA / 'applications/monet-office.desktop', render(ROOT / 'linux/share/applications/monet-office.desktop', bindir=BIN))
    add(CONFIG / 'systemd/user/monet-fresh.service', render(ROOT / 'linux/systemd/user/monet-fresh.service', local_helpers=True))
    # Layout packages are resolved as a unit. Keep installed logout and other
    # unrelated files while replacing only Monet's current layout instructions.
    for name in ('org.monet.desktop', 'org.monet.smoke.desktop'):
        folder = Path('plasma/look-and-feel') / name
        installed = DATA / folder if (DATA / folder / 'metadata.json').exists() else Path('/usr/share') / folder
        for source in installed.rglob('*'):
            if source.is_file(): add(DATA / folder / source.relative_to(installed), source.read_bytes())
        layout = Path('contents/layouts/org.kde.plasma.desktop-layout.js')
        add(DATA / folder / layout, render(ROOT / 'linux/share' / folder / layout, local_helpers=True))
        for source in (ROOT / 'linux/share/monet/logout').iterdir():
            if source.is_file(): add(DATA / folder / 'contents/logout' / source.name, source.read_bytes())
    for source in (ROOT / 'linux/share/locale').glob('*/LC_MESSAGES/monet.mo'):
        add(DATA / source.relative_to(ROOT / 'linux/share'), source.read_bytes())
        add(PRIVATE / source.relative_to(ROOT / 'linux/share'), source.read_bytes())
    add(DATA / 'dbus-1/services/org.monet.KeepAwake.service',
        render(ROOT / 'linux/share/dbus-1/services/org.monet.KeepAwake.service', local_helpers=True))
    add(CONFIG / 'systemd/user/monet-keep-awake.service',
        render(ROOT / 'linux/systemd/user/monet-keep-awake.service', local_helpers=True))
    add(CONFIG / 'systemd/user/monet-brightness.service',
        render(ROOT / 'linux/systemd/user/monet-brightness.service', local_helpers=True))
    files.update(boot_result_plan(HELPERS))
    # Keep the timer and the earlier 20-game-keys.conf intact. The memory
    # check and game priority service share the same process discovery code.
    for service, command in (('monet-priority', 'monet-priority'), ('monet-rest', 'monet-rest-check')):
        add(CONFIG / f'systemd/user/{service}.service.d/30-desktop-preview.conf',
            f'[Service]\nExecStart=\nExecStart="{HELPERS}/{command}"\n'.encode())
    add(CONFIG / 'systemd/user/graphical-session.target.wants/monet-brightness.service',
        CONFIG / 'systemd/user/monet-brightness.service')
    # Preserve the installed launch command and all existing desktop metadata.
    # KWin's supported per-application declaration enables minimized-window
    # notifications; it does not disable compositor permission checks.
    monitor = Path('applications/org.kde.plasma-systemmonitor.desktop')
    source = DATA / monitor if (DATA / monitor).exists() else Path('/usr/share') / monitor
    if source.exists():
        text = source.read_text()
        lines = text.splitlines(keepends=True)
        start = lines.index('[Desktop Entry]\n') + 1
        end = next((i for i in range(start, len(lines)) if lines[i].startswith('[')), len(lines))
        # KWin matches this capability to the canonical executable path, not a
        # PATH-relative Exec name. Preserve arguments and custom commands.
        executable = shutil.which('plasma-systemmonitor')
        if executable:
            for i in range(start, end):
                if lines[i].rstrip() == 'Exec=plasma-systemmonitor' or lines[i].startswith('Exec=plasma-systemmonitor '):
                    lines[i] = lines[i].replace('Exec=plasma-systemmonitor', 'Exec=' + str(Path(executable).resolve()), 1)
        if monitor_binary and source != DATA / monitor and not any(line.startswith('X-Monet=') for line in lines[start:end]):
            lines.insert(start, 'X-Monet=true\n')
            end += 1
        key = 'X-KDE-Wayland-Interfaces='
        entry = next((i for i in range(start, end) if lines[i].startswith(key)), None)
        interfaces = lines[entry].strip()[len(key):].split(',') if entry is not None else []
        if 'org_kde_plasma_window_management' not in interfaces:
            interfaces.append('org_kde_plasma_window_management')
        value = key + ','.join(interfaces) + '\n'
        if entry is None: lines.insert(start, value)
        else: lines[entry] = value
        add(DATA / monitor, normalized_monitor(''.join(lines).encode(), installing_binary=bool(monitor_binary)))
    files.update(utility_launchers())
    for source in (ROOT / 'linux/share/monet/passwords').glob('*.py'):
        add(PRIVATE / 'monet/passwords' / source.name, source.read_bytes())
    add(PRIVATE / 'monet/passwords/connector.xpi', connector_data)
    for source in (ROOT / 'linux/share/monet/settings-app').rglob('*'):
        if source.is_file():
            add(PRIVATE / 'monet/settings-app' / source.relative_to(ROOT / 'linux/share/monet/settings-app'), source.read_bytes())
    files.update(store_ui_plan(PRIVATE / 'monet/store-app'))
    # Settings artwork stays shared with the installed OS, without duplicating it.
    for name in ('settings', 'store', 'textures', 'window-buttons'):
        add(PRIVATE / 'monet' / name, Path('/usr/share/monet') / name)
    # Copy the shared frame as well as its callers. Keep the old private games
    # symlink replaceable without ever writing through it into /usr/share.
    files.update(window_widgets(DATA / 'monet/widgets'))
    # QML resolves ../widgets from the private games URL, before following its
    # symlink into the shared account data directory.
    add(PRIVATE / 'monet/widgets', DATA / 'monet/widgets')
    for source in (ROOT / 'linux/share/monet/games').rglob('*'):
        if source.is_file():
            add(DATA / 'monet/games' / source.relative_to(ROOT / 'linux/share/monet/games'),
                render(source, local_helpers=True) if source.suffix in {'.qml', '.js'} else source.read_bytes())
    add(PRIVATE / 'monet/games', DATA / 'monet/games')
    add(DATA / 'monet/window-buttons', Path('/usr/share/monet/window-buttons'))
    add(DATA / 'monet/textures', Path('/usr/share/monet/textures'))
    wallpaper = ROOT / 'linux/share/plasma/wallpapers/org.monet.hours'
    for source in wallpaper.rglob('*'):
        if source.is_file():
            add(DATA / source.relative_to(ROOT / 'linux/share'), render(source, local_helpers=True)
                if source.suffix in {'.qml', '.js'} else source.read_bytes())
    add(DATA / 'plasma/wallpapers/org.monet.hours/contents/ui/TaskManagerAction.qml',
        render(ROOT / 'linux/share/monet/widgets/TaskManagerAction.qml', local_helpers=True))
    add(DATA / 'plasma/wallpapers/org.monet.hours/contents/ui/SessionActivity.qml',
        render(ROOT / 'linux/share/monet/widgets/SessionActivity.qml', local_helpers=True))
    # Shared fixes must reach desktop widgets too: the lowest-ID desktop
    # widget coordinates layout persistence for the whole containment.
    for source_dir in sorted((ROOT / 'linux/share/plasma/plasmoids').glob('org.monet.*')):
        dest = DATA / 'plasma/plasmoids' / source_dir.name
        for source in source_dir.rglob('*'):
            if source.is_file():
                add(dest / source.relative_to(source_dir), render(source, local_helpers=True)
                    if source.suffix in {'.qml', '.js'} else source.read_bytes())
        for source in (ROOT / 'linux/share/monet/widgets').iterdir():
            if source.is_file(): add(dest / 'contents/ui' / source.name, render(source, local_helpers=True))
    sensor_catalog = Path('ksysguard/sensorfaces/org.monet.performance/contents/ui/SensorCatalog.qml')
    add(DATA / 'plasma/plasmoids/org.monet.system/contents/ui/SensorCatalog.qml',
        (ROOT / 'linux/share' / sensor_catalog).read_bytes())
    # A shell package is resolved as a unit. Copy the installed package so this
    # account can use the updated gallery without masking unrelated shell files.
    shell = Path('plasma/shells/org.kde.plasma.desktop')
    source_shell = DATA / shell if (DATA / shell / 'metadata.json').exists() else Path('/usr/share') / shell
    for source in source_shell.rglob('*'):
        if source.is_file(): add(DATA / shell / source.relative_to(source_shell), source.read_bytes())
    logout = shell / 'contents/logout'
    fallback = source_shell / 'contents/logout/KdeLogout.qml'
    if not fallback.exists(): fallback = source_shell / 'contents/logout/Logout.qml'
    if fallback.exists():
        add(DATA / logout / 'KdeLogout.qml', fallback.read_bytes())
        for source, target in (('ShellLogout.qml', 'Logout.qml'), ('Logout.qml', 'MonetLogout.qml'),
                               ('PowerMark.qml', 'PowerMark.qml'), ('timer.js', 'timer.js'), ('monet.svg', 'monet.svg')):
            add(DATA / logout / target, (ROOT / 'linux/share/monet/logout' / source).read_bytes())
    add(DATA / 'monet/panel/WindowControls.qml',
        (ROOT / 'linux/share/monet/panel/WindowControls.qml').read_bytes())
    gallery = render(ROOT / 'linux/share/monet/explorer/MonetWidgetExplorer.qml', bindir=BIN)
    gallery = gallery.replace(b'file:///usr/share/monet/panel', ('file://' + str(DATA / 'monet/panel')).encode())
    add(DATA / shell / 'contents/explorer/MonetWidgetExplorer.qml', gallery)
    for name in ('MonetLockScreen.qml', 'LockScreen.qml', 'CleaningScreen.qml'):
        add(DATA / shell / 'contents/lockscreen' / name,
            (ROOT / 'linux/share/monet/lockscreen' / name).read_bytes())
    add(DATA / shell / 'contents/lockscreen/ClockFormat.qml',
        (ROOT / 'linux/share/monet/widgets/ClockFormat.qml').read_bytes())
    files.update(window_icon_plan())
    for name in ('chatgpt', 'org.inkscape.Inkscape', 'org.keepassxc.KeePassXC'):
        path = Path('icons/Monet/apps/scalable') / (name + '.svg')
        add(DATA / path, (ROOT / 'linux/share' / path).read_bytes())
    wanted = {'ChatGPT', 'inkscape', 'keepassxc', 'google-chrome-stable', 'google-chrome-beta', 'google-chrome-unstable'}
    for line in (ROOT / 'linux/share/icons/Monet/aliases').read_text().splitlines():
        alias, target = line.split()
        if Path(alias).stem in wanted:
            # An absolute target also works when only the new paintings are user-local.
            candidate = DATA / 'icons/Monet' / Path(alias).parent / target
            target_path = candidate if candidate in files else Path('/usr/share/icons/Monet') / Path(alias).parent / target
            add(DATA / 'icons/Monet' / alias, target_path)
    files.update(graphics_preview())
    for folder in ('ksysguard/sensorfaces', 'plasma-systemmonitor'):
        for source in (ROOT / 'linux/share' / folder).rglob('*'):
            if source.is_file(): add(DATA / source.relative_to(ROOT / 'linux/share'),
                render(source, local_helpers=True) if source.suffix == '.qml' else source.read_bytes())
    for source in (ROOT / 'linux/share/locale').glob('*/LC_MESSAGES/plasma-systemmonitor.mo'):
        add(DATA / source.relative_to(ROOT / 'linux/share'), source.read_bytes())
    for name in ('monet-folder-tools.desktop', 'monet-find.desktop', 'monet-local-app.desktop', 'monet-archive-apps.desktop', 'monet-archive-open.desktop'):
        # KIO trusts user-owned service menus only when marked executable.
        add(DATA / 'kio/servicemenus' / name, render(ROOT / 'linux/share/kio/servicemenus' / name, local_helpers=True), 0o755)
    add(DATA / 'applications/monet-settings.desktop', render(ROOT / 'linux/share/applications/monet-settings.desktop', local_helpers=True))
    add(DATA / 'applications/monet-passwords.desktop', render(ROOT / 'linux/share/applications/monet-passwords.desktop', local_helpers=True))
    # Session restore/return notifications must use the same Settings runtime
    # as search. Otherwise the old system instance captures all later opens.
    add(CONFIG / 'autostart/monet-session.desktop', render(ROOT / 'linux/autostart/monet-session.desktop', local_helpers=True))
    for name in ('monet-store.desktop', 'org.kde.discover.desktop', 'io.github.kolunmi.Bazaar.desktop'):
        target = DATA / 'applications' / name
        if not target.exists() and name != 'monet-store.desktop':
            continue
        source = target if target.exists() else ROOT / 'linux/share/applications/monet-store.desktop'
        lines = source.read_text().splitlines(keepends=True)
        in_entry = False
        for i, line in enumerate(lines):
            if line.startswith('['):
                in_entry = line.strip() == '[Desktop Entry]'
            if in_entry:
                for command in ('/usr/libexec/monet-store', '@LIBEXECDIR@/monet-store'):
                    if line.rstrip() == 'Exec=' + command or line.startswith('Exec=' + command + ' '):
                        lines[i] = line.replace('Exec=' + command, 'Exec=' + str(HELPERS / 'monet-store'), 1)
        # Keep names, icons, arguments, actions and custom launch commands.
        add(target, ''.join(lines).encode())
    files.update(store_installers(HELPERS / 'monet-store'))
    for name in ('monet-password-offers.service', 'monet-frames.path', 'monet-frames.service', 'monet-light.timer', 'monet-light.service',
                 'monet-light.path', 'monet-light-retry.timer', 'monet-light-sync.service', 'monet-listening.service',
                 'monet-game-names.path', 'monet-game-names.service'):
        text = render(ROOT / 'linux/systemd/user' / name).decode()
        for helper in ('monet-quick', 'monet-look', 'monet-light', 'monet-passwords'):
            text = text.replace('/usr/libexec/' + helper, str(HELPERS / helper))
        add(CONFIG / 'systemd/user' / name, text.encode())
    nvidia = Path(r'app-nvidia\x2dsettings\x2dload@autostart.service.d/monet-saved-settings.conf')
    add(CONFIG / 'systemd/user' / nvidia, (ROOT / 'linux/systemd/user/monet-nvidia-settings.conf').read_bytes())
    files.update(steam_plan(HELPERS / 'monet-quick'))
    if native_bundles:
        spec = importlib.util.spec_from_file_location('desktop_preview_native', ROOT / 'tools/desktop-preview-native.py')
        native = importlib.util.module_from_spec(spec); spec.loader.exec_module(native)
        # Validate the complete native set before returning any installation plan.
        native.extend(SimpleNamespace(ROOT=ROOT, DATA=DATA, CONFIG=CONFIG, HELPERS=HELPERS, PRIVATE=PRIVATE), files, Path(native_bundles))
    # Compile after any native bootstrap edits. Publish each command last.
    for name in ('monet-games', 'monet-store', 'monet-settings'):
        source, _ = files.pop(HELPERS / name)
        files.update(cached_command(HELPERS, name, source))
    return files


def restore(receipt):
    info = json.loads(receipt.read_text()); kept = []
    for row in reversed(info['files']):
        target = Path(row['path'])
        if digest(target) != row['after']:
            kept.append(str(target)); continue
        if (row.get('after_mode') is not None and target.exists() and not target.is_symlink()
                and stat.S_IMODE(target.stat().st_mode) != row['after_mode']):
            kept.append(str(target)); continue
        if target.exists() or target.is_symlink(): target.unlink()
        if row['before'] is not None:
            saved = receipt.parent / row['backup']
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(saved, target, follow_symlinks=False)
    print(json.dumps({'restored': str(receipt), 'preserved_edits': kept}, indent=2))


def preview_roots():
    return DATA, CONFIG, HELPERS, BIN, STATE / 'monet/desktop-preview'


def recorded_previews():
    """Validated receipt history, including already-retired package paths."""
    rows = {}
    # Older previews included live download and input caches in mixed receipts.
    # Never unwind regenerated state or give the installer general cache access.
    caches = {Path.home() / '.cache', Path(os.environ.get('XDG_CACHE_HOME') or '')}
    runtime_files = {cache / name for cache in caches if cache.is_absolute() and '..' not in cache.parts
                     for name in ('monet/windows-usb/ready', 'ibus/bus/registry', 'ibus/bus/registry.monet')}
    roots = preview_roots()
    receipts = [*(STATE / 'monet/desktop-preview').glob('*/receipt.json'),
                *(STATE / 'monet/local-test-install').glob('*/receipt.json')]
    for receipt in sorted(receipts, key=lambda path: path.parent.name):
        for row in json.loads(receipt.read_text())['files']:
            # The first laptop installer separately recorded newly seeded user
            # preferences. Those are now their choices, not preview payloads to
            # unwind when the full OS update replaces the account overrides.
            if receipt.parent.parent.name == 'local-test-install' and row.get('backup', '').startswith('config-'):
                continue
            target = Path(row['path'])
            if receipt.parent.parent.name == 'desktop-preview' and target in runtime_files:
                continue
            # Receipts are account-local data, never authority for arbitrary paths.
            if '..' in target.parts or not any(root in target.parents for root in roots):
                raise ValueError(f'Preview receipt is outside the managed account paths: {target}')
            backup = row.get('backup', '')
            if not backup or backup == '..' or Path(backup).name != backup:
                raise ValueError(f'Invalid preview backup name in {receipt}')
            rows.setdefault(target, []).append((receipt, row))
    return rows


def retirement_entry(target, roots):
    """Preserve replacements such as a directory in place of a preview link."""
    try:
        parent = target.parent.resolve()
        if not any(parent.is_relative_to(root) for root in roots):
            return None
        mode = target.lstat().st_mode
    except FileNotFoundError:
        return None, None
    except (NotADirectoryError, RuntimeError):
        return None
    if stat.S_ISLNK(mode):
        return 'link:' + os.readlink(target), None
    if stat.S_ISREG(mode):
        return digest(target), stat.S_IMODE(mode)
    return None


def retirement_plan():
    """Replay receipts backwards in memory; never discard an unrecorded edit."""
    rows = recorded_previews()
    changes, kept = {}, []
    roots = tuple(root.resolve() for root in preview_roots())
    for target, history in rows.items():
        entry = retirement_entry(target, roots)
        if entry is None:
            kept.append(str(target))
            continue
        current, current_mode = value, value_mode = entry
        source = None
        for receipt, row in reversed(history):
            if value != row['after']:
                continue
            if row.get('after_mode') is not None and value_mode != row['after_mode']:
                # A later permission edit is personal, even with identical bytes.
                break
            source = receipt.parent / row['backup'] if row['before'] is not None else None
            if source is not None and digest(source) != row['before']:
                raise ValueError(f'Preview backup is missing or changed: {source}')
            value = row['before']
            value_mode = stat.S_IMODE(source.stat().st_mode) if source is not None and not source.is_symlink() else None
        if current == value and current_mode == value_mode:
            if current is not None: kept.append(str(target))
        else:
            changes[target] = (current, source)
    return changes, kept


def is_preview_launcher(path):
    # D-Bus activation files are launchers too: leaving one behind shadows the
    # system service and tries to execute a preview binary we just retired.
    return (any(path.is_relative_to(root) for root in
                (DATA / 'applications', DATA / 'dbus-1/services',
                 CONFIG / 'autostart', CONFIG / 'systemd/user'))
            or path.is_relative_to(BIN)
            or path == CONFIG / 'environment.d/90-monet-graphics-preview.conf'
            or path == STATE / 'monet/desktop-preview/cli-prefix')


def prune_preview_directories(launchers_only=False):
    # KPackage treats even an empty user package folder as an override. Leaving
    # one behind hides /usr/share's valid shell and can crash Plasma at sign-in.
    roots = preview_roots()
    parents = set()
    for target in recorded_previews():
        if launchers_only and not is_preview_launcher(target):
            continue
        parent = target.parent
        while parent not in roots and any(parent.is_relative_to(root) for root in roots):
            parents.add(parent)
            parent = parent.parent
    removed = 0
    for parent in sorted(parents, key=lambda path: len(path.parts), reverse=True):
        if parent.is_symlink():
            continue
        if not any(parent.resolve().is_relative_to(root.resolve()) for root in roots):
            continue
        try:
            parent.rmdir()  # Only empty directories; personal contents always win.
            removed += 1
        except OSError:
            pass
    return removed


def running_monet_version(version, release=Path('/usr/lib/os-release')):
    """VERSION identifies Monet; VERSION_ID deliberately identifies Fedora."""
    values = dict(line.split('=', 1) for line in release.read_text().splitlines() if '=' in line)
    return values.get('NAME', '').strip('"') == 'Monet' and values.get('VERSION', '').strip('"') == version


def retire(apply_changes=False, launchers_only=False):
    changes, kept = retirement_plan()
    if launchers_only:
        # Keep payloads used by the currently running desktop until its next
        # start. Retiring entry points first lets systemd load the OS's units.
        changes = {path: value for path, value in changes.items() if is_preview_launcher(path)}
    result = {'retired_files': len(changes), 'preserved_edits': kept, 'applied': apply_changes}
    if apply_changes and changes:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        backup = STATE / 'monet/preview-retirement' / stamp
        backup.mkdir(parents=True, mode=0o700)
        receipt = backup / 'receipt.json'
        info = {'source': str(ROOT), 'files': []}
        # Children before a preview-owned symlink; restoration reverses this.
        roots = tuple(root.resolve() for root in preview_roots())
        for target in sorted(changes, key=lambda path: len(path.parts), reverse=True):
            before, source = changes[target]
            # A personal edit between review and application always wins.
            entry = retirement_entry(target, roots)
            if entry is None or entry[0] != before:
                kept.append(str(target)); continue
            after = digest(source) if source is not None else None
            row = dict(path=str(target), before=before, after=after, backup=str(len(info['files'])),
                       before_mode=entry[1],
                       after_mode=stat.S_IMODE(source.stat().st_mode) if source is not None and not source.is_symlink() else None)
            if before is not None: shutil.copy2(target, backup / row['backup'], follow_symlinks=False)
            info['files'].append(row)
            receipt.write_text(json.dumps(info, indent=2)); receipt.chmod(0o600)
            if target.exists() or target.is_symlink(): target.unlink()
            if source is not None: shutil.copy2(source, target, follow_symlinks=False)
        result.update(receipt=str(receipt), retired_files=len(info['files']))
    if apply_changes:
        result['removed_empty_directories'] = prune_preview_directories(launchers_only)
    print(json.dumps(result, indent=2))


def source_only(files):
    """Remove adjacent bytecode whenever a source preview owns that URL."""
    files = dict(files)
    for target in tuple(files):
        if target.suffix in {'.qml', '.js', '.mjs'}:
            cache = Path(str(target) + 'c')
            files.pop(cache, None)
            if cache.exists() or cache.is_symlink():
                files[cache] = (None, None)
    return files


def apply(files):
    files = source_only(files)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    backup = STATE / 'monet/desktop-preview' / stamp
    backup.mkdir(parents=True, mode=0o700); receipt = backup / 'receipt.json'
    info = {'source': str(ROOT), 'files': []}
    for target, (data, mode) in files.items():
        after = None if data is None else 'link:' + str(data) if isinstance(data, Path) else hashlib.sha256(data).hexdigest()
        before = digest(target)
        before_mode = stat.S_IMODE(target.stat().st_mode) if target.exists() and not target.is_symlink() else None
        after_mode = None if data is None or isinstance(data, Path) else mode
        if before == after and (isinstance(data, Path) or before_mode == after_mode): continue
        row = {'path': str(target), 'before': before, 'after': after, 'backup': str(len(info['files'])),
               'before_mode': before_mode, 'after_mode': after_mode}
        if before is not None: shutil.copy2(target, backup / row['backup'], follow_symlinks=False)
        info['files'].append(row); receipt.write_text(json.dumps(info, indent=2)); receipt.chmod(0o600)
        if data is None:
            target.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + '.monet-preview-tmp')
        if temporary.exists() or temporary.is_symlink(): raise FileExistsError(temporary)
        if isinstance(data, Path): temporary.symlink_to(data)
        else:
            temporary.write_bytes(data); temporary.chmod(mode)
        temporary.replace(target)
    receipt.write_text(json.dumps(info, indent=2))
    receipt.chmod(0o600)
    print(json.dumps({'installed_files': len(info['files']), 'receipt': str(receipt)}, indent=2))


def user_unit_state():
    """Include the native desktop and Files preview drop-ins."""
    units = CONFIG / 'systemd/user'
    return [digest(path) for path in (
        CONFIG / 'environment.d/90-monet-graphics-preview.conf',
        units / 'monet-light.timer',
        units / 'monet-light.path',
        units / 'monet-light.service',
        units / 'monet-light-retry.timer',
        units / 'monet-rest.service.d/30-desktop-preview.conf',
        units / 'monet-search-compact.service',
        units / 'monet-search-prepare.service',
        units / 'kde-baloo.service.d/monet-search.conf',
        units / 'monet-backup.service.d/monet-preview.conf',
        units / 'monet-this-pc.service.d/monet-preview.conf',
        units / 'plasma-plasmashell.service.d/monet-native.conf',
        units / 'plasma-dolphin.service.d/monet-native.conf',
        units / 'plasma-xdg-desktop-portal-kde.service.d/monet-file-dialogs.conf',
    )]


def reload_user_units(previous, *, force=False):
    if not force and previous == user_unit_state():
        return
    # Offline accounts read the new units at login. A private D-Bus alone
    # doesn't imply a user manager is running in this session.
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    if runtime and not (Path(runtime) / 'systemd/private').is_socket():
        return
    subprocess.run(['systemctl', '--user', 'daemon-reload'], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--apply', action='store_true')
    group.add_argument('--restore', type=Path)
    group.add_argument('--reload-work', action='store_true', help='Reload the installed, active Monet Work script without signing out')
    group.add_argument('--reload-titles', action='store_true', help='Reload an installed, active title preview in the running desktop')
    parser.add_argument('--retire', action='store_true', help='Retire recorded account previews; combine with --apply to make changes')
    parser.add_argument('--launchers-only', action='store_true', help='With --retire: keep live desktop payloads until the next sign-in')
    parser.add_argument('--after-version', help='With --retire: defer until this Monet VERSION is running')
    parser.add_argument('--task-manager-bundle', type=Path)
    parser.add_argument('--dock-bundle', type=Path)
    parser.add_argument('--native-bundles', type=Path, help='Matching activity, launcher, dock, Files and Archives bundles')
    parser.add_argument('--notch', action='store_true', help='Update only the notch and its pad service, preserving desktop preferences')
    parser.add_argument('--zen-notch', action='store_true', help='Add Zen native-header notch support for the next browser launch, preserving profiles')
    parser.add_argument('--settings', action='store_true', help='Update only Settings and its user-scoped backend')
    parser.add_argument('--menu-search', action='store_true', help='Use the Settings preview for Applications search at the next sign-in. Requires --settings')
    parser.add_argument('--notification-bundle', type=Path, help='Runtime-checked notification applet; requires --settings')
    parser.add_argument('--editor', action='store_true', help='Update the taskbar and notch editor and its Settings entry point')
    parser.add_argument('--window-frames', action='store_true', help='Update Monet window shadows without changing the selected theme; may be combined with --notch')
    parser.add_argument('--window-placement', action='store_true', help='Update window geometry and restart checkpoints; KWin loads the script at the next sign-in')
    parser.add_argument('--titles', action='store_true', help='Update the dropdown window controls')
    parser.add_argument('--task-manager', action='store_true', help='Update only Task Manager views and startup controls')
    parser.add_argument('--pointer-shortcuts-bundle', type=Path, help='Runtime-checked mouse shortcut preview bundle')
    parser.add_argument('--panel-editor-bundle', type=Path, help='Runtime-checked inline widget settings module; requires --editor')
    parser.add_argument('--monet-prefix', type=Path, help='Root-owned tested CLI preview; remembered for future previews')
    args = parser.parse_args()
    if (args.reload_titles or args.reload_work) and any(value for name, value in vars(args).items()
                                                       if name not in ('reload_titles', 'reload_work')):
        parser.error('Reload a KWin preview separately from installation')
    if args.notification_bundle and not args.settings: parser.error('--notification-bundle requires --settings')
    if args.menu_search and not args.settings: parser.error('--menu-search requires --settings')
    if args.settings and (args.restore or args.retire or args.zen_notch or args.notch or args.editor or args.titles or args.task_manager or args.window_frames or args.window_placement or args.native_bundles or args.monet_prefix or args.panel_editor_bundle or args.pointer_shortcuts_bundle or args.task_manager_bundle or args.dock_bundle):
        parser.error('--settings cannot be combined with another preview target')
    if args.panel_editor_bundle and not args.editor: parser.error('--panel-editor-bundle requires --editor')
    if args.retire and args.restore: parser.error('--retire cannot be combined with --restore')
    if args.launchers_only and not args.retire: parser.error('--launchers-only requires --retire')
    if args.after_version and not args.retire: parser.error('--after-version requires --retire')
    if (args.zen_notch or args.notch or args.window_frames or args.editor or args.titles or args.task_manager or args.pointer_shortcuts_bundle) and (args.retire or args.restore or args.task_manager_bundle or args.dock_bundle or args.native_bundles or args.monet_prefix):
        parser.error('Scoped desktop previews cannot be combined with native bundles or restoration')
    previous_units = user_unit_state()
    if args.reload_titles or args.reload_work:
        print(json.dumps(reload_kwin_preview('titles' if args.reload_titles else 'work'), indent=2))
    elif args.after_version and not running_monet_version(args.after_version):
        print(json.dumps({'deferred': True, 'version': args.after_version}))
    elif args.retire: retire(args.apply, args.launchers_only)
    elif args.restore: restore(args.restore)
    elif args.zen_notch or args.notch or args.window_frames or args.window_placement or args.editor or args.titles or args.task_manager or args.pointer_shortcuts_bundle:
        files = notch_plan() if args.notch else {}
        if args.zen_notch: files.update(zen_notch_plan())
        if args.window_frames: files.update(window_frames_plan())
        if args.window_placement: files.update(window_placement_plan())
        if args.editor:
            bundle = args.panel_editor_bundle or PRIVATE / 'editor/monet/panel/native'
            if not (bundle / 'runtime.json').is_file():
                parser.error('--editor needs a matching inline settings bundle; pass --panel-editor-bundle PATH')
            # Validate a retained preview too: never ship a QML host whose native
            # module is missing or built against a different desktop runtime.
            files.update(panel_editor_preview_plan(bundle))
            files.update(editor_plan())
        if args.titles: files.update(titles_plan())
        if args.task_manager: files.update(task_manager_plan())
        if args.pointer_shortcuts_bundle: files.update(pointer_preview_plan(args.pointer_shortcuts_bundle))
        if args.apply:
            apply(files)
            if args.zen_notch:
                subprocess.run(['systemd-tmpfiles','--user','--create',str(DATA/'user-tmpfiles.d/monet-notch.conf')],check=True)
        else: print(json.dumps({'files': len(files), 'data': str(DATA), 'targets': [name for name, active in [('notch', args.notch), ('zen-notch', args.zen_notch), ('editor', args.editor), ('window-frames', args.window_frames), ('window-placement', args.window_placement), ('titles',args.titles), ('task-manager',args.task_manager), ('mouse-shortcuts',bool(args.pointer_shortcuts_bundle))] if active]}, indent=2))
    elif args.settings:
        files = settings_plan()
        if args.menu_search:
            files.update(menu_search_plan())
        if args.notification_bundle:
            import importlib.util
            spec = importlib.util.spec_from_file_location('desktop_preview_native', ROOT / 'tools/desktop-preview-native.py')
            native = importlib.util.module_from_spec(spec); spec.loader.exec_module(native)
            files.update(native.notification_plan(SimpleNamespace(**globals()), args.notification_bundle))
        if args.apply: apply(files)
        else: print(json.dumps({'files': len(files), 'target': 'settings + menu search' if args.menu_search else 'settings'}, indent=2))
    elif args.apply: apply(plan(args.task_manager_bundle, args.monet_prefix, args.dock_bundle, args.native_bundles))
    else: print(json.dumps({'files': len(plan(args.task_manager_bundle, args.monet_prefix, args.dock_bundle, args.native_bundles)), 'data': str(DATA), 'helpers': str(HELPERS)}, indent=2))
    # Also drop the helper override as soon as a preview is retired or restored.
    reload_user_units(previous_units, force=args.apply and args.notch)
