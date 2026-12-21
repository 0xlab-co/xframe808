"""Composite preview, product rail and per-product adjustments."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QRectF, QSizeF, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from core.compositor import IDENTITY_TRANSFORM, LayerTransform
from ui import theme
from ui.thumbnail_strip import ThumbnailStrip
from ui.widgets import TransformPanel


def _draw_photos(painter: QPainter, area: QRectF) -> None:
    """A small stack of paper prints, used only before a preview is available."""
    painter.save()
    painter.translate(area.center())
    scale = min(area.width() / 176, area.height() / 134, 1.0)
    painter.scale(scale, scale)
    painter.setPen(Qt.PenStyle.NoPen)
    for angle, x, color in ((-13, -16, theme.PINK), (12, 16, theme.GREEN)):
        painter.save()
        painter.translate(x, -4)
        painter.rotate(angle)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(-58, -43, 116, 86), 12, 12)
        painter.restore()
    painter.translate(0, 10)
    painter.setBrush(QColor(theme.BG_BASE))
    painter.drawRoundedRect(QRectF(-62, -47, 124, 94), 13, 13)
    image = QPainterPath()
    image.addRoundedRect(QRectF(-54, -39, 108, 78), 7, 7)
    painter.setClipPath(image)
    painter.fillPath(image, QColor(theme.BLUE))
    painter.drawEllipse(QRectF(13, -28, 20, 20))
    hill = QPainterPath()
    hill.addEllipse(QRectF(-95, -5, 132, 108))
    painter.fillPath(hill, QColor(theme.GREEN))
    hill = QPainterPath()
    hill.addEllipse(QRectF(-21, 6, 126, 106))
    painter.fillPath(hill, QColor(theme.ACCENT))
    painter.restore()


class _Canvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._aspect_ratio = (1, 1)
        self.setMinimumSize(160, 68)
        self.setAccessibleName("合成預覽")
        self.set_status("加入素材後，這裡會顯示合成預覽")

    def set_aspect_ratio(self, width: int, height: int) -> None:
        self._aspect_ratio = (max(1, width), max(1, height))
        self.update()

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self._pixmap = pixmap
        self._status = None
        self._status_error = False
        self.setAccessibleDescription("")
        self.setToolTip("")
        self.update()

    def set_status(self, message: str, *, error: bool = False) -> None:
        self._pixmap = None
        self._status = message
        self._status_error = error
        self.setAccessibleDescription(message)
        self.setToolTip(message if error else "")
        self.update()

    def _fit_rect(self) -> QRectF:
        size = QSizeF(*self._aspect_ratio).scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        fitted = QRectF(0, 0, size.width(), size.height())
        fitted.moveCenter(QRectF(self.rect()).center())
        return fitted

    def _draw_status(self, painter: QPainter) -> None:
        # Status messages have the entire pane, even for a very narrow portrait canvas.
        font = painter.font()
        font.setPixelSize(14)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        width = self.width() - 12
        lines = self._status.splitlines()
        if len(lines) > 3:
            lines = lines[:2] + [" ".join(lines[2:])]
        lines = [metrics.elidedText(line, Qt.TextElideMode.ElideMiddle, width) for line in lines]
        line_height = max(21, metrics.height())
        text_height = len(lines) * line_height
        art_height = 0 if self._status_error else min(134, self.height() - text_height - 16)
        if art_height < 56:
            art_height = 0
        gap = 16 if art_height else 0
        y = (self.height() - text_height - art_height - gap) / 2
        if art_height:
            _draw_photos(painter, QRectF(0, y, self.width(), art_height))
            y += art_height + gap
        painter.setPen(QColor(theme.DANGER if self._status_error else theme.TEXT_SECONDARY))
        for line in lines:
            painter.drawText(QRectF(0, y, self.width(), line_height), Qt.AlignmentFlag.AlignCenter, line)
            y += line_height

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self._pixmap is not None and not self._pixmap.isNull():
            painter.drawPixmap(self._fit_rect(), self._pixmap, QRectF(self._pixmap.rect()))
        elif self._status:
            self._draw_status(painter)
        painter.end()


class PreviewPane(QFrame):
    thumbnail_clicked = Signal(str)
    product_transform_changed = Signal(LayerTransform)
    apply_product_transform_to_all_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PreviewPane")
        self.setStyleSheet(
            f"#PreviewPane {{ background: {theme.BG_PANEL}; border: none; border-radius: 20px; }}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("合成預覽")
        title.setStyleSheet(f"color: {theme.TEXT_PRIMARY}; font-size: 16px; font-weight: 600;")
        header.addWidget(title)
        header.addStretch()
        self._dim_label = QLabel()
        self._dim_label.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: 13px;")
        header.addWidget(self._dim_label)
        root.addLayout(header)

        self._canvas = _Canvas()
        root.addWidget(self._canvas, 1)
        self._thumbnails = ThumbnailStrip()
        self._thumbnails.thumbnail_clicked.connect(self.thumbnail_clicked.emit)
        root.addWidget(self._thumbnails)
        self._product_panel = TransformPanel(
            "商品微調", "Product adjust", icon_name="sliders", collapsed=True,
            show_subtitle=False, extra_footer_button_text="套用全部",
        )
        self._product_panel.transform_changed.connect(self.product_transform_changed.emit)
        self._product_panel.extra_action_requested.connect(self.apply_product_transform_to_all_requested.emit)
        root.addWidget(self._product_panel)
        self.set_products([])

    def set_preset(self, preset_id: str, canvas_size: tuple[int, int]) -> None:
        w, h = canvas_size
        self._canvas.set_aspect_ratio(w, h)
        self._dim_label.setText(f"{w} × {h} px")
        self._dim_label.setAccessibleName(f"{preset_id}，{w} × {h} px")

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self._canvas.set_pixmap(pixmap)

    def set_status(self, message: str, *, error: bool = False) -> None:
        self._canvas.set_status(message, error=error)

    def set_products(self, paths: list[Path]) -> None:
        self._product_count = len(paths)
        self._thumbnails.set_products(paths)
        if not paths:
            self.set_current_product(None, IDENTITY_TRANSFORM)

    def set_current_product(
        self,
        path: Path | None,
        transform: LayerTransform,
        *,
        expand: bool = True,
    ) -> None:
        self._thumbnails.set_selected(str(path) if path else None)
        panel = self._product_panel
        panel.setVisible(path is not None)
        panel.setEnabled(path is not None)
        panel.set_subtitle(path.name if path else "")
        panel.set_transform(transform if path else IDENTITY_TRANSFORM)
        panel.set_extra_action_enabled(path is not None and self._product_count > 1)
        if path is None or expand:
            panel.set_collapsed(path is None)

    def product_panel(self) -> TransformPanel:
        return self._product_panel
