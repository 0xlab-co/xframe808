"""Static SVG layers use the same dimensions and alpha in preview and export."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from core import compositor as c


class SvgLayerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "活動 外框.SVG"

    def write(self, content, view="0 0 100 100"):
        self.path.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}">{content}</svg>',
            encoding="utf-8",
        )

    def foreground(self):
        return c.load_layer(self.path, "1:1", "前景套框")

    def test_white_edge_transparent_center_and_gradient(self):
        self.write(
            '<defs><linearGradient id="g"><stop offset="0" stop-color="red"/>'
            '<stop offset="1" stop-color="blue"/></linearGradient></defs>'
            '<path fill="white" d="M0 0H100V10H0Z"/>'
            '<rect y="90" width="100" height="10" fill="url(#g)" opacity=".5"/>'
        )
        layer = self.foreground()
        self.assertEqual(layer.size, (1080, 1080))
        self.assertEqual(layer.getpixel((10, 5)), (255, 255, 255, 255))
        self.assertEqual(layer.getpixel((540, 540))[3], 0)
        self.assertGreater(layer.getpixel((10, 1050))[0], 245)
        self.assertGreater(layer.getpixel((1070, 1050))[2], 245)
        self.assertIn(layer.getpixel((10, 1050))[3], (127, 128))

    def test_background_preserves_aspect_and_pixel_crop(self):
        self.write('<rect x="10" y="10" width="100" height="100" fill="#ab0000"/>',
                   view="10 10 200 100")
        layer = c.load_layer(self.path, "16:9", "後景底圖")
        self.assertEqual(layer.size, (1920, 960))
        cropped = c.load_layer(self.path, "16:9", "後景底圖", (0, 0, 960, 960))
        self.assertEqual(cropped.size, (960, 960))
        self.assertEqual(cropped.getpixel((500, 500)), (171, 0, 0, 255))

    def test_two_images_share_one_render_and_keep_the_source(self):
        self.write('<rect width="20" height="100" fill="#00ff00"/>')
        original = self.path.read_bytes()
        for color in ("blue", "red"):
            Image.new("RGB", (30, 30), color).save(self.root / (color + ".png"))
        from core import svg_layer
        with patch.object(svg_layer, "render_svg_layer", wraps=svg_layer.render_svg_layer) as renderer:
            results = list(c.batch_composite("1:1", self.root, self.root / "out", foreground_path=self.path))
        self.assertEqual(len(results), 2)
        self.assertEqual(renderer.call_count, 1)
        for (_, _, output), rgb in zip(results, [(0, 0, 255), (255, 0, 0)]):
            with Image.open(output) as image:
                self.assertEqual(image.getpixel((5, 500))[:3], (0, 255, 0))
                self.assertEqual(image.getpixel((500, 500))[:3], rgb)
        self.assertEqual(self.path.read_bytes(), original)

    def test_unsupported_elements_require_conversion(self):
        for fragment in ('<image href="external.png"/>', '<script/>', '<animate/>',
                         '<text>price</text>', '<rect fill="url(other.svg#id)"/>',
                         '<foreignObject/>', '<style/>', '<rect onclick="x"/>',
                         '<g>', '<g>' * 100 + '</g>' * 100):
            with self.subTest(fragment=fragment), self.assertRaisesRegex(ValueError, 'SVG'):
                self.write(fragment)
                self.foreground()

    def test_invalid_files_fail_without_rendering(self):
        for data in (b'', b"\xff", b'<html/>', b'<!DOCTYPE svg><svg/>',
                     b'<?xml-stylesheet href="foo"?><svg/>', b' ' * (8 * 1024**2 + 1)):
            with self.subTest(prefix=data[:20]), self.assertRaisesRegex(ValueError, 'SVG'):
                self.path.write_bytes(data)
                self.foreground()
