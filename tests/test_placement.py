"""Geometry shared between the interactive editor, output files and video frames."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from core import compositor as c


class PlacementTests(unittest.TestCase):
    def setUp(self):
        self.square = c.get_layout_preset("1:1")

    def test_fit_centers_full_images_on_every_canvas(self):
        expected = {
            "1:1": (0, 270, 1080, 540),
            "9:16": (0, 690, 1080, 540),
            "16:9": (0, 60, 1920, 960),
            "3:4": (0, 450, 1080, 540),
        }
        for name, rect in expected.items():
            with self.subTest(name=name):
                preset = c.get_layout_preset(name)
                self.assertEqual(c.placement(preset, (400, 200), c.IDENTITY_TRANSFORM), rect)
                self.assertEqual(c.placement(preset, preset.canvas_size, c.IDENTITY_TRANSFORM),
                                 (0, 0, *preset.canvas_size))
        self.assertEqual(c.placement(self.square, (100, 200), c.IDENTITY_TRANSFORM),
                         (270, 0, 540, 1080))

    def test_fill_and_normalized_crop_are_applied_before_scale_and_offset(self):
        fill = c.LayerTransform(120, -50, 0.5, "fill")
        self.assertFalse(fill.is_identity)
        self.assertEqual(c.placement(self.square, (400, 200), fill), (120, 220, 1080, 540))
        self.assertFalse(c.LayerTransform(mode="fill").is_identity)
        crop = (0.25, 0.0, 0.75, 1.0)
        self.assertEqual(c.source_box((400, 200), crop), (100, 0, 300, 200))
        self.assertEqual(c.placement(self.square, (400, 200), c.LayerTransform(crop=crop)),
                         (0, 0, 1080, 1080))
        self.assertFalse(c.LayerTransform(crop=crop).is_identity)
        self.assertEqual(c.source_box((2, 4), (0.95, 0.95, 1, 1)), (1, 3, 2, 4))

    def test_locked_center_crop_preserves_odd_span_at_half_pixel_edges(self):
        crop = (17.5 / 80, 0, 62.5 / 80, 1)
        left, top, right, bottom = c.source_box((80, 80), crop)
        self.assertEqual((right - left, bottom - top), (45, 80))
        self.assertEqual(c.placement(c.get_layout_preset("9:16"), (80, 80), c.LayerTransform(crop=crop)),
                         (0, 0, 1080, 1920))

    def test_invalid_crop_and_scale_are_rejected_before_rendering(self):
        for crop in ((1, 0, 0, 1), (0, 0, 1.1, 1), (0, 0, 0, 0), (0, -1, 1, 1)):
            with self.subTest(crop=crop), self.assertRaises(ValueError):
                c.source_box((640, 480), crop)
        for scale in (0, -1, float("inf"), float("nan")):
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                c.placement(self.square, (640, 480), c.LayerTransform(scale=scale))

    def test_fit_preserves_transparent_edges_and_applies_alpha_only_once(self):
        src = Image.new("RGBA", (100, 100))
        src.paste((255, 0, 0, 128), (25, 25, 75, 75))
        result = c.build_composite_frame("1:1", src)
        self.assertEqual(result.getpixel((180, 540)), (255, 255, 255, 255))
        self.assertEqual(result.getpixel((540, 540)), (255, 127, 127, 255))
        foreground = Image.new("RGBA", (20, 10), (0, 0, 255, 128))
        result = c.build_layer_preview("1:1", foreground=foreground,
                                       foreground_transform=c.LayerTransform(offset_x=30))
        self.assertEqual(result.getpixel((540, 540)), (127, 127, 255, 255))
        self.assertEqual(result.getpixel((540, 269)), (255, 255, 255, 255))

    def test_visible_region_is_clipped_without_allocating_giant_layers(self):
        source = Image.new("RGB", (6000, 1), "red")
        source.paste("blue", (3000, 0, 6000, 1))
        resize = Image.Image.resize

        def bounded_resize(image, size, *args, **kwargs):
            self.assertLessEqual(max(size), 1080)
            return resize(image, size, *args, **kwargs)

        with patch.object(Image.Image, "resize", bounded_resize):
            out = c.build_composite_frame("1:1", source,
                                          product_transform=c.LayerTransform(mode="fill"))
        self.assertGreater(out.getpixel((30, 540))[0], 200)
        self.assertGreater(out.getpixel((1050, 540))[2], 200)
        out = c.build_composite_frame("1:1", source, product_transform=c.LayerTransform(offset_y=-5000))
        self.assertEqual(out.getextrema(), ((255, 255),) * 4)

    def test_cropped_layers_share_geometry_and_export_matches_preview(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            product = root / "product.png"
            background = root / "bg.png"
            foreground = root / "fg.png"
            image = Image.new("RGB", (100, 50), "red")
            image.paste("blue", (50, 0, 100, 50))
            image.save(product)
            Image.new("RGB", (20, 30), "yellow").save(background)
            Image.new("RGB", (50, 20), "lime").save(foreground)
            bg, fg = c.load_layers("1:1", background, foreground)
            settings = dict(
                background_transform=c.LayerTransform(mode="fill"),
                foreground_transform=c.LayerTransform(offset_x=270, scale=0.25, crop=(0, 0, 0.5, 1)),
            )
            moved = c.LayerTransform(-270, 0, 0.5, crop=(0.5, 0, 1, 1))
            preview = c.build_composite("1:1", product, bg, fg, product_transform=moved, **settings)
            self.assertEqual(preview.getpixel((0, 540)), (0, 0, 255, 255))
            self.assertEqual(preview.getpixel((540, 540)), (255, 255, 0, 255))
            self.assertEqual(preview.getpixel((810, 640)), (0, 255, 0, 255))
            self.assertEqual(preview.getpixel((810, 660)), (255, 255, 0, 255))
            self.assertEqual(preview.getpixel((0, 0)), (255, 255, 0, 255))
            [(current, total, written)] = c.batch_composite(
                "1:1", product, root / "out", background, foreground,
                product_transforms={product: moved}, **settings,
            )
            self.assertEqual((current, total), (1, 1))
            with Image.open(written) as result:
                self.assertEqual(result.tobytes(), preview.tobytes())

    def test_batch_resamples_shared_layers_once_preserving_translucency(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            products = root / "products"
            products.mkdir()
            for name in ("a.png", "b.png"):
                Image.new("RGBA", (10, 20), (40, 90, 50, 136)).save(products / name)
            bg = root / "bg.png"
            fg = root / "fg.png"
            Image.new("RGBA", (160, 56), (50, 60, 70, 221)).save(bg)
            Image.new("RGBA", (98, 17), (128, 30, 100, 79)).save(fg)
            settings = dict(
                background_transform=c.LayerTransform(mode="fill"),
                foreground_transform=c.LayerTransform(offset_y=-15, scale=0.8),
            )
            preview = c.build_composite("1:1", products / "a.png", *c.load_layers("1:1", bg, fg),
                                        **settings)
            resampled = []
            resize = Image.Image.resize

            def count_resize(image, size, *args, **kwargs):
                if image.mode == "RGBA":
                    resampled.append(image.size)
                return resize(image, size, *args, **kwargs)

            with patch.object(Image.Image, "resize", count_resize):
                generated = list(c.batch_composite("1:1", products, root / "out", bg, fg, **settings))
            self.assertEqual(len(generated), 2)
            for _, _, path in generated:
                with Image.open(path) as out:
                    self.assertEqual(out.tobytes(), preview.tobytes())
            self.assertEqual(resampled.count((160, 56)), 1)
            self.assertEqual(resampled.count((98, 17)), 1)

    def test_exif_orientation_applies_before_source_crop(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "vertical.jpg"
            exif = Image.Exif()
            exif[274] = 6
            Image.new("RGB", (80, 40), "red").save(path, exif=exif)
            self.assertEqual(c.open_product_image(path).size, (40, 80))
            self.assertEqual(c.load_layer(path, "1:1", "後景底圖", (0, 40, 40, 80)).size, (40, 40))
            result = c.build_composite("1:1", path)
            self.assertEqual(result.getpixel((200, 540)), (255, 255, 255, 255))
            self.assertLess(result.getpixel((540, 50))[1], 8)
