"""Interactive saturation/value plane and hue strip."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget


class ColorField(QWidget):
    colorEdited = Signal(QColor)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(146)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._h, self._s, self._v, self._alpha = 0, 0, 255, 255
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self._plane = _Surface(self, hue=False)
        self._hue = _Surface(self, hue=True)
        self._hue.setFixedHeight(28)
        layout.addWidget(self._plane, 1)
        layout.addWidget(self._hue)

    def set_color(self, color: QColor):
        """Synchronize silently, retaining HSV information lost by neutral RGB."""
        if not color.isValid():
            return
        h, s, v, self._alpha = color.getHsv()
        if v and s and h >= 0:
            self._h = h
        if v:
            self._s = s
        self._v = v
        self._plane.update()
        self._hue.update()

    def _edit(self, h, s, v):
        self._h = h % 360
        self._s = max(0, min(255, s))
        self._v = max(0, min(255, v))
        self._plane.update()
        self._hue.update()
        self.colorEdited.emit(QColor.fromHsv(self._h, self._s, self._v, self._alpha))


class _Surface(QWidget):
    def __init__(self, field, hue):
        super().__init__(field)
        self.field = field
        self.hue = hue
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("色相" if hue else "飽和度與明度")
        self.setCursor(Qt.CursorShape.CrossCursor)

    def _range(self):
        # Inset the interactive stops so the marker remains visible at the limits.
        return QRectF(self.rect()).adjusted(10, 10, -10, -10)

    def _pick(self, pos):
        f, bounds = self.field, self._range()
        x = max(0, min(1, (pos.x() - bounds.left()) / max(1, bounds.width())))
        if self.hue:
            f._edit(round(x * 359), f._s, f._v)
        else:
            y = max(0, min(1, (pos.y() - bounds.top()) / max(1, bounds.height())))
            f._edit(f._h, round(x * 255), round((1 - y) * 255))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pick(event.position())
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick(event.position())
        else:
            super().mouseMoveEvent(event)

    def keyPressEvent(self, event):
        direction = {
            Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, 1), Qt.Key.Key_Down: (0, -1),
        }.get(event.key())
        if direction is None:
            return super().keyPressEvent(event)
        f, (dx, dy) = self.field, direction
        step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        if self.hue:
            f._edit(f._h + step * (dx + dy), f._s, f._v)
        else:
            f._edit(f._h, f._s + dx * step, f._v + dy * step)

    def paintEvent(self, event):
        f, bounds = self.field, self._range()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), 14, 14)
        horizontal = QLinearGradient(bounds.topLeft(), bounds.topRight())
        if self.hue:
            for i in range(7):
                horizontal.setColorAt(i / 6, QColor.fromHsv(i * 60 % 360, 255, 255))
            p.fillPath(shape, horizontal)
            center = QPointF(bounds.x() + bounds.width() * f._h / 359, self.height() / 2)
        else:
            horizontal.setColorAt(0, QColor("white"))
            horizontal.setColorAt(1, QColor.fromHsv(f._h, 255, 255))
            p.fillPath(shape, horizontal)
            vertical = QLinearGradient(bounds.topLeft(), bounds.bottomLeft())
            vertical.setColorAt(0, QColor(0, 0, 0, 0))
            vertical.setColorAt(1, QColor("black"))
            p.fillPath(shape, vertical)
            center = QPointF(bounds.x() + bounds.width() * f._s / 255,
                             bounds.bottom() - bounds.height() * f._v / 255)
        radius = 7 if self.hasFocus() else 6
        p.setPen(QPen(QColor(0, 0, 0, 112), 4))
        p.drawEllipse(center, radius, radius)
        p.setPen(QPen(QColor("white"), 2.5))
        p.drawEllipse(center, radius, radius)
        p.end()
