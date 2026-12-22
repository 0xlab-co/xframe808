"""Composite preview, product rail and per-product adjustments."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QPointF, QRectF, QSizeF, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from core.compositor import IDENTITY_TRANSFORM, LayerTransform
from ui import theme
from ui.thumbnail_strip import ThumbnailStrip
from ui.image_canvas import ImageCanvas
from ui.inline_crop import InlineCropCanvas
from ui.widgets import TransformPanel, button, icon, label


class _Canvas(ImageCanvas):
    settle_edits = Signal()
    sampled = Signal(QColor)
    text_selected = Signal(int)
    text_moved = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._art = QSvgRenderer(str(theme.ASSETS / "xframe.svg"), self)
        self._sampling = False
        self.text_boxes = []
        self._selected = -1
        self._drag_offset = None
        self.setMouseTracking(True)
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
        self.select_image(None)
        self.pictures.clear()
        self.overlay = None
        self.set_text_boxes([], -1)
        self._status = message
        self._status_error = error
        self.setAccessibleDescription(message)
        self.setToolTip(message if error else "")
        self.update()

    def _fit_rect(self) -> QRectF:
        available = QSizeF(self.size())
        if self.pictures:
            available -= QSizeF(18, 18)
        size = QSizeF(*self._aspect_ratio).scaled(available, Qt.AspectRatioMode.KeepAspectRatio)
        fitted = QRectF(0, 0, size.width(), size.height())
        fitted.moveCenter(QRectF(self.rect()).center())
        return fitted

    def set_text_boxes(self, boxes, index):
        self.text_boxes = boxes
        self._selected = index
        if not boxes:
            self._drag_offset = None
            self.unsetCursor()
        self.update()

    def _to_canvas(self, pos):
        fit = self._fit_rect()
        return QPointF((pos.x()-fit.left()) * self._aspect_ratio[0] / fit.width(),
                       (pos.y()-fit.top()) * self._aspect_ratio[1] / fit.height())

    def _hit(self, pos):
        if not self.text_boxes or not self._fit_rect().contains(pos):
            return -1
        point = self._to_canvas(pos)
        for i in reversed(range(len(self.text_boxes))):
            box = self.text_boxes[i]
            if not box.isEmpty() and box.adjusted(-4, -4, 4, 4).contains(point):
                return i
        return -1

    def set_sampling(self, on):
        self._sampling = on
        self.update()
        self._drag_offset = None
        if on:
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.unsetCursor()

    def mousePressEvent(self, event):
        self.settle_edits.emit()
        if self._sampling:
            pos = event.position()
            if (self._pixmap is not None and self._fit_rect().contains(pos)
                    and event.button() == Qt.MouseButton.LeftButton):
                point = self._to_canvas(pos)
                image = self._pixmap.toImage()
                x = min(int(point.x()), image.width()-1)
                y = min(int(point.y()), image.height()-1)
                self.sampled.emit(image.pixelColor(x, y))
            return
        if self._handle(event.position()) in ("nw", "ne", "sw", "se"):
            return super().mousePressEvent(event)
        i = self._hit(event.position())
        if event.button() == Qt.MouseButton.LeftButton and i >= 0:
            # Switching to the text tab can resize the canvas mid-gesture.
            self._drag_offset = (self.text_boxes[i].topLeft(), event.globalPosition())
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.text_selected.emit(i)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._sampling:
            return
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            origin, start = self._drag_offset
            pos = origin + (event.globalPosition() - start) * (self._aspect_ratio[0] / self._fit_rect().width())
            self.text_moved.emit(pos.x(), pos.y())
        elif not self.drag and self._handle(event.position()) in (None, "move") and self._hit(event.position()) >= 0:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self.unsetCursor()
            return
        super().mouseReleaseEvent(event)

    def _draw_selection(self, painter):
        if not 0 <= self._selected < len(self.text_boxes):
            return
        box = self.text_boxes[self._selected]
        if box.isEmpty():
            return
        fit = self._fit_rect()
        scale = fit.width() / self._aspect_ratio[0]
        rect = QRectF(fit.x()+box.x()*scale, fit.y()+box.y()*scale,
                      box.width()*scale, box.height()*scale).adjusted(-3, -3, 3, 3)
        painter.save()
        painter.setClipRect(fit.adjusted(-3, -3, 3, 3))
        painter.setPen(QPen(QColor("#bbffffff"), 3))
        painter.drawRoundedRect(rect, 3, 3)
        painter.setPen(QPen(QColor(theme.ACCENT), 1.3))
        painter.drawRoundedRect(rect, 3, 3)
        painter.restore()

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
            area = QRectF(0, y, self.width(), art_height)
            photo = self._art.boundsOnElement("photos")
            if not photo.isEmpty():
                scale = min(area.width() / photo.width(), area.height() / photo.height(), 1.0)
                photo.setSize(photo.size() * scale)
                photo.moveCenter(area.center())
                self._art.render(painter, "photos", photo)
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
            if self.drag:
                self.draw_draft(painter)
            else:
                painter.drawPixmap(self._fit_rect(), self._pixmap, QRectF(self._pixmap.rect()))
            if not self._sampling:
                self.draw_handles(painter)
                self._draw_selection(painter)
        elif self._status:
            self._draw_status(painter)
        painter.end()


class PreviewPane(QFrame):
    thumbnail_clicked = Signal(str)
    product_transform_changed = Signal(LayerTransform)
    apply_product_transform_to_all_requested = Signal()
    crop_mode_changed = Signal(bool)
    layer_selected = Signal(str)
    edit_media = Signal()

    def __init__(self, parent=None, *, product_panel=None):
        super().__init__(parent)
        self.setObjectName("PreviewPane")
        self.setStyleSheet(
            f"#PreviewPane {{ background: {theme.BG_PANEL}; border: none; border-radius: 20px; }}"
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 16, 22, 16)
        self.workspace = QWidget()
        outer.addWidget(self.workspace)
        root = QVBoxLayout(self.workspace)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        self._crop_page = self._build_crop_page()
        outer.addWidget(self._crop_page)
        self._crop_page.hide()
        self.cropping = False

        header = QHBoxLayout()
        title = QLabel("合成預覽")
        title.setStyleSheet(f"color: {theme.TEXT_PRIMARY}; font-size: 16px; font-weight: 600;")
        title.setMinimumHeight(36)
        header.addWidget(title)
        header.addStretch()
        self.layer_buttons = {}
        group = QButtonGroup(self)
        self._layer_group = group
        for key, name, glyph in (("foreground", "前景", "front"), ("product", "商品", "image"),
                                 ("background", "後景", "layers")):
            btn = self._choice(name, "調整" + name + "的位置與大小", glyph,
                               lambda checked=False, key=key: self.layer_selected.emit(key))
            group.addButton(btn)
            header.addWidget(btn)
            btn.hide()
            self.layer_buttons[key] = btn
        header.addStretch()
        self._dim_label = QLabel()
        self._dim_label.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: 13px;")
        header.addWidget(self._dim_label)
        root.addLayout(header)

        self._canvas = _Canvas()
        root.addWidget(self._canvas, 1)
        self._canvas.crop_requested.connect(self.start_crop)
        self.tools = QWidget()
        controls = QHBoxLayout(self.tools)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(5)
        self.fit_button = self._choice("完整顯示", "等比例置中，保留整張圖片", "fit",
                                       lambda: self._place("fit"))
        self.fill_button = self._choice("填滿", "等比例填滿畫布，超出範圍的部分會裁掉", "fill",
                                        lambda: self._place("fill"))
        self.crop_button = button("裁切", "拖曳邊框裁切圖片", self.start_crop)
        self.crop_button.setIcon(icon("crop", 16))
        self.reset_button = button("", "還原目前圖層的裁切、大小和位置", lambda: self._place("reset"))
        self.reset_button.setIcon(icon("refresh", 16))
        self.reset_button.setFixedSize(36, 36)
        self.reset_button.setStyleSheet("padding: 0px;")
        for control in (self.fit_button, self.fill_button, self.crop_button, self.reset_button):
            controls.addWidget(control)
        self._tip = label("拖曳移動  ·  拉角縮放", 12, 400, theme.TEXT_SECONDARY)
        self._tip.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._tip.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        controls.addWidget(self._tip, 1)
        self.tools.hide()
        root.addWidget(self.tools)
        # Keep the canvas still when a press on text switches the sidebar.
        self.text_tools = QWidget()
        text_controls = QHBoxLayout(self.text_tools)
        text_controls.setContentsMargins(0, 0, 0, 0)
        back = button("調整圖片", "返回素材調整圖片", self.edit_media.emit)
        back.setIcon(icon("image", 16))
        text_controls.addWidget(back)
        text_controls.addStretch()
        text_controls.addWidget(label("拖曳文字移動位置", 12, 400, theme.TEXT_SECONDARY))
        self.text_tools.hide()
        root.addWidget(self.text_tools)
        self._thumbnails = ThumbnailStrip()
        self._thumbnails.thumbnail_clicked.connect(self.thumbnail_clicked.emit)
        root.addWidget(self._thumbnails)
        self._product_panel = product_panel or TransformPanel("商品微調", extra_footer_button_text="套用全部")
        self._product_panel.transform_changed.connect(self.product_transform_changed.emit)
        self._product_panel.extra_action_requested.connect(self.apply_product_transform_to_all_requested.emit)
        if product_panel is None:
            root.addWidget(self._product_panel)
        self.set_products([])

    @staticmethod
    def _choice(name, hint, glyph, action):
        btn = button(name, hint, action)
        btn.setCheckable(True)
        if glyph:
            btn.setIcon(icon(glyph, 16))
        btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; padding: 0 9px; color: {theme.TEXT_SECONDARY}; }}
            QPushButton:hover {{ background: {theme.BG_HOVER}; }}
            QPushButton:checked {{ color: {theme.ACCENT}; font-weight: 600; background: {theme.BG_BASE}; }}
        """)
        return btn

    def select_layer(self, key):
        canvas = self._canvas
        canvas.select_image(key)
        selected = canvas.active
        for name, btn in self.layer_buttons.items():
            btn.setVisible(bool(selected) and name in canvas.pictures)
            btn.setChecked(selected == name)
        self.tools.setVisible(bool(selected))
        self.text_tools.setVisible(not selected and bool(canvas.pictures))
        if selected:
            self.show_placement(canvas.pictures[selected].transform)
            canvas.setToolTip("拖曳移動，拉動四角縮放，雙擊裁切。方向鍵微調 1 px，按住 Shift 移動 10 px。")
        elif not canvas._status:
            canvas.setToolTip("")

    def show_placement(self, transform):
        centered = not (transform.offset_x or transform.offset_y) and transform.scale == 1
        self.fit_button.setChecked(centered and transform.mode == "fit")
        self.fill_button.setChecked(centered and transform.mode == "fill")
        self.reset_button.setEnabled(not transform.is_identity)

    def _place(self, mode):
        key = self._canvas.active
        if key:
            initial = self._canvas.pictures[key].transform
            transform = IDENTITY_TRANSFORM if mode == "reset" else LayerTransform(mode=mode, crop=initial.crop)
            self._canvas.image_changed.emit(key, transform, True)

    def _build_crop_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self._crop_heading = label("裁切圖片", 16, 600)
        top.addWidget(self._crop_heading)
        top.addStretch()
        self.crop_canvas = InlineCropCanvas()
        self.free_button = self._choice("自由", "自由調整裁切比例", None, lambda: self._lock(False))
        self.lock_button = self._choice("", "鎖定輸出比例", None, lambda: self._lock(True))
        top.addWidget(self.free_button)
        top.addWidget(self.lock_button)
        layout.addLayout(top)
        layout.addWidget(self.crop_canvas, 1)
        bottom = QHBoxLayout()
        self.cancel_button = button("取消", "取消裁切", lambda: self.finish_crop(False))
        self.apply_button = button("套用裁切", "套用裁切", lambda: self.finish_crop(True))
        self.apply_button.setStyleSheet(f"""
            QPushButton {{background: {theme.ACCENT}; color: {theme.ACCENT_ON}; padding: 0 18px;}}
            QPushButton:hover {{background: {theme.ACCENT_DIM};}}
        """)
        bottom.addWidget(button("重置", "重置裁切框", self._reset_crop))
        bottom.addStretch()
        bottom.addWidget(self.cancel_button)
        bottom.addWidget(self.apply_button)
        layout.addLayout(bottom)
        self.crop_canvas.accepted.connect(lambda: self.finish_crop(True))
        self.crop_canvas.cancelled.connect(lambda: self.finish_crop(False))
        return page

    def _reset_crop(self):
        self.crop_canvas.reset_crop()
        self.crop_canvas.setFocus()

    def _lock(self, locked):
        self.free_button.setChecked(not locked)
        self.lock_button.setChecked(locked)
        self.crop_canvas.set_locked(locked)
        self.crop_canvas.setFocus()

    def start_crop(self):
        self._canvas.settle_edits.emit()
        key = self._canvas.active
        if self.cropping or not key or not self.workspace.isEnabled():
            return
        pic = self._canvas.pictures[key]
        self._crop_heading.setText("裁切" + self.layer_buttons[key].text())
        self.crop_canvas.set_source(pic.draft(), pic.transform.crop, self._canvas.preset.canvas_size,
                                    source_size=pic.image.size)
        self._crop_key = key
        self.cropping = True
        self.workspace.hide()
        self._crop_page.show()
        self.crop_mode_changed.emit(True)
        self._lock(False)

    def finish_crop(self, apply):
        if not self.cropping:
            return
        key = self._crop_key
        crop = self.crop_canvas.crop()
        self.cropping = False
        self._crop_page.hide()
        self.crop_canvas.clear()
        self.workspace.show()
        self.crop_mode_changed.emit(False)
        if apply and key in self._canvas.pictures:
            old = self._canvas.pictures[key].transform
            locked = self.lock_button.isChecked()
            if old.crop != crop or locked:
                mode = "fill" if locked else "fit"
                self._canvas.image_changed.emit(key, LayerTransform(mode=mode, crop=crop), True)
        self._canvas.setFocus()

    def set_preset(self, preset_id: str, canvas_size: tuple[int, int]) -> None:
        self.lock_button.setText("固定 " + preset_id)
        w, h = canvas_size
        self._canvas.set_aspect_ratio(w, h)
        self._dim_label.setText(f"{w} × {h} px")
        self._dim_label.setAccessibleName(f"{preset_id}，{w} × {h} px")

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self._canvas.set_pixmap(pixmap)

    def set_status(self, message: str, *, error: bool = False) -> None:
        self._canvas.set_status(message, error=error)
        self.select_layer(None)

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
