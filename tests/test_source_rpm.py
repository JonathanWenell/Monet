"""Exact distribution sources remain available after repository metadata rotates."""
import importlib.util
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("source_rpm", ROOT / "image/download-source-rpm.py")
source = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(source)
NAME = "plasma-systemmonitor-6.8.2-1.fc45.src.rpm"
KEY = "655a4b02f577861e"
SIGNATURE = "RSA/SHA256, date, Key ID " + KEY


class SourceRpm(unittest.TestCase):
    def test_build_headers_come_from_the_same_signed_fedora_build(self):
        src = "kf6-kparts-6.32.0-1.fc45.src.rpm"
        rpm = "kf6-kparts-devel-6.32.0-1.fc45.x86_64.rpm"
        signed = "https://kojipkgs.fedoraproject.org/packages/kf6-kparts/6.32.0/1.fc45/data/signed/f577861e"
        with tempfile.TemporaryDirectory() as output, \
                patch.object(source, "query", side_effect=[f"{src}\nFedora Project\n{SIGNATURE}",
                             "x86_64", f"{rpm}\n{src}\n{SIGNATURE}"]), \
                patch.object(source.urllib.request, "urlopen", return_value=io.BytesIO(b"rpm")) as fetch, \
                patch.object(source.subprocess, "run") as verify:
            path = source.download("kf6-kparts", output, devel=True)
            self.assertEqual(path, Path(output) / rpm)
            self.assertEqual(path.read_bytes(), b"rpm")
            fetch.assert_called_once_with(f"{signed}/x86_64/{rpm}", timeout=60)
            self.assertIn("_pkgverify_level all", verify.call_args.args[0])

    def test_retired_signed_copy_requires_the_cached_signature_and_full_verification(self):
        base = "https://kojipkgs.fedoraproject.org/packages/plasma-systemmonitor/6.8.2/1.fc45"
        url = f"{base}/data/signed/{KEY[-8:]}/src/{NAME}"
        header_url = f"{base}/data/sigcache/{KEY[-8:]}/src/{NAME}.sig"

        def assemble(header, original, path):
            self.assertEqual(header, b"header")
            self.assertEqual(Path(original).read_bytes(), b"package")
            Path(path).write_bytes(b"assembled")

        for valid in (True, False):
            replies = [HTTPError(url, 404, "Gone", {}, None), io.BytesIO(b"header"), io.BytesIO(b"package")]
            with self.subTest(valid=valid), tempfile.TemporaryDirectory() as output, \
                    patch.object(source, "source_info", return_value=(NAME, KEY, url)), \
                    patch.object(source.urllib.request, "urlopen", side_effect=replies) as fetch, \
                    patch.dict("sys.modules", {"koji": Mock(splice_rpm_sighdr=assemble)}), \
                    patch.object(source, "verify") as verify:
                if valid:
                    path = source.download("plasma-systemmonitor", output)
                    self.assertEqual(path.read_bytes(), b"assembled")
                    self.assertEqual(list(Path(output).iterdir()), [path])
                else:
                    verify.side_effect = subprocess.CalledProcessError(1, ["rpmkeys"])
                    with self.assertRaises(subprocess.CalledProcessError):
                        source.download("plasma-systemmonitor", output)
                    self.assertEqual(list(Path(output).iterdir()), [])
                verify.assert_called_once()
                self.assertEqual(verify.call_args.args[1:], (NAME, KEY))
                self.assertEqual([call.args[0] for call in fetch.call_args_list],
                                 [url, header_url, f"{base}/src/{NAME}"])

    def test_no_fallback_on_access_errors_or_missing_signature(self):
        url = f"https://example.test/data/signed/{KEY[-8:]}/src/{NAME}"
        for code, count in [(403, 1), (500, 1), (404, 2)]:
            failures = [HTTPError(url, code, "Unavailable", {}, None) for _ in range(count)]
            with self.subTest(code=code), tempfile.TemporaryDirectory() as output, \
                    patch.object(source, "source_info", return_value=(NAME, KEY, url)), \
                    patch.dict("sys.modules", {"koji": Mock()}), \
                    patch.object(source.urllib.request, "urlopen", side_effect=failures) as fetch:
                with self.assertRaises(HTTPError):
                    source.download("plasma-systemmonitor", output)
                self.assertEqual(fetch.call_count, count)
                self.assertEqual(list(Path(output).iterdir()), [])

    def test_reject_wrong_headers_source_architecture_or_signer(self):
        rpm = "plasma-systemmonitor-devel-6.8.2-1.fc45.x86_64.rpm"
        for item, built, signer in [(rpm.replace("x86_64", "i686"), NAME, SIGNATURE),
                                    (rpm.replace("devel", "libs"), NAME, SIGNATURE),
                                    (rpm, NAME.replace("6.8.2", "6.8.1"), SIGNATURE),
                                    (rpm, NAME, "RSA/SHA256, date, Key ID 1234567812345678")]:
            with self.subTest(item=item, built=built, signer=signer), patch.object(source.subprocess, "run"), \
                    patch.object(source, "query", return_value=f"{item}\n{built}\n{signer}"), self.assertRaises(ValueError):
                source.verify(Path("headers"), NAME, KEY, devel=rpm)

    def test_archive_url_is_pinned_to_installed_source_and_signer(self):
        with patch.object(source, "query", return_value=f"{NAME}\nFedora Project\n{SIGNATURE}"):
            name, key, url = source.source_info("plasma-systemmonitor")
        self.assertEqual((name, key), (NAME, KEY))
        self.assertEqual(url, "https://kojipkgs.fedoraproject.org/packages/plasma-systemmonitor/6.8.2/1.fc45/data/signed/f577861e/src/" + NAME)

    def test_invalid_package_source_vendor_or_signature_is_rejected(self):
        with self.assertRaises(ValueError):
            source.source_info("--querytags")
        for value in (f"../../evil.src.rpm\nFedora Project\n{SIGNATURE}",
                      f"{NAME}\nOther Vendor\n{SIGNATURE}",
                      f"{NAME}\nFedora Project\n(none)"):
            with self.subTest(value=value), patch.object(source, "query", return_value=value), self.assertRaises(ValueError):
                source.source_info("plasma-systemmonitor")

    def test_verified_signature_still_requires_exact_source_and_signer(self):
        for identity in (f"other-1-1.fc45.src.rpm\n1\n{SIGNATURE}",
                         f"{NAME}\n0\n{SIGNATURE}",
                         f"{NAME}\n1\nRSA/SHA256, date, Key ID 1234567812345678"):
            with self.subTest(identity=identity), patch.object(source.subprocess, "run"), \
                    patch.object(source, "query", return_value=identity), self.assertRaises(ValueError):
                source.verify(Path("archive"), NAME, KEY)

    def test_signature_failure_stops_before_reading_package_metadata(self):
        with patch.object(source.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "rpmkeys")) as run, \
                patch.object(source, "query") as query, self.assertRaises(subprocess.CalledProcessError):
            source.verify(Path("archive"), NAME, KEY)
        query.assert_not_called()
        self.assertIn("_pkgverify_level all", run.call_args.args[0])

    def test_failed_verification_leaves_no_downloaded_source(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch.object(source, "source_info", return_value=(NAME, KEY, "https://example.test/source")), \
                patch.object(source.urllib.request, "urlopen", return_value=io.BytesIO(b"bad archive")), \
                patch.object(source, "verify", side_effect=ValueError("bad signature")):
            with self.assertRaises(ValueError):
                source.download("plasma-systemmonitor", temporary)
            self.assertEqual(list(Path(temporary).iterdir()), [])
