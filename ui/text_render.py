"""Typeset once in output pixels. Only the resulting RGBA image goes to the worker."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
import re

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter

from ui import theme

NOTO = "Noto Sans TC"
WEIGHTS = dict(zip(("Thin", "ExtraLight", "Light", "Regular", "Medium", "SemiBold",
                    "Bold", "ExtraBold", "Black"), range(100, 1000, 100)))


@dataclass
class TextLayer:
    text: str = ""
    family: str = NOTO
    style: str = "Bold"
    size: int = 76
    color: str = "#23382e"
    align: str = "left"
    # Fractional top left, retained when switching output aspect ratios.
    x: float = .63
    y: float = .21


@lru_cache(maxsize=1)
def register_noto():
    path = theme.ASSETS / "fonts/NotoSansTC-Variable.ttf"
    font_id = QFontDatabase.addApplicationFont(str(path))
    if font_id < 0 or NOTO not in QFontDatabase.applicationFontFamilies(font_id):
        raise RuntimeError("無法載入內附 Noto Sans TC 字型，請確認程式檔案完整。")
    return font_id


def font_choices(families):
    """Identify installed families by their actual Qt names, including version suffixes."""
    groups = {"jf 金萱": [], "jf 金萱那提": [], "激燃體": []}
    names = set(families)
    for name in sorted(names, reverse=True):
        # Windows also exposes styles as family aliases with one weight each.
        base = re.sub(r" (?:Book|Italic|Black Italic|" + "|".join(WEIGHTS) + r")$", "", name)
        if base != name and base in names:
            continue
        key = re.sub(r"[\s._-]", "", name.casefold())
        if "jinxuanlatte" in key or "金萱那提" in key:
            groups["jf 金萱那提"].append(name)
        elif key.startswith(("jfjinxuan", "jf金萱", "金萱", "jinxuan")):
            groups["jf 金萱"].append(name)
        elif "burnfont" in key or "激燃體" in key:
            groups["激燃體"].append(name)
    options = [(NOTO, NOTO)]
    for label, names in groups.items():
        if names or label != "jf 金萱那提":
            options.append((label, names[0] if names else None))
            options.extend((name, name) for name in names[1:])
    return options


@lru_cache(maxsize=12)
def noto_font(size, style):
    # Qt on some Windows configurations collapses the nine variable weights
    # into just two. Use the bundled file directly for consistent output.
    font = ImageFont.truetype(str(theme.ASSETS / "fonts/NotoSansTC-Variable.ttf"), size)
    font.set_variation_by_axes([WEIGHTS[style]])
    return font


def make_font(layer: TextLayer) -> QFont:
    font = QFontDatabase.font(layer.family, layer.style, 12)
    font.setFamilies([layer.family, NOTO])
    font.setPixelSize(layer.size)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def _paint_layer(canvas, layer):
    width, height = canvas.size
    # FreeType allocates a temporary mask for the whole line before clipping.
    if len(layer.text) > 4096:
        raise ValueError("文字過長，請將內容分成較短的文字圖層。")
    lines = layer.text.expandtabs(4).split("\n")
    advance = round(1.24 * layer.size)
    runs = []
    bundled = layer.family == NOTO
    if bundled:
        font = noto_font(layer.size, layer.style)
    else:
        font = make_font(layer)
        metrics = QFontMetricsF(font)
    for line in lines:
        if bundled:
            left, top, right, bottom = font.getbbox(line, anchor="ls")
            ink = QRectF(left, top, right-left, bottom-top)
            length = font.getlength(line)
        else:
            ink = metrics.tightBoundingRect(line)
            length = metrics.horizontalAdvance(line)
        left = min(0, math.floor(ink.left()))
        right = max(math.ceil(ink.right()), math.ceil(length))
        if (right-left) * max(ink.height(), layer.size) > 32_000_000:
            raise ValueError("單行文字過長，請換行或縮小字級。")
        runs.append((line, ink, left, right-left))
    line_width = max(run[3] for run in runs)
    top = math.floor(min(i * advance + r[1].top() for i, r in enumerate(runs)))
    bottom = math.ceil(max(i * advance + r[1].bottom() for i, r in enumerate(runs)))
    w, h = line_width + 6, bottom - top + 6
    x = max(0, min(round(layer.x * width), width - w))
    y = max(0, min(round(layer.y * height), height - h))
    factor = {"left": 0, "center": .5, "right": 1}[layer.align]
    # Only allocate pixels that could be visible, even for very long pasted text.
    extent = min(width, w), min(height, h)
    if bundled:
        surface = Image.new("RGBA", extent)
        draw = ImageDraw.Draw(surface)
    else:
        image = QImage(*extent, QImage.Format.Format_RGBA8888)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setFont(font)
        painter.setPen(QColor(layer.color))
    try:
        for i, (line, _, left, length) in enumerate(runs):
            dx = round((line_width-length) * factor) - left + 3
            dy = i * advance - top + 3
            if dy > height + layer.size:
                break
            if bundled:
                draw.text((dx, dy), line, font=font, fill=layer.color, anchor="ls")
            else:
                painter.drawText(QPointF(dx, dy), line)
    finally:
        if not bundled:
            painter.end()
    if not bundled:
        surface = Image.frombytes("RGBA", extent, image.constBits())
    canvas.alpha_composite(surface, (x, y))
    return QRectF(x, y, w, h)


def render_text(layers: list[TextLayer], size: tuple[int, int]):
    if not any(layer.text.strip() for layer in layers):
        return None, []
    canvas = Image.new("RGBA", size)
    boxes = [_paint_layer(canvas, layer) if layer.text.strip() else QRectF() for layer in layers]
    return canvas, boxes
