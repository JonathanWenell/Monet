"""Start AT-SPI explicitly inside a tools.test private session."""
from contextlib import contextmanager, ExitStack
import subprocess
import time

from tools.test import stop


@contextmanager
def accessibility_bus(env, log=subprocess.DEVNULL):
    import dbus

    with ExitStack() as stack:
        def connect(address):
            bus = dbus.bus.BusConnection(address)
            stack.callback(bus.close)
            return bus

        def start(bus, name, *command):
            if bus.name_has_owner(name):
                return
            process = subprocess.Popen(command, env=env, stdout=log, stderr=log, start_new_session=True)
            stack.callback(stop, process)
            deadline = time.monotonic() + 10
            while not bus.name_has_owner(name):
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f'{name} did not start in the private session')
                time.sleep(.04)

        session = connect(env['DBUS_SESSION_BUS_ADDRESS'])
        start(session, 'org.a11y.Bus', '/usr/libexec/at-spi-bus-launcher', '--launch-immediately')
        bridge = session.get_object('org.a11y.Bus', '/org/a11y/bus')
        env = dict(env, AT_SPI_BUS_ADDRESS=str(bridge.GetAddress(dbus_interface='org.a11y.Bus')))
        start(connect(env['AT_SPI_BUS_ADDRESS']), 'org.a11y.atspi.Registry', '/usr/libexec/at-spi2-registryd')
        yield env['AT_SPI_BUS_ADDRESS']
