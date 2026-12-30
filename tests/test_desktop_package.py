"""Exercise the image's offline desktop checks against staged package data."""
from pathlib import Path
import json
import runpy
import ssl
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROOT / 'image/check-desktop-package.py'))


class DesktopPackage(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.share = self.work / 'usr/share'
        self.entries = self.share / 'applications'
        self.entries.mkdir(parents=True)
        for name in ('monet-archive.desktop', 'monet-office.desktop'):
            source = (ROOT / 'linux/share/applications' / name).read_text()
            (self.entries / name).write_text(source.replace('@BINDIR@', '/usr/bin').replace('@LIBEXECDIR@', '/usr/libexec'))

    def test_preview_must_turn_the_page(self):
        def render(command, **kwargs):
            launcher, option, deck, page = command
            self.assertEqual((launcher, option), ('/usr/bin/monet-files', '--preview-data'))
            with ZipFile(deck) as package:
                self.assertIn(f'ppt/slides/slide{int(page) + 1}.xml', package.namelist())
            return json.dumps(dict(kind='image', slides=2, image='image-' + page))

        with patch('subprocess.check_output', side_effect=render):
            CHECK['check_office'](self.share, self.work)
        with patch('subprocess.check_output', return_value=json.dumps(dict(kind='image', slides=2, image='same'))):
            with self.assertRaisesRegex(RuntimeError, 'repeated'):
                CHECK['check_office'](self.share, self.work)

    def test_print_thumbnailer_and_second_plate_use_installed_launcher(self):
        launcher = self.share.parent / 'bin/monet-files'
        launcher.parent.mkdir()
        launcher.symlink_to(ROOT / 'linux/libexec/monet-files')
        entry = self.share / 'thumbnailers/monet-print.thumbnailer'
        entry.parent.mkdir()
        source = (ROOT / 'linux/share/thumbnailers/monet-print.thumbnailer').read_text()
        entry.write_text(source.replace('@BINDIR@', '/usr/bin'))
        CHECK['check_print_previews'](self.share, self.work)
        self.assertTrue((self.work / 'No cover.png').is_file())
        self.assertTrue((self.work / 'Triangle.png').is_file())
        # A thumbnailer can exit successfully yet return stale or wrong geometry.
        run = subprocess.run

        def different_mesh(command, **kwargs):
            if Path(command[2]).suffix == '.stl':
                Path(command[2]).write_text(Path(command[2]).read_text().replace('vertex 2', 'vertex 4'))
            return run(command, **kwargs)

        mismatch = self.work / 'different'
        mismatch.mkdir()
        with patch('subprocess.run', side_effect=different_mesh):
            with self.assertRaisesRegex(RuntimeError, 'previews disagree'):
                CHECK['check_print_previews'](self.share, mismatch)
        retry = self.work / 'retry'
        retry.mkdir()
        with patch('subprocess.check_output', return_value=json.dumps(dict(kind='image', pages=2, index=0))):
            with self.assertRaisesRegex(RuntimeError, 'second print plate'):
                CHECK['check_print_previews'](self.share, retry)
        entry.write_text(source)
        with self.assertRaisesRegex(RuntimeError, 'registration'):
            CHECK['check_print_previews'](self.share, self.work)

    def test_presentation_cannot_also_be_an_archive(self):
        entry = self.entries / 'monet-archive.desktop'
        entry.write_text(entry.read_text().replace('MimeType=', 'MimeType=application/vnd.openxmlformats-officedocument.presentationml.presentation;'))
        with patch('subprocess.check_output') as run:
            with self.assertRaisesRegex(RuntimeError, 'overlap'):
                CHECK['check_office'](self.share, self.work)
            run.assert_not_called()

    def test_shipped_spotify_sources_must_match_their_revision(self):
        source = self.share / 'monet/spotify/source'
        builder = runpy.run_path(str(ROOT / 'tools/prepare-spotify-theme.py'))
        builder['bundle_source'](source)
        CHECK['check_spotify'](self.share)
        (source / 'linux/share/monet/spotify/home.js').write_text('stale')
        with self.assertRaisesRegex(RuntimeError, 'revision'):
            CHECK['check_spotify'](self.share)

    def test_backup_check_requires_both_packaged_protections_and_preserves_personal_files(self):
        helper = self.work / 'usr/libexec/monet-keep'
        units = self.work / 'usr/lib/systemd'
        hook = 'user/kde-baloo.service.d/monet-search.conf'
        sources = {
            helper: 'libexec/monet-keep',
            units / 'system/monet-keep.service': 'systemd/monet-keep.service',
            units / hook: 'systemd/' + hook,
        }
        for module in ('search_index.py', 'backup_status.py'):
            sources[self.share / 'monet/monet_runtime' / module] = 'share/monet/monet_runtime/' + module
        for dest, source in sources.items():
            dest.parent.mkdir(parents=True, exist_ok=True)
            text = (ROOT / 'linux' / source).read_text()
            dest.write_text(text.replace('@LIBEXECDIR@', '/usr/libexec').replace('@DATADIR@', '/usr/share'))
        helper.chmod(0o755)
        CHECK['check_backups'](self.work)
        before = (units / hook).read_text()
        (units / hook).write_text(before.replace('--isolate', '--run'))
        with self.assertRaisesRegex(RuntimeError, 'isolation'):
            CHECK['check_backups'](self.work)
        (units / hook).write_text(before)
        source = helper.read_text()
        helper.write_text('def filter_snapshot(folder): pass')
        with self.assertRaisesRegex(RuntimeError, 'retained disposable data'):
            CHECK['check_backups'](self.work)
        helper.write_text(source + '\n_original = filter_snapshot\ndef filter_snapshot(folder):\n'
                          '    _original(folder)\n    (folder / "person/Documents/report").write_text("lost")\n')
        with self.assertRaisesRegex(RuntimeError, 'lost personal data'):
            CHECK['check_backups'](self.work)

    def stage_boot(self):
        helper = self.share / 'monet/monet_runtime/secure_boot.py'
        helper.parent.mkdir(parents=True)
        helper.write_bytes((ROOT / 'linux/share/monet/monet_runtime/secure_boot.py').read_bytes())
        key = self.work / 'etc/pki/akmods/certs/akmods-ublue.der'
        key.parent.mkdir(parents=True)
        key.write_bytes(b'fixture')
        binaries = self.work / 'usr/bin'
        binaries.mkdir()
        for tool in ('fwupdmgr', 'mokutil', 'sbverify', 'efibootmgr'):
            (binaries / tool).touch(mode=0o755)
        kernel = self.work / 'usr/lib/modules/fixture/vmlinuz'
        kernel.parent.mkdir(parents=True)
        kernel.write_bytes(b'kernel')
        kernel.with_name('initramfs.img').write_bytes(b'initramfs')
        self.help_text = 'get-bios-settings\nset-bios-setting\n--json\n--no-reboot-check\n--no-authenticate'
        self.help_command = self.enterContext(patch('subprocess.check_output', return_value=self.help_text))
        return binaries, key, kernel

    def test_secure_boot_dependencies_are_checked_without_reading_or_writing_firmware(self):
        binaries, key, kernel = self.stage_boot()
        with patch('subprocess.run') as verify:
            CHECK['check_secure_boot'](self.work)
            verify.assert_called_once_with([binaries / 'sbverify', '--cert', '/dev/stdin', kernel],
                input=ssl.DER_cert_to_PEM_cert(key.read_bytes()).encode('ascii'), check=True, timeout=15)
            self.help_command.return_value = self.help_text.replace('--no-authenticate', '')
            with self.assertRaisesRegex(RuntimeError, '--no-authenticate'):
                CHECK['check_secure_boot'](self.work)
            self.help_command.return_value = self.help_text
            (binaries / 'sbverify').chmod(0o644)
            with self.assertRaisesRegex(RuntimeError, 'sbverify'):
                CHECK['check_secure_boot'](self.work)
            (binaries / 'sbverify').chmod(0o755)
            key.write_bytes(b'')
            with self.assertRaisesRegex(RuntimeError, 'kernel key'):
                CHECK['check_secure_boot'](self.work)
            for call in self.help_command.call_args_list:
                self.assertEqual(call.args[0], [binaries / 'fwupdmgr', '--help'])
            verify.assert_called_once()

    def test_missing_ambiguous_or_untrusted_packaged_kernel_stops_build(self):
        _, _, kernel = self.stage_boot()
        with patch('subprocess.run', side_effect=subprocess.CalledProcessError(1, 'sbverify')) as verify:
            with self.assertRaises(subprocess.CalledProcessError):
                CHECK['check_secure_boot'](self.work)
            kernel.with_name('initramfs.img').write_bytes(b'')
            with self.assertRaisesRegex(RuntimeError, 'initramfs'):
                CHECK['check_secure_boot'](self.work)
            other = kernel.parent.parent / 'other/vmlinuz'
            other.parent.mkdir()
            other.touch()
            with self.assertRaisesRegex(RuntimeError, 'exactly one'):
                CHECK['check_secure_boot'](self.work)
            kernel.unlink()
            other.unlink()
            with self.assertRaisesRegex(RuntimeError, 'exactly one'):
                CHECK['check_secure_boot'](self.work)
            verify.assert_called_once()

    def test_nvidia_image_needs_matching_signed_modules_even_when_the_kernel_is_valid(self):
        binaries, _, kernel = self.stage_boot()
        (binaries / 'nvidia-smi').touch()
        folder = kernel.parent / 'extra/nvidia'
        folder.mkdir(parents=True)
        with patch('subprocess.run') as run:
            with self.assertRaisesRegex(RuntimeError, 'nvidia'):
                CHECK['check_secure_boot'](self.work)
            for name in ('nvidia', 'nvidia-drm', 'nvidia-modeset', 'nvidia-uvm', 'nvidia-peermem'):
                (folder / (name + '.ko.xz')).touch()
            self.help_command.side_effect = lambda cmd, **kw: (
                self.help_text if cmd[1] == '--help' else 'different-kernel SMP')
            with self.assertRaisesRegex(RuntimeError, 'kernel version'):
                CHECK['check_secure_boot'](self.work)
            self.help_command.side_effect = lambda cmd, **kw: (
                self.help_text if cmd[1] == '--help' else 'fixture SMP')
            CHECK['check_secure_boot'](self.work)
            commands = [call.args[0] for call in run.call_args_list if 'cms' in call.args[0]]
            self.assertEqual(len(commands), 5)
            for cmd in commands:
                self.assertIn('-verify', cmd)
                self.assertIn('-nointern', cmd)
                self.assertIn('-content', cmd)
                self.assertEqual(cmd[cmd.index('-certfile') + 1], cmd[cmd.index('-CAfile') + 1])
            def reject(cmd, **kwargs):
                if 'cms' in cmd:
                    self.assertTrue(kwargs['check'])
                    raise subprocess.CalledProcessError(1, cmd)
            run.side_effect = reject
            with self.assertRaises(subprocess.CalledProcessError):
                CHECK['check_secure_boot'](self.work)
            (folder / 'nvidia-drm.ko.zst').touch()
            with self.assertRaisesRegex(RuntimeError, 'nvidia-drm'):
                CHECK['check_secure_boot'](self.work)
