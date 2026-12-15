"""Publishing a prepared beta refuses incomplete or mismatched qualification."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('prepared_beta', ROOT / 'tools/publish-prepared-beta.py')
p = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(p)


class Qualification(unittest.TestCase):
    def setUp(self):
        source = 'a' * 40
        version = (ROOT / 'VERSION').read_text().strip()
        tag = f'v{version}-beta.5'
        images = {'nvidia': 'sha256:' + 'b' * 64, 'amd': 'sha256:' + 'c' * 64}
        sums = ''.join('d' * 64 + f'  Monet-{version}-{suffix}\n' for suffix in p.release_images.DOWNLOADS)
        assets = [dict(name=f'Monet-{version}-{suffix}', size=20, state='uploaded', digest='sha256:' + 'd' * 64)
                  for suffix in p.release_images.DOWNLOADS]
        assets.append(dict(name='SHA256SUMS.txt', size=len(sums), state='uploaded',
                           digest='sha256:' + hashlib.sha256(sums.encode()).hexdigest()))
        self.args = dict(version=version, source=source, run_id=123,
                         run=dict(id=123, head_sha=source, event='workflow_dispatch', conclusion='success', path='.github/workflows/build.yml'),
                         prepared=dict(commit=source, version=version, run='123', published=False, number=5, images=images),
                         release=dict(tag_name=tag, target_commitish=source, prerelease=True, draft=True, assets=assets),
                         tag_commit=source, sums=sums,
                         qualification=dict(ready=True, pending=[], sourceCommit=source, run=123,
                                            tag=tag, images=images))

    def test_exact_candidate_and_publication_retry_are_accepted(self):
        self.assertEqual(p.validate(**self.args), (5, self.args['prepared']['images']))
        self.args['release']['draft'] = False
        self.assertEqual(p.validate(**self.args)[0], 5)

    def test_failed_or_unrelated_workflow_cannot_publish(self):
        for key, value in [('head_sha', 'e' * 40), ('id', 124), ('conclusion', 'failure'),
                           ('event', 'pull_request'), ('path', '.github/workflows/image.yml')]:
            args = copy.deepcopy(self.args); args['run'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                p.validate(**args)

    def test_stale_or_partial_qualification_cannot_publish(self):
        for key, value in [('ready', False), ('pending', ['VM checks']), ('sourceCommit', 'e' * 40),
                           ('run', 124), ('tag', f"v{self.args['version']}-beta.4"), ('images', {'amd': 'sha256:' + 'f' * 64})]:
            args = copy.deepcopy(self.args); args['qualification'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                p.validate(**args)

    def test_prepared_identity_and_immutable_tag_must_match(self):
        for key, value in [('commit', 'e' * 40), ('version', '0.9.9-1'), ('run', '124'),
                           ('published', True), ('number', True), ('images', {})]:
            args = copy.deepcopy(self.args); args['prepared'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                p.validate(**args)
        self.args['tag_commit'] = 'f' * 40
        with self.assertRaises(ValueError):
            p.validate(**self.args)

    def test_changed_release_or_download_is_rejected(self):
        for key, value in [('prerelease', False), ('target_commitish', 'main'), ('tag_name', 'v' + self.args['version'])]:
            args = copy.deepcopy(self.args); args['release'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                p.validate(**args)
        for key, value in [('size', 0), ('state', 'new'), ('digest', 'sha256:' + 'f' * 64)]:
            args = copy.deepcopy(self.args); args['release']['assets'][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                p.validate(**args)
        self.args['release']['assets'].pop()
        with self.assertRaises(ValueError):
            p.validate(**self.args)

    def test_missing_extra_or_duplicate_checksums_are_rejected(self):
        sums = self.args['sums']
        for invalid in (sums.split('\n', 1)[1], sums + sums.splitlines()[0] + '\n', sums + 'e' * 64 + '  extra.iso\n'):
            with self.subTest(sums=invalid), self.assertRaises(ValueError):
                p.validate(**dict(self.args, sums=invalid))

    def test_signature_failure_is_not_cached(self):
        registry = p.VerifiedRegistry('/unused')
        with patch.object(p.betas.Registry, 'verify', side_effect=[RuntimeError('bad signature'), None]) as verify:
            with self.assertRaises(RuntimeError):
                registry.verify('image@digest')
            registry.verify('image@digest')
            registry.verify('image@digest')
            self.assertEqual(verify.call_count, 2)

    def test_artifact_layout_and_signature_failure_keep_draft_unpublished(self):
        qualification = json.dumps(self.args['qualification']).encode()
        release = copy.deepcopy(self.args['release'])
        release['assets'].append(dict(name='qualification.json', id=456, size=len(qualification), state='uploaded'))
        responses = {'actions/runs/123': self.args['run'], 'releases?per_page=100': [release],
                     'git/ref/tags/' + self.args['release']['tag_name']: dict(object=dict(type='commit', sha=self.args['source']))}
        writes = []

        def read(command, **kwargs):
            path = command[2].removeprefix('repos/JonathanWenell/Monet/')
            return qualification if path == 'releases/assets/456' else json.dumps(responses[path]).encode()

        def execute(command, **kwargs):
            if command[:3] == ['gh', 'run', 'download']:
                folder = Path(command[command.index('--dir') + 1])
                (folder / 'dist').mkdir()
                (folder / 'prepared-beta.json').write_text(json.dumps(self.args['prepared']))
                (folder / 'dist/SHA256SUMS.txt').write_text(self.args['sums'])
            else:
                writes.append(command)
            return subprocess.CompletedProcess(command, 0)

        registry = MagicMock()
        registry.digest.side_effect = lambda image: self.args['prepared']['images']['amd' if 'monet-amd:' in image else 'nvidia']
        registry.verify.side_effect = RuntimeError('invalid signature')
        with patch.dict(os.environ, GITHUB_SHA=self.args['source'], GITHUB_REPOSITORY='JonathanWenell/Monet'), \
                patch.object(sys, 'argv', ['publish-prepared-beta', '123', hashlib.sha256(qualification).hexdigest()]), \
                patch.object(p.subprocess, 'check_output', side_effect=read), \
                patch.object(p.subprocess, 'run', side_effect=execute), \
                patch.object(p.betas, 'published_releases', return_value=set()), \
                patch.object(p, 'VerifiedRegistry', return_value=registry), \
                patch.object(p.betas, 'publish') as publish:
            with self.assertRaisesRegex(RuntimeError, 'invalid signature'):
                p.main()
            self.assertEqual(writes, [])
            publish.assert_not_called()


if __name__ == '__main__':
    unittest.main()
