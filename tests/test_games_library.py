"""Games shows every game you own in the launchers you're signed in to, installed or not:
Steam's (its own files for what's installed and downloading, Steam's Web API with a key you
make once for what the account owns, kept for offline), Heroic's (its library caches and its
download queue) and Lutris' (the games its services list), each with Install, Play or its
download, as one library with Windows' games.

    python3 tools/test.py tests.test_games_library
"""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from tests.test_look import quick_helper

ROOT = Path(__file__).resolve().parents[1]
GAMES = ROOT / "linux/share/monet/games/Games.qml"
PAGE = ROOT / "linux/share/monet/games/GamePage.qml"
ANNA, BEN = "76561198000000001", "76561198000000002"
KEY = "0123456789ABCDEF0123456789abcdef"


def manifest(library, appid, name, flags="4", **more):
    folder = library / "steamapps"
    folder.mkdir(parents=True, exist_ok=True)
    lines = [f'\t"appid"\t\t"{appid}"', f'\t"name"\t\t"{name}"', f'\t"StateFlags"\t\t"{flags}"',
             f'\t"installdir"\t\t"{name}"'] + [f'\t"{k}"\t\t"{v}"' for k, v in more.items()]
    (folder / f"appmanifest_{appid}.acf").write_text('"AppState"\n{\n' + "\n".join(lines) + "\n}\n", encoding="utf-8")


def login_users(steam, *accounts):
    """accounts: (steamid, persona, most recent, timestamp)."""
    body = "".join(f'\t"{sid}"\n\t{{\n\t\t"AccountName"\t\t"{name.lower()}"\n\t\t"PersonaName"\t\t"{name}"\n'
                   f'\t\t"MostRecent"\t\t"{int(recent)}"\n\t\t"Timestamp"\t\t"{stamp}"\n\t}}\n'
                   for sid, name, recent, stamp in accounts)
    (steam / "config").mkdir(parents=True, exist_ok=True)
    (steam / "config/loginusers.vdf").write_text('"users"\n{\n' + body + "}\n", encoding="utf-8")


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class Fixture(unittest.TestCase):
    """A home with Steam, Heroic and Lutris in it, and monet-quick looking only there."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.q = quick_helper()
        self.steam = self.tmp / "Steam"
        (self.steam / "steamapps").mkdir(parents=True)
        self.heroic = self.tmp / "heroic"
        self.lutris = self.tmp / "lutris"
        for name, value in {"STEAM_ROOTS": (self.steam,), "OWNED": self.tmp / "cache/owned",
                            "STEAM_KEY": self.tmp / "config/monet/steam-key",
                            "STEAM_KEY_HINT_OFF": self.tmp / "config/monet/steam-key-hint-off",
                            "HEROIC_ROOTS": (self.heroic,), "LUTRIS_ROOTS": (self.lutris,),
                            "WINDOWS_GAMES": (self.tmp / "games.json",), "SHARED": self.tmp / "Windows games",
                            "OWN_STEAM": self.steam, "PROTONDB": self.tmp / "cache/protondb.json",
                            "FAVORITES": self.tmp / "config/monet/favorite-games.json"}.items():
            patcher = mock.patch.object(self.q, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, value in {"anticheat": lambda fetch=False: {"1172470": "windows"}, "heroic_running": lambda: False}.items():
            patcher = mock.patch.object(self.q, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def owned_list(self, steamid, games, state="ok", fetched=None):
        put(self.q.OWNED / f"steam-{steamid}.json", {"state": state, "fetched": fetched or int(time.time()),
                                                     "tried": fetched or int(time.time()), "games": games})


class WindowsStatus(Fixture):
    def test_windows_and_updates_request_only_their_own_status(self):
        q = self.q
        with mock.patch.object(q, "installed_build", return_value={"beta": 4}) as build, \
                mock.patch.object(q, "automatic_updates", side_effect=AssertionError), \
                mock.patch.object(q, "about_graphics", side_effect=AssertionError), \
                mock.patch.object(q, "read_text", return_value=""), \
                mock.patch.object(q, "run") as run:
            run.side_effect = ["Monet 0.9.9-5\n  Windows   Not found\n", "monet 0.9.9-5"]
            self.assertEqual(q.about("windows"), {"windows": "Not found", "notice": "", "setup": ""})
            run.assert_called_once_with(q.STATUS_PROGRAM)
            build.assert_not_called()
            run.reset_mock()
            self.assertEqual(q.about("updates"), {"monet": "0.9.9-5", "beta": 4, "localBuild": False, "build": ""})
            run.assert_called_once_with(f"{q.BINDIR}/monet", "version")
            build.assert_called_once_with()

    def test_about_reads_the_status_line_and_reuses_the_version(self):
        q = self.q
        with mock.patch.object(q, "STATUS_PROGRAM", f"{q.BINDIR}/monet"), \
                mock.patch.object(q, "installed_build", return_value={}), \
                mock.patch.object(q, "automatic_updates", return_value="on"), \
                mock.patch.object(q, "about_graphics", return_value="Intel Iris Xe Graphics"), \
                mock.patch.object(q, "run") as run:
            run.side_effect = ["Monet 0.9.9-5\n\n  Windows   Ready\n  Games     5 Windows games, updated today\n"]
            info = q.about()
            self.assertEqual(info["windows"], "Ready")
            self.assertEqual(info["monet"], "0.9.9-5")
            self.assertEqual(info["graphics"], "Intel Iris Xe Graphics")
            run.assert_called_once_with(q.STATUS_PROGRAM)
            run.side_effect = ["  Games     5 Windows games, updated today\n", "monet 0.9.9-5"]
            info = q.about()
            self.assertEqual(info["windows"], "")
            self.assertEqual(info["monet"], "0.9.9-5")

    def test_preview_reads_windows_from_the_preview_and_version_from_the_booted_os(self):
        q = self.q
        with mock.patch.object(q, "STATUS_PROGRAM", "/preview/monet"), \
                mock.patch.object(q, "installed_build", return_value={}), \
                mock.patch.object(q, "automatic_updates", return_value="on"), \
                mock.patch.object(q, "about_graphics", return_value=""), \
                mock.patch.object(q, "run", side_effect=["Monet 0.9.9-5\n  Windows   Ready\n", "monet 0.9.9-3"]) as run:
            info = q.about()
            self.assertEqual(info["windows"], "Ready")
            self.assertEqual(info["monet"], "0.9.9-3")
            self.assertEqual(run.call_args_list, [mock.call(q.STATUS_PROGRAM), mock.call(f"{q.BINDIR}/monet", "version")])


class SteamAccounts(Fixture):
    def test_the_account_signed_in_last(self):
        login_users(self.steam, (ANNA, "Anna", False, 1700000000), (BEN, "Ben", True, 1600000000))
        self.assertEqual([a["id"] for a in self.q.steam_accounts(self.steam)], [BEN, ANNA])
        self.assertEqual(self.q.steam_account()[1]["name"], "Ben")
        # Without MostRecent anywhere, the latest sign-in.
        login_users(self.steam, (ANNA, "Anna", False, 1700000000), (BEN, "Ben", False, 1600000000))
        self.assertEqual(self.q.steam_account()[1]["id"], ANNA)

    def test_flathubs_steam_and_valves_own(self):
        flatpak = self.tmp / "flatpak/Steam"
        login_users(self.steam, (ANNA, "Anna", True, 1600000000))
        login_users(flatpak, (BEN, "Ben", True, 1700000000))
        steam, account = self.q.steam_account((self.steam, flatpak, self.tmp / "missing"))
        self.assertEqual((steam, account["id"]), (flatpak, BEN))
        # ~/.steam/steam is often a link to the same Steam: looked at once.
        (self.tmp / "link").symlink_to(self.steam)
        self.assertEqual(self.q.steam_account((self.steam, self.tmp / "link"))[1]["id"], ANNA)

    def test_missing_or_broken_files_mean_nobody(self):
        self.assertEqual(self.q.steam_account(), (None, None))
        (self.steam / "config").mkdir()
        (self.steam / "config/loginusers.vdf").write_bytes(b"\x00\xff{{{ not vdf")
        self.assertEqual(self.q.steam_accounts(self.steam), [])
        (self.steam / "config/loginusers.vdf").write_text('"users" { "not an id" { "MostRecent" "1" } "76561198000000003" "x" }')
        self.assertEqual(self.q.steam_accounts(self.steam), [])
        self.assertFalse(self.q.steam_owned_refresh()["steam"])


class SteamKey(Fixture):
    def test_kept_where_only_you_can_read_it(self):
        self.assertEqual(self.q.steam_key(), "")
        self.assertFalse(self.q.save_steam_key("not a key"))
        self.assertFalse(self.q.save_steam_key(KEY + "00"))
        self.assertFalse(self.q.STEAM_KEY.exists())
        self.assertTrue(self.q.save_steam_key(f"  {KEY}\n"))
        self.assertEqual(self.q.steam_key(), KEY.upper())
        self.assertEqual(stat.S_IMODE(self.q.STEAM_KEY.stat().st_mode), 0o600)
        self.q.STEAM_KEY.write_text("junk")
        self.assertEqual(self.q.steam_key(), "")

    def test_forgetting_it_forgets_the_lists_it_fetched(self):
        self.q.save_steam_key(KEY)
        self.owned_list(BEN, [{"appid": "620", "name": "Portal 2"}])
        self.assertTrue(self.q.save_steam_key(""))
        self.assertFalse(self.q.STEAM_KEY.exists())
        self.assertEqual(list(self.q.OWNED.glob("steam-*.json")), [])

    def test_the_key_comes_on_stdin_never_the_command_line(self):
        login_users(self.steam, (BEN, "Ben", True, 1))
        asked = []
        out = io.StringIO()
        with mock.patch.object(self.q, "steam_owned_fetch", lambda key, steamid: asked.append((key, steamid)) or ("ok", [])), \
                mock.patch.object(sys, "stdin", io.StringIO(KEY + "\n")), contextlib.redirect_stdout(out):
            self.q.main(["steam-key"])
        said = json.loads(out.getvalue())
        self.assertEqual((said["saved"], said["key"], said["state"], said["name"]), (True, True, "ok", "Ben"))
        self.assertEqual(asked, [(KEY.upper(), BEN)])          # asked straight away
        quick = (ROOT / "linux/libexec/monet-quick").read_text(encoding="utf-8")
        self.assertIn('saved = save_steam_key(sys.stdin.read(4096))', quick)
        games = GAMES.read_text(encoding="utf-8")
        self.assertIn('feed(["helper", "steam-key"], key, out => {', games)
        host = (ROOT / "linux/libexec/monet-games").read_text(encoding="utf-8")
        self.assertIn("process.write(str(text).encode(\"utf-8\"))\n            process.closeWriteChannel()", host)
        # Something else on stdin: not kept, and Steam isn't asked.
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO("hello")), contextlib.redirect_stdout(out):
            self.q.main(["steam-key"])
        self.assertFalse(json.loads(out.getvalue())["saved"])
        self.assertEqual(len(asked), 1)


class OwnedOnSteam(Fixture):
    def test_what_steam_answers(self):
        answer = self.q.steam_owned_answer
        self.assertEqual(answer({"response": {"game_count": 3, "games": [
            {"appid": 620, "name": "Portal 2", "playtime_forever": 125, "rtime_last_played": 1700000000},
            {"appid": 1493710, "name": "Proton Experimental"}, {"appid": "x", "name": "Odd"}, {"appid": 10, "name": " "},
            {"appid": 1091500, "name": "Cyberpunk   2077", "playtime_forever": "lots"}]}}),
            ("ok", [{"appid": "620", "name": "Portal 2", "minutes": 125, "last": 1700000000},
                    {"appid": "1091500", "name": "Cyberpunk 2077", "minutes": 0, "last": 0}]))
        # An account whose games Steam keeps to itself answers with nothing at all.
        self.assertEqual(answer({"response": {}}), ("private", []))
        self.assertEqual(answer({"response": {"game_count": 0}}), ("ok", []))
        self.assertEqual(answer({"error": "?"}), ("offline", None))
        self.assertEqual(answer([]), ("offline", None))

    def test_asked_at_most_every_quarter_hour_and_kept_for_offline(self):
        login_users(self.steam, (ANNA, "Anna", False, 1700000000), (BEN, "Ben", True, 1600000000))
        asked = []
        answers = iter([("ok", [{"appid": "620", "name": "Portal 2", "minutes": 5, "last": 0}]),
                        ("offline", None), ("key", None),
                        ("ok", [{"appid": "620", "name": "Portal 2", "minutes": 5, "last": 0}]), ("private", [])])

        def fetch(key, steamid):
            asked.append((key, steamid))
            return next(answers)

        # No key: nothing asked, and Games offers to add one.
        said = self.q.steam_owned_refresh(fetch=fetch, now=1000)
        self.assertEqual((said["steam"], said["key"], said["name"], said["hint"], asked), (True, False, "Ben", True, []))
        self.q.save_steam_key(KEY)
        said = self.q.steam_owned_refresh(fetch=fetch, now=1000)
        self.assertEqual((said["state"], said["count"], said["changed"], said["fetched"]), ("ok", 1, True, 1000))
        self.assertEqual(asked, [(KEY.upper(), BEN)])          # the account signed in last
        kept = self.q.OWNED / f"steam-{BEN}.json"
        self.assertEqual(stat.S_IMODE(kept.stat().st_mode), 0o600)
        self.assertNotIn(KEY.upper(), kept.read_text())
        # Within a quarter of an hour: not again, unless asked to.
        self.assertFalse(self.q.steam_owned_refresh(fetch=fetch, now=1000 + 60)["changed"])
        self.assertEqual(len(asked), 1)
        # Offline: the list is kept, and said so.
        said = self.q.steam_owned_refresh(fetch=fetch, now=1000 + 16 * 60)
        self.assertEqual((said["state"], said["count"], said["fetched"]), ("offline", 1, 1000))
        self.assertEqual(self.q.steam_owned()["620"]["name"], "Portal 2")
        # A key Steam turns away: kept list, and Games says what to do.
        said = self.q.steam_owned_refresh(force=True, fetch=fetch, now=1000 + 17 * 60)
        self.assertEqual((said["state"], said["count"]), ("key", 1))
        said = self.q.steam_owned_refresh(force=True, fetch=fetch, now=1000 + 18 * 60)
        self.assertEqual((said["state"], said["changed"]), ("ok", True))
        # Another account's key with this one's games private: none kept for it.
        said = self.q.steam_owned_refresh(force=True, fetch=fetch, now=1000 + 19 * 60)
        self.assertEqual((said["state"], said["count"]), ("private", 0))
        self.assertEqual(self.q.steam_owned(), {})

    def test_two_accounts_each_their_own_list(self):
        login_users(self.steam, (ANNA, "Anna", True, 1700000000), (BEN, "Ben", False, 1600000000))
        self.owned_list(ANNA, [{"appid": "620", "name": "Portal 2"}])
        self.owned_list(BEN, [{"appid": "570", "name": "Dota 2"}])
        self.assertEqual(list(self.q.steam_owned()), ["620"])
        login_users(self.steam, (ANNA, "Anna", False, 1700000000), (BEN, "Ben", True, 1800000000))
        self.assertEqual(list(self.q.steam_owned()), ["570"])

    def test_play_time_from_the_accounts_own_files_too(self):
        login_users(self.steam, (BEN, "Ben", True, 1))
        self.owned_list(BEN, [{"appid": "620", "name": "Portal 2", "minutes": 10, "last": 5}, {"appid": "7", "name": "Bad", "minutes": "x"}])
        config = self.steam / "userdata/41734274/config/localconfig.vdf"
        config.parent.mkdir(parents=True)
        config.write_text('"UserLocalConfigStore" { "Software" { "Valve" { "Steam" { "apps" {'
                          ' "620" { "LastPlayed" "1700000000" "Playtime" "125" } } } } } }')
        self.assertEqual(self.q.steam_owned(), {"620": {"name": "Portal 2", "minutes": 125, "last": 1700000000},
                                                "7": {"name": "Bad", "minutes": 0, "last": 0}})

    def test_a_broken_list_is_no_list(self):
        login_users(self.steam, (BEN, "Ben", True, 1))
        (self.q.OWNED).mkdir(parents=True)
        (self.q.OWNED / f"steam-{BEN}.json").write_text("{not json")
        self.assertEqual(self.q.steam_owned(), {})
        put(self.q.OWNED / f"steam-{BEN}.json", {"games": [{"appid": "620"}, "x", {"appid": "1;rm", "name": "x"}]})
        self.assertEqual(self.q.steam_owned(), {})

    def test_steam_unreachable_or_saying_no(self):
        import urllib.error
        fetch = self.q.steam_owned_fetch
        errors = io.StringIO()

        def failing(error):
            def urlopen(request, timeout):
                # The key goes to Steam's own API, over https, and nowhere else.
                self.assertTrue(request.full_url.startswith("https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/?key="))
                self.assertIn("&steamid=" + BEN, request.full_url)
                self.assertIn("include_played_free_games=true", request.full_url)
                raise error
            return urlopen

        with contextlib.redirect_stderr(errors), contextlib.redirect_stdout(errors):
            for error, said in ((urllib.error.URLError("no network"), "offline"), (TimeoutError(), "offline"),
                                (urllib.error.HTTPError("u", 403, "Forbidden", {}, None), "key"),
                                (urllib.error.HTTPError("u", 401, "Unauthorized", {}, None), "key"),
                                (urllib.error.HTTPError("u", 429, "Too many", {}, None), "offline"),
                                (urllib.error.HTTPError("u", 500, "Oops", {}, None), "offline")):
                with mock.patch("urllib.request.urlopen", failing(error)):
                    self.assertEqual(fetch(KEY, BEN), (said, None))
                if isinstance(error, urllib.error.HTTPError):
                    self.assertTrue(error.closed)

            class Answer(io.BytesIO):
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            with mock.patch("urllib.request.urlopen", lambda request, timeout: Answer(b"<html>busy</html>")):
                self.assertEqual(fetch(KEY, BEN), ("offline", None))
            with mock.patch("urllib.request.urlopen", lambda request, timeout: Answer(
                    json.dumps({"response": {"game_count": 1, "games": [{"appid": 620, "name": "Portal 2"}]}}).encode())):
                self.assertEqual(fetch(KEY, BEN)[1][0]["name"], "Portal 2")
        self.assertEqual(errors.getvalue(), "")                 # never printed, the key least of all

    def test_interrupted_replies_leave_library_and_compatibility_data_available(self):
        import http.client
        import urllib.error

        class CutShort(io.BytesIO):
            def read(self, *args):
                raise http.client.IncompleteRead(b'{"response":')

        for fetch, expected in ((lambda: self.q.steam_owned_fetch(KEY, BEN), ("offline", None)),
                                (lambda: self.q.protondb_summary("620"), None)):
            reply = CutShort()
            with mock.patch("urllib.request.urlopen", return_value=reply):
                self.assertEqual(fetch(), expected)
            self.assertTrue(reply.closed)
        for code, expected in ((404, {}), (503, None)):
            error = urllib.error.HTTPError("u", code, "Unavailable", {}, io.BytesIO())
            with mock.patch("urllib.request.urlopen", side_effect=error):
                self.assertEqual(self.q.protondb_summary("620"), expected)
            self.assertTrue(error.closed)

        kept = self.tmp / "anticheat.json"
        put(kept, {"42": "windows"})
        error = urllib.error.HTTPError("u", 503, "Unavailable", {}, io.BytesIO())
        with mock.patch.object(self.q, "ANTICHEAT", kept), mock.patch.object(self.q, "anticheat_due", return_value=True), \
                mock.patch("urllib.request.urlopen", side_effect=error):
            self.assertFalse(self.q.anticheat_refresh())
        self.assertTrue(error.closed)
        self.assertEqual(json.loads(kept.read_text()), {"42": "windows"})


class SteamDownloads(Fixture):
    def test_what_steam_is_doing_with_each_game(self):
        state = self.q.steam_state
        self.assertEqual(state({"StateFlags": "4"}), "ready")
        self.assertEqual(state({"StateFlags": "6"}), "update")                  # an update waits
        self.assertEqual(state({"StateFlags": "1026", "BytesDownloaded": "45", "BytesToDownload": "100"}), "downloading")
        self.assertEqual(state({"StateFlags": str(2 | 1048576)}), "downloading")
        self.assertEqual(state({"StateFlags": "1538"}), "paused")                # 2 | 512 | 1024
        self.assertEqual(state({"StateFlags": "2"}), "waiting")                  # wants a download, not started
        self.assertEqual(state({"StateFlags": "junk"}), "ready")
        self.assertEqual(state({}), "ready")


class TheWholeLibrary(Fixture):
    """Everything on a PC at once, from its own files: no network asked."""

    def setUp(self):
        super().setUp()
        q = self.q
        login_users(self.steam, (ANNA, "Anna", False, 1700000000), (BEN, "Ben", True, 1600000000))
        manifest(self.steam, 620, "Portal 2", SizeOnDisk="12000000000")
        manifest(self.steam, 570, "Dota 2", "1026", BytesDownloaded="45", BytesToDownload="100")
        manifest(self.steam, 730, "Counter-Strike 2", "6")
        manifest(self.steam, 440, "Team Fortress 2", "1538", BytesDownloaded="10", BytesToDownload="100")
        manifest(self.steam, 10, "Counter-Strike", "2")
        manifest(self.steam, 1493710, "Proton Experimental")
        (self.steam / "steamapps/appmanifest_99.acf").write_bytes(b"\xff\xfe\x00 broken")
        art = self.steam / "appcache/librarycache"
        (art / "1091500/abc").mkdir(parents=True)
        (art / "1091500/abc/library_600x900.jpg").write_bytes(b"jpg")
        (art / "620_library_600x900.jpg").write_bytes(b"jpg")
        self.owned_list(BEN, [{"appid": "620", "name": "Portal 2", "minutes": 300, "last": 1700000000},
                              {"appid": "1091500", "name": "Cyberpunk 2077", "minutes": 60, "last": 1650000000},
                              {"appid": "1172470", "name": "Apex Legends"},
                              {"appid": "359550", "name": "Tom Clancy's Rainbow Six Siege"},
                              {"appid": "1493710", "name": "Proton Experimental"}])
        self.owned_list(ANNA, [{"appid": "12345", "name": "Anna's Game"}])
        put(self.tmp / "games.json", {"v": 1, "games": [{"id": "steam:359550", "name": "Rainbow Six Siege"},
                                                         {"id": "riot:valorant", "name": "VALORANT"},
                                                         {"id": "epic:Kinglet", "name": "Kinglet"}]})
        put(self.heroic / "legendaryConfig/legendary/installed.json", {
            "Sugar": {"app_name": "Sugar", "title": "Rocket League", "install_path": "/games/Sugar", "install_size": 1000}})
        put(self.heroic / "store_cache/legendary_library.json", {"library": [
            {"app_name": "Sugar", "title": "Rocket League", "art_cover": "https://cdn.epic/sugar.jpg"},
            {"app_name": "Kinglet", "title": "Kinglet", "art_cover": "https://cdn.epic/kinglet.jpg"},
            {"app_name": "Quail", "title": "Quail", "art_square": "https://cdn.epic/quail-tall.jpg", "namespace": "q"},
            {"app_name": "Fish", "title": "Fish", "is_dlc": True},
            {"app_name": "bad name;rm", "title": "Sneaky"}]})
        put(self.heroic / "store_cache/legendary_install_info.json", {"Quail": {"manifest": {"disk_size": 5000000000}},
                                                                        "__timestamp": {"Quail": "2026-01-01"}})
        put(self.heroic / "store_cache/gog_library.json", {"games": [{"app_name": "1207658924", "title": "Unreal Tournament 2004"}]})
        put(self.heroic / "store_cache/gog_install_info.json", {"1207658924_windows": {"manifest": {"disk_size": 2000}}})
        put(self.heroic / "store/download-manager.json", {"queue": [
            {"params": {"appName": "1207658924", "runner": "gog", "size": "2 GiB"}, "type": "install", "startTime": 5}],
            "finished": []})
        self.lutris.mkdir()
        with sqlite3.connect(self.lutris / "pga.db") as db:
            db.execute("CREATE TABLE games (id INTEGER PRIMARY KEY, name TEXT, slug TEXT, runner TEXT, installed INTEGER,"
                       " service TEXT, service_id TEXT, lastplayed INTEGER, playtime REAL)")
            db.execute("CREATE TABLE service_games (id INTEGER PRIMARY KEY, service TEXT, appid TEXT, name TEXT, slug TEXT,"
                       " icon TEXT, logo TEXT, url TEXT, details TEXT, lutris_slug TEXT)")
            db.executemany("INSERT INTO games (id, name, slug, runner, installed, service, service_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           [(1, "Celeste", "celeste", "linux", 1, "humblebundle", "celeste")])
            db.executemany("INSERT INTO service_games (service, appid, name) VALUES (?, ?, ?)",
                           [("humblebundle", "celeste", "Celeste"), ("humblebundle", "machinarium", "Machinarium"),
                            ("steam", "620", "Portal 2"), ("lutris", "x", "Lutris website game"),
                            ("egs", "Quail", "Quail"), ("itchio", "../../etc", "Sneaky")])
        db.close()

    def library(self):
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("the library never waits on the network")):
            return {g["id"]: g for g in self.q.library(lasts={}, minutes={}, now=1700000100)}

    def test_settings_keeps_gallery_order_without_scanning_bottles_or_steam_covers(self):
        q = self.q
        rows = [{"id": "steam:620", "name": "Portal 2"}, {"id": "steam:730", "name": "CS2"}]
        rows.extend({"id": f"custom:{i}", "name": f"Title {i}"} for i in range(20))
        put(q.WINDOWS_GAMES[0], {"v": 1, "games": rows, "updated": 200, "games_updated": 100})
        stats = q.played(limit=100000, artwork=False)
        games = q.library(lasts={g["key"]: g["last"] for g in stats})
        expected = [dict(id=g["windows"], name=g["name"], art=g["art"], here=g["plays"] == "monet")
                    for g in games if g["windows"]][:8]
        self.assertEqual(len(expected), 8)
        self.assertTrue(any(g["here"] for g in expected))
        with mock.patch.object(q, "steam_pictures", side_effect=AssertionError), \
                mock.patch.object(q, "steam_cached", side_effect=AssertionError), \
                mock.patch.object(q, "local_windows_games", side_effect=AssertionError), \
                mock.patch.object(q.subprocess, "Popen", side_effect=AssertionError), \
                mock.patch.object(q, "emit") as emit:
            q.main(["windows-library"])
            emit.assert_called_once_with({"games": expected, "updated": 100})

    def test_settings_distinguishes_a_missing_bridge_list_from_an_unreadable_one(self):
        q = self.q
        cache = q.WINDOWS_GAMES[0]
        cache.unlink(missing_ok=True)
        self.assertEqual(q.windows_library(), {"games": [], "updated": 0})
        for data in [None, {"v": 1, "games": False}, {"v": 2, "games": []}]:
            put(cache, data)
            self.assertEqual(q.main(["windows-library"]), 1)
            self.assertEqual(q.windows_games((cache,)), [])
        put(cache, {"v": 1, "games": [], "games_updated": True})
        self.assertEqual(q.windows_library(), {"games": [], "updated": 0})

    def test_windows_tiles_keep_new_shared_games_and_use_one_snapshot_for_recent_plays(self):
        q = self.q
        manifest(q.SHARED, 730, "Counter-Strike 2")
        games = [{"id": "custom:later", "name": "Zebra"}, {"id": "steam:620", "name": "Portal 2"}]
        put(q.WINDOWS_GAMES[0], {"v": 1, "games": games})
        history = self.tmp / "windows-history.json"
        put(history, {"custom:later": int(time.time())})
        with mock.patch.object(q, "PLAYED_WINDOWS", history), \
                mock.patch.object(q, "windows_games", wraps=q.windows_games) as reads:
            result = q.windows_library()
        reads.assert_called_once()
        self.assertEqual([g["id"] for g in result["games"]], ["custom:later", "steam:730", "steam:620"])
        self.assertEqual([g["here"] for g in result["games"]], [False, True, True])

    def test_rob_run_defaults_to_windows_and_follows_the_shared_manifest(self):
        def find(**options):
            return self.q.library(steam={"4262460": "ROB RUN"}, heroic=[], lutris=[], windows=[],
                                  movable=True, **options)[0]
        game = find(marks={}, shared=set())
        self.assertEqual((game["plays"], game["move"], game["windows"]), ("windows", True, ""))
        self.assertEqual(game["why"], "")
        self.assertEqual(find(marks={}, reports={"4262460": "here"}, shared=set())["plays"], "monet")
        shared = find(marks={}, shared={"4262460"})
        self.assertEqual((shared["shared"], shared["windows"], shared["move"]), (True, "steam:4262460", False))
        self.assertEqual(find(marks={"4262460": "here"}, shared=set())["plays"], "monet")

    def test_every_game_you_own_once_marked_installed_or_not(self):
        found = self.library()
        g = found["steam:620"]
        self.assertEqual((g["state"], g["here"], g["install"], g["size"], g["minutes"]), ("ready", "steam:620", "", 12000000000, 300))
        self.assertTrue(g["tall"].endswith("/620_library_600x900.jpg"))
        self.assertEqual((found["steam:570"]["state"], found["steam:570"]["progress"]), ("downloading", 45))
        self.assertEqual(found["steam:730"]["state"], "update")
        self.assertEqual((found["steam:440"]["state"], found["steam:440"]["progress"]), ("paused", 10))
        self.assertEqual(found["steam:10"]["state"], "waiting")
        # Owned, not installed: Install hands it to Steam's own install dialog; plays here once it's there.
        cyberpunk = found["steam:1091500"]
        self.assertEqual((cyberpunk["state"], cyberpunk["install"], cyberpunk["plays"], cyberpunk["here"], cyberpunk["launcher"]),
                         ("owned", "steam:1091500", "monet", "", "steam"))
        self.assertEqual((cyberpunk["minutes"], cyberpunk["last"]), (60, 1650000000))
        self.assertTrue(cyberpunk["tall"].endswith("/1091500/abc/library_600x900.jpg"))
        # Its anti-cheat wants Windows: nothing to install here, and Play asks to go to Windows.
        apex = found["steam:1172470"]
        self.assertEqual((apex["state"], apex["install"], apex["plays"], apex["windows"], apex["move"]), ("owned", "", "windows", "", False))
        self.assertTrue(apex["tall"].startswith("https://"))
        # Owned on Steam and installed in Windows: one game, ready there, installable here too.
        siege = found["steam:359550"]
        self.assertEqual((siege["state"], siege["windows"], siege["plays"], siege["install"]),
                         ("ready", "steam:359550", "windows", "steam:359550"))
        self.assertEqual(sum(1 for key in found if key.endswith(":359550")), 1)
        self.assertNotIn("steam:1493710", found)                  # Proton: a tool, not a game
        self.assertNotIn("steam:12345", found)                    # Anna's, not the account signed in now
        self.assertNotIn("steam:99", found)
        # Heroic: installed, owned (with its size once installed when Heroic said), and downloading.
        self.assertEqual((found["epic:Sugar"]["state"], found["epic:Sugar"]["here"]), ("ready", "heroic:legendary:Sugar"))
        quail = found["epic:Quail"]
        self.assertEqual((quail["state"], quail["install"], quail["size"], quail["tall"], quail["launcher"]),
                         ("owned", "heroic:legendary:Quail", 5000000000, "https://cdn.epic/quail-tall.jpg", "heroic"))
        unreal = found["gog:1207658924"]
        self.assertEqual((unreal["state"], unreal["install"], unreal["size"]), ("waiting", "heroic:gog:1207658924", 2000))
        self.assertNotIn("epic:Fish", found)                      # a DLC
        self.assertFalse(any("Sneaky" == g["name"] for g in found.values()))
        # Owned in Heroic, installed in Windows: one game, ready there, with Heroic's cover.
        kinglet = found["epic:Kinglet"]
        self.assertEqual((kinglet["state"], kinglet["windows"], kinglet["install"], kinglet["art"]),
                         ("ready", "epic:Kinglet", "heroic:legendary:Kinglet", "https://cdn.epic/kinglet.jpg"))
        # Lutris: what its services list but it hasn't installed; not Steam's, not its website's.
        machinarium = found["lutris:humblebundle.machinarium"]
        self.assertEqual((machinarium["state"], machinarium["install"], machinarium["store"]),
                         ("owned", "lutris:humblebundle:machinarium", "lutris"))
        self.assertEqual(found["lutris:1"]["state"], "ready")
        self.assertNotIn("lutris:humblebundle.celeste", found)
        self.assertFalse(any(g["name"] == "Lutris website game" for g in found.values()))
        self.assertEqual(found["riot:valorant"]["state"], "ready")
        for g in found.values():
            self.assertTrue(g["install"] == "" or self.q.INSTALLABLE.fullmatch(g["install"]), g)
            self.assertTrue(self.q.GAME_ID.fullmatch(g["id"]), g["id"])

    def test_installed_first_then_the_rest(self):
        order = [g["id"] for g in self.q.library(lasts={}, minutes={}, now=1700000100)]
        first_owned = min(i for i, key in enumerate(order) if key in ("steam:1091500", "steam:1172470", "epic:Quail"))
        self.assertTrue(all(order.index(key) < first_owned for key in ("steam:620", "steam:570", "epic:Sugar", "riot:valorant")))
        self.assertEqual(order[0], "steam:620")                    # played lately

    def test_offline_and_without_a_key_from_whats_kept(self):
        self.assertEqual(self.q.steam_key(), "")                  # no key; the list kept from before still counts
        found = self.library()
        self.assertEqual(found["steam:1091500"]["state"], "owned")
        # And without that list: what's installed, as before.
        for kept in self.q.OWNED.glob("steam-*.json"):
            kept.unlink()
        found = self.library()
        self.assertNotIn("steam:1091500", found)
        self.assertEqual(found["steam:620"]["state"], "ready")

    def test_heroic_downloading_while_its_open(self):
        found = self.q.heroic_downloads(running=True)
        self.assertEqual(found, {("gog", "1207658924"): ("downloading", 2 * 1024 ** 3)})
        put(self.heroic / "store/download-manager.json", {"queue": [
            {"params": {"appName": "A", "runner": "legendary"}, "startTime": 1, "status": "paused"},
            {"params": {"appName": "B", "runner": "nile"}, "startTime": 0},
            {"params": {"appName": "x;y", "runner": "gog"}}, {"params": {"appName": "C", "runner": "wine"}}, "junk"]})
        self.assertEqual(self.q.heroic_downloads(running=True), {("legendary", "A"): ("paused", 0), ("nile", "B"): ("waiting", 0)})
        (self.heroic / "store/download-manager.json").write_text("{broken")
        self.assertEqual(self.q.heroic_downloads(running=True), {})

    def test_lutris_without_its_database(self):
        (self.lutris / "pga.db").write_bytes(b"not a database")
        self.assertEqual(self.q.lutris_owned(), [])
        self.assertEqual(self.q.lutris_owned((self.tmp / "missing",)), [])

    def test_the_library_command(self):
        out = io.StringIO()
        stand_alone = "local:0123456789abcdef01234567"
        with mock.patch.object(self.q.subprocess, "Popen", lambda *a, **k: None), contextlib.redirect_stdout(out), \
                mock.patch.object(self.q, "RUNTIME", self.tmp), mock.patch.object(self.q, "PROTONDB_LOCK", self.tmp / "protondb.lock"), \
                mock.patch.object(self.q, "HEROIC_ROOTS", (self.heroic,)), mock.patch.object(self.q, "LUTRIS_ROOTS", (self.lutris,)), \
                mock.patch.object(self.q, "local_windows_games", return_value={stand_alone: {"name": "Aster"}}), \
                mock.patch.object(self.q, "played", return_value=[{"key": stand_alone, "last": 12345, "minutes": 6}]):
            self.q.main(["library"])
        found = {g["id"]: g for g in json.loads(out.getvalue())}
        self.assertEqual(found["steam:1091500"]["state"], "owned")
        self.assertEqual(found["epic:Quail"]["install"], "heroic:legendary:Quail")
        game = found[stand_alone]
        self.assertEqual((game["here"], game["plays"], game["state"]), (stand_alone, "monet", "ready"))
        self.assertEqual((game["last"], game["minutes"]), (12345, 6))


class SteamDiscovery(Fixture):
    def refresh(self):
        q = self.q
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(q, "RUNTIME", self.tmp), \
                mock.patch.object(q, "local_windows_games", return_value={}), \
                mock.patch.object(q, "protondb_stale", return_value=[]), \
                mock.patch.object(q, "shared_here", return_value=False), \
                mock.patch.object(q.subprocess, "Popen", side_effect=AssertionError("unexpected process")):
            q.main(["library"])
        return {row["id"]: row for row in json.loads(out.getvalue())}

    def test_one_snapshot_per_refresh_even_with_an_alias_and_a_second_client(self):
        q = self.q
        alias, other = self.tmp / "alias", self.tmp / "other"
        alias.symlink_to(self.steam)
        q.STEAM_ROOTS = self.steam, alias, other
        login_users(self.steam, (BEN, "Ben", True, 1700000000))
        self.owned_list(BEN, [{"appid": "620", "name": "Portal 2"}])
        manifest(self.steam, 730, "Counter-Strike 2", "1026", BytesDownloaded=31, BytesToDownload=100)
        manifest(other, 570, "Dota 2", LastPlayed=1710000000)
        config = self.steam / "userdata/1/config/localconfig.vdf"
        config.parent.mkdir(parents=True)
        config.write_text('"UserLocalConfigStore" { "Software" { "Valve" { "Steam" { "apps" { '
                          '"730" { "LastPlayed" "1720000000" } "620" { "Playtime" "17" } } } } } }')
        with mock.patch.object(q, "steam_section", wraps=q.steam_section) as read, \
                mock.patch.object(q, "steam_cover", side_effect=AssertionError("redundant artwork search")):
            games = self.refresh()
        paths = [call.args[0].resolve() for call in read.call_args_list]
        self.assertEqual(len(paths), len(set(paths)), paths)
        self.assertEqual(set(games), {"steam:620", "steam:730", "steam:570"})
        self.assertEqual(games["steam:620"]["minutes"], 17)
        self.assertEqual(games["steam:730"]["progress"], 31)
        self.assertEqual(games["steam:730"]["last"], 1720000000)
        self.assertEqual(games["steam:570"]["last"], 1710000000)
        manifest(self.steam, 730, "Counter-Strike 2", "4")
        login_users(self.steam, (ANNA, "Anna", True, 1700000001))
        games = self.refresh()
        self.assertEqual(games["steam:730"]["state"], "ready")
        self.assertNotIn("steam:620", games)

    def test_bad_sections_and_counters_do_not_hide_other_games(self):
        steam = self.steam
        (steam / "config").mkdir()
        (steam / "config/loginusers.vdf").write_text('"users" "partial"')
        (steam / "steamapps/libraryfolders.vdf").write_text('"libraryfolders" "partial"')
        (steam / "steamapps/appmanifest_570.acf").write_text('"AppState" "partial"')
        config = steam / "userdata/1/config/localconfig.vdf"
        config.parent.mkdir(parents=True)
        config.write_text('"UserLocalConfigStore" { "Software" { "Valve" { "Steam" { "apps" "partial" } } } }')
        manifest(steam, 730, "Counter-Strike 2", "²", LastPlayed="²", SizeOnDisk="9" * 5000)
        manifest(steam, 620, "Portal 2", "1026", BytesDownloaded="²", BytesToDownload="100")
        games = self.refresh()
        self.assertEqual(set(games), {"steam:730", "steam:620"})
        self.assertEqual(games["steam:730"]["size"], 0)
        self.assertEqual(games["steam:620"]["progress"], 0)
        manifest(steam, 570, "Dota 2")
        self.assertIn("steam:570", self.refresh())

    def test_fifos_and_oversize_metadata_are_skipped_before_reading(self):
        folder = self.steam / "steamapps"
        os.mkfifo(folder / "appmanifest_570.acf")
        with (folder / "appmanifest_620.acf").open("wb") as stream:
            stream.truncate(100 * 1024 * 1024)
        original = os.open
        def guarded(path, flags):
            self.assertTrue(flags & os.O_NONBLOCK)
            return original(path, flags)
        with mock.patch.object(os, "open", guarded):
            self.assertEqual(list(self.q.steam_games()), [])

    def test_only_requested_covers_are_looked_up_and_flat_files_still_win(self):
        q = self.q
        cache = self.steam / "appcache/librarycache"
        for appid in ("620", "730", "570"):
            (cache / appid / "hash").mkdir(parents=True)
            for name in ("library_hero.jpg", "library_600x900.jpg", "icon.png"):
                (cache / appid / "hash" / name).touch()
        (cache / "730_library_hero.jpg").touch()
        manifest(self.steam, 730, "Counter-Strike 2", LastPlayed=1700000001)
        manifest(self.steam, 620, "Portal 2", LastPlayed=1700000000)
        with mock.patch.object(os, "scandir", wraps=os.scandir) as scan:
            games = self.refresh()
        visits = [str(call.args[0]) for call in scan.call_args_list]
        self.assertNotIn(str(cache / "570"), visits)
        self.assertEqual(visits.count(str(cache / "620")), 1)
        self.assertEqual(games["steam:730"]["hero"], (cache / "730_library_hero.jpg").as_uri())
        self.assertEqual(games["steam:620"]["tall"], (cache / "620/hash/library_600x900.jpg").as_uri())
        with mock.patch.object(q, "steam_cover", wraps=q.steam_cover) as cover:
            recent = q.played(limit=1, windows_played={})
        cover.assert_called_once_with(self.steam, "730")
        self.assertNotIn("steam_root", recent[0])
        self.assertEqual(recent[0]["art"], (cache / "730/hash/library_600x900.jpg").as_uri())

    def test_banners_use_the_same_snapshot_and_keep_an_online_fallback(self):
        q = self.q
        login_users(self.steam, (BEN, "Ben", True, 1700000000))
        self.owned_list(BEN, [{"appid": "620", "name": "Portal 2"}])
        manifest(self.steam, 730, "Counter-Strike 2")
        cache = self.steam / "appcache/librarycache"
        flat = cache / "730_header.jpg"
        nested = cache / "620/Steam #1 – 100%/header.jpg"
        nested.parent.mkdir(parents=True)
        flat.write_bytes(b"jpg")
        nested.write_bytes(b"jpg")
        with mock.patch.object(q, "steam_pictures", wraps=q.steam_pictures) as pictures:
            games = self.refresh()
        pictures.assert_called_once()
        for appid, path in (("730", flat), ("620", nested)):
            self.assertEqual(games["steam:" + appid]["localArt"], path.as_uri())
            self.assertEqual(games["steam:" + appid]["art"], q.STEAM_ART.format(appid))
        flat.unlink()
        nested.unlink()
        flat.symlink_to(self.steam / "config/loginusers.vdf")
        os.mkfifo(nested)
        for row in self.refresh().values():
            self.assertNotIn("localArt", row)
            self.assertTrue(row["art"].startswith("https://"))

    def test_checking_windows_folder_skips_local_game_sizes(self):
        q = self.q
        (self.tmp / "Games").mkdir()
        (self.steam / "steamapps/libraryfolders.vdf").write_text(
            '"libraryfolders" { "0" { "path" "' + str(q.SHARED) + '" "apps" { "730" "123" } } }')
        with mock.patch.object(q, "HOME", self.tmp), mock.patch.object(q, "DATA_HOME", self.tmp), \
                mock.patch.object(q, "shared_state", return_value={"state": "open"}), \
                mock.patch.object(q, "du", side_effect=AssertionError("unrelated directory scan")):
            found = q.shared_info()
        self.assertEqual((found["steam"], found["games"], found["size"]), (True, 1, 123))


class SteamGraphics(Fixture):
    def test_direct_umu_proton_launch_has_a_valid_id_without_changing_steam_or_gpu_overrides(self):
        game = runpy.run_path(str(self.q.STEAM_GAME_HELPER))
        runner = "/Steam Library/compatibilitytools.d/UMU-Proton-11.0-2e-x86_64/proton"
        game_exe = "C:/Program Files/Test Game/game.exe"
        command = ["steam-launch-wrapper", "--", "/runtime/_v2-entry-point", "--", runner,
                   "waitforexitandrun", game_exe, "-fullscreen"]
        env = {"SteamAppId": "123456", "SteamGameId": "123456", "DRI_PRIME": "0",
               "MONET_STEAM_GAME": "helper", "MONET_STEAM_AUTO_GPU": "{}"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(os, "execvpe") as execute:
            game["main"](command)
        self.assertEqual(execute.call_args.args, (command[0], command, {
            "SteamAppId": "123456", "SteamGameId": "123456", "DRI_PRIME": "0", "UMU_ID": "umu-123456"}))
        choose = game["steam_umu_id"]
        self.assertEqual(choose([runner, "run", game_exe], {"SteamGameId": "77"}), "umu-77")
        for override in ({"UMU_ID": "umu-custom"}, {"GAMEID": "umu-default"},
                         {"SteamAppId": "0"}, {"SteamAppId": "2147483648"},
                         {"SteamAppId": "123\n"}, {"SteamAppId": "9" * 100}):
            self.assertIsNone(choose(command, env | override))
        for args in (["cs2.sh", "-steam"], [runner, "runinprefix", game_exe],
                     ["/Proton Experimental/proton", "run", game_exe],
                     ["/GE-Proton11-5/proton", "run", game_exe], [game_exe, runner]):
            self.assertIsNone(choose(args, env))

    def test_games_only_overlay_on_one_gpu_uses_the_game_helper_not_the_steam_client(self):
        q = self.q
        q.OVERLAY = self.tmp / "environment.d/monet-mangohud.conf"
        q.MANGOHUD_CONF = self.tmp / "MangoHud.conf"
        q.GAME_BOOST_OFF = self.tmp / "off"
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}, clear=True), \
                mock.patch.object(q, "game_graphics", return_value={}), \
                mock.patch.object(q, "game_cards", return_value=[]), \
                mock.patch.object(q, "prepare_steam_games") as prepare:
            q.steam_command(["/usr/bin/steam"])
            prepare.assert_not_called()
            q.set_overlay(True)
            _, client = q.steam_command(["/usr/bin/steam"])
            prepare.assert_called_once_with()
            self.assertNotIn("MANGOHUD", client)
            self.assertEqual(client["MONET_STEAM_GAME"], str(q.STEAM_GAME_HELPER))
            q.GAME_BOOST_OFF.touch()
            q.steam_command(["/usr/bin/steam"])
            prepare.assert_called_once_with()

    def test_game_installed_after_steam_started_inherits_gpu_without_live_profile_edits(self):
        q = self.q
        prepare = q.prepare_steam_games
        login_users(self.steam, (ANNA, "Anna", True, 20))
        config = self.profile('"620" { "LaunchOptions" "my-settings" }')
        original = config.read_bytes()
        cards = [{"Default": {"data": True}, "Discrete": {"data": False}},
                 {"Default": {"data": False}, "Discrete": {"data": True},
                  "Environment": {"data": ["DRI_PRIME", "pci-0000_03_00_0"]}}]
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}, clear=True), \
                mock.patch.object(q, "GAME_BOOST_OFF", self.tmp / "boost-off"), \
                mock.patch.object(q, "STEAM_BATTERY_GPU_OFF", self.tmp / "battery-off"), \
                mock.patch.object(q, "game_cards", return_value=cards), \
                mock.patch.object(q, "power_mode", return_value=("balanced", ["balanced", "performance"])), \
                mock.patch.object(q, "power_policy", return_value={"mode": "automatic"}), \
                mock.patch.object(q, "busjson", return_value=True) as battery, \
                mock.patch.object(q, "steam_closed_for_setup", return_value=True) as closed, \
                mock.patch.object(q, "prepare_steam_games", wraps=lambda: prepare(self.steam)):
            _, client = q.steam_command(["/usr/bin/steam"])
            closed.return_value = False
            manifest(self.steam, "730", "Counter-Strike 2")
            battery.return_value = False
            # First Play from the library inherits the existing client. No
            # per-game helper or second call to steam_command is involved.
            request = [sys.executable, "-c", "import os; print(os.environ['DRI_PRIME'])"]
            self.assertEqual(subprocess.check_output(request, text=True, env=client).strip(), "pci-0000_03_00_0")
            self.assertFalse(prepare(self.steam))
            self.assertEqual(config.read_bytes(), original)
            self.assertEqual(list(config.parent.iterdir()), [config])
            closed.return_value = True
            self.assertTrue(prepare(self.steam))
            self.assertEqual(config.read_text().count("MONET_STEAM_GAME"), 1)
            self.assertIn('"LaunchOptions" "my-settings"', config.read_text())

    def profile(self, games, user=ANNA):
        config = self.steam / "userdata" / str(int(user) - 76561197960265728) / "config/localconfig.vdf"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text('"UserLocalConfigStore" { "Software" { "Valve" { "Steam" { "Apps" { '
                          + games + ' } } } } "Unrelated" "unchanged" }')
        return config

    def test_closed_client_setup_is_private_preserves_options_and_remembers_removal(self):
        login_users(self.steam, (ANNA, "Anna", True, 20), (BEN, "Ben", False, 10))
        custom = '"620" { "LaunchOptions" "mangohud %command% -foo" }'
        config = self.profile('"730" { "LastPlayed" "12" } ' + custom + ' "10" { "launchoptions" "" }')
        other = self.profile('"730" {}', BEN)
        previous, other_previous = config.read_bytes(), other.read_bytes()
        for app in ("730", "620", "10", "20"):
            manifest(self.steam, app, "Game " + app)
        manifest(self.steam, "100", "Not installed", flags="2")
        manifest(self.steam, "200", "Steam Linux Runtime")
        with mock.patch.object(self.q, "steam_closed_for_setup", return_value=True):
            self.assertTrue(self.q.prepare_steam_games(self.steam))
            changed = config.read_text()
            self.assertEqual(changed.count(self.q.vdf_quote(self.q.STEAM_GAME_OPTION)), 3)
            for value in (custom, '"LastPlayed" "12"', '"Unrelated" "unchanged"', '"20"'):
                self.assertIn(value, changed)
            for ignored in ('"100"', '"200"'):
                self.assertNotIn(ignored, changed)
            self.assertEqual(other.read_bytes(), other_previous)
            before = config.with_name("localconfig.vdf.before-monet-graphics")
            self.assertEqual(before.read_bytes(), previous)
            self.assertEqual(stat.S_IMODE(before.stat().st_mode), 0o600)
            self.assertFalse(self.q.prepare_steam_games(self.steam))
            config.write_bytes(previous)  # The player removed the generated options.
            manifest(self.steam, "30", "A later install")
            self.assertTrue(self.q.prepare_steam_games(self.steam))
            self.assertEqual(config.read_text().count("MONET_STEAM_GAME"), 1)
            self.assertIn('"30"', config.read_text())
            self.assertEqual(before.read_bytes(), previous)

    def test_never_write_a_running_ambiguous_or_replaced_profile(self):
        q = self.q
        login_users(self.steam, (ANNA, "Anna", True, 20))
        manifest(self.steam, "730", "Counter-Strike 2")
        path = self.profile('"730" {}')
        original = path.read_text()
        for invalid in (original[:-1], original + " unfinished", original.replace('"730" {}', '"730" {} "730" {}'),
                        original.replace('"730" {}', '"730" {"LaunchOptions" "" "launchoptions" "mine"}')):
            self.assertIsNone(q.steam_game_defaults(invalid, {"730"}))
        with mock.patch.object(q, "steam_closed_for_setup", return_value=False):
            self.assertFalse(q.prepare_steam_games(self.steam))
        with mock.patch.object(q, "steam_closed_for_setup", side_effect=[True, False]):
            self.assertFalse(q.prepare_steam_games(self.steam))
        self.assertEqual(path.read_text(), original)
        def race(text, ids):
            path.write_text("Steam wrote a new version")
            return "our version"
        with mock.patch.object(q, "steam_closed_for_setup", return_value=True), mock.patch.object(q, "steam_game_defaults", race):
            self.assertFalse(q.prepare_steam_games(self.steam))
        self.assertEqual(path.read_text(), "Steam wrote a new version")
        self.assertEqual(list(path.parent.iterdir()), [path])
        target = self.tmp / "original"
        target.write_text(original)
        path.unlink()
        path.symlink_to(target)
        with mock.patch.object(q, "steam_closed_for_setup", return_value=True):
            self.assertFalse(q.prepare_steam_games(self.steam))
        self.assertEqual(target.read_text(), original)

    def test_unknown_client_state_and_failed_publication_leave_the_profile_retryable(self):
        q = self.q
        login_users(self.steam, (ANNA, "Anna", True, 20))
        manifest(self.steam, "730", "Counter-Strike 2")
        config = self.profile('"730" {}')
        original = config.read_bytes()
        with mock.patch.object(q.subprocess, "run", side_effect=FileNotFoundError):
            self.assertFalse(q.prepare_steam_games(self.steam))
        with mock.patch.object(q.subprocess, "run") as query:
            query.return_value.returncode = 2
            self.assertFalse(q.prepare_steam_games(self.steam))
            query.return_value.returncode = 1
            with mock.patch.object(q.os, "replace", side_effect=OSError("disk full")):
                self.assertFalse(q.prepare_steam_games(self.steam))
            self.assertEqual(config.read_bytes(), original)
            self.assertEqual(list(config.parent.iterdir()), [config])
            self.assertTrue(q.prepare_steam_games(self.steam))

    @unittest.skipUnless(sys.platform.startswith("linux"), "Steam's Linux launch options")
    def test_one_client_environment_rechecks_power_each_play_and_preserves_arguments(self):
        q = self.q
        base = self.tmp / "helper folder"
        base.mkdir()
        game = base / "monet-steam-game"
        shutil.copy2(q.STEAM_GAME_HELPER, game)
        (base / "monet-quick").write_text(
            "import os\nfrom pathlib import Path\nGPU_HINTS = {'DRI_PRIME'}\n"
            "def game_graphics():\n"
            "    if 'DRI_PRIME' in os.environ: return {'DRI_PRIME': os.environ['DRI_PRIME']}\n"
            "    return {'DRI_PRIME': '1'} if Path(os.environ['POWER']).exists() else {}\n")
        power = self.tmp / "plugged"
        env = {"PATH": "/usr/bin:/bin", "POWER": str(power), "SteamAppId": "730"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(q, "STEAM_GAME_HELPER", game), \
                mock.patch.object(q, "game_graphics", return_value={}), \
                mock.patch.object(q, "discrete_graphics", return_value={"DRI_PRIME": "1"}), \
                mock.patch.object(q, "game_cards"), mock.patch.object(q, "GAME_BOOST_OFF", self.tmp / "off"), \
                mock.patch.object(q, "prepare_steam_games") as setup:
            _, client = q.steam_command(["/usr/bin/steam"])
            setup.assert_called_once_with()
        def play(environment):
            script = q.STEAM_GAME_OPTION.replace("%command%", '"$@"')
            command = ["/bin/sh", "-c", script, "steam", sys.executable, "-c",
                       "import os,sys,json;print(json.dumps([os.getenv('DRI_PRIME'),os.getenv('SteamAppId'),sys.argv[1:]]))",
                       "one two", "$HOME", "--", "a; b"]
            return json.loads(subprocess.check_output(command, env=environment, timeout=5))
        self.assertEqual(play(client), [None, "730", ["one two", "$HOME", "--", "a; b"]])
        power.touch()
        self.assertEqual(play(client)[0], "1")
        self.assertEqual(play(dict(client, DRI_PRIME="0"))[0], "0")
        self.assertNotIn("DRI_PRIME", client)
        power.unlink()
        self.assertIsNone(play(client)[0])
        self.assertIsNone(play(dict(client, DRI_PRIME="1", MONET_STEAM_AUTO_GPU='{"DRI_PRIME":"1"}'))[0])
        self.assertIsNone(play(env)[0])  # Stock Steam, outside Monet.

    @unittest.skipUnless(sys.platform.startswith("linux"), "Steam's Linux launch options")
    def test_same_client_reads_overlay_at_play_and_preserves_explicit_overrides(self):
        q = self.q
        config = self.tmp / "game settings"
        q.OVERLAY = config / "environment.d/monet-mangohud.conf"
        q.MANGOHUD_CONF = config / "MangoHud/MangoHud.conf"
        client = {"HOME": str(self.tmp), "PATH": "/usr/bin:/bin", "XDG_CONFIG_HOME": str(config),
                  "SteamAppId": "730", "MONET_STEAM_GAME": str(q.STEAM_GAME_HELPER),
                  "MONET_STEAM_AUTO_GPU": "{}"}
        def play(**extras):
            code = "import os;print(os.getenv('MANGOHUD', '-'))"
            return subprocess.check_output([q.STEAM_GAME_HELPER, sys.executable, "-c", code],
                                           env=dict(client, **extras), text=True, timeout=6).strip()
        self.assertEqual(play(), "-")
        q.set_overlay(True)
        self.assertEqual(play(), "1")
        self.assertEqual(play(MANGOHUD="0"), "0")
        self.assertEqual(play(DISABLE_MANGOHUD="1"), "-")
        q.set_overlay(False)
        self.assertEqual(play(), "-")
        self.assertEqual(play(MANGOHUD="1"), "1")
        self.assertEqual(play(MANGOHUD="1", MONET_MANGOHUD="all"), "0")
        self.assertNotIn("MANGOHUD", client)

    def test_frame_timers_only_follow_automatic_cs2_client_offload(self):
        main = runpy.run_path(str(self.q.STEAM_GAME_HELPER))["main"]
        slack = self.tmp / "timerslack_ns"
        disabled = self.tmp / "game-boost-off"

        def launch(*args, app="730", battery=False, boost=True, gpu="1", initial="50000", profile="balanced"):
            if boost:
                disabled.unlink(missing_ok=True)
            else:
                disabled.touch()
            slack.write_text(initial + "\n")
            env = {"SteamAppId": app, "DRI_PRIME": gpu, "MONET_STEAM_AUTO_GPU": '{"DRI_PRIME":"1"}'}
            cards = [{"Default": {"data": True}, "Discrete": {"data": False}},
                     {"Default": {"data": False}, "Discrete": {"data": True},
                      "Environment": {"data": ["DRI_PRIME", "1"]}}]
            command = ["steam-launch-wrapper", "--", *args]
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(runpy, "run_path", return_value=vars(self.q)), \
                    mock.patch.object(self.q, "GAME_BOOST_OFF", disabled), \
                    mock.patch.object(self.q, "busjson", return_value=battery), \
                    mock.patch.object(self.q, "power_mode", return_value=(profile, ["balanced", "performance"])), \
                    mock.patch.object(self.q, "power_policy", return_value={"mode": "automatic"}), \
                    mock.patch.object(self.q, "game_cards", return_value=cards), \
                    mock.patch.dict(main.__globals__, Path=lambda p: slack if p == "/proc/self/timerslack_ns" else Path(p)), \
                    mock.patch.object(os, "execvpe") as execute:
                main(command)
                self.assertEqual(execute.call_args.args[:2], (command[0], command))
            return slack.read_text().strip()

        client = "/Steam Library/game/cs2.sh"
        self.assertEqual(launch(client, "-steam", "-w", "1920", "-h", "1200"), "1")
        self.assertEqual(launch("/game/bin/linuxsteamrt64/cs2"), "1")
        self.assertEqual(launch(client, app="620"), "50000")
        self.assertEqual(launch("other", "--file=cs2"), "50000")
        self.assertEqual(launch("cs2.exe"), "50000")
        self.assertEqual(launch(client, "-dedicated"), "50000")
        self.assertEqual(launch(client, "-tools"), "50000")
        self.assertEqual(launch(client, battery=True), "50000")
        self.assertEqual(launch(client, battery=None), "50000")
        self.assertEqual(launch(client, profile="power-saver"), "50000")
        self.assertEqual(launch(client, boost=False), "50000")
        self.assertEqual(launch(client, gpu="0"), "50000")
        self.assertEqual(launch(client, initial="25000"), "25000")

    def test_frame_timer_access_is_optional(self):
        tighten = runpy.run_path(str(self.q.STEAM_GAME_HELPER))["tighten_frame_timers"]
        with mock.patch.object(Path, "read_text", side_effect=FileNotFoundError):
            tighten()
        with mock.patch.object(Path, "read_text", return_value="50000\n"), \
                mock.patch.object(Path, "write_text", side_effect=PermissionError) as write:
            tighten()
            write.assert_called_once()

    def test_games_and_library_actions_start_the_same_native_client(self):
        image = {"steam": "/usr/bin/steam", "bazzite-steam": "/usr/bin/bazzite-steam"}
        hints = {"__NV_PRIME_RENDER_OFFLOAD": "1", "VK_LOADER_DRIVERS_SELECT": "*nvidia*"}
        q = self.q
        expected = {"DISPLAY": ":42", **hints, "MONET_STEAM_GAME": str(q.STEAM_GAME_HELPER),
                    "MONET_STEAM_AUTO_GPU": json.dumps(hints)}
        with mock.patch.dict(os.environ, {"DISPLAY": ":42"}, clear=True), \
                mock.patch.object(q.shutil, "which", side_effect=image.get), \
                mock.patch.object(q, "prepare_steam_games"), \
                mock.patch.object(q, "game_graphics", return_value=hints), \
                mock.patch.object(q.subprocess, "Popen") as launch:
            q.play("steam:730")
            q.play("730")
            q.steam_page("730")
            q.hand_to("steam", "steam://open/downloads")
            self.assertEqual([call.args[0] for call in launch.call_args_list], [
                ["/usr/bin/bazzite-steam", "-silent", "steam://rungameid/730"],
                ["/usr/bin/bazzite-steam", "-silent", "steam://rungameid/730"],
                ["/usr/bin/bazzite-steam", "steam://nav/games/details/730"],
                ["/usr/bin/bazzite-steam", "steam://open/downloads"]])
            for call in launch.call_args_list:
                self.assertEqual(call.kwargs["env"], expected)
                self.assertNotIn("MONET_GAME", call.kwargs["env"])
            self.assertEqual(dict(os.environ), {"DISPLAY": ":42"})
            with mock.patch.object(q.os, "execvpe") as replace:
                q.main(["steam-client", "/usr/bin/bazzite-steam", "steam://open/games"])
                replace.assert_called_once_with("/usr/bin/bazzite-steam",
                    ["/usr/bin/bazzite-steam", "steam://open/games"], expected)

    def test_explicit_graphics_and_other_launchers_are_preserved(self):
        q = self.q
        with mock.patch.dict(os.environ, {"DRI_PRIME": "0"}, clear=True), \
                mock.patch.object(q.shutil, "which", side_effect=lambda name: "/local/bin/" + name), \
                mock.patch.object(q.subprocess, "Popen") as launch, mock.patch.object(q, "busjson") as bus:
            q.play("steam:730")
            self.assertEqual(launch.call_args.args[0][0], "steam")
            self.assertEqual(launch.call_args.kwargs["env"], {"DRI_PRIME": "0"})
            q.play("lutris:42")
            self.assertNotIn("env", launch.call_args.kwargs)
            bus.assert_not_called()
        with mock.patch.object(q.os, "execvpe") as replace:
            self.assertEqual(q.main(["steam-client", "not-steam", "steam://open/games"]), 1)
            self.assertEqual(q.main(["steam-client", "flatpak", "run", "another.app", q.STEAM_FLATPAK]), 1)
            replace.assert_not_called()

    def test_flatpak_gets_graphics_inside_steam_and_respects_user_overrides(self):
        q = self.q
        app = "com.valvesoftware.Steam"
        command = ["/usr/bin/flatpak", "run", "--branch=stable", "--file-forwarding", app, "@@u", "%U", "@@"]
        with mock.patch.object(q, "DATA_HOME", self.tmp), \
                mock.patch.object(q, "game_graphics", return_value={"DRI_PRIME": "1"}) as select, \
                mock.patch.object(q.shutil, "which", side_effect=lambda name: name == "flatpak"), \
                mock.patch.object(q.subprocess, "Popen") as launch:
            q.play("steam:730")
            self.assertEqual(launch.call_args.args[0], ["flatpak", "run", "--env=DRI_PRIME=1", app,
                                                        "-silent", "steam://rungameid/730"])
            select.assert_called_once_with(steam_client=True)
            self.assertEqual(q.steam_command(command), (command[:2] + ["--env=DRI_PRIME=1"] + command[2:], None))
            select.reset_mock()
            custom = command[:2] + ["--env=DRI_PRIME=0"] + command[2:]
            self.assertEqual(q.steam_command(custom), (custom, None))
            override = self.tmp / "flatpak/overrides" / app
            override.parent.mkdir(parents=True)
            override.write_text("[Environment]\nDRI_PRIME=0\n")
            self.assertEqual(q.steam_command(command), (command, None))
            select.assert_not_called()

    def test_gpu_label_only_names_an_unambiguous_target(self):
        cards = [{"Default": {"data": True}, "Discrete": {"data": False}, "Name": {"data": "Integrated"}},
                 {"Default": {"data": False}, "Discrete": {"data": True}, "Name": {"data": "RTX A500"},
                  "Environment": {"data": ["__NV_PRIME_RENDER_OFFLOAD", "1"]}}]
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(self.q, "game_cards", return_value=cards):
            self.assertEqual(self.q.steam_gpu_name(), "RTX A500")
            with mock.patch.dict(os.environ, {"DRI_PRIME": "0"}):
                self.assertEqual(self.q.steam_gpu_name(), "")
            cards.reverse()
            self.assertEqual(self.q.steam_gpu_name(), "RTX A500")
            del cards[0]["Environment"]
            self.assertEqual(self.q.steam_gpu_name(), "")


class Installing(Fixture):
    def test_store_result_only_opens_a_numeric_steam_product_page(self):
        with mock.patch.object(self.q, "hand_to", return_value=True) as launch, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.q.main(["steam-store", "4262460"]), 0)
            for value in ("0", "steam:4262460", "4262460/extra", "12345678901"):
                self.q.main(["steam-store", value])
            launch.assert_called_once_with("steam", "steam://store/4262460")

    def test_each_launchers_own_installer(self):
        started = []
        with mock.patch.object(self.q.shutil, "which", lambda name: name in ("steam", "xdg-open")), \
                mock.patch.object(self.q.subprocess, "Popen", lambda command, **kw: started.append(command)):
            for game in ("steam:1091500", "heroic:legendary:Quail", "heroic:gog:1207658924", "lutris:humblebundle:machinarium"):
                self.assertTrue(self.q.INSTALLABLE.fullmatch(game), game)
                self.q.main(["install", game])
            self.q.main(["downloads", "steam"])
        self.assertEqual(started, [["steam", "steam://install/1091500"],
                                   ["xdg-open", "heroic://launch?appName=Quail&runner=legendary"],
                                   ["xdg-open", "heroic://launch?appName=1207658924&runner=gog"],
                                   ["xdg-open", "lutris:install/humblebundle:machinarium"],
                                   ["steam", "steam://open/downloads"]])
        started.clear()
        with mock.patch.object(self.q.shutil, "which", lambda name: name in ("heroic", "lutris")), \
                mock.patch.object(self.q.subprocess, "Popen", lambda command, **kw: started.append(command)):
            self.q.main(["install", "heroic:nile:amzn1.adg.product.abc-123"])
            self.q.main(["install", "lutris:egs:Quail"])
            self.q.main(["downloads", "heroic"])
        # With its window: Heroic asks whether to install it, then shows its install dialog.
        self.assertEqual(started, [["heroic", "heroic://launch?appName=amzn1.adg.product.abc-123&runner=nile"],
                                   ["lutris", "lutris:install/egs:Quail"], ["heroic"]])
        started.clear()
        with mock.patch.object(self.q.shutil, "which", lambda name: True), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()), \
                mock.patch.object(self.q.subprocess, "Popen", lambda command, **kw: started.append(command)):
            for game in ("steam:12a", "steam:1;rm -rf", "heroic:sideload:x", "heroic:legendary:a&b=c", "heroic:gog:..",
                         "lutris:steam:620", "lutris:egs:a/b", "lutris:xdg:x", "epic:Quail", "lutris:1"):
                self.assertIsNone(self.q.INSTALLABLE.fullmatch(game), game)
                self.q.main(["install", game])
            self.q.main(["downloads", "elsewhere"])
        self.assertEqual(started, [])


class TheWindow(unittest.TestCase):
    """What Games shows of it."""

    def test_all_installed_or_not_installed(self):
        games = GAMES.read_text(encoding="utf-8")
        self.assertIn('model: [["all", i18n("All")], ["installed", i18n("Installed")], ["notinstalled", i18n("Not installed")]]', games)
        self.assertIn('return which === "all" || (which === "notinstalled") === notInstalled(g)', games)
        # Recent: downloading first, then installed, then the rest, each by when it was played.
        self.assertIn("const rank = g => busy(g) ? 0 : notInstalled(g) ? 2 : 1", games)
        self.assertIn("games.filter(g => g.last > 0 && !notInstalled(g))", games)
        for words in ('i18n("%1 · Not installed", storeName(game.store))', 'i18n("%1 · Download paused", storeName(game.store))',
                      'i18n("%1 · Waiting to download", storeName(game.store))',
                      'i18n("%1 · Downloading, %2%", storeName(game.store), game.progress)'):
            self.assertIn(words, games)
        # Keys reach the choices, with a ring.
        block = games[games.index("id: showChoice"):games.index("id: showLabel")]
        for line in ("activeFocusOnTab: true", "Keys.onReturnPressed: root.show = modelData[0]", "border.color: look.lily"):
            self.assertIn(line, block)

    def test_install_play_or_the_download(self):
        games = GAMES.read_text(encoding="utf-8")
        self.assertIn("if (notInstalled(game) && game.install)\n            install(game)", games)
        self.assertIn('run(["helper", "install", game.install])', games)
        self.assertIn('run(["helper", "downloads", game.launcher])', games)
        self.assertIn('items.push(["install", i18n("Install in Monet")])', games)
        self.assertIn('path: tile.toInstall ? "M12 4v11M7 10.5l5 5 5-5M5 19.5h14" : "M8 5.5L18 12 8 18.5z"', games)
        page = PAGE.read_text(encoding="utf-8")
        self.assertIn('text: page.toInstall ? i18n("Install with %1", page.app.launcherName(page.game))', page)
        self.assertIn('i18n("Size once installed")', page)

    def test_downloads_looked_at_only_while_on_screen(self):
        games = GAMES.read_text(encoding="utf-8")
        self.assertIn('readonly property bool watching: visible && visibility !== Window.Minimized\n'
                      '        && (typeof windowActivity === "undefined" || windowActivity.active)', games)
        self.assertIn("running: root.watching && root.trackDownloads && !root.libraryBusy && !root.libraryProblem", games)
        host = (ROOT / "linux/libexec/monet-games").read_text(encoding="utf-8")
        self.assertIn('engine.rootContext().setContextProperty("windowActivity", activity)', host)
        self.assertIn("activity.watch(engine.rootObjects()[0])", host)
        # Steam's list: asked in the background, never waited on.
        self.assertIn('run(["helper", "owned-refresh"], out => {', games)

    def test_the_steam_key_once(self):
        games = GAMES.read_text(encoding="utf-8")
        self.assertIn('onClicked: Qt.openUrlExternally("https://steamcommunity.com/dev/apikey")', games)
        self.assertIn("echoMode: TextInput.PasswordEchoOnEdit", games)
        self.assertIn('root.run(["helper", "steam-key-hint-off"])', games)
        self.assertNotIn('run(["helper", "steam-key", ', games)  # never on the command line


try:
    from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickItem, QQuickWindow
    from PySide6.QtTest import QTest
    QT = True
except ImportError:
    QT = False


def game(ident, name, state, **more):
    return dict({"id": ident, "name": name, "store": ident.split(":")[0], "plays": "monet", "why": "", "here": "",
                 "windows": "", "shared": False, "move": False, "progress": None, "locate": "", "art": "", "last": 0,
                 "minutes": 0, "size": 0, "favorite": False, "tall": "", "hero": "", "state": state, "install": "",
                 "launcher": "steam"}, **more)


LIBRARY = [game("steam:620", "Portal 2", "ready", here="steam:620", last=1700000000, minutes=90),
           game("steam:570", "Dota 2", "downloading", here="steam:570", progress=45),
           game("steam:1091500", "Cyberpunk 2077", "owned", install="steam:1091500"),
           game("epic:Quail", "Quail", "owned", install="heroic:legendary:Quail", launcher="heroic", size=5000000000)]


if QT:
    class FakeHelper(QObject):
        done = Signal(int, str, int, str)
        wanted = Signal(str)

        def __init__(self, owned, hold_windows=False):
            super().__init__()
            self.ticket, self.calls, self.fed, self.owned = 0, [], [], owned
            self.hold_windows = hold_windows
            self.probes = []

        @Slot("QVariantList", result=int)
        def run(self, command):
            return self.feed(command, None)

        @Slot("QVariantList", str, result=int)
        def feed(self, command, text):
            self.ticket += 1
            ticket = self.ticket
            self.calls.append(list(command))
            if command == ["monet"]:
                self.probes.append(ticket)
                if not self.hold_windows:
                    QTimer.singleShot(1, lambda: self.done.emit(ticket, "Windows   Not found\n", 0, ""))
                return ticket
            if text is not None:
                self.fed.append(text)
            verb = command[1] if len(command) > 1 else ""
            out = {"library": LIBRARY, "owned-refresh": self.owned, "shared": {},
                   "steam-key": dict(self.owned, key=True, state="ok", count=4, saved=True)}.get(verb, {})
            code = getattr(self, "open_result", 0) if verb == "menu-app-open" else 0
            QTimer.singleShot(1, lambda: self.done.emit(ticket, json.dumps(out), code, ""))
            return ticket


@unittest.skipUnless(QT, "Qt/Kirigami runtime")
class TheWindowItself(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setOrganizationName("monet-games-tests")
        cls.app.setOrganizationDomain("tests.invalid")
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("library_games", str(ROOT / "linux/libexec/monet-games"))
        cls.games = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cls.games)

    def open(self, owned, hold_windows=False):
        self.engine, self.errors = QQmlApplicationEngine(), []
        self.engine.warnings.connect(lambda values: self.errors.extend(v.toString() for v in values))
        self.helper, self.words = FakeHelper(owned, hold_windows), self.games.Words()
        context = self.engine.rootContext()
        context.setContextObject(self.words)
        for name, value in {"helper": self.helper, "blurBehind": False,
                            "art": (ROOT / "linux/share/monet/settings").as_uri() + "/",
                            "brush": (ROOT / "linux/share/monet/textures/brush.png").as_uri()}.items():
            context.setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(GAMES)))
        self.assertTrue(self.engine.rootObjects(), self.errors)
        self.window = self.engine.rootObjects()[0]
        self.addCleanup(self.close)
        self.window.setWidth(1140)
        self.window.setHeight(760)
        deadline = time.monotonic() + 3
        while not self.window.property("loaded") and time.monotonic() < deadline:
            QTest.qWait(10)
        QTest.qWait(100)

    def close(self):
        self.window.close()
        self.engine.deleteLater()
        QTest.qWait(5)

    def items(self):
        todo, found = [self.window.contentItem()], []
        while todo:
            item = todo.pop()
            todo.extend(item.childItems())
            found.append(item)
        return found

    def visible_texts(self):
        return [i.property("text") for i in self.items() if i.isVisible() and isinstance(i.property("text"), str)]

    def shown(self):
        return [g["id"] for g in self.window.property("shown").toVariant()]

    def test_open_steam_reports_a_lost_reply_without_launching_again(self):
        self.open({"steam": True, "key": True, "state": "ok"})
        self.helper.open_result = 2
        self.window.openSteam()
        QTest.qWait(70)
        self.assertEqual(self.helper.calls.count(["helper", "menu-app-open", b"steam.desktop".hex()]), 1)
        notice = next(i for i in self.items() if i.objectName() == "launchNotice")
        self.assertTrue(notice.isVisible())
        self.assertIn("Steam", notice.property("message"))

    def test_fortnite_uses_the_linux_setup_even_with_an_old_windows_only_mark(self):
        self.open({"steam": True, "key": True, "state": "ok"})
        self.window.setProperty("windowsHere", False)
        title = game("epic:Fortnite", "Fortnite", "ready", launcher="heroic", plays="windows",
                     why="anticheat", here="heroic:legendary:Fortnite")
        self.window.setProperty("games", [title])
        self.window.openPage(title)
        QTest.qWait(240)
        self.assertIn("Fortnite setup", self.visible_texts())
        self.assertNotIn("Review setup", self.visible_texts())
        self.window.play(title)
        self.assertIn(["helper", "open", "games#eac"], self.helper.calls)
        self.assertFalse(self.window.property("sheetOpen"))
        self.assertFalse(any(call[:2] in (["monet", "play"], ["helper", "play"]) for call in self.helper.calls))

    def test_windows_only_game_opens_settings_without_a_restart_or_download(self):
        self.open({"steam": True, "key": True, "state": "ok"})
        self.window.setProperty("windowsHere", False)
        title = game("steam:123", "Test game", "ready", plays="windows", move=True)
        self.window.setProperty("games", [title])
        self.window.openPage(title)
        QTest.qWait(250)
        self.assertIn("Review setup", self.visible_texts())
        self.assertIn(self.window.property("windowsSetupHint"), self.visible_texts())
        self.window.play(title)
        QTest.qWait(250)
        self.assertIn("Review setup", self.visible_texts())
        self.window.go()
        self.assertIn(["helper", "open", "windows"], self.helper.calls)
        self.assertFalse(any(call[:2] in (["monet", "windows"], ["monet", "play"], ["helper", "windows-setup-start"])
                             for call in self.helper.calls))
        self.assertFalse(self.window.property("sheetOpen"))

    def test_rob_run_search_and_download_do_not_restart_or_claim_ownership(self):
        self.open({"steam": True, "key": True, "state": "ok"})
        self.window.setProperty("windowsHere", False)
        self.window.setProperty("games", [])
        self.window.setProperty("query", "rob run")
        QTest.qWait(120)
        self.assertEqual(self.shown(), ["steam:4262460"])
        self.assertTrue(any(i.objectName() == "gamesWindows" and i.isVisible() for i in self.items()))
        found = self.window.property("shown").toVariant()[0]
        self.window.openPage(found)
        self.window.play(found)
        QTest.qWait(230)
        self.assertIn("Open Steam store", self.visible_texts())
        self.window.downloadForWindows(found)
        self.assertIn(["helper", "steam-store", "4262460"], self.helper.calls)
        self.window.setProperty("query", "")
        self.assertEqual(self.shown(), [])
        owned = game("steam:4262460", "ROB RUN", "owned", plays="windows")
        self.window.setProperty("games", [owned])
        self.window.setProperty("query", "robrun")
        self.assertEqual(self.shown(), ["steam:4262460"])
        self.window.setProperty("windowsHere", True)
        self.window.setProperty("shared", {"state": "open", "mine": True, "steam": True})
        self.window.play(owned)
        QTest.qWait(250)
        self.assertIn("Download in Monet", self.visible_texts())
        self.assertTrue(any("Choose Windows games" in t for t in self.visible_texts()))
        self.window.downloadForWindows(owned)
        self.assertIn(["helper", "install", "steam:4262460"], self.helper.calls)
        self.assertFalse(any(c[:2] in (["monet", "windows"], ["monet", "play"]) for c in self.helper.calls))
        self.assertFalse(self.errors, self.errors)

    def test_restart_and_install_passes_the_selected_steam_id_to_bridge(self):
        self.open({"steam": True, "key": True, "state": "ok"})
        self.window.setProperty("windowsHere", True)
        title = game("steam:4262460", "ROB RUN", "owned", plays="windows")
        self.window.play(title)
        QTest.qWait(230)
        self.assertIn("Restart & Install", self.visible_texts())
        self.assertNotIn(["monet", "play", title["id"]], self.helper.calls)
        self.window.go()
        QTest.qWait(1400)
        self.assertIn(["monet", "play", title["id"]], self.helper.calls)
        self.assertNotIn(["monet", "windows"], self.helper.calls)
        self.assertFalse(self.errors, self.errors)

    def test_all_installed_and_not_installed(self):
        self.open({"steam": True, "name": "Ben", "key": True, "hint": True, "state": "ok", "count": 2, "changed": False})
        self.assertEqual(self.shown(), ["steam:570", "steam:620", "steam:1091500", "epic:Quail"])
        texts = self.visible_texts()
        for words in ("All", "Installed", "Not installed", "Steam · Not installed", "Epic · Not installed, 5.0 GB",
                      "Steam · Downloading, 45%", "Steam key"):
            self.assertIn(words, texts)
        self.assertNotIn("Add Steam key", texts)
        self.window.setProperty("show", "notinstalled")
        QTest.qWait(50)
        self.assertEqual(self.shown(), ["steam:1091500", "epic:Quail"])
        self.window.setProperty("show", "installed")
        QTest.qWait(50)
        self.assertEqual(self.shown(), ["steam:570", "steam:620"])
        # Continue playing has only what's installed.
        self.assertEqual([g["id"] for g in self.window.property("lately").toVariant()], ["steam:620"])
        self.assertEqual(self.errors, [])

    def test_install_and_the_download_from_the_covers(self):
        self.open({"steam": True, "name": "Ben", "key": True, "hint": True, "state": "ok", "count": 2, "changed": False})
        from PySide6.QtCore import Q_ARG, QMetaObject, Qt
        for ident in ("steam:1091500", "epic:Quail", "steam:570", "steam:620"):
            chosen = next(g for g in LIBRARY if g["id"] == ident)
            QMetaObject.invokeMethod(self.window, "play", Qt.DirectConnection, Q_ARG("QVariant", chosen))
        QTest.qWait(20)
        self.assertEqual([c for c in self.helper.calls if c[1:2] in (["install"], ["downloads"], ["play"])],
                         [["helper", "install", "steam:1091500"], ["helper", "install", "heroic:legendary:Quail"],
                          ["helper", "downloads", "steam"], ["helper", "play", "steam:620"]])
        # A game's page: Install with its launcher.
        self.window.setProperty("pageId", "epic:Quail")
        QTest.qWait(50)
        self.assertIn("Install with Heroic", self.visible_texts())
        self.assertIn("Size once installed", self.visible_texts())

    def test_add_game_registers_the_chosen_local_file(self):
        self.open({"steam": False, "hint": False})
        self.assertIn("Add game", self.visible_texts())
        from PySide6.QtCore import Q_ARG, QMetaObject, Qt
        chosen = "file:///home/test/Outer%20World.exe"
        self.assertTrue(QMetaObject.invokeMethod(self.window, "addLocalGame", Qt.DirectConnection,
                                                 Q_ARG("QVariant", chosen)))
        QTest.qWait(100)
        self.assertIn(["helper", "add-local-game", chosen], self.helper.calls)
        self.assertEqual(self.window.property("show"), "installed")
        self.assertEqual(self.errors, [])

    def test_the_steam_key_goes_on_stdin(self):
        self.open({"steam": True, "name": "Ben", "key": False, "hint": True, "state": "", "count": 0, "changed": False})
        self.assertIn("Add Steam key", self.visible_texts())
        self.window.setProperty("keyOpen", True)
        QTest.qWait(450)
        self.assertIn("Open Steam's key page and sign in as Ben. Type monet as the domain name, agree, and approve it in the "
                      "Steam app on your phone. Then copy the key and paste it here.", self.visible_texts())
        from PySide6.QtCore import Q_ARG, QMetaObject, Qt
        QMetaObject.invokeMethod(self.window, "saveKey", Qt.DirectConnection, Q_ARG("QVariant", "nope"))
        self.assertIn("That doesn't look like a Steam key", self.window.property("keyProblem"))
        self.assertEqual(self.helper.fed, [])
        QMetaObject.invokeMethod(self.window, "saveKey", Qt.DirectConnection, Q_ARG("QVariant", KEY))
        deadline = time.monotonic() + 2
        while self.window.property("keyOpen") and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertFalse(self.window.property("keyOpen"))
        self.assertEqual(self.helper.fed, [KEY])
        self.assertIn(["helper", "steam-key"], self.helper.calls)
        self.assertFalse(any(KEY in " ".join(c) for c in self.helper.calls))
        self.assertTrue(self.window.property("owned").toVariant()["key"])
        self.assertEqual(self.errors, [])

    def test_windows_probe_is_shared_and_failed_refresh_keeps_the_last_answer(self):
        self.open({"steam": False}, hold_windows=True)
        button = next(i for i in self.items() if i.objectName() == "gamesWindows")
        self.assertEqual(button.property("text"), "Checking…")
        self.assertFalse(button.isEnabled())
        self.window.play(game("steam:4262460", "ROB RUN", "owned", plays="windows"))
        self.window.go()
        self.assertTrue(self.window.property("sheetOpen"))
        self.assertNotIn(["helper", "open", "windows"], self.helper.calls)
        for _ in range(10):
            self.window.checkWindows(False)
        self.assertEqual(len(self.helper.probes), 1)
        self.helper.done.emit(self.helper.probes[0], "Monet beta\n  Windows   Ready\n", 0, "")
        self.assertEqual(button.property("text"), "Open Windows")
        self.window.checkWindows(False)
        self.assertEqual(len(self.helper.probes), 1)
        self.window.checkWindows(True)
        self.helper.done.emit(self.helper.probes[1], "  Windows   Not found\n", 1, "failed")
        self.assertEqual(button.property("text"), "Open Windows")
        QTest.qWait(1700)
        self.assertEqual(len(self.helper.probes), 3)
        self.helper.done.emit(self.helper.probes[2], "Windows   Unavailable\n", 0, "")
        self.assertFalse(self.window.property("windowsChecking"))
        self.assertTrue(self.window.property("windowsHere"))
        self.window.checkWindows(True)
        self.helper.done.emit(self.helper.probes[3], "Windows   Not found\n", 0, "")
        self.assertEqual(button.property("text"), "Install Windows…")
        self.assertEqual(self.errors, [])

    def test_first_probe_retries_once_then_offers_a_manual_check(self):
        self.open({"steam": False}, hold_windows=True)
        button = next(i for i in self.items() if i.objectName() == "gamesWindows")
        self.helper.done.emit(self.helper.probes[0], "", 1, "timeout")
        self.assertEqual(button.property("text"), "Checking…")
        QTest.qWait(1700)
        self.helper.done.emit(self.helper.probes[1], "incomplete", 0, "")
        self.assertTrue(button.isEnabled())
        self.assertEqual(button.property("text"), "Check again")
        button.clicked.emit()
        self.assertEqual(len(self.helper.probes), 3)
        self.helper.done.emit(self.helper.probes[2], "Windows   Ready\n", 0, "")
        self.assertEqual(button.property("text"), "Open Windows")
        self.assertEqual(self.errors, [])

    def test_only_read_only_windows_probe_times_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            program = Path(tmp) / 'stand-in'
            program.write_text('#!/bin/sh\nexec /usr/bin/sleep 0.3\n')
            program.chmod(0o700)
            results = []
            with mock.patch.dict(self.games.PROGRAMS, {"monet": str(program)}), \
                    mock.patch.object(self.games, "STATUS_PROGRAM", str(program)), \
                    mock.patch.object(self.games, "STATUS_TIMEOUT_MS", 60):
                helper = self.games.Helper()
                helper.done.connect(lambda ticket, out, code, err: results.append((ticket, code)))
                check = helper.run(["monet"])
                action = helper.run(["monet", "windows"])
                deadline = time.monotonic() + 3
                while len(results) < 2 and time.monotonic() < deadline:
                    QTest.qWait(10)
                self.assertEqual(len(results), 2)
                self.assertNotEqual(dict(results)[check], 0)
                self.assertEqual(dict(results)[action], 0)

    def test_the_helper_hands_it_over_on_stdin(self):
        said = []
        with mock.patch.dict(self.games.PROGRAMS, {"helper": "/bin/cat"}):
            helper = self.games.Helper()
            helper.done.connect(lambda ticket, out, code, err: said.append((out, code)))
            helper.feed(["helper"], KEY)
            deadline = time.monotonic() + 3
            while not said and time.monotonic() < deadline:
                QTest.qWait(10)
        self.assertEqual(said, [(KEY, 0)])

    def test_no_steam_no_note(self):
        self.open({"steam": False, "name": "", "key": False, "hint": True, "state": "", "count": 0, "changed": False})
        texts = self.visible_texts()
        self.assertNotIn("Add Steam key", texts)
        self.assertFalse(any(t.startswith("Games shows the Steam games installed here") for t in texts))

    def test_opening_again_restores_a_maximized_window(self):
        self.open({"steam": False, "hint": False})
        self.window.showMaximized()
        QTest.qWait(30)
        self.window.showMinimized()
        QTest.qWait(30)
        self.helper.wanted.emit("")
        QTest.qWait(30)
        self.assertEqual(self.window.visibility(), QQuickWindow.Maximized)

    def test_download_poll_reuses_the_same_library_on_exposure_and_unchanged_replies(self):
        self.open({"steam": False, "hint": False})
        self.window.requestActivate()
        QTest.qWait(200)  # Separate the exposure below from the initial focus event.
        poll = self.window.findChild(QObject, "downloadPoll")
        self.assertTrue(poll.property("running"))
        # Count inspections of an idle game before the one downloading. A poll
        # still asks the helper for updates, but needn't scan unchanged rows.
        counter = self.engine.evaluate("""(game => {
            const state = game.state
            let reads = 0
            Object.defineProperty(game, 'state', { get: () => { ++reads; return state } })
            return () => reads
        })""").call([self.window.property("games").property(0)])
        self.assertTrue(counter.isCallable())
        self.helper.calls.clear()
        self.window.watchingChanged.emit()
        self.assertFalse(poll.property("running"))
        QTest.qWait(50)
        self.assertEqual(self.helper.calls.count(["helper", "library"]), 1)
        self.assertTrue(poll.property("running"))
        self.assertEqual(counter.call().toInt(), 0)

    def test_download_poll_tracks_progress_and_queue_changes(self):
        self.open({"steam": False, "hint": False})
        poll = self.window.findChild(QObject, "downloadPoll")
        for state, progress, running, interval in (("ready", None, False, 30000),
                                                   ("ready", 0, True, 30000),
                                                   ("waiting", None, True, 30000),
                                                   ("downloading", None, True, 5000),
                                                   ("paused", 38, True, 30000),
                                                   ("ready", None, False, 30000)):
            with self.subTest(state=state, progress=progress):
                self.window.setProperty("games", [dict(LIBRARY[1], state=state, progress=progress)])
                self.assertEqual(poll.property("running"), running)
                self.assertEqual(poll.property("interval"), interval)
        self.assertEqual(self.errors, [])

    def test_returning_to_a_download_shares_one_scan_in_either_event_order(self):
        self.open({"steam": False, "hint": False})
        self.window.requestActivate()
        QTest.qWait(50)
        self.assertTrue(self.window.isActive() and self.window.property("watching"))
        for first, second in (("watchingChanged", "activeChanged"), ("activeChanged", "watchingChanged")):
            with self.subTest(first=first):
                self.helper.calls.clear()
                getattr(self.window, first).emit()
                getattr(self.window, second).emit()
                QTest.qWait(50)
                for command in ("library", "shared", "owned-refresh"):
                    self.assertEqual(self.helper.calls.count(["helper", command]), 1, self.helper.calls)
                # Another focus change is independent, even when it follows immediately.
                self.window.activeChanged.emit()
                QTest.qWait(50)
                self.assertEqual(self.helper.calls.count(["helper", "library"]), 2)

    def test_returning_during_a_download_keeps_an_explicit_follow_up_refresh(self):
        self.open({"steam": False, "hint": False})
        self.window.requestActivate()
        QTest.qWait(50)
        self.helper.calls.clear()
        self.window.watchingChanged.emit()
        self.window.activeChanged.emit()
        self.window.refresh()
        QTest.qWait(50)
        self.assertEqual(self.helper.calls.count(["helper", "library"]), 2)

    def test_fast_open_with_a_download_does_not_repeat_the_initial_scan_on_exposure(self):
        self.open({"steam": False, "hint": False})
        self.window.requestActivate()
        QTest.qWait(50)
        opening = self.window.findChild(QObject, "libraryOpening")
        for first, second in (("activeChanged", "watchingChanged"), ("watchingChanged", "activeChanged")):
            with self.subTest(first=first):
                opening.start()  # The library reply arrived before the first activation.
                self.helper.calls.clear()
                getattr(self.window, first).emit()
                getattr(self.window, second).emit()
                self.assertFalse(opening.property("running"))
                self.assertEqual(self.helper.calls, [])


if __name__ == "__main__":
    unittest.main()
