"""VM runner checks use synthetic files and serial messages. No QEMU or network needed."""
from argparse import Namespace
import hashlib
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


runner = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'tools/fast-start-vm.py'))
measure = runner['measure']
BOOT = '1c42e362-08c5-4710-a60a-86a00d92fa61'
HEADER = 'Secure boot enabled\nmonet 0.9.9-6\n'
COLD = (HEADER + 'PROBE KERNEL ' + runner['KERNEL'] + ' lockdown=[none] integrity confidentiality state=freeze mem disk\n'
        + 'PROBE READY ' + BOOT + '\nPROBE SAVE ' + BOOT)
WARM = HEADER + '/tmp/sample: OK\nPROBE RESTORED ' + BOOT


class ResumeVM(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.options = Namespace(output=base / 'vm', cache=base / 'cache', ovmf=base / 'ovmf',
                                 integrity=False, tcg=True)

    def simulate(self, cold=COLD, warm=WARM, header=b'S1SUSPEND\0'):
        def provision(folder, cache):
            (folder / 'swap.raw').write_bytes(header.rjust(4096, b'\0'))

        responses = [(cold, {'READY': 14.2}), (warm, {'RESTORED': 9.1})]
        with patch.dict(measure.__globals__, components=lambda cache: None,
                        provision=provision, firmware=lambda *args: [],
                        boot=lambda *args: responses.pop(0)):
            measure(self.options)

    def test_only_a_matching_resume_counts(self):
        self.simulate()
        result = json.loads((self.options.output / 'result.json').read_text())
        self.assertEqual(result['boot_id'], BOOT)
        self.assertEqual((result['cold_seconds'], result['resume_seconds']), (14.2, 9.1))

    def test_never_overwrite_an_existing_directory(self):
        self.options.output.mkdir()
        existing = self.options.output / 'swap.raw'
        existing.write_bytes(b'preserve me')
        with self.assertRaises(FileExistsError):
            self.simulate()
        self.assertEqual(existing.read_bytes(), b'preserve me')

    def test_reject_fresh_boot_mismatched_id_missing_sample_or_lost_secure_boot(self):
        folder = self.options.output
        for index, warm in enumerate((COLD, WARM.replace(BOOT, '0' * 36), WARM.replace('OK', 'FAILED'),
                                      WARM.replace('Secure boot enabled', 'Secure boot disabled'))):
            self.options.output = folder / str(index)
            with self.assertRaises(ValueError):
                self.simulate(warm=warm)

    def test_swap_header_must_change_before_entering_second_vm(self):
        with self.assertRaisesRegex(ValueError, 'image missing'):
            self.simulate(header=b'SWAPSPACE2')

    def test_unavailable_hibernation_is_not_a_successful_restore(self):
        self.options.integrity = True
        self.simulate(cold=COLD.split('PROBE SAVE')[0].replace('state=freeze mem disk', 'state=freeze mem')
                      .replace('[none] integrity', 'none [integrity]') + 'PROBE UNAVAILABLE')
        result = (self.options.output / 'result.json').read_text()
        self.assertIn('disk hibernation unavailable', result)
        self.assertNotIn('resume_seconds', result)

    def test_missing_lockdown_does_not_pass_the_negative_control(self):
        self.options.integrity = True
        with self.assertRaisesRegex(ValueError, 'lockdown was not confirmed'):
            self.simulate(cold=COLD.split('PROBE SAVE')[0] + 'PROBE UNAVAILABLE')

    def test_module_key_rejection_is_reported_even_if_resume_succeeds(self):
        self.simulate(cold='Loading of module with unavailable key is rejected\n' + COLD)
        result = json.loads((self.options.output / 'result.json').read_text())
        self.assertEqual(result['module_key_rejections'], 1)

    def test_corrupted_component_does_not_run(self):
        file = self.options.cache
        file.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            runner['verify'](file, hashlib.sha256(b'expected').hexdigest())
