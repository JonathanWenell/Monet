"""Bounded, session-only mailbox between Spotify's renderer and the notch.

The renderer retains authentication. This bridge carries requested lyrics,
up to 20 queue entries and a power-state flag. Nothing is written to disk.
"""
from collections import deque
import secrets
import threading


class Mailbox:
    def __init__(self):
        self.condition = threading.Condition()
        self.pending = {}
        self.commands = deque()
        self.closed = False
        self.bus = None
        self.on_battery = None
        self.power_context = None

    def watch_power(self):
        """One UPower subscription for this session, independent of Flatpak's battery API."""
        try:
            from gi.repository import Gio, GLib
        except ImportError:
            return
        context = GLib.MainContext.new()
        context.push_thread_default()
        try:
            proxy = Gio.DBusProxy.new_for_bus_sync(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.DO_NOT_AUTO_START,
                None, 'org.freedesktop.UPower', '/org/freedesktop/UPower', 'org.freedesktop.UPower', None)
            def update(*_args):
                value = proxy.get_cached_property('OnBattery')
                self.set_power(value.unpack() if value is not None else None)
            connection = proxy.connect('g-properties-changed', update)
            with self.condition:
                if self.closed:
                    proxy.disconnect(connection)
                    return
                self.power_context = context
            try:
                update()
                # wakeup also works if close arrives just before the first wait.
                while not self.closed:
                    context.iteration(True)
            finally:
                proxy.disconnect(connection)
        except GLib.Error:
            self.set_power(None)
        finally:
            context.pop_thread_default()

    def set_power(self, value):
        with self.condition:
            if self.on_battery is not value:
                self.on_battery = value
                self.condition.notify_all()

    def read(self, request, timeout=5):
        if (not isinstance(request, dict) or request.get('detail') not in ('lyrics', 'queue')
                or not isinstance(request.get('uri'), str) or not request['uri'].startswith('spotify:')
                or len(request['uri']) > 256):
            raise ValueError('Invalid media request')
        with self.condition:
            if self.closed or len(self.pending) >= 8:
                return {'status': 'unavailable'}
            key = secrets.token_hex(12)
            slot = {'result': None}
            self.pending[key] = slot
            self.commands.append(dict(request, id=key))
            self.condition.notify_all()
            self.condition.wait_for(lambda: slot['result'] is not None or self.closed, timeout)
            self.pending.pop(key, None)
            self.commands = deque(c for c in self.commands if c['id'] != key)
            return slot['result'] or {'status': 'unavailable'}

    def poll(self, timeout=25, *, power=...):
        with self.condition:
            self.condition.wait_for(lambda: bool(self.commands) or self.closed
                                    or (power is not ... and power is not self.on_battery), timeout)
            result = self.commands.popleft() if self.commands else {}
            if power is not ...:
                result['onBattery'] = self.on_battery
            return result

    def reply(self, payload):
        key, result = payload.get('id'), payload.get('result')
        if not isinstance(key, str) or not isinstance(result, dict):
            raise ValueError('Invalid media reply')
        with self.condition:
            if key in self.pending:
                self.pending[key]['result'] = result
                self.condition.notify_all()

    def changed(self, payload):
        kind, uri = payload.get('kind'), payload.get('uri', '')
        if kind not in ('track', 'queue') or not isinstance(uri, str) or len(uri) > 256:
            raise ValueError('Invalid media event')
        # Signals need no GLib event loop: requests are handled by HTTP workers.
        try:
            import dbus
            import dbus.lowlevel
            with self.condition:
                if self.bus is None:
                    self.bus = dbus.SessionBus(private=True)
                    self.bus.request_name('org.monet.SpotifyMedia', dbus.bus.NAME_FLAG_DO_NOT_QUEUE)
                event = dbus.lowlevel.SignalMessage('/org/monet/SpotifyMedia', 'org.monet.SpotifyMedia', 'Changed')
                event.append(kind, uri, signature='ss')
                self.bus.send_message(event)
                self.bus.flush()
        except Exception:  # Optional notifications; reads still work if the bus disconnects.
            pass

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
            if self.power_context is not None:
                self.power_context.wakeup()
            if self.bus is not None:
                self.bus.close()
                self.bus = None
