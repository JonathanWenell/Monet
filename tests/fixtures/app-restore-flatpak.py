"""Real Flatpak recovery: missing refs, offline HTTP, cancelled downloads and retry."""
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.test import private_session


@contextmanager
def repository(path):
    mode = {'value': 'online'}
    downloading, release = threading.Event(), threading.Event()
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self):
            if mode['value'] == 'offline':
                self.send_error(503, 'Fixture repository offline')
                return
            if mode['value'] == 'slow' and self.path.endswith('.filez'):
                downloading.set()
                if not release.wait(30):
                    self.send_error(504, 'Fixture download timed out')
                    return
            try: super().do_GET()
            except (BrokenPipeError, ConnectionResetError): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(path)))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try: yield f'http://127.0.0.1:{server.server_port}', mode, downloading, release
    finally:
        release.set(); server.shutdown(); server.server_close(); thread.join(timeout=5)


with private_session() as env, tempfile.TemporaryDirectory(prefix='monet-app-restore-') as directory:
    root = Path(directory)
    env['PYTHONPATH'] = str(ROOT / 'linux/share/monet')
    env['RESTORE_FIXTURE_ROOT'] = str(root)
    def command(*args):
        result = subprocess.run(args, env=env, text=True, capture_output=True, timeout=90)
        if result.returncode:
            raise RuntimeError(result.stdout[-2000:] + result.stderr[-3000:])
        return result.stdout

    def export(name, payload=False):
        build = root / name
        (build / 'files/bin').mkdir(parents=True)
        (build / 'metadata').write_text('[Application]\nname=org.monet.' + name + '\nruntime=org.freedesktop.Platform/x86_64/25.08\nsdk=org.freedesktop.Platform/x86_64/25.08\ncommand=fixture\n')
        launcher = build / 'files/bin/fixture'
        launcher.write_text('#!/bin/sh\necho restored\n'); launcher.chmod(0o755)
        if payload: (build / 'files/payload').write_bytes(os.urandom(2 * 1024 * 1024))
        command('flatpak', 'build-finish', str(build))
        command('flatpak', 'build-export', '--disable-sandbox', str(root / 'repo'), str(build))

    script = root / 'fixture.py'
    script.write_text('''
import json, os, sys, time
from pathlib import Path
from monet_runtime import app_restore, guided_restore, control_jobs
root = Path(os.environ['RESTORE_FIXTURE_ROOT'])
jobs = control_jobs.Jobs('restore')
def wait():
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        status = jobs.status()
        if status['state'] not in ('running', 'starting'): return status
        time.sleep(.1)
    jobs.cancel()
    raise AssertionError('worker did not finish')
mode = sys.argv[1]
if mode in ('first', 'network'):
    source = root / ('backup-' + mode)
    path = source / guided_restore.APP_LIST
    path.parent.mkdir(parents=True)
    names = ('RestoreOne', 'RestoreTwo') if mode == 'first' else ('RestoreThree',)
    path.write_text(json.dumps(dict(format=2, apps=[dict(id='org.monet.' + name, name=name,
        installation='user', origin='restore-fixture', branch='master', arch='x86_64') for name in names])))
    preview = guided_restore.preview(source, jobs)
    assert len(preview['apps']) == len(names), preview
    jobs.start(app_restore.prepare(jobs, preview['token'], ','.join(str(i) for i in range(len(names)))))
    status = wait()
elif mode in ('retry', 'retry-background'):
    request = app_restore.retry(jobs, jobs.status()['id'])
    assert len(request['apps']) == 1, request
    status = jobs.start(request)
    if mode == 'retry': status = wait()
elif mode == 'cancel':
    jobs.cancel()
    status = wait()
else: raise AssertionError(mode)
print(json.dumps(status))
''')
    def phase(name): return json.loads(command(sys.executable, str(script), name))

    export('RestoreOne')
    with repository(root / 'repo') as (url, mode, downloading, release):
        command('flatpak', 'remote-add', '--user', '--no-gpg-verify', 'restore-fixture', url)
        first = phase('first')
        assert first['state'] == 'partial' and first['completed'] == 1, first
        assert first['apps'][0]['state'] == 'installed', first
        export('RestoreTwo')
        # A new worker and a new process read the persisted failed job.
        last = phase('retry')
        assert last['state'] == 'done' and last['completed'] == 1, last
        export('RestoreThree', payload=True)
        mode['value'] = 'offline'
        offline = phase('network')
        assert offline['state'] == 'partial' and offline['completed'] == 0, offline
        assert offline['apps'][0]['state'] == 'failed' and offline['apps'][0]['message'], offline
        for name in ('RestoreOne', 'RestoreTwo'):
            assert command('flatpak', 'run', '--user', 'org.monet.' + name).strip() == 'restored'
        mode['value'] = 'slow'
        phase('retry-background')
        assert downloading.wait(15), 'Worker did not reach the deliberately stalled HTTP download'
        cancelled = phase('cancel')
        assert cancelled['state'] == 'cancelled' and cancelled['completed'] == 0, cancelled
        installed = command('flatpak', 'list', '--user', '--app', '--columns=application').splitlines()
        assert 'org.monet.RestoreThree' not in installed, installed
        mode['value'] = 'online'; release.set()
        retried = phase('retry')
        assert retried['state'] == 'done' and retried['completed'] == 1, retried
        for name in ('RestoreOne', 'RestoreTwo', 'RestoreThree'):
            assert command('flatpak', 'run', '--user', 'org.monet.' + name).strip() == 'restored'
        print(json.dumps(dict(ok=True, firstState=first['state'], finalState=retried['state'],
            completedAppsKept=True, retryAfterRestart=True, offlineSource=offline['state'],
            cancelledDownload=cancelled['state'], cancelledAppNotInstalled=True, appsLaunched=3,
            installation='disposable user installation with loopback HTTP repository')))
