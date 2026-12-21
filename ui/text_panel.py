"""Editing controls for reusable text placed above the product and its frame."""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QPainter, QPixmap, QIcon
from PySide6.QtWidgets import (
    QButtonGroup, QColorDialog, QComboBox, QFileDialog, QFrame,
    QHBoxLayout, QMessageBox, QPlainTextEdit, QSizePolicy, QSpinBox, QVBoxLayout,
)

from ui import theme
from ui.text_render import NOTO, WEIGHTS, TextLayer, font_choices, register_noto
from ui.widgets import button, icon, label

STYLE_NAMES = {"Thin": "極細", "ExtraLight": "特細", "Light": "細體", "Regular": "標準",
               "Medium": "中黑", "SemiBold": "半粗", "Bold": "粗體", "ExtraBold": "特粗",
               "Black": "超粗", "Black Italic": "超粗斜體", "Book": "書體"}
LOAD = "__load_font__"


class Choice(QComboBox):
    def __init__(self, title):
        super().__init__()
        self.setAccessibleName(title)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(36)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet(f"""
            QComboBox {{ background: {theme.BG_BASE}; border-radius: 12px;
                         padding: 0 28px 0 10px; border: 2px solid transparent; }}
            QComboBox:focus {{ border-color: {theme.ACCENT}; }}
            QComboBox::drop-down {{ border: none; width: 0; }}
            QComboBox::down-arrow {{ image: none; }}
            QAbstractItemView {{ background: {theme.BG_BASE}; padding: 4px;
                selection-background-color: {theme.ACCENT}; selection-color: white; }}
        """)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        icon("chevron-down", 15).paint(p, self.width()-24, (self.height()-15)//2, 15, 15)
        p.end()

    def wheelEvent(self, event):
        event.ignore()


def _number(title, start, end):
    box = QSpinBox()
    box.setAccessibleName(title)
    box.setRange(start, end)
    box.setKeyboardTracking(False)
    box.setAlignment(Qt.AlignmentFlag.AlignCenter)
    box.setFixedHeight(36)
    box.setStyleSheet(f"""
        QSpinBox {{ background: {theme.BG_BASE}; border: 2px solid transparent;
                   border-radius: 12px; font-size: 14px; }}
        QSpinBox:focus {{ border-color: {theme.ACCENT}; }}
        QSpinBox::up-button, QSpinBox::down-button {{ width: 0px; height: 0px; }}
    """)
    return box


def _row(layout, *items):
    row = QHBoxLayout()
    row.setSpacing(7)
    for item, stretch in items:
        row.addWidget(item, stretch)
    layout.addLayout(row)


class TextPanel(QFrame):
    changed = Signal()
    selected = Signal(int)

    def __init__(self):
        super().__init__()
        self.setProperty("card", True)
        self.layers = [TextLayer()]
        self.index = 0
        self._size = (1080, 1080)
        self._loading = False
        self._local = []
        register_noto()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        _row(layout, (label("文字圖層", 16, 600), 1),
             (label("整批共用", 12, 400, theme.TEXT_SECONDARY), 0))
        self.switcher = Choice("切換文字圖層")
        self.switcher.activated.connect(self.select)
        self.new_button = button("新增", "新增文字圖層", self.add)
        self.new_button.setIcon(icon("plus", 16))
        self.new_button.setStyleSheet(f"QPushButton {{ background: {theme.YELLOW}; }}")
        self.delete_button = button("", "刪除這段文字", self.remove)
        self.delete_button.setIcon(icon("trash", 17))
        self.delete_button.setFixedWidth(36)
        self.delete_button.setStyleSheet("padding: 0;")
        _row(layout, (self.switcher, 1), (self.new_button, 0), (self.delete_button, 0))

        self.editor = QPlainTextEdit()
        self.editor.setAccessibleName("文字內容")
        self.editor.setPlaceholderText("輸入標題、折扣或日期，按 Enter 換行")
        self.editor.setFixedHeight(76)
        self.editor.setTabChangesFocus(True)
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.editor.setStyleSheet(f"""
            QPlainTextEdit {{ background: {theme.BG_BASE}; padding: 5px 7px;
                border: 2px solid transparent; border-radius: 13px; font-size: 15px; }}
            QPlainTextEdit:focus {{ border-color: {theme.ACCENT}; }}
        """)
        self.editor.textChanged.connect(self._edit)
        layout.addWidget(self.editor)

        _row(layout, (label("字型", 13, 600), 2), (label("字重", 13, 600), 1))
        self.family = Choice("字型，可載入本機字型檔")
        self.style = Choice("字重與樣式")
        self._families()
        self.family.activated.connect(self._choose_family)
        self.style.currentIndexChanged.connect(self._edit)
        _row(layout, (self.family, 2), (self.style, 1))

        self.size_input = _number("字級（像素）", 8, 600)
        self.size_input.setSuffix(" px")
        self.size_input.valueChanged.connect(self._edit)
        self.color_button = button("", "文字顏色", self._choose_color)
        self.color_button.setFixedHeight(36)
        self.color_button.setStyleSheet("padding: 0 6px; border-radius: 12px;")
        _row(layout, (label("字級", 13, 600), 0), (self.size_input, 3),
             (label("  顏色", 13, 600), 0), (self.color_button, 4))

        self.alignment = QButtonGroup(self)
        self.alignment.setExclusive(True)
        items = [(label("對齊", 13, 600), 0)]
        for key, title in (("left", "靠左"), ("center", "置中"), ("right", "靠右")):
            btn = button(title, f"多行文字{title}對齊", self._edit)
            btn.setIcon(icon("align-"+key, 15))
            btn.setCheckable(True)
            btn.setProperty("alignment", key)
            btn.setStyleSheet(f"""
                QPushButton {{ padding: 0 4px; border-radius: 12px; background: transparent; }}
                QPushButton:hover {{ background: {theme.BG_HOVER}; }}
                QPushButton:checked {{ background: {theme.BG_BASE}; color: {theme.ACCENT}; }}
            """)
            self.alignment.addButton(btn)
            items.append((btn, 1))
        _row(layout, *items)
        self.x_input = _number("水平位置 X", 0, 1080)
        self.y_input = _number("垂直位置 Y", 0, 1080)
        self.x_input.setPrefix("X   ")
        self.y_input.setPrefix("Y   ")
        self.x_input.valueChanged.connect(self._position)
        self.y_input.valueChanged.connect(self._position)
        _row(layout, (label("位置", 13, 600), 0), (self.x_input, 1), (self.y_input, 1))
        self.hint = label("", 12, 400, theme.TEXT_SECONDARY)
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.select(0)

    @property
    def current(self):
        return self.layers[self.index]

    def _families(self):
        self.family.clear()
        options = font_choices(QFontDatabase.families())
        for title, name in options:
            self.family.addItem(title if name else title+"（未安裝）", name)
            if not name:
                self.family.model().item(self.family.count()-1).setEnabled(False)
        for name in self._local:
            if self.family.findData(name) < 0:
                self.family.addItem(name, name)
        self.family.addItem("＋ 載入字型檔…", LOAD)

    def _choose_family(self, index):
        family = self.family.itemData(index)
        if family == LOAD:
            self.family.setCurrentIndex(self.family.findData(self.current.family))
            path, _ = QFileDialog.getOpenFileName(self, "選擇有授權的本機字型", "", "字型 (*.ttf *.otf *.ttc)")
            if not path:
                return
            names = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(path))
            if not names:
                QMessageBox.warning(self, "無法載入", "無法讀取這個字型，請選擇有效的 TTF、OTF 或 TTC 檔。")
                return
            self._local.extend(names)
            self._families()
            family = names[0]
        if not family:
            return
        self.current.family = family
        self._sync_style()
        self._edit()

    def _sync_style(self):
        layer = self.current
        self.family.setCurrentIndex(self.family.findData(layer.family))
        self.family.setToolTip(layer.family + " · " + ("內附字型" if layer.family == NOTO else "本機字型"))
        with QSignalBlocker(self.style):
            self.style.clear()
            styles = list(WEIGHTS) if layer.family == NOTO else QFontDatabase.styles(layer.family)
            for style in styles or ["Regular"]:
                self.style.addItem(STYLE_NAMES.get(style, style), style)
            preferred = (layer.style, layer.style.removesuffix(" Italic"), "Regular", "Book", "Medium", "Bold")
            for style in preferred:
                if style in styles:
                    self.style.setCurrentIndex(self.style.findData(style))
                    break
            layer.style = self.style.currentData()

    def _sync_color(self):
        color = self.current.color
        self.color_button.setText("  "+color.upper())
        dot = QPixmap(36, 36)
        dot.fill(Qt.GlobalColor.transparent)
        p = QPainter(dot)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(theme.BORDER))
        p.setBrush(QColor(color))
        p.drawEllipse(1, 1, 34, 34)
        p.end()
        self.color_button.setIcon(QIcon(dot))
        self.color_button.setIconSize(QSize(18, 18))

    def _choose_color(self):
        color = QColorDialog.getColor(QColor(self.current.color), self, "文字顏色",
                                      QColorDialog.ColorDialogOption.DontUseNativeDialog)
        if color.isValid():
            self.current.color = color.name()
            self._sync_color()
            self.changed.emit()

    def _title(self, i):
        content = " ".join(self.layers[i].text.split())
        return f"{i+1:02d}   " + ((content[:10] + "…" if len(content)>10 else content) or "輸入文字")

    def select(self, index):
        if not 0 <= index < len(self.layers):
            return
        self.index = index
        self._loading = True
        layer = self.current
        self.switcher.clear()
        self.switcher.addItems([self._title(i) for i in range(len(self.layers))])
        self.switcher.setCurrentIndex(index)
        self.editor.setPlainText(layer.text)
        self._sync_style()
        self.size_input.setValue(layer.size)
        self._sync_color()
        for btn in self.alignment.buttons():
            btn.setChecked(btn.property("alignment") == layer.align)
        self._loading = False
        self.sync_geometry([])
        self.selected.emit(index)

    def add(self):
        for i, item in enumerate(self.layers):
            if not item.text.strip():
                self.select(i)
                self.editor.setFocus()
                return
        layer = self.current
        self.layers.append(TextLayer(family=layer.family, style=layer.style, size=layer.size,
                                     color=layer.color, align=layer.align, x=layer.x,
                                     y=(layer.y + max(.13, (layer.text.count("\n")+1)*layer.size*1.3 /
                                                       self._size[1] + .025)) % .89))
        self.select(len(self.layers)-1)
        self.editor.setFocus()
        self.changed.emit()

    def remove(self):
        self.layers.pop(self.index)
        if not self.layers:
            self.layers.append(TextLayer())
        self.select(min(self.index, len(self.layers)-1))
        self.changed.emit()

    def _edit(self):
        if self._loading:
            return
        layer = self.current
        layer.text = self.editor.toPlainText()
        layer.style = self.style.currentData()
        layer.align = self.alignment.checkedButton().property("alignment")
        layer.size = self.size_input.value()
        self.switcher.setItemText(self.index, self._title(self.index))
        self.changed.emit()

    def _position(self):
        self.move_to(self.x_input.value(), self.y_input.value())

    def move_to(self, x, y):
        w, h = self._size
        self.current.x = max(0, min(1, x/w))
        self.current.y = max(0, min(1, y/h))
        self.changed.emit()

    def set_canvas_size(self, size):
        self._size = size
        self.sync_geometry([])

    def sync_geometry(self, boxes):
        w, h = self._size
        box = boxes[self.index] if self.index < len(boxes) else None
        x, y = round(w*self.current.x), round(h*self.current.y)
        if box and not box.isEmpty():
            x, y = round(box.x()), round(box.y())
        for spin, value, limit in ((self.x_input, x, w), (self.y_input, y, h)):
            with QSignalBlocker(spin):
                spin.setMaximum(limit-1)
                spin.setValue(value)
        overflow = any(b.width()>w or b.height()>h for b in boxes)
        self.hint.setText("文字超出畫布，請換行或縮小字級。" if overflow else "可直接在預覽上拖曳文字。")
        self.hint.setStyleSheet(f"font-size: 12px; color: {theme.DANGER if overflow else theme.TEXT_SECONDARY};")
