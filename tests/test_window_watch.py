"""Region alerts, cold/still frames and OCR cancellation in a private Qt session."""
from ctypes.util import find_library
import importlib.util
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux/share/monet/utilities"))


@unittest.skipUnless(importlib.util.find_spec("PySide6") and importlib.util.find_spec("gi"), "needs Qt and GStreamer")
class WindowWatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from capture import Preview
        # Leave the system picker and the user's windows alone.
        with patch("watch.WindowStream") as stream:
            self.preview = Preview(None)
            self.stream = stream.return_value
        self.preview.frames.stop()

    def tearDown(self):
        self.preview.close()
        self.app.processEvents()

    def frame(self, color):
        from PySide6.QtGui import QImage
        image = QImage(160, 90, QImage.Format_RGB32)
        image.fill(color)
        self.stream.image.return_value = image
        self.preview.draw()

    def test_native_stream_detaches_before_unmap_and_preview_keeps_that_snapshot(self):
        from PySide6.QtGui import QColor
        from watch import WindowStream
        # Exercise the actual buffer conversion without opening a capture
        # session. The producer overwrites its bytes as soon as unmap returns.
        native = WindowStream.__new__(WindowStream)
        native.pipeline = Mock()
        native.pipeline.get_bus.return_value.pop_filtered.return_value = None
        native.sink = Mock()
        sample = native.sink.emit.return_value
        fmt = sample.get_caps.return_value.get_structure.return_value
        fmt.get_value.side_effect = {"width": 2, "height": 1}.__getitem__
        buffer = sample.get_buffer.return_value
        data = bytearray([255, 0, 0, 255] * 2)
        info = Mock(data=data, size=len(data))
        buffer.map.return_value = True, info

        def release(mapping):
            mapping.data[:] = bytes(len(data))

        buffer.unmap.side_effect = release
        with patch("watch.GstVideo.buffer_get_video_meta", return_value=None):
            image = native.image()
        buffer.unmap.assert_called_once_with(info)
        self.assertEqual(image.pixelColor(0, 0), QColor("red"))
        self.stream.detached_frames = native.detached_frames
        self.stream.image.return_value = image
        self.preview.draw()
        self.assertEqual(self.preview.picture.cacheKey(), image.cacheKey())

    def test_preview_reuses_identical_pixels_and_tracks_a_refilled_buffer_and_crop(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor
        page = self.preview
        page.show()
        self.app.processEvents()
        self.frame(QColor('red'))
        first = page.image.pixmap().cacheKey()
        self.frame(QColor('red'))
        self.assertEqual(page.image.pixmap().cacheKey(), first)
        # A producer may reuse a QImage. Its identity does not tell us
        # whether a frame changed.
        buffer = self.stream.image.return_value
        buffer.fill(QColor('blue'))
        pixels = buffer.bits()
        page.draw()
        self.assertEqual(page.image.pixmap().toImage().pixelColor(0, 0), QColor('blue'))
        # A writer holding a mapped buffer can bypass Qt's copy-on-write.
        pixels[:4] = bytes([255] * 4)
        page.draw()
        self.assertEqual(page.picture.pixelColor(0, 0), QColor('white'))
        self.assertEqual(page.image.pixmap().toImage().pixelColor(0, 0), QColor('white'))
        page.image.crop = QRectF(0, 0, .5, 1)
        page.crop_changed()
        cropped = page.image.pixmap().cacheKey()
        buffer.setPixelColor(159, 0, QColor('green'))
        page.draw()
        self.assertEqual(page.image.pixmap().cacheKey(), cropped)
        page.clear_crop()
        self.assertEqual(page.picture.pixelColor(159, 0), QColor('green'))
        first_size = page.image.pixmap().size()
        page.resize(660, 480)
        self.app.processEvents()
        self.assertNotEqual(page.image.pixmap().size(), first_size)

    def test_minimized_view_tracks_alerts_and_notch_without_scaling_and_restores_last_frame(self):
        from PySide6.QtGui import QColor
        page = self.preview
        page.bridge = Mock()
        page.pin = Mock()
        page.show()
        self.app.processEvents()
        self.frame(QColor('red'))
        first = page.image.pixmap().cacheKey()
        page.showMinimized()
        self.app.processEvents()
        page.alert.setCurrentIndex(2)
        with patch("capture.time.monotonic") as clock, patch("PySide6.QtCore.QProcess.startDetached") as notice:
            clock.return_value = 10
            self.frame(QColor('red'))  # Establish a baseline after arming.
            self.frame(QColor('blue'))
            clock.return_value = 14.9
            self.frame(QColor('blue'))
            notice.assert_not_called()
            clock.return_value = 15
            self.frame(QColor('blue'))
            notice.assert_called_once()
        self.assertEqual(page.bridge.changed.call_count, 2)
        self.assertEqual(page.image.pixmap().cacheKey(), first)
        page.showNormal()
        self.app.processEvents()
        self.assertEqual(page.image.pixmap().toImage().pixelColor(0, 0), QColor('blue'))
        self.assertEqual(page.bridge.changed.call_count, 2)

    def test_stopped_or_replaced_stream_never_redisplays_the_old_frame(self):
        from PySide6.QtGui import QColor
        page = self.preview
        page.show()
        self.frame(QColor('red'))
        page.stop_watching()
        page.resize(630, 400)
        self.app.processEvents()
        self.assertTrue(page.image.pixmap().isNull())
        with patch("watch.WindowStream") as stream:
            page.choose_window()
            page.frames.stop()
            self.assertTrue(page.image.pixmap().isNull())
            self.stream = stream.return_value
            self.frame(QColor('red'))
            self.assertFalse(page.image.pixmap().isNull())
            page.choose_window()
            page.frames.stop()
            page.hide()
            page.show()
            self.app.processEvents()
            self.assertTrue(page.image.pixmap().isNull())

    def test_change_alert_fires_once_and_a_new_crop_rearms_the_baseline(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor
        self.preview.alert.setCurrentIndex(1)
        with patch("PySide6.QtCore.QProcess.startDetached") as notice:
            self.frame(QColor("red"))
            self.preview.image.crop = QRectF(0, 0, 0.5, 1)
            self.preview.crop_changed()
            self.frame(QColor("red"))
            notice.assert_not_called()
            self.frame(QColor("green"))
            self.frame(QColor("red"))
            self.assertEqual(notice.call_count, 1)
            self.assertEqual(self.preview.alert.currentIndex(), 0)

    def test_finished_requires_activity_then_five_seconds_including_without_frames(self):
        from PySide6.QtGui import QColor
        self.preview.alert.setCurrentIndex(2)
        with patch("capture.time.monotonic") as clock, patch("PySide6.QtCore.QProcess.startDetached") as notice:
            clock.return_value = 1
            self.frame(QColor("red"))
            clock.return_value = 20
            self.frame(QColor("red"))
            notice.assert_not_called()
            self.frame(QColor("blue"))
            self.stream.image.return_value = None
            clock.return_value = 24.9
            self.preview.draw()
            notice.assert_not_called()
            clock.return_value = 25.1
            self.preview.draw()
            self.preview.draw()
            self.assertEqual(notice.call_count, 1)

    @unittest.skipUnless(find_library("tesseract"), "needs local OCR")
    def test_local_ocr_reads_only_an_armed_region_and_matches_once(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QFont, QImage, QPainter
        from PySide6.QtTest import QTest
        image = QImage(520, 110, QImage.Format_RGB32)
        image.fill(QColor("white"))
        painter = QPainter(image)
        painter.setFont(QFont("DejaVu Sans", 30))
        painter.drawText(image.rect(), Qt.AlignCenter, "Download complete")
        painter.end()
        self.stream.image.return_value = image
        self.preview.draw()
        alert = self.preview.text_alert
        self.assertFalse(alert.timer.isActive())
        self.preview.words.setText("DOWNload    complete")
        self.preview.alert.setCurrentIndex(3)
        with patch("PySide6.QtCore.QProcess.startDetached") as notice:
            end = time.monotonic() + 8
            while not notice.called and time.monotonic() < end:
                self.app.processEvents()
                QTest.qWait(30)
            self.assertEqual(notice.call_count, 1)
            self.assertIn("The text appeared", notice.call_args.args[1][-1])
            self.preview.draw()
            self.assertFalse(alert.timer.isActive())
            self.assertFalse(alert.phrase)
            self.assertTrue(alert.image.isNull())

    def test_disarming_before_ocr_starts_discards_the_frame(self):
        from PySide6.QtGui import QColor
        self.preview.words.setText("Ready")
        self.preview.alert.setCurrentIndex(3)
        self.frame(QColor("blue"))
        self.assertTrue(self.preview.text_alert.timer.isActive())
        self.preview.alert.setCurrentIndex(0)
        self.assertFalse(self.preview.text_alert.timer.isActive())
        self.assertTrue(self.preview.text_alert.image.isNull())


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs Qt D-Bus")
class PinnedWatch(unittest.TestCase):
    def test_only_originating_shell_can_read_and_its_exit_stops_sharing(self):
        from PySide6.QtCore import QObject
        from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher
        from PySide6.QtGui import QImage
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        from notch_watch import INTERFACE, NotchWatch
        from tools.test import private_session

        app = QApplication.instance() or QApplication([])
        class Preview(QObject):
            def close(self):
                self.watch.stop()

        def wait(check):
            deadline = time.monotonic() + 4
            while not check() and time.monotonic() < deadline:
                app.processEvents()
                QTest.qWait(5)
            self.assertTrue(check())

        with private_session() as env:
            names = ["watch-producer", "watch-shell", "watch-other"]
            producer, shell, other = [QDBusConnection.connectToBus(env["DBUS_SESSION_BUS_ADDRESS"], n) for n in names]
            try:
                self.assertTrue(shell.registerService("org.kde.plasmashell"))
                preview = Preview()
                preview.picture = QImage(4, 4, QImage.Format_RGB32)
                preview.picture.fill(0xff26ae99)
                with patch("notch_watch.QDBusConnection.sessionBus", return_value=producer):
                    preview.watch = watch = NotchWatch(preview, "37")
                self.assertTrue(watch.start())

                def call(bus, method):
                    msg = QDBusMessage.createMethodCall(watch.service, watch.path, INTERFACE, method)
                    pending = QDBusPendingCallWatcher(bus.asyncCall(msg))
                    wait(pending.isFinished)
                    return pending.reply()

                for method in ("Frame", "Stop", "Edit"):
                    self.assertEqual(call(other, method).errorName(), "org.freedesktop.DBus.Error.AccessDenied")
                self.assertTrue(call(shell, "Frame").arguments()[0].startswith("data:image/jpeg;base64,"))
                self.assertTrue(shell.unregisterService("org.kde.plasmashell"))
                wait(lambda: not watch.active)
                self.assertFalse(producer.interface().isServiceRegistered(watch.service).value())
                self.assertFalse(watch.encoded)
            finally:
                for n in names:
                    QDBusConnection.disconnectFromBus(n)
