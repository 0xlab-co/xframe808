from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable, Literal

from PIL import Image, ImageOps

from core.video import VIDEO_EXTENSIONS, is_video_file

LEGACY_CANVAS_SIZE = (1084, 1084)
LEGACY_SAFE_BOX = (38, 145, 638, 850)
BOX_PADDING = 20
OUTPUT_SUFFIX = "_套框"
SUPPORTED_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
SUPPORTED_EXTENSIONS = SUPPORTED_IMAGE_EXTENSIONS + VIDEO_EXTENSIONS
LAYER_EXTENSIONS = SUPPORTED_IMAGE_EXTENSIONS + (".svg",)
ASPECT_RATIO_TOLERANCE = 0.005
NEAR_WHITE_THRESHOLD = 245
CropBox = tuple[int, int, int, int]
NormalizedCrop = tuple[float, float, float, float]
FrameProgressCallback = Callable[[int, int, str], None]
CancelCheckCallback = Callable[[], bool]


@dataclass(frozen=True)
class LayerTransform:
    offset_x: int = 0
    offset_y: int = 0
    scale: float = 1.0
    mode: Literal["fit", "fill", "safe"] = "fit"
    crop: NormalizedCrop | None = None

    @property
    def is_identity(self) -> bool:
        return self == IDENTITY_TRANSFORM


IDENTITY_TRANSFORM = LayerTransform()


@dataclass(frozen=True)
class LayoutPreset:
    preset_id: str
    canvas_size: tuple[int, int]
    safe_box: tuple[int, int, int, int]

    @property
    def aspect_ratio(self) -> float:
        width, height = self.canvas_size
        return width / height


def scale_box(
    box: tuple[int, int, int, int],
    from_size: tuple[int, int],
    to_size: tuple[int, int],
) -> tuple[int, int, int, int]:
    from_width, from_height = from_size
    to_width, to_height = to_size
    scale_x = to_width / from_width
    scale_y = to_height / from_height
    left, top, right, bottom = box
    return (
        round(left * scale_x),
        round(top * scale_y),
        round(right * scale_x),
        round(bottom * scale_y),
    )


def centered_box(
    canvas_size: tuple[int, int],
    horizontal_margin_ratio: float,
    vertical_margin_ratio: float,
) -> tuple[int, int, int, int]:
    width, height = canvas_size
    margin_x = round(width * horizontal_margin_ratio)
    margin_y = round(height * vertical_margin_ratio)
    return (
        margin_x,
        margin_y,
        width - margin_x,
        height - margin_y,
    )


PRESET_ORDER = ("1:1", "9:16", "16:9", "3:4")

LAYOUT_PRESETS: dict[str, LayoutPreset] = {
    "1:1": LayoutPreset(
        preset_id="1:1",
        canvas_size=(1080, 1080),
        safe_box=scale_box(LEGACY_SAFE_BOX, LEGACY_CANVAS_SIZE, (1080, 1080)),
    ),
    "9:16": LayoutPreset(
        preset_id="9:16",
        canvas_size=(1080, 1920),
        safe_box=centered_box((1080, 1920), 0.10, 0.14),
    ),
    "16:9": LayoutPreset(
        preset_id="16:9",
        canvas_size=(1920, 1080),
        safe_box=centered_box((1920, 1080), 0.11, 0.12),
    ),
    "3:4": LayoutPreset(
        preset_id="3:4",
        canvas_size=(1080, 1440),
        safe_box=centered_box((1080, 1440), 0.10, 0.13),
    ),
}


def get_layout_preset(preset_id: str) -> LayoutPreset:
    try:
        return LAYOUT_PRESETS[preset_id]
    except KeyError as exc:
        raise ValueError(f"不支援的輸出比例：{preset_id}") from exc


def source_box(size: tuple[int, int], crop: NormalizedCrop | None = None) -> CropBox:
    """Resolve a crop in the oriented source, keeping at least one pixel per axis."""
    width, height = size
    if min(width, height) <= 0:
        raise ValueError("圖片尺寸無效。")
    if crop is None:
        return 0, 0, width, height
    left, top, right, bottom = crop
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise ValueError("裁切範圍無效。")
    # Round spans once. Two half-pixel edges can otherwise lose one pixel.
    w = max(1, round((right - left) * width))
    h = max(1, round((bottom - top) * height))
    x = min(width - w, round(left * width))
    y = min(height - h, round(top * height))
    return x, y, x + w, y + h


def placement(
    preset: LayoutPreset,
    size: tuple[int, int],
    transform: LayerTransform = IDENTITY_TRANSFORM,
) -> tuple[int, int, int, int]:
    """Return x, y, width, height in output pixels, before clipping to the canvas."""
    left, top, right, bottom = source_box(size, transform.crop)
    width, height = right - left, bottom - top
    x, y = 0, 0
    area_w, area_h = preset.canvas_size
    if transform.mode == "safe":
        left, top, right, bottom = preset.safe_box
        x, y = left + BOX_PADDING, top + BOX_PADDING
        area_w, area_h = right - left - 2 * BOX_PADDING, bottom - top - 2 * BOX_PADDING
    elif transform.mode not in ("fit", "fill"):
        raise ValueError("圖片置入方式無效。")
    choose = max if transform.mode == "fill" else min
    scale = choose(area_w / width, area_h / height) * transform.scale
    if scale <= 0 or not isfinite(max(width, height) * scale):
        raise ValueError("縮放比例必須為正有限值。")
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    x += (area_w - w) // 2 + transform.offset_x
    y += (area_h - h) // 2 + transform.offset_y
    return x, y, w, h


def apply_crop_box(image: Image.Image, crop_box: CropBox) -> Image.Image:
    width, height = image.size
    left, top, right, bottom = crop_box
    left = max(0, min(width - 1, int(round(left))))
    top = max(0, min(height - 1, int(round(top))))
    right = max(left + 1, min(width, int(round(right))))
    bottom = max(top + 1, min(height, int(round(bottom))))
    if right <= left or bottom <= top:
        raise ValueError("裁切範圍無效。")
    return image.crop((left, top, right, bottom))


def aspect_ratio_matches(
    size: tuple[int, int],
    preset: LayoutPreset,
    tolerance: float = ASPECT_RATIO_TOLERANCE,
) -> bool:
    width, height = size
    if width <= 0 or height <= 0:
        return False
    actual_ratio = width / height
    return abs(actual_ratio - preset.aspect_ratio) / preset.aspect_ratio <= tolerance


def is_near_white(pixel: tuple[int, int, int, int]) -> bool:
    r, g, b, a = pixel
    return a > 0 and r >= NEAR_WHITE_THRESHOLD and g >= NEAR_WHITE_THRESHOLD and b >= NEAR_WHITE_THRESHOLD


def remove_edge_connected_near_white(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    width, height = rgba.size
    if width == 0 or height == 0:
        return rgba

    pixels = rgba.load()
    visited = bytearray(width * height)
    queue: deque[tuple[int, int]] = deque()

    def try_visit(x: int, y: int) -> None:
        if not (0 <= x < width and 0 <= y < height):
            return
        idx = y * width + x
        if visited[idx]:
            return
        visited[idx] = 1
        if is_near_white(pixels[x, y]):
            queue.append((x, y))

    for x in range(width):
        try_visit(x, 0)
        try_visit(x, height - 1)
    for y in range(height):
        try_visit(0, y)
        try_visit(width - 1, y)

    while queue:
        x, y = queue.popleft()
        r, g, b, _ = pixels[x, y]
        pixels[x, y] = (r, g, b, 0)
        for dx, dy in (
            (-1, -1),
            (-1, 0),
            (-1, 1),
            (0, -1),
            (0, 1),
            (1, -1),
            (1, 0),
            (1, 1),
        ):
            try_visit(x + dx, y + dy)

    return rgba


def flatten_on_white(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    white_background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    return Image.alpha_composite(white_background, rgba)


def apply_text_overlay(image: Image.Image, text_overlay: Image.Image | None = None) -> Image.Image:
    """Place the rendered text on the finished canvas, preserving the cached base."""
    if text_overlay is None:
        return image
    if text_overlay.mode != "RGBA" or text_overlay.size != image.size:
        raise ValueError("文字圖層必須是與輸出畫布同尺寸的 RGBA 圖片。")
    if image.mode == "RGB":
        result = image.copy()
        result.paste(text_overlay, mask=text_overlay)
        return result
    return Image.alpha_composite(image, text_overlay)


def load_layer(
    path: Path | None,
    preset_id: str,
    layer_name: str,
    crop_box: CropBox | None = None,
) -> Image.Image | None:
    if path is None:
        return None
    preset = get_layout_preset(preset_id)
    if path.suffix.lower() == ".svg":
        from core.svg_layer import render_svg_layer

        # White vector strokes are artwork. Only apply edge removal to bitmaps.
        layer = render_svg_layer(path, max(preset.canvas_size))
        return apply_crop_box(layer, crop_box) if crop_box is not None else layer
    # Keep the original resolution. Resampling happens once, after placement.
    with Image.open(path) as image:
        ImageOps.exif_transpose(image, in_place=True)
        if crop_box is not None:
            image = apply_crop_box(image, crop_box)
        if layer_name == "前景套框":
            return remove_edge_connected_near_white(image)
        return image.convert("RGBA")


def load_layers(
    preset_id: str,
    background_path: Path | None = None,
    foreground_path: Path | None = None,
    background_crop_box: CropBox | None = None,
    foreground_crop_box: CropBox | None = None,
    *,
    allow_empty: bool = False,
) -> tuple[Image.Image | None, Image.Image | None]:
    if not allow_empty and background_path is None and foreground_path is None:
        raise ValueError("請加入前景套框、後景底圖或文字。")

    background = load_layer(background_path, preset_id, "後景底圖", crop_box=background_crop_box)
    foreground = load_layer(foreground_path, preset_id, "前景套框", crop_box=foreground_crop_box)
    return background, foreground


def _draw_layer(
    canvas: Image.Image,
    preset: LayoutPreset,
    image: Image.Image,
    transform: LayerTransform,
) -> None:
    x, y, width, height = placement(preset, image.size, transform)
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(canvas.width, x + width), min(canvas.height, y + height)
    if x1 <= x0 or y1 <= y0:
        return

    # Trim the explicit crop before filtering so pixels outside it cannot bleed
    # into the selection. Scale only the visible region of oversized layers.
    if transform.crop is not None:
        image = image.crop(source_box(image.size, transform.crop))
    visible = (
        (x0 - x) * image.width / width,
        (y0 - y) * image.height / height,
        (x1 - x) * image.width / width,
        (y1 - y) * image.height / height,
    )
    target = x1 - x0, y1 - y0
    if image.mode not in ("RGBA", "RGB"):
        image = image.convert("RGBA")
    if (width, height) != image.size:
        image = image.resize(target, Image.Resampling.LANCZOS, box=visible)
    elif target != image.size:
        image = image.crop(visible)
    if image.mode == "RGBA":
        canvas.alpha_composite(image, dest=(x0, y0))
    else:
        canvas.paste(image, (x0, y0))


def _prepare_static_layer(
    preset: LayoutPreset,
    layer: Image.Image | None,
    transform: LayerTransform,
) -> Image.Image | None:
    """Apply a shared layer's crop and placement once per batch, including videos."""
    if layer is None or (transform.is_identity and layer.size == preset.canvas_size):
        return layer
    staged = Image.new("RGBA", preset.canvas_size)
    _draw_layer(staged, preset, layer, transform)
    return staged


def open_product_image(product_path: Path) -> Image.Image:
    """Read an oriented still or a video's first frame for the editor."""
    if is_video_file(product_path):
        from core.video import read_first_frame

        return read_first_frame(product_path)
    with Image.open(product_path) as image:
        ImageOps.exif_transpose(image, in_place=True)
        return image.convert("RGBA")


def build_composite_frame(
    preset_id: str,
    product_image: Image.Image | None,
    background: Image.Image | None = None,
    foreground: Image.Image | None = None,
    *,
    background_transform: LayerTransform = IDENTITY_TRANSFORM,
    foreground_transform: LayerTransform = IDENTITY_TRANSFORM,
    product_transform: LayerTransform = IDENTITY_TRANSFORM,
    text_overlay: Image.Image | None = None,
) -> Image.Image:
    preset = get_layout_preset(preset_id)

    canvas = Image.new("RGBA", preset.canvas_size, "white")
    for layer, transform in (
        (background, background_transform),
        (product_image, product_transform),
        (foreground, foreground_transform),
    ):
        if layer is not None:
            _draw_layer(canvas, preset, layer, transform)
    return apply_text_overlay(canvas, text_overlay)


def build_composite(
    preset_id: str,
    product_path: Path,
    background: Image.Image | None = None,
    foreground: Image.Image | None = None,
    *,
    background_transform: LayerTransform = IDENTITY_TRANSFORM,
    foreground_transform: LayerTransform = IDENTITY_TRANSFORM,
    product_transform: LayerTransform = IDENTITY_TRANSFORM,
    text_overlay: Image.Image | None = None,
) -> Image.Image:
    product_image = open_product_image(product_path)
    return build_composite_frame(
        preset_id,
        product_image,
        background=background,
        foreground=foreground,
        background_transform=background_transform,
        foreground_transform=foreground_transform,
        product_transform=product_transform,
        text_overlay=text_overlay,
    )


def build_layer_preview(
    preset_id: str,
    background: Image.Image | None = None,
    foreground: Image.Image | None = None,
    *,
    background_transform: LayerTransform = IDENTITY_TRANSFORM,
    foreground_transform: LayerTransform = IDENTITY_TRANSFORM,
    text_overlay: Image.Image | None = None,
) -> Image.Image:
    if background is None and foreground is None and text_overlay is None:
        raise ValueError("請加入前景套框、後景底圖或文字。")
    return build_composite_frame(
        preset_id,
        None,
        background=background,
        foreground=foreground,
        background_transform=background_transform,
        foreground_transform=foreground_transform,
        text_overlay=text_overlay,
    )


def list_products(input_dir: Path) -> list[Path]:
    return sorted(
        {
            path
            for path in input_dir.iterdir()
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
        }
    )


def list_products_from_source(source: Path) -> list[Path]:
    if source.is_dir():
        return list_products(source)
    if source.is_file() and source.suffix.lower() in SUPPORTED_EXTENSIONS:
        return [source]
    return []


def _process_video_product(
    product_path: Path,
    out_path: Path,
    preset_id: str,
    background: Image.Image | None,
    foreground: Image.Image | None,
    product_transform: LayerTransform,
    frame_progress: FrameProgressCallback | None,
    cancel_check: CancelCheckCallback | None,
    text_overlay: Image.Image | None,
) -> bool:
    """Composite each frame of product_path onto bg/fg and encode to out_path,
    preserving the original audio. Returns False if cancelled, True on success."""
    from core import video

    preset = get_layout_preset(preset_id)
    meta = video.probe_video(product_path)
    fps = meta.fps if meta.fps > 0 else 30.0
    total_frames = meta.frame_count

    cancelled = False
    with TemporaryDirectory(prefix=".xframe-", dir=out_path.parent) as temp:
        temp_silent = Path(temp) / f"silent{out_path.suffix}"
        with video.open_writer(temp_silent, fps=fps, size=preset.canvas_size) as writer:
            for idx, frame in enumerate(video.iter_frames(product_path)):
                composite = build_composite_frame(
                    preset_id,
                    frame,
                    background=background,
                    foreground=foreground,
                    product_transform=product_transform,
                    text_overlay=text_overlay,
                )
                writer.write(composite)
                if frame_progress is not None:
                    frame_progress(idx + 1, total_frames, product_path.name)
                if cancel_check is not None and cancel_check():
                    cancelled = True
                    break

        if cancelled:
            return False

        video.mux_audio(temp_silent, product_path, out_path)
        return True


def _reserve_output(output_dir: Path, product: Path) -> Path:
    """Reserve a fresh output, including when two running batches share a folder."""
    extension = product.suffix.lower() if is_video_file(product) else ".png"
    index = 1
    while True:
        number = "" if index == 1 else f"_{index}"
        path = output_dir / f"{product.stem}{OUTPUT_SUFFIX}{number}{extension}"
        try:
            path.touch(exist_ok=False)
        except FileExistsError:
            index += 1
        else:
            return path


def batch_composite(
    preset_id: str,
    input_dir: Path,
    output_dir: Path,
    background_path: Path | None = None,
    foreground_path: Path | None = None,
    background_crop_box: CropBox | None = None,
    foreground_crop_box: CropBox | None = None,
    *,
    background_transform: LayerTransform = IDENTITY_TRANSFORM,
    foreground_transform: LayerTransform = IDENTITY_TRANSFORM,
    product_transforms: dict[Path, LayerTransform] | None = None,
    text_overlay: Image.Image | None = None,
    frame_progress: FrameProgressCallback | None = None,
    cancel_check: CancelCheckCallback | None = None,
):
    """Generator that yields (current, total, output_path) after each product.

    `product_transforms` maps product Path → per-product `LayerTransform`.
    Products not in the dict use `IDENTITY_TRANSFORM`. Layer transforms apply
    uniformly to every product. The rendered RGBA text overlay stays in canvas
    coordinates above the transformed layers, including on every video frame.

    For video products, per-frame progress can be observed via the optional
    `frame_progress` callback, and mid-video cancellation via `cancel_check`."""
    background, foreground = load_layers(
        preset_id,
        background_path,
        foreground_path,
        background_crop_box=background_crop_box,
        foreground_crop_box=foreground_crop_box,
        allow_empty=True,
    )
    preset = get_layout_preset(preset_id)
    background = _prepare_static_layer(preset, background, background_transform)
    foreground = _prepare_static_layer(preset, foreground, foreground_transform)
    products = list_products_from_source(input_dir)
    total = len(products)
    output_dir.mkdir(parents=True, exist_ok=True)
    product_transforms = product_transforms or {}

    for i, product_path in enumerate(products):
        product_transform = product_transforms.get(product_path, IDENTITY_TRANSFORM)
        out = _reserve_output(output_dir, product_path)
        completed = False
        try:
            if is_video_file(product_path):
                completed = _process_video_product(
                    product_path,
                    out,
                    preset_id,
                    background,
                    foreground,
                    product_transform,
                    frame_progress,
                    cancel_check,
                    text_overlay,
                )
                if not completed:
                    return
            else:
                result = build_composite(
                    preset_id,
                    product_path,
                    background=background,
                    foreground=foreground,
                    product_transform=product_transform,
                    text_overlay=text_overlay,
                )
                result.save(out)
                completed = True
        finally:
            if not completed:
                out.unlink(missing_ok=True)
        yield i + 1, total, out
        if cancel_check is not None and cancel_check():
            return
