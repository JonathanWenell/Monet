#!/usr/bin/env python3
"""Read this boot's suspend timings or replay a Monet VM serial log. No sleep or input capture."""
import argparse
import json
from pathlib import Path
import re
import subprocess

# Keep only known driver families. Device paths, identifiers, log text and
# callback addresses must not end up in the shareable report.
DRIVERS = {
    "graphics": ("amdgpu", "i915", "xe", "nouveau", "nvidia"),
    "USB": ("usb", "xhci_hcd", "xhci-pci", "xhci_hcd_pci"),
    "input": ("i8042", "atkbd", "hid-generic", "i2c_hid_acpi", "usbhid"),
    "Bluetooth": ("btusb", "bluetooth"),
    "network": ("iwlwifi", "mt7921e", "r8169", "e1000e"),
    "storage": ("nvme", "ahci", "sd"),
}
CALLBACK = re.compile(r'\bPM: \S*resume\S* returned -?\d+ after (\d{1,12}) usecs\b')
SERVICE_DONE = object()


def serial_events(lines):
    for line in lines:
        match = re.match(r'^\[\s*(\d{1,12})\.(\d{1,6})\]\s+(.*)', line)
        if match:
            seconds, fraction, message = match.groups()
            yield int(seconds) * 1_000_000 + int(fraction.ljust(6, '0')), message.strip()


def journal_events(lines):
    for line in lines:
        record = json.loads(line)
        if record.get('_TRANSPORT') == 'kernel':
            # Receipt time can be much later when journald was frozen.
            stamp = record.get('_SOURCE_MONOTONIC_TIMESTAMP')
            message = record.get('MESSAGE')
            if not isinstance(message, str):
                continue
        elif (record.get('_PID') == '1' and record.get('UNIT') == 'systemd-suspend.service'
              and record.get('JOB_TYPE') == 'start' and record.get('JOB_RESULT') == 'done'):
            stamp = record.get('__MONOTONIC_TIMESTAMP')
            message = SERVICE_DONE
        else:
            continue
        yield int(stamp) if isinstance(stamp, str) and re.fullmatch(r'[0-9]{1,20}', stamp) else None, message


def elapsed(start, end):
    if start is not None and end is not None and end >= start:
        return (end - start) / 1000
    return None


def summarize(events):
    """Keep incomplete attempts separate. No clock starts at suspend entry."""
    cycles = []
    current = None
    for stamp, message in events:
        if message is SERVICE_DONE:
            if current and current['exit_seen'] and current['service_after_kernel_ms'] is None:
                current['service_after_kernel_ms'] = elapsed(exit_stamp, stamp)
            continue
        entry = re.fullmatch(r'PM: suspend entry \((deep|s2idle|shallow)\)', message)
        if entry:
            current = dict(mode=entry[1], exit_seen=False, devices_ms=None,
                           kernel_after_low_level_ms=None, kernel_after_devices_ms=None,
                           task_restart_ms=None, efi_resync_ms=None, service_after_kernel_ms=None,
                           slowest_reported_callback=None)
            cycles.append(current)
            low_level = devices = tasks = efi = None
            continue
        if not current or current['exit_seen']:
            continue
        if message.endswith('PM: Low-level resume complete'):
            low_level = stamp
        elif match := re.fullmatch(r'PM: resume devices took (\d{1,8}(?:\.\d{1,6})?) seconds?', message):
            current['devices_ms'] = round(float(match[1]) * 1000, 3)
            devices = stamp
        elif message == 'Restarting tasks: Starting':
            tasks = stamp
        elif message == 'Restarting tasks: Done':
            current['task_restart_ms'] = elapsed(tasks, stamp)
        elif message == 'efivarfs: resyncing variable state':
            efi = stamp
        elif message == 'efivarfs: finished resyncing variable state':
            current['efi_resync_ms'] = elapsed(efi, stamp)
        elif message == 'PM: suspend exit':
            exit_stamp = stamp
            current['exit_seen'] = True
            current['kernel_after_low_level_ms'] = elapsed(low_level, stamp)
            current['kernel_after_devices_ms'] = elapsed(devices, stamp)
        elif match := CALLBACK.search(message):
            ms = int(match[1]) / 1000
            previous = current['slowest_reported_callback']
            if previous is None or ms > previous['ms']:
                driver = message.split()[0].rstrip(':').lower()
                family = next((name for name, drivers in DRIVERS.items() if driver in drivers), 'other')
                current['slowest_reported_callback'] = dict(family=family, ms=ms)
    return cycles


def read_journal():
    # Restrict the query to kernel markers and completion of the suspend job.
    log = subprocess.run([
        'journalctl', '--boot', '--quiet', '--no-pager', '--output=json',
        '--output-fields=MESSAGE,_SOURCE_MONOTONIC_TIMESTAMP,_TRANSPORT,_PID,UNIT,JOB_TYPE,JOB_RESULT',
        '--grep=PM: |Restarting tasks:|efivarfs:|systemd-suspend[.]service',
        '_TRANSPORT=kernel', '+', '_PID=1', 'UNIT=systemd-suspend.service', 'JOB_TYPE=start', 'JOB_RESULT=done',
    ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace', timeout=20, check=True)
    return summarize(journal_events(log.stdout.splitlines()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--log', type=Path, help='Use a saved QEMU serial.log instead of the current journal')
    args = parser.parse_args()
    try:
        if args.log:
            with args.log.open(errors='replace') as lines:
                cycles = summarize(serial_events(lines))
        else:
            cycles = read_journal()
    except (OSError, ValueError, subprocess.SubprocessError):
        parser.error('Unable to read wake records. Check log access and whether this boot contains a suspend.')
    if not cycles:
        parser.error('No readable suspend entries. A missing measurement cannot establish wake speed.')
    print(json.dumps(dict(source='guest serial' if args.log else 'current boot',
                          scope='Overlapping kernel and service intervals in ms. No end-to-end wake timing.',
                          cycles=cycles), indent=2))


if __name__ == '__main__':
    main()
