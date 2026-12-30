"""A battery's charging state does not establish that a charger is connected."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests.test_look import quick_helper


class MainsConnection(unittest.TestCase):
    def test_worker_reads_fresh_display_state_and_closes_private_bus_on_failure(self):
        class Double(float):
            pass

        class Integer(int):
            pass

        class Boolean(int):
            pass

        class BusError(Exception):
            pass

        reads = quick_helper().settings_reads()
        props = dict(IsPresent=Boolean(1), Type=Integer(2), State=Integer(2), Percentage=Double(76.1),
                     EnergyRate=Double(9.6), TimeToEmpty=Integer(3600))
        buses = [Mock() for _ in range(4)]
        buses[0].call_blocking.return_value = props
        buses[1].call_blocking.side_effect = BusError("service offline")
        buses[2].call_blocking.return_value = ["bad reply"]
        buses[3].call_blocking.return_value = dict(props, Percentage=Double(59.3))
        dbus = SimpleNamespace(Boolean=Boolean, DBusException=BusError, SystemBus=Mock(side_effect=buses))
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, {"dbus": dbus}), \
                patch.object(reads, "_upower_command", side_effect=AssertionError("duplicate read")):
            root = Path(folder)
            bat = root / "BAT0"
            bat.mkdir()
            (bat / "type").write_text("Battery")
            (bat / "status").write_text("Discharging")
            (bat / "capacity").write_text("61")
            sample = reads.power_snapshot(root)
            self.assertEqual((sample["battery"], sample["minutes"], sample["watts"]), (76, 60, 9.6))
            self.assertEqual([reads.power_snapshot(root)["battery"] for _ in range(3)], [61, 61, 59])
            self.assertEqual(dbus.SystemBus.call_count, 4)
            for call in dbus.SystemBus.call_args_list:
                self.assertEqual(call.kwargs, {"private": True})
            for bus in buses:
                bus.call_blocking.assert_called_once_with("org.freedesktop.UPower",
                    "/org/freedesktop/UPower/devices/DisplayDevice", "org.freedesktop.DBus.Properties",
                    "GetAll", "s", ("org.freedesktop.UPower.Device",), timeout=5)
                bus.close.assert_called_once_with()

    def test_disconnected_and_multiple_chargers_and_device_scope(self):
        q = quick_helper()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertIsNone(q.mains_state(root))
            mains = root / 'AC'; mains.mkdir()
            (mains / 'type').write_text('Mains\n')
            (mains / 'online').write_text('0\n')
            self.assertIs(q.mains_state(root), False)
            usb = root / 'USB-C'; usb.mkdir()
            (usb / 'type').write_text('USB_PD\n'); (usb / 'online').write_text('1\n')
            self.assertIs(q.mains_state(root), True)
            (usb / 'scope').write_text('Device\n')
            self.assertIs(q.mains_state(root), False)
            (mains / 'online').write_text('unavailable\n')
            self.assertIsNone(q.mains_state(root))

    def test_full_or_pending_battery_respects_actual_connection(self):
        q = quick_helper()
        for state in (4, 5):
            props = {key: {'data': value} for key, value in
                     dict(IsPresent=True, Type=2, Percentage=100., State=state).items()}
            self.assertFalse(q.battery_state(props, plugged=False)['plugged'])
            self.assertTrue(q.battery_state(props, plugged=True)['plugged'])


class BatteryEstimate(unittest.TestCase):
    def reading(self, **changes):
        values = dict(IsPresent=True, Type=2, Percentage=70., State=2,
                      TimeToEmpty=5400, EnergyRate=22.1, Energy=33.1, EnergyFull=47.36)
        values.update(changes)
        return {key: {'data': value} for key, value in values.items()}

    def test_estimate_uses_reported_capacity_and_draw_without_inflating_time(self):
        value = quick_helper().battery_state(self.reading(), plugged=False)
        self.assertEqual(value['minutes'], 90)
        self.assertEqual(value['watts'], 22.1)
        self.assertEqual(value['energyWh'], 33.1)
        self.assertEqual(value['fullWh'], 47.4)

    def test_invalid_or_stale_direction_has_no_estimate_or_draw(self):
        q = quick_helper()
        for seconds in (float('nan'), float('inf'), -5, 0, True, '5400'):
            self.assertIsNone(q.battery_state(self.reading(TimeToEmpty=seconds), plugged=False)['minutes'])
        connected = q.battery_state(self.reading(), plugged=True)
        self.assertIsNone(connected['minutes'])
        self.assertIsNone(connected['watts'])
        for state in (4, 5):
            value = q.battery_state(self.reading(State=state), plugged=True)
            self.assertIsNone(value['minutes'])
            self.assertIsNone(value['watts'])
        charging = q.battery_state(self.reading(State=1, TimeToFull=3600), plugged=True)
        self.assertEqual(charging['minutes'], 60)
        self.assertIsNone(charging['watts'])

    def test_unplug_discards_stale_charging_state_and_time_to_full(self):
        reads = quick_helper().settings_reads()
        props = self.reading(State=1, TimeToFull=3600)
        unplugged = reads.battery_state(props, plugged=False)
        self.assertFalse(unplugged['plugged'])
        self.assertFalse(unplugged['charging'])
        self.assertIsNone(unplugged['minutes'])
        self.assertIsNone(unplugged['watts'])
        self.assertEqual(unplugged['energyWh'], 33.1)
        for plugged in (True, None):
            charging = reads.battery_state(props, plugged=plugged)
            self.assertTrue(charging['charging'])
            self.assertEqual(charging['minutes'], 60)

    def test_kernel_fallback_respects_disconnected_charger(self):
        reads = quick_helper().settings_reads()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bat = root / 'BAT0'
            bat.mkdir()
            (bat / 'status').write_text('Charging\n')
            (bat / 'capacity').write_text('70\n')
            for plugged in (True, False, None):
                sample = reads.battery_state(None, plugged=plugged, supplies=root)
                self.assertIs(sample['plugged'], plugged is not False)
                self.assertIs(sample['charging'], plugged is not False)

    def test_health_aggregates_wh_and_excludes_peripherals(self):
        q = quick_helper()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def battery(name, **attrs):
                p = root / name; p.mkdir()
                for key, value in dict(type='Battery', **attrs).items():
                    (p/key).write_text(str(value))
                return p
            battery('BAT0', energy_full=47000000, energy_full_design=52000000)
            second = battery('BAT1', charge_full=2000000, charge_full_design=3000000, voltage_min_design=10000000)
            battery('mouse', scope='Device')
            self.assertEqual(q.battery_health(root), 81.7)
            (second/'charge_full').write_text('nan')
            self.assertIsNone(q.battery_health(root))
            (second/'present').write_text('0')
            self.assertEqual(q.battery_health(root), 90.4)
