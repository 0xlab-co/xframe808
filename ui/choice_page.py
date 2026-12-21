"""In-place lists for typefaces, weights and text layers in the text inspector."""
from dataclasses import replace

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from ui import theme
from ui.text_render import NOTO, render_text
from ui.widgets import button, icon, label

LOAD = "__load_font__"


class Choice(QComboBox):
    """Use Qt's item model and accessibility but present choices inside the sidebar."""
    requested = Signal()

    def __init__(self, title):
        super().__init__()
        self.setAccessibleName(title)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet(f"""
            QComboBox {{ background: {theme.BG_BASE}; border-radius: 18px;
                         padding: 0 30px 0 13px; border: 2px solid transparent; }}
            QComboBox:hover {{ background: {theme.BG_ELEVATED}; }}
            QComboBox:focus {{ border-color: {theme.ACCENT}; }}
            QComboBox::drop-down {{ border: none; width: 0; }}
            QComboBox::down-arrow {{ image: none; }}
        """)

    def paintEvent(self, event):
        # Draw the value ourselves to prevent platform-specific menu chrome.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        focused = self.hasFocus()
        painter.setPen(Qt.PenStyle.NoPen)
        rect = QRectF(self.rect())
        if focused:
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawRoundedRect(rect, 18, 18)
            rect.adjust(2, 2, -2, -2)
        painter.setBrush(QColor(theme.BG_ELEVATED if self.underMouse() else theme.BG_BASE))
        painter.drawRoundedRect(rect, rect.height()/2, rect.height()/2)
        painter.setPen(QColor(theme.TEXT_PRIMARY if self.isEnabled() else theme.TEXT_SECONDARY))
        box = self.rect().adjusted(14, 0, -28, 0)
        text = painter.fontMetrics().elidedText(self.currentText(), Qt.TextElideMode.ElideRight, box.width())
        painter.drawText(box, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        icon("chevron-down", 16).paint(painter, self.width()-26, (self.height()-16)//2, 16, 16)
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.showPopup()

    def showPopup(self):
        self.requested.emit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Up,
                            Qt.Key.Key_Down, Qt.Key.Key_F4, Qt.Key.Key_Home, Qt.Key.Key_End):
            self.showPopup()
        else:
            event.ignore()

    def wheelEvent(self, event):
        event.ignore()


def _sample(layer, text, family, style, size, color):
    # Use the same rasterizer as the export, at double resolution for Retina.
    copy = replace(layer, text=text, family=family, style=style, size=2*size,
                   color=color, x=0, y=0, align="left")
    image, _ = render_text([copy], (420, 64))
    if image is None or not image.getbbox():
        return QPixmap()
    image = image.crop(image.getbbox())
    qimage = QImage(image.tobytes(), *image.size, QImage.Format.Format_RGBA8888)
    result = QPixmap.fromImage(qimage)
    result.setDevicePixelRatio(2)
    return result


def _sample_label(pixmap):
    sample = QLabel()
    sample.setPixmap(pixmap)
    sample.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    sample.setMinimumWidth(0)
    sample.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    sample.setFixedHeight(23)
    return sample


class ChoicePage(QWidget):
    chosen = Signal(int)
    cancelled = Signal()

    def __init__(self, combo, kind, layer):
        super().__init__()
        self.source = combo
        self.rows = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        header = QHBoxLayout()
        title = {"font": "選擇字型", "weight": "字重與樣式", "layer": "切換文字圖層"}[kind]
        self.setAccessibleName(title)
        header.addWidget(label(title, 17, 600))
        header.addStretch()
        close = button("", "返回文字編輯", self.cancelled.emit)
        close.setIcon(icon("x", 17))
        close.setFixedSize(36, 36)
        close.setStyleSheet("padding: 0;")
        header.addWidget(close)
        layout.addLayout(header)
        layout.addSpacing(4)
        sample_text = (" ".join(layer.text.split()) or "春日香氛祭 85")[:9]
        indices = list(range(combo.count()))
        if kind == "font":
            indices.sort(key=lambda i: (combo.itemData(i) == LOAD, combo.itemData(i) is None))
        for i in indices:
            data = combo.itemData(i)
            enabled = combo.model().item(i).isEnabled()
            name = combo.itemText(i).removesuffix("（未安裝）")
            if kind == "font" and data == LOAD:
                row = button("  載入字型檔", "從電腦載入字型檔", lambda checked=False, n=i: self.chosen.emit(n))
                row.setIcon(icon("folder", 17, theme.ACCENT))
                row.setFixedHeight(44)
                row.setStyleSheet(f"color: {theme.ACCENT}; border-radius: 22px; min-height: 40px;")
                layout.addSpacing(8)
            else:
                row = QPushButton()
                row.setEnabled(enabled)
                row.setAccessibleName(combo.itemText(i))
                row.setToolTip(combo.itemText(i))
                row.setCheckable(True)
                row.setChecked(i == combo.currentIndex())
                row.setAutoExclusive(True)
                row.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor)
                height = 66 if kind == "font" and enabled else 44
                row.setFixedHeight(height)
                row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                row.setStyleSheet(f"""
                    QPushButton {{ padding: 0; min-height: {height-4}px; background: transparent; border-radius: 18px; }}
                    QPushButton:hover {{ background: {theme.BG_ELEVATED}; }}
                    QPushButton:checked {{ background: {theme.BG_BASE}; }}
                    QPushButton:focus {{ border: 2px solid {theme.ACCENT}; }}
                """)
                line = QHBoxLayout(row)
                line.setContentsMargins(12, 0, 12, 0)
                line.setSpacing(12)
                if kind == "font" and enabled:
                    styles = QFontDatabase.styles(data)
                    style = layer.style if data == layer.family else (
                        "Regular" if data == NOTO or "Regular" in styles else
                        next((s for s in ("Medium", "Black", "Book") if s in styles), styles[0] if styles else "Regular"))
                    tone = (theme.BLUE if data == NOTO else theme.PINK if "金萱" in name
                            else theme.GREEN if "激燃" in name else theme.BG_ACTIVE)
                    badge = QLabel()
                    badge.setFixedSize(36, 36)
                    badge.setStyleSheet(f"background: {tone}; border-radius: 13px;")
                    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    badge.setPixmap(_sample(layer, "Aa", data, style, 15, theme.INK))
                    line.addWidget(badge)
                    middle = QVBoxLayout()
                    middle.setSpacing(2)
                    middle.setContentsMargins(0, 9, 0, 8)
                    title_text = label(name, 14, 600)
                    title_text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                    middle.addWidget(title_text)
                    middle.addWidget(_sample_label(_sample(layer, sample_text, data, style, 16, theme.TEXT_SECONDARY)))
                    line.addLayout(middle, 1)
                elif kind == "weight":
                    line.addWidget(label(name, 14, 500))
                    line.addStretch()
                    line.addWidget(_sample_label(_sample(layer, sample_text, layer.family, data, 17, theme.TEXT_PRIMARY)), 3)
                else:
                    line.addWidget(label(name, 14, 500), 1)
                if not enabled:
                    line.addWidget(label("未安裝", 12, 400, theme.TEXT_SECONDARY))
                else:
                    mark = QLabel()
                    mark.setFixedSize(20, 20)
                    if row.isChecked():
                        mark.setPixmap(icon("check", 19, theme.ACCENT).pixmap(19, 19))
                    line.addWidget(mark)
                for child in row.findChildren(QLabel):
                    child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                row.clicked.connect(lambda checked=False, n=i: self.chosen.emit(n))
                row.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.rows[i] = row
            row.installEventFilter(self)
            layout.addWidget(row)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            items = [r for r in self.rows.values() if r.isEnabled()]
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Home, Qt.Key.Key_End):
                index = items.index(watched)
                target = {Qt.Key.Key_Up: index-1, Qt.Key.Key_Down: index+1,
                          Qt.Key.Key_Home: 0, Qt.Key.Key_End: -1}[key]
                items[target % len(items)].setFocus(Qt.FocusReason.TabFocusReason)
                return True
            if key in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
                watched.click()
                return True
        return super().eventFilter(watched, event)
