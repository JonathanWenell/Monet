"""Local policy installers must not have to write to the immutable vendor tree."""
from pathlib import Path
import os
import shutil
import stat
import subprocess
import tempfile
import unittest


LINUX = Path(__file__).resolve().parents[1] / "linux"
RULE = LINUX / "tmpfiles/monet-polkit-actions.conf"


class LocalActions(unittest.TestCase):
    def test_image_and_portable_install_share_the_rule(self):
        install = (LINUX / "install.sh").read_text()
        self.assertIn('put 644 "$SRC/tmpfiles/monet-polkit-actions.conf" '
                      '"$TMPFILESDIR/monet-polkit-actions.conf"', install)
        self.assertIn('systemd-tmpfiles --create "$TMPFILESDIR/monet-polkit-actions.conf"', install)
        uninstall = (LINUX / "uninstall.sh").read_text()
        self.assertIn("/etc/tmpfiles.d/monet-polkit-actions.conf", uninstall)
        self.assertNotIn("/etc/polkit-1/actions", uninstall)

    @unittest.skipUnless(shutil.which("systemd-tmpfiles"), "requires systemd-tmpfiles")
    def test_boot_creates_only_the_local_directory_and_keeps_admin_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rules = root / "usr/lib/tmpfiles.d"
            rules.mkdir(parents=True)
            shutil.copyfile(RULE, rules / RULE.name)
            vendor = root / "usr/share/polkit-1/actions"
            vendor.mkdir(parents=True)
            local = root / "etc/polkit-1/actions"
            local.parent.mkdir(parents=True)
            # Imager 2.0.12 picks the first directory that exists, even on a read-only mount.
            def destination():
                return next(path for path in (local, vendor) if path.is_dir())

            self.assertEqual(destination(), vendor)
            command = ["systemd-tmpfiles", "--root", folder, "--boot", "--create", RULE.name]
            subprocess.run(command, check=True, timeout=5)
            self.assertEqual(destination(), local)
            self.assertEqual(list(local.iterdir()), [])
            self.assertEqual(stat.S_IMODE(local.stat().st_mode), 0o755)
            self.assertEqual(local.stat().st_uid, os.geteuid())
            policy = local / "example.policy"
            policy.write_text("local policy")
            local.chmod(0o750)
            subprocess.run(command, check=True, timeout=5)
            self.assertEqual(stat.S_IMODE(local.stat().st_mode), 0o750)
            self.assertEqual(policy.read_text(), "local policy")
            self.assertEqual(list(vendor.iterdir()), [])
