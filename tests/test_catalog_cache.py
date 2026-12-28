"""Parsed Store metadata follows the catalog, language and filtering exactly."""
import io
import json
import os
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from tests.test_look import STORE_CATALOG, libexec_helper


class CatalogCache(unittest.TestCase):
    def setUp(self):
        self.store = libexec_helper('monet-store')
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.folder = self.root / 'catalog'; self.folder.mkdir()
        self.xml = self.folder / 'appstream.xml'; self.xml.write_text(STORE_CATALOG)
        self.cache = self.root / 'cache'

    def read(self, langs=(), blocked=frozenset(), **options):
        return self.store.combined_catalog((self.folder,), langs, blocked, cache=self.cache, **options)

    def test_screenshot_widths_ties_and_fallbacks_survive_cache_roundtrip(self):
        self.xml.write_text("""<components><component type="desktop">
            <id>org.example.Paint</id><bundle type="flatpak">app/org.example.Paint/x86_64/stable</bundle>
            <screenshots>
              <screenshot>
                <image type="source">https://first</image>
                <image type="source">https://second</image>
                <image type="thumbnail" width="bad">https://bad</image>
                <image type="thumbnail" width="599">https://tiny</image>
                <image type="thumbnail" width="1200">file:///local</image>
              </screenshot>
              <screenshot type="default">
                <image type="thumbnail" width="1400">https://larger</image>
                <image type="thumbnail" width="1200">https://z</image>
                <image type="thumbnail" width="900">https://medium</image>
                <image type="thumbnail" width="1200">https://a</image>
                <image type="thumbnail" width="600">https://small</image>
                <caption xml:lang="fi">Kuva</caption>
              </screenshot>
              <screenshot><image type="thumbnail" width="601">https://only</image></screenshot>
              <screenshot><image type="thumbnail" width="1200">http://ignored</image></screenshot>
            </screenshots>
        </component></components>""")
        for _ in range(2):
            shots = self.read(["sv"])["org.example.Paint"]["screenshots"]
            self.assertEqual(shots, [
                dict(image="https://a", thumb="https://small", caption=""),
                dict(image="https://first", thumb="https://first", caption=""),
                dict(image="https://only", thumb="https://only", caption=""),
            ])

    def test_one_translation_and_mixed_keyword_groups_follow_language_preferences(self):
        self.xml.write_text("""<components><component type="desktop">
            <id>org.example.Paint</id><bundle type="flatpak">app/org.example.Paint/x86_64/stable</bundle>
            <name xml:lang="sv">Måla</name><description xml:lang="sv"><p>Skapa bilder</p></description>
            <summary>Paint</summary><summary xml:lang="sv">Färg</summary>
            <summary xml:lang="sv-SE">Pensel</summary>
            <keywords xml:lang="sv"><keyword>Blå</keyword><keyword>grön</keyword></keywords>
            <keywords><keyword>art</keyword><keyword xml:lang="en">red</keyword>
                      <keyword xml:lang="sv">blå</keyword></keywords>
        </component></components>""")
        en = self.read(["en"])["org.example.Paint"]
        sv = self.read(["sv-SE", "sv"])["org.example.Paint"]
        self.assertEqual((en["name"], en["summary"], en["description"]), ("org.example.Paint", "Paint", ""))
        self.assertEqual((sv["name"], sv["summary"], sv["description"]), ("Måla", "Pensel", "<p>Skapa bilder</p>"))
        self.assertEqual(en["keywords"], ["art", "red"])
        self.assertEqual(sv["keywords"], ["art", "bla", "gron"])

    def test_streaming_reader_keeps_direct_children_across_chunk_boundaries(self):
        body = "Kafé &amp; te 🌿 " * 4300
        data = (f'<?xml version="1.0" encoding="UTF-8"?><components>'
                f'<component><nested><component/></nested><name>{body}</name></component>'
                '<!-- gap --><component/><component><id>last</id></component></components>').encode()
        stream = io.BytesIO(data)
        first, second, last = self.store.catalog_entries(stream)
        self.assertEqual(first.findtext("name"), body.replace("&amp;", "&"))
        self.assertIsNotNone(first.find("nested/component"))
        self.assertEqual(len(second), 0)
        self.assertEqual(last.findtext("id"), "last")
        # A long prefix must not make us retain all later components.
        many = io.BytesIO(b"<components>" + b"<component/>" * 10000 + b"</components>")
        rows = self.store.catalog_entries(many)
        self.assertEqual(next(rows).tag, "component")
        self.assertLess(many.tell(), len(many.getbuffer()))
        self.assertEqual(sum(1 for _ in rows), 9999)

    def test_unfinished_last_component_cannot_publish_earlier_batches(self):
        for ending in ("<component><id>incomplete", "</components><oops/>"):
            self.xml.write_text(STORE_CATALOG.split("</components>")[0] + (" " * 65536) + ending)
            self.assertEqual(self.read(), {})
            self.assertFalse(self.cache.exists())

    def test_legacy_mixed_cache_is_replaced_in_the_same_file(self):
        with patch.object(self.store, "CATALOG_CACHE_SCHEMA", 1):
            self.read()
        path, = self.cache.glob("*.json")
        initial = json.loads(path.read_text())
        initial["apps"]["org.kde.krita"]["name"] = "Outdated"
        path.write_text(json.dumps(initial))
        self.assertEqual(self.read()["org.kde.krita"]["name"], "Krita")
        self.assertEqual(list(self.cache.glob("*.json")), [path])
        self.assertEqual(json.loads(path.read_text())["identity"]["schema"], self.store.CATALOG_CACHE_SCHEMA)

    def test_second_read_reuses_the_same_real_parsed_app_data(self):
        expected = self.store.read_catalog(self.folder, [])
        self.assertEqual(self.read(), expected)
        with patch.object(self.store, 'read_catalog', side_effect=AssertionError('unchanged XML reparsed')):
            self.assertEqual(self.read(), expected)
        self.assertEqual(len(list(self.cache.glob('*.json'))), 1)
        self.assertEqual(next(self.cache.glob('*.json')).stat().st_mode & 0o777, 0o600)

    def test_language_blocklist_and_schema_changes_cannot_reuse_old_values(self):
        english = self.read(); swedish = self.read(['sv'])
        self.assertNotEqual(english['org.gimp.GIMP']['summary'], swedish['org.gimp.GIMP']['summary'])
        self.assertNotIn('org.gimp.GIMP', self.read(blocked=frozenset({'org.gimp.GIMP'})))
        with patch.object(self.store, 'read_catalog', wraps=self.store.read_catalog) as parse, \
                patch.object(self.store, 'CATALOG_CACHE_SCHEMA', 99):
            self.assertEqual(self.read(), english); parse.assert_called_once()

    def test_device_renumbering_keeps_both_the_catalog_and_duplicate_check(self):
        self.make_copy()
        fstat = os.fstat
        def remounted(fd):
            info = fstat(fd)
            return SimpleNamespace(st_dev=info.st_dev + 1, st_ino=info.st_ino, st_size=info.st_size,
                                   st_ctime_ns=info.st_ctime_ns, st_mtime_ns=info.st_mtime_ns, st_mode=info.st_mode)

        with patch.object(os, 'fstatvfs', return_value=SimpleNamespace(f_fsid=55)) as volume:
            expected = self.paired()
            compare = self.store.regular_reader
            with patch.object(os, 'fstat', side_effect=remounted), \
                    patch.object(self.store, 'regular_reader', wraps=compare) as opened:
                self.assertEqual(self.paired(), expected)
                self.assertNotIn('appstream.xml', [Path(c.args[0]).name for c in opened.call_args_list])
            volume.return_value = SimpleNamespace(f_fsid=66)
            with patch.object(self.store, 'read_catalog', wraps=self.store.read_catalog) as parse:
                self.assertEqual(self.paired(), expected)
                parse.assert_called_once()

    def test_missing_filesystem_id_keeps_device_bound_cache(self):
        with patch.object(os, 'fstatvfs', side_effect=OSError):
            expected = self.read()
            self.assertIn('org.kde.krita', expected)
            path = next(self.cache.glob('*.json'))
            saved = json.loads(path.read_text())
            self.assertEqual(saved['identity']['identity'][0], self.xml.stat().st_dev)
            saved['identity']['identity'][0] += 1
            path.write_text(json.dumps(saved))
            with patch.object(self.store, 'read_catalog', wraps=self.store.read_catalog) as parse:
                self.assertEqual(self.read(), expected)
                parse.assert_called_once()

    def test_atomic_catalog_replacement_and_in_place_changes_invalidate(self):
        self.read(); old = self.xml.stat()
        replacement = self.folder / 'replacement'; replacement.write_text(STORE_CATALOG.replace('Krita', 'Other'))
        os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns)); replacement.replace(self.xml)
        self.assertEqual(self.read()['org.kde.krita']['name'], 'Other')
        self.xml.write_text(STORE_CATALOG.replace('Krita', 'Again'))
        os.utime(self.xml, ns=(old.st_atime_ns, old.st_mtime_ns))
        self.assertEqual(self.read()['org.kde.krita']['name'], 'Again')
        self.assertEqual(len(list(self.cache.glob('*.json'))), 1)

    def paired(self, **options):
        return self.store.combined_catalog((self.folder, self.root / 'user'), [], set(), cache=self.cache, **options)

    def make_copy(self):
        other = self.root / 'user/appstream.xml'
        other.parent.mkdir()
        other.write_bytes(self.xml.read_bytes())
        return other

    def test_startup_catalogs_follow_the_same_flatpak_roots_as_installed_apps(self):
        xdg, user, system = (self.root / name for name in ('data', 'personal', 'system'))
        suffix = 'appstream/flathub/x86_64/active'
        for override, chosen in (('', xdg / 'flatpak'), (str(user), user)):
            with self.subTest(override=override), patch.dict(
                os.environ, XDG_DATA_HOME=str(xdg), FLATPAK_USER_DIR=override, FLATPAK_SYSTEM_DIR=str(system)
            ):
                store = libexec_helper('monet-store')
                self.assertEqual(store.CATALOGS, (system / suffix, chosen / suffix))

    def test_duplicate_user_copy_survives_system_disappearing_before_merge(self):
        self.make_copy()
        def remove(phase):
            if phase == "catalog-duplicate":
                self.xml.unlink()
        found = self.paired(note=remove)
        self.assertFalse(self.xml.exists())
        self.assertIn("org.kde.krita", found)
        self.assertEqual(found, self.paired())

    def test_new_apps_in_either_scope_after_duplicate_detection_appear_on_first_launch(self):
        other = self.make_copy()
        for source in (self.xml, other):
            self.xml.write_text(STORE_CATALOG)
            other.write_text(STORE_CATALOG)
            def switch(phase):
                if phase == "catalog-duplicate":
                    source.write_text(STORE_CATALOG.replace("org.kde.krita", "org.kde.other"))
            with self.subTest(scope=source):
                found = self.paired(note=switch)
                self.assertIn("org.kde.other", found)
                self.assertIn("org.kde.krita", found)
                self.assertEqual(found, self.paired())

    def test_equal_system_and_user_catalogs_are_read_once_and_keep_system_icons(self):
        self.make_copy()
        icon = self.folder / 'icons/128x128/org.gimp.GIMP.png'
        icon.parent.mkdir(parents=True)
        icon.touch()
        with patch.object(self.store, 'read_catalog', wraps=self.store.read_catalog) as parse:
            found = self.paired()
            parse.assert_called_once()
            self.assertEqual(found['org.gimp.GIMP']['icon'], icon.as_uri())
        opened = []
        real = self.store.regular_reader
        def watch(path):
            opened.append(Path(path).name)
            return real(path)
        with patch.object(self.store, 'regular_reader', side_effect=watch):
            self.assertEqual(self.paired(), found)
        self.assertNotIn('appstream.xml', opened)
        self.assertEqual(len(list(self.cache.glob('*.json'))), 1)
        self.xml.unlink()
        self.assertIn('org.gimp.GIMP', self.paired())

    def test_user_only_apps_survive_same_size_same_mtime_update(self):
        other = self.make_copy()
        self.paired()
        before = other.stat()
        other.write_text(STORE_CATALOG.replace('org.kde.krita', 'org.kde.other'))
        os.utime(other, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(before.st_size, other.stat().st_size)
        found = self.paired()
        self.assertIn('org.kde.other', found)
        self.assertIn('org.kde.krita', found)
        self.assertEqual(self.paired(), found)

    def test_deferred_merge_never_copies_user_entries_into_the_system_cache(self):
        other = self.make_copy()
        other.write_text(STORE_CATALOG.replace("org.kde.krita", "org.kde.personal"))
        writes = []
        found = self.paired(deferred=writes)
        self.assertIn("org.kde.personal", found)
        self.assertIn("org.kde.krita", found)
        self.assertEqual(len(writes), 2)
        for save in writes:
            save()
        other.unlink()
        with patch.object(self.store, "read_catalog", side_effect=AssertionError("system cache lost")):
            system = self.paired()
        self.assertIn("org.kde.krita", system)
        self.assertNotIn("org.kde.personal", system.keys())

    def test_system_replacement_during_comparison_updates_both_scopes(self):
        self.make_copy()
        compare = self.store.matching_catalogs
        def switch(*args):
            match = compare(*args)
            newer = self.xml.with_suffix(".next")
            newer.write_text(STORE_CATALOG.replace("Krita", "New system"))
            newer.replace(self.xml)
            return match
        with patch.object(self.store, "matching_catalogs", side_effect=switch):
            self.assertEqual(self.paired()["org.kde.krita"]["name"], "New system")
        self.assertEqual(self.paired()["org.kde.krita"]["name"], "New system")

    def test_catalog_switch_during_comparison_does_not_hide_the_new_user_catalog(self):
        other = self.make_copy()
        compare = self.store.matching_catalogs
        def switch(*args):
            match = compare(*args)
            replacement = other.with_suffix('.new')
            replacement.write_text(STORE_CATALOG.replace('org.kde.krita', 'org.kde.other'))
            replacement.replace(other)
            return match
        with patch.object(self.store, 'matching_catalogs', side_effect=switch):
            self.assertIn('org.kde.other', self.paired())
        self.assertIn('org.kde.other', self.paired())

    def test_partial_xml_and_damaged_cache_never_publish_an_empty_or_partial_snapshot(self):
        other = self.make_copy()
        self.xml.write_text(STORE_CATALOG + '<broken')
        self.assertEqual(self.read(), {})
        self.assertFalse(self.cache.exists())
        self.assertIn('org.kde.krita', self.paired())
        self.xml.write_bytes(other.read_bytes())
        expected = self.read()
        for path in self.cache.glob('*.json'):
            snapshot = json.loads(path.read_text())
            snapshot['apps'] = {}
            path.write_text(json.dumps(snapshot))
        self.assertEqual(self.read(), expected)
        for path in self.cache.glob('*.json'):
            path.write_text('[' * 5000)
        self.assertEqual(self.read(), expected)

    def test_bad_popularity_data_cannot_break_sorting_or_discard_offline_ranks(self):
        path = self.root / 'popular.json'
        def offline(_):
            raise OSError()
        for bad in ([], {'time': 100, 'installs': {'org.gimp.GIMP': 'many'}}):
            path.write_text(json.dumps(bad))
            self.assertEqual(self.store.popular(path, offline, now=101), {})
        previous = {'org.gimp.GIMP': 20}
        path.write_text(json.dumps({'installs': previous, 'time': 'broken'}))
        self.assertEqual(self.store.popular(path, offline), previous)
        self.assertEqual(self.store.popular(path, lambda _: {}), previous)

    def test_only_recent_complete_rankings_can_skip_the_refresh(self):
        path = self.root / 'popular.json'
        ranks = {'org.example.Paint': 30}
        for timestamp, current in ((100, True), (101, False), (100 - 86400, False),
                                   (10 ** 400, False), (None, False)):
            path.write_text(json.dumps({'installs': ranks, 'time': timestamp}))
            self.assertEqual(self.store.saved_popularity(path, now=100.0), (ranks, current))
        for counts in ({}, {'org.test.Bad': True}, {'org.test.Bad': -1}):
            path.write_text(json.dumps({'installs': counts, 'time': 100}))
            self.assertEqual(self.store.saved_popularity(path, now=100), ({}, False))

    def test_explicit_refresh_reparses_even_an_unchanged_source(self):
        self.read()
        with patch.object(self.store, 'read_catalog', wraps=self.store.read_catalog) as parse:
            self.read(refresh=True); parse.assert_called_once()

    def test_broken_or_wrong_shaped_cache_falls_back_to_the_catalog(self):
        expected = self.read(); path = next(self.cache.glob('*.json'))
        good = json.loads(path.read_text())
        for value in ('broken json', '[]', json.dumps(dict(good, apps={'org.gimp.GIMP': {'id': 'wrong'}}))):
            path.write_text(value)
            self.assertEqual(self.read(), expected)
        self.assertEqual(list(self.cache.glob('.catalog-*')), [])

    def test_matching_identity_cannot_restore_an_excluded_app_from_a_mixed_cache(self):
        complete = self.read()
        excluded = frozenset({"org.kde.krita"})
        expected = self.read(blocked=excluded)
        self.assertTrue(expected)
        self.assertIn("org.kde.krita", complete)
        self.assertNotIn("org.kde.krita", expected)
        path = next(self.cache.glob("*.json"))
        record = json.loads(path.read_bytes())
        record["apps"] = complete
        path.write_text(json.dumps(record))
        self.assertEqual(self.read(blocked=excluded), expected)
        self.assertEqual(json.loads(path.read_bytes())["apps"], expected)

    def test_cache_checks_every_field_and_nested_list_before_display(self):
        apps = self.read()
        app = apps["org.kde.krita"]
        for field in app:
            with self.subTest(field=field):
                bad = dict(app)
                bad[field] = None
                self.assertFalse(self.store.valid_cached_apps({bad["id"] or app["id"]: bad}))
        screenshot = dict(image="large", thumb="small", caption="art")
        for change in (dict(released=True), dict(verified=1), dict(extra="unexpected"),
                       dict(categories=["a", 0]), dict(keywords=["a", {}]),
                       dict(screenshots=[screenshot, dict(screenshot, thumb=None)]),
                       dict(screenshots=[dict(screenshot, extra="text")]),
                       dict(ref="app/org.example.Other/x86_64/stable")):
            with self.subTest(change=change):
                self.assertFalse(self.store.valid_cached_apps({app["id"]: dict(app, **change)}))

    def test_write_failure_keeps_existing_cache_and_returns_current_apps(self):
        expected = self.read(); path = next(self.cache.glob('*.json')); before = path.read_bytes()
        self.xml.write_text(STORE_CATALOG.replace('Krita', 'Current'))
        with patch.object(self.store.os, 'replace', side_effect=OSError('no space')):
            self.assertEqual(self.read()['org.kde.krita']['name'], 'Current')
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(self.cache.glob('.catalog-*')), [])

    def test_catalog_change_during_parse_is_not_saved_under_old_identity(self):
        original = self.store.read_catalog
        def changed(*args):
            apps = original(*args); self.xml.write_text(STORE_CATALOG.replace('Krita', 'Changed')); return apps
        with patch.object(self.store, 'read_catalog', side_effect=changed) as parse:
            self.assertEqual(self.read(), {})
            self.assertEqual(parse.call_count, 2)
        self.assertEqual(list(self.cache.glob('*.json')), [])
        self.assertEqual(self.read()['org.kde.krita']['name'], 'Changed')

    def test_switch_while_reading_returns_new_apps_on_first_open(self):
        original = self.store.read_catalog
        def switch(*args):
            apps = original(*args)
            if apps["org.kde.krita"]["name"] == "Krita":
                other = self.xml.with_suffix(".next")
                other.write_text(STORE_CATALOG.replace("Krita", "Replacement"))
                other.replace(self.xml)
            return apps
        writes = []
        with patch.object(self.store, "read_catalog", side_effect=switch) as parse:
            apps = self.read(deferred=writes)
            self.assertEqual(parse.call_count, 2)
        self.assertEqual(apps["org.kde.krita"]["name"], "Replacement")
        self.assertEqual(len(writes), 1)
        writes[0]()
        with patch.object(self.store, "read_catalog", side_effect=AssertionError("cache lost")):
            self.assertEqual(self.read(), apps)

    def test_old_slow_save_cannot_replace_the_newer_snapshot(self):
        writes = []
        self.read(deferred=writes)
        original = self.store.write_cache_file
        def newer(path, raw, **options):
            self.xml.write_text(STORE_CATALOG.replace("Krita", "Newer"))
            with patch.object(self.store, "write_cache_file", original):
                self.read()
            original(path, raw, **options)
        with patch.object(self.store, "write_cache_file", side_effect=newer):
            writes[0]()
        with patch.object(self.store, "read_catalog", side_effect=AssertionError("newer cache overwritten")):
            self.assertEqual(self.read()["org.kde.krita"]["name"], "Newer")
        self.assertEqual(list(self.cache.glob(".catalog-*")), [])

    def test_missing_catalog_does_not_return_an_older_cached_catalog(self):
        self.read(); self.xml.unlink(); self.assertEqual(self.read(), {})

    def test_deferred_saves_keep_cold_catalog_data_available_before_writing(self):
        deferred = []
        apps = self.read(deferred=deferred)
        self.assertIn('org.gimp.GIMP', apps)
        self.assertFalse(self.cache.exists()); self.assertEqual(len(deferred), 1)
        deferred[0]()
        with patch.object(self.store, 'read_catalog', side_effect=AssertionError('reparsed')):
            self.assertEqual(self.read(), apps)

    def test_source_changed_before_deferred_write_is_not_published(self):
        deferred = []; self.read(deferred=deferred)
        self.xml.write_text(STORE_CATALOG.replace('Krita', 'Newer'))
        deferred[0]()
        self.assertFalse(self.cache.exists())

    def test_nonregular_cache_does_not_block_the_catalog_worker(self):
        expected = self.read(); path = next(self.cache.glob('*.json')); path.unlink(); os.mkfifo(path)
        results = []
        worker = threading.Thread(target=lambda: results.append(self.read()), daemon=True)
        worker.start(); worker.join(1)
        self.assertFalse(worker.is_alive(), 'A rebuildable FIFO cache blocked catalog loading')
        self.assertEqual(results, [expected])
