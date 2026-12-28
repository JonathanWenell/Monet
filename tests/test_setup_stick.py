"""One-volume Setup preparation, repair and readback. No real block devices."""
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import pwd
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/share/monet"))
from monet_runtime import setup_usb as usb
from monet_runtime.control_jobs import Jobs, Problem


def release(version="0.9.9-5", number=6):
    name = f"Monet-{version}-Setup.iso"
    tag = "v" + version + (f"-beta.{number}" if number else "")
    return dict(draft=False, prerelease=bool(number), tag_name=tag,
                assets=[dict(name=name, state="uploaded", size=10, digest="sha256:" + "a" * 64)])


class Source(unittest.TestCase):
    build = dict(version="0.9.9-5", beta=3)

    def test_select_latest_on_channel_and_validate_metadata(self):
        releases = [release(number=5), release(), release("0.9.9-6", 1), dict(release(number=7), draft=True)]
        self.assertEqual(usb.select_release(releases, self.build)[0], "v0.9.9-5-beta.6")
        with self.assertRaises(Problem):
            usb.select_release(releases, dict(beta=0))
        self.assertEqual(usb.select_release(releases + [release(number=0)], self.build)[0], "v0.9.9-5")
        for bad in (dict(release(), tag_name="../not-a-tag"), release(number=1), release("0.9.9-3", 0),
                    dict(release(), assets=[]), dict(release(), prerelease=False)):
            with self.assertRaises(Problem):
                usb.select_release([bad], self.build)
        releases[1]["assets"][0]["digest"] = None
        with self.assertRaises(Problem):
            usb.select_release(releases, self.build)  # never silently downgrade

    def test_offline_metadata_requires_a_recent_regular_file(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(usb, "fetch", side_effect=OSError):
            cache = Path(tmp)
            path = cache / "releases.json"
            path.write_text(json.dumps([release()]))
            self.assertEqual(usb.release_info(cache, self.build)[0], "v0.9.9-5-beta.6")
            for timestamp in (1, usb.time.time() + 86400):
                os.utime(path, (timestamp, timestamp))
                with self.assertRaises(Problem):
                    usb.release_info(cache, self.build)
            path.write_text("[" * 5000)
            with self.assertRaises(Problem):
                usb.release_info(cache, self.build)
            path.unlink()
            os.mkfifo(path)
            with self.assertRaises(Problem):
                usb.release_info(cache, self.build)

    def test_cache_write_is_optional_after_successful_lookup(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(usb, "fetch", return_value=json.dumps([release()])), \
                patch.object(usb, "atomic_json", side_effect=OSError):
            self.assertEqual(usb.release_info(Path(tmp), self.build)[0], "v0.9.9-5-beta.6")

    def test_bad_download_never_replaces_cache_or_yields_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "Setup.iso").write_bytes(b"old")
            def fetch(url, limit, output=None, progress=None, *, verify=None, retrying=None):
                if output is None:
                    return json.dumps([release()])
                output.write(b"0123456789")
                output.seek(0)
                return verify(output)
            with patch.object(usb, "fetch", fetch), self.assertRaisesRegex(Problem, "failed verification"):
                with usb.prepare(self.build, cache, Mock(), cache):
                    self.fail("An unverified download reached the writer")
            self.assertEqual((cache / "Setup.iso").read_bytes(), b"old")
            self.assertEqual(sorted(p.name for p in cache.iterdir()), ["Setup.iso", "releases.json"])

    def test_interrupted_download_resumes_or_restarts_if_ranges_are_ignored(self):
        for ranges in (True, False):
            with self.subTest(ranges=ranges), tempfile.TemporaryFile() as output:
                calls = []
                progress = Mock()

                def transfer(command, *, stdin, stdout, stderr):
                    start = int(command[command.index("--continue-at") + 1]) if "--continue-at" in command else 0
                    calls.append(start)
                    self.assertEqual(int(command[command.index("--max-filesize") + 1]), 10 - start)
                    self.assertEqual(stdout.tell(), start)
                    child = MagicMock()
                    child.stderr = io.BytesIO(b"206" if start else b"200")
                    child.__enter__.return_value = child
                    child.poll.side_effect = [None, 0, 0]
                    if len(calls) == 1:
                        os.write(stdout.fileno(), b"0123")
                        child.returncode = 56
                        child.wait.side_effect = usb.subprocess.TimeoutExpired(command, 1)
                    elif start and not ranges:
                        child.returncode = 33
                    else:
                        os.write(stdout.fileno(), b"0123456789"[start:])
                        child.returncode = 0
                    return child

                with patch.object(usb.subprocess, "Popen", transfer), patch.object(usb.time, "sleep"):
                    usb.fetch("https://example.invalid/Setup.iso", 10, output, progress)
                self.assertEqual(calls, [0, 4] if ranges else [0, 4, 0])
                self.assertEqual([call.args[0] for call in progress.call_args_list], [4] if ranges else [4, 0])
                output.seek(0)
                self.assertEqual(output.read(), b"0123456789")

    def test_one_clean_attempt_after_a_failed_resume_within_the_same_deadline(self):
        complete = b'0123456789'
        partial = (18, complete[:4])
        rejected = (33, b'')
        corrupt = (0, b'xxxxxx')
        for attempts, offsets, valid in (
            ([(22, b''), partial, rejected, (0, complete)], [0, 0, 4, 0], True),
            ([partial, corrupt, (0, complete)], [0, 4, 0], True),
            ([partial, corrupt, (0, b'x' * 10)], [0, 4, 0], False),
            ([(0, b'x' * 10)], [0], False),
        ):
            with self.subTest(offsets=offsets, valid=valid), tempfile.TemporaryFile() as output:
                calls = []

                def transfer(command, *, stdin, stdout, stderr):
                    start = int(command[command.index("--continue-at") + 1]) if "--continue-at" in command else 0
                    self.assertEqual(stdout.tell(), start)
                    self.assertEqual(os.fstat(stdout.fileno()).st_size, start)
                    self.assertEqual(int(command[command.index("--max-time") + 1]), 1799 - len(calls))
                    code, data = attempts[len(calls)]
                    calls.append(start)
                    os.write(stdout.fileno(), data)
                    child = MagicMock()
                    child.stderr = io.BytesIO(b"503" if code == 22 else b"206" if start else b"200")
                    child.__enter__.return_value = child
                    child.poll.return_value = child.returncode = code
                    return child

                with patch.object(usb.subprocess, "Popen", transfer), patch.object(usb.time, "sleep"), \
                        patch.object(usb.time, "monotonic", side_effect=range(6)):
                    result = usb.fetch("https://example.invalid/Setup.iso", len(complete), output,
                                       verify=lambda stream: stream.read() == complete)
                self.assertIs(result, valid)
                self.assertEqual(calls, offsets)

    def test_directory_with_iso_name_does_not_hide_verified_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / 'Monet-0.9.9-5-Setup.iso').mkdir()
            (cache / 'Setup.iso').write_bytes(b'0123456789')
            published = release()
            published['assets'][0]['digest'] = 'sha256:' + hashlib.sha256(b'0123456789').hexdigest()

            def extract(command, **kwargs):
                kwargs['stdout'].write(b'set live_source="LABEL=MONETLIVE"\nroot=live:${live_source}')

            with patch.object(usb, "fetch", return_value=json.dumps([published])) as fetch, \
                    patch.object(usb.subprocess, "run", extract), usb.prepare(self.build, cache, Mock(), cache) as payload:
                self.assertEqual(set(payload[1]), set(usb.FILES))
                fetch.assert_called_once_with(usb.API, 2 * usb.BLOCK)

    def test_repeated_truncation_stops_before_disk_work_and_cleans_the_partial_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "Setup.iso").write_bytes(b"old")
            child = MagicMock()
            child.stderr = io.BytesIO(b"200")
            child.__enter__.return_value = child
            child.poll.return_value = child.returncode = 18
            metadata = SimpleNamespace(stdout=json.dumps([release()]))
            with patch.object(usb.subprocess, "run", return_value=metadata), \
                    patch.object(usb.subprocess, "Popen", return_value=child) as transfers, \
                    patch.object(usb.time, "sleep"), self.assertRaises(Problem):
                with usb.prepare(self.build, cache, Mock(), cache):
                    self.fail("Incomplete image reached the writer")
            self.assertEqual(transfers.call_count, 3)
            self.assertEqual((cache / "Setup.iso").read_bytes(), b"old")
            self.assertEqual(sorted(p.name for p in cache.iterdir()), ["Setup.iso", "releases.json"])

    def test_local_copy_must_pass_published_checksum_even_on_offline_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "releases.json").write_text(json.dumps([release()]))
            folder = cache / "Monet-0.9.9-5-beta.6"
            folder.mkdir()
            (folder / "Monet-0.9.9-5-Setup.iso").write_bytes(b"0123456789")
            with patch.object(usb, "fetch", side_effect=OSError()), patch.object(usb.subprocess, "run") as seven:
                with self.assertRaises(Problem), usb.prepare(self.build, cache, Mock(), cache):
                    self.fail("Wrong ISO accepted")
                seven.assert_not_called()


class Stage(unittest.TestCase):
    """A small ISO with one contiguous file and nonzero sector padding."""
    data = bytes(range(256)) * 4096 + b"last byte"
    menu = b'set live_source="LABEL=MONETLIVE"\nroot=live:${live_source}'

    @staticmethod
    def record(name, block, size, directory=False):
        record = bytearray(34 + len(name))
        record[0] = len(record)
        for offset, value in ((2, block), (10, size)):
            record[offset:offset + 8] = value.to_bytes(4, "little") + value.to_bytes(4, "big")
        record[25] = 2 if directory else 0
        record[32] = len(name)
        record[33:33 + len(name)] = name
        return record

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.cache = self.home / "cache"
        self.cache.mkdir()
        self.image = self.cache / "Setup.iso"
        sector = 2048
        sectors = 540
        header = bytearray(sector)
        header[:7] = b"\x01CD001\x01"
        header[80:88] = sectors.to_bytes(4, "little") + sectors.to_bytes(4, "big")
        header[128:132] = b"\x00\x08\x08\x00"
        header[156:190] = self.record(b"", 18, sector, True)
        with self.image.open("wb") as stream:
            stream.seek(16 * sector)
            stream.write(header)
            stream.seek(18 * sector)
            stream.write(self.record(b"LIVEOS", 19, sector, True))
            stream.seek(19 * sector)
            stream.write(self.record(b"SQUASHFS.IMG;1", 24, len(self.data)))
            stream.seek(24 * sector)
            stream.write(self.data + b"padding")
            stream.truncate(sectors * sector)
        self.release = ("v0.9.9-5-beta.6", "Monet-0.9.9-5-Setup.iso", self.image.stat().st_size,
                        hashlib.sha256(self.image.read_bytes()).hexdigest())
        self.extracted = []

        def unpack(command, **kwargs):
            name = command[-1]
            self.extracted.append(name)
            kwargs["stdout"].write(self.data if name == usb.FILES[0] else self.menu)

        for item in (patch.object(usb, "release_info", return_value=self.release),
                     patch.object(usb.subprocess, "run", unpack),
                     patch.object(usb.fcntl, "FICLONERANGE", 123, create=True)):
            item.start()
            self.addCleanup(item.stop)

    def prepare(self):
        return usb.prepare({}, self.home, Mock(), self.cache)

    def clone(self, target, request, args):
        source, offset, size, dest = struct.unpack("=qQQQ", args)
        self.assertEqual((request, offset, dest), (123, 24 * 2048, 0))
        self.assertGreater(size, len(self.data))
        os.pwrite(target, os.pread(source, size, offset), dest)

    def test_tight_space_uses_private_snapshot_and_excludes_padding(self):
        space = SimpleNamespace(f_frsize=4096, f_bavail=32 * 256 + 16)
        with patch.object(usb.os, "fstatvfs", return_value=space), \
                patch.object(usb.fcntl, "ioctl", self.clone), self.prepare() as (sources, hashes, version):
            self.assertEqual(version, "0.9.9-5-beta.6")
            self.assertEqual(self.extracted, list(usb.FILES[1:]))
            self.assertEqual(list(self.cache.iterdir()), [self.image])
            self.image.write_bytes(b"changed after staging")
            for name in usb.FILES:
                self.assertEqual(sources[name].stat().st_nlink, 0)
                expected = self.data if name == usb.FILES[0] else self.menu
                self.assertEqual(sources[name].read_bytes(), expected)
                self.assertEqual(hashes[name], hashlib.sha256(expected).hexdigest())
        self.assertTrue(all(not path.exists() for path in sources.values()))

    def test_unsupported_clone_uses_ordinary_extraction_and_checks_the_result(self):
        with patch.object(usb.fcntl, "ioctl", side_effect=OSError), self.prepare() as (sources, hashes, _):
            self.assertEqual(self.extracted, list(usb.FILES))
            self.assertEqual(sources[usb.FILES[0]].read_bytes(), self.data)
            self.assertEqual(hashes[usb.FILES[0]], hashlib.sha256(self.data).hexdigest())
        with patch.object(usb.fcntl, "ioctl", side_effect=OSError), \
                patch.object(self, "data", b"damaged"), self.assertRaises(Problem), self.prepare():
            self.fail("A bad extraction reached the writer")

    def test_checksum_required_before_cloning_and_source_must_stay_unchanged(self):
        with patch.object(usb.fcntl, "ioctl") as clone:
            with patch.object(usb, "image_checksums", return_value=("incorrect", {})), \
                    patch.object(usb, "download", side_effect=Problem("offline")), self.assertRaises(Problem), self.prepare():
                self.fail("Unverified ISO reached the writer")
            clone.assert_not_called()
            self.assertFalse(self.extracted)
        def change(*args):
            self.clone(*args)
            self.image.write_bytes(b"replaced")
        with patch.object(usb.fcntl, "ioctl", change), self.assertRaisesRegex(Problem, "changed"), self.prepare():
            self.fail("Changed source reached the writer")

    def test_invalid_or_duplicate_records_disable_direct_access(self):
        offset = 19 * 2048
        original = self.image.read_bytes()
        entry = self.record(b"SQUASHFS.IMG;1", 24, len(self.data))
        for record in (entry + entry, entry[:6] + b"bad!" + entry[10:], b"\x01",
                       self.record(b"SQUASHFS.IMG;1", 539, len(self.data)), entry[:25] + b"\x80" + entry[26:]):
            with self.subTest(record=record), self.image.open("r+b") as iso:
                iso.write(original)
                iso.seek(offset)
                iso.write(record)
                iso.flush()
                self.assertIsNone(usb.iso_region(iso.fileno(), len(original), usb.FILES[0]))


class Resume(unittest.TestCase):
    """Run separate preparations against the same account cache."""
    data = b"0123456789"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.cache = self.home / "cache"
        self.cache.mkdir()
        self.previous = self.cache / "Setup.iso"
        self.previous.write_bytes(b"old")
        digest = hashlib.sha256(self.data).hexdigest()
        self.partial = self.cache / f"Setup-{digest}.part"
        self.release = ("v0.9.9-5-beta.6", "Monet-0.9.9-5-Setup.iso", len(self.data), digest)
        self.requests = []
        self.responses = []
        self.messages = []

        def transfer(command, *, stdin, stdout, stderr):
            start = int(command[command.index("--continue-at") + 1]) if "--continue-at" in command else 0
            self.assertEqual(stdout.tell(), start)
            self.assertEqual(command[command.index("--write-out") + 1], "%{stderr}%{response_code}")
            self.assertEqual(stderr, usb.subprocess.PIPE)
            self.requests.append(start)
            status, data, *http = self.responses.pop(0)
            os.write(stdout.fileno(), data)
            child = MagicMock()
            child.stderr = io.BytesIO(http[0] if http else b"206" if start else b"200")
            child.__enter__.return_value = child
            child.poll.return_value = child.returncode = status
            return child

        def unpack(command, **kwargs):
            kwargs["stdout"].write(b'set live_source="LABEL=MONETLIVE"\nroot=live:${live_source}')

        for item in (patch.object(usb, "release_info", return_value=self.release),
                     patch.object(usb.subprocess, "Popen", transfer), patch.object(usb.subprocess, "run", unpack),
                     patch.object(usb.time, "sleep")):
            item.start()
            self.addCleanup(item.stop)

    def prepare(self):
        return usb.prepare({}, self.home, self.messages.append, self.cache)

    def save(self, data):
        self.partial.write_bytes(data)
        self.partial.chmod(0o600)

    def test_busy_replies_never_throw_away_a_good_prefix(self):
        self.save(self.data[:7])
        self.responses = [(22, b"", b"503"), (22, b"", b"429"), (56, self.data[7:8]),
                          (22, b"", b"502"), (0, self.data[8:])]
        with self.prepare() as payload:
            self.assertEqual(set(payload[1]), set(usb.FILES))
        self.assertEqual(self.requests, [7, 7, 7, 8, 8])
        self.assertEqual([c.args[0] for c in usb.time.sleep.call_args_list], [1, 2, 4, 8])
        self.assertIn("Download paused at 70%. Retrying automatically…", self.messages)
        self.assertEqual(self.previous.read_bytes(), self.data)

    def test_refused_range_restarts_once_and_new_transfer_can_resume(self):
        for code in (0, 22):
            with self.subTest(code=code):
                self.requests.clear()
                self.previous.write_bytes(b"old")
                self.save(self.data[:7])
                self.responses = [(code, b"", b"416"), (18, self.data[:3]), (0, self.data[3:])]
                with self.prepare() as payload:
                    self.assertEqual(set(payload[1]), set(usb.FILES))
                self.assertEqual(self.requests, [7, 0, 3])
                self.assertEqual(self.previous.read_bytes(), self.data)

    def test_permanent_failures_stop_without_losing_saved_bytes(self):
        for code, http in ((22, b"404"), (22, b"403"), (23, b"206"), (60, b"000")):
            with self.subTest(code=code, http=http):
                self.requests.clear()
                self.save(self.data[:7])
                self.responses = [(code, b"", http)]
                with self.assertRaises(Problem), self.prepare():
                    self.fail("Incomplete image reached the writer")
                self.assertEqual(self.requests, [7])
                self.assertEqual(self.partial.read_bytes(), self.data[:7])
                self.assertEqual(self.previous.read_bytes(), b"old")
                usb.time.sleep.assert_not_called()

    def test_disconnect_after_the_final_byte_verifies_without_another_attempt(self):
        for offset, code in ((0, 56), (7, 18), (7, 28), (7, 92)):
            with self.subTest(offset=offset, code=code):
                self.previous.write_bytes(b"old")
                self.requests.clear()
                if offset:
                    self.save(self.data[:offset])
                self.responses = [(code, self.data[offset:])]
                with self.prepare() as payload:
                    self.assertEqual(set(payload[1]), set(usb.FILES))
                self.assertEqual(self.requests, [offset])
                usb.time.sleep.assert_not_called()
                self.assertEqual(self.previous.read_bytes(), self.data)
                self.assertFalse(self.partial.exists())

    def test_late_disconnect_still_rejects_bad_bytes_and_limits_restarts(self):
        self.save(b"bad")
        self.responses = [(56, self.data[3:]), (28, b"x" * len(self.data))]
        with self.assertRaisesRegex(Problem, "failed verification"), self.prepare():
            self.fail("A failed transfer bypassed verification")
        self.assertEqual(self.requests, [3, 0])
        self.assertEqual(self.previous.read_bytes(), b"old")
        self.assertFalse(self.partial.exists())

    def test_size_alone_does_not_override_http_local_or_certificate_failures(self):
        for code, http in ((56, b"503"), (28, b"000"), (23, b"206"), (60, b"206")):
            with self.subTest(code=code, http=http):
                self.requests.clear()
                self.save(self.data[:7])
                self.responses = [(code, self.data[7:], http)]
                with patch.object(usb, "extract", wraps=usb.extract) as extract, self.assertRaises(Problem), self.prepare():
                    self.fail("A permanent error reached the writer")
                self.assertEqual(self.requests, [7])
                self.assertTrue(all(call.kwargs.get("local") for call in extract.call_args_list))
                self.assertEqual(self.previous.read_bytes(), b"old")
                usb.time.sleep.assert_not_called()

    def test_disconnect_saves_only_missing_range_for_next_review(self):
        self.responses = [(18, self.data[:7]), (56, b""), (28, b""), (7, b""), (22, b"", b"503")]
        with self.assertRaisesRegex(Problem, "70%"), self.prepare():
            self.fail("Incomplete image reached the writer")
        self.assertEqual(self.previous.read_bytes(), b"old")
        self.assertEqual(self.partial.read_bytes(), self.data[:7])
        self.assertEqual(self.partial.stat().st_mode & 0o777, 0o600)
        # Only enough free space for the suffix and the extracted files.
        free = 32 * usb.BLOCK + 13
        self.responses = [(0, self.data[7:])]
        with patch.object(usb.shutil, "disk_usage", return_value=SimpleNamespace(free=free)), self.prepare() as payload:
            self.assertEqual(set(payload[1]), set(usb.FILES))
        self.assertEqual(self.requests, [0, 7, 7, 7, 7, 7])
        self.assertEqual(self.previous.read_bytes(), self.data)
        self.assertFalse(self.partial.exists())

    def test_wrong_saved_prefix_gets_one_fresh_copy_and_a_second_mismatch_stops(self):
        self.save(b"bad")
        self.responses = [(0, self.data[3:]), (0, b"x" * 10)]
        with self.assertRaisesRegex(Problem, "failed verification"), self.prepare():
            self.fail("Wrong ISO accepted")
        self.assertEqual(self.requests, [3, 0])
        self.assertEqual(self.previous.read_bytes(), b"old")
        self.assertFalse(self.partial.exists())

    def test_finished_download_left_by_crash_is_rechecked_without_another_request(self):
        self.save(self.data)
        with self.prepare() as payload:
            self.assertEqual(set(payload[1]), set(usb.FILES))
        self.assertEqual(self.requests, [])
        self.assertEqual(self.previous.read_bytes(), self.data)
        self.assertFalse(self.partial.exists())

    def test_occupied_cache_name_keeps_the_verified_part_for_offline_reuse(self):
        self.previous.unlink()
        self.previous.mkdir()
        private = self.previous / "personal.txt"
        private.write_bytes(b"keep")
        self.responses = [(0, self.data)]
        for _ in range(2):
            with self.prepare() as payload:
                self.assertEqual(set(payload[1]), set(usb.FILES))
            self.assertEqual(self.requests, [0])
            self.assertEqual(private.read_bytes(), b"keep")
            self.assertEqual(self.partial.read_bytes(), self.data)

    def test_failed_cache_rename_reuses_the_verified_part(self):
        self.responses = [(0, self.data)]
        with patch.object(usb, "publish_copy", side_effect=OSError), self.prepare() as payload:
            self.assertEqual(set(payload[1]), set(usb.FILES))
        self.assertEqual(self.previous.read_bytes(), b"old")
        self.assertEqual(self.partial.read_bytes(), self.data)
        with self.prepare():
            self.assertEqual(self.requests, [0])
        self.assertEqual(self.previous.read_bytes(), self.data)
        self.assertFalse(self.partial.exists())

    def test_cache_name_changed_during_download_is_left_alone(self):
        for previous in (True, False):
            with self.subTest(previous=previous):
                if not previous:
                    self.previous.unlink()
                self.requests.clear()
                self.responses = [(0, self.data)]
                checksums = usb.image_checksums

                def replace(iso, regions):
                    self.previous.write_bytes(b"personal")
                    return checksums(iso, regions)

                with patch.object(usb, "image_checksums", replace), self.prepare() as payload:
                    self.assertEqual(set(payload[1]), set(usb.FILES))
                self.assertEqual(self.previous.read_bytes(), b"personal")
                self.assertEqual(self.requests, [0])
                with self.prepare() as payload:
                    self.assertEqual(set(payload[1]), set(usb.FILES))
                self.assertEqual(self.previous.read_bytes(), b"personal")
                self.assertEqual(self.requests, [0])
                self.assertFalse(self.partial.exists())
                fallback = self.cache / "Setup-verified.iso"
                self.assertEqual(fallback.read_bytes(), self.data)
                fallback.unlink()

    def test_conflict_cache_is_verified_and_replaced_in_place_across_releases(self):
        self.previous.write_bytes(b"personal")
        fallback = self.cache / "Setup-verified.iso"
        fallback.write_bytes(b"x" * len(self.data))
        fallback.chmod(0o600)
        newer = b"new release"
        self.responses = [(0, self.data), (0, newer)]
        for data in (self.data, newer):
            release = (*self.release[:2], len(data), hashlib.sha256(data).hexdigest())
            with patch.object(usb, "release_info", return_value=release), self.prepare():
                self.assertEqual(self.previous.read_bytes(), b"personal")
                self.assertEqual(fallback.read_bytes(), data)
                self.assertEqual(set(self.cache.iterdir()), {self.previous, fallback})
        self.assertEqual(self.requests, [0, 0])

    def test_conflict_never_claims_an_alternate_name_that_appears_during_copy(self):
        fallback = self.cache / "Setup-verified.iso"
        private = self.home / "note"
        private.write_bytes(b"keep")
        self.responses = [(0, self.data)]
        checksums = usb.image_checksums

        def intervene(iso, regions):
            self.previous.write_bytes(b"personal")
            fallback.symlink_to(private)
            return checksums(iso, regions)

        with patch.object(usb, "image_checksums", intervene), self.prepare():
            self.assertTrue(fallback.is_symlink())
        with self.prepare():
            self.assertEqual(self.requests, [0])
            self.assertTrue(fallback.is_symlink())
            self.assertEqual(private.read_bytes(), b"keep")
            self.assertEqual(self.previous.read_bytes(), b"personal")
            self.assertEqual(self.partial.read_bytes(), self.data)

    def test_space_error_keeps_completed_image_and_reports_only_the_shortfall(self):
        self.responses = [(0, self.data)]
        space = SimpleNamespace(f_frsize=4096, f_bavail=32 * 256 - 256)
        with patch.object(usb.os, "fstatvfs", return_value=space), \
                self.assertRaisesRegex(Problem, "at least 2 MB"), self.prepare():
            self.fail("Staging exceeded its available space")
        self.assertEqual(self.previous.read_bytes(), b"old")
        self.assertEqual(self.partial.read_bytes(), self.data)
        with self.prepare():
            self.assertEqual(self.requests, [0])
        self.assertEqual(self.previous.read_bytes(), self.data)

    def test_verified_local_iso_can_reclaim_a_redundant_prefix_before_staging(self):
        image = self.home / self.release[1]
        image.write_bytes(self.data)
        self.save(self.data[:7])
        available = []

        def space(fd):
            free = 32 * usb.BLOCK + (3 if self.partial.exists() else 10)
            available.append(free)
            return SimpleNamespace(f_frsize=1, f_bavail=free)

        with patch.object(usb.os, "fstatvfs", side_effect=space), self.prepare() as payload:
            self.assertEqual(set(payload[1]), set(usb.FILES))
        self.assertEqual(available[-1] - available[0], 7)
        self.assertFalse(self.partial.exists())
        self.assertEqual(self.previous.read_bytes(), b"old")
        self.assertEqual(image.read_bytes(), self.data)
        self.assertEqual(self.requests, [])

    def test_low_space_never_reclaims_a_needed_completed_active_or_linked_download(self):
        image = self.home / self.release[1]
        image.write_bytes(b"x" * len(self.data))
        self.save(self.data[:7])
        with patch.object(usb, "download", side_effect=Problem("offline")), \
                self.assertRaisesRegex(Problem, "offline"), self.prepare():
            self.fail("An unverified ISO reached staging")
        self.assertEqual(self.partial.read_bytes(), self.data[:7])
        image.write_bytes(self.data)
        space = SimpleNamespace(f_frsize=1, f_bavail=32 * usb.BLOCK + 3)
        with patch.object(usb.os, "fstatvfs", return_value=space):
            with self.partial.open("rb") as worker:
                usb.fcntl.flock(worker, usb.fcntl.LOCK_EX)
                with self.assertRaises(usb.StagingSpace), self.prepare():
                    self.fail("An active download was reclaimed")
            self.assertEqual(self.partial.read_bytes(), self.data[:7])
            linked = self.home / "other"
            linked.hardlink_to(self.partial)
            with self.assertRaises(usb.StagingSpace), self.prepare():
                self.fail("A linked download was reclaimed")
            self.assertTrue(linked.samefile(self.partial))
            linked.unlink()
            for content in (self.data, self.data[:2]):
                self.save(content)
                with self.assertRaises(usb.StagingSpace), self.prepare():
                    self.fail("A full image or insufficient prefix was discarded")
                self.assertEqual(self.partial.read_bytes(), content)
        self.assertEqual(self.requests, [])

    def test_deleted_prefix_is_not_assumed_to_have_freed_its_logical_size(self):
        (self.home / self.release[1]).write_bytes(self.data)
        self.save(self.data[:7])
        # A snapshot or open file can retain all the blocks.
        space = SimpleNamespace(f_frsize=1, f_bavail=32 * usb.BLOCK + 3)
        with patch.object(usb.os, "fstatvfs", return_value=space), \
                self.assertRaises(usb.StagingSpace), self.prepare():
            self.fail("Extraction proceeded without actually regaining enough space")
        self.assertFalse(self.partial.exists())
        self.assertEqual(self.requests, [])

    def test_prefix_changed_after_lock_is_not_removed_to_make_space(self):
        (self.home / self.release[1]).write_bytes(self.data)
        self.save(self.data[:7])
        space = SimpleNamespace(f_frsize=1, f_bavail=32 * usb.BLOCK + 3)
        inspect = Path.lstat

        def intervene(path):
            if path == self.partial:
                path.write_bytes(b"new contents")
            return inspect(path)

        with patch.object(usb.os, "fstatvfs", return_value=space), patch.object(Path, "lstat", intervene), \
                self.assertRaises(usb.StagingSpace), self.prepare():
            self.fail("A changed file was removed")
        self.assertEqual(self.partial.read_bytes(), b"new contents")

    def test_unreadable_candidate_does_not_hide_another_local_image(self):
        self.previous.write_bytes(self.data)
        (self.home / self.release[1]).write_bytes(self.data)
        checksums = usb.image_checksums
        def read(iso, regions):
            if os.path.samestat(self.previous.stat(), os.fstat(iso.fileno())):
                raise OSError("read error")
            return checksums(iso, regions)
        with patch.object(usb, "image_checksums", read), self.prepare() as payload:
            self.assertEqual(set(payload[1]), set(usb.FILES))
            self.assertEqual(self.requests, [])

    def test_extraction_error_keeps_the_download_and_rechecks_it_before_reuse(self):
        self.responses = [(0, self.data)]
        with patch.object(usb.subprocess, "run", side_effect=OSError("disk full")), self.assertRaises(Problem), self.prepare():
            self.fail("Incomplete staging reached the writer")
        self.assertEqual(self.previous.read_bytes(), b"old")
        self.assertEqual(self.partial.read_bytes(), self.data)
        with self.prepare() as payload:
            self.assertEqual(set(payload[1]), set(usb.FILES))
        self.assertEqual(self.requests, [0])
        self.assertEqual(self.previous.read_bytes(), self.data)

    def test_corrupt_completed_part_is_replaced_before_extraction(self):
        self.save(b"x" * len(self.data))
        self.responses = [(0, self.data)]
        with self.prepare():
            self.assertEqual(self.requests, [0])
        self.assertEqual(self.previous.read_bytes(), self.data)

    def test_different_digest_starts_at_zero_and_cleans_only_monet_parts(self):
        old = self.cache / ("Setup-" + "0" * 64 + ".part")
        old.write_bytes(b"old version")
        old.chmod(0o600)
        personal = self.cache / "other.part"
        personal.write_bytes(b"keep")
        self.responses = [(0, self.data)]
        with self.prepare():
            self.assertEqual(self.requests, [0])
        self.assertFalse(old.exists())
        self.assertEqual(personal.read_bytes(), b"keep")

    def test_never_append_to_link_or_another_workers_file(self):
        other = self.home / "personal"
        other.write_bytes(b"keep")
        other.chmod(0o600)
        for link in (self.partial.symlink_to, self.partial.hardlink_to):
            link(other)
            with self.assertRaises(Problem), self.prepare():
                self.fail("Followed a linked download")
            self.partial.unlink()
        self.save(self.data[:4])
        with self.partial.open("rb") as active:
            usb.fcntl.flock(active, usb.fcntl.LOCK_EX)
            with self.assertRaises(Problem), self.prepare():
                self.fail("Resumed an active download")
            usb.discard_parts(self.cache)
        self.assertEqual(other.read_bytes(), b"keep")
        self.assertEqual(self.partial.read_bytes(), self.data[:4])
        self.assertEqual(self.requests, [])


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux filesystem operations")
class Stick(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.folder, self.stick = self.work / "source", self.work / "drive"
        self.sources = {name: self.folder / name for name in usb.FILES}
        self.stick.mkdir()
        self.root = os.open(self.stick, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.root)
        self.report = Mock()
        self.hashes = {}
        for name in usb.FILES:
            source = self.folder / name
            source.parent.mkdir(parents=True, exist_ok=True)
            data = name.encode() * 5000
            source.write_bytes(data)
            self.hashes[name] = hashlib.sha256(data).hexdigest()

    def write(self, repair=True):
        return usb.write_files(self.root, self.sources, self.hashes, repair, self.report)

    def interrupted(self, *, legacy=False):
        name = usb.FILES[0]
        data = bytes(range(256)) * 16384
        (self.folder / name).write_bytes(data)
        self.hashes[name] = hashlib.sha256(data).hexdigest()
        folder = (self.stick / name).parent
        folder.mkdir(exist_ok=True)
        prefix = "" if legacy else self.hashes[name] + "-"
        path = folder / (".monet-" + prefix + "0123456789ab4def8123456789abcdef")
        path.write_bytes(data[:3 * usb.BLOCK])
        return path

    def test_interrupted_setup_resumes_with_room_only_for_the_remaining_bytes(self):
        partial = self.interrupted()
        inode = partial.stat().st_ino
        personal = self.stick / "personal.txt"
        personal.write_text("keep")
        space = SimpleNamespace(f_bavail=10, f_frsize=usb.BLOCK)
        with patch.object(usb.os, "fstatvfs", return_value=space):
            self.assertEqual(self.write(), 7)
        self.assertIn("Resuming Setup files", str(self.report.call_args_list))
        self.assertEqual((self.stick / usb.FILES[0]).stat().st_ino, inode)
        self.assertFalse(partial.exists())
        self.assertEqual(personal.read_text(), "keep")
        usb.verify(self.root, self.hashes, self.report)
        self.assertEqual(self.write(), 0)

    def test_previous_writer_and_complete_unpublished_copy_are_recoverable(self):
        partial = self.interrupted(legacy=True)
        partial.write_bytes((self.folder / usb.FILES[0]).read_bytes())
        previous = partial.stat()
        self.assertEqual(self.write(), 7)
        self.assertTrue(os.path.samestat(previous, (self.stick / usb.FILES[0]).stat()))
        usb.verify(self.root, self.hashes, self.report)

    def test_wrong_content_or_image_and_unrelated_names_are_never_claimed(self):
        partial = self.interrupted()
        unrelated = partial.with_name(".monet-personal")
        unrelated.write_bytes(partial.read_bytes())
        other = partial.with_name(partial.name.replace(self.hashes[usb.FILES[0]], "a" * 64))
        other.write_bytes(partial.read_bytes())
        with partial.open("r+b") as output:
            output.seek(-1, os.SEEK_END)
            output.write(b"!")
        expected = {p: p.read_bytes() for p in (unrelated, other, partial)}
        self.assertEqual(self.write(), 7)
        self.assertEqual(expected, {p: p.read_bytes() for p in expected})
        usb.verify(self.root, self.hashes, self.report)

    def test_linked_ambiguous_and_busy_partial_copies_are_left_alone(self):
        partial = self.interrupted()
        data = partial.read_bytes()
        external = self.work / "private"
        partial.rename(external)
        space = SimpleNamespace(f_bavail=10, f_frsize=usb.BLOCK)
        with patch.object(usb.os, "fstatvfs", return_value=space):
            for link in (os.symlink, os.link):
                link(external, partial)
                with self.assertRaisesRegex(Problem, "more free space"):
                    self.write()
                self.assertEqual(external.read_bytes(), data)
                partial.unlink()
            external.rename(partial)
            duplicate = partial.with_name(partial.name[:-1] + "0")
            duplicate.write_bytes(data)
            with self.assertRaisesRegex(Problem, "more free space"):
                self.write()
            self.assertEqual(duplicate.read_bytes(), data)
            duplicate.unlink()
            with partial.open("rb") as worker:
                usb.fcntl.flock(worker, usb.fcntl.LOCK_EX | usb.fcntl.LOCK_NB)
                with self.assertRaisesRegex(Problem, "Close open files"):
                    self.write()
        self.assertEqual(partial.read_bytes(), data)
        self.assertFalse((self.stick / usb.FILES[0]).exists())

    def test_replacement_after_prefix_check_is_never_appended_or_published(self):
        partial = self.interrupted()
        def swap(message):
            if message.startswith("Resuming"):
                partial.rename(self.work / "previous")
                partial.write_bytes(b"personal")
        self.report.side_effect = swap
        with self.assertRaisesRegex(Problem, "changed during copying"):
            self.write()
        self.assertEqual(partial.read_bytes(), b"personal")
        self.assertFalse((self.stick / usb.FILES[0]).exists())

    def test_new_target_after_scan_survives_publication(self):
        boot = self.stick / usb.FILES[-1]
        sync = os.fsync
        def intervene(fd):
            sync(fd)
            if list(boot.parent.glob(f".monet-{self.hashes[usb.FILES[-1]]}-*")):
                boot.write_bytes(b"personal")
        with patch.object(usb.os, "fsync", side_effect=intervene), self.assertRaisesRegex(Problem, "changed during copying"):
            self.write(False)
        self.assertEqual(boot.read_bytes(), b"personal")
        self.assertFalse(list(self.stick.rglob(".monet-*")))

    def test_repair_rechecks_destination_after_copy(self):
        self.write(False)
        boot = self.stick / usb.FILES[-1]
        for action in ("replace", "edit", "remove"):
            with self.subTest(action=action):
                boot.write_bytes(b"damaged")
                sync = os.fsync
                def intervene(fd):
                    sync(fd)
                    if not list(boot.parent.glob(".monet-*")):
                        return
                    if action == "remove":
                        boot.unlink()
                    elif action == "replace":
                        new = self.stick / "personal"
                        new.write_bytes(b"changed")
                        new.replace(boot)
                    else:
                        boot.write_bytes(b"changed")
                        os.utime(boot, (1, 1))
                with patch.object(usb.os, "fsync", side_effect=intervene), self.assertRaisesRegex(Problem, "changed during copying"):
                    self.write()
                if action == "remove":
                    self.assertFalse(boot.exists())
                else:
                    self.assertEqual(boot.read_bytes(), b"changed")
                self.assertFalse(list(self.stick.rglob(".monet-*")))

    def test_wrong_length_avoids_reading_a_large_damaged_file_twice(self):
        self.write(False)
        path = self.stick / usb.FILES[0]
        with path.open("ab") as output:
            output.truncate(128 * usb.BLOCK)
        with patch.object(usb, "digest", wraps=usb.digest) as read:
            self.assertEqual(self.write(), 1)
            read.assert_called()  # All other files and the new copy were checked.
            self.assertEqual(read.call_count, len(usb.FILES))
        usb.verify(self.root, self.hashes, self.report)

    def test_only_damaged_and_missing_files_change(self):
        personal = self.stick / "personal.txt"
        personal.write_text("keep")
        self.assertEqual(self.write(False), 7)
        good = (self.stick / "LiveOS/squashfs.img").stat()
        (self.stick / "images/pxeboot/vmlinuz").unlink()
        with (self.stick / "EFI/BOOT/grubx64.efi").open("r+b") as f:
            f.seek(0x4000)
            f.write(bytes(65536))
        with self.assertRaises(Problem):
            usb.verify(self.root, self.hashes, self.report)
        self.assertEqual(self.write(), 2)
        usb.verify(self.root, self.hashes, self.report)
        self.assertEqual(self.write(), 0)
        self.assertEqual(good.st_ino, (self.stick / "LiveOS/squashfs.img").stat().st_ino)
        self.assertEqual(personal.read_text(), "keep")

    def test_refuse_unrelated_bootloader_and_directory_link(self):
        other = self.stick / "EFI/BOOT/BOOTX64.EFI"
        other.parent.mkdir(parents=True)
        other.write_bytes(b"unrelated")
        with self.assertRaises(Problem):
            self.write()
        self.assertEqual(other.read_bytes(), b"unrelated")
        (self.stick / "images").symlink_to(self.work)
        with self.assertRaises(OSError):
            self.write()
        self.assertFalse((self.work / "pxeboot").exists())

    def test_failure_does_not_destroy_original_or_leave_staging_files(self):
        self.write(False)
        grub = self.stick / "EFI/BOOT/grubx64.efi"
        grub.write_bytes(b"old")
        with patch.object(usb.os, "fsync", side_effect=OSError()), self.assertRaises(OSError):
            self.write()
        self.assertEqual(grub.read_bytes(), b"old")
        self.assertFalse(list(self.stick.rglob(".monet-*")))
        with patch.object(usb.os, "fstatvfs", return_value=SimpleNamespace(f_bavail=0, f_frsize=4096)), self.assertRaises(Problem):
            self.write()
        self.assertEqual(grub.read_bytes(), b"old")

    def test_changed_source_cannot_replace_the_original_during_repair(self):
        self.write(False)
        name = "EFI/BOOT/grubx64.efi"
        (self.stick / name).write_bytes(b"old")
        (self.folder / name).write_bytes(b"changed")
        with self.assertRaisesRegex(Problem, "changed during copying"):
            self.write()
        self.assertEqual((self.stick / name).read_bytes(), b"old")
        self.assertFalse(list(self.stick.rglob(".monet-*")))

    def test_large_files_report_intermediate_percentages_without_claiming_success(self):
        name = usb.FILES[0]
        data = bytes(12 * usb.BLOCK)
        (self.folder / name).write_bytes(data)
        self.hashes[name] = hashlib.sha256(data).hexdigest()
        with patch.object(usb.time, "monotonic", return_value=10):
            self.write(False)
            self.write()
            usb.verify(self.root, self.hashes, self.report)
        messages = [call.args[0] for call in self.report.call_args_list if "%" in call.args[0]]
        self.assertEqual(len(messages), 3)
        for message in messages:
            self.assertTrue(message.endswith(" 8%"), message)

    def test_error_on_second_efi_pass_blocks_success(self):
        self.write(False)
        inspect = usb.inspect
        def faulty(root, name, block=usb.BLOCK, **kwargs):
            if name.endswith("grubx64.efi") and block == 65536:
                return None, 0
            return inspect(root, name, block)
        with patch.object(usb, "inspect", faulty), self.assertRaisesRegex(Problem, "failed verification"):
            usb.verify(self.root, self.hashes, self.report)

    def simulated_stick(self):
        path = f"/run/media/{pwd.getpwuid(os.getuid()).pw_name}/MONETLIVE"
        part = dict(path="/dev/demo1", object="volume", uuid="one", filesystemUuid="fat",
                    offset=1048576, size=1 << 32, busy=False, mounts=[])
        disk = dict(name="Test stick", usb=True, setupUsb=True, setupReady=True, system=False, locked=False,
                    partitions=[part], path="/dev/demo", size=1 << 33, object="disk", drive="unit", sequence="22")
        sim = SimpleNamespace(disk=disk, part=part, path=path, readonly=False, force_readonly=False, history=[],
                              device=SimpleNamespace(st_mode=0o060000, st_rdev=self.stick.stat().st_dev))
        sim.current = lambda: copy.deepcopy(disk)

        def mount(volume, ro):
            sim.history.append(("mount", ro))
            sim.readonly = ro or sim.force_readonly
            part["mounts"] = [path]
            return path

        def unmount(volume):
            sim.history.append(("unmount",))
            part["mounts"] = []

        def transfer(repair=True):
            return usb.transfer(copy.deepcopy(disk), sim.current, mount, unmount,
                                (self.sources, self.hashes, "demo"), repair, self.report)

        real_open, real_stat, real_fs = os.open, os.stat, os.fstatvfs
        sim.transfer = transfer
        sim.open = lambda: real_open(self.stick, os.O_RDONLY | os.O_DIRECTORY)
        self.enterContext(patch.object(os, "open", lambda p, *a, **k:
                                       sim.open() if p == path else real_open(p, *a, **k)))
        self.enterContext(patch.object(os, "stat", lambda p, *a, **k:
                                       sim.device if p == part["path"] else real_stat(p, *a, **k)))
        readonly_fs = SimpleNamespace(f_flag=os.ST_RDONLY, f_bavail=0, f_frsize=4096)
        self.enterContext(patch.object(os, "fstatvfs", lambda fd: readonly_fs if sim.readonly else real_fs(fd)))
        sim.sleep = self.enterContext(patch.object(usb.time, "sleep"))
        return sim

    def test_transfer_checks_mount_device_reopens_and_leaves_unmounted(self):
        sim = self.simulated_stick()
        sim.device.st_rdev = -1
        with self.assertRaises(Problem):
            sim.transfer(False)
        self.assertEqual(list(self.stick.iterdir()), [])
        self.assertEqual(sim.history, [("mount", False)])
        sim.part["mounts"] = []
        sim.history.clear()
        sim.device.st_rdev = self.stick.stat().st_dev
        self.assertIn("verified", sim.transfer(False))
        self.assertEqual(sim.history, [("mount", False), ("unmount",), ("mount", True), ("unmount",)])
        sim.sleep.assert_not_called()
        with patch.object(usb, "verify", side_effect=Problem("damaged")), self.assertRaises(Problem):
            sim.transfer()
        self.assertFalse(sim.part["mounts"])
        self.assertIn("verified", sim.transfer())
        self.assertFalse(sim.part["mounts"])

    def test_delayed_mount_folder_and_stale_unmount_do_not_replay_operations(self):
        sim = self.simulated_stick()
        current, open_folder = sim.current, sim.open
        stale = 14

        def inventory():
            nonlocal stale
            row = current()
            if len(sim.history) == 2 and stale:
                stale -= 1
                row["partitions"][0]["mounts"] = [sim.path]
            return row

        def opening():
            if sim.readonly and opening.late:
                opening.late = False
                raise FileNotFoundError(sim.path)
            return open_folder()

        opening.late = True
        sim.open, sim.current = opening, inventory
        with patch.object(usb, "write_files", wraps=usb.write_files) as write, \
                patch.object(usb, "verify", wraps=usb.verify) as verify:
            self.assertIn("verified", sim.transfer(False))
        write.assert_called_once()
        verify.assert_called_once()
        self.assertEqual(sim.history, [("mount", False), ("unmount",), ("mount", True), ("unmount",)])
        self.assertFalse(sim.part["mounts"])
        self.assertFalse(opening.late)

    def test_repair_after_interrupted_readback_reopens_readonly_stick_once(self):
        sim = self.simulated_stick()
        self.assertIn("verified", sim.transfer(False))
        (self.stick / usb.FILES[-1]).unlink()
        sim.part["mounts"] = [sim.path]
        sim.history.clear()
        self.assertTrue(sim.readonly)
        self.assertIn("verified", sim.transfer())
        self.assertEqual(sim.history, [("unmount",), ("mount", False), ("unmount",),
                                       ("mount", True), ("unmount",)])
        self.assertFalse(sim.part["mounts"])

    def test_missing_mount_folder_times_out_and_never_uses_another_device(self):
        sim = self.simulated_stick()
        sim.open = Mock(side_effect=FileNotFoundError(sim.path))
        with self.assertRaises(Problem):
            sim.transfer()
        self.assertLessEqual(sim.sleep.call_count, 30)
        self.assertEqual(sim.history, [("mount", False)])
        self.assertFalse(list(self.stick.iterdir()))

    def test_persistent_readonly_filesystem_stops_before_writing(self):
        sim = self.simulated_stick()
        sim.force_readonly = True
        with patch.object(usb, "write_files") as write, self.assertRaises(Problem):
            sim.transfer()
        write.assert_not_called()
        self.assertEqual(sim.history, [("mount", False), ("unmount",)])

    def test_missing_filesystem_interface_cannot_confirm_unmount(self):
        sim = self.simulated_stick()
        current = sim.current

        def inventory():
            return dict(current(), setupReady=len(sim.history) < 2)

        sim.current = inventory
        with patch.object(usb, "verify") as verify, self.assertRaises(Problem):
            sim.transfer()
        verify.assert_not_called()
        self.assertEqual(sim.history, [("mount", False), ("unmount",)])

    def test_swap_during_readback_never_unmounts_the_replacement(self):
        sim = self.simulated_stick()
        with patch.object(usb, "verify", side_effect=lambda *args: sim.disk.update(sequence="23")), \
                self.assertRaises(Problem):
            sim.transfer()
        self.assertEqual(sim.history, [("mount", False), ("unmount",), ("mount", True)])

    def test_changed_mount_is_never_waited_out(self):
        sim = self.simulated_stick()
        current = sim.current
        for change in ("sequence", "filesystemUuid", "mounts"):
            with self.subTest(change=change):
                def inventory():
                    row = current()
                    if sim.history and not sim.sleep.called:
                        if change == "sequence":
                            row["sequence"] = "23"
                        else:
                            row["partitions"][0][change] = [sim.path + "2"] if change == "mounts" else "new"
                    return row

                sim.current = inventory
                sim.part["mounts"] = []
                sim.history.clear()
                sim.sleep.reset_mock()
                with self.assertRaises(Problem):
                    sim.transfer()
                self.assertEqual(sim.history, [("mount", False)])
                sim.sleep.assert_not_called()
                self.assertFalse(list(self.stick.iterdir()))

    def test_interruption_does_not_replay_erasure(self):
        jobs = Jobs("setup-usb", self.work)
        jobs.update(state="running")
        with patch.object(usb.subprocess, "Popen") as launch:
            self.assertEqual(jobs.status()["state"], "interrupted")
            launch.assert_not_called()
        self.assertFalse((jobs.root / "request.json").exists())

    def test_writer_lock_takes_precedence_over_missing_corrupt_or_stale_progress(self):
        jobs = Jobs("setup-usb", self.work)
        with jobs.lock():
            self.assertEqual(jobs.status()["state"], "running")
            for content in ('{', '[]', '[' * 5000, '{"state":"done","message":"Safe to remove"}',
                            '{"state":"failed"}', '{"state":"starting","message":42}'):
                jobs.status_file.write_text(content)
                self.assertEqual(jobs.status(), {"ok": True, "state": "running"})
            jobs.update(state="running", message="Checking files")
            self.assertEqual(jobs.status()["message"], "Checking files")
            jobs.update(state="done", message="Verified")
            self.assertEqual(jobs.status()["state"], "running")
        self.assertEqual(jobs.status()["state"], "done")

    def test_status_never_follows_a_link_or_cleans_paths_from_a_usb_job(self):
        jobs = Jobs("setup-usb", self.work)
        other = self.work / ".monet-scan-personal"
        other.write_text('{"state":"done"}')
        jobs.status_file.symlink_to(other)
        self.assertEqual(jobs.status()["state"], "interrupted")
        jobs.update(state="running", staging=str(other))
        self.assertEqual(jobs.status()["state"], "interrupted")
        self.assertTrue(other.is_file())
        (jobs.root / "worker.lock").unlink()
        (jobs.root / "worker.lock").symlink_to(other)
        with self.assertRaises(OSError):
            jobs.status()
        self.assertEqual(other.read_text(), '{"state":"done"}')
