#!/usr/bin/env python3
"""Explicitly refresh a qualified full release after all its downloads are public.

This opt-in path preserves the previous image under an archive tag before
replacing a same-version tag. Interrupted copies resume only with the same
qualified old/new digests. Normal publication never replaces version tags.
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


def validate(version, run_id, run, prepared, release, tag_commit, sums, qualification):
    source = prepared.get('commit', '')
    if (not re.fullmatch(r'[a-f0-9]{40}', source) or run.get('id') != run_id
            or run.get('head_sha') != source or run.get('event') != 'workflow_dispatch'
            or run.get('conclusion') != 'success' or run.get('path') != '.github/workflows/build.yml'
            or prepared.get('version') != version or str(prepared.get('run')) != str(run_id)
            or prepared.get('published') is not False):
        raise ValueError('The successful refresh build and source must agree')
    images = prepared.get('images', {})
    old = qualification.get('previousImages', {})
    for pair in (images, old):
        if (set(pair) != {'nvidia', 'amd'}
                or any(not re.fullmatch(r'sha256:[a-f0-9]{64}', str(v)) for v in pair.values())):
            raise ValueError('Both qualified and previous image digests are required')
    previous_source = qualification.get('previousSource', '')
    if (not re.fullmatch(r'[a-f0-9]{40}', previous_source) or previous_source == source
            or qualification.get('ready') is not True or qualification.get('pending') != []
            or qualification.get('sourceCommit') != source or qualification.get('run') != run_id
            or qualification.get('images') != images or qualification.get('tag') != 'v' + version):
        raise ValueError('The exact refresh must have completed qualification')
    if (release.get('tag_name') != 'v' + version or tag_commit != source
            or release.get('target_commitish') != source or release.get('draft') is not False
            or release.get('prerelease') is not False):
        raise ValueError('The refreshed full release must already be public')
    required = {f'Monet-{version}-{suffix}' for suffix in release_images.DOWNLOADS}
    checksums = {}
    for line in sums.splitlines():
        digest, name = line.split('  ', 1)
        if not re.fullmatch(r'[a-f0-9]{64}', digest) or name in checksums:
            raise ValueError('Invalid or duplicate checksum')
        checksums[name] = digest
    prepared_assets = prepared.get('assets', {})
    if set(checksums) != required or set(prepared_assets) != required:
        raise ValueError('Every prepared download must be published')
    assets = {asset['name']: asset for asset in release.get('assets', [])}
    for name in required:
        expected, asset = prepared_assets[name], assets.get(name, {})
        if (expected.get('sha256') != checksums[name] or expected.get('size', 0) <= 0
                or asset.get('state') != 'uploaded' or asset.get('size') != expected['size']
                or asset.get('digest') != 'sha256:' + checksums[name]):
            raise ValueError('Changed or incomplete download: ' + name)
    checksum_asset = assets.get('SHA256SUMS.txt', {})
    if (checksum_asset.get('state') != 'uploaded' or checksum_asset.get('size') != len(sums.encode())
            or checksum_asset.get('digest') != 'sha256:' + hashlib.sha256(sums.encode()).hexdigest()):
        raise ValueError('The published checksum file must match')
    return images, old, version + '-before-' + previous_source[:12]


def promote(version, images, old, archive, registry, check):
    def preflight():
        check()
        for kind, repository in zip(('nvidia', 'amd'), release_images.REPOSITORIES):
            for tag in (version, 'latest'):
                if registry.digest(repository + ':' + tag) not in (old[kind], images[kind]):
                    raise RuntimeError('The public channel changed after qualification')
            if registry.digest(repository + ':' + archive) not in (None, old[kind]):
                raise RuntimeError('The archive tag already identifies another image')
    preflight()
    for kind, repository in zip(('nvidia', 'amd'), release_images.REPOSITORIES):
        registry.verify(repository + '@' + images[kind])
    preflight()
    # Preserve both previous versions before moving either update channel.
    for kind, repository in zip(('nvidia', 'amd'), release_images.REPOSITORIES):
        target = repository + ':' + archive
        if registry.digest(target) != old[kind]:
            registry.copy(repository + '@' + old[kind], target)
        if registry.digest(target) != old[kind]:
            raise RuntimeError('Previous image archive verification failed')
    for tag in (version, 'latest'):
        preflight()
        for kind, repository in zip(('nvidia', 'amd'), release_images.REPOSITORIES):
            target = repository + ':' + tag
            if registry.digest(target) != images[kind]:
                registry.copy(repository + '@' + images[kind], target)
            if registry.digest(target) != images[kind]:
                raise RuntimeError('Refreshed image verification failed')
            print('Verified ' + target + ': ' + images[kind], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=int)
    parser.add_argument('qualification_sha256')
    args = parser.parse_args()
    repository = os.environ['GITHUB_REPOSITORY']
    if (repository.lower() != 'jonathanwenell/monet' or args.run <= 0
            or not re.fullmatch(r'[a-f0-9]{64}', args.qualification_sha256)):
        raise ValueError('Invalid publication identity')
    version = (ROOT / 'VERSION').read_text().strip()
    def api(path, raw=False):
        command = ['gh', 'api', f'repos/{repository}/{path}']
        if raw:
            command += ['-H', 'Accept: application/octet-stream']
        data = subprocess.check_output(command, timeout=120)
        return data if raw else json.loads(data)
    with tempfile.TemporaryDirectory(prefix='monet-refresh-') as folder:
        subprocess.run(['gh', 'run', 'download', str(args.run), '--name', 'prepared-refresh', '--dir', folder],
                       check=True, timeout=180)
        prepared = json.loads((Path(folder) / 'prepared-refresh.json').read_text())
        def check():
            run = api(f'actions/runs/{args.run}')
            release = api('releases/latest')
            assets = {a['name']: a for a in release['assets']}
            raw = api('releases/assets/' + str(assets['qualification.json']['id']), raw=True)
            if hashlib.sha256(raw).hexdigest() != args.qualification_sha256:
                raise ValueError('Qualification receipt changed')
            qualification = json.loads(raw)
            sums = api('releases/assets/' + str(assets['SHA256SUMS.txt']['id']), raw=True).decode()
            tag = api('git/ref/tags/v' + version)['object']
            if tag['type'] != 'commit':
                raise ValueError('Expected the qualified source commit tag')
            return validate(version, args.run, run, prepared, release, tag['sha'], sums, qualification)
        images, old, archive = check()
        promote(version, images, old, archive, release_images.betas.Registry(folder), check)


if __name__ == '__main__':
    main()
