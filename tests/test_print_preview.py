"""Local printing previews, including the native thumbnailer contract."""
import base64
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'linux/share/monet'))
from monet_files import preview, print_preview


def artwork(colour='red', kind='PNG'):
    data = io.BytesIO()
    Image.new('RGB', (160, 80), colour).save(data, kind)
    return data.getvalue()


def project(path, entries):
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return path


TRIANGLE = b'''solid print
facet normal 0 0 1
outer loop
vertex 0 0 0
vertex 2 0 0
vertex 0 1 0
endloop
endfacet
endsolid print
'''
BUILD = b'''<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
<resources><object id="1"><mesh><vertices>
<vertex x="0" y="0" z="0"/><vertex x="2" y="0" z="0"/><vertex x="0" y="1" z="0"/>
</vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh></object>
<object id="2"><components><component objectid="1"/></components></object></resources>
<build><item objectid="2"/><item objectid="1" transform="1 0 0 0 1 0 0 0 1 4 0 0"/></build></model>'''


class PrintPreview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "Print plate #1 & 'nuts'.3MF"
        self.output = self.root / 'out.png'

    def thumbnail(self, path, status=0):
        proc = subprocess.run([sys.executable, '-IB', str(ROOT/'linux/libexec/monet-files'),
                               'thumbnail', str(path), str(self.output), '96'],
                              capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, status, proc.stderr)
        self.assertEqual(proc.stderr, b'')

    def test_registered_helper_and_package_thumbnail_relationship(self):
        metadata = (ROOT/'linux/share/thumbnailers/monet-print.thumbnailer').read_text()
        self.assertIn('Exec=@BINDIR@/monet-files thumbnail %i %o %s', metadata)
        self.assertIn('model/3mf;model/stl;text/x.gcode;', metadata)
        links = b'''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
        <Relationship Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"
                      Target="/Cover%20Art/front.jpg"/></Relationships>'''
        project(self.path, {'_rels/.rels': links, 'Cover Art/front.jpg': artwork('blue', 'JPEG'),
                            'Metadata/thumbnail.png': artwork()})
        before = self.path.read_bytes()
        self.output.touch()  # KIO creates its own empty temporary file.
        self.thumbnail(self.path)
        with Image.open(self.output) as image:
            self.assertEqual(image.size, (96, 48))
            self.assertGreater(image.getpixel((4, 4))[2], 245)
        self.assertEqual(self.path.read_bytes(), before)

    def test_plates_follow_numeric_order_in_space_and_cache(self):
        project(self.path, {'Metadata/plate_10.png': artwork('blue'), 'Metadata/plate_2.png': artwork(),
                            'Metadata/plate_2_small.png': artwork('green')})
        pages = preview.Pages(self.path)
        for index, rgb in [(0, (255, 0, 0)), (1, (0, 0, 255)), (0, (255, 0, 0))]:
            result = json.loads(pages.read(index))
            self.assertEqual((result['pages'], result['index']), (2, index))
            with Image.open(io.BytesIO(base64.b64decode(result['image']))) as image:
                self.assertEqual(image.getpixel((0, 0))[:3], rgb)
        project(self.path, {'Metadata/thumbnail.png': artwork('orange')})
        reply = json.loads(pages.read(1))
        self.assertEqual((reply['index'], reply['kind']), (0, 'image'))
        self.assertNotIn('pages', reply)

    def test_mesh_build_components_and_transform(self):
        project(self.path, {'3D/3dmodel.model': BUILD})
        data, count = print_preview.preview(self.path, 200)
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(count, 1)
            self.assertIsNotNone(im.crop((0, 0, 70, 200)).getbbox())
            self.assertIsNotNone(im.crop((130, 0, 200, 200)).getbbox())
            self.assertIsNone(im.crop((90, 0, 110, 200)).getbbox())

    def test_chunked_mesh_reuses_vertices_without_moving_other_instances(self):
        # Cross a parser buffer boundary inside an element name and draw
        # the same component twice with different placement.
        index = BUILD.index(b'<vertex ')
        model = BUILD[:index] + b' ' * (65533 - index) + BUILD[index:]
        first, second = print_preview.model_faces(model)
        self.assertEqual(first, ((0, 0, 0), (2, 0, 0), (0, 1, 0)))
        self.assertEqual(second, ((4, 0, 0), (6, 0, 0), (4, 1, 0)))
        project(self.path, {'3D/3dmodel.model': model})
        self.assertEqual(print_preview.preview(self.path, 96)[0],
                         print_preview.preview(project(self.path, {'3D/3dmodel.model': BUILD}), 96)[0])

    def test_model_index_depth_and_expanded_face_limits(self):
        for model in (BUILD.replace(b'v1="0"', b'v1="3"'),
                      BUILD.replace(b'v1="0"', b'v1="4294967296"'),
                      BUILD.replace(b'<resources>', b'<ignored>'*65 + b'</ignored>'*65 + b'<resources>'),
                      BUILD.replace(b'1 4 0 0"', b'1 4 0"')):
            with self.subTest(model=model[:100]):
                project(self.path, {'3D/3dmodel.model': model})
                with self.assertRaises(ValueError):
                    print_preview.preview(self.path, 96)
        with patch.object(print_preview, 'FACE_LIMIT', 1):
            project(self.path, {'3D/3dmodel.model': BUILD})
            with self.assertRaisesRegex(ValueError, 'Mesh too large'):
                print_preview.preview(self.path, 96)

    def test_small_zip64_project_with_and_without_cover(self):
        # Some exporters, including Assimp, write ZIP64 even for tiny parts.
        for entries in ({'3D/3DModel.model': BUILD}, {'Metadata/thumbnail.png': artwork()}):
            with patch.object(zipfile, 'ZIP64_LIMIT', 64):
                project(self.path, entries)
            self.assertIn(b'PK\x06\x07', self.path.read_bytes())
            self.assertEqual(preview.data(self.path)['kind'], 'image')

    def test_zip64_directory_limits_apply_before_reading_members(self):
        with patch.object(zipfile, 'ZIP64_LIMIT', 64):
            project(self.path, {'Metadata/thumbnail.png': artwork()})
        original = self.path.read_bytes()
        start = original.rindex(b'PK\x06\x06')
        for offset, value in [(4, 45), (24, 4097), (32, 4097), (40, 2**32), (48, 0), (64, 0)]:
            with self.subTest(offset=offset):
                data = bytearray(original)
                struct.pack_into('<Q', data, start + offset, value)
                self.path.write_bytes(data)
                with patch.object(zipfile, 'ZipFile', side_effect=AssertionError('unsafe directory')):
                    with self.assertRaises(ValueError):
                        print_preview.preview(self.path, 96)

    def test_ascii_and_binary_stl_have_the_same_picture(self):
        path = self.path.with_suffix('.stl')
        path.write_bytes(TRIANGLE)
        first = print_preview.preview(path, 96)
        path.write_bytes(b'solid'.ljust(80) + struct.pack('<I12fH', 1, 0, 0, 1, 0, 0, 0, 2, 0, 0, 0, 1, 0, 0))
        self.assertEqual(print_preview.preview(path, 96), first)
        self.assertEqual(preview.data(path)['kind'], 'image')

    def test_gcode_comments_near_end_and_no_execution(self):
        path = self.path.with_suffix('.gcode')
        path.write_bytes(b'G1 X25 Y30\n' * 200000 + b'; thumbnail begin 160x80 512\n; '
                         + base64.b64encode(artwork()) + b'\n; thumbnail end\n')
        self.thumbnail(path)
        path.write_text('G1 X25 Y30\n')
        self.assertEqual(preview.data(path)['kind'], 'message')

    def test_bad_image_oversize_or_incomplete_archive_falls_back(self):
        for bad in (b'missing image', b'x' * (print_preview.IMAGE_LIMIT + 1)):
            project(self.path, {'Metadata/thumbnail.png': bad})
            self.assertEqual(preview.data(self.path)['kind'], 'message')
        self.path.write_bytes(b'PK\x03\x04')
        self.thumbnail(self.path, 1)
        self.assertFalse(self.output.exists())

    def test_refuse_external_targets_xml_entities_and_cyclic_components(self):
        for model in (BUILD.replace(b'objectid="1"', b'objectid="2"'),
                      b'<!DOCTYPE model [<!ENTITY x "x">]>' + BUILD,
                      BUILD.replace(b'v1="0"', b'v1="-1"')):
            project(self.path, {'3D/3dmodel.model': model})
            self.assertEqual(preview.data(self.path)['kind'], 'message')
        project(self.path, {'_rels/.rels': b'<Relationships><Relationship TargetMode="External" '
                            b'Type="x/thumbnail" Target="outside.png"/></Relationships>',
                            'outside.png': artwork(), '../escape.png': artwork()})
        self.assertEqual(preview.data(self.path)['kind'], 'message')
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_never_overwrite_nonempty_output_or_follow_links(self):
        project(self.path, {'Metadata/thumbnail.png': artwork()})
        self.output.write_bytes(b'keep')
        self.thumbnail(self.path, 1)
        self.assertEqual(self.output.read_bytes(), b'keep')
        self.output.unlink()
        self.output.symlink_to(self.path)
        self.thumbnail(self.path, 1)
        link = self.root/'link.3mf'
        link.symlink_to(self.path)
        with self.assertRaises(OSError):
            print_preview.preview(link, 96)

    def test_special_files_nonfinite_vertices_and_unbounded_sizes(self):
        path = self.path.with_suffix('.stl')
        os.mkfifo(path)
        self.thumbnail(path, 1)
        path.unlink()
        path.write_bytes(TRIANGLE.replace(b'vertex 2', b'vertex inf'))
        with self.assertRaises(ValueError):
            print_preview.preview(path, 96)
        path.write_bytes(TRIANGLE)
        for size in (0, -1, 100000):
            with self.assertRaises(ValueError):
                print_preview.preview(path, size)
