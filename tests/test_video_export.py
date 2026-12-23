"""End-to-end video tests with synthetic inputs and imageio-ffmpeg."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

import imageio_ffmpeg
from PIL import Image

from core.compositor import LayerTransform, batch_composite, get_layout_preset, open_product_image
from core.video import iter_frames, probe_video


def run_ffmpeg(*args: str) -> bytes:
    return subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error", *args],
        stdout=subprocess.PIPE,
        check=True,
        timeout=30,
    ).stdout


def decode_audio(path: Path) -> bytes:
    return run_ffmpeg(
        "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", "48000", "-f", "s16le", "pipe:1"
    )


class VideoExportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.source = root / "商品 01.mp4"
        self.background = root / "background.png"
        self.output = root / "output"
        Image.new("RGB", (64, 64), (0, 255, 0)).save(self.background)
        # Four frames at 8 fps, switching from red to blue halfway through.
        run_ffmpeg(
            "-f", "lavfi", "-i",
            "color=red:s=64x64:r=8:d=0.5,drawbox=c=blue:t=fill:enable='gte(n,2)'",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=0.5",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(self.source),
        )
        self.progress = []

    def export(self, cancel_check=None):
        return list(batch_composite(
            "1:1", self.source, self.output, background_path=self.background,
            product_transforms={self.source: LayerTransform(mode="safe")},
            frame_progress=lambda current, total, name: self.progress.append((current, total, name)),
            cancel_check=cancel_check,
        ))

    def test_export_composites_all_frames_and_preserves_audio(self):
        output = self.output / "商品 01_套框.mp4"
        self.assertEqual(self.export(), [(1, 1, output)])
        self.assertEqual(list(self.output.iterdir()), [output])
        self.assertEqual(self.progress, [(i, 4, self.source.name) for i in range(1, 5)])

        preset = get_layout_preset("1:1")
        meta = probe_video(output)
        self.assertEqual(meta.size, preset.canvas_size)
        self.assertAlmostEqual(meta.fps, 8)
        left, top, right, bottom = preset.safe_box
        center = ((left + right) // 2, (top + bottom) // 2)
        frames = list(iter_frames(output))
        self.assertEqual(len(frames), 4)
        red, blue, green = (255, 0, 0), (0, 0, 255), (0, 255, 0)
        for frame, color in zip(frames, (red, red, blue, blue)):
            for point, target in [((8, 8), green), (center, color)]:
                # Allow small differences introduced by lossy H.264 encoding.
                for actual, expected in zip(frame.getpixel(point), target):
                    self.assertAlmostEqual(actual, expected, delta=15)

        original = decode_audio(self.source)
        exported = decode_audio(output)
        # Compare 400 ms of decoded audio, allowing for trailing AAC padding.
        length = 48000 * 2 * 4 // 10
        self.assertGreaterEqual(len(exported), length)
        self.assertTrue(any(exported[:length]))
        self.assertEqual(exported[:length], original[:length])

    def test_crop_and_move_without_other_layers_apply_to_every_frame(self):
        self.assertEqual(open_product_image(self.source).size, (64, 64))
        transform = LayerTransform(offset_x=270, crop=(0.5, 0, 1, 1))
        [(_, _, output)] = batch_composite(
            "1:1", self.source, self.output, product_transforms={self.source: transform}
        )
        frames = list(iter_frames(output))
        self.assertEqual(len(frames), 4)
        for frame, channel in zip(frames, (0, 0, 2, 2)):
            self.assertGreater(min(frame.getpixel((500, 540))), 240)
            self.assertGreater(frame.getpixel((580, 540))[channel], 240)
            self.assertLess(frame.getpixel((580, 540))[1], 15)

    def test_svg_foreground_and_background_on_every_frame(self):
        front, back = (self.source.parent / f"{name}.svg" for name in ("front", "back"))
        for path, width, color in ((front, 10, "white"), (back, 100, "lime")):
            path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                f'<rect width="{width}" height="100" fill="{color}"/></svg>'
            )
        [(_, _, output)] = batch_composite(
            "1:1", self.source, self.output, foreground_path=front, background_path=back,
            product_transforms={self.source: LayerTransform(scale=0.5)},
        )
        frames = list(iter_frames(output))
        self.assertEqual(len(frames), 4)
        for frame, channel in zip(frames, (0, 0, 2, 2)):
            self.assertGreater(min(frame.getpixel((40, 540))), 240)
            self.assertGreater(frame.getpixel((980, 540))[1], 240)
            self.assertGreater(frame.getpixel((540, 540))[channel], 240)
        self.assertEqual(decode_audio(output)[:32000], decode_audio(self.source)[:32000])

    def test_cancel_mid_video_leaves_no_partial_or_temporary_files(self):
        self.assertEqual(self.export(cancel_check=lambda: len(self.progress) >= 2), [])
        self.assertEqual(self.progress, [(1, 4, self.source.name), (2, 4, self.source.name)])
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertTrue(self.source.is_file())

    def test_unrelated_file_named_like_a_silent_intermediate_survives(self):
        self.output.mkdir()
        existing = self.output / "商品 01_套框.silent.mp4"
        existing.write_bytes(b"unrelated")
        self.export()
        self.assertTrue(existing.exists())
        self.assertEqual(existing.read_bytes(), b"unrelated")
