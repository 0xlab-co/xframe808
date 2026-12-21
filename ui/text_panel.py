"""Editing controls for reusable text placed above the product and its frame."""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QPainter, QPixmap, QIcon, QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup, QFileDialog, QFrame,
    QHBoxLayout, QMessageBox, QPlainTextEdit, QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)

from ui import theme
from ui.choice_page import Choice, ChoicePage, LOAD
from ui.color_page import ColorPage
from ui.text_render import NOTO, WEIGHTS, TextLayer, font_choices, register_noto
from ui.widgets import button, icon, label

STYLE_NAMES = {"Thin": "極細", "ExtraLight": "特細", "Light": "細體", "Regular": "標準",
               "Medium": "中黑", "SemiBold": "半粗", "Bold": "粗體", "ExtraBold": "特粗",
               "Black": "超粗", "Black Italic": "超粗斜體", "Book": "書體"}


def _number(title, start, end):
    box = QSpinBox()
    box.setAccessibleName(title)
    box.setRange(start, end)
    box.setKeyboardTracking(False)
    box.setAlignment(Qt.AlignmentFlag.AlignCenter)
    box.setFixedHeight(36)
    box.setStyleSheet(f"""
        QSpinBox {{ background: {theme.BG_BASE}; border: 2px solid transparent;
                   border-radius: 18px; font-size: 14px; }}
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
    picking = Signal(bool)
    page_changed = Signal()

    def __init__(self):
        super().__init__()
        self.setProperty("card", True)
        self.layers = [TextLayer()]
        self.index = 0
        self._size = (1080, 1080)
        self._loading = False
        self._local = []
        register_noto()
        self.page = None
        self.recent_colors = []
        self.canvas_available = False
        self._escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._escape.setEnabled(False)
        self._escape.activated.connect(self._escape_page)
        self._stack = QVBoxLayout(self)
        self._stack.setContentsMargins(18, 16, 18, 16)
        self._stack.setSpacing(0)
        self._controls = QWidget()
        self._stack.addWidget(self._controls)
        layout = QVBoxLayout(self._controls)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        _row(layout, (label("文字圖層", 16, 600), 1),
             (label("整批共用", 12, 400, theme.TEXT_SECONDARY), 0))
        self.switcher = Choice("切換文字圖層")
        self.switcher.activated.connect(self.select)
        self.new_button = button("新增", "新增文字圖層", self.add)
        self.new_button.setIcon(icon("plus", 16))
        self.new_button.setStyleSheet(f"QPushButton {{ background: {theme.BG_BASE}; color: {theme.ACCENT}; }}")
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
        self.color_button.setStyleSheet("padding: 0 6px; border-radius: 18px;")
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
                QPushButton {{ padding: 0 4px; border-radius: 18px; background: transparent; }}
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
        for combo, kind in ((self.family, "font"), (self.style, "weight"), (self.switcher, "layer")):
            combo.requested.connect(lambda field=combo, role=kind: self._open_choices(field, role))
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

    def _open(self, page):
        self._controls.hide()
        self._stack.addWidget(page)
        self.page = page
        page.cancelled.connect(self.dismiss)
        page.show()
        self._escape.setEnabled(True)
        self.page_changed.emit()

    def _open_choices(self, combo, kind):
        if self.page is not None:
            return
        page = ChoicePage(combo, kind, self.current)
        page.chosen.connect(self._choose_item)
        self._open(page)
        page.rows[combo.currentIndex()].setFocus(Qt.FocusReason.OtherFocusReason)

    def _choose_item(self, index):
        combo = self.page.source
        self.dismiss()
        combo.setCurrentIndex(index)
        combo.activated.emit(index)

    def _choose_color(self):
        if self.page is not None:
            return
        page = ColorPage(self.current.color, self.recent_colors)
        page.dropper.setEnabled(self.canvas_available)
        page.dropper.toggled.connect(self.picking.emit)
        page.preview.connect(self._preview_color)
        page.accepted.connect(self._commit_color)
        self._open(page)
        page.palette_tab.setFocus(Qt.FocusReason.OtherFocusReason)

    def _preview_color(self, color):
        self.current.color = color
        self.changed.emit()

    def sample_color(self, color):
        if isinstance(self.page, ColorPage) and self.page.dropper.isChecked():
            self.page.choose(color)

    def _commit_color(self, color):
        self.page.original = color
        self.recent_colors = [color] + [c for c in self.recent_colors if c != color][:27]
        self.dismiss()

    def _escape_page(self):
        if isinstance(self.page, ColorPage) and self.page.dropper.isChecked():
            self.page.dropper.setChecked(False)
        else:
            self.dismiss()

    def dismiss(self):
        page = self.page
        if page is None:
            return
        self.page = None
        self._escape.setEnabled(False)
        if isinstance(page, ColorPage):
            page.dropper.setChecked(False)
            self.current.color = page.original
            self._sync_color()
            self.changed.emit()
            source = self.color_button
        else:
            source = page.source
        self._stack.removeWidget(page)
        page.hide()
        page.deleteLater()
        self._controls.show()
        source.setFocus(Qt.FocusReason.OtherFocusReason)
        self.page_changed.emit()

    def _title(self, i):
        content = " ".join(self.layers[i].text.split())
        return f"{i+1:02d}   " + ((content[:10] + "…" if len(content)>10 else content) or "輸入文字")

    def select(self, index):
        if not 0 <= index < len(self.layers):
            return
        self.dismiss()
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
