"""Games installed with a Windows executable, without a store or launcher."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from tests.test_look import quick_helper, windows_shortcut


class LocalGames(unittest.TestCase):
    def setUp(self):
        self.q = quick_helper()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.prefix = self.root / "prefix"
        self.registry = self.root / "local-games.json"

    def file(self, path, data=b"MZ"):
        path = self.prefix / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def games(self, runner="proton"):
        return self.q.local_windows_games([(self.prefix, runner)], self.registry)

    def test_game_shortcuts_and_engine_files_are_found_but_tools_are_not(self):
        direct = self.file("drive_c/Program Files/Aster/Aster.exe")
        self.file("drive_c/Program Files/Aster/Aster_Data/globalgamemanagers")
        self.file("drive_c/Program Files/Aster/unins000.exe")
        shortcut = self.file("drive_c/Program Files/Bird/fly.exe")
        self.file("drive_c/users/alex/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Games/Bird.lnk",
                  windows_shortcut(r"C:\Program Files\Bird\fly.exe"))
        self.file("drive_c/Program Files/Drawing/Paint.exe")
        self.file("drive_c/Games/Camp/Setup.exe")
        found = self.games()
        self.assertEqual({(e["name"], e["path"]) for e in found.values()},
                         {("Aster", direct), ("Bird", shortcut)})
        library = self.q.library(marks={}, steam={}, heroic=[], windows=[], shared=set(), movable=False,
                                 lutris=[], liked=set(), local=found)
        self.assertTrue(all(g["id"] == g["here"] and g["plays"] == "monet" for g in library))
        self.assertEqual([g["name"] for g in library], ["Aster", "Bird"])

    def test_an_unrecognized_executable_can_be_added_played_and_forgotten(self):
        path = self.file("drive_c/Program Files/Mountain Walk/Walk.exe")
        self.assertEqual(self.games(), {})
        self.assertFalse(self.q.edit_local_game("file://another-computer/path.exe", registry=self.registry))
        self.assertTrue(self.q.edit_local_game(path.as_uri(), registry=self.registry))
        key = self.q.local_game_id(path)
        self.assertTrue(self.games()[key]["manual"])
        with patch.object(self.q, "local_windows_games", return_value=self.games()), \
                patch.object(self.q, "program_here", return_value=True) as launch:
            self.assertTrue(self.q.play_local_game(key))
            launch.assert_called_once_with(str(path), game=True)
        with patch.object(self.q, "local_windows_games", return_value=self.games("wine")), \
                patch.object(self.q.shutil, "which", return_value="/usr/bin/wine"), \
                patch.object(self.q, "local_game_environment", return_value={"MONET_GAME": "1", "DRI_PRIME": "1"}), \
                patch.object(self.q.subprocess, "Popen") as launch:
            self.assertTrue(self.q.play_local_game(key))
            self.assertEqual(launch.call_args.args[0], ["/usr/bin/wine", str(path)])
            self.assertEqual(launch.call_args.kwargs["env"]["WINEPREFIX"], str(self.prefix))
            self.assertEqual(launch.call_args.kwargs["env"]["MONET_GAME"], "1")
            self.assertEqual(launch.call_args.kwargs["env"]["DRI_PRIME"], "1")
        self.assertTrue(self.q.edit_local_game(key, remove=True, registry=self.registry))
        self.assertEqual(self.games(), {})
        self.assertTrue(path.is_file())

    @staticmethod
    def card(default, discrete, *hints):
        return {"Default": {"data": default}, "Discrete": {"data": discrete}, "Environment": {"data": list(hints)}}

    def test_only_one_known_offload_target_and_only_gpu_keys(self):
        integrated = self.card(True, False)
        gpu = self.card(False, True, "DRI_PRIME", "pci-0000_03_00_0")
        self.assertEqual(self.q.discrete_graphics([gpu, integrated]), {"DRI_PRIME": "pci-0000_03_00_0"})
        for data in (None, {}, [integrated], [None, gpu], [integrated, gpu, gpu],
                     [self.card(True, True), self.card(False, False)], [integrated, self.card(False, False)],
                     [integrated, self.card(False, True, "DRI_PRIME")],
                     [integrated, self.card(False, True, "DRI_PRIME", "1", "LD_PRELOAD", "/tmp/file")],
                     [integrated, self.card(False, True, "DRI_PRIME", "1", "DRI_PRIME", "2")],
                     [integrated, self.card(False, True, "DRI_PRIME", "1\x00")]):
            self.assertEqual(self.q.discrete_graphics(data), {})

    def test_automatic_gpu_selection_is_only_for_plugged_in_games(self):
        off = self.root / "game-boost-off"
        cards = [self.card(True, False), self.card(False, True, "__NV_PRIME_RENDER_OFFLOAD", "1",
                                                   "__GLX_VENDOR_LIBRARY_NAME", "nvidia")]
        plain = {"MONET_GAME": "1"}
        replies = {"OnBattery": False, "GPUs": cards}
        with patch.dict(os.environ, {}, clear=True), patch.object(self.q, "GAME_BOOST_OFF", off), \
                patch.object(self.q, "power_policy", return_value={"mode": "automatic"}) as policy, \
                patch.object(self.q, "power_mode", return_value=("balanced", ["balanced", "performance"])) as profile, \
                patch.object(self.q, "busjson", side_effect=lambda *args: replies[args[-1]]) as bus:
            self.assertEqual(self.q.local_game_environment(), dict(plain, __NV_PRIME_RENDER_OFFLOAD="1",
                                                                  __GLX_VENDOR_LIBRARY_NAME="nvidia"))
            self.assertFalse(os.environ)
            for key, value in (("OnBattery", True), ("OnBattery", None), ("GPUs", None)):
                with patch.dict(replies, {key: value}):
                    self.assertEqual(self.q.local_game_environment(), plain)
            policy.return_value = {"mode": "balanced"}
            self.assertEqual(self.q.local_game_environment(), plain)
            policy.return_value = {"mode": "automatic"}
            for state in (("balanced", ["balanced"]), ("power-saver", ["performance"]), ("", [])):
                profile.return_value = state
                self.assertEqual(self.q.local_game_environment(), plain)
            bus.reset_mock()
            for key in ("DRI_PRIME", "CARDWIRE_ALLOW", "VK_DRIVER_FILES", "DXVK_FILTER_DEVICE_NAME"):
                with patch.dict(os.environ, {key: "0"}):
                    self.assertEqual(self.q.local_game_environment(), {key: "0", **plain})
            off.touch()
            self.assertEqual(self.q.local_game_environment(), plain)
            bus.assert_not_called()

    def test_steam_default_can_cover_new_games_on_battery_without_changing_per_game_policy(self):
        q = self.q
        cards = [self.card(True, False), self.card(False, True, "DRI_PRIME", "1")]
        replies = {"OnBattery": True, "GPUs": cards}
        with patch.dict(os.environ, {}, clear=True), patch.object(q, "GAME_BOOST_OFF", self.root / "boost-off"), \
                patch.object(q, "STEAM_BATTERY_GPU_OFF", self.root / "steam-off"), \
                patch.object(q, "power_policy", return_value={"mode": "automatic"}) as policy, \
                patch.object(q, "power_mode", return_value=("balanced", ["balanced", "performance"])) as profile, \
                patch.object(q, "busjson", side_effect=lambda *args: replies[args[-1]]):
            self.assertEqual(q.game_graphics(steam_client=True), {"DRI_PRIME": "1"})
            self.assertEqual(q.game_graphics(), {})
            q.STEAM_BATTERY_GPU_OFF.touch()
            self.assertEqual(q.game_graphics(steam_client=True), {})
            with patch.dict(replies, OnBattery=False):
                self.assertEqual(q.game_graphics(steam_client=True), {"DRI_PRIME": "1"})
                self.assertEqual(q.game_graphics(), {"DRI_PRIME": "1"})
            q.STEAM_BATTERY_GPU_OFF.unlink()
            for override in ({"OnBattery": None}, {"OnBattery": 1}, {"GPUs": cards[:1]}):
                with patch.dict(replies, override):
                    self.assertEqual(q.game_graphics(steam_client=True), {})
            with patch.dict(os.environ, DRI_PRIME="0"):
                self.assertEqual(q.game_graphics(steam_client=True), {"DRI_PRIME": "0"})
            q.GAME_BOOST_OFF.touch()
            self.assertEqual(q.game_graphics(steam_client=True), {})
            q.GAME_BOOST_OFF.unlink()
            policy.return_value = {"mode": "balanced"}
            self.assertEqual(q.game_graphics(steam_client=True), {})
            policy.return_value = {"mode": "automatic"}
            profile.return_value = ("power-saver", ["power-saver", "performance"])
            self.assertEqual(q.game_graphics(steam_client=True), {})

    def test_overlay_follows_games_but_skips_ordinary_apps_and_installers(self):
        q = self.q
        q.OVERLAY = self.root / "environment.d/monet-mangohud.conf"
        q.MANGOHUD_CONF = self.root / "MangoHud.conf"
        path = str(self.root / "Game.exe")
        with patch.dict(os.environ, {}, clear=True), patch.object(q, "game_graphics", return_value={}), \
                patch.object(q, "ok", return_value=True) as launch:
            q.set_overlay(True)
            self.assertEqual(q.local_game_environment()["MANGOHUD"], "1")
            for game in (True, False):
                self.assertTrue(q.program_here(path, game=game))
                self.assertEqual("--setenv=MANGOHUD=1" in launch.call_args.args, game)
            with patch.dict(os.environ, DISABLE_MANGOHUD="1"):
                self.assertTrue(q.program_here(path, game=True))
                self.assertIn("--setenv=DISABLE_MANGOHUD=1", launch.call_args.args)
                self.assertNotIn("--setenv=MANGOHUD=1", launch.call_args.args)
            q.set_overlay(False)
            self.assertNotIn("MANGOHUD", q.local_game_environment())

    def test_proton_unit_gets_the_game_hint_but_regular_windows_apps_do_not(self):
        path = str(self.root / "Game.exe")
        hints = {"DRI_PRIME": "1", "MONET_GAME": "1"}
        with patch.object(self.q, "local_game_environment", return_value=hints) as choose, \
                patch.object(self.q, "ok", return_value=True) as launch:
            self.assertTrue(self.q.program_here(path))
            choose.assert_not_called()
            self.assertNotIn("--setenv=MONET_GAME=1", launch.call_args.args)
            self.assertTrue(self.q.program_here(path, game=True))
            for key, value in hints.items():
                self.assertIn(f"--setenv={key}={value}", launch.call_args.args)

    def test_windows_apps_keep_explicit_graphics_across_the_service_boundary(self):
        q = self.q
        path = self.file("Drawing.exe")
        for choice in ({"DRI_PRIME": "0"}, {"VK_DRIVER_FILES": "/custom/intel.json"},
                       {"DXVK_FILTER_DEVICE_NAME": "NVIDIA"}, {"CARDWIRE_ALLOW": "0"}):
            with self.subTest(choice=choice), patch.dict(os.environ, choice, clear=True), \
                    patch.object(q, "ok", return_value=True) as launch:
                self.assertTrue(q.program_here(str(path)))
                for key, value in choice.items():
                    self.assertIn(f"--setenv={key}={value}", launch.call_args.args)
                self.assertNotIn("--setenv=MONET_GAME=1", launch.call_args.args)

    def test_built_in_graphics_needs_a_matching_hybrid_laptop_and_both_drivers(self):
        q = self.q
        integrated = dict(self.card(True, False, "CARDWIRE_ALLOW", "0"), Name={"data": "Intel"})
        discrete = self.card(False, True, "__VK_LAYER_NV_optimus", "NVIDIA_only",
                             "VK_LOADER_DRIVERS_SELECT", "*nvidia*,*nouveau*")
        with patch.object(q, "INTEL_VULKAN_FILES", (self.file("i686"), self.file("x86_64"))), \
                patch.object(q, "has_battery", return_value=True) as laptop, \
                patch.object(q, "game_cards") as read:
            for cards in (None, {}, [integrated], [discrete, integrated, integrated], [None, integrated],
                          [dict(integrated, Name=None), discrete], [dict(integrated, Name={"data": "AMD"}), discrete],
                          [integrated, self.card(False, True, "DRI_PRIME", "1")],
                          [self.card(True, False), discrete]):
                read.return_value = cards
                self.assertFalse(q.program_igpu_available(), cards)
            read.return_value = [discrete, integrated]
            self.assertTrue(q.program_igpu_available())
            laptop.return_value = False
            self.assertFalse(q.program_igpu_available())
            laptop.return_value = True
            q.INTEL_VULKAN_FILES[0].unlink()
            self.assertFalse(q.program_igpu_available())

    def test_program_graphics_applies_at_launch_and_never_takes_over_a_game(self):
        q = self.q
        q.PROGRAM_GRAPHICS = self.root / "program-graphics"
        with patch.object(q, "program_igpu_available", return_value=True) as available, \
                patch.object(q, "power_mode", return_value=("balanced", ["power-saver", "balanced"])) as mode, \
                patch.dict(os.environ, {}, clear=True), patch.object(q, "emit") as emit:
            def choose(*args, expected):
                self.assertEqual(q.main(["program-graphics", *args]), 0)
                emit.assert_called_with({"ok": True, "mode": expected})
            choose(expected="power-saver")
            self.assertFalse(q.PROGRAM_GRAPHICS.exists())
            self.assertEqual(q.program_graphics(), {})
            mode.return_value = ("power-saver", ["power-saver", "balanced"])
            intel = {"CARDWIRE_ALLOW": "0", "VK_LOADER_DRIVERS_SELECT": "*intel*"}
            self.assertEqual(q.program_graphics(), intel)
            mode.return_value = ("", [])
            self.assertEqual(q.program_graphics(), {})
            choose("on", expected="on")
            mode.reset_mock()
            self.assertEqual(q.program_graphics(), intel)
            for key in q.GPU_CHOICES | {"MONET_GAME", "VK_ADD_DRIVER_FILES"}:
                with patch.dict(os.environ, {key: "1"}):
                    self.assertEqual(q.program_graphics(), {}, key)
            available.return_value = False
            self.assertEqual(q.program_graphics(), {})
            available.return_value = True
            choose("off", expected="off")
            self.assertEqual(q.program_graphics(), {})
            mode.assert_not_called()
            choose("power-saver", expected="power-saver")
            self.assertEqual(q.main(["program-graphics", "invalid"]), 1)
            self.assertEqual(q.program_graphics_mode(), "power-saver")
            q.PROGRAM_GRAPHICS.write_bytes(b"\xff")
            self.assertEqual(q.program_graphics(), {})
            q.PROGRAM_GRAPHICS.unlink()
            q.PROGRAM_GRAPHICS.mkdir()
            self.assertEqual(q.main(["program-graphics", "on"]), 1)
            self.assertFalse(emit.call_args.args[0]["ok"])

    def test_graphics_probe_does_not_open_a_replaced_download(self):
        q = self.q
        path = self.file("Drawing.exe")
        revision = q.program_revision(path)
        q.PROGRAMS_PREFIX = self.prefix
        def discovery():
            path.write_bytes(b"replacement")
            return {}
        with patch.object(q.shutil, "which", return_value="/usr/bin/umu-run"), \
                patch.object(q, "program_notice"), patch.object(q, "program_environment", return_value={}), \
                patch.object(q, "program_graphics", side_effect=discovery) as graphics, \
                patch.object(q.subprocess, "run") as launch:
            self.assertEqual(q.program_proton(str(path), revision), 1)
            graphics.assert_called_once()
            self.assertEqual(q.program_proton(str(path), revision), 1)
            graphics.assert_called_once()
            launch.assert_not_called()

    def test_games_files_and_applications_pass_the_same_hints_without_rescanning(self):
        q = self.q
        engine = self.file("drive_c/Program Files/Valley/Valley.exe")
        self.file("drive_c/Program Files/Valley/Valley.pck")
        shortcut = self.file("drive_c/Program Files/Bird/fly.exe")
        self.file(q.SHARED_START_MENU + "/Games/Bird.lnk", windows_shortcut(r"C:\Program Files\Bird\fly.exe"))
        solo = self.file("drive_c/GOG Games/Farm/play.EXE")
        main = self.file("drive_c/Games/World/World.exe")
        other = self.file("drive_c/Games/World/editor.exe")
        manual = self.file("Portable game.exe")
        self.assertTrue(q.edit_local_game(manual.as_uri(), registry=self.registry))
        eligible = {engine, shortcut, solo, main, manual}
        self.assertEqual({game["path"] for game in self.games().values()}, eligible)
        hints = {"MONET_GAME": "1", "DRI_PRIME": "1"}
        with patch.object(q, "PROGRAMS_PREFIX", self.prefix), patch.object(q, "LOCAL_GAMES", self.registry), \
                patch.object(q, "local_game_environment", return_value=hints) as choose, \
                patch.object(q, "ok", return_value=True) as launch, \
                patch.object(q, "local_windows_games", side_effect=AssertionError("full game scan")):
            for path in eligible:
                for args in (["program-here", str(path), q.program_revision(path)],
                             ["program-start", str(path).encode().hex()]):
                    with self.subTest(path=path, entry=args[0]):
                        self.assertEqual(q.main(args), 0)
                        self.assertIn("--setenv=MONET_GAME=1", launch.call_args.args)
                        self.assertIn("--setenv=DRI_PRIME=1", launch.call_args.args)
                        if args[0] == "program-here":
                            self.assertEqual(launch.call_args.args[-1], q.program_revision(path))
            choose.reset_mock()
            self.assertTrue(q.edit_local_game(q.local_game_id(manual), remove=True, registry=self.registry))
            for path in (manual, other, self.file("drive_c/Games/Setup.exe"),
                         self.file("drive_c/Games/UnityCrashHandler64.exe"),
                         self.file("drive_c/Program Files/Draw/Paint.exe"),
                         self.file("drive_c/Games/Setup.msi")):
                self.assertEqual(q.main(["program-here", str(path)]), 0)
                self.assertNotIn("--setenv=MONET_GAME=1", launch.call_args.args)
            choose.assert_not_called()

    def test_changed_files_and_inaccessible_shortcuts_cannot_trigger_a_game_launch(self):
        q = self.q
        exe = self.file("drive_c/Games/Garden/Garden.exe")
        revision = q.program_revision(exe)
        exe.write_bytes(b"changed")
        with patch.object(q, "PROGRAMS_PREFIX", self.prefix), patch.object(q, "LOCAL_GAMES", self.registry), \
                patch.object(q, "local_game_environment") as choose, patch.object(q, "program_notice"), \
                patch.object(q, "ok", return_value=True) as launch:
            self.assertFalse(q.program_here(str(exe), revision=revision))
            launch.assert_not_called()
            with patch.object(q, "program_shortcuts", side_effect=PermissionError()):
                self.assertTrue(q.program_here(str(self.file("drive_c/Program Files/Tool.exe"))))
            self.assertNotIn("--setenv=MONET_GAME=1", launch.call_args.args)
            choose.assert_not_called()

    def test_windows_shortcut_case_does_not_hide_an_installed_game(self):
        executable = self.file("drive_c/Program Files/Bird/fly.exe")
        self.file("drive_c/ProgramData/Microsoft/Windows/Start Menu/Programs/Games/Bird.lnk",
                  windows_shortcut(r"C:\PROGRAM FILES\BIRD\FLY.EXE"))
        self.assertEqual({game["path"] for game in self.games().values()}, {executable})
        applications = self.root / "applications"
        self.assertEqual(self.q.program_menu(self.prefix, applications), 1)
        shortcut = applications / "monet-program-bird.desktop"
        self.assertIn(str(executable).encode().hex(), shortcut.read_text())
