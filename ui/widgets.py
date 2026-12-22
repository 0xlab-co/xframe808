"""Keyboard-operable controls for the desktop workspace."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from core.compositor import IDENTITY_TRANSFORM, LayerTransform
from ui import icons, theme


def icon(name: str, size: int = 18, color: str = theme.TEXT_PRIMARY) -> QIcon:
    return QIcon(icons.make_pixmap(name, size, color))


def label(text: str, size: int = 14, weight: int = 400, color: str = theme.TEXT_PRIMARY) -> QLabel:
    result = QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setStyleSheet(f"font-size: {size}px; font-weight: {weight}; color: {color};")
    return result


def button(text: str, name: str, callback) -> QPushButton:
    btn = QPushButton(text)
    btn.setAccessibleName(name)
    btn.setToolTip(name)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    btn.clicked.connect(callback)
    return btn


class PresetButton(QPushButton):
    def __init__(self, preset: str, dimensions: str):
        super().__init__(preset)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"輸出比例 {preset}")
        self.setToolTip(f"{preset}  ·  {dimensions} px")
        self.setIcon(icon(preset))
        self.setIconSize(QSize(17, 17))
        self.setFixedHeight(36)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {theme.TEXT_SECONDARY}; padding: 0 4px; }}
            QPushButton:hover {{ background: {theme.BG_HOVER}; }}
            QPushButton:checked {{ background: {theme.BG_BASE}; color: {theme.TEXT_PRIMARY}; font-weight: 600; }}
        """)


class PathRow(QPushButton):
    """The whole row is one focus target. Keep secondary actions in its menu."""
    browse_requested = Signal()
    crop_requested = Signal()
    clear_requested = Signal()

    def __init__(self, title: str, placeholder: str, glyph: str, tone: str, *, layer=False):
        super().__init__()
        self._path = ""
        self._title, self._placeholder = title, placeholder
        self._layer, self._cropped = layer, False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(62)
        self.setStyleSheet(f"""
            QPushButton {{ background: transparent; padding: 0; border-radius: 14px; min-height: 58px; }}
            QPushButton:hover {{ background: {theme.BG_ELEVATED}; }}
            QPushButton:pressed {{ background: {theme.BG_ACTIVE}; }}
        """)
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 0, 6, 0)
        row.setSpacing(12)
        badge = QLabel()
        badge.setFixedSize(34, 34)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(icons.make_pixmap(glyph, 19, theme.TEXT_PRIMARY))
        badge.setStyleSheet(f"border-radius: 12px; background: {tone};")
        row.addWidget(badge)
        middle = QVBoxLayout()
        middle.setSpacing(3)
        middle.addStretch(1)
        middle.addWidget(label(title, 14, 600))
        self._detail = label("", 12, 400, theme.TEXT_SECONDARY)
        self._detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        middle.addWidget(self._detail)
        middle.addStretch(1)
        row.addLayout(middle, 1)
        self._arrow = QLabel()
        row.addWidget(self._arrow)
        for obj in self.findChildren(QLabel):
            obj.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.clicked.connect(self._activate)
        self.set_text("")

    def _activate(self):
        if not self._layer or not self._path:
            self.browse_requested.emit()
            return
        menu = QMenu(self)
        menu.addAction("更換圖片", self.browse_requested.emit)
        menu.addAction("裁切圖片", self.crop_requested.emit)
        menu.addSeparator()
        menu.addAction("移除圖層", self.clear_requested.emit)
        menu.exec(self.mapToGlobal(self.rect().bottomLeft()))
        menu.deleteLater()

    def text(self):
        return self._path

    def clear(self):
        self.set_text("")

    def set_text(self, path: str):
        self._path = path
        self.setToolTip(path or self._placeholder)
        self.setAccessibleName(f"{self._title}，{path or self._placeholder}")
        self._arrow.setPixmap(icons.make_pixmap(
            "more" if path and self._layer else "chevron-right", 18, theme.TEXT_SECONDARY
        ))
        self._refresh_text()

    def set_cropped(self, cropped: bool):
        self._cropped = cropped
        self._refresh_text()

    def _refresh_text(self):
        text = Path(self._path).name or self._path or self._placeholder
        if self._path and self._cropped:
            text = "已裁切 · " + text
        self._detail.setText(self._detail.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideMiddle, max(1, self.width() - 89)
        ))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh_text()


class ActionButton(QPushButton):
    MODE_IDLE = "idle"
    MODE_RUNNING = "running"

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(46)
        self.setIconSize(QSize(19, 19))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mode = None
        self.set_mode(self.MODE_IDLE, enabled=False)

    def set_mode(self, mode: str, *, enabled: bool):
        if mode != self._mode:
            self._mode = mode
            busy = mode == self.MODE_RUNNING
            self.setText("取消處理" if busy else "開始套框")
            self.setIcon(icon("stop" if busy else "export", 19, theme.ACCENT_ON))
            self.setStyleSheet(f"""
                QPushButton {{ background: {theme.DANGER if busy else theme.ACCENT};
                  color: {theme.ACCENT_ON}; font-size: 15px; font-weight: 600; border-radius: 23px; min-height: 42px; }}
                QPushButton:hover {{ background: {'#913043' if busy else theme.ACCENT_DIM}; }}
                QPushButton:focus {{ border: 2px solid {theme.INK}; }}
                QPushButton:disabled {{ background: {theme.BG_ACTIVE}; color: {theme.TEXT_SECONDARY}; }}
            """)
        self.setEnabled(enabled)


class TransformPanel(QWidget):
    expanded = Signal()
    transform_changed = Signal(LayerTransform)
    extra_action_requested = Signal()

    def __init__(self, title_zh: str, title_en: str = "", *, icon_name="sliders", collapsed=True,
                 show_subtitle=False, extra_footer_button_text=None, parent=None):
        super().__init__(parent)
        self._transform = IDENTITY_TRANSFORM
        self._title = title_zh
        self._suppress = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        self._toggle = button(title_zh, title_zh, self._toggle_panel)
        self._toggle.setStyleSheet(f"""
            QPushButton {{ text-align: left; padding: 0px 8px; background: transparent; color: {theme.ACCENT}; }}
            QPushButton:hover {{ background: {theme.BG_BASE}; }}
        """)
        outer.addWidget(self._toggle)
        self._body = QWidget()
        outer.addWidget(self._body)
        body = QVBoxLayout(self._body)
        body.setContentsMargins(8, 0, 8, 6)
        body.setSpacing(4)
        self._sliders = []
        self._values = []
        for name, low, high, val in (("水平位置", -1080, 1080, 0), ("垂直位置", -1080, 1080, 0), ("縮放", 10, 500, 100)):
            line = QHBoxLayout()
            line.setSpacing(8)
            heading = label(name, 13)
            heading.setFixedWidth(58)
            line.addWidget(heading)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(low, high)
            slider.setValue(val)
            slider.setAccessibleName(title_zh + name)
            slider.setFixedHeight(26)
            slider.valueChanged.connect(self._slider_changed)
            self._sliders.append(slider)
            line.addWidget(slider, 1)
            value = QSpinBox()
            value.setAccessibleName(title_zh + name + "數值")
            value.setKeyboardTracking(False)
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setFixedSize(88, 30)
            value.setSuffix("%" if name == "縮放" else " px")
            value.setStyleSheet(f"""
                QSpinBox {{background: {theme.BG_BASE}; border: 2px solid transparent;
                          font-size: 13px; border-radius: 15px;}}
                QSpinBox:focus {{border-color: {theme.ACCENT};}}
                QSpinBox::up-button, QSpinBox::down-button {{width: 0px; height: 0px;}}
            """)
            value.valueChanged.connect(slider.setValue)
            self._values.append(value)
            line.addWidget(value)
            body.addLayout(line)
        actions = QHBoxLayout()
        self._extra = None
        if extra_footer_button_text:
            self._extra = button(extra_footer_button_text, "套用到全部商品", self.extra_action_requested.emit)
            actions.addWidget(self._extra)
            legacy = button("舊版位", "使用舊版的商品安全區", self._legacy)
            actions.addWidget(legacy)
        actions.addStretch(1)
        self._reset = button("重置", "重置" + title_zh, self._on_reset)
        actions.addWidget(self._reset)
        body.addLayout(actions)
        self.set_collapsed(collapsed)
        self.set_transform(IDENTITY_TRANSFORM)

    def _toggle_panel(self):
        self.set_collapsed(not self.is_collapsed())
        if not self.is_collapsed():
            self.expanded.emit()

    def set_collapsed(self, collapsed: bool):
        self._body.setVisible(not collapsed)
        self._toggle.setIcon(icon("chevron-right" if collapsed else "chevron-down", 17, theme.ACCENT))
        self._toggle.setAccessibleName(("展開" if collapsed else "收合") + self._title)
        self.updateGeometry()

    def is_collapsed(self):
        return self._body.isHidden()

    def set_subtitle(self, text: str):
        self._toggle.setToolTip(text or self._title)

    def transform(self):
        return self._transform

    def set_transform(self, transform: LayerTransform):
        self._suppress = True
        self._transform = transform
        for control, value in zip(self._sliders, (transform.offset_x, transform.offset_y, round(100 * transform.scale))):
            if control is not self._sliders[2] and abs(value) > control.maximum():
                control.setRange(-abs(value), abs(value))
            control.setValue(value)
        self._suppress = False
        self._refresh()

    def _refresh(self):
        x, y, zoom = (s.value() for s in self._sliders)
        self._transform = replace(self._transform, offset_x=x, offset_y=y, scale=zoom / 100)
        self._reset.setEnabled(not self._transform.is_identity)
        for widget, control in zip(self._values, self._sliders):
            with QSignalBlocker(widget):
                widget.setRange(control.minimum(), control.maximum())
                widget.setValue(control.value())

    def set_extra_action_enabled(self, enabled: bool):
        if self._extra is not None:
            self._extra.setEnabled(enabled)

    def _slider_changed(self):
        if not self._suppress:
            self._refresh()
            self.transform_changed.emit(self._transform)

    def _legacy(self):
        self.set_transform(LayerTransform(mode="safe", crop=self._transform.crop))
        self.transform_changed.emit(self._transform)

    def _on_reset(self):
        self.set_transform(IDENTITY_TRANSFORM)
        self.transform_changed.emit(self._transform)
