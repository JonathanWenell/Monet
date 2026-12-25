#!/usr/bin/python3
"""Preview or remove stale Monet development artifacts in this checkout."""
import argparse
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import time

AGE = 14 * 86400
# Local release directories use e.g. 099, beta0991-recovery or release0992-20261207.
RUN = re.compile(r"(?:qualification|release|stable|beta|hardening)?0(\d)(\d)(\d*)(?:-.*)?")
PACKAGE = re.compile(r"Monet-0\.(\d)\.(\d)(?:-(\d+))?-(?:(?:Setup|Installer)\.iso|Linux\.tar\.gz|Windows\.zip)")
ARCHIVES = {"ci", "ci-packages", "standard-build"}
VM = {"vm": {"baseline.qcow2", "candidate.qcow2"}, "storage": {"candidate.qcow2"},
      "vm-work": {"disk.qcow2"}}
IMAGE_ID = re.compile("[0-9a-f]{64}")
BUILD_TOOLS = {"podman", "buildah", "cargo", "rustc", "cmake", "ninja", "qemu-img", "qemu-nbd", "kvm"}


def current_version(repo):
    raw = (repo / "VERSION").read_text().strip()
    match = re.fullmatch(r"0\.(\d)\.(\d)(?:-(\d+))?", raw)
    if not match or not (repo / "crates/monet/Cargo.toml").is_file():
        raise ValueError("Expected a Monet checkout with a known VERSION")
    return tuple(int(i or 0) for i in match.groups())


def older(match, current):
    if not match:
        return False
    major, minor, revision = (int(i or 0) for i in match.groups())
    # Keep both the development release and its predecessor.
    return (major, minor, revision) < (*current[:2], current[2] - 1)


def busy():
    if not Path("/proc/self/comm").is_file():
        return True
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            command = (proc / "comm").read_text().strip()
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        if command in BUILD_TOOLS or command.startswith("qemu-system-"):
            return True
    return False


def open_files():
    """Find files currently open in processes belonging to this account."""
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            for fd in (proc / "fd").glob("[0-9]*"):
                try:
                    yield Path(os.readlink(fd))
                except OSError:
                    continue
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue


def backing_name(disk):
    # Container paths to the same checkout can use a different prefix.
    # Protect every matching basename, even in a different release.
    with disk.open("rb") as stream:
        header = stream.read(20)
        if len(header) != 20 or header[:4] != b"QFI\xfb":
            raise ValueError("unknown disk format")
        offset = int.from_bytes(header[8:16], "big")
        length = int.from_bytes(header[16:20], "big")
        if not offset and not length:
            return None
        if not offset or not 0 < length <= 4096:
            raise ValueError("invalid backing path")
        stream.seek(offset)
        name = stream.read(length)
        if len(name) != length:
            raise ValueError("truncated backing path")
        return Path(os.fsdecode(name)).name


def artifacts(repo, cutoff):
    current = current_version(repo)
    target = repo / "target"
    if not target.is_dir() or target.is_symlink() or target.is_mount():
        return
    protected = set()
    disks = []
    errors = []
    for path, dirs, names in os.walk(target, onerror=errors.append):
        folder = Path(path)
        # Inspect even pinned disks for backing references, without following links.
        dirs[:] = [d for d in dirs if d != ".git" and not (folder / d).is_symlink()
                   and not (folder / d).is_mount()]
        parts = folder.relative_to(target).parts
        stale = parts and older(RUN.fullmatch(parts[0]), current)
        for name in names:
            image = name.endswith((".qcow2", ".qcow"))
            if not image and not stale:
                continue
            if not image and not older(PACKAGE.fullmatch(name), current) and not (
                    folder.name in ARCHIVES and name in {"setup-candidate.zip", "release-linux.zip"}):
                continue
            file = folder / name
            info = file.lstat()
            if not stat.S_ISREG(info.st_mode):
                continue
            if image:
                try:
                    protected.add(backing_name(file))
                except (OSError, ValueError) as error:
                    errors.append(error)
                if name not in VM.get(folder.name, set()):
                    continue
            if not stale or info.st_uid != os.getuid() or info.st_mtime >= cutoff:
                continue
            if any((parent / ".keep").exists() or (parent / ".git").exists()
                   for parent in (folder, *folder.parents) if parent.is_relative_to(target)):
                continue
            if image:
                disks.append((file, info))
            else:
                yield file, info
    if errors:
        print("Keeping VM disks because the backing chain could not be verified.")
        return
    for disk, info in disks:
        if disk.name not in protected:
            yield disk, info


def remove_file(file, expected):
    if file.resolve(strict=True) != file:
        raise RuntimeError(f"Path changed during scan: {file}")
    with file.open("r+b") as handle:
        fcntl.lockf(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = os.fstat(handle.fileno())
        if (not os.path.samestat(expected, current) or current.st_mtime_ns != expected.st_mtime_ns
                or not os.path.samestat(current, file.lstat())):
            raise RuntimeError(f"File changed during scan: {file}")
        file.unlink()


def monet_image(image, cutoff):
    if image.get("RepoTags") or not IMAGE_ID.fullmatch(image["Id"]):
        return False
    if datetime.datetime.fromisoformat(image["Created"]).timestamp() >= cutoff:
        return False
    labels = image.get("Labels") or {}
    # Local installation sources can still be needed for rollback.
    if "org.monet.local-source" in labels:
        return False
    if labels.get("org.opencontainers.image.title") == "Monet":
        return True
    # Intermediate stages inherit the base distribution's title.
    return any(re.search(r"/tmp/monet-native-runtime\b|/monet-native-runtime/refresh-native-runtime\.py\b|"
                         r"/usr/local/bin/monet-|\bMONET_[A-Z_]+=",
                         step.get("created_by", "")) for step in (image.get("History") or []))


def old_images(cutoff):
    if not shutil.which("podman"):
        return []
    ids = subprocess.check_output(["podman", "images", "--no-trunc", "--quiet",
                                   "--filter", "dangling=true", "--filter", f"until={AGE}s"], text=True)
    ids = [line.removeprefix("sha256:") for line in ids.split()]
    if not all(IMAGE_ID.fullmatch(i) for i in ids):
        raise ValueError("Unexpected Podman image ID")
    candidates = []
    for pos in range(0, len(ids), 40):
        batch = ids[pos:pos + 40]
        info = subprocess.check_output(["podman", "image", "inspect", *batch])
        candidates.extend(i["Id"] for i in json.loads(info) if i["Id"] in batch and monet_image(i, cutoff))
    return candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="delete the listed artifacts (default is preview only)")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("Run as the development account, without sudo")
    if busy():
        print("Build or VM tools are active. Skipping this run.")
        return
    cutoff = time.time() - AGE
    files = list(artifacts(args.repo.resolve(strict=True), cutoff))
    if files:
        opened = set(open_files())
        files = [(f, info) for f, info in files if f not in opened]
    images = old_images(cutoff)
    print(f"{len(files)} old files and {len(images)} untagged Monet images", flush=True)
    for file, _ in files:
        print(file)
    for image in images:
        print(image)
    if not args.apply or busy():
        return
    for file, info in files:
        remove_file(file, info)
    if images:
        # Never force an in-use image out from under a container.
        subprocess.run(["podman", "rmi", "--ignore", *images], check=True)


if __name__ == "__main__":
    main()
