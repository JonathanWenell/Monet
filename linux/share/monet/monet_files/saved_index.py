"""Space referenced by saved Baloo indexes beyond the current account's live one.

Monet snapshots all of /var/home. Walking every snapshot would reread millions
of files. Only inspect the block maps of the search database, which can change
substantially in every snapshot. Never read its contents or modify the indexes.
"""
import fcntl
import os
import stat
import struct
import time


# linux/fs.h and linux/fiemap.h. Btrfs reports shared logical block addresses
# across subvolumes of one filesystem. FIEMAP does not require an admin prompt.
FS_IOC_FIEMAP = 0xc020660b
HEADER = struct.Struct('=QQIIII')
EXTENT = struct.Struct('=QQQ16xI12x')
LAST, INLINE = 0x1, 0x200
UNMAPPABLE = 0x2 | 0x4 | 0x8 | 0x80 | 0x100  # unknown, delayed, encoded, encrypted, unaligned
BLOCK = 4096
PAGE = 4096


def _record(pages, address, length):
    """A sparse bitmap avoids keeping millions of fragmented extent tuples."""
    if not address or (address | length) % BLOCK:
        raise ValueError('Unaligned extent')
    offset, left = address // BLOCK, length // BLOCK
    while left:
        page, start = divmod(offset, PAGE)
        count = min(PAGE - start, left)
        pages[page] = pages.get(page, 0) | (((1 << count) - 1) << start)
        if len(pages) > 131072:  # Bound memory even for very sparse maps.
            raise ValueError('Block map too large')
        offset += count
        left -= count


def _read_map(path, pages, deadline):
    if path.resolve() != path:
        raise ValueError('Index path changed')
    try:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK | os.O_NOFOLLOW)
    except FileNotFoundError:
        return  # The index may not exist in every version, or even today.
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('Unexpected index type')
        batch = 512
        buf = bytearray(HEADER.size + batch * EXTENT.size)
        offset = 0
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError()
            HEADER.pack_into(buf, 0, offset, (1 << 64) - 1 - offset, 0, 0, batch, 0)
            fcntl.ioctl(fd, FS_IOC_FIEMAP, buf)
            count = HEADER.unpack_from(buf)[3]
            if not count:
                return
            data = memoryview(buf)[HEADER.size:HEADER.size + count * EXTENT.size]
            for logical, address, length, flags in EXTENT.iter_unpack(data):
                if logical + length <= offset:
                    raise ValueError('Invalid extent')
                offset = logical + length
                if flags & INLINE:
                    continue  # Stored in filesystem metadata.
                if flags & UNMAPPABLE:
                    raise ValueError('Unsupported extent')
                _record(pages, address, length)
            if flags & LAST:
                return
    finally:
        os.close(fd)


def measure(live, saved, seconds=150, *, contributions=None):
    """Count each mapped block once. This estimate is not a deletion forecast."""
    deadline = time.monotonic() + seconds
    pages = {}
    _read_map(live, pages, deadline)
    current = sum(page.bit_count() for page in pages.values())
    previous = current
    for path in saved:
        _read_map(path, pages, deadline)
        # Attribute each block to the first saved copy that needs it. Never
        # add the full size of each snapshot, or walk the index a second time.
        total = sum(page.bit_count() for page in pages.values())
        if contributions is not None:
            contributions.append((total - previous) * BLOCK)
        previous = total
    return (previous - current) * BLOCK
