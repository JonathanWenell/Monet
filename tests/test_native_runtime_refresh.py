"""Refresh only declared desktop runtime dependencies; never waive ABI checks."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import call, patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("native_runtime_refresh", ROOT / "image/refresh-native-runtime.py")
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)


class NativeRuntimeRefresh(unittest.TestCase):
    def test_shipped_package_layers_cannot_store_the_build_machines_seed(self):
        recipe = (ROOT / "image/Containerfile").read_text().replace("\\\n", " ")
        for stage in ("FROM ${BASE} AS runtime", "FROM runtime\n"):
            body = recipe.split(stage, 1)[1].split("\nFROM ", 1)[0]
            installs = [line for line in body.splitlines() if line.startswith("RUN ") and "dnf5 -y install" in line]
            self.assertTrue(installs, stage)
            for install in installs:
                # The mounts must be in the actual RPM transaction, since
                # later cleanup would leave the original image layer intact.
                for path in ("/run", "/tmp", "/var/lib/systemd", "/var/lib/containers", "/var/lib/tpm2-tss"):
                    self.assertIn(f"--mount=type=tmpfs,target={path}", install.split())
        self.assertEqual(recipe.rstrip().splitlines()[-1], "RUN bootc container lint --fatal-warnings")

    def test_clamav_uses_freshclam_without_shipping_a_second_database(self):
        recipe = (ROOT / "image/Containerfile").read_text().replace("\\\n", " ")
        install, = [line for line in recipe.splitlines() if "/usr/bin/clamscan" in line]
        transaction = next(cmd for cmd in install.split("&&") if "/usr/bin/clamscan" in cmd)
        self.assertIn("--exclude=clamav-data", transaction.split())
        self.assertIn("/usr/bin/freshclam", transaction.split())
        cleanup = "rmdir -- /var/lib/clamav /var/spool/quarantine"
        self.assertLess(install.index(transaction), install.index(cleanup))
        service = (ROOT / "linux/systemd/monet-signatures.service").read_text()
        self.assertIn("StateDirectory=clamav/monet", service.splitlines())

    def test_signature_directory_is_created_by_tmpfiles_before_freshclam(self):
        linux = ROOT / "linux"
        recipe = (linux / "install.sh").read_text()
        rule = "monet-signatures.conf"
        self.assertIn(f'put 644 "$SRC/tmpfiles/{rule}" /usr/lib/tmpfiles.d/{rule}', recipe)
        config = (linux / "security/freshclam.conf").read_text().splitlines()
        folder = next(line.split()[1] for line in config if line.startswith("DatabaseDirectory "))
        owner = next(line.split()[1] for line in config if line.startswith("DatabaseOwner "))
        self.assertIn(f"User={owner}", (linux / "systemd/monet-signatures.service").read_text().splitlines())
        self.assertIn(f"d {folder} 0755 {owner} {owner} -", (linux / "tmpfiles" / rule).read_text().splitlines())

    def test_only_empty_rpm_mount_points_are_cleaned_up(self):
        finish = (ROOT / "image/finish-image.sh").read_text()
        start = finish.index("for mount in /var/lib/containers /var/lib/tpm2-tss; do")
        command = finish[start:finish.index("\ndone", start) + len("\ndone")]
        with tempfile.TemporaryDirectory() as folder:
            script = command.replace("/var/lib/", "./")
            def cleanup():
                return subprocess.run(["bash", "-eu", "-c", script], cwd=folder, capture_output=True)

            self.assertEqual(cleanup().returncode, 0)
            for name in ("containers", "tpm2-tss"):
                (Path(folder) / name).mkdir()
            self.assertEqual(cleanup().returncode, 0)
            self.assertEqual(list(Path(folder).iterdir()), [])
            state = Path(folder) / "tpm2-tss" / "state"
            state.parent.mkdir()
            state.write_text("unexpected")
            self.assertNotEqual(cleanup().returncode, 0)
            self.assertEqual(state.read_text(), "unexpected")

    def test_builders_share_verified_metadata_and_only_retry_before_installing(self):
        recipe = (ROOT / "image/Containerfile").read_text()
        command = recipe.split("FROM ${BASE} AS repositories\nRUN ", 1)[1].split("\n\n", 1)[0]
        export = recipe.split("FROM ${BASE} AS repositories\n", 1)[1].split("\nFROM ", 1)[0]
        self.assertIn("RUN mv -T /var/cache/libdnf5 /out", export)
        self.assertIn("COPY --from=repositories /out/ /var/cache/libdnf5/", recipe)
        self.assertIn("FROM native-base AS password", recipe)
        for stage in ("FROM ${BASE} AS runtime", "FROM runtime\n"):
            body = recipe.split(stage, 1)[1].split("\nFROM ", 1)[0]
            self.assertIn("from=repositories,source=/out,target=/monet-repos,ro", body)
            self.assertLess(body.index("cp -a /monet-repos/. /var/cache/libdnf5/"), body.index("dnf5 -y install"))
            self.assertNotIn("target=/tmp/", body.split("dnf5 -y install", 1)[0])
            self.assertLess(body.rindex("dnf5 -y install"), body.index("dnf5 clean all"))
        for failures, attempts, success in [(0, 1, True), (2, 3, True), (3, 3, False)]:
            with self.subTest(failures=failures):
                shell = """
                    PATH=/nonexistent
                    sleep() { :; }
                    dnf5() {
                        echo "$@"
                        count=$((count + 1))
                        test "$count" -gt "$failures"
                    }
                """
                result = subprocess.run(["sh", "-ec", shell + command], text=True, capture_output=True,
                                        env={"failures": str(failures)})
                self.assertEqual(result.stdout.splitlines(), ["--refresh makecache"] * attempts)
                self.assertEqual(result.returncode == 0, success)

    def test_builders_using_kparts_share_the_exact_headers_including_okular(self):
        recipe = (ROOT / "image/Containerfile").read_text()
        builder = recipe.split("FROM native-base AS parts-builder\n", 1)[1].split("\nFROM ", 1)[0]
        self.assertIn("--devel kf6-kparts", builder)
        for app in ("editor-recovery", "files-recovery", "archive-recovery", "pdf-recovery"):
            self.assertIn(f"FROM parts-builder AS {app}\n", recipe)
        self.assertEqual(recipe.split("\nFROM ")[-1].splitlines()[0], "runtime")

    def test_partial_frameworks_update_is_filtered_only_during_affected_builds(self):
        recipe = (ROOT / "image/Containerfile").read_text()
        command = recipe.split("FROM ${BASE} AS runtime", 1)[1].split("RUN ", 1)[1].split("\nRUN ", 1)[0]
        config = "/etc/dnf/libdnf5.conf.d/90-monet-build.conf"
        self.assertIn(config, command)
        self.assertGreater(recipe.index("rm -f " + config), recipe.rindex("dnf5 -y install"))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "90-monet-build.conf"
            command = command.replace("/etc/dnf/libdnf5.conf.d", folder)
            for qt, kio, expected in [("6.11.2", "6.32.0", True), ("6.12.1", "6.32.0", False),
                                      ("6.12.1", "6.33.0", False), ("6.11.2", "6.31.0", False)]:
                with self.subTest(qt=qt, kio=kio):
                    target.unlink(missing_ok=True)
                    rpm = f'rpm() {{ case "$4" in qt6-qtbase.*) echo {qt} ;; kf6-kio-core-libs.*) echo {kio} ;; esac; }}\n'
                    subprocess.run(["sh", "-ec", rpm + command], check=True)
                    self.assertEqual(target.exists(), expected)
                    if expected:
                        self.assertEqual(target.read_text(), "[main]\nexcludepkgs=kf6-*-6.33.*\n")

    def test_all_bundle_dependency_closures_are_upgraded_once(self):
        def bundle(path):
            name = Path(path).parent.name
            return {"capture": lambda: {"package_names": ["shared.x86_64", name + ".x86_64"]}}
        with patch.object(runtime, "wallet_packages", return_value=["gnutls.x86_64", "libsecret.x86_64"]), \
                patch.object(runtime.runpy, "run_path", side_effect=bundle) as capture, \
                patch.object(runtime.subprocess, "run") as run:
            runtime.refresh(ROOT / "image")
        self.assertEqual(capture.call_count, len(runtime.BUNDLES))
        expected = sorted({"shared.x86_64", "polkit-kde", "polkit-qt6-1", "kf6-kwallet", "kf6-kwallet-libs", "zstd",
                           "gnutls.x86_64", "libsecret.x86_64",
                           *(name + ".x86_64" for name in runtime.BUNDLES)})
        self.assertEqual(run.call_args_list, [
            call(["dnf5", "-y", "upgrade", *expected], check=True),
            call(["zstd", "--quiet", "--stdout"], input=b"Monet initramfs compressor check\n",
                 stdout=subprocess.DEVNULL, check=True),
        ])

    def test_missing_or_invalid_dependency_capture_never_runs_a_transaction(self):
        for packages in ([], "all", ["--allowerasing"], ["package; command"], [None]):
            with self.subTest(packages=packages), \
                    patch.object(runtime, "wallet_packages", return_value=["kf6-kwallet.x86_64"]), \
                    patch.object(runtime.runpy, "run_path", return_value={"capture": lambda: {"package_names": packages}}), \
                    patch.object(runtime.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    runtime.refresh(ROOT / "image")
                run.assert_not_called()

    def test_wallet_dependencies_are_discovered_from_both_prompt_owners(self):
        with patch.object(runtime.subprocess, "check_output", side_effect=[
                "libsecret-1.so.0 => /opt/fixture/libsecret-1.so.0 (0x1234)\n",
                "libgnutls.so.30 => /opt/fixture/libgnutls.so.30 (0x5678)\n",
                "kf6-kwallet.x86_64\nlibsecret.x86_64\ngnutls.x86_64\n"]) as read:
            self.assertEqual(runtime.wallet_packages(),
                             ["kf6-kwallet.x86_64", "libsecret.x86_64", "gnutls.x86_64"])
        self.assertEqual(read.call_args_list[:2], [call(["ldd", "/usr/bin/ksecretd"], text=True),
                                                  call(["ldd", "/usr/bin/kwalletd6"], text=True)])
        self.assertIn(str(Path("/opt/fixture/libgnutls.so.30").resolve()), read.call_args.args[0])
        self.assertIn(str(Path("/opt/fixture/libsecret-1.so.0").resolve()), read.call_args.args[0])

    def test_missing_wallet_dependency_stops_before_querying_packages(self):
        with patch.object(runtime.subprocess, "check_output", return_value="libsecret-1.so.0 => not found") as read:
            with self.assertRaisesRegex(ValueError, "wallet runtime"):
                runtime.wallet_packages()
        self.assertEqual(read.call_count, 1)

    def test_failed_upgrade_stops_the_build(self):
        with patch.object(runtime, "runtime_packages", return_value=["libplasma.x86_64"]), \
                patch.object(runtime.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "dnf5")):
            with self.assertRaises(subprocess.CalledProcessError):
                runtime.refresh(ROOT / "image")

    def test_incompatible_compressor_stops_before_native_builds(self):
        with patch.object(runtime, "runtime_packages", return_value=["libzstd.x86_64", "zstd"]), \
                patch.object(runtime.subprocess, "run", side_effect=[None, subprocess.CalledProcessError(1, "zstd")]):
            with self.assertRaises(subprocess.CalledProcessError):
                runtime.refresh(ROOT / "image")
