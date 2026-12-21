from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPoint, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QMenu,
    QProgressBar,
    QSizePolicy,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.compositor import (
    CropBox,
    IDENTITY_TRANSFORM,
    LayerTransform,
    PRESET_ORDER,
    SUPPORTED_EXTENSIONS,
    apply_text_overlay,
    aspect_ratio_matches,
    build_composite,
    build_layer_preview,
    get_layout_preset,
    list_products_from_source,
    load_layers,
)
from ui import theme
from ui.crop_dialog import CropDialog
from ui.preview import PreviewPane
from ui.widgets import (
    ActionButton,
    icon,
    label,
    button,
    PathRow,
    PresetButton,
    TransformPanel,
)
from ui.text_panel import TextPanel
from ui.text_render import render_text
from ui.worker import CompositeWorker


SIDEBAR_WIDTH = 368
WINDOW_MIN_SIZE = (960, 640)


def pil_to_qpixmap(pil_image: Image.Image) -> QPixmap:
    rgba = pil_image.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimage = QImage(data, rgba.width, rgba.height, 4 * rgba.width, QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(qimage)


PRESET_SUBLABEL = {
    "1:1": "1080×1080",
    "9:16": "1080×1920",
    "16:9": "1920×1080",
    "3:4": "1080×1440",
}
PRODUCT_FILE_FILTER = f"商品檔案 ({' '.join(f'*{ext}' for ext in SUPPORTED_EXTENSIONS)})"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("xFRAME808")
        self.setMinimumSize(*WINDOW_MIN_SIZE)

        self._worker: CompositeWorker | None = None
        self._current_preset_id = PRESET_ORDER[0]
        self._layer_cache_key: tuple[str, str, str, str, str] | None = None
        self._layer_cache: tuple[Image.Image | None, Image.Image | None] | None = None
        self._layer_crops: dict[str, dict[str, CropBox]] = {
            "background": {},
            "foreground": {},
        }
        self._bg_transform: LayerTransform = IDENTITY_TRANSFORM
        self._fg_transform: LayerTransform = IDENTITY_TRANSFORM
        self._product_transforms: dict[str, LayerTransform] = {}
        self._current_product_path: Path | None = None
        self._products: list[Path] = []

        self._source_error = ""
        self._processing = False
        self._base_preview = None
        self._text_overlay = None
        self.resize(1192, 794)
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(28, 20, 28, 24)
        root.setSpacing(18)
        root.addLayout(self._build_header())

        body = QHBoxLayout()
        body.setSpacing(18)
        body.addWidget(self._build_sidebar())
        self._preview = PreviewPane()
        self._text.picking.connect(self._preview._canvas.set_sampling)
        self._preview._canvas.sampled.connect(self._text.sample_color)
        self._text.page_changed.connect(self._on_text_page)
        self._preview._canvas.text_selected.connect(self._select_text)
        self._preview._canvas.text_moved.connect(self._text.move_to)
        self._preview.thumbnail_clicked.connect(self._on_thumbnail_clicked)
        self._preview.product_transform_changed.connect(self._on_product_transform_changed)
        self._preview.apply_product_transform_to_all_requested.connect(
            self._on_apply_product_transform_to_all
        )
        body.addWidget(self._preview, 1)
        root.addLayout(body, 1)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(40)
        self._preview_timer.timeout.connect(self._update_preview)
        self._text_timer = QTimer(self)
        self._text_timer.setSingleShot(True)
        self._text_timer.setInterval(16)
        self._text_timer.timeout.connect(self._paint_text)
        self._apply_preset_to_preview()
        self._update_state()

    def _build_header(self):
        head = QHBoxLayout()
        head.setSpacing(12)
        name = QVBoxLayout()
        name.setSpacing(0)
        eyebrow = label("xFRAME808", 13, 600, theme.ACCENT)
        name.addWidget(eyebrow)
        name.addWidget(label("商品套框", 32, 600))
        head.addLayout(name)
        head.addStretch(1)
        self._add_btn = button("", "加入商品檔案或資料夾", self._browse_input)
        self._menu_btn = button("", "更多工具", self._show_tools)
        for btn, glyph, tone in ((self._add_btn, "plus", theme.YELLOW), (self._menu_btn, "more", theme.BG_PANEL)):
            btn.setFixedSize(44, 44)
            btn.setIcon(icon(glyph, 22))
            btn.setIconSize(QSize(22, 22))
            btn.setStyleSheet(f"""
                QPushButton {{ border-radius: 22px; background: {tone}; padding: 0; min-height: 40px; }}
                QPushButton:hover {{ border-color: {theme.BORDER_STRONG}; }}
                QPushButton:focus {{ border-color: {theme.ACCENT}; }}
            """)
            head.addWidget(btn)
        self._add_btn.setShortcut(QKeySequence.StandardKey.Open)
        return head

    def _show_tools(self):
        menu = QMenu(self)
        menu.addAction("選擇商品檔案", lambda: self._choose_source(False))
        menu.addAction("選擇商品資料夾", lambda: self._choose_source(True))
        menu.addSeparator()
        menu.addAction("開啟輸出資料夾", self._open_output).setEnabled(bool(self._output_row.text()))
        menu.addAction("關於 xFRAME808", lambda: QMessageBox.about(
            self, "關於 xFRAME808", "xFRAME808  3.5.2\n\n批次為商品圖片與短片加字、套框。\n影片預覽顯示第一幀，輸出會保留原有音軌。"
        ))
        menu.exec(self._menu_btn.mapToGlobal(self._menu_btn.rect().bottomRight()) - QPoint(menu.sizeHint().width(), 0))
        menu.deleteLater()

    def _open_output(self):
        path = self._output_row.text()
        if path and Path(path).is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setFixedWidth(SIDEBAR_WIDTH)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        tabs = QFrame()
        tabs.setStyleSheet(f"QFrame {{ background: {theme.BG_PANEL}; border-radius: 22px; }}")
        tab_row = QHBoxLayout(tabs)
        tab_row.setContentsMargins(4, 4, 4, 4)
        self._tab_group = QButtonGroup(self)
        self._media_tab = button("素材", "商品、圖層與輸出比例", self._switch_tab)
        self._text_tab = button("文字", "輸入文字與調整字型", self._switch_tab)
        for btn, glyph in ((self._media_tab, "layers"), (self._text_tab, "type")):
            self._tab_group.addButton(btn)
            btn.setCheckable(True)
            btn.setIcon(icon(glyph, 17))
            btn.setFixedHeight(36)
            btn.setStyleSheet(f"""
                QPushButton {{ background: transparent; font-weight: 600; font-size: 14px; }}
                QPushButton:hover {{ background: {theme.BG_HOVER}; }}
                QPushButton:checked {{ background: {theme.BG_BASE}; color: {theme.ACCENT}; }}
            """)
            tab_row.addWidget(btn, 1)
        self._media_tab.setChecked(True)
        layout.addWidget(tabs)
        scroll = QScrollArea()
        self._settings_scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        settings = QVBoxLayout(content)
        settings.setContentsMargins(0, 0, 0, 0)
        settings.setSpacing(14)
        self._ratio_section = self._build_ratio_section()
        self._layers_section = self._build_layers_section()
        settings.addWidget(self._ratio_section)
        settings.addWidget(self._layers_section)
        self._text = TextPanel()
        self._text.hide()
        self._text.changed.connect(self._edit_text)
        self._text.selected.connect(self._show_selection)
        settings.addWidget(self._text)
        settings.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        layout.addWidget(self._build_bottom())
        return side

    def _on_text_page(self):
        scroll = self._settings_scroll.verticalScrollBar()
        if self._text.page is not None:
            self._saved_scroll = scroll.value()
            scroll.setValue(0)
        else:
            scroll.setValue(getattr(self, "_saved_scroll", 0))
        self._enable_export()

    def _switch_tab(self):
        self._text.dismiss()
        editing = self._text_tab.isChecked()
        self._ratio_section.setVisible(not editing)
        self._layers_section.setVisible(not editing)
        self._text.setVisible(editing)
        self._settings_scroll.verticalScrollBar().setValue(0)
        self._show_selection()
        if editing:
            self._text.editor.setFocus()

    def _select_text(self, index):
        self._text_tab.setChecked(True)
        self._switch_tab()
        if index != self._text.index:
            self._text.select(index)

    def _show_selection(self):
        canvas = self._preview._canvas
        canvas.set_text_boxes(canvas.text_boxes, self._text.index if self._text_tab.isChecked() else -1)
        self._text.sync_geometry(canvas.text_boxes)

    def _edit_text(self):
        self._status_pill_label.clear()
        count = sum(bool(layer.text.strip()) for layer in self._text.layers)
        self._text_tab.setText(f"文字  {count}" if count else "文字")
        if len(self._preview._canvas.text_boxes) > len(self._text.layers):
            # Never leave removed text available for hit testing, even for one frame.
            self._text_timer.stop()
            self._paint_text()
        elif not self._text_timer.isActive():
            self._text_timer.start()

    def _paint_text(self):
        # Keep typing and dragging independent of image I/O and video decoding.
        if self._base_preview is None or not self._has_selected_layers():
            self._update_preview()
            return
        try:
            self._compose_text()
        except Exception as exc:
            self._preview_valid = False
            self._preview.set_status(f"無法預覽文字\n{exc}", error=True)
        self._enable_export()

    def _compose_text(self):
        overlay, boxes = render_text(self._text.layers, self._base_preview.size)
        image = apply_text_overlay(self._base_preview, overlay)
        self._text_overlay = overlay
        self._preview.set_pixmap(pil_to_qpixmap(image))
        self._preview._canvas.set_text_boxes(boxes, self._text.index if self._text_tab.isChecked() else -1)
        self._text.sync_geometry(boxes)
        self._preview_valid = True

    @staticmethod
    def _card(title):
        card = QFrame()
        card.setProperty("card", True)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(8)
        heading = QHBoxLayout()
        heading.addWidget(label(title, 16, 600))
        heading.addStretch(1)
        layout.addLayout(heading)
        return card, layout, heading

    def _build_ratio_section(self):
        card, layout, heading = self._card("輸出比例")
        self._hint_label = label("白底輸出", 12, 400, theme.TEXT_SECONDARY)
        heading.addWidget(self._hint_label)
        row = QHBoxLayout()
        row.setContentsMargins(0, 4, 0, 0)
        row.setSpacing(4)
        self._preset_button_refs = {}
        for pid in PRESET_ORDER:
            btn = PresetButton(pid, PRESET_SUBLABEL[pid])
            btn.clicked.connect(lambda checked=False, value=pid: self._on_preset_selected(value))
            self._preset_button_refs[pid] = btn
            row.addWidget(btn, 1)
        self._preset_button_refs[self._current_preset_id].setChecked(True)
        layout.addLayout(row)
        return card

    def _build_layers_section(self):
        card, layout, heading = self._card("素材與圖層")
        self._count = label("", 12, 400, theme.TEXT_SECONDARY)
        heading.addWidget(self._count)
        self._input_row = PathRow("商品來源", "選擇單一檔案或資料夾", "image", theme.BLUE)
        self._input_row.browse_requested.connect(self._browse_input)
        layout.addWidget(self._input_row)
        self._fg_row = PathRow("前景套框", "選擇透明或白底圖片", "front", theme.PINK, layer=True)
        self._bg_row = PathRow("後景底圖", "選擇背景圖片", "layers", theme.GREEN, layer=True)
        self._bg_row.browse_requested.connect(self._browse_background)
        self._bg_row.crop_requested.connect(self._crop_background)
        self._bg_row.clear_requested.connect(self._clear_background)
        self._fg_row.browse_requested.connect(self._browse_foreground)
        self._fg_row.crop_requested.connect(self._crop_foreground)
        self._fg_row.clear_requested.connect(self._clear_foreground)
        self._bg_transform_panel = TransformPanel("後景微調")
        self._fg_transform_panel = TransformPanel("前景微調")
        self._bg_transform_panel.transform_changed.connect(self._on_bg_transform_changed)
        self._fg_transform_panel.transform_changed.connect(self._on_fg_transform_changed)
        for row, panel in ((self._fg_row, self._fg_transform_panel), (self._bg_row, self._bg_transform_panel)):
            rule = QFrame()
            rule.setProperty("rule", True)
            rule.setFixedHeight(1)
            layout.addWidget(rule)
            layout.addWidget(row)
            layout.addWidget(panel)
            panel.hide()
        return card

    def _build_bottom(self):
        card, layout, heading = self._card("輸出設定")
        self._status_pill_label = label("", 12, 500, theme.SUCCESS)
        heading.addWidget(self._status_pill_label)
        self._output_row = PathRow("輸出資料夾", "選擇儲存位置", "folder", theme.BG_BASE)
        self._output_row.browse_requested.connect(self._browse_output)
        layout.addWidget(self._output_row)
        self._progress_box = QWidget()
        progress = QVBoxLayout(self._progress_box)
        progress.setContentsMargins(0, 0, 0, 4)
        progress.setSpacing(5)
        row = QHBoxLayout()
        self._frame_label = label("處理中…", 12, 400, theme.TEXT_SECONDARY)
        self._frame_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        row.addWidget(self._frame_label, 1)
        self._progress_count = label("", 12, 500)
        row.addWidget(self._progress_count)
        progress.addLayout(row)
        self._progress_track = QProgressBar()
        self._progress_track.setTextVisible(False)
        self._progress_track.setFixedHeight(6)
        self._progress_track.setStyleSheet(f"""
            QProgressBar {{ background: {theme.BORDER}; border: none; border-radius: 3px; }}
            QProgressBar::chunk {{ background: {theme.ACCENT}; border-radius: 3px; }}
        """)
        progress.addWidget(self._progress_track)
        self._progress_box.hide()
        layout.addWidget(self._progress_box)
        self._action_btn = ActionButton()
        self._action_btn.clicked.connect(self._on_start_clicked)
        layout.addWidget(self._action_btn)
        return card

    def _apply_preset_to_preview(self) -> None:
        preset = get_layout_preset(self._current_preset_id)
        self._preview.set_preset(self._current_preset_id, preset.canvas_size)
        self._text.set_canvas_size(preset.canvas_size)

    def _current_product_transform(self) -> LayerTransform:
        if self._current_product_path is None:
            return IDENTITY_TRANSFORM
        return self._product_transforms.get(str(self._current_product_path), IDENTITY_TRANSFORM)

    def _has_selected_layers(self) -> bool:
        return bool(self._bg_row.text() or self._fg_row.text() or any(
            layer.text.strip() for layer in self._text.layers
        ))

    def _layer_row(self, layer_key: str) -> PathRow:
        return self._bg_row if layer_key == "background" else self._fg_row

    def _layer_label(self, layer_key: str) -> str:
        return "後景底圖" if layer_key == "background" else "前景套框"

    def _current_layer_crop(self, layer_key: str) -> CropBox | None:
        return self._layer_crops[layer_key].get(self._current_preset_id)

    def _selected_layer_specs(self) -> tuple[Path | None, CropBox | None, Path | None, CropBox | None]:
        bg = Path(self._bg_row.text()) if self._bg_row.text() else None
        fg = Path(self._fg_row.text()) if self._fg_row.text() else None
        return bg, self._current_layer_crop("background"), fg, self._current_layer_crop("foreground")

    def _refresh_layer_row_state(self, layer_key: str) -> None:
        self._layer_row(layer_key).set_cropped(self._current_layer_crop(layer_key) is not None)
        panel = self._bg_transform_panel if layer_key == "background" else self._fg_transform_panel
        has_value = bool(self._layer_row(layer_key).text())
        panel.setVisible(has_value)
        panel.setEnabled(has_value)
        if not has_value:
            panel.set_collapsed(True)

    def _set_layer_selection(self, layer_key: str, path: Path, crop_box: CropBox | None = None) -> None:
        row = self._layer_row(layer_key)
        row.set_text(str(path))
        self._layer_crops[layer_key].clear()
        if crop_box is not None:
            self._layer_crops[layer_key][self._current_preset_id] = crop_box
        self._refresh_layer_row_state(layer_key)

    def _clear_layer_selection(self, layer_key: str) -> None:
        self._layer_row(layer_key).clear()
        self._layer_crops[layer_key].clear()
        self._refresh_layer_row_state(layer_key)

    def _normalize_crop_box(self, path: Path, crop_box: CropBox) -> CropBox | None:
        with Image.open(path) as image:
            full_box = (0, 0, image.width, image.height)
            preset = get_layout_preset(self._current_preset_id)
            if crop_box == full_box and aspect_ratio_matches(image.size, preset):
                return None
        return crop_box

    def _image_requires_crop(self, path: Path) -> bool:
        preset = get_layout_preset(self._current_preset_id)
        with Image.open(path) as image:
            return not aspect_ratio_matches(image.size, preset)

    def _run_crop_dialog(
        self,
        layer_key: str,
        path: Path,
        initial_crop_box: CropBox | None,
    ) -> tuple[bool, CropBox | None]:
        dialog = CropDialog(
            path,
            self._layer_label(layer_key),
            self._current_preset_id,
            get_layout_preset(self._current_preset_id).canvas_size,
            initial_crop_box=initial_crop_box,
            parent=self,
        )
        if dialog.exec() != dialog.DialogCode.Accepted:
            return False, None
        return True, self._normalize_crop_box(path, dialog.crop_box())

    def _select_layer_file(self, layer_key: str, title: str) -> None:
        path_str, _ = QFileDialog.getOpenFileName(self, title, "", "Images (*.png *.jpg *.jpeg *.webp)")
        if not path_str:
            return

        path = Path(path_str)
        try:
            crop_box = None
            if self._image_requires_crop(path):
                accepted, crop_box = self._run_crop_dialog(layer_key, path, None)
                if not accepted:
                    return
            self._set_layer_selection(layer_key, path, crop_box)
            self._invalidate_layer_cache()
            self._update_state()
        except Exception as exc:
            QMessageBox.warning(self, "警告", str(exc))

    def _edit_layer_crop(self, layer_key: str) -> None:
        row = self._layer_row(layer_key)
        if not row.text():
            return
        path = Path(row.text())
        try:
            accepted, crop_box = self._run_crop_dialog(layer_key, path, self._current_layer_crop(layer_key))
            if not accepted:
                return
            if crop_box is None:
                self._layer_crops[layer_key].pop(self._current_preset_id, None)
            else:
                self._layer_crops[layer_key][self._current_preset_id] = crop_box
            self._refresh_layer_row_state(layer_key)
            self._invalidate_layer_cache()
            self._update_state()
        except Exception as exc:
            QMessageBox.warning(self, "警告", str(exc))

    def _invalidate_layer_cache(self) -> None:
        self._layer_cache_key = None
        self._layer_cache = None

    def _get_loaded_layers(self) -> tuple[Image.Image | None, Image.Image | None]:
        bg, bg_crop, fg, fg_crop = self._selected_layer_specs()
        key = (self._current_preset_id, str(bg or ""), str(bg_crop or ""), str(fg or ""), str(fg_crop or ""))
        if key != self._layer_cache_key:
            self._layer_cache = load_layers(
                self._current_preset_id,
                background_path=bg,
                foreground_path=fg,
                background_crop_box=bg_crop,
                foreground_crop_box=fg_crop,
                allow_empty=True,
            )
            self._layer_cache_key = key
        assert self._layer_cache is not None
        return self._layer_cache

    def _validate_layers(self) -> str | None:
        if not self._has_selected_layers():
            return "請加入文字、前景套框或後景底圖。"
        try:
            self._get_loaded_layers()
        except Exception as exc:
            return str(exc)
        return None

    # ── Actions ─────────────────────────────────────────────────────────
    def _on_preset_selected(self, preset_id: str) -> None:
        if self._current_preset_id == preset_id:
            return
        self._current_preset_id = preset_id
        for pid, btn in self._preset_button_refs.items():
            btn.setChecked(pid == preset_id)
        self._apply_preset_to_preview()
        self._refresh_layer_row_state("background")
        self._refresh_layer_row_state("foreground")
        self._invalidate_layer_cache()
        # Canvas pixels differ per preset — transforms in old units no longer
        # make sense. Reset all transforms on preset switch.
        self._reset_all_transforms()
        self._update_state()

    def _reset_all_transforms(self) -> None:
        self._bg_transform = IDENTITY_TRANSFORM
        self._fg_transform = IDENTITY_TRANSFORM
        self._product_transforms.clear()
        self._bg_transform_panel.set_transform(IDENTITY_TRANSFORM)
        self._fg_transform_panel.set_transform(IDENTITY_TRANSFORM)
        if self._current_product_path is not None:
            self._preview.set_current_product(
                self._current_product_path, IDENTITY_TRANSFORM, expand=False
            )

    def _on_bg_transform_changed(self, t: LayerTransform) -> None:
        self._bg_transform = t
        self._schedule_preview()

    def _on_fg_transform_changed(self, t: LayerTransform) -> None:
        self._fg_transform = t
        self._schedule_preview()

    def _on_product_transform_changed(self, t: LayerTransform) -> None:
        if self._current_product_path is None:
            return
        key = str(self._current_product_path)
        if t.is_identity:
            self._product_transforms.pop(key, None)
        else:
            self._product_transforms[key] = t
        self._schedule_preview()

    def _on_apply_product_transform_to_all(self) -> None:
        if self._current_product_path is None or not self._products:
            return

        transform = self._current_product_transform()
        if transform.is_identity:
            self._product_transforms.clear()
        else:
            self._product_transforms = {str(path): transform for path in self._products}

        self._preview.set_current_product(
            self._current_product_path,
            transform,
            expand=not self._preview.product_panel().is_collapsed(),
        )
        self._schedule_preview()

    def _on_thumbnail_clicked(self, path_str: str) -> None:
        self._current_product_path = Path(path_str)
        transform = self._product_transforms.get(path_str, IDENTITY_TRANSFORM)
        self._preview.set_current_product(self._current_product_path, transform, expand=False)
        self._update_preview()

    def _schedule_preview(self) -> None:
        self._status_pill_label.clear()
        if self._has_selected_layers():
            self._preview_timer.start()

    def _browse_background(self) -> None:
        self._select_layer_file("background", "選擇後景底圖")

    def _browse_foreground(self) -> None:
        self._select_layer_file("foreground", "選擇前景套框")

    def _crop_background(self) -> None:
        self._edit_layer_crop("background")

    def _crop_foreground(self) -> None:
        self._edit_layer_crop("foreground")

    def _clear_background(self) -> None:
        self._clear_layer_selection("background")
        self._invalidate_layer_cache()
        self._update_state()

    def _clear_foreground(self) -> None:
        self._clear_layer_selection("foreground")
        self._invalidate_layer_cache()
        self._update_state()

    def _browse_input(self):
        menu = QMenu(self)
        menu.addAction("選擇商品檔案", lambda: self._choose_source(False))
        menu.addAction("選擇商品資料夾", lambda: self._choose_source(True))
        anchor = self.sender()
        if anchor is self._input_row:
            pos = anchor.mapToGlobal(anchor.rect().bottomLeft())
        else:
            pos = self._add_btn.mapToGlobal(self._add_btn.rect().bottomRight()) - QPoint(menu.sizeHint().width(), 0)
        menu.exec(pos)
        menu.deleteLater()

    def _choose_source(self, folder: bool):
        if folder:
            path = QFileDialog.getExistingDirectory(self, "選擇商品資料夾")
        else:
            path, _ = QFileDialog.getOpenFileName(self, "選擇商品檔案", "", PRODUCT_FILE_FILTER)
        if path:
            self._input_row.set_text(path)
            self._reload_product_list()
            self._update_state()

    def _reload_product_list(self):
        source = self._input_row.text()
        self._source_error = ""
        self._products = []
        if source:
            try:
                path = Path(source)
                if not path.exists():
                    self._source_error = "找不到商品來源，請重新選擇。"
                else:
                    self._products = list_products_from_source(path)
            except OSError as exc:
                self._source_error = f"無法讀取商品來源\n{exc}"
        self._product_transforms.clear()
        self._current_product_path = self._products[0] if self._products else None
        self._preview.set_products(self._products)
        self._preview.set_current_product(self._current_product_path, IDENTITY_TRANSFORM, expand=False)
        self._count.setText(f"{len(self._products)} 件商品" if self._products else "")

    def _browse_output(self):
        path = QFileDialog.getExistingDirectory(self, "選擇輸出資料夾")
        if path:
            self._output_row.set_text(path)
            self._update_state()

    def _update_state(self):
        self._status_pill_label.clear()
        self._preview_timer.stop()
        self._update_preview()

    def _update_preview(self):
        self._text_timer.stop()
        self._render_preview()
        self._enable_export()

    def _enable_export(self):
        if self._processing:
            return
        self._text.canvas_available = self._preview_valid
        valid = (self._preview_valid and bool(self._products) and bool(self._output_row.text())
                 and self._text.page is None)
        self._action_btn.set_mode(ActionButton.MODE_IDLE, enabled=valid)

    def _render_preview(self):
        self._preview_valid = False
        self._base_preview = self._text_overlay = None
        if self._source_error:
            self._preview.set_status(self._source_error, error=True)
            return
        if self._input_row.text() and not self._products:
            self._preview.set_status("這個來源沒有支援的圖片或影片。", error=True)
            return
        if not self._has_selected_layers():
            self._preview.set_status(
                "請加入文字、前景套框或後景底圖" if self._products else "加入文字或圖層，即可開始預覽"
            )
            return
        try:
            background, foreground = self._get_loaded_layers()
            if background is None and foreground is None:
                background = Image.new("RGBA", get_layout_preset(self._current_preset_id).canvas_size)
            args = dict(background=background, foreground=foreground,
                        background_transform=self._bg_transform, foreground_transform=self._fg_transform)
            if self._current_product_path:
                image = build_composite(self._current_preset_id, self._current_product_path,
                                        product_transform=self._current_product_transform(), **args)
            else:
                image = build_layer_preview(self._current_preset_id, **args)
            self._base_preview = image
            self._compose_text()
        except Exception as exc:
            self._preview.set_status(f"無法預覽\n{exc}", error=True)

    def _on_start_clicked(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            return

        if not self._input_row.text():
            QMessageBox.warning(self, "警告", "請先選擇商品來源。")
            return
        if not self._output_row.text():
            QMessageBox.warning(self, "警告", "請先選擇輸出資料夾。")
            return

        bg, bg_crop, fg, fg_crop = self._selected_layer_specs()
        if not self._has_selected_layers():
            QMessageBox.warning(self, "警告", "請加入文字、前景套框或後景底圖。")
            return

        input_source = Path(self._input_row.text())
        output_dir = Path(self._output_row.text())
        try:
            products = list_products_from_source(input_source)
        except OSError as exc:
            QMessageBox.warning(self, "無法讀取來源", str(exc))
            return
        if not products:
            QMessageBox.warning(self, "警告", "商品來源沒有圖片或影片檔案。")
            return

        layer_error = self._validate_layers()
        if layer_error is not None:
            QMessageBox.warning(self, "警告", layer_error)
            return

        # Include the last keystroke even if the preview timer has not fired yet.
        self._update_state()
        if not self._preview_valid:
            return
        self._set_processing(True, len(products))

        product_transforms_by_path: dict[Path, LayerTransform] = {
            Path(k): v for k, v in self._product_transforms.items()
        }
        self._worker = CompositeWorker(
            self._current_preset_id,
            input_source,
            output_dir,
            background_path=bg,
            foreground_path=fg,
            background_crop_box=bg_crop,
            foreground_crop_box=fg_crop,
            background_transform=self._bg_transform,
            foreground_transform=self._fg_transform,
            product_transforms=product_transforms_by_path,
            text_overlay=self._text_overlay,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.frame_progress.connect(self._on_frame_progress)
        self._worker.completed.connect(self._on_finished)
        self._worker.cancelled.connect(self._on_cancelled)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _set_processing(self, running: bool, total: int = 0):
        self._processing = running
        for control in (self._bg_row, self._fg_row, self._input_row, self._output_row,
                        self._bg_transform_panel, self._fg_transform_panel,
                        self._preview.product_panel(), self._preview._thumbnails,
                        self._text, self._text_tab, self._media_tab, self._preview._canvas,
                        self._add_btn, self._menu_btn, *self._preset_button_refs.values()):
            control.setEnabled(not running)
        self._progress_box.setVisible(running)
        if running:
            self._progress_total = total
            self._progress_track.setRange(0, total)
            self._on_progress(0, total, "")
            self._action_btn.set_mode(ActionButton.MODE_RUNNING, enabled=True)
        else:
            self._progress_total = 0
            self._refresh_layer_row_state("background")
            self._refresh_layer_row_state("foreground")
            self._preview.set_current_product(self._current_product_path, self._current_product_transform(), expand=False)
            self._update_state()

    def _on_progress(self, current: int, total: int, output_path: str):
        self._progress_count.setText(f"{current} / {total}")
        self._progress_track.setValue(current)
        self._frame_label.setText("處理中…")

    def _on_frame_progress(self, current: int, total: int, name: str):
        if total > 0:
            text = f"{current} / {total} 幀  ·  {name}"
            self._frame_label.setText(self._frame_label.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, self._frame_label.width()
            ))

    def _on_finished(self):
        total = self._progress_total
        self._set_processing(False)
        self._status_pill_label.setText(f"已輸出 {total} 件")
        box = QMessageBox(QMessageBox.Icon.Information, "套框完成",
                          f"已輸出 {total} 件商品", parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setInformativeText(self._output_row.text())
        open_button = box.addButton("開啟資料夾", QMessageBox.ButtonRole.ActionRole)
        box.addButton("完成", QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        if box.clickedButton() is open_button:
            self._open_output()

    def _on_cancelled(self):
        current, total = self._progress_track.value(), self._progress_total
        self._set_processing(False)
        self._status_pill_label.setText(f"已取消，完成 {current} / {total} 件")

    def _on_error(self, message: str):
        self._set_processing(False)
        QMessageBox.critical(self, "無法輸出", message)

    def closeEvent(self, event):
        if self._worker is not None and self._worker.isRunning():
            event.ignore()
            self._worker.cancel()
            self._frame_label.setText("正在取消，請稍後再關閉")
            return
        super().closeEvent(event)
