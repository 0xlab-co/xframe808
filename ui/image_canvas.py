"""Direct manipulation in output pixels, with an inexpensive live drag preview."""
from __future__ import annotations

from dataclasses import dataclass, replace

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from core.compositor import LayerTransform, placement, source_box
from ui import theme


def pil_to_qpixmap(image: Image.Image) -> QPixmap:
    rgba = image if image.mode == "RGBA" else image.convert("RGBA")
    data = rgba.tobytes()
    return QPixmap.fromImage(QImage(data, rgba.width, rgba.height, 4 * rgba.width,
                                    QImage.Format.Format_RGBA8888))


@dataclass
class Picture:
    image: Image.Image
    transform: LayerTransform
    pixmap: QPixmap | None = None

    def draft(self):
        if self.pixmap is None:
            img = self.image
            if max(img.size) > 2048:
                ratio = 2048 / max(img.size)
                img = img.resize(tuple(max(1, round(n * ratio)) for n in img.size),
                                 Image.Resampling.BILINEAR)
            self.pixmap = pil_to_qpixmap(img)
        return self.pixmap


@dataclass
class Drag:
    start: QPointF
    rect: QRectF
    initial: LayerTransform
    handle: str


def corners(rect):
    return {"nw": rect.topLeft(), "ne": rect.topRight(),
            "sw": rect.bottomLeft(), "se": rect.bottomRight()}


class ImageCanvas(QWidget):
    # During movement only the draft and fine controls change. Commit once on release.
    image_changed = Signal(str, LayerTransform, bool)
    crop_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.pictures: dict[str, Picture] = {}
        self.active = None
        self.drag = None
        self.overlay = None

    def set_images(self, preset, images, active):
        self.preset = preset
        items = {}
        for key, (image, transform) in images.items():
            if image is not None:
                old = self.pictures.get(key)
                cache = old.pixmap if old and old.image is image else None
                items[key] = Picture(image, transform, cache)
        self.pictures = items
        self.select_image(active)

    def select_image(self, key):
        self.drag = None
        self.active = key if key in self.pictures else None
        self.unsetCursor()
        self.update()

    def _bounds(self, picture, transform=None):
        return QRectF(*placement(self.preset, picture.image.size, transform or picture.transform))

    def _mapped(self, box):
        fit = self._fit_rect()
        k = fit.width() / self.preset.canvas_size[0]
        return QRectF(fit.x() + box.x()*k, fit.y() + box.y()*k, box.width()*k, box.height()*k)

    def image_rect(self):
        if not self.active:
            return QRectF()
        return self._mapped(self._bounds(self.pictures[self.active])).intersected(self._fit_rect())

    def _handle(self, pos):
        rect = self.image_rect()
        if rect.isEmpty():
            return None
        for name, point in corners(rect).items():
            delta = point - pos
            if abs(delta.x()) <= min(10, rect.width() / 3) and abs(delta.y()) <= min(10, rect.height() / 3):
                return name
        return "move" if rect.contains(pos) else None

    def constrain(self, t, key=None):
        pic = self.pictures.get(key or self.active)
        if pic is None:
            return t
        box = self._bounds(pic, t)
        width, height = self.preset.canvas_size
        # Keep a grab area on the canvas even when dragging past its edge.
        mx, my = min(48, box.width()), min(48, box.height())
        dx = max(mx - box.right(), min(0, width - mx - box.left()))
        dy = max(my - box.bottom(), min(0, height - my - box.top()))
        return replace(t, offset_x=round(t.offset_x + dx), offset_y=round(t.offset_y + dy))

    def mousePressEvent(self, event):
        handle = self._handle(event.position())
        if handle and event.button() == Qt.MouseButton.LeftButton:
            pic = self.pictures[self.active]
            self.drag = Drag(self._to_canvas(event.position()), self._bounds(pic), pic.transform, handle)
            if handle == "move":
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def _drag_transform(self, pos):
        drag = self.drag
        delta = self._to_canvas(pos) - drag.start
        t = drag.initial
        if drag.handle == "move":
            return self.constrain(replace(t, offset_x=t.offset_x + round(delta.x()),
                                           offset_y=t.offset_y + round(delta.y())))
        # Scale about the opposite corner. Project onto the diagonal so that
        # a horizontal or vertical motion never stretches the original image.
        opposite = {"nw": "se", "se": "nw", "ne": "sw", "sw": "ne"}[drag.handle]
        visible = drag.rect.intersected(QRectF(0, 0, *self.preset.canvas_size))
        anchor = corners(visible)[opposite]
        diagonal = corners(visible)[drag.handle] - anchor
        change = QPointF.dotProduct(delta, diagonal) / QPointF.dotProduct(diagonal, diagonal)
        zoom = max(10, min(500, round(t.scale * (1 + change) * 100)))
        t = replace(t, scale=zoom / 100)
        resized = self._bounds(self.pictures[self.active], t)
        # When a large image spills beyond the canvas, pin the visible
        # corner to the same source pixel instead of anchoring far offscreen.
        u = (anchor.x() - drag.rect.x()) / drag.rect.width()
        v = (anchor.y() - drag.rect.y()) / drag.rect.height()
        shift = anchor - resized.topLeft() - QPointF(u * resized.width(), v * resized.height())
        return self.constrain(replace(t, offset_x=t.offset_x + round(shift.x()),
                                       offset_y=t.offset_y + round(shift.y())))

    def _send(self, t, commit):
        self.pictures[self.active].transform = t
        if commit:
            self.drag = None
            self.unsetCursor()
        self.update()
        self.image_changed.emit(self.active, t, commit)

    def mouseMoveEvent(self, event):
        if self.drag:
            self._send(self._drag_transform(event.position()), False)
            return
        shape = Qt.CursorShape
        cursor = {"move": shape.OpenHandCursor, "se": shape.SizeFDiagCursor, "nw": shape.SizeFDiagCursor,
                  "ne": shape.SizeBDiagCursor, "sw": shape.SizeBDiagCursor}
        self.setCursor(cursor.get(self._handle(event.position()), shape.ArrowCursor))

    def mouseReleaseEvent(self, event):
        if self.drag and event.button() == Qt.MouseButton.LeftButton:
            self._send(self._drag_transform(event.position()), True)
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._handle(event.position()):
            self.drag = None
            self.crop_requested.emit()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if self.drag and event.key() == Qt.Key.Key_Escape:
            self._send(self.drag.initial, True)
            return
        steps = {Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Left: (-1, 0),
                 Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if self.active and event.key() in steps and not self.drag:
            x, y = steps[event.key()]
            n = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            t = self.pictures[self.active].transform
            self._send(self.constrain(replace(t, offset_x=t.offset_x + n*x, offset_y=t.offset_y + n*y)), True)
            return
        super().keyPressEvent(event)

    def draw_draft(self, painter: QPainter):
        fit = self._fit_rect()
        painter.save()
        painter.setClipRect(fit)
        painter.fillRect(fit, Qt.GlobalColor.white)
        for pic in self.pictures.values():
            dest = self._mapped(self._bounds(pic))
            visible = dest.intersected(fit)
            if visible.isEmpty():
                continue
            pix = pic.draft()
            w, h = pic.image.size
            x, y, r, b = source_box((w, h), pic.transform.crop)
            sx, sy = pix.width()/w, pix.height()/h
            kx, ky = (r-x)*sx/dest.width(), (b-y)*sy/dest.height()
            source = QRectF(x*sx + (visible.x()-dest.x())*kx, y*sy + (visible.y()-dest.y())*ky,
                            visible.width()*kx, visible.height()*ky)
            painter.drawPixmap(visible, pix, source)
        if self.overlay is not None:
            painter.drawPixmap(fit, self.overlay, QRectF(self.overlay.rect()))
        painter.restore()

    def draw_handles(self, painter: QPainter):
        rect = self.image_rect()
        if rect.isEmpty():
            return
        painter.save()
        if self.drag:
            center = self._fit_rect().center()
            painter.setPen(QPen(QColor(theme.ACCENT), 1, Qt.PenStyle.DashLine))
            fit = self._fit_rect()
            if abs(rect.center().x() - center.x()) < 1:
                painter.drawLine(QPointF(center.x(), fit.top()), QPointF(center.x(), fit.bottom()))
            if abs(rect.center().y() - center.y()) < 1:
                painter.drawLine(QPointF(fit.left(), center.y()), QPointF(fit.right(), center.y()))
        painter.setPen(QPen(QColor("#CCFFFFFF"), 3))
        painter.drawRect(rect)
        painter.setPen(QPen(QColor(theme.ACCENT), 1.5))
        painter.drawRect(rect)
        painter.setBrush(QColor(theme.BG_BASE))
        for point in corners(rect).values():
            painter.drawRoundedRect(QRectF(point.x()-4.5, point.y()-4.5, 9, 9), 2.5, 2.5)
        painter.restore()
