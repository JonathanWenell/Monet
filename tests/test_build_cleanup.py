import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


if sys.platform != "linux":
    raise unittest.SkipTest("The account cleanup timer uses Linux file locks and /proc")


SCRIPT = Path(__file__).resolve().parents[1] / "tools/clean-local-builds.py"
spec = importlib.util.spec_from_file_location("build_cleanup", SCRIPT)
cleanup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cleanup)


class BuildCleanup(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.repo = Path(work.name).resolve()
        self.target = self.repo / "target"
        (self.repo / "VERSION").write_text("0.9.9-5\n")
        (self.repo / "crates/monet").mkdir(parents=True)
        (self.repo / "crates/monet/Cargo.toml").touch()
        self.cutoff = time.time() - cleanup.AGE

    def old(self, name, data=b"fixture"):
        file = self.target / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        os.utime(file, (self.cutoff - 600,) * 2)
        return file

    def candidates(self):
        return dict(cleanup.artifacts(self.repo, self.cutoff))

    def disk(self, path, backing=b""):
        header = b"QFI\xfb" + (3).to_bytes(4, "big")
        header += (20 if backing else 0).to_bytes(8, "big") + len(backing).to_bytes(4, "big")
        return self.old(path, header + backing)

    def invoke(self, *args, active=False):
        with patch.object(sys, "argv", [str(SCRIPT), "--repo", str(self.repo), *args]), \
                patch.object(cleanup.os, "geteuid", return_value=1000), \
                patch.object(cleanup, "busy", return_value=active), \
                patch.object(cleanup, "old_images", return_value=[]), \
                contextlib.redirect_stdout(io.StringIO()):
            cleanup.main()

    def test_release_and_age_guards(self):
        old = self.old("release0992-refresh/ci/Monet-0.9.9-2-Setup.iso")
        package = self.old("0993/standard-build/release-linux.zip")
        self.old("0993/ci/setup-candidate.zip").touch()
        self.old("0993/ci/test-report.zip")
        self.old("0994/ci/setup-candidate.zip")
        self.old("0995/Monet-0.9.9-5-Installer.iso")
        self.old("0996/ci/setup-candidate.zip")
        self.old("0992/Monet-0.9.9-5-Setup.iso")
        self.old("debug/Monet-0.9.9-1-Setup.iso")
        self.assertEqual(set(self.candidates()), {old, package})
        (self.repo / "VERSION").write_text("unknown")
        with self.assertRaises(ValueError):
            self.candidates()

    def test_pins_symlinks_and_nested_checkouts(self):
        self.old("0993/downloads/Monet-0.9.9-3-Setup.iso")
        self.old("0993/.keep")
        self.old("0992/source/.git")
        self.old("0992/source/ci/setup-candidate.zip")
        other = self.old("unrelated/ci/setup-candidate.zip")
        (self.target / "0991").symlink_to(other.parent.parent, target_is_directory=True)
        (self.target / "0992/Monet-0.9.9-2-Setup.iso").symlink_to(other)
        self.assertFalse(self.candidates())

    def test_backing_chain_including_new_or_pinned_disks(self):
        base = self.disk("qualification099/package/vm/baseline.qcow2")
        leaf = self.disk("0992/vm/candidate.qcow2", b"/mnt/build/baseline.qcow2")
        self.assertEqual(set(self.candidates()), {leaf})
        self.disk("0995/test.qcow2", b"../0992/vm/candidate.qcow2")
        self.assertFalse(self.candidates())
        self.assertTrue(base.exists())

    def test_bad_disk_blocks_vm_cleanup(self):
        self.disk("0992/vm/candidate.qcow2")
        self.old("0995/other.qcow2", b"truncated")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(self.candidates())

    def test_preview_busy_open_and_apply(self):
        file = self.old("0992/ci/setup-candidate.zip")
        self.invoke()
        self.assertTrue(file.exists())
        self.invoke("--apply", active=True)
        self.assertTrue(file.exists())
        with file.open("rb"):
            self.invoke("--apply")
            self.assertTrue(file.exists())
        self.invoke("--apply")
        self.assertFalse(file.exists())
        self.invoke("--apply")

    def test_changed_file_is_preserved(self):
        file = self.old("0992/ci/setup-candidate.zip")
        info = self.candidates()[file]
        file.write_bytes(b"rebuilt")
        with self.assertRaises(RuntimeError):
            cleanup.remove_file(file, info)
        self.assertEqual(file.read_bytes(), b"rebuilt")

    def test_only_old_untagged_monet_images(self):
        monet = {"Created": "2021-01-01T00:00:00+00:00", "Labels": {"org.opencontainers.image.title": "Monet"}}
        images = [monet, dict(monet, RepoTags=["localhost/monet-local:retained"]),
                  dict(monet, Created="2099-01-01T00:00:00+00:00"),
                  dict(monet, Labels={"org.monet.local-source": "installed"}),
                  dict(monet, Labels=None), dict(monet, Labels=None, History=[
                      {"created_by": "COPY /tmp/monet-native-runtime /usr"}]),
                  dict(monet, Labels=None, History=[
                      {"created_by": "RUN python3 /monet-native-runtime/refresh-native-runtime.py --upgrade"}])]
        for i, image in enumerate(images):
            image["Id"] = f"{i:064x}"
        ids = "".join("sha256:" + i["Id"] + "\n" for i in images)
        with patch.object(cleanup.shutil, "which", return_value="/usr/bin/podman"), \
                patch.object(cleanup.subprocess, "check_output", side_effect=[ids, json.dumps(images)]) as run:
            self.assertEqual(cleanup.old_images(self.cutoff), [images[i]["Id"] for i in (0, 5, 6)])
        self.assertIn("dangling=true", run.call_args_list[0].args[0])
