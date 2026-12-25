"""Check the evidence required from each disposable firmware configuration."""
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


trial = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'tools/test-secure-boot.py'))
confirmed = trial['confirmed']


class BootStages(unittest.TestCase):
    def test_firmware_client_only_runs_unprivileged_on_a_private_bus_without_host_mounts(self):
        with patch.object(subprocess, 'run') as command:
            trial['firmware_client']('local-image')
        args, kwargs = command.call_args
        cmd, = args
        for flag in ('--read-only', '--network=none', '--cap-drop=ALL', '--user=65534:65534',
                     '--security-opt=no-new-privileges', '/usr/bin/dbus-run-session'):
            self.assertIn(flag, cmd)
        self.assertFalse(any(arg.startswith(('-v', '--volume', '--mount', '--device', '--privileged')) for arg in cmd))
        self.assertIn(b'DBUS_SYSTEM_BUS_ADDRESS=address', kwargs['input'])
        self.assertTrue(kwargs['check'])

    def test_only_the_expected_stage_counts(self):
        boot = ['MONET_GRUB', 'Linux version 7.3', 'Secure boot enabled', 'systemd[1]: starting']
        refused = 'BdsDxe: failed to load Boot0002 Access Denied'
        unsigned = 'MONET_GRUB\nerror: bad shim signature'
        for case in trial['CASES']:
            with self.subTest(case=case):
                self.assertFalse(confirmed(case, ''))
                self.assertFalse(confirmed(case, 'No bootable option or device was found.'))
                self.assertEqual(confirmed(case, refused), case == 'windows-only')
                self.assertEqual(confirmed(case, unsigned), case == 'no-mok')
                self.assertEqual(confirmed(case, '\n'.join(boot)), case not in ('windows-only', 'no-mok'))
                for missing in boot:
                    self.assertFalse(confirmed(case, '\n'.join(line for line in boot if line != missing)))
        self.assertFalse(confirmed('windows-only', 'MONET_GRUB\n' + refused))
        self.assertFalse(confirmed('no-mok', unsigned + '\nLinux version 7.3'))

    def test_every_case_starts_from_the_same_read_only_template(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(subprocess, 'run') as command:
            root = Path(folder)
            template = root / 'OVMF_VARS.secboot.fd'
            template.write_bytes(b'original')
            args = SimpleNamespace(ovmf=root, certs=root)
            for case in trial['CASES']:
                command.reset_mock()
                trial['variables'](args, root, case)
                self.assertEqual(template.read_bytes(), b'original')
                if case == 'no-mok':
                    command.assert_not_called()
                    self.assertEqual((root / 'no-mok.fd').read_bytes(), b'original')
                    continue
                cmd = command.call_args.args[0]
                self.assertEqual(cmd[cmd.index('--input') + 1], template)
                self.assertEqual(cmd[cmd.index('--output') + 1], root / (case + '.fd'))
                self.assertEqual(cmd[cmd.index('--add-mok') + 2], root / 'key.der')
                self.assertEqual('--delete' in cmd, case != 'enrolled')
                for year in ('2011', '2023'):
                    self.assertEqual(root / f'windows-{year}.pem' in cmd, case != 'enrolled')
                    self.assertEqual(root / f'ms-uefi-{year}.pem' in cmd, case == f'ms-uefi-{year}')
