"""Exercise the graphical setup backend without touching firmware, accounts or Steam."""
from pathlib import Path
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
                                ("steam-downloads", "steam://settings/downloads")]:
                self.assertTrue(self.q.game_eac(action)["ok"])
                hand.assert_called_with("steam", url)
            self.assertFalse(self.q.game_eac("steam://run/1")["ok"])
            self.assertEqual(hand.call_count, 2)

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
