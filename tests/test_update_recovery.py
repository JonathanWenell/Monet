"""Upgrade regressions using disposable caches, processes and desktop services."""
import contextlib
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from tests.test_look import quick_helper

ROOT = Path(__file__).resolve().parents[1]


class UpdateReads(unittest.TestCase):
    def test_partial_service_metadata_is_for_display_only_and_never_ambiguous(self):
        q = quick_helper()
        current = {"booted": {"type": "b", "data": True}, "checksum": {"type": "s", "data": "e" * 64}}
        other = {"booted": {"type": "b", "data": False}, "version": {}}
        replies = []
        with patch.object(q, "run", return_value=None), \
                patch.object(q, "busjson", return_value=[current, other]) as service, \
                patch.object(q, "print", create=True, side_effect=lambda line, **_: replies.append(json.loads(line))):
            self.assertFalse(q.system_builds()["ok"])
            self.assertEqual(q.installed_build(), {})
            self.assertEqual(q.main(["updates-overview", "about-updates"]), 0)
            self.assertEqual(replies[-1]["build"], "eeeeeeee")
            service.return_value = [current, current, other]
            self.assertEqual(q.main(["updates-overview", "about-updates"]), 0)
            self.assertEqual(replies[-1]["build"], "")

    def test_bad_saved_system_keeps_running_label_without_repeating_the_read(self):
        q = quick_helper()
        current = {"booted": True, "checksum": "a" * 64}
        damaged = {"booted": False, "version": 42}
        replies = []
        with patch.object(q, "run", side_effect=lambda *cmd, **kw: (
                json.dumps({"deployments": [current, damaged]}) if cmd[0] == "rpm-ostree"
                else "monet 0.9.9-5")) as run, \
                patch.object(q, "busjson", return_value=None) as bus, \
                patch.object(q, "update_history", return_value={"ok": True, "items": []}), \
                patch.object(q, "automatic_updates", return_value="unknown"), \
                patch.object(q, "user_update_status", return_value="unavailable"), \
                patch.object(q, "print", create=True, side_effect=lambda line, **_: replies.append(json.loads(line))):
            for char in "ab":
                current["checksum"] = char * 64
                replies.clear()
                self.assertEqual(q.main(["updates-overview", "about-updates", "update-history"]), 0)
                result = {row["section"]: row for row in replies}
                self.assertEqual(result["about-updates"]["build"], char * 8)
                self.assertFalse(result["update-history"]["builds"]["ok"])
                self.assertIsNone(result["update-history"]["staged"])
            self.assertEqual(sum(call.args[0] == "rpm-ostree" for call in run.call_args_list), 2)
            self.assertEqual(bus.call_count, 2)

    def test_version_fallback_shares_the_service_reply_only_for_this_visit(self):
        q = quick_helper()
        current = {"booted": {"type": "b", "data": True}, "checksum": {"type": "s", "data": "d" * 64}}
        replies = []
        with patch.object(q, "run", return_value=None) as run, \
                patch.object(q, "busjson", side_effect=[None, [current, {"version": {"type": "b", "data": True}}]]) as bus, \
                patch.object(q, "print", create=True, side_effect=lambda line, **_: replies.append(json.loads(line))):
            for expected in ("", "dddddddd"):
                self.assertEqual(q.main(["updates-overview", "about-updates"]), 0)
                self.assertEqual(replies[-1]["build"], expected)
            self.assertEqual(sum(call.args[0] == "rpm-ostree" for call in run.call_args_list), 2)
            self.assertEqual(bus.call_count, 2)

    def test_slow_deployment_does_not_hold_up_independent_history_reads(self):
        q = quick_helper()
        history_ready = threading.Event()
        snapshot_waited = []
        rows = []

        def deployment(source):
            snapshot_waited.append(history_ready.wait(2))
            return {"ok": True, "current": {"build": "A"}, "staged": False}

        def personal():
            history_ready.set()
            return "idle"

        with patch.object(q, "system_builds", side_effect=deployment), \
                patch.object(q, "update_history", return_value={"ok": True, "items": []}) as history, \
                patch.object(q, "automatic_updates", return_value="on"), \
                patch.object(q, "user_update_status", side_effect=personal), \
                patch.object(q, "run", return_value="monet 0.9.9-5"), \
                patch.object(q, "print", create=True, side_effect=lambda line, **_: rows.append(json.loads(line))):
            for order in (["update-history", "about-updates"], ["about-updates", "update-history"]):
                history_ready.clear()
                rows.clear()
                self.assertEqual(q.main(["updates-overview", *order]), 0)
                self.assertTrue(snapshot_waited[-1])
                self.assertEqual(len(rows), 2)
                result = {row["section"]: row for row in rows}
                self.assertEqual(result["update-history"]["personal"], "idle")
                self.assertEqual(result["update-history"]["builds"]["current"]["build"],
                                 result["about-updates"]["build"])
        self.assertEqual(len(snapshot_waited), 2)
        self.assertEqual(history.call_count, 2)

    def test_overview_shares_one_snapshot_but_streams_the_version_before_history(self):
        q = quick_helper()
        published = threading.Event()
        rows = []

        def capture(line, *, flush):
            self.assertTrue(flush)
            rows.append(json.loads(line))
            if rows[-1]["section"] == "about-updates":
                published.set()

        snapshot = {"ok": True, "current": {"beta": 4, "build": "test"}, "staged": False}
        with patch.object(q, "system_builds", return_value=snapshot) as read, \
                patch.object(q, "run", return_value="monet 0.9.9-5") as run, \
                patch.object(q, "update_history", side_effect=lambda: {"early": published.wait(2)}), \
                patch.object(q, "automatic_updates", return_value={}), \
                patch.object(q, "user_update_status", return_value={}), \
                patch.object(q, "whats_new_here", side_effect=OSError), \
                patch.object(q, "went_back", return_value={}), \
                patch.object(q, "print", create=True, side_effect=capture):
            for args in ([], ["reset", "on"], ["update-history", "rollback"], ["install-beta"]):
                self.assertEqual(q.main(["updates-overview", *args]), 1)
            read.assert_not_called()
            self.assertEqual(q.main(["updates-overview", "update-history", "whats-new", "about-updates",
                                     "went-back", "update-history"]), 0)
            read.assert_called_once()
            self.assertIsInstance(read.call_args.args[0], q.DeploymentRead)
            run.assert_called_once_with(f"{q.BINDIR}/monet", "version")
            self.assertEqual(len(rows), 4)
            result = {row.pop("section"): row for row in rows}
            self.assertTrue(result["update-history"]["early"])
            self.assertEqual(result["update-history"]["builds"], snapshot)
            self.assertEqual(result["about-updates"],
                             {"monet": "0.9.9-5", "beta": 4, "localBuild": False, "build": "test"})
            self.assertEqual(result["whats-new"], {"failed": True})
            self.assertEqual(result["went-back"], {})
            read.return_value = {"ok": False, "current": None, "staged": None}
            with patch.object(q, "installed_build", return_value={"beta": 5, "build": "running"}):
                self.assertEqual(q.main(["updates-overview", "about-updates"]), 0)
            self.assertEqual(read.call_count, 2)
            self.assertEqual(rows[-1]["beta"], 5)
            self.assertEqual(rows[-1]["build"], "running")


class UpdateInstall(unittest.TestCase):
    def test_slow_updates_have_no_deadline_and_failed_apps_keep_pending_restart(self):
        q = quick_helper()
        held = []
        @contextlib.contextmanager
        def awake():
            held.append(True)
            try:
                yield
            finally:
                held.pop()
        def run(*args, **kwargs):
            self.assertEqual(held, [True])
            self.assertIsNone(kwargs.get('timeout'))
            return subprocess.CompletedProcess(args, 1, 'System staged\n', 'App update failed')
        with patch.object(q, 'update_display_awake', awake), patch.object(q.subprocess, 'run', side_effect=run), \
                patch.object(q, 'update_waiting', return_value=True):
            reply = q.install_updates()
        self.assertEqual(reply, dict(ok=False, staged=True, message='System staged\nApp update failed'))
        self.assertEqual(held, [])

    def test_missing_updater_still_reports_existing_staged_deployment(self):
        q = quick_helper()
        with patch.object(q, 'update_display_awake', contextlib.nullcontext), \
                patch.object(q.subprocess, 'run', side_effect=OSError('updater missing')), \
                patch.object(q, 'update_waiting', return_value=True):
            self.assertEqual(q.install_updates(), dict(ok=False, staged=True, message='updater missing'))

    def test_native_display_hold_is_connection_owned_and_does_not_inhibit_lock_screen(self):
        try:
            import dbus
            import gi
            gi.require_version('Gio', '2.0')
            from gi.repository import Gio, GLib
        except ImportError:
            self.skipTest('Linux GLib and Python D-Bus')
        from tools.test import private_session
        # Subprocesses use a private bus, never the laptop's power service.
        with private_session() as env, patch.dict(os.environ, env):
            fixture = ROOT / 'tests/fixtures/keep-awake-native.py'
            fake = subprocess.Popen([sys.executable, str(fixture), 'fake'],
                env=dict(env, MONET_KEEP_AWAKE_PRIVATE_BUS='1'), stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True)
            bus = None
            try:
                self.assertTrue(select.select([fake.stdout], [], [], 5)[0])
                self.assertEqual(fake.stdout.readline().strip(), 'READY')
                bus = dbus.SessionBus(private=True)
                proxy = bus.get_object('org.monet.KeepAwakeTest', '/org/monet/KeepAwakeTest', introspect=False)
                def snapshot():
                    return json.loads(str(proxy.Snapshot(dbus_interface='org.monet.KeepAwakeTest', timeout=3)))
                q = quick_helper()
                for fail in (False, True):
                    try:
                        with q.update_display_awake():
                            self.assertEqual([item['kind'] for item in snapshot()], ['power'])
                            if fail:
                                raise OSError('download failed')
                    except OSError:
                        pass
                    deadline = time.monotonic() + 3
                    while snapshot() and time.monotonic() < deadline:
                        time.sleep(.02)
                    self.assertEqual(snapshot(), [])
            finally:
                if bus is not None:
                    bus.close()
                fake.terminate()
                fake.communicate(timeout=5)


class FreshCaches(unittest.TestCase):
    def stage(self, root):
        cache, config, data, helpers = [root / name for name in ('cache', 'config', 'data', 'bin')]
        for folder in (cache, config / 'monet', data / 'monet', helpers):
            folder.mkdir(parents=True)
        for name in ('monet', 'monet-profile', 'monet-region', 'monet-quick'):
            file = helpers / name
            file.write_text('#!/bin/sh\n' + ('echo "monet 0.9.8-5"\n' if name == 'monet' else 'exit 0\n'))
            file.chmod(0o755)
        script = root / 'fresh'
        script.write_text((ROOT / 'linux/libexec/monet-fresh').read_text()
            .replace('@BINDIR@', str(helpers)).replace('@LIBEXECDIR@', str(helpers))
            .replace('@DATADIR@', str(data)))
        env = dict(os.environ, HOME=str(root), XDG_CACHE_HOME=str(cache), XDG_CONFIG_HOME=str(config),
                   PATH=str(helpers) + os.pathsep + os.environ['PATH'])

        def run(expected=0):
            result = subprocess.run(['bash', str(script)], env=env, capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, expected, result.stderr)

        return cache, data / 'monet/desktop-revision', helpers, run

    def test_upgrade_same_version_rebuild_and_rollback_clear_only_regenerable_caches(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cache, revision, helpers, run = self.stage(root)
            ordinary = cache / 'monet/settings/important'
            ordinary.parent.mkdir(parents=True)
            ordinary.write_text('keep')
            outside = root / 'outside'
            (outside / 'qmlcache').mkdir(parents=True)
            (outside / 'qmlcache/keep').write_text('keep')
            (cache / 'linked-app').symlink_to(outside, target_is_directory=True)
            (cache / 'monet/linked-child').symlink_to(outside, target_is_directory=True)
            (cache / 'linked-cache').mkdir()
            linked = cache / 'linked-cache/qmlcache'
            linked.symlink_to(outside / 'qmlcache', target_is_directory=True)
            # A large app cache must not start a helper per child at login.
            for i in range(80):
                (cache / 'monet' / f'cached item {i}').mkdir()
            (helpers / 'dirname').write_text(f'#!/bin/sh\ntouch "{root}/called-dirname"\nexec /usr/bin/dirname "$@"\n')
            (helpers / 'dirname').chmod(0o755)
            keep = ['.hidden/qmlcache/code', 'deep/vendor/app/qmlcache/code', 'qmlcache/code',
                    'plasma_theme_test.kcache.bak', 'ksycoca6']
            for name in keep:
                file = cache / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text('keep')
            stale = ['plasmashell/qmlcache/code.qmlc', 'monet/settings/qmlcache/code.qmlc', 'ksycoca6_fixture',
                     'ksvg-elements', 'plasma_theme_test.kcache', 'plasma-svgelements-test', 'icon-cache.kcache']
            for identity in ('first', 'rebuilt', 'first'):
                revision.write_text(identity)
                for name in stale:
                    file = cache / name
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text('stale')
                run()
                self.assertFalse((cache / 'plasmashell/qmlcache').exists())
                self.assertFalse((cache / 'monet/settings/qmlcache').exists())
                for name in stale:
                    self.assertFalse((cache / name).exists(), name)
                for name in keep:
                    self.assertEqual((cache / name).read_text(), 'keep', name)
                self.assertEqual(ordinary.read_text(), 'keep')
                self.assertEqual((outside / 'qmlcache/keep').read_text(), 'keep')
                self.assertTrue(linked.is_symlink())
                self.assertFalse((root / 'called-dirname').exists())
                regenerated = cache / 'plasmashell/qmlcache/new.qmlc'
                regenerated.parent.mkdir(parents=True)
                regenerated.write_text('valid')
                run()
                self.assertEqual(regenerated.read_text(), 'valid')

    def test_bad_stamp_never_blocks_login_or_overwrites_a_link_target(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cache, revision, helpers, run = self.stage(root)
            outside = root / 'outside'
            outside.write_text('unrelated')
            stamp = cache / 'monet-version'
            for kind in ('pipe', 'symlink', 'hardlink', 'truncated'):
                with self.subTest(kind=kind):
                    stamp.unlink(missing_ok=True)
                    if kind == 'pipe':
                        os.mkfifo(stamp)
                    elif kind == 'symlink':
                        stamp.symlink_to(outside)
                    elif kind == 'hardlink':
                        os.link(outside, stamp)
                    else:
                        stamp.write_text('monet 0.9')
                    revision.write_text(kind)
                    run()
                    self.assertFalse(stamp.is_symlink())
                    self.assertEqual(stamp.read_text(), 'monet 0.9.8-5 ' + kind + '\n')
                    self.assertEqual(outside.read_text(), 'unrelated')
            # A matching stamp skips the upgrade scanner altogether.
            (helpers / 'python3').write_text('#!/bin/sh\nexit 1\n')
            (helpers / 'python3').chmod(0o755)
            run()

    def test_incomplete_cache_removal_leaves_old_stamp_for_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            cache, revision, _, run = self.stage(Path(folder))
            revision.write_text('new')
            stamp = cache / 'monet-version'
            stamp.write_text('old\n')
            unexpected = cache / 'ksycoca6_directory'
            unexpected.mkdir()
            (cache / 'icon-cache.kcache').touch()
            run(expected=1)
            self.assertTrue(unexpected.is_dir())
            self.assertFalse((cache / 'icon-cache.kcache').exists())
            self.assertEqual(stamp.read_text(), 'old\n')
            unexpected.rmdir()
            run()
            self.assertEqual(stamp.read_text(), 'monet 0.9.8-5 new\n')

    def test_a_failing_setup_step_does_not_empty_the_caches_at_every_login(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cache, config, data, helpers = [root / name for name in ('cache', 'config', 'data', 'bin')]
            for p in (cache, config / 'monet', data / 'monet', helpers):
                p.mkdir(parents=True)
            for name in ('monet', 'monet-profile', 'monet-region', 'monet-quick'):
                file = helpers / name
                # Region setup keeps failing; it retries by its own flag.
                file.write_text('#!/bin/sh\n' + {'monet': 'echo "monet 0.9.8-6"\n', 'monet-region': 'exit 1\n'}.get(name, 'exit 0\n'))
                file.chmod(0o755)
            script = root / 'fresh'
            script.write_text((ROOT / 'linux/libexec/monet-fresh').read_text()
                .replace('@BINDIR@', str(helpers)).replace('@LIBEXECDIR@', str(helpers))
                .replace('@DATADIR@', str(data)))
            env = dict(os.environ, XDG_CACHE_HOME=str(cache), XDG_CONFIG_HOME=str(config))
            compiled = cache / 'plasmashell/qmlcache/code.qmlc'
            compiled.parent.mkdir(parents=True)
            compiled.write_text('stale')
            first = subprocess.run(['bash', str(script)], env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(first.returncode, 1, 'the failed step is still reported')
            self.assertFalse(compiled.exists())
            self.assertTrue((cache / 'monet-version').exists())
            compiled.parent.mkdir(parents=True)
            compiled.write_text('valid')
            subprocess.run(['bash', str(script)], env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(compiled.read_text(), 'valid')


class SoundRepair(unittest.TestCase):
    def test_duplicate_controls_are_removed_once_without_changing_other_panels(self):
        try:
            from PySide6.QtCore import QCoreApplication
            from PySide6.QtQml import QJSEngine
        except ImportError:
            self.skipTest('Qt JavaScript runtime')
        app = QCoreApplication.instance() or QCoreApplication([])
        engine = QJSEngine()
        engine.evaluate('''
            function panel(monet, quick) {
                var config = {extraItems:"org.kde.plasma.volume,custom", shownItems:"org.kde.plasma.volume,custom",
                              hiddenItems:"org.kde.plasma.volume,clipboard", knownItems:"custom"};
                var list = ["org.kde.plasma.volume", "org.kde.plasma.systemtray"];
                if (monet) list.push("org.monet.sound", "org.monet.sound");
                if (quick) list.push("org.monet.quick");
                var widgets = list.map(type => ({type:type, remove:function(){widgets.splice(widgets.indexOf(this),1)},
                    readConfig:key=>config[key]||"", writeConfig:(key,value)=>config[key]=value.join(","), reloadConfig:()=>{}}));
                return {widgets:type=>widgets.filter(w=>w.type===type), all:()=>widgets.map(w=>w.type), config:config};
            }
            var active=panel(true,true), noSound=panel(false,true), custom=panel(true,false);
            function panels(){return [active,noSound,custom]}
        ''')
        source = (ROOT / 'linux/share/monet/repair-sound.js').read_text()
        for _ in range(2):
            result = engine.evaluate(source)
            self.assertFalse(result.isError(), result.toString())
        result = json.loads(engine.evaluate('JSON.stringify(panels().map(p=>({widgets:p.all(),config:p.config})))').toString())
        self.assertEqual(result[0]['widgets'].count('org.monet.sound'), 1)
        self.assertNotIn('org.kde.plasma.volume', result[0]['widgets'])
        self.assertEqual(result[0]['config']['extraItems'], 'custom')
        self.assertEqual(result[0]['config']['shownItems'], 'custom')
        self.assertEqual(result[0]['config']['hiddenItems'], 'clipboard')
        self.assertIn('org.kde.plasma.volume', result[0]['config']['knownItems'])
        for panel in result[1:]:
            self.assertIn('org.kde.plasma.volume', panel['widgets'])
            self.assertIn('org.kde.plasma.volume', panel['config']['extraItems'])


class TrayDuplicates(unittest.TestCase):
    def test_kde_items_that_monet_replaces_leave_the_tray_once(self):
        try:
            from PySide6.QtCore import QCoreApplication
            from PySide6.QtQml import QJSEngine
        except ImportError:
            self.skipTest('Qt JavaScript runtime')
        app = QCoreApplication.instance() or QCoreApplication([])
        engine = QJSEngine()
        engine.evaluate('''
            var kde = ["org.kde.plasma.volume", "org.kde.plasma.bluetooth", "org.kde.plasma.brightness"];
            function panel(quick, sound) {
                var config = {extraItems:kde.concat(["org.kde.plasma.networkmanagement", "custom"]).join(","),
                              shownItems:"org.kde.plasma.bluetooth,org.kde.plasma.networkmanagement",
                              hiddenItems:"org.kde.plasma.volume,org.kde.plasma.clipboard", knownItems:"custom"};
                var list = ["org.kde.plasma.systemtray"];
                if (quick) list.push("org.monet.quick");
                if (sound) list.push("org.monet.sound");
                var widgets = list.map(type => ({type:type, readConfig:key=>config[key]||"",
                    writeConfig:(key,value)=>config[key]=value.join(","), reloadConfig:()=>{}}));
                return {widgets:type=>widgets.filter(w=>w.type===type), config:config};
            }
            var monet=panel(true,true), noSound=panel(true,false), plain=panel(false,false);
            function panels(){return [monet,noSound,plain]}
        ''')
        source = (ROOT / 'linux/share/monet/tray-duplicates.js').read_text()
        for _ in range(2):
            result = engine.evaluate(source)
            self.assertFalse(result.isError(), result.toString())
        monet, no_sound, plain = json.loads(engine.evaluate('JSON.stringify(panels().map(p=>p.config))').toString())
        self.assertEqual(monet['extraItems'], 'org.kde.plasma.networkmanagement,custom')
        self.assertEqual(monet['shownItems'], '')
        self.assertEqual(set(monet['hiddenItems'].split(',')),
                         {'org.kde.plasma.clipboard', 'org.kde.plasma.volume', 'org.kde.plasma.bluetooth',
                          'org.kde.plasma.brightness', 'org.kde.plasma.networkmanagement'})
        self.assertEqual(len(monet['hiddenItems'].split(',')), 5)
        # Known, or Plasma adds them back as new; each once, however often it runs.
        self.assertEqual(monet['knownItems'].split(','),
                         ['custom', 'org.kde.plasma.bluetooth', 'org.kde.plasma.brightness', 'org.kde.plasma.volume'])
        # Without Monet's sound control beside it, KDE's volume item stays.
        self.assertIn('org.kde.plasma.volume', no_sound['extraItems'])
        self.assertNotIn('org.kde.plasma.bluetooth', no_sound['extraItems'])
        # A panel that isn't Monet's is left as it is.
        self.assertIn('org.kde.plasma.bluetooth', plain['extraItems'])
        self.assertEqual(plain['knownItems'], 'custom')
        look = (ROOT / 'linux/libexec/monet-look').read_text()
        self.assertIn('tray_repair="$CONFIG/monet/tray-deduplicated-v2"', look)
        self.assertIn('"$(cat "$DATADIR/monet/tray-duplicates.js")"', look)
        self.assertIn('"$SRC/share/monet/tray-duplicates.js"', (ROOT / 'linux/install.sh').read_text())


if __name__ == '__main__':
    unittest.main()
