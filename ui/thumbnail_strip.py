"""A keyboard-accessible horizontal strip of image and video previews."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.video import is_video_file, read_first_frame
from ui import icons, theme

THUMB_SIZE = 56
ITEM_WIDTH = 76
ITEM_HEIGHT = THUMB_SIZE + 26
STRIP_HEIGHT = ITEM_HEIGHT + 8


def _load_thumb_pixmap(path: Path) -> QPixmap | None:
    """Retain only the small preview, even for large source photos."""
    try:
        source = read_first_frame(path) if is_video_file(path) else Image.open(path)
        with source:
            source.thumbnail((THUMB_SIZE * 2, THUMB_SIZE * 2), Image.Resampling.LANCZOS)
            rgba = ImageOps.exif_transpose(source).convert("RGBA")
            data = rgba.tobytes()
            image = QImage(data, rgba.width, rgba.height, 4 * rgba.width, QImage.Format.Format_RGBA8888)
            return QPixmap.fromImage(image.copy())
    except (OSError, ValueError, RuntimeError, Image.DecompressionBombError):
        # A single unreadable file must not block the rest of a folder.
        # Selecting that thumbnail shows the decoder's error in the canvas.
        return None


class _ThumbnailScrollArea(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(f"""
            QScrollArea {{ background: transparent; border: none; }}
            QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 0; }}
            QScrollBar::handle:horizontal {{
                background: {theme.BORDER_STRONG}; border-radius: 3px;
                min-width: 48px; margin: 1px 0;
            }}
            QScrollBar::handle:horizontal:hover {{ background: {theme.TEXT_MUTED}; }}
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
                background: transparent;
            }}
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
        """)
        self.horizontalScrollBar().setSingleStep(ITEM_WIDTH)

    def wheelEvent(self, event):
        # Respect horizontal trackpad gestures, mapping vertical wheels to the rail.
        delta = event.angleDelta()
        pixels = event.pixelDelta()
        bar = self.horizontalScrollBar()
        if bar.maximum() and abs(delta.y()) >= abs(delta.x()) and abs(pixels.y()) >= abs(pixels.x()):
            travel = pixels.y() or round(delta.y() / 120 * ITEM_WIDTH)
            if travel:
                bar.setValue(bar.value() - travel)
                event.accept()
                return
        super().wheelEvent(event)


class _Thumb(QAbstractButton):
    navigate = Signal(int)

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self._path = path
        self._pixmap = None
        self._requested = False
        self._loaded = False
        self._is_video = is_video_file(path)
        self.setFixedSize(ITEM_WIDTH, ITEM_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(path.name)
        self.setAccessibleName(path.name)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def path(self) -> Path:
        return self._path

    def nextCheckState(self):
        # Selection is controlled by PreviewPane.set_current_product(), never toggled off.
        pass

    def keyPressEvent(self, event):
        if not self.isEnabled():
            return
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End):
            self.navigate.emit(key)
            event.accept()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            event.accept()
        else:
            super().keyPressEvent(event)

    def _load(self):
        # A folder change or a quick scroll can hide a queued thumbnail.
        if self.visibleRegion().isEmpty():
            self._requested = False
            return
        self._pixmap = _load_thumb_pixmap(self._path)
        self._loaded = True
        self.update()

    def paintEvent(self, event):
        # Render the selected product before decoding any offscreen siblings.
        if not self._requested:
            self._requested = True
            QTimer.singleShot(0, self, self._load)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        frame = QRectF((self.width() - THUMB_SIZE) / 2, 5, THUMB_SIZE, THUMB_SIZE)
        clip = QPainterPath()
        clip.addRoundedRect(frame, 8, 8)
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(frame, QColor(theme.BG_BASE))
        if self._pixmap is not None:
            target = QRectF(self._pixmap.rect())
            target.setSize(target.size().scaled(frame.size(), Qt.AspectRatioMode.KeepAspectRatio))
            target.moveCenter(frame.center())
            painter.drawPixmap(target, self._pixmap, QRectF(self._pixmap.rect()))
        elif self._loaded:
            icons.make_renderer("alert", theme.DANGER).render(painter, frame.adjusted(17, 17, -17, -17))
        painter.restore()

        if self.isChecked() or self.underMouse():
            painter.setPen(QPen(QColor(theme.ACCENT if self.isChecked() else theme.BORDER_STRONG), 2))
            painter.drawRoundedRect(frame.adjusted(-1, -1, 1, 1), 9, 9)
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.ACCENT), 1.5, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(frame.adjusted(-4, -4, 4, 4), 11, 11)
        if self._is_video:
            badge = QRectF(frame.right() - 21, frame.bottom() - 21, 18, 18)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.TEXT_PRIMARY))
            painter.drawEllipse(badge)
            icons.make_renderer("video", theme.BG_BASE).render(painter, badge.adjusted(3, 3, -3, -3))

        painter.setPen(QColor(theme.ACCENT if self.isChecked() else theme.TEXT_SECONDARY))
        font = painter.font()
        font.setPixelSize(11)
        painter.setFont(font)
        label = painter.fontMetrics().elidedText(
            self._path.name, Qt.TextElideMode.ElideMiddle, self.width() - 4
        )
        painter.drawText(
            QRectF(0, frame.bottom() + 3, self.width(), 18),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine,
            label,
        )
        painter.end()


class ThumbnailStrip(QFrame):
    thumbnail_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(STRIP_HEIGHT)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._scroll = _ThumbnailScrollArea()
        outer.addWidget(self._scroll)
        self._content = QWidget()
        self._row = QHBoxLayout(self._content)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(4)
        self._row.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._scroll.setWidget(self._content)
        self._content.setAutoFillBackground(False)
        self._thumbs: dict[str, _Thumb] = {}
        self._selected_path: str | None = None
        self.hide()

    def clear(self) -> None:
        for thumb in self._thumbs.values():
            self._row.removeWidget(thumb)
            thumb.hide()
            thumb.deleteLater()
        self._thumbs.clear()
        self._selected_path = None
        self.hide()

    def set_products(self, paths: list[Path]) -> None:
        self.clear()
        for i, path in enumerate(paths):
            thumb = _Thumb(path, self._content)
            thumb.clicked.connect(lambda checked=False, p=str(path): self.thumbnail_clicked.emit(p))
            thumb.navigate.connect(lambda key, index=i: self._navigate(index, key))
            self._row.addWidget(thumb)
            self._thumbs[str(path)] = thumb
        if paths:
            self._thumbs[str(paths[0])].setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self._scroll.horizontalScrollBar().setValue(0)
            self.show()

    def _navigate(self, index: int, key: int) -> None:
        last = self._row.count() - 1
        target = {
            Qt.Key.Key_Home: 0,
            Qt.Key.Key_End: last,
            Qt.Key.Key_Left: max(0, index - 1),
            Qt.Key.Key_Right: min(last, index + 1),
        }[key]
        if index != target:
            thumb = self._row.itemAt(target).widget()
            thumb.setFocus(Qt.FocusReason.TabFocusReason)
            thumb.click()

    def set_selected(self, path_str: str | None) -> None:
        if self._selected_path == path_str:
            return
        # A single Tab stop for the entire rail, even with hundreds of products.
        first = next(iter(self._thumbs.values()), None)
        previous = self._thumbs.get(self._selected_path, first)
        if previous is not None:
            previous.setChecked(False)
            previous.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        selected = self._thumbs.get(path_str)
        self._selected_path = path_str if selected is not None else None
        if selected is not None:
            selected.setChecked(True)
            selected.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self._scroll.ensureWidgetVisible(selected, 4, 0)
        elif first is not None:
            first.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
