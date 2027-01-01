"""Resume and lid-open recovery with no real sleep, display or keyboard events."""
import importlib.util
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'linux/share/monet'))
from monet_runtime.panel_wake import PanelWake


class PanelRecovery(unittest.TestCase):
    def setUp(self):
        self.loop = Mock(PRIORITY_DEFAULT=0, IO_IN=1, IO_OUT=4, IO_ERR=8, IO_HUP=16)
        self.loop.timeout_add.return_value = 10
        self.loop.io_add_watch.return_value = 11
        self.allowed = Mock(return_value=True)
        self.api = Mock()
        self.api.visitor_type = lambda fn: fn
        self.api.monet_power_flush.return_value = 1
        self.api.monet_power_dispatch.return_value = 0
        self.api.monet_power_set.return_value = 1
        self.send = self.api.monet_power_set
        self.outputs = []
        self.api.monet_power_outputs.side_effect = lambda conn, fn: [fn(i, name, b'', on) for i, name, on in self.outputs]
        self.panel = PanelWake(self.loop, self.allowed, lambda: self.api)

    def test_dark_panel_after_a_late_output_is_retried_until_acknowledged(self):
        self.panel.sleep_changed(True)
        self.panel.lid_changed(False)
        self.api.monet_power_open.assert_not_called()
        self.panel.sleep_changed(False)
        self.panel.lid_changed(False)
        self.loop.timeout_add.assert_called_once()
        self.send.assert_not_called()
        self.outputs = [(2, b'HDMI-A-1', 0), (3, b'eDP-1', 0)]
        self.panel.dispatch(1, 1)
        self.send.assert_called_once_with(self.panel.connection, 3, b'eDP-1', 1)
        self.panel.dispatch(1, 1)
        self.assertEqual(self.send.call_count, 1)
        self.panel.check()
        self.assertEqual(self.send.call_count, 2)
        self.outputs[1] = (3, b'eDP-1', 1)
        self.assertFalse(self.panel.dispatch(1, 1))
        self.assertIsNone(self.panel.timer)
        self.api.monet_power_close.assert_called_once()

    def test_already_on_panel_can_be_replaced_during_resume(self):
        self.outputs = [(1, b'eDP-1', 1)]
        self.panel.lid_changed(False)
        self.send.assert_not_called()
        self.outputs = [(4, b'eDP-1', 0)]
        self.panel.dispatch(1, 1)
        self.send.assert_called_once_with(self.panel.connection, 4, b'eDP-1', 1)
        self.panel.lid_changed(True)
        self.assertIsNone(self.panel.timer)
        self.assertIsNone(self.panel.connection)

    def test_replacement_does_not_inherit_the_dark_panels_pending_request(self):
        self.outputs = [(2, b'eDP-1', 0)]
        self.panel.sleep_changed(False)
        self.outputs = [(5, b'eDP-1', 0)]
        self.panel.dispatch(1, 1)
        self.panel.dispatch(1, 1)
        self.assertEqual([call.args[1] for call in self.send.call_args_list], [2, 5])
        self.assertEqual(self.loop.timeout_add.call_count, 1)

    def test_blocked_wayland_socket_flushes_on_writable_without_repeating_request(self):
        self.outputs = [(2, b'eDP-1', 0)]
        self.loop.io_add_watch.side_effect = [11, 12]
        self.api.monet_power_flush.side_effect = [0, 0, 1]
        self.panel.sleep_changed(False)
        self.panel.check()
        self.assertEqual(self.loop.io_add_watch.call_count, 2)
        _, _, events, callback = self.loop.io_add_watch.call_args.args
        self.assertTrue(events & self.loop.IO_OUT)
        self.assertFalse(callback(1, self.loop.IO_OUT))
        self.assertEqual(self.api.monet_power_flush.call_count, 3)
        self.send.assert_called_once()
        self.panel.stop()
        self.api.monet_power_close.assert_called_once()

    def test_blocked_request_is_discarded_on_lid_close_or_loss_of_session(self):
        self.outputs = [(2, b'eDP-1', 0)]
        self.loop.io_add_watch.side_effect = [11, 12, 13, 14]
        self.api.monet_power_flush.return_value = 0
        self.panel.sleep_changed(False)
        self.panel.lid_changed(True)
        self.loop.source_remove.assert_any_call(12)
        self.panel.lid_changed(False)
        self.allowed.return_value = False
        callback = self.loop.io_add_watch.call_args.args[-1]
        self.assertFalse(callback(1, self.loop.IO_OUT))
        self.assertIsNone(self.panel.connection)
        self.assertEqual(self.api.monet_power_flush.call_count, 2)

    @unittest.skipUnless(importlib.util.find_spec("gi"), "requires GLib socket watches")
    def test_native_write_watch_drains_once_and_is_removed(self):
        from gi.repository import GLib
        self.outputs = [(2, b'eDP-1', 0)]
        panel = PanelWake(GLib, self.allowed, lambda: self.api)
        sender, receiver = socket.socketpair()
        with sender, receiver:
            self.api.monet_power_fd.return_value = sender.fileno()
            self.api.monet_power_flush.side_effect = [0, 1]
            try:
                panel.sleep_changed(False)
                context = GLib.MainContext.default()
                watch = panel.write_watch
                self.assertIsNotNone(context.find_source_by_id(watch))
                for _ in range(5):
                    context.iteration(False)
                self.assertIsNone(context.find_source_by_id(watch))
                self.assertIsNone(panel.write_watch)
                self.assertEqual(self.api.monet_power_flush.call_count, 2)
                self.send.assert_called_once()
            finally:
                panel.stop()

    def test_lid_report_after_resume_does_not_wait_for_the_retry_timer(self):
        self.allowed.return_value = False
        self.panel.sleep_changed(False)
        self.api.monet_power_open.assert_not_called()
        self.outputs = [(2, b'eDP-1', 0)]
        self.allowed.return_value = True
        self.panel.lid_changed(False)
        self.send.assert_called_once_with(self.panel.connection, 2, b'eDP-1', 1)

    def test_early_retries_keep_the_late_recovery_window(self):
        self.panel.sleep_changed(False)
        for _ in range(5):
            self.panel.check()
        delays = [call.args[0] for call in self.loop.timeout_add.call_args_list]
        self.assertLessEqual(delays[0], 100)
        self.assertLessEqual(sum(delays[:2]), 350)
        self.assertEqual(sum(delays[:-1]), 1400)
        self.assertEqual(sum(delays), 1750)
        self.assertIsNone(self.panel.timer)

    def test_session_activation_only_accelerates_a_pending_wake(self):
        self.outputs = [(2, b'eDP-1', 0)]
        self.panel.session_ready()
        self.send.assert_not_called()
        self.allowed.return_value = False
        self.panel.sleep_changed(False)
        self.panel.session_ready()
        self.send.assert_not_called()
        self.allowed.return_value = True
        self.panel.session_ready()
        self.panel.session_ready()
        self.send.assert_called_once_with(self.panel.connection, 2, b'eDP-1', 1)

    def test_no_external_wake_or_idle_polling(self):
        for outputs in ([], [(1, b'DP-1', 0)], [(1, b'eDP-1', 0), (2, b'DSI-2', 0)], [(1, b'LVDS-1', 1)]):
            self.outputs = outputs
            self.panel.sleep_changed(False)
            for _ in range(5):
                if self.panel.timer is not None:
                    self.panel.check()
            self.assertIsNone(self.panel.timer)
            self.assertIsNone(self.panel.watch)
            self.assertIsNone(self.panel.connection)
            self.send.assert_not_called()

    def test_recheck_active_session_before_every_request_and_cancel_on_sleep(self):
        self.allowed.return_value = False
        self.panel.sleep_changed(False)
        self.api.monet_power_open.assert_not_called()
        self.allowed.return_value = True
        self.panel.check()
        self.outputs = [(1, b'eDP-1', 0)]
        self.allowed.return_value = False
        self.panel.dispatch(1, 1)
        self.send.assert_not_called()
        self.panel.sleep_changed(True)
        self.assertIsNone(self.panel.timer)
        self.assertIsNone(self.panel.connection)

    def test_missing_library_and_lost_connection_are_optional(self):
        self.panel.lid_changed(False)
        self.assertFalse(self.panel.dispatch(1, self.loop.IO_HUP))
        self.api.monet_power_close.assert_called_once()
        self.panel.check()
        self.assertEqual(self.api.monet_power_open.call_count, 2)
        self.panel.stop()
        missing = PanelWake(self.loop, self.allowed, Mock(side_effect=OSError))
        missing.sleep_changed(False)
        self.assertIsNone(missing.timer)
        self.assertIsNone(missing.connection)
