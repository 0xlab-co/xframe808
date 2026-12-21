"""Verify the stacked photo artwork in each desktop icon format."""
import unittest

from PIL import Image, ImageColor

from ui import theme


class AppIconTests(unittest.TestCase):
    def check_photo(self, frame):
        width, height = frame.size
        self.assertEqual(width, height)
        self.assertEqual(frame.getpixel((0, 0))[3], 0)
        # Sample within the flat fills, away from antialiased edges.
        for x, y, color in (
            (0.50, 0.19, theme.BG_PANEL), (0.50, 0.50, theme.BLUE),
            (0.35, 0.62, theme.GREEN), (0.62, 0.62, theme.ACCENT),
            (0.60, 0.465, theme.BG_BASE), (0.20, 0.44, theme.PINK),
        ):
            self.assertEqual(frame.getpixel((int(width*x), int(height*y))),
                             ImageColor.getcolor(color, "RGBA"), (width, x, y))

    def test_window_and_mac_use_full_resolution_stack(self):
        with Image.open(theme.ASSETS / "xframe.png") as png, \
             Image.open(theme.ASSETS / "xframe.icns") as mac:
            self.assertEqual(png.size, (1024, 1024))
            self.assertEqual(mac.size, png.size)
            self.check_photo(png)
            self.assertEqual(mac.tobytes(), png.tobytes())

    def test_windows_includes_small_and_large_sizes(self):
        with Image.open(theme.ASSETS / "xframe.ico") as icon:
            self.assertEqual(icon.ico.sizes(), {(n, n) for n in (16, 24, 32, 48, 64, 128, 256)})
            for size in (64, 128, 256):
                self.check_photo(icon.ico.getimage((size, size)))
