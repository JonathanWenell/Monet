"""Offline Windows USB probe checks. No guest or block device required."""
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if sys.platform != "linux" or importlib.util.find_spec("PIL") is None:
    raise unittest.SkipTest("The Windows USB probe requires Linux and Pillow")

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("usb_probe", ROOT / "tools/test-windows-usb.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class WindowsUsbProbe(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def test_pins_regular_image_read_only_and_exposes_only_the_stick(self):
        path = self.work / "disk,unsafe=on"
        path.write_bytes(b"fixture")
        with probe.regular(path) as image:
            path.unlink()
            path.write_bytes(b"replacement")
            self.assertEqual(image.read(), b"fixture")
            self.assertFalse(image.writable())
            args = probe.command(image.fileno())
            self.assertEqual(args[args.index("-nic") + 1], "none")
            drives = [args[i + 1] for i, opt in enumerate(args) if opt == "-drive"]
            self.assertEqual([d for d in drives if not d.startswith("if=pflash,")], [
                f"if=none,id=stick,format=raw,readonly=on,file=/proc/self/fd/{image.fileno()},cache=none,aio=native"
            ])
        (self.work / "alias").symlink_to(path)
        os.mkfifo(self.work / "fifo")
        for bad in [self.work, self.work / "alias", self.work / "fifo"]:
            with self.subTest(path=bad), self.assertRaises(ValueError):
                probe.regular(bad)

    def test_bounded_monitor_skips_events_and_handles_unresponsive_guest(self):
        reader, writer = os.pipe()
        with os.fdopen(reader, "rb") as source, os.fdopen(writer, "wb", buffering=0) as sink:
            sink.write(b'{"QMP":{}}\n{"event":"RESET"}\n{"return":{}}\n')
            monitor = probe.Monitor(SimpleNamespace(stdout=source, stdin=io.BytesIO()))
            with patch.object(probe.select, "select", return_value=([], [], [])) as wait:
                with self.assertRaises(TimeoutError):
                    monitor.request("query-blockstats")
                self.assertLessEqual(wait.call_args.args[-1], 5)

    def run_capture(self, reads, failures=0):
        now = 0
        delays = []

        def sleep(delay):
            nonlocal now
            delays.append(delay)
            now += delay

        def request(action, **args):
            if action == "screendump":
                (self.work / args["filename"]).write_bytes(b"P6\n1 1\n255\nabc")
                return {}
            self.assertEqual(action, "query-blockstats")
            return [{"device": "stick", "stats": {"rd_operations": 1, "rd_bytes": reads(now),
                    "rd_total_time_ns": 10**6, "failed_rd_operations": failures}}]

        with patch.object(probe, "time", SimpleNamespace(monotonic=lambda: now, sleep=sleep)):
            probe.observe(request, self.work, self.work, 30)
        return delays

    def test_warns_on_slow_start_and_keeps_capturing_after_recovery(self):
        with patch("sys.stdout", new_callable=io.StringIO) as log:
            delays = self.run_capture(lambda t: 1 if t < 21 else 2 * probe.EARLY_BYTES)
        self.assertIn("Slow early USB reads", log.getvalue())
        self.assertEqual(delays, [0.25] * 84 + [1] * 9)
        for name in ["8s", "20s", "final"]:
            self.assertTrue((self.work / f"{name}.png").is_file())

    def test_zero_reported_failures_does_not_hide_stalled_reads(self):
        with patch("sys.stdout", io.StringIO()), self.assertRaisesRegex(RuntimeError, "4065792 bytes"):
            self.run_capture(lambda t: 4065792)
        self.assertTrue((self.work / "final.png").is_file())

    def test_failed_reads_keep_evidence_and_stop(self):
        with self.assertRaisesRegex(RuntimeError, "2 failed reads"):
            self.run_capture(lambda t: 2 * probe.EARLY_BYTES, failures=2)
        self.assertEqual(len((self.work / "usb-boot.tsv").read_text().splitlines()), 2)
        self.assertTrue((self.work / "final.png").is_file())
