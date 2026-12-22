"""Pixel-level checks for the rendered text layer on previews and exported media."""
from pathlib import Path
import subprocess
import tempfile
import unittest

import imageio_ffmpeg
from PIL import Image

from core import compositor, video
from ui.worker import CompositeWorker


class TextOverlayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.product = self.root / "商品.png"
        Image.new("RGB", (64, 64), "red").save(self.product)
        self.ink = Image.new("RGBA", (1080, 1080))
        # A black T over the product, with a single half-covered edge pixel.
        self.ink.paste("black", (250, 400, 410, 440))
        self.ink.paste("black", (310, 440, 350, 550))
        self.ink.putpixel((249, 400), (0, 0, 0, 128))

    def test_repainting_text_does_not_change_cached_pixels(self):
        for mode, white, gray in (
            ("RGBA", (255, 255, 255, 255), (127, 127, 127, 255)),
            ("RGB", (255, 255, 255), (127, 127, 127)),
        ):
            with self.subTest(mode=mode):
                base = Image.new(mode, self.ink.size, "white")
                painted = compositor.apply_text_overlay(base, self.ink)
                self.assertEqual(painted.getpixel((249, 400)), gray)
                self.assertEqual(painted.getpixel((0, 0)), white)
                self.assertEqual(base.getpixel((330, 500)), white)
                self.assertEqual(self.ink.getpixel((249, 400)), (0, 0, 0, 128))
                cleared = compositor.apply_text_overlay(base, None)
                self.assertEqual(cleared.getpixel((330, 500)), white)

    def test_preview_places_text_above_foreground_even_without_product(self):
        foreground = Image.new("RGBA", self.ink.size, "blue")
        for image in (
            compositor.build_layer_preview("1:1", foreground=foreground, text_overlay=self.ink),
            compositor.build_composite("1:1", self.product, foreground=foreground, text_overlay=self.ink),
        ):
            self.assertEqual(image.getpixel((330, 500)), (0, 0, 0, 255))
            self.assertEqual(image.getpixel((249, 400)), (0, 0, 127, 255))
            self.assertEqual(image.getpixel((225, 400)), (0, 0, 255, 255))

    def test_preview_accepts_only_text_over_white_or_over_product(self):
        blank = compositor.build_layer_preview("1:1", text_overlay=self.ink)
        photo = compositor.build_composite("1:1", self.product, text_overlay=self.ink)
        for image in (blank, photo):
            self.assertEqual(image.getpixel((330, 500)), (0, 0, 0, 255))
        self.assertEqual(blank.getpixel((0, 0)), (255, 255, 255, 255))
        self.assertEqual(photo.getpixel((0, 0)), (255, 0, 0, 255))
        self.assertEqual(blank.getpixel((225, 400)), (255, 255, 255, 255))
        self.assertEqual(photo.getpixel((225, 400)), (255, 0, 0, 255))

    def test_rejects_mismatched_or_nontransparent_format_without_partial_output(self):
        output = self.root / "output"
        for bad in (Image.new("RGBA", (1080, 1920)), Image.new("RGB", (1080, 1080))):
            with self.subTest(mode=bad.mode):
                with self.assertRaisesRegex(ValueError, "文字"):
                    list(compositor.batch_composite("1:1", self.product, output, text_overlay=bad))
                self.assertFalse(list(output.glob("*")))

    def test_product_without_extra_layers_exports_the_same_as_preview(self):
        preview = compositor.build_composite("1:1", self.product)
        [(_, _, path)] = compositor.batch_composite("1:1", self.product, self.root / "output")
        with Image.open(path) as image:
            self.assertEqual(image.size, (1080, 1080))
            self.assertEqual(image.tobytes(), preview.tobytes())

    def test_worker_preserves_overlay_on_image_and_every_video_frame_with_audio(self):
        clip = self.root / "影片.mp4"
        output = self.root / "output"
        ffmpeg = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error"]
        subprocess.run(ffmpeg + [
            "-f", "lavfi", "-i", "color=red:s=64x64:r=8:d=0.5",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=0.5",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(clip),
        ], check=True, timeout=30)
        worker = CompositeWorker("1:1", self.root, output, text_overlay=self.ink)
        errors = []
        worker.error.connect(errors.append)
        worker.run()
        self.assertEqual(errors, [])
        with Image.open(output / "商品_套框.png") as image:
            self.assertEqual(image.getpixel((330, 500)), (0, 0, 0, 255))
            self.assertEqual(image.getpixel((225, 400)), (255, 0, 0, 255))

        exported = output / "影片_套框.mp4"
        frames = list(video.iter_frames(exported))
        self.assertEqual(len(frames), 4)
        for frame in frames:
            self.assertLess(max(frame.getpixel((330, 500))), 15)
            self.assertGreater(frame.getpixel((225, 400))[0], 240)

        def audio(path):
            return subprocess.check_output(ffmpeg + [
                "-i", str(path), "-map", "0:a:0", "-t", "0.4", "-f", "s16le", "pipe:1",
            ], timeout=30)

        captured = audio(exported)
        self.assertTrue(any(captured))
        self.assertEqual(captured, audio(clip))
