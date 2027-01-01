"""Recover a dark laptop panel after resume or opening the lid on Wayland."""
import os
import re

from .display_protocol import load_protocol

LOGIN = 'org.freedesktop.login1'
MANAGER = LOGIN + '.Manager'
ROOT = '/org/freedesktop/login1'
POWER = 'org.freedesktop.UPower'
INTERNAL = re.compile(rb'(?:eDP|LVDS|DSI)-[0-9]+')
# Retry early while retaining the last attempt at 1.4s and teardown at 1.75s.
RETRY_MS = (90, 210, 400, 700, 350)


class PanelWake:
    """KWin may still be reacquiring the display when logind reports resume."""

    def __init__(self, loop, allowed, protocol=load_protocol):
        self.loop, self.allowed, self.protocol = loop, allowed, protocol
        self.api = self.connection = self.timer = self.watch = None
        self.write_watch = self.requested = None
        self.sleeping = False

    def sleep_changed(self, sleeping):
        self.sleeping = sleeping
        if sleeping:
            self.stop()
        else:
            self.wake()

    def lid_changed(self, closed):
        if closed is not False:
            self.stop()
        elif self.timer is not None and not self.connection and self.allowed():
            # Resume can arrive before UPower notices the open lid. Don't
            # wait for the next retry or use up the previous attempt budget.
            self.stop()
            self.wake()
        else:
            self.wake()

    def wake(self):
        if self.sleeping or self.timer is not None:
            return
        self.attempt = 0
        self.check()

    def session_ready(self):
        # A session switch on its own must never turn on a sleeping display.
        if self.timer is not None and not self.connection and not self.sleeping and self.allowed():
            self.stop()
            self.wake()

    def check(self):
        self.timer = None
        if self.attempt >= len(RETRY_MS):
            self.stop()
            return False
        self.attempt += 1
        if self.write_watch is None:
            self.requested = None
        self.timer = self.loop.timeout_add(RETRY_MS[self.attempt - 1], self.check)
        if not self.allowed():
            self.disconnect()
            return False  # The session or lid state may still be catching up.
        if not self.connection:
            try:
                self.api = self.api or self.protocol()
            except (OSError, AttributeError):
                self.stop()
                return False
            self.connection = self.api.monet_power_open()
            if not self.connection:
                return False
            self.watch = self.loop.io_add_watch(
                self.api.monet_power_fd(self.connection), self.loop.PRIORITY_DEFAULT,
                self.loop.IO_IN | self.loop.IO_ERR | self.loop.IO_HUP, self.dispatch)
        self.update()
        return False

    def dispatch(self, _fd, condition):
        if (condition & (self.loop.IO_ERR | self.loop.IO_HUP)
                or self.api.monet_power_dispatch(self.connection) < 0):
            self.disconnect()
            return False
        self.update()
        return bool(self.connection)

    def update(self):
        if not self.allowed():
            self.disconnect()
            return
        panels = []

        @self.api.visitor_type
        def visit(identifier, name, _description, on):
            if INTERNAL.fullmatch(name):
                panels.append((identifier, name, on))

        self.api.monet_power_outputs(self.connection, visit)
        if len(panels) == 1:
            identifier, name, on = panels[0]
            panel = (identifier, name)
            if on:
                # Allow time for an old output to disappear and be replaced.
                if self.attempt >= 4 or self.requested == panel:
                    self.stop()
                    return
            elif self.requested != panel:
                # A successful request is not an acknowledgement. Wait for
                # the compositor's mode event or retry on the next timer.
                if self.api.monet_power_set(self.connection, identifier, name, 1):
                    self.requested = panel
        self.flush()

    def flush(self):
        # A busy Wayland socket can return EAGAIN even on the last attempt.
        # Drain the pending request as soon as KWin can read it.
        status = self.api.monet_power_flush(self.connection)
        if status < 0:
            self.disconnect()
        elif status == 0 and self.write_watch is None:
            self.write_watch = self.loop.io_add_watch(
                self.api.monet_power_fd(self.connection), self.loop.PRIORITY_DEFAULT,
                self.loop.IO_OUT | self.loop.IO_ERR | self.loop.IO_HUP, self.writable)
        elif status > 0 and self.write_watch is not None:
            self.loop.source_remove(self.write_watch)
            self.write_watch = None

    def writable(self, _fd, condition):
        self.write_watch = None
        if condition & (self.loop.IO_ERR | self.loop.IO_HUP) or not self.allowed():
            self.disconnect()
        else:
            self.flush()
        return False

    def disconnect(self):
        self.requested = None
        if self.write_watch is not None:
            self.loop.source_remove(self.write_watch)
            self.write_watch = None
        if self.watch is not None:
            self.loop.source_remove(self.watch)
            self.watch = None
        if self.connection:
            self.api.monet_power_close(self.connection)
            self.connection = None

    def stop(self):
        if self.timer is not None:
            self.loop.source_remove(self.timer)
            self.timer = None
        self.disconnect()


def observe(Gio, GLib):
    """Use the current local graphical session, including its lock screen."""
    session_id = os.getenv('XDG_SESSION_ID')
    if not session_id or not os.getenv('WAYLAND_DISPLAY'):
        return
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

        def proxy(name, path, interface):
            return Gio.DBusProxy.new_sync(bus, Gio.DBusProxyFlags.DO_NOT_AUTO_START,
                                          None, name, path, interface, None)

        def prop(obj, key):
            item = obj.get_cached_property(key)
            return item.unpack() if item is not None else None

        power = proxy(POWER, '/org/freedesktop/UPower', POWER)
        if prop(power, 'LidIsPresent') is not True:
            return
        path, = bus.call_sync(LOGIN, ROOT, MANAGER, 'GetSession', GLib.Variant('(s)', (session_id,)),
                              None, Gio.DBusCallFlags.NONE, 1500, None).unpack()
        session = proxy(LOGIN, path, LOGIN + '.Session')
    except GLib.Error:
        return

    def allowed():
        return (prop(power, 'LidIsClosed') is False and prop(power, 'LidIsPresent') is True
                and prop(session, 'Active') is True and prop(session, 'Remote') is False
                and prop(session, 'Type') == 'wayland' and prop(session, 'Id') == session_id)

    panel = PanelWake(GLib, allowed)
    closed = prop(power, 'LidIsClosed')

    def preparing(_bus, _sender, _path, _interface, _member, args):
        panel.sleep_changed(args.unpack()[0])

    def changed(_proxy, fields, _invalid):
        nonlocal closed
        values = fields.unpack()
        if 'LidIsClosed' in values and values['LidIsClosed'] != closed:
            closed = values['LidIsClosed']
            panel.lid_changed(closed)

    def active_changed(_proxy, fields, _invalid):
        if fields.unpack().get('Active') is True:
            panel.session_ready()

    session.connect('g-properties-changed', active_changed)
    power.connect('g-properties-changed', changed)
    bus.signal_subscribe(LOGIN, MANAGER, 'PrepareForSleep', ROOT, None,
                         Gio.DBusSignalFlags.NONE, preparing)
    return panel
