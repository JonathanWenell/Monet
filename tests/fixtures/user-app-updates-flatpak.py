"""Exercise the installed updater code against a tiny private Flatpak repository.

Only the system updater and sleep inhibitor are replaced. Personal app checks,
downloads, deployment, runtime updates and permissions use real Flatpak.
"""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.test import private_session

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--binary', type=Path, required=True)
parser.add_argument('--baseline', type=Path)
parser.add_argument('--output', type=Path)
args = parser.parse_args()
binary = args.binary.resolve()
assert os.geteuid() != 0, 'Use an ordinary account for this fixture'
assert binary.is_file()
APP, RUNTIME = 'org.monet.UpdateFixture', 'org.monet.UpdatePlatform'

with private_session() as env, tempfile.TemporaryDirectory(prefix='monet-user-update-') as folder:
    root = Path(folder)
    repo = root / 'repo'
    env.update(FLATPAK_USER_DIR=str(root / 'flatpak-user'), FLATPAK_SYSTEM_DIR=str(root / 'flatpak-system'),
               FLATPAK_CONFIG_DIR=str(root / 'flatpak-config'))
    # Ubuntu's Flatpak also probes AccountsService during app installation.
    # Give it the empty private bus, never the host's system bus. A missing
    # optional service is valid; an unreachable bus is a fatal transport error.
    env['DBUS_SYSTEM_BUS_ADDRESS'] = env['DBUS_SESSION_BUS_ADDRESS']
    for key in ('FLATPAK_USER_DIR', 'FLATPAK_SYSTEM_DIR', 'FLATPAK_CONFIG_DIR'):
        Path(env[key]).mkdir()
    helpers = root / 'bin'; helpers.mkdir()
    for name, script in {
        'pkexec': '#!/bin/sh\ncase "$*" in *--check*) echo \'{"system":false,"apps":0,"version":null}\';; *) echo "Monet and system apps are up to date.";; esac\n',
        'systemd-inhibit': '#!/bin/sh\nwhile [ "$1" != -- ]; do shift; done\nshift\nexec "$@"\n',
    }.items():
        p = helpers / name; p.write_text(script); p.chmod(0o700)
    env['PATH'] = str(helpers) + os.pathsep + os.environ['PATH']
    flatpak = shutil.which('flatpak')
    assert flatpak

    def call(*command, success=True):
        result = subprocess.run([str(x) for x in command], env=env, capture_output=True, text=True, timeout=90)
        if success and result.returncode:
            raise AssertionError((command, result.returncode, result.stdout[-1500:], result.stderr[-2500:]))
        return result

    def export(runtime=False, version='one'):
        build = root / ('runtime-build' if runtime else 'app-build')
        payload = build / ('usr' if runtime else 'files')
        (payload / 'bin').mkdir(parents=True, exist_ok=True)
        (build / 'files').mkdir(exist_ok=True)
        if not (build / 'metadata').exists():
            (build / 'metadata').write_text(
                f'[Runtime]\nname={RUNTIME}\nruntime={RUNTIME}/x86_64/master\nsdk={RUNTIME}/x86_64/master\n' if runtime else
                f'[Application]\nname={APP}\nruntime={RUNTIME}/x86_64/master\nsdk={RUNTIME}/x86_64/master\ncommand=fixture\n')
            if not runtime:
                (payload / 'bin/fixture').write_text('#!/bin/sh\nexit 0\n')
                (payload / 'bin/fixture').chmod(0o755)
                call(flatpak, 'build-finish', '--share=network', build)
        (payload / 'version').write_text(version)
        call(flatpak, 'build-export', '--disable-sandbox', *(['--runtime'] if runtime else []), repo, build)

    mode = {'offline': False}
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self):
            if mode['offline']: self.send_error(503, 'Private fixture offline')
            else: super().do_GET()
    export(True); export()
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(repo)))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        call(flatpak, 'remote-add', '--user', '--no-gpg-verify', 'monet-fixture', f'http://127.0.0.1:{server.server_port}')
        call(flatpak, 'install', '--user', '-y', '--noninteractive', 'monet-fixture', APP)
        call(flatpak, 'override', '--user', '--unshare=network', APP)
        sentinel = Path(env['HOME']) / '.var/app' / APP / 'data/keep.txt'
        sentinel.parent.mkdir(parents=True); sentinel.write_text('personal data stays')
        old = call(flatpak, 'info', '--user', '--show-commit', APP).stdout.strip()
        export(version='two')
        baseline_missed = None
        if args.baseline:
            baseline = json.loads(call(args.baseline.resolve(), 'update', '--check', '--json').stdout)
            baseline_missed = baseline['apps'] == 0
            assert baseline_missed, baseline
        offered = json.loads(call(binary, 'update', '--check', '--json').stdout)
        assert offered['apps'] >= 1 and offered['userApps'] >= 1 and not offered['system'], offered
        mode['offline'] = True
        failed = call(binary, 'update', success=False)
        assert failed.returncode != 0 and 'personal apps' in failed.stderr, failed
        assert call(flatpak, 'info', '--user', '--show-commit', APP).stdout.strip() == old
        mode['offline'] = False
        call(binary, 'update')
        new = call(flatpak, 'info', '--user', '--show-commit', APP).stdout.strip()
        assert new != old
        location = Path(call(flatpak, 'info', '--user', '--show-location', APP).stdout.strip())
        assert (location / 'files/version').read_text() == 'two'
        assert sentinel.read_text() == 'personal data stays'
        assert '!network' in call(flatpak, 'override', '--user', '--show', APP).stdout
        old_runtime = call(flatpak, 'info', '--user', '--show-commit', RUNTIME).stdout.strip()
        export(runtime=True, version='two')
        runtime_offer = json.loads(call(binary, 'update', '--check', '--json').stdout)
        assert runtime_offer['userApps'] >= 1, runtime_offer
        call(binary, 'update', '--user-apps')
        assert call(flatpak, 'info', '--user', '--show-commit', RUNTIME).stdout.strip() != old_runtime
        final = json.loads(call(binary, 'update', '--check', '--json').stdout)
        assert final['apps'] == 0 and final['userApps'] == 0
        result = dict(ok=True,uid=os.geteuid(),baselineMissedPersonalUpdate=baseline_missed,
                      realFlatpak=True,personalAppUpdated=True,runtimeUpdated=True,offlineFailurePreservedApp=True,
                      retrySucceeded=True,permissionsPreserved=True,personalFilesPreserved=True,
                      finalCheckCurrent=True,scope='Private user installation; fake system updater and sleep inhibitor.')
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2)+'\n')
        print(json.dumps(result, indent=2))
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)
