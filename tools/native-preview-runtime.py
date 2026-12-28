#!/usr/bin/python3
"""Load account-only native previews while their validated runtime still matches.

Installation performs package, ABI and complete bundle validation. At each
process start, check immutable runtime file identities and loaded payload hashes
without launching package-manager helpers. An OS update falls back to system code.
"""
import json
import os
import stat
import sys

MANIFEST = os.path.join(os.path.dirname(__file__), 'native-preview.json')
_prepared = False
_dock_prepared = False


def identity(path):
    info = os.stat(path)
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def regular(path):
    # A broken preview must not leave the launcher waiting on a pipe.
    stream = open(path, 'rb', opener=lambda p, flags: os.open(p, flags | os.O_NONBLOCK))
    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
        stream.close()
        raise ValueError('Expected a regular file')
    return stream


def absolute(path):
    return isinstance(path, str) and os.path.isabs(path) and '\0' not in path and os.pathsep not in path


def valid(component):
    try:
        if any(key in component and component[key] != '' and not absolute(component[key])
               for key in ('qml', 'plugins', 'libraries', 'executable')):
            return False
        runtime, files = component['runtime'], component['files']
        if not runtime or not files or any(not absolute(path) or identity(path) != expected
                                           for path, expected in runtime.items()):
            return False
        # A stale preview exits above without loading the hashing libraries.
        # The SONAME and the versioned file often point at the same payload.
        import hashlib
        checked = {}
        for path, expected in files.items():
            if not absolute(path):
                return False
            with regular(path) as stream:
                info = os.fstat(stream.fileno())
                key = info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
                if key not in checked:
                    checked[key] = hashlib.file_digest(stream, 'sha256').hexdigest()
                if checked[key] != expected:
                    return False
        return True
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def read():
    try:
        with regular(MANIFEST) as stream:
            data = json.load(stream)
        if data.get('schema') == 1 and isinstance(data.get('components'), dict):
            return data
    except (OSError, ValueError, AttributeError, RecursionError):
        pass
    return {'schema': 1, 'components': {}}


def prepend(name, paths, managed=()):
    previous = [p for p in os.environ.get(name, '').split(os.pathsep) if p not in managed]
    values = list(dict.fromkeys(str(p) for p in [*paths, *previous] if p))
    if values:
        os.environ[name] = os.pathsep.join(values)
    else:
        os.environ.pop(name, None)


def prepare(include_dock=False, *, data=None):
    global _prepared, _dock_prepared
    if data is None:
        if _prepared and (not include_dock or _dock_prepared):
            return
        data = read()
    verified = {}
    qml, plugins, libraries = [], [], []
    managed_qml, managed_plugins, managed_libraries = [], [], []
    for name, component in data['components'].items():
        if not isinstance(component, dict):
            continue
        if component.get('qml'): managed_qml.append(component['qml'])
        if component.get('plugins'): managed_plugins.append(component['plugins'])
        if component.get('libraries'): managed_libraries.append(component['libraries'])
        # Still remove the path inherited from a previous desktop session.
        # Mark the overlay inactive for launch() as well as Python app hosts.
        if name == 'file-dialogs' and component.get('system_default') is True:
            verified[name] = False
            continue
        needed = component.get('qml') or name == 'file-dialogs' or include_dock and name in ('dock', 'notifications') and component.get('plugins')
        if needed:
            verified[name] = valid(component)
            if not verified[name]:
                continue
            if component.get('qml'):
                qml.append(component['qml'])
            if component.get('plugins'):
                plugins.append(component['plugins'])
            if name == 'file-dialogs' and component.get('libraries'):
                libraries.append(component['libraries'])
    # Each module has its own import root, so a valid module never exposes a
    # second, mismatched native module to the QML loader.
    prepend('QML_IMPORT_PATH', qml, managed_qml)
    prepend('QML2_IMPORT_PATH', qml, managed_qml)
    prepend('QT_PLUGIN_PATH', plugins, managed_plugins)
    # A child of an older preview Files process can inherit its private library
    # directory. Remove it before either a guarded launch or system fallback.
    prepend('LD_LIBRARY_PATH', libraries, managed_libraries)
    if absolute(data.get('bin')):
        prepend('PATH', [data['bin']])
    _prepared = True
    _dock_prepared = include_dock
    return verified


def launch(name, fallback, arguments):
    data = read()
    verified = prepare(data=data)
    component = data['components'].get(name, {})
    executable = component.get('executable') if isinstance(component, dict) else None
    if (absolute(executable) and isinstance(component.get('files'), dict)
            and (executable == fallback or executable in component['files'])
            and (verified[name] if name in verified else valid(component))):
        if component.get('plugins'):
            prepend('QT_PLUGIN_PATH', [component['plugins']])
        if component.get('libraries'):
            prepend('LD_LIBRARY_PATH', [component['libraries']])
        try:
            os.execv(executable, [name, *arguments])
        except OSError:
            # exec never started the app. A removed or non-executable
            # preview can safely fall back with the original arguments.
            for variable, key in (('QT_PLUGIN_PATH', 'plugins'), ('LD_LIBRARY_PATH', 'libraries'),
                                  ('QML_IMPORT_PATH', 'qml'), ('QML2_IMPORT_PATH', 'qml')):
                if component.get(key):
                    prepend(variable, [], [component[key]])
            if executable == fallback:
                raise
    os.execv(fallback, [name, *arguments])


def prepare_process():
    """Apply guarded library paths before the ELF loader initializes Python/Qt.

    Changing LD_LIBRARY_PATH after process startup does not change dlopen's
    cached search path. Re-exec a Python app once, before it imports Qt.
    """
    previous = os.environ.get('LD_LIBRARY_PATH')
    prepare()
    if os.environ.get('LD_LIBRARY_PATH') != previous:
        os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])


def launch_shell():
    prepare(include_dock=True)
    legacy = read().get('legacy_dock')
    if absolute(legacy) and os.path.isfile(legacy):
        os.execv(sys.executable, [sys.executable, legacy])
    os.execv('/usr/bin/plasmashell', ['plasmashell', '--no-respawn'])


if __name__ == '__main__':
    launch_shell()
