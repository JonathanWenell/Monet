"""Use the packaged Settings helper and CLI with a private stand-in for fwupd.

Run only via tools/test-secure-boot.py inside a disposable OS container.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import runpy
import subprocess
import time
from unittest.mock import patch

from gi.repository import Gio, GLib


address = os.environ.get('DBUS_SESSION_BUS_ADDRESS', '')
if (not Path('/run/.containerenv').is_file() or os.geteuid() != 65534
        or Path('/run/dbus/system_bus_socket').exists() or os.access('/sys/firmware', os.W_OK)
        or not address.startswith('unix:path=/tmp/') or ';' in address):
    raise RuntimeError('The fixture requires an isolated, unprivileged container and a private bus')
os.environ.update(DBUS_SYSTEM_BUS_ADDRESS=address, HOME='/tmp', GSETTINGS_BACKEND='memory', GIO_USE_VFS='local')
module = runpy.run_path('/usr/share/monet/monet_runtime/secure_boot.py')
service = 'org.freedesktop.fwupd'
xml = Path('/usr/share/dbus-1/interfaces', service + '.xml').read_text()
interface = Gio.DBusNodeInfo.new_for_xml(xml).lookup_interface(service)
version = subprocess.check_output(['rpm', '-q', '--qf', '%{VERSION}', 'fwupd'], text=True)
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
owner = bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                      'RequestName', GLib.Variant('(su)', (service, 4)), None, 0, 1000, None)
if owner.unpack() != (1,):
    raise RuntimeError('Could not claim the test service')
requests = []


def setting(target, readonly=False):
    values = ['Disabled', 'Enabled'] if target == dell else ['Disable', 'Enable']
    return {'BiosSettingId': GLib.Variant('s', target),
            'Name': GLib.Variant('s', target.split('.')[-1]),
            'BiosSettingType': GLib.Variant('t', 1),
            'BiosSettingPossibleValues': GLib.Variant('as', values),
            'BiosSettingReadOnly': GLib.Variant('b', readonly)}


def call(_bus, _sender, _path, _iface, method, args, reply):
    if method in ('SetHints', 'SetFeatureFlags'):
        reply.return_value(None)
    elif method == 'GetBiosSettings':
        reply.return_value(GLib.Variant('(aa{sv})', (settings,)))
    elif method == 'SetBiosSettings':
        requests.append(args.unpack()[0])
        if approve:
            reply.return_value(None)
        else:
            reply.return_dbus_error(service + '.Error.AuthFailed', 'Test cancellation')
    else:
        reply.return_dbus_error('org.freedesktop.DBus.Error.UnknownMethod', method)


def get(_bus, _sender, _path, _iface, key):
    kind = interface.lookup_property(key).signature
    value = {'b': False, 's': 'test', 'a(ss)': [], 'u': 1, 'd': 0.0}
    return GLib.Variant(kind, version if key == 'DaemonVersion' else value[kind])


if not bus.register_object('/', interface, call, get, None):
    raise RuntimeError('Could not register the test service')


def exercise():
    # Firmware and kernel readiness are tested separately. Only the daemon
    # transport, enumeration and mapping of user actions are under test here.
    with patch.dict(module['plan'].__globals__, pending=lambda _: False, boot_chain=lambda *_, **kw: True):
        choice = module['plan'](certificate, None, None, None)
        if choice != expected or requests:
            raise RuntimeError(f'Unexpected discovery result {choice} or writes {requests}')
        if expected is None:
            return
        result = module['apply'](choice)
        if result != approve or requests != [{choice[1]: choice[2]}]:
            raise RuntimeError(f'Unexpected result {result} for {choice} with writes {requests}')


ca, boot, dell = 'com.thinklmi.Allow3rdPartyUEFICA', 'com.thinklmi.SecureBoot', 'com.dell-wmi-sysman.SecureBoot'
context = GLib.MainContext.default()
with ThreadPoolExecutor(max_workers=1) as pool:
    for settings, certificate, approve, expected in (
        ([setting(boot, True), setting(ca)], False, True, ('certificate', ca, 'Enable')),
        ([setting(boot), setting(ca)], True, False, ('enable', boot, 'Enable')),
        ([setting(boot), setting(ca)], True, True, ('enable', boot, 'Enable')),
        ([setting(dell)], True, True, ('enable', dell, 'Enabled')),
        ([setting(dell, True)], True, False, None),
    ):
        requests.clear()
        future = pool.submit(exercise)
        while not future.done():
            while context.pending():
                context.iteration(False)
            time.sleep(.005)
        future.result()
        outcome = ('approval' if approve else 'cancellation') if expected else 'read-only'
        print(f'{settings[0]["BiosSettingId"].unpack() if not expected else expected[1]} {outcome} passed', flush=True)
