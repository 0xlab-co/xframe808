"""Rasterize static, self-contained SVG artwork for preview and batch export."""
from __future__ import annotations

from io import StringIO
from math import isfinite
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from PIL import Image
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer, QtSvg


_MAX_BYTES = 8 * 1024 * 1024
_SVG_NS = "{http://www.w3.org/2000/svg}"
_ELEMENTS = {
    "svg", "title", "desc", "g", "defs", "rect", "path", "circle", "ellipse",
    "polygon", "polyline", "line", "linearGradient", "radialGradient", "stop",
}


def _check_element(element: ET.Element, depth: int) -> None:
    name = element.tag.removeprefix(_SVG_NS)
    if depth == 1 and name != "svg":
        raise ValueError("請選擇有效的 SVG 圖檔。")
    if name in {"text", "tspan", "textPath"}:
        raise ValueError("SVG 含有可編輯文字。請將文字轉成外框，或改用透明 PNG。")
    if name not in _ELEMENTS or (depth > 1 and name == "svg"):
        raise ValueError("SVG 僅支援靜態圖形與漸層。請展開外觀，或改用透明 PNG。")
    for attribute, value in element.attrib.items():
        key = attribute.rsplit("}", 1)[-1].lower()
        if key in {"href", "src", "style", "class", "filter", "mask", "clip-path"} or key.startswith("on"):
            raise ValueError("SVG 含有不支援的樣式或連結。請改用簡單的圖形屬性，或匯出透明 PNG。")
        if re.search(r"url\s*\(", value, re.I) and not re.fullmatch(r"url\(#[\w.-]+\)", value.strip()):
            raise ValueError("SVG 僅支援檔案內的漸層，請移除外部連結。")


def _read_outline(path: Path) -> bytes:
    with path.open("rb") as source:
        data = source.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("SVG 超過 8 MB，請簡化路徑或改用透明 PNG。")
    try:
        text = data.decode("utf-8-sig")
        if "\x00" in text or re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet", text, re.I):
            raise ValueError("請使用不含 DTD 與外部資源的 SVG。")
        depth = count = 0
        for event, element in ET.iterparse(StringIO(text), events=("start", "end")):
            if event == "start":
                depth += 1
                count += 1
                if depth > 64 or count > 50000:
                    raise ValueError("SVG 結構過於複雜，請簡化路徑或改用透明 PNG。")
                _check_element(element, depth)
            else:
                element.clear()
                depth -= 1
    except (UnicodeError, ET.ParseError) as exc:
        raise ValueError("無法讀取 SVG，請確認檔案完整且使用 UTF-8。") from exc
    return data


def render_svg_layer(path: Path, long_edge: int) -> Image.Image:
    # Use only local, thread-safe image buffers, never a GUI pixmap in a worker.
    renderer = QSvgRenderer()
    renderer.setOptions(QtSvg.Option.DisableAnimations)
    if not renderer.load(QByteArray(_read_outline(path))) or renderer.animated():
        raise ValueError("無法讀取靜態 SVG 圖檔。")
    view = renderer.viewBoxF()
    width, height = view.width(), view.height()
    if not all(isfinite(v) and v > 0 for v in (width, height)):
        raise ValueError("SVG 缺少有效的畫布尺寸。")
    # The output preset bounds allocation, even for very large SVG coordinates.
    size = tuple(max(1, round(long_edge * (v / max(width, height)))) for v in (width, height))
    pixels = QImage(*size, QImage.Format.Format_ARGB32_Premultiplied)
    pixels.fill(Qt.GlobalColor.transparent)
    with QPainter(pixels) as painter:
        renderer.render(painter)
    rgba = pixels.convertToFormat(QImage.Format.Format_RGBA8888)
    return Image.frombytes("RGBA", size, bytes(rgba.constBits()))
