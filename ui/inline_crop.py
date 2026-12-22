"""Non-destructive crop selection in the preview pane."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from core.compositor import NormalizedCrop, source_box
from ui import theme


class InlineCropCanvas(QWidget):
    accepted = Signal()
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(160, 68)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAccessibleName("裁切範圍")
        self.setAccessibleDescription("拖曳邊角調整大小，拖曳框內移動。按 Enter 套用，Esc 取消。")
        self.clear()

    def clear(self):
        self._pixmap = QPixmap()
        self._bounds = QRectF()
        self._rect = QRectF()
        self._locked = False
        self._drag = None
        self.unsetCursor()
        self.update()

    def set_source(self, pixmap: QPixmap, crop: NormalizedCrop | None,
                   canvas_size: tuple[int, int], source_size: tuple[int, int] | None = None):
        self.clear()
        self._pixmap = pixmap
        self._target = QSizeF(*canvas_size)
        if pixmap.isNull():
            return
        # Work in original pixels even if painting a reduced preview.
        w, h = source_size or pixmap.size().toTuple()
        self._bounds = QRectF(0, 0, w, h)
        left, top, right, bottom = crop or (0, 0, 1, 1)
        self._rect = QRectF(QPointF(left * w, top * h), QPointF(right * w, bottom * h))

    def crop(self) -> NormalizedCrop | None:
        if self._pixmap.isNull():
            return None
        rect = self._rect.intersected(self._bounds)
        if rect == self._bounds:
            return None
        return (rect.left() / self._bounds.width(), rect.top() / self._bounds.height(),
                rect.right() / self._bounds.width(), rect.bottom() / self._bounds.height())

    def reset_crop(self):
        self._rect = QRectF(self._bounds)
        self.set_locked(self._locked)

    def set_locked(self, locked: bool):
        self._drag = None
        self._locked = locked
        if locked and not self._rect.isEmpty():
            center = self._rect.center()
            self._rect.setSize(self._target.scaled(self._rect.size(), Qt.AspectRatioMode.KeepAspectRatio))
            self._rect.moveCenter(center)
        self.update()

    def _display_rect(self):
        available = QSizeF(max(1, self.width() - 28), max(1, self.height() - 28))
        size = self._bounds.size().scaled(available, Qt.AspectRatioMode.KeepAspectRatio)
        display = QRectF(QPointF(), size)
        display.moveCenter(QRectF(self.rect()).center())
        return display

    def _selection(self):
        display = self._display_rect()
        scale = display.width() / self._bounds.width()
        return QRectF(display.topLeft() + self._rect.topLeft() * scale, self._rect.size() * scale)

    def _hit(self, point):
        if self._pixmap.isNull():
            return None
        rect = self._selection()
        if not rect.adjusted(-10, -10, 10, 10).contains(point):
            return None
        # Keep a draggable center even when the selection is very small.
        dx = point.x() - rect.center().x()
        dy = point.y() - rect.center().y()
        x = 0 if abs(dx) < max(rect.width() / 4, rect.width() / 2 - 10) else (1 if dx > 0 else -1)
        y = 0 if abs(dy) < max(rect.height() / 4, rect.height() / 2 - 10) else (1 if dy > 0 else -1)
        return x, y

    def _hover(self, point):
        handle = self._hit(point)
        if handle is None:
            self.unsetCursor()
            return
        x, y = handle
        if x and y:
            cursor = Qt.CursorShape.SizeFDiagCursor if x == y else Qt.CursorShape.SizeBDiagCursor
        elif x:
            cursor = Qt.CursorShape.SizeHorCursor
        elif y:
            cursor = Qt.CursorShape.SizeVerCursor
        else:
            cursor = Qt.CursorShape.OpenHandCursor
        self.setCursor(cursor)

    def _move(self, rect, delta):
        self._rect = QRectF(rect)
        self._rect.moveLeft(max(0, min(rect.left() + delta.x(), self._bounds.width() - rect.width())))
        self._rect.moveTop(max(0, min(rect.top() + delta.y(), self._bounds.height() - rect.height())))

    def _resize(self, rect, handle, delta, scale):
        x, y = handle
        w, h = rect.width(), rect.height()
        center = rect.center()
        # Opposite corner stays fixed. A side handle expands the other axis
        # equally on both sides when the output ratio is locked.
        image_w, image_h = self._bounds.width(), self._bounds.height()
        max_w = (image_w - rect.left() if x > 0 else rect.right() if x < 0
                 else 2 * min(center.x(), image_w - center.x()))
        max_h = (image_h - rect.top() if y > 0 else rect.bottom() if y < 0
                 else 2 * min(center.y(), image_h - center.y()))
        minimum = max(1, 24 * scale)
        new_w, new_h = w + x * delta.x(), h + y * delta.y()
        if self._locked:
            # Project the drag onto the allowed diagonal (or the chosen axis).
            axis = QPointF(x * w, y * h)
            factor = 1 + QPointF.dotProduct(delta, axis) / QPointF.dotProduct(axis, axis)
            factor = min(max_w / w, max_h / h, max(factor, min(1, minimum / min(w, h))))
            new_w, new_h = w * factor, h * factor
        else:
            new_w = max(min(w, minimum), min(new_w, max_w))
            new_h = max(min(h, minimum), min(new_h, max_h))
        self._rect = QRectF(0, 0, new_w, new_h)
        self._rect.moveCenter(center + QPointF(x * (new_w - w) / 2, y * (new_h - h) / 2))

    def _drag_to(self, point):
        handle, start, rect = self._drag
        scale = self._bounds.width() / self._display_rect().width()
        delta = (point - start) * scale
        if handle == (0, 0):
            self._move(rect, delta)
        else:
            self._resize(rect, handle, delta, scale)
        self.update()

    def mousePressEvent(self, event):
        handle = self._hit(event.position())
        if handle is None or event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        self._drag = (handle, event.position(), self._rect)
        if handle == (0, 0):
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._drag:
            self._drag_to(event.position())
        else:
            self._hover(event.position())

    def mouseReleaseEvent(self, event):
        if self._drag and event.button() == Qt.MouseButton.LeftButton:
            self._drag_to(event.position())
            self._drag = None
            self._hover(event.position())

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._hit(event.position()) == (0, 0):
            self._drag = None
            self.accepted.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not self._pixmap.isNull():
            self.accepted.emit()
        else:
            return super().keyPressEvent(event)

    def paintEvent(self, event):
        if self._pixmap.isNull():
            return
        with QPainter(self) as painter:
            painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            display, rect = self._display_rect(), self._selection()
            painter.fillRect(display, QColor(theme.BG_BASE))
            painter.drawPixmap(display, self._pixmap, QRectF(self._pixmap.rect()))
            shade = QPainterPath()
            shade.addRect(display)
            shade.addRect(rect)
            painter.fillPath(shade, QColor(20, 30, 24, 142))
            self._draw_frame(painter, rect)
            self._draw_size(painter, rect)

    def _draw_frame(self, painter, rect):
        if min(rect.width(), rect.height()) > 54:
            for color, weight in (("#65242D29", 2), ("#D9FFFFFF", 1)):
                painter.setPen(QPen(QColor(color), weight))
                for t in (1 / 3, 2 / 3):
                    x, y = rect.x() + rect.width() * t, rect.y() + rect.height() * t
                    painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
                    painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        painter.setPen(QPen(QColor("white"), 3.5))
        painter.drawRect(rect)
        painter.setPen(QPen(QColor(theme.ACCENT), 1.5))
        painter.drawRect(rect)
        painter.setBrush(QColor(theme.ACCENT))
        painter.setPen(QPen(QColor("white"), 1.5))
        for corner in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()):
            painter.drawEllipse(corner, 5, 5)
        if rect.width() > 54:
            for y in (rect.top(), rect.bottom()):
                painter.drawRoundedRect(QRectF(rect.center().x() - 10, y - 3, 20, 6), 3, 3)
        if rect.height() > 54:
            for x in (rect.left(), rect.right()):
                painter.drawRoundedRect(QRectF(x - 3, rect.center().y() - 10, 6, 20), 3, 3)

    def _draw_size(self, painter, rect):
        # Only use spare room outside the crop, leaving its contents unobstructed.
        left, top, right, bottom = source_box(self._bounds.size().toSize().toTuple(), self.crop())
        text = f"{right - left} × {bottom - top} px"
        font = painter.font()
        font.setPixelSize(12)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance(text) + 22
        if width > self.width():
            return
        badge = QRectF(0, 0, width, 26)
        badge.moveLeft(max(0, min(rect.center().x() - width / 2, self.width() - width)))
        if rect.bottom() + 40 <= self.height():
            badge.moveTop(rect.bottom() + 11)
        elif rect.top() >= 40:
            badge.moveBottom(rect.top() - 11)
        else:
            return
        painter.setBrush(QColor(theme.BG_BASE))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(badge, 13, 13)
        painter.setPen(QColor(theme.TEXT_PRIMARY))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
