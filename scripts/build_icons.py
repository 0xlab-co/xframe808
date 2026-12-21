"""Compile the app's shared SVG into window, Dock and Windows icon resources on macOS."""
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def build():
    svg = QSvgRenderer(str(ASSETS / "xframe.svg"))
    if not svg.isValid() or not svg.elementExists("photos"):
        raise ValueError("The app icon must contain the preview's photos group.")
    with TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "xframe.iconset"
        iconset.mkdir()
        windows = (16, 24, 32, 48, 64, 128, 256)
        mac = (16, 32, 128, 256, 512)
        png = {}
        for size in sorted(set(windows) | set(mac) | {n * 2 for n in mac}):
            canvas = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
            canvas.fill(Qt.GlobalColor.transparent)
            with QPainter(canvas) as painter:
                svg.render(painter)
            frame = Path(tmp) / f"{size}.png"
            if not canvas.save(str(frame)):
                raise OSError(f"Could not render the {size}px icon")
            png[size] = frame.read_bytes()
        for size in mac:
            for scale, suffix in ((1, ""), (2, "@2x")):
                (iconset / f"icon_{size}x{size}{suffix}.png").write_bytes(png[size * scale])
        subprocess.run(["iconutil", "-c", "icns", "-o", str(ASSETS / "xframe.icns"), str(iconset)], check=True)
        (ASSETS / "xframe.png").write_bytes(png[1024])
        # ICO supports individual PNG frames. A zero width or height encodes 256.
        with (ASSETS / "xframe.ico").open("wb") as out:
            out.write(struct.pack("<HHH", 0, 1, len(windows)))
            offset = 6 + 16 * len(windows)
            for size in windows:
                length = len(png[size])
                out.write(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, length, offset))
                offset += length
            for size in windows:
                out.write(png[size])


if __name__ == "__main__":
    build()
