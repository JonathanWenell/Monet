"""A same-version refresh is deliberate, complete, and recoverable."""
import copy
import hashlib
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('refresh_images', ROOT / 'tools/publish-refreshed-images.py')
refresh = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(refresh)


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.source = 'a' * 40
        self.images = {'nvidia': 'sha256:' + 'b' * 64, 'amd': 'sha256:' + 'c' * 64}
        self.old = {'nvidia': 'sha256:' + 'd' * 64, 'amd': 'sha256:' + 'e' * 64}
        self.archive = '0.9.9-2-before-' + 'f' * 12
        names = ['Monet-0.9.9-2-' + suffix for suffix in refresh.release_images.DOWNLOADS]
        assets = {name: {'size': 42, 'sha256': '1' * 64} for name in names}
        sums = ''.join('1' * 64 + '  ' + name + '\n' for name in names)
        published = [dict(name=name, state='uploaded', size=42, digest='sha256:' + '1' * 64) for name in names]
        published.append(dict(name='SHA256SUMS.txt', state='uploaded', size=len(sums),
                              digest='sha256:' + hashlib.sha256(sums.encode()).hexdigest()))
        self.args = ['0.9.9-2', 123,
                     dict(id=123, head_sha=self.source, event='workflow_dispatch', conclusion='success', path='.github/workflows/build.yml'),
                     dict(commit=self.source, version='0.9.9-2', run='123', published=False, images=self.images, assets=assets),
                     dict(tag_name='v0.9.9-2', target_commitish=self.source, draft=False, prerelease=False, assets=published),
                     self.source, sums,
                     dict(ready=True, pending=[], sourceCommit=self.source, previousSource='f' * 40,
                          previousImages=self.old, run=123, images=self.images, tag='v0.9.9-2')]

    def test_exact_completed_refresh_is_accepted(self):
        self.assertEqual(refresh.validate(*self.args), (self.images, self.old, self.archive))

    def test_partial_or_mismatched_release_is_rejected(self):
        for index, key, value in [(2, 'head_sha', '9' * 40), (2, 'conclusion', 'failure'),
                                  (2, 'event', 'pull_request'), (3, 'published', True),
                                  (3, 'run', '122'), (3, 'images', {}), (4, 'draft', True),
                                  (4, 'prerelease', True), (4, 'target_commitish', '9' * 40),
                                  (7, 'ready', False), (7, 'pending', ['VM']),
                                  (7, 'previousImages', {}), (7, 'previousSource', self.source)]:
            args = copy.deepcopy(self.args)
            args[index][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                refresh.validate(*args)
        for key, value in [('size', 41), ('digest', 'sha256:' + '2' * 64), ('state', 'new')]:
            args = copy.deepcopy(self.args)
            args[4]['assets'][0][key] = value
            with self.subTest(asset=key), self.assertRaises(ValueError):
                refresh.validate(*args)
        args = copy.deepcopy(self.args)
        args[6] += args[6].splitlines()[0] + '\n'
        with self.assertRaises(ValueError):
            refresh.validate(*args)

    def registry(self, failure=None):
        owner = self
        class Registry:
            def __init__(self):
                self.tags = {repo + ':' + tag: owner.old[kind]
                             for kind, repo in zip(('nvidia', 'amd'), refresh.release_images.REPOSITORIES)
                             for tag in ('0.9.9-2', 'latest')}
                self.writes = []
                self.verified = []
            def digest(self, target):
                return self.tags.get(target)
            def verify(self, source):
                self.verified.append(source)
            def copy(self, source, target):
                if failure is not None and len(self.writes) == failure:
                    raise RuntimeError('interrupted')
                self.tags[target] = source.split('@')[1]
                self.writes.append(target)
        return Registry()

    def publish(self, registry, check=lambda: None):
        refresh.promote('0.9.9-2', self.images, self.old, self.archive, registry, check)

    def test_old_images_are_preserved_before_any_public_channel_moves(self):
        registry = self.registry()
        self.publish(registry)
        self.assertEqual(len(registry.verified), 2)
        self.assertTrue(all(name.endswith(':' + self.archive) for name in registry.writes[:2]))
        self.assertTrue(all(name.endswith(':latest') for name in registry.writes[-2:]))
        writes = list(registry.writes)
        self.publish(registry)
        self.assertEqual(registry.writes, writes)

    def test_each_interrupted_copy_can_resume_without_losing_previous_images(self):
        for interruption in range(6):
            broken = self.registry(interruption)
            with self.subTest(interruption=interruption), self.assertRaisesRegex(RuntimeError, 'interrupted'):
                self.publish(broken)
            retry = self.registry()
            retry.tags.update(broken.tags)
            self.publish(retry)
            for kind, repo in zip(('nvidia', 'amd'), refresh.release_images.REPOSITORIES):
                self.assertEqual(retry.tags[repo + ':latest'], self.images[kind])
                self.assertEqual(retry.tags[repo + ':0.9.9-2'], self.images[kind])
                self.assertEqual(retry.tags[repo + ':' + self.archive], self.old[kind])

    def test_stale_channel_or_failed_signature_never_promotes(self):
        registry = self.registry()
        registry.tags[refresh.release_images.REPOSITORIES[0] + ':latest'] = 'sha256:' + '0' * 64
        with self.assertRaisesRegex(RuntimeError, 'channel changed'):
            self.publish(registry)
        self.assertFalse(registry.writes)
        registry = self.registry()
        def fail(_):
            raise RuntimeError('signature rejected')
        registry.verify = fail
        with self.assertRaisesRegex(RuntimeError, 'signature rejected'):
            self.publish(registry)
        self.assertFalse(registry.writes)

    def test_release_is_rechecked_after_verification(self):
        registry = self.registry()
        def check():
            if registry.verified:
                raise RuntimeError('release changed')
        with self.assertRaisesRegex(RuntimeError, 'release changed'):
            self.publish(registry, check)
        self.assertFalse(registry.writes)


if __name__ == '__main__':
    unittest.main()
