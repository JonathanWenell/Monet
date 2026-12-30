#!/usr/bin/env python3
"""Check the installed desktop entry points in a disposable OS image."""
import base64
import configparser
import io
import json
import os
from pathlib import Path
import runpy
import shlex
import ssl
import subprocess
import tempfile
from zipfile import ZipFile


def check_office(share, work):
    def desktop(name):
        entry = configparser.ConfigParser(interpolation=None)
        entry.read(share / 'applications' / name, encoding='utf-8')
        return entry['Desktop Entry']

    office = desktop('monet-office.desktop')
    viewer = shlex.split(office['Exec'])
    if viewer != ['/usr/bin/monet-files', 'office', '%f']:
        raise RuntimeError(f'Unexpected Office fallback command: {viewer}')
    documents = set(office['MimeType'].split(';')) - {''}
    archives = set(desktop('monet-archive.desktop')['MimeType'].split(';'))
    for kind in ('presentationml.presentation', 'spreadsheetml.sheet', 'wordprocessingml.document'):
        if 'application/vnd.openxmlformats-officedocument.' + kind not in documents:
            raise RuntimeError(f'Missing Office file handler for {kind}')
    if documents & archives or 'application/zip' not in archives:
        raise RuntimeError('Office and archive file handlers overlap or ZIP is missing')

    # Run the actual launcher, including its substituted import path. The
    # second slide requires both the new worker argument and Office module.
    deck = work / 'Two slides.pptx'
    with ZipFile(deck, 'w') as package:
        package.writestr('ppt/presentation.xml',
            '<presentation xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sldIdLst><sldId r:id="a"/><sldId r:id="b"/></sldIdLst></presentation>')
        package.writestr('ppt/_rels/presentation.xml.rels',
            '<Relationships><Relationship Id="a" Target="slides/slide1.xml"/>'
            '<Relationship Id="b" Target="slides/slide2.xml"/></Relationships>')
        for number in (1, 2):
            package.writestr(f'ppt/slides/slide{number}.xml',
                f'<sld><spTree><sp><spPr/><txBody><p><r><t>Slide {number}</t></r></p></txBody></sp></spTree></sld>')
    images = set()
    for page in ('0', '1'):
        result = json.loads(subprocess.check_output([viewer[0], '--preview-data', deck, page], timeout=15))
        if result.get('slides') != 2 or result.get('kind') != 'image' or not result.get('image'):
            raise RuntimeError(f'Packaged Files could not preview slide {int(page) + 1}')
        images.add(result['image'])
    if len(images) != 2:
        raise RuntimeError('Packaged Files repeated the first slide')


def check_print_previews(share, work):
    """Check plate selection and geometry-only files through the installed launcher."""
    from PIL import Image

    entry = configparser.ConfigParser(interpolation=None)
    entry.read(share / 'thumbnailers/monet-print.thumbnailer', encoding='utf-8')
    handler = entry['Thumbnailer Entry']
    if (handler['TryExec'] != '/usr/bin/monet-files' or
            shlex.split(handler['Exec']) != ['/usr/bin/monet-files', 'thumbnail', '%i', '%o', '%s'] or
            not {'model/3mf', 'model/stl', 'text/x.gcode'} <= set(handler['MimeType'].split(';'))):
        raise RuntimeError('Invalid print thumbnailer registration')

    launcher = share.parent / 'bin/monet-files'
    project = work / 'Two plates.3mf'
    with ZipFile(project, 'w') as package:
        for plate, colour in [(10, 'blue'), (2, 'red')]:
            data = io.BytesIO()
            Image.new('RGB', (160, 80), colour).save(data, 'PNG')
            package.writestr(f'Metadata/plate_{plate}.png', data.getvalue())
    output = work / 'thumbnail.png'
    output.touch()
    subprocess.run([launcher, 'thumbnail', project, output, '96'], check=True, timeout=15)
    with Image.open(output) as image:
        if image.size != (96, 48) or image.getpixel((0, 0))[:3] != (255, 0, 0):
            raise RuntimeError('Packaged Files did not thumbnail the first print plate')
    result = json.loads(subprocess.check_output([launcher, '--preview-pages', project], input=b'1\n', timeout=15))
    if result.get('pages') != 2 or result.get('index') != 1 or result.get('kind') != 'image':
        raise RuntimeError('Packaged Files could not open the second print plate')
    with Image.open(io.BytesIO(base64.b64decode(result['image']))) as image:
        if image.getpixel((0, 0))[:3] != (0, 0, 255):
            raise RuntimeError('Packaged Files displayed the wrong print plate')

    # Neither file carries a cover. Exercise the mesh reader and renderer
    # independently of the embedded artwork path above.
    model = work / 'No cover.3mf'
    with ZipFile(model, 'w') as package:
        package.writestr('3D/3dmodel.model', '''<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
<resources><object id="1" type="model"><mesh><vertices>
<vertex x="0" y="0" z="0"/><vertex x="2" y="0" z="0"/><vertex x="0" y="1" z="0"/>
</vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh></object></resources>
<build><item objectid="1"/></build></model>''')
    stl = work / 'Triangle.stl'
    stl.write_text('solid test\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 2 0 0\n'
                   'vertex 0 1 0\nendloop\nendfacet\nendsolid test\n')
    previews = []
    for source in (model, stl):
        thumbnail = source.with_suffix('.png')
        thumbnail.touch()
        subprocess.run([launcher, 'thumbnail', source, thumbnail, '96'], check=True, timeout=15)
        with Image.open(thumbnail) as image:
            if image.size != (96, 96) or image.mode != 'RGBA' or image.getchannel('A').getextrema() != (0, 255):
                raise RuntimeError(f'Invalid geometry preview for {source.name}')
            previews.append(image.tobytes())
    if previews[0] != previews[1]:
        raise RuntimeError('Packaged 3MF and STL previews disagree on the same triangle')


def check_spotify(share):
    # A missing input here would only surface on first launch after an
    # update. Verify offline, with no user profile or installed Spotify.
    source = share / 'monet/spotify/source'
    builder = runpy.run_path(str(source / 'tools/prepare-spotify-theme.py'))
    if builder['source_revision']() != (source / 'revision').read_text().strip():
        raise RuntimeError('Spotify rebuild inputs do not match the shipped revision')


def check_backups(root):
    """Exercise the packaged cache filter without touching Home or real snapshots."""
    units = root / 'usr/lib/systemd'
    helper = root / 'usr/libexec/monet-keep'
    service = (units / 'system/monet-keep.service').read_text().splitlines()
    if not os.access(helper, os.X_OK) or 'ExecStart=/usr/libexec/monet-keep snap' not in service:
        raise RuntimeError('The hourly backup service must use the packaged Monet helper')
    job = runpy.run_path(str(helper))
    if not callable(job.get('filter_snapshot')):
        raise RuntimeError('The packaged hourly backup job lacks the cache filter')
    runtime = root / 'usr/share/monet/monet_runtime'
    hook = units / 'user/kde-baloo.service.d/monet-search.conf'
    before = [shlex.split(line.split('=', 1)[1]) for line in hook.read_text().splitlines()
              if line.startswith('ExecStartPre=')]
    if (['-/usr/bin/python3', '-I', '-B', '/usr/share/monet/monet_runtime/search_index.py', '--isolate']
            not in before or not callable(runpy.run_path(str(runtime / 'search_index.py')).get('isolate'))):
        raise RuntimeError('Missing search index isolation before Baloo starts')
    if not callable(runpy.run_path(str(runtime / 'backup_status.py')).get('cache_filtered')):
        raise RuntimeError('Missing backup coverage information for Settings')

    with tempfile.TemporaryDirectory(prefix='monet-backup-check-') as folder:
        draft = Path(folder)
        home = draft / 'person'
        disposable = ('.local/share/baloo/index', '.local/share/baloo/index-lock',
                      '.cache/download', '.var/app/demo/cache/temp', '.local/share/Trash/files/deleted')
        saved = ('Documents/report', '.var/app/demo/data/save', '.config/baloofilerc')
        for name in disposable + saved:
            path = home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
        job['filter_snapshot'](draft)
        if any((home / name).exists() for name in disposable):
            raise RuntimeError('The packaged backup job retained disposable data')
        if any((home / name).read_text() != name for name in saved):
            raise RuntimeError('The packaged backup job lost personal data')


def check_nvidia(root, modules, pem):
    """Verify the shipped driver offline, without loading it or probing a GPU."""
    folder = modules / 'extra/nvidia'
    if not (root / 'usr/bin/nvidia-smi').exists() and not folder.exists():
        return
    drivers = []
    for name in ('nvidia', 'nvidia-drm', 'nvidia-modeset', 'nvidia-uvm', 'nvidia-peermem'):
        candidates = list(folder.glob(name + '.ko*'))
        if not candidates and name == 'nvidia-peermem':
            continue  # Optional peer memory support.
        if len(candidates) != 1 or not candidates[0].is_file():
            raise RuntimeError(f'Expected one {name} module for {modules.name}')
        drivers.append(candidates[0])

    extract = root / 'usr/src/kernels' / modules.name / 'scripts/extract-module-sig.pl'
    with tempfile.TemporaryDirectory(prefix='monet-driver-check-') as directory:
        work = Path(directory)
        key, unpacked = work / 'key.pem', work / 'driver.ko'
        signature, content = work / 'signature', work / 'content'
        key.write_bytes(pem)
        for driver in drivers:
            version = subprocess.check_output(['modinfo', '-F', 'vermagic', driver], text=True, timeout=15)
            if version.split()[:1] != [modules.name]:
                raise RuntimeError(f'Wrong kernel version for {driver.name}')
            decoder = {'.xz': 'xz', '.zst': 'zstd', '.gz': 'gzip'}.get(driver.suffix)
            if decoder:
                with unpacked.open('wb') as stream:
                    subprocess.run([decoder, '-dc', '--', driver], stdout=stream, check=True, timeout=30)
            elif driver.suffix != '.ko':
                raise RuntimeError(f'Unknown kernel module format: {driver.name}')
            # Use the kernel's own extractor and limit eligible signers to the
            # same certificate used above the driver in the boot chain.
            for option, target in (('-s', signature), ('-0', content)):
                with target.open('wb') as stream:
                    subprocess.run([extract, option, unpacked if decoder else driver],
                                   stdout=stream, check=True, timeout=15)
            subprocess.run(['openssl', 'cms', '-verify', '-binary', '-inform', 'DER', '-in', signature,
                            '-content', content, '-nointern', '-certfile', key, '-CAfile', key,
                            '-no-CApath', '-no-CAstore', '-purpose', 'any', '-out', os.devnull],
                           check=True, timeout=15)


def check_secure_boot(root):
    """Verify the tools used by Security without a system bus or firmware access."""
    helper = runpy.run_path(str(root / 'usr/share/monet/monet_runtime/secure_boot.py'))
    key = root / 'etc/pki/akmods/certs/akmods-ublue.der'
    if not key.is_file() or not key.stat().st_size:
        raise RuntimeError('Missing Monet kernel key for Secure Boot')
    fwupd = root / helper['FWUPD'].lstrip('/')
    for tool in (fwupd, root / 'usr/bin/mokutil', root / 'usr/bin/sbverify', root / 'usr/bin/efibootmgr'):
        if not tool.is_file() or not os.access(tool, os.X_OK):
            raise RuntimeError(f'Missing executable for Secure Boot: {tool}')
    usage = subprocess.check_output([fwupd, '--help'], text=True, timeout=10,
                                    env=dict(os.environ, LC_ALL='C'))
    commands = {line.split()[0] for line in usage.splitlines() if line.strip()}
    for required in ('get-bios-settings', 'set-bios-setting', '--no-authenticate', '--no-reboot-check', '--json'):
        if required not in commands:
            raise RuntimeError(f'Packaged fwupdmgr lacks {required}')

    # Check the image's kernel, never the build host's uname or /boot.
    # finish-image.sh assembles one kernel and its corresponding initramfs.
    kernels = list((root / 'usr/lib/modules').glob('*/vmlinuz'))
    if len(kernels) != 1 or not kernels[0].is_file():
        raise RuntimeError('Expected exactly one packaged kernel for Secure Boot')
    kernel = kernels[0]
    initramfs = kernel.with_name('initramfs.img')
    if not initramfs.is_file() or not initramfs.stat().st_size:
        raise RuntimeError(f'Missing matching initramfs for {kernel.parent.name}')
    pem = ssl.DER_cert_to_PEM_cert(key.read_bytes()).encode('ascii')
    subprocess.run([root / 'usr/bin/sbverify', '--cert', '/dev/stdin', kernel],
                   input=pem, check=True, timeout=15)
    check_nvidia(root, kernel.parent, pem)


def main():
    share = Path('/usr/share')
    with tempfile.TemporaryDirectory(prefix='monet-desktop-check-') as directory:
        os.environ.update(HOME=directory, XDG_RUNTIME_DIR=directory, QT_QPA_PLATFORM='offscreen',
                          XDG_CACHE_HOME=directory + '/cache', PYTHONDONTWRITEBYTECODE='1')
        check_office(share, Path(directory))
        check_print_previews(share, Path(directory))
        check_spotify(share)
        check_backups(Path('/'))
        subprocess.run(['systemctl', '--root=/', 'is-enabled', '--quiet', 'monet-keep.timer'],
                       check=True, timeout=10)
        check_secure_boot(Path('/'))
        version = subprocess.check_output(['/usr/bin/monet', '--version'], text=True, timeout=10).split()[1]
        notes = json.loads(subprocess.check_output(['/usr/libexec/monet-quick', 'whats-new'], timeout=15))
        if notes.get('version') != version or not notes.get('items'):
            raise RuntimeError(f'Settings has no matching release notes for Monet {version}')
        for unit in ('monet-user-update.timer', 'monet-secure-boot-result.service'):
            subprocess.run(['systemctl', '--global', 'is-enabled', '--quiet', unit], check=True, timeout=10)
        print(f'Monet {version} desktop package passed its offline checks.')


if __name__ == '__main__':
    main()
