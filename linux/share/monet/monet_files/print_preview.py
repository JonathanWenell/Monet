"""Read local print previews in the thumbnail or Space worker, never in the file list."""
from array import array
import base64
import io
import math
import os
from pathlib import Path
import re
import stat
import struct
from urllib.parse import unquote
from xml.etree import ElementTree
import zipfile
import zlib

FORMATS = {'.3mf', '.stl', '.gcode'}
IMAGE_LIMIT = 4 * 1024 * 1024
MESH_LIMIT = 12 * 1024 * 1024
FACE_LIMIT = 100_000


def picture(data, size):
    from PIL import Image, ImageOps
    try:
        source = Image.open(io.BytesIO(data), formats=('PNG', 'JPEG'))
    except Image.DecompressionBombError as error:
        raise ValueError('Oversized image') from error
    with source as image:
        if image.width * image.height > 12_000_000 or max(image.size) > 8192:
            raise ValueError('Oversized image')
        image.thumbnail((size, size), Image.Resampling.LANCZOS)
        return ImageOps.exif_transpose(image).convert('RGBA')


def draw(faces, size):
    """Small orthographic, shaded view of a Z-up mesh with a transparent background."""
    from PIL import Image, ImageDraw

    def project_point(point):
        x, y, z = point
        if not (abs(x) <= 1e9 and abs(y) <= 1e9 and abs(z) <= 1e9):
            raise ValueError('Invalid vertex')
        return .8*x + .6*y, .3*x - .4*y - .866*z, .52*x - .693*y + .5*z

    # Retain only six coordinates and a shade per polygon. Sort indices by
    # depth so Python doesn't hold three tuples of boxed floats per triangle.
    triangles = array('d')
    depths = array('d')
    left = top = math.inf
    right = bottom = -math.inf
    for index, face in enumerate(faces):
        if index >= FACE_LIMIT:
            raise ValueError('Mesh too large')
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = map(project_point, face)
        ux, uy, uz = bx-ax, by-ay, bz-az
        vx, vy, vz = cx-ax, cy-ay, cz-az
        nx, ny, nz = uy*vz-uz*vy, uz*vx-ux*vz, ux*vy-uy*vx
        if abs(nz) < 1e-14:
            continue
        left, right = min(left, ax, bx, cx), max(right, ax, bx, cx)
        top, bottom = min(top, ay, by, cy), max(bottom, ay, by, cy)
        light = (-.43*nx - .65*ny + .62*nz) * math.copysign(1, nz) / math.hypot(nx, ny, nz)
        triangles.extend((ax, ay, bx, by, cx, cy, .48 + .52 * max(0, light)))
        depths.append(az+bz+cz)
    if not depths:
        raise ValueError('Empty mesh')
    edge = size * 2
    scale = .91 * edge / max(right-left, bottom-top)
    x0, y0 = (left+right)/2, (top+bottom)/2
    image = Image.new('RGBA', (edge, edge))
    painter = ImageDraw.Draw(image)
    for index in sorted(range(len(depths)), key=depths.__getitem__):
        start = index * 7
        ax, ay, bx, by, cx, cy, shade = triangles[start:start+7]
        colour = (round(91*shade), round(190*shade), round(250*shade))
        painter.polygon(((ax-x0)*scale+size, (ay-y0)*scale+size,
                         (bx-x0)*scale+size, (by-y0)*scale+size,
                         (cx-x0)*scale+size, (cy-y0)*scale+size), fill=colour)
    return image.resize((size, size), Image.Resampling.LANCZOS)

def stl(stream, length):
    if length > MESH_LIMIT:
        raise ValueError('STL too large')
    header = stream.read(84)
    if len(header) == 84 and 84 + 50 * int.from_bytes(header[80:], 'little') == length:
        for values in struct.iter_unpack('<12x9f2x', stream.read(length - 84)):
            yield values[:3], values[3:6], values[6:]
        return
    stream.seek(0)
    face = []
    for line in stream:
        if len(line) > 1024:
            raise ValueError('Invalid STL line')
        words = line.split()
        if words and words[0].lower() == b'vertex':
            if len(words) != 4:
                raise ValueError('Invalid STL vertex')
            face.append(tuple(map(float, words[1:])))
            if len(face) == 3:
                yield face
                face = []
    if face:
        raise ValueError('Incomplete STL')


def member(archive, item, limit):
    if item.file_size > limit or item.compress_size > limit or item.compress_type not in (
            zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ValueError('Unsupported archive member')
    return archive.read(item)


def xml(data, target=None):
    if b'\0' in data or re.search(br'<!DOCTYPE', data, re.I):
        raise ValueError('Unsupported XML')
    parser = ElementTree.XMLParser(target=target)
    # Limit temporary parser buffers on large uncompressed models.
    for offset in range(0, len(data), 65536):
        parser.feed(data[offset:offset+65536])
    return parser.close()


class Model:
    """XML parser target retaining only the geometry and build references."""

    def __init__(self):
        self.path = ()
        self.objects = {}
        self.build = []

    def start(self, tag, attrs):
        self.path += (tag.rsplit('}', 1)[-1],)
        if len(self.path) > 64:
            raise ValueError('Deeply nested model')
        if self.path == ('model', 'resources', 'object'):
            self.vertices, self.triangles, self.parts = [], array('I'), []
            self.objects[attrs['id']] = self.vertices, self.triangles, self.parts
        elif self.path == ('model', 'resources', 'object', 'mesh', 'vertices', 'vertex'):
            self.vertices.append((float(attrs['x']), float(attrs['y']), float(attrs['z'])))
        elif self.path == ('model', 'resources', 'object', 'mesh', 'triangles', 'triangle'):
            if len(self.triangles) >= 3 * FACE_LIMIT:
                raise ValueError('Mesh too large')
            self.triangles.extend((int(attrs['v1']), int(attrs['v2']), int(attrs['v3'])))
        elif self.path == ('model', 'resources', 'object', 'components', 'component'):
            self.parts.append(attrs)
        elif self.path == ('model', 'build', 'item'):
            self.build.append(attrs)

    def end(self, tag):
        self.path = self.path[:-1]

    def close(self):
        return self.objects, self.build


def model_faces(data):
    """Render a small core 3MF build, applying instance and component transforms."""
    objects, build = xml(data, Model())
    budget = 10000

    def instance(item, depth):
        nonlocal budget
        budget -= 1
        if depth > 12 or budget < 0:
            raise ValueError('Complex build')
        vertices, triangles, parts = objects[item['objectid']]
        matrix = tuple(map(float, item['transform'].split())) if 'transform' in item else None
        if matrix is not None and len(matrix) != 12:
            raise ValueError('Invalid transform')

        def transform(point):
            x, y, z = point
            return tuple(x*matrix[k] + y*matrix[k+3] + z*matrix[k+6] + matrix[k+9] for k in range(3))

        for part in parts:
            for face in instance(part, depth+1):
                yield tuple(map(transform, face)) if matrix else face
        if matrix:
            vertices = list(map(transform, vertices))
        count = len(vertices)
        for a, b, c in struct.iter_unpack('III', triangles):
            if a >= count or b >= count or c >= count:
                raise ValueError('Invalid face')
            yield vertices[a], vertices[b], vertices[c]

    for item in build:
        yield from instance(item, 0)

def directory_count(stream, length):
    """Bound the central directory before ZipFile allocates its index."""
    # Maximum ZIP comment, end record, ZIP64 locator and fixed ZIP64 end record.
    limit = 65535 + 22 + 20 + 56
    stream.seek(max(0, length - limit))
    tail = stream.read(limit)
    end = tail.rfind(b'PK\x05\x06')
    if end < 0 or len(tail) - end < 22:
        raise ValueError('Missing ZIP directory')
    disk, first, here, count, directory, offset, comment = struct.unpack_from('<4H2LH', tail, end+4)
    if disk or first or end + 22 + comment != len(tail):
        raise ValueError('Invalid ZIP directory')
    position = length - len(tail) + end
    if end >= 20 and tail[end-20:end-16] == b'PK\x06\x07':
        # A ZIP64 exporter may still fill in the legacy fields on a small file.
        disk, location, disks = struct.unpack_from('<LQL', tail, end-16)
        if disk or disks != 1 or end < 76 or location != position - 76:
            raise ValueError('Invalid ZIP64 locator')
        tag, size, _, _, disk, first, here, count, directory, offset = struct.unpack_from(
            '<4sQ2H2L4Q', tail, end-76)
        if tag != b'PK\x06\x06' or size != 44 or disk or first:
            raise ValueError('Unsupported ZIP64 directory')
        position = location
    if here != count or offset + directory != position:
        raise ValueError('Inconsistent ZIP directory')
    if count > 4096 or directory > 2 * 1024 * 1024:
        raise ValueError('Large directory')
    return count


def project(stream, length, size, page):
    count = directory_count(stream, length)
    with zipfile.ZipFile(stream) as archive:
        parts = {p.filename.lower(): p for p in archive.infolist()}
        if len(parts) != count:
            raise ValueError('Ambiguous directory')
        cover = None
        model = '3d/3dmodel.model'
        if '_rels/.rels' in parts:
            links = xml(member(archive, parts['_rels/.rels'], 128 * 1024))
            for link in links.findall('{*}Relationship'):
                target = unquote(link.get('Target', '')).lstrip('/').lower()
                if link.get('TargetMode', 'Internal') != 'Internal' or target not in parts:
                    continue
                kind = link.get('Type', '').rsplit('/', 1)[-1]
                if kind == 'thumbnail':
                    cover = target
                elif kind == '3dmodel':
                    model = target
        plates = sorted((name for name in parts if re.fullmatch(r'metadata/plate_\d{1,5}\.png', name)),
                        key=lambda name: int(name[15:-4]))
        choices = [cover, 'metadata/thumbnail.png', 'thumbnails/thumbnail.png', 'metadata/preview.png',
                   'metadata/thumbnail.jpg', 'metadata/thumbnail.jpeg', 'thumbnail.png']
        names = [name for name in choices if name in parts and name not in plates]
        # Slicers can supply alternate renders of plate 1. Show each numbered plate once.
        names = plates or names[:1]
        if names:
            image = member(archive, parts[names[page]], IMAGE_LIMIT)
            return picture(image, size), len(names)
        return draw(model_faces(member(archive, parts[model], MESH_LIMIT)), size), 1


def gcode(stream, length, size):
    # Only decode comment blocks. Printer instructions are never interpreted.
    window = 2 * 1024 * 1024
    best = None
    for offset in sorted({0, max(0, length-window)}):
        stream.seek(offset)
        block = None
        for line in io.BytesIO(stream.read(window)):
            if not line.startswith(b';'):
                block = None
                continue
            text = line[1:].strip()
            if re.match(rb'thumbnail(?:_JPG|_PNG)? begin ', text, re.I):
                block = bytearray()
            elif block is not None and re.fullmatch(rb'thumbnail(?:_JPG|_PNG)? end', text, re.I):
                if best is None or len(block) > len(best):
                    best = block
                block = None
            elif block is not None:
                block.extend(text)
    if not best:
        raise ValueError('No G-code thumbnail')
    return picture(base64.b64decode(best, validate=True), size), 1


def preview(path, size, page=0):
    """Return a metadata-free PNG and number of viewable plates."""
    suffix = path.suffix.lower()
    if suffix not in FORMATS or not 1 <= size <= 1024 or not 0 <= page < 4096:
        raise ValueError('Invalid preview request')
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('Not a local file')
        try:
            if suffix == '.3mf':
                image, pages = project(stream, info.st_size, size, page)
            elif suffix == '.gcode':
                image, pages = gcode(stream, info.st_size, size)
            else:
                image, pages = draw(stl(stream, info.st_size), size), 1
        except (KeyError, IndexError, OSError, RuntimeError, EOFError, SyntaxError,
                ElementTree.ParseError, zipfile.BadZipFile, struct.error, zlib.error, OverflowError) as error:
            raise ValueError('Invalid print preview') from error
    image.info.clear()
    output = io.BytesIO()
    image.save(output, 'PNG')
    return output.getvalue(), pages


def thumbnail(source, output, pixels):
    """Freedesktop thumbnailer. KIO supplies an empty private output file."""
    import signal
    signal.alarm(6)
    try:
        png, _ = preview(Path(source), int(pixels))
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size or info.st_nlink != 1 or info.st_uid != os.getuid():
                return 1
            stream.write(png)
        return 0
    except (OSError, ValueError):
        return 1
    finally:
        signal.alarm(0)
