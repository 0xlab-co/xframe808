"""Live text color inspector. Draft changes belong to the currently selected layer."""
import re

from PySide6.QtCore import QRectF, Qt, Signal, QSignalBlocker
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from ui import theme
from ui.color_field import ColorField
from ui.widgets import button, icon, label

# These are choices for artwork, not extra interface tones.
SWATCHES = (
    "#FFFFFF", theme.BG_BASE, "#D8CDB9", "#A8A69B", theme.TEXT_SECONDARY, theme.TEXT_PRIMARY, "#000000",
    "#FAC3A8", theme.PINK, theme.YELLOW, theme.GREEN, "#8DCAC0", theme.BLUE, "#C7B4E6",
    "#DA704D", "#CA5679", "#DDA23A", "#708747", theme.ACCENT, "#5078AD", "#8564AE",
    "#8F3A26", "#832F52", "#895822", "#414D2B", "#23382E", "#213B5B", "#473462",
)


class Swatch(QAbstractButton):
    def __init__(self, code):
        super().__init__()
        self.code = code.lower()
        self.setAccessibleName(f"文字顏色 {code.upper()}")
        self.setToolTip(code.upper())
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(44)
        self.active = False

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.translate(QRectF(self.rect()).center())
        if self.hasFocus() or self.underMouse() or self.active:
            p.setBrush(QColor(theme.ACCENT if self.hasFocus() else theme.BG_BASE))
            p.drawEllipse(QRectF(-21, -21, 42, 42))
            p.setBrush(QColor(theme.BG_BASE))
            p.drawEllipse(QRectF(-19, -19, 38, 38))
        color = QColor(self.code)
        p.setBrush(color)
        if color.lightness() > 227:
            p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawEllipse(QRectF(-16, -16, 32, 32))
        if self.active:
            ink = theme.INK if color.lightness() > 146 else theme.BG_BASE
            icon("check", 19, ink).paint(p, -10, -10, 20, 20)
        p.end()


class ColorPage(QWidget):
    preview = Signal(str)
    accepted = Signal(str)
    cancelled = Signal()

    def __init__(self, original, recent):
        super().__init__()
        self.setAccessibleName("文字顏色")
        self.original = original
        self.current = QColor(original)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(7)
        header = QHBoxLayout()
        header.addWidget(label("文字顏色", 17, 600))
        header.addStretch()
        self.restore = button(" 還原", "還原開啟時的顏色", lambda: self.choose(QColor(original)))
        self.restore.setIcon(icon("refresh", 15, theme.TEXT_SECONDARY))
        self.restore.setStyleSheet(f"background: transparent; color: {theme.TEXT_SECONDARY}; padding: 0 6px;")
        header.addWidget(self.restore)
        outer.addLayout(header)

        tools = QHBoxLayout()
        tools.setSpacing(10)
        self.hex_input = QLineEdit()
        self.hex_input.setFixedHeight(44)
        self.hex_input.setMinimumWidth(0)
        self.hex_input.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.hex_input.setAccessibleName("六位 HEX 色碼")
        self.hex_input.setToolTip("輸入六位色碼，例如 #23382E")
        self.hex_input.setStyleSheet(f"""
            QLineEdit {{ background: {theme.BG_BASE}; color: {theme.TEXT_PRIMARY}; font-size: 15px;
                         font-weight: 500; border-radius: 22px; border: 2px solid transparent;
                         padding: 0 8px 0 48px; }}
            QLineEdit:focus {{ border-color: {theme.ACCENT}; }}
            QLineEdit[invalid="true"] {{ border-color: {theme.DANGER}; }}
        """)
        self.dot = QLabel(self.hex_input)
        self.dot.setGeometry(12, 10, 24, 24)
        self.dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hex_input.textEdited.connect(self._from_hex)
        self.hex_input.returnPressed.connect(self._apply)
        self.dropper = button(" 預覽取色", "從合成預覽點選顏色", lambda: None)
        self.dropper.setCheckable(True)
        self.dropper.setIcon(icon("dropper", 18, theme.INK))
        self.dropper.setFixedHeight(44)
        self.dropper.setStyleSheet(f"""
            QPushButton {{ border-radius: 22px; padding: 0 14px; min-height: 40px; }}
            QPushButton:checked {{ background: {theme.GREEN}; }}
        """)
        self.dropper.toggled.connect(self._pick_mode)
        tools.addWidget(self.hex_input, 1)
        tools.addWidget(self.dropper)
        outer.addLayout(tools)
        tabs = QFrame()
        tabs.setObjectName("colorTabs")
        tabs.setStyleSheet(f"#colorTabs {{ background: {theme.BG_ACTIVE}; border-radius: 22px; }}")
        strip = QHBoxLayout(tabs)
        strip.setContentsMargins(4, 4, 4, 4)
        strip.setSpacing(4)
        self.group = QButtonGroup(self)
        self.palette_tab = button("常用色票", "切換至常用色票", lambda: self._mode("palette"))
        self.custom_tab = button("自訂顏色", "切換至自訂顏色", lambda: self._mode("custom"))
        self.recent_tab = button("最近使用", "本次使用過的顏色", lambda: self._mode("recent"))
        self.recent_tab.setVisible(bool(recent))
        for tab in (self.palette_tab, self.recent_tab, self.custom_tab):
            tab.setCheckable(True)
            tab.setStyleSheet(f"""
                QPushButton {{ background: transparent; color: {theme.TEXT_SECONDARY}; padding: 0 8px; }}
                QPushButton:hover {{ background: {theme.BG_ELEVATED}; }}
                QPushButton:checked {{ background: {theme.BG_BASE}; color: {theme.INK}; }}
            """)
            self.group.addButton(tab)
            strip.addWidget(tab, 1)
        self.palette_tab.setChecked(True)
        outer.addWidget(tabs)

        self.palette = QWidget()
        grid = QGridLayout(self.palette)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(3)
        self.swatches = []
        for i, code in enumerate(SWATCHES):
            grid.addWidget(self._swatch(code), i//7, i%7)
        outer.addWidget(self.palette)
        self.recent = QWidget()
        recent_grid = QGridLayout(self.recent)
        recent_grid.setContentsMargins(0, 0, 0, 0)
        recent_grid.setHorizontalSpacing(0)
        recent_grid.setVerticalSpacing(3)
        for i in range(7):
            recent_grid.setColumnStretch(i, 1)
        for i, code in enumerate(recent):
            recent_grid.addWidget(self._swatch(code), i//7, i%7)
        outer.addWidget(self.recent)
        self.recent.hide()

        self.custom = QWidget()
        layout = QVBoxLayout(self.custom)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.field = ColorField()
        self.field.colorEdited.connect(lambda value: self.choose(value, field=False))
        layout.addWidget(self.field)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.channels = []
        self.channel_mode = button("RGB", "切換 RGB 或 HSV 數值", self._toggle_channels)
        self.channel_mode.setStyleSheet("padding: 0 7px;")
        self.channel_mode.setIcon(icon("swap", 14))
        self.channel_mode.setFixedHeight(36)
        row.addWidget(self.channel_mode)
        for key in "RGB":
            spin = QSpinBox()
            spin.setRange(0, 255)
            spin.setMinimumWidth(0)
            spin.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setFixedHeight(36)
            spin.setStyleSheet(f"""
                QSpinBox {{ background: {theme.BG_BASE}; border-radius: 18px; border: 2px solid transparent; }}
                QSpinBox:focus {{ border-color: {theme.ACCENT}; }}
                QSpinBox::up-button, QSpinBox::down-button {{ width: 0; height: 0; }}
            """)
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(self._from_channels)
            self.channels.append(spin)
            row.addWidget(spin, 1)
        layout.addLayout(row)
        outer.addWidget(self.custom)
        self.custom.hide()

        self.feedback = label("", 12, 500, theme.TEXT_SECONDARY)
        self.feedback.hide()
        outer.addWidget(self.feedback)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.apply_button = button("套用", "套用文字顏色", self._apply)
        self.cancel_button = button("取消", "放棄顏色變更", self.cancelled.emit)
        self.apply_button.setStyleSheet(f"""
            QPushButton {{ background: {theme.ACCENT}; color: {theme.ACCENT_ON}; border-radius: 22px; min-height: 40px; }}
            QPushButton:hover {{ background: {theme.ACCENT_DIM}; }}
            QPushButton:focus {{ border-color: {theme.INK}; }}
            QPushButton:disabled {{ background: {theme.BG_ACTIVE}; color: {theme.TEXT_SECONDARY}; }}
        """)
        self.cancel_button.setStyleSheet("border-radius: 22px; min-height: 40px;")
        for btn in (self.cancel_button, self.apply_button):
            btn.setFixedHeight(44)
        actions.addWidget(self.cancel_button, 2)
        actions.addWidget(self.apply_button, 3)
        outer.addLayout(actions)
        self.choose(self.current)

    def _mode(self, mode):
        self.custom.setVisible(mode == "custom")
        self.palette.setVisible(mode == "palette")
        self.recent.setVisible(mode == "recent")

    def _swatch(self, code):
        chip = Swatch(code)
        chip.clicked.connect(lambda: self.choose(QColor(code)))
        self.swatches.append(chip)
        return chip

    def _feedback(self, valid):
        self.hex_input.setProperty("invalid", not valid)
        self.hex_input.style().unpolish(self.hex_input)
        self.hex_input.style().polish(self.hex_input)
        self.apply_button.setEnabled(valid)
        message = "請輸入 6 位十六進位色碼" if not valid else (
            "點一下右側預覽取色，按 Esc 退出取色。" if self.dropper.isChecked() else "")
        self.feedback.setText(message)
        self.feedback.setStyleSheet(f"font-size: 12px; color: {theme.ACCENT if valid else theme.DANGER};")
        self.feedback.setVisible(bool(message))

    def _pick_mode(self, active):
        self._feedback(self.apply_button.isEnabled())

    def _from_hex(self, value):
        if not re.fullmatch(r"#?[0-9a-fA-F]{6}", value.strip()):
            self._feedback(False)
            return
        self.choose(QColor("#" + value.strip().lstrip("#")), keep_input=True)

    def _toggle_channels(self):
        self.channel_mode.setText("HSV" if self.channel_mode.text() == "RGB" else "RGB")
        self._sync_channels()

    def _sync_channels(self):
        mode = self.channel_mode.text()
        values = self.current.getRgb()[:3] if mode == "RGB" else self.current.getHsv()[:3]
        for spin, key, n in zip(self.channels, mode, values):
            with QSignalBlocker(spin):
                spin.setPrefix(key + "  ")
                spin.setAccessibleName(key)
                spin.setMaximum(359 if key == "H" else 255)
                spin.setValue(max(n, 0))

    def _from_channels(self):
        values = [s.value() for s in self.channels]
        self.choose(QColor(*values) if self.channel_mode.text() == "RGB" else QColor.fromHsv(*values))

    def choose(self, color, *, field=True, keep_input=False):
        self.current = QColor(color)
        code = color.name()
        self.dropper.setChecked(False)
        self._feedback(True)
        if not keep_input:
            self.hex_input.setText(code.upper())
        self.dot.setStyleSheet(f"background: {code}; border-radius: 12px;")
        self.restore.setEnabled(code.lower() != self.original.lower())
        for swatch in self.swatches:
            swatch.active = swatch.code == code
            swatch.update()
        if field:
            self.field.set_color(color)
        self._sync_channels()
        self.preview.emit(code)

    def _apply(self):
        if self.apply_button.isEnabled():
            self.accepted.emit(self.current.name())
