#!/usr/bin/env python3
"""Publish an already built beta only after its exact-source qualification.

Run through publish-qualified.yml on the candidate's commit. The preparation run,
draft downloads, git tag, signed images and pinned qualification receipt must all
agree. Publication retries repair the beta channels without rebuilding images or
replacing public downloads. The stable channel is never changed.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('release_images', ROOT / 'tools/release-images.py')
release_images = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release_images)
betas = release_images.betas


def validate(version, source, run_id, run, prepared, release, tag_commit, sums, qualification):
    """Reject stale, partial or mismatched evidence before any publication write."""
    if (run.get('id') != run_id or run.get('head_sha') != source
            or run.get('event') != 'workflow_dispatch' or run.get('conclusion') != 'success'
            or run.get('path') != '.github/workflows/build.yml'):
        raise ValueError('The preparation run is not a successful Build of this source')
    number = prepared.get('number')
    if (prepared.get('commit') != source or prepared.get('version') != version
            or str(prepared.get('run')) != str(run_id) or prepared.get('published') is not False
            or type(number) is not int or not 1 <= number <= 999999):
        raise ValueError('Prepared beta identity does not match the source and run')
    tag = f'v{version}-beta.{number}'
    images = prepared.get('images', {})
    if (set(images) != {'nvidia', 'amd'}
            or any(not re.fullmatch(r'sha256:[a-f0-9]{64}', str(v)) for v in images.values())):
        raise ValueError('Both exact image digests are required')
    if (release.get('tag_name') != tag or release.get('target_commitish') != source
            or release.get('prerelease') is not True or tag_commit != source):
        raise ValueError('The release and its immutable beta tag must identify this source')
    if (qualification.get('ready') is not True or qualification.get('pending') != []
            or qualification.get('sourceCommit') != source or qualification.get('run') != run_id
            or qualification.get('tag') != tag or qualification.get('images') != images):
        raise ValueError('Qualification is incomplete or belongs to a different candidate')
    checksums = {}
    for line in sums.splitlines():
        digest, name = line.split('  ', 1)
        if not re.fullmatch(r'[a-f0-9]{64}', digest) or name in checksums:
            raise ValueError('Invalid or duplicate download checksum')
        checksums[name] = digest
    required = {f'Monet-{version}-{suffix}' for suffix in release_images.DOWNLOADS}
    if set(checksums) != required:
        raise ValueError('Every beta download must have a checksum')
    assets = {asset['name']: asset for asset in release.get('assets', [])}
    expected = dict(checksums, **{'SHA256SUMS.txt': hashlib.sha256(sums.encode()).hexdigest()})
    for name, digest in expected.items():
        asset = assets.get(name, {})
        if (asset.get('state') != 'uploaded' or asset.get('size', 0) <= 0
                or asset.get('digest') != 'sha256:' + digest):
            raise ValueError('Missing, incomplete or changed release download: ' + name)
    return number, images


class VerifiedRegistry(betas.Registry):
    """Reuse successful immutable-digest verification within this one process."""
    def __init__(self, folder):
        super().__init__(folder)
        self.verified = set()

    def verify(self, source):
        if source not in self.verified:
            super().verify(source)
            self.verified.add(source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=int)
    parser.add_argument('qualification_sha256')
    args = parser.parse_args()
    source = os.environ['GITHUB_SHA']
    repository = os.environ['GITHUB_REPOSITORY']
    if (repository.lower() != 'jonathanwenell/monet' or args.run <= 0
            or not re.fullmatch(r'[a-f0-9]{40}', source)
            or not re.fullmatch(r'[a-f0-9]{64}', args.qualification_sha256)):
        raise ValueError('Invalid publication identity')
    version = (ROOT / 'VERSION').read_text().strip()

    def api(path, *, raw=False):
        command = ['gh', 'api', f'repos/{repository}/{path}']
        if raw:
            command += ['-H', 'Accept: application/octet-stream']
        data = subprocess.check_output(command, timeout=90)
        return data if raw else json.loads(data)

    with tempfile.TemporaryDirectory(prefix='monet-prepared-beta-') as folder:
        folder = Path(folder)
        run = api(f'actions/runs/{args.run}')
        # Inspect the run before accepting any of its downloaded artifacts.
        if run.get('head_sha') != source or run.get('conclusion') != 'success':
            raise ValueError('The candidate source has not completed its checks')
        subprocess.run(['gh', 'run', 'download', str(args.run), '--name', 'prepared-beta',
                        '--dir', str(folder)], check=True, timeout=120)
        prepared = json.loads((folder / 'prepared-beta.json').read_text())
        sums = (folder / 'dist/SHA256SUMS.txt').read_text()
        number = prepared.get('number')
        if type(number) is not int or not 1 <= number <= 999999:
            raise ValueError('Invalid beta number')
        tag = f'v{version}-beta.{number}'

        def preflight():
            # GitHub's by-tag endpoint excludes unpublished drafts. The
            # authenticated listing includes them; fail closed on ambiguity.
            matches = [r for r in api('releases?per_page=100') if r['tag_name'] == tag]
            if len(matches) != 1:
                raise ValueError('The prepared release is missing or ambiguous')
            release = matches[0]
            asset = next(a for a in release['assets'] if a['name'] == 'qualification.json')
            if asset['size'] > 131072 or asset['state'] != 'uploaded':
                raise ValueError('Invalid qualification receipt')
            raw = api(f'releases/assets/{asset["id"]}', raw=True)
            if hashlib.sha256(raw).hexdigest() != args.qualification_sha256:
                raise ValueError('Qualification receipt changed after publication was requested')
            ref = api(f'git/ref/tags/{tag}')['object']
            if ref['type'] != 'commit':
                raise ValueError('The reserved beta tag must point directly to its source commit')
            validate(version, source, args.run, run, prepared, release, ref['sha'], sums, json.loads(raw))
            if not betas.newest(version, number, betas.published_releases())[0]:
                raise ValueError('A newer beta or release is already public')
            for kind, image in zip(('nvidia', 'amd'), release_images.REPOSITORIES):
                if registry.digest(f'{image}:{tag[1:]}') != prepared['images'][kind]:
                    raise ValueError('The versioned beta image changed after qualification')
            return release

        (folder / 'registry').mkdir()
        registry = VerifiedRegistry(folder / 'registry')
        preflight()
        for kind, image in zip(('nvidia', 'amd'), release_images.REPOSITORIES):
            registry.verify(f'{image}@{prepared["images"][kind]}')
        release = preflight()
        if release['draft']:
            subprocess.run(['gh', 'release', 'edit', tag, '--draft=false', '--prerelease=true',
                            '--latest=false'], check=True, timeout=90)
        release_images.release_downloads(version, tag, prerelease=True)
        betas.publish(version, number, release_images.REPOSITORIES, registry, betas.published_releases(),
                      lambda old: subprocess.run(['gh', 'release', 'delete', old, '--yes'], check=True, timeout=90))
        print(json.dumps(dict(published=True, tag=tag, source=source, images=prepared['images'])))


if __name__ == '__main__':
    main()
