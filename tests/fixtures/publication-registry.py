#!/usr/bin/env python3
"""Exercise publication retry with real skopeo transfers to a private HTTP registry.

Uses tiny unsigned OCI fixtures and loopback only. This tests interrupted manifest
writes and retry, not production signing or GitHub availability. No public tags,
containers, credentials or user configuration are changed. Requires skopeo.
"""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import threading
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('release_images', ROOT / 'tools/release-images.py')
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


def encoded(value):
    return json.dumps(value, separators=(',', ':')).encode()


def digest(value):
    return 'sha256:' + hashlib.sha256(value).hexdigest()


class Registry(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *_):
        pass

    def reply(self, status, data=b'', **headers):
        self.send_response(status)
        self.send_header('Docker-Distribution-Api-Version', 'registry/2.0')
        self.send_header('Content-Length', str(len(data)))
        for key, value in headers.items():
            self.send_header(key.replace('_', '-'), value)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == '/v2/':
            return self.reply(200, b'{}', Content_Type='application/json')
        for category, values in [('manifests', self.server.manifests), ('blobs', self.server.blobs)]:
            if '/' + category + '/' not in path:
                continue
            repo, key = path.removeprefix('/v2/').split('/' + category + '/', 1)
            data = values.get((repo, key))
            if data is not None:
                mime = 'application/vnd.oci.image.manifest.v1+json' if category == 'manifests' else 'application/octet-stream'
                return self.reply(200, data, Content_Type=mime, Docker_Content_Digest=digest(data))
        self.reply(404, encoded({'errors': [{'code': 'MANIFEST_UNKNOWN', 'message': 'manifest unknown'}]}), Content_Type='application/json')

    do_HEAD = do_GET

    def do_POST(self):
        path = urlsplit(self.path).path
        if not path.startswith('/v2/') or not path.endswith('/blobs/uploads/'):
            return self.reply(404)
        self.rfile.read(int(self.headers.get('Content-Length', 0)))
        self.reply(202, Location=path + 'fixture', Docker_Upload_UUID='fixture', Range='0-0')

    def do_PATCH(self):
        path = urlsplit(self.path).path
        self.server.uploads[path] = self.server.uploads.get(path, b'') + self.rfile.read(int(self.headers.get('Content-Length', 0)))
        self.reply(202, Location=path, Docker_Upload_UUID='fixture', Range='0-' + str(max(0, len(self.server.uploads[path]) - 1)))

    def do_PUT(self):
        url = urlsplit(self.path)
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        if '/blobs/uploads/' in url.path:
            repo = url.path.removeprefix('/v2/').split('/blobs/uploads/', 1)[0]
            body = self.server.uploads.pop(url.path, b'') + body
            sha = parse_qs(url.query)['digest'][0]
            assert digest(body) == sha
            self.server.blobs[repo, sha] = body
            return self.reply(201, Location='/v2/' + repo + '/blobs/' + sha, Docker_Content_Digest=sha)
        if '/manifests/' in url.path:
            repo, tag = url.path.removeprefix('/v2/').split('/manifests/', 1)
            if (repo, tag) == self.server.fail_target:
                self.server.failures += 1
                return self.reply(503, encoded({'errors': [{'code': 'UNAVAILABLE', 'message': 'Injected publication outage'}]}), Content_Type='application/json')
            self.server.manifests[repo, tag] = body
            self.server.manifests[repo, digest(body)] = body
            self.server.writes.append((repo, tag))
            return self.reply(201, Location=url.path, Docker_Content_Digest=digest(body))
        self.reply(404)


def main(output):
    server = ThreadingHTTPServer(('127.0.0.1', 0), Registry)
    server.daemon_threads = True
    server.manifests, server.blobs, server.uploads = {}, {}, {}
    server.writes, server.failures, server.fail_target = [], 0, None
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    prefix = '127.0.0.1:' + str(server.server_port)
    repositories = tuple(prefix + '/' + repo for repo in ('nvidia', 'amd'))
    release.REPOSITORIES = repositories
    # Production signatures remain covered by separate signed-image checks.
    # The fixture accepts only its own loopback transport and unsigned tiny data.
    def run(command, **kwargs):
        assert command[0] == 'skopeo'
        for value in command:
            if value.startswith('docker://'):
                assert value.startswith('docker://' + prefix + '/')
        command = list(command)
        action = 'copy' if 'copy' in command else 'inspect'
        index = command.index(action) + 1
        command[index:index] = (['--src-tls-verify=false', '--dest-tls-verify=false']
                                if action == 'copy' else ['--tls-verify=false'])
        kwargs.setdefault('timeout', 30)
        return subprocess.run(command, **kwargs)

    def seed(repo, tag, label):
        config = encoded(dict(architecture='amd64', os='linux', config={'Labels': {'fixture': label}}, rootfs={'type': 'layers', 'diff_ids': []}))
        manifest = encoded(dict(schemaVersion=2, mediaType='application/vnd.oci.image.manifest.v1+json',
                                config=dict(mediaType='application/vnd.oci.image.config.v1+json', digest=digest(config), size=len(config)), layers=[]))
        server.blobs[repo, digest(config)] = config
        server.manifests[repo, tag] = server.manifests[repo, digest(manifest)] = manifest
        return digest(manifest)

    try:
        old = [seed(repo, 'latest', 'old-' + repo) for repo in ('nvidia', 'amd')]
        new = [seed(repo, 'candidate', 'new-' + repo) for repo in ('nvidia', 'amd')]
        with tempfile.TemporaryDirectory(prefix='monet-publication-registry-') as tmp:
            registry = release.betas.Registry(Path(tmp), run=run, repositories=())
            checks = []
            def no_release(_):
                raise RuntimeError('No complete public release')
            try:
                release.promote('0.9.9-2', new, 'rolling', registry, no_release)
                raise AssertionError('An unpublished release moved the channels')
            except RuntimeError as error:
                assert str(error) == 'No complete public release'
            assert not server.writes
            checks.append('Missing release leaves both real registry tags unchanged')
            release.promote('0.9.9-2', new, 'versions', registry, candidate_check=lambda _: None)
            assert [registry.digest(repo + ':latest') for repo in repositories] == old
            checks.append('Version tags are staged without advancing either rolling tag')
            before = list(server.writes)
            server.fail_target = ('amd', 'latest')
            try:
                release.promote('0.9.9-2', new, 'rolling', registry, release_check=lambda _: None)
                raise AssertionError('Injected transfer failure was ignored')
            except subprocess.CalledProcessError:
                pass
            assert server.failures > 0
            assert [registry.digest(repo + ':latest') for repo in repositories] == [new[0], old[1]]
            checks.append('Real second-tag HTTP failure leaves the first verified tag advanced and the second unchanged')
            server.fail_target = None
            release.promote('0.9.9-2', new, 'rolling', registry, release_check=lambda _: None)
            assert [registry.digest(repo + ':latest') for repo in repositories] == new
            assert server.writes[len(before):] == [('nvidia', 'latest'), ('amd', 'latest')]
            checks.append('Retry repairs the second tag without replacing the first')
            before = list(server.writes)
            release.promote('0.9.9-2', new, 'rolling', registry, release_check=lambda _: None)
            release.promote('0.9.9-2', new, 'versions', registry, candidate_check=lambda _: None)
            assert server.writes == before
            checks.append('Repeated publication does not rewrite either version or rolling tag')
            result = dict(ok=True, checks=checks, realSkopeoTransfers=True, privateLoopbackRegistry=True,
                          productionSignaturesTested=False, publicChannelsTouched=False,
                          injectedFailures=server.failures, writes=server.writes)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(result, indent=2) + '\n')
            print(json.dumps(result, indent=2))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    main(parser.parse_args().output)
