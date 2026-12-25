#!/usr/bin/env python3
"""Fetch an installed Fedora package's signed source or matching development RPM from Koji."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request


def query(*args):
    return subprocess.check_output(["rpm", *args], text=True,
                                   env=dict(os.environ, LC_ALL="C")).strip()


def signing_key(signature):
    match = re.search(r"Key ID ([0-9a-fA-F]{16,40})$", signature)
    if not match:
        raise ValueError("The installed Fedora package has no supported signing key")
    return match[1].lower()


def source_info(package):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+_.-]*", package):
        raise ValueError("Invalid installed package name")
    source, vendor, signature = query("-q", "--qf", "%{SOURCERPM}\n%{VENDOR}\n%{RSAHEADER:pgpsig}", package).splitlines()
    match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9+_.-]*)-([A-Za-z0-9+_.~]+)-([A-Za-z0-9+_.~]+)\.src\.rpm", source)
    if not match or vendor != "Fedora Project":
        raise ValueError("Expected an installed Fedora source package")
    key = signing_key(signature)
    name, version, release = match.groups()
    url = f"https://kojipkgs.fedoraproject.org/packages/{name}/{version}/{release}/data/signed/{key[-8:]}/src/{source}"
    return source, key, url


def verify(path, source, key, *, devel=None):
    # Requiring both digest and signature rejects unsigned archives too.
    subprocess.run(["rpmkeys", "--define", "_pkgverify_level all", "--checksig", str(path)], check=True)
    if devel is not None:
        identity, built_from, signature = query("-qp", "--qf",
            "%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}.rpm\n%{SOURCERPM}\n%{RSAHEADER:pgpsig}", str(path)).splitlines()
        if identity != devel or built_from != source or signing_key(signature) != key:
            raise ValueError("Development RPM does not match the installed Fedora build and signer")
        return
    identity, is_source, signature = query("-qp", "--qf",
        "%{NAME}-%{VERSION}-%{RELEASE}.src.rpm\n%{SOURCEPACKAGE}\n%{RSAHEADER:pgpsig}", str(path)).splitlines()
    if identity != source or is_source != "1" or signing_key(signature) != key:
        raise ValueError("Source archive does not match the installed Fedora package and signer")


def fetch_signed(url, path, key):
    """Koji can retire the assembled copy while retaining its signed header."""
    try:
        response = urllib.request.urlopen(url, timeout=60)
    except urllib.error.HTTPError as error:
        error.close()
        base, marker, relative = url.partition(f"/data/signed/{key[-8:]}/")
        if error.code != 404 or not marker:
            raise
    else:
        with response, path.open("wb") as output:
            shutil.copyfileobj(response, output)
        return

    # Both files come from the same exact build. This temporary copy must
    # pass rpmkeys and the normal build and signer checks before use.
    import koji
    signature = f"{base}/data/sigcache/{key[-8:]}/{relative}.sig"
    with urllib.request.urlopen(signature, timeout=60) as response:
        header = response.read(1024 * 1024 + 1)
    if not header or len(header) > 1024 * 1024:
        raise ValueError("Invalid Koji signature header size")
    original = path.with_suffix(".original")
    with urllib.request.urlopen(f"{base}/{relative}", timeout=60) as response, original.open("wb") as output:
        shutil.copyfileobj(response, output)
    koji.splice_rpm_sighdr(header, str(original), str(path))


def download(package, destination, *, devel=False):
    source, key, url = source_info(package)
    artifact = source
    if devel:
        name, version, release = source.removesuffix(".src.rpm").rsplit("-", 2)
        arch = query("-q", "--qf", "%{ARCH}", package)
        if name != package or not re.fullmatch(r"[a-z0-9_]+", arch):
            raise ValueError("Expected the primary Fedora runtime package for one architecture")
        artifact = f"{name}-devel-{version}-{release}.{arch}.rpm"
        url = f"{url.rsplit('/', 2)[0]}/{arch}/{artifact}"
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".source-", dir=destination) as temporary:
        path = Path(temporary) / artifact
        fetch_signed(url, path, key)
        verify(path, source, key, devel=artifact if devel else None)
        path.replace(destination / artifact)
    print("Verified Fedora package:", artifact, flush=True)
    return destination / artifact


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--devel", action="store_true", help="Fetch the matching -devel RPM for the build container")
    parser.add_argument("package")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    download(args.package, args.destination, devel=args.devel)
