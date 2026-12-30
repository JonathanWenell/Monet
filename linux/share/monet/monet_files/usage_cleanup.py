"""Review one selected file without walking its folder or reading its contents."""
from dataclasses import dataclass
import fcntl
import os
import pwd
import stat

from . import saved_index
from .usage import ScanIndex, identity


@dataclass(frozen=True)
class Review:
    owner: str
    apparent: int
    estimate: int | None
    shared: bool


def exclusive_blocks(fd, allocated):
    """Only estimate a fully mapped, unshared file. Never force a filesystem sync."""
    count = 128
    header, extent = saved_index.HEADER, saved_index.EXTENT
    buf = bytearray(header.size + count * extent.size)
    header.pack_into(buf, 0, 0, (1 << 64) - 1, 0, 0, count, 0)
    fcntl.ioctl(fd, saved_index.FS_IOC_FIEMAP, buf)
    returned = header.unpack_from(buf)[3]
    if not 0 < returned <= count:
        return None, False
    shared, unwritten = 0x2000, 0x800  # linux/fiemap.h
    size = 0
    for offset in range(returned):
        _, _, length, flags = extent.unpack_from(buf, header.size + offset * extent.size)
        if flags & shared:
            return None, True
        if flags & ~(saved_index.LAST | unwritten):
            return None, False
        size += length
    return (size if flags & saved_index.LAST and size == allocated else None), False


def review(item):
    """Run on the existing selection worker, only after can_trash."""
    try:
        info = item.path.lstat()
        if (identity(info) != item.identity or not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1 or info.st_uid != os.getuid()):
            return None
        try:
            owner = pwd.getpwuid(info.st_uid).pw_name
        except KeyError:
            owner = str(info.st_uid)
        estimate, shared = None, False
        mount = ScanIndex.mount_at(item.path)
        if mount and mount.kind == 'tmpfs':
            estimate = item.size
        elif mount and mount.kind in ('btrfs', 'ext4', 'xfs'):
            try:
                fd = os.open(item.path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
                try:
                    if identity(os.fstat(fd)) != item.identity:
                        return None
                    estimate, shared = exclusive_blocks(fd, item.size)
                finally:
                    os.close(fd)
            except OSError:
                pass  # Some filesystems or permissions prevent mapping.
        if identity(item.path.lstat()) != item.identity:
            return None
        return Review(owner, info.st_size, estimate, shared)
    except OSError:
        return None


def free_space(parent):
    try:
        directory = parent.stat()
        stats = os.statvfs(parent)
        return (directory.st_dev, directory.st_ino, stats.f_fsid), stats.f_bavail * stats.f_frsize
    except OSError:
        return None


def free_change(before, after):
    if before and after and before[0] == after[0]:
        return after[1] - before[1]
