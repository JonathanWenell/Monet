"""Exercise the graphical setup backend without touching firmware, accounts or Steam."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tests.test_look import quick_helper


def report(fail=(), skip=(), *, pending=False):
    results = []
    for label in ("Secure Boot enabled", "Only well-known Machine Owner Keys", "TPM 2.0", "Measured boot",
                  "Signed kernel", "Signed kernel modules", "IOMMU enabled, passthrough disabled",
                  "Kernel lockdown integrity mode", "Kexec disabled", "BPF LSM active"):
        outcome = "FAIL" if label in fail else "SKIP" if label in skip else "PASS"
        results.append(f"\033[1m[{outcome}]\033[0m {label}")
    if pending:
        results.append("EAC's kernel arguments are set for the next boot. Reboot to apply them.")
    elif fail:
        results.append("To set the kernel arguments EAC needs, run ujust check-anticheat --set-kargs")
    else:
        results.append("All 10 checks passed. This system meets the EAC Linux v2 requirements.")
    return "\n".join(results)


class AntiCheat(unittest.TestCase):
    def setUp(self):
        self.q = quick_helper()

    def test_faceit_security_opens_the_boot_row_without_starting_setup(self):
        with patch.object(self.q, "open_settings") as settings:
            self.assertEqual(self.q.main(["open", "security#security-device"]), 0)
            settings.assert_called_once_with("security#security-device")

    def test_require_the_whole_report_even_on_success(self):
        for output, status in (
                (report(), "ready"),
                (report(skip=["Signed kernel modules"]), "blocked"),
                (report(fail=["Measured boot", "Kexec disabled"]), "blocked"),
                (report(fail=["Kexec disabled"]), "review"),
                (report(fail=["Kexec disabled"], pending=True), "restart"),
                (report().replace("[PASS]", "[FAIL]", 1), "blocked"),
                (report().replace("BPF LSM active", "unrecognized"), "unknown"),
                ("All 10 checks passed. This system meets the EAC Linux v2 requirements.", "unknown")):
            self.assertEqual(self.q.eac_result(output)["status"], status)

    def test_no_admin_call_on_open_or_when_secure_boot_is_off(self):
        q = self.q
        with patch.object(q, "secure_boot", return_value="off"), patch.object(q, "tpm2", return_value=True), \
                patch.object(q.os, "access", return_value=True), patch.object(q, "EAC_RECIPE", Path(__file__)), \
                patch.object(q.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)) as run:
            for action in ("status", "check", "apply"):
                self.assertEqual(q.game_eac(action)["status"], "security")
            self.assertTrue(all(call.args[0] == ["/usr/libexec/hwsupport/valve-hardware"] for call in run.call_args_list))
            run.return_value.returncode = 0
            self.assertEqual(q.game_eac("apply")["status"], "unsupported")

    def test_apply_rechecks_policy_and_never_restarts(self):
        q = self.q
        output = report(fail=["Kexec disabled"])
        checked = subprocess.CompletedProcess([], 0, stdout=output)
        done = subprocess.CompletedProcess([], 0, stdout="Done. Reboot to apply, then run the check.")
        with patch.object(q, "eac_status", return_value={"status": "check"}), \
                patch.object(q, "read_text", return_value="ordinary"), \
                patch.object(q, "run", return_value="quiet lockdown=confidentiality") as pending, \
                patch.object(q.subprocess, "run", return_value=checked) as run:
            self.assertEqual(q.game_eac("apply")["status"], "custom")
            run.assert_called_once()
            pending.return_value = "quiet"
            run.reset_mock()
            self.assertEqual(q.game_eac("check")["status"], "review")
            run.assert_called_once()
            self.assertEqual(run.call_args.kwargs["input"], "")
            run.reset_mock()
            run.side_effect = [checked, done]
            self.assertEqual(q.game_eac("apply")["status"], "restart")
            self.assertEqual([call.args[0] for call in run.call_args_list],
                             [["/usr/bin/ujust", "check-anticheat"], ["/usr/bin/ujust", "check-anticheat", "--set-kargs"]])
            self.assertEqual(run.call_args.kwargs["input"], "y\n")
            run.side_effect = [subprocess.CompletedProcess([], 126), checked, subprocess.TimeoutExpired([], 300)]
            self.assertEqual(q.game_eac("apply")["status"], "cancelled")
            self.assertEqual(q.game_eac("apply")["status"], "unknown")

    def test_old_fortnite_shortcuts_lead_to_epic_setup(self):
        with patch.object(self.q, "open_settings") as settings:
            for command, key in [("play", "heroic:legendary:Fortnite"), ("install", "heroic:legendary:Fortnite"),
                                 ("install", "lutris:egs:Fortnite")]:
                settings.reset_mock()
                self.q.main([command, key])
                settings.assert_called_once_with("games#eac")

    def test_steam_actions_only_open_fixed_targets(self):
        with patch.object(self.q, "hand_to", return_value=True) as hand:
            for action, url in [("steam-runtime", "steam://install/1826330"),
                                ("battleye-runtime", "steam://install/1161040"),
                                ("steam-downloads", "steam://settings/downloads")]:
                self.assertTrue(self.q.game_eac(action)["ok"])
                hand.assert_called_with("steam", url)
            self.assertFalse(self.q.game_eac("steam://run/1")["ok"])
            self.assertEqual(hand.call_count, 3)

    def test_epic_rejects_bad_sources_and_interrupted_downloads_and_never_autostarts(self):
        q = self.q
        with tempfile.TemporaryDirectory() as root:
            q.EPIC_LAUNCHER = Path(root) / "epic" / "test.AppImage"
            header = b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\x00" * 7 + b"\x3e\x00"
            def download(args, **kwargs):
                self.assertEqual(args[-1], q.EPIC_URL)
                self.assertEqual(args[args.index("--proto-redir") + 1], "=https")
                path = Path(args[args.index("--output") + 1])
                with path.open("wb") as stream:
                    stream.write(data)
                    stream.truncate(40 * 1024 * 1024)
                return subprocess.CompletedProcess(args, code, stdout=reply)
            with patch.object(q.subprocess, "run", side_effect=download) as run:
                official = "200 " + q.EPIC_URL
                for code, reply, data in [(0, official, b"MZ"), (1, official, header),
                                          (0, "200 https://somewhere.invalid", header), (0, "206 " + q.EPIC_URL, header)]:
                    self.assertFalse(q.install_epic())
                    self.assertFalse(q.EPIC_LAUNCHER.exists())
                    self.assertEqual(list(q.EPIC_LAUNCHER.parent.iterdir()), [])
                code, reply, data = 0, official, header
                self.assertTrue(q.install_epic())
                self.assertTrue(q.install_epic())
                self.assertEqual(run.call_count, 5)
                self.assertEqual(q.EPIC_LAUNCHER.stat().st_mode & 0o777, 0o700)
                q.EPIC_LAUNCHER.write_bytes(b"existing file")
                self.assertFalse(q.install_epic())
                self.assertEqual(q.EPIC_LAUNCHER.read_bytes(), b"existing file")

    def epic_fixture(self, root):
        q = self.q
        q.DATA_HOME = Path(root)
        q.EPIC_LAUNCHER = q.DATA_HOME / "monet/epic/EpicGamesLauncher-x86_64.AppImage"
        q.EPIC_LAUNCHER.parent.mkdir(parents=True)
        with q.EPIC_LAUNCHER.open("wb") as stream:
            stream.write(b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\x00" * 7 + b"\x3e\x00")
            stream.truncate(40 * 1024 * 1024)
        q.EPIC_LAUNCHER.chmod(0o700)
        return q.epic_entry()

    def test_epic_shortcut_is_discoverable_and_only_manages_the_known_binary(self):
        q = self.q
        runtime = Path(__file__).resolve().parents[1] / "linux/share/monet/monet_runtime/app_management.py"
        review = runpy.run_path(str(runtime))["review"]
        with tempfile.TemporaryDirectory(prefix="Monet app ") as root, patch.object(q, "run", return_value="") as run:
            entry = self.epic_fixture(root)
            self.assertEqual(q.game_eac("install-epic"), {"ok": True, "epicShortcut": True})
            self.assertTrue(q.game_eac("epic-shortcut")["ok"])
            self.assertEqual([call.args[0] for call in run.call_args_list],
                             ["/usr/bin/xdg-mime", "/usr/bin/update-desktop-database"])
            text = entry.read_text()
            fields = q.desktop_entry(text)
            self.assertEqual(fields["MimeType"], q.EPIC_PROTOCOL + ";")
            self.assertEqual(fields["Exec"], f'"{q.EPIC_LAUNCHER}" %u')
            self.assertIn('monet-settings" "games#eac"', text)
            app, = q.app_library([entry.parent], {})
            self.assertEqual(app["name"], "Epic Games Launcher")
            self.assertTrue(app["fortniteSetup"])
            plan = review(entry, fields, root, root)
            self.assertEqual(plan["kind"], "portable")
            self.assertEqual(plan["program"], str(q.EPIC_LAUNCHER))
            self.assertEqual(plan["data"], [])
            fields["Exec"] += " --other"
            self.assertEqual(review(entry, fields, root, root)["kind"], "shortcut")

    def test_epic_shortcut_respects_existing_handlers_and_files(self):
        q = self.q
        for existing in ("other.desktop\n", None):
            with tempfile.TemporaryDirectory() as root, patch.object(q, "run", return_value=existing):
                entry = self.epic_fixture(root)
                self.assertTrue(q.epic_shortcut())
                self.assertNotIn("MimeType=", entry.read_text())
                self.assertNotIn("%u", entry.read_text())
                entry.write_text("custom")
                self.assertFalse(q.epic_shortcut())
                self.assertEqual(entry.read_text(), "custom")
                entry.unlink()
                entry.symlink_to(q.EPIC_LAUNCHER)
                self.assertFalse(q.epic_shortcut())
                self.assertTrue(entry.is_symlink())
        with tempfile.TemporaryDirectory(prefix="unsafe%u") as root:
            entry = self.epic_fixture(root)
            self.assertFalse(q.epic_shortcut())
            self.assertFalse(entry.exists())

    def test_only_a_wholly_managed_profile_can_be_undone(self):
        q = self.q
        with tempfile.TemporaryDirectory() as folder:
            q.EAC_RECEIPT = Path(folder) / "receipt"
            q.EAC_RECIPE = Path(folder) / "check"
            options = " ".join(q.EAC_ARGS)
            q.EAC_RECIPE.write_text(f"EAC_KARGS=({options})\n# --unset-kargs")
            check = subprocess.CompletedProcess([], 0, stdout=report(fail=["Kexec disabled"]))
            done = subprocess.CompletedProcess([], 0, stdout="Done. Reboot to apply, then run the check.")
            with patch.object(q, "eac_status", return_value={"status": "check"}), \
                    patch.object(q, "read_text", return_value="quiet"), \
                    patch.object(q, "run", return_value="quiet") as pending, \
                    patch.object(q.subprocess, "run") as system:
                self.assertFalse(q.game_eac("undo")["canUndo"])
                system.assert_not_called()
                system.side_effect = [check, done]
                pending.side_effect = ["quiet", options, options]
                self.assertTrue(q.game_eac("apply")["canUndo"])
                system.reset_mock()
                pending.side_effect = None
                pending.return_value = options + " iommu=pt"
                self.assertFalse(q.game_eac("undo")["canUndo"])
                system.assert_not_called()
                pending.side_effect = [options, "quiet"]
                system.side_effect = [done]
                self.assertEqual(q.game_eac("undo")["status"], "restored")
                self.assertEqual(system.call_args.args[0], ["/usr/bin/ujust", "check-anticheat", "--unset-kargs"])
                self.assertFalse(q.EAC_RECEIPT.exists())
                system.side_effect = [check, done]
                pending.side_effect = ["quiet intel_iommu=on"]
                self.assertFalse(q.game_eac("apply-custom")["canUndo"])
                self.assertFalse(q.EAC_RECEIPT.exists())

    def test_recheck_requires_a_new_review_if_the_undo_warning_changed(self):
        q = self.q
        check = subprocess.CompletedProcess([], 0, stdout=report(fail=["Kexec disabled"]))
        with patch.object(q, "eac_status", return_value={"status": "check"}), \
                patch.object(q, "read_text", return_value="quiet"), \
                patch.object(q, "run", side_effect=["quiet intel_iommu=on", "quiet"]), \
                patch.object(q.subprocess, "run", return_value=check) as system:
            for action, reversible in (("apply", False), ("apply-custom", True)):
                reply = q.game_eac(action)
                self.assertEqual(reply["status"], "review")
                self.assertIs(reply["reversible"], reversible)
            self.assertEqual(len(system.call_args_list), 2)
            for call in system.call_args_list:
                self.assertEqual(call.args[0], ["/usr/bin/ujust", "check-anticheat"])

    def test_library_never_waits_on_first_request_and_keeps_good_marks(self):
        import io
        import os
        q = self.q
        with tempfile.TemporaryDirectory() as folder:
            q.ANTICHEAT = Path(folder) / "marks.json"
            payload = b'[{"status":"Supported","storeIds":{"steam":730}}]'
            with patch("urllib.request.urlopen", return_value=io.BytesIO(payload)) as fetch:
                self.assertEqual(q.anticheat(), {})
                fetch.assert_not_called()
                self.assertTrue(q.anticheat_refresh())
                self.assertEqual(q.anticheat(), {"730": "here"})
                self.assertFalse(q.anticheat_refresh())
                fetch.assert_called_once()
                for path in (q.ANTICHEAT, q.ANTICHEAT.with_suffix(".attempt")):
                    os.utime(path, (1, 1))
                fetch.side_effect = TimeoutError()
                self.assertFalse(q.anticheat_refresh())
                self.assertFalse(q.anticheat_refresh())
                self.assertEqual(fetch.call_count, 2)
                self.assertEqual(q.anticheat(), {"730": "here"})
