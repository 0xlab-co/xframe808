"""Workspace checks using real thumbnail clicks, pointer gestures and exported pixels."""
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PIL.ImageQt import fromqimage
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from core.compositor import batch_composite
from ui import theme
from ui.main_window import MainWindow


class DirectEditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(theme.build_global_stylesheet())

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "商品"
        self.folder.mkdir()
        self.a, self.b = self.folder / "A.png", self.folder / "B.png"
        Image.new("RGB", (60, 120), "red").save(self.a)
        Image.new("RGB", (160, 80), "blue").save(self.b)
        self.w = MainWindow()
        self.addCleanup(self.w.close)
        self.w._input_row.set_text(str(self.folder))
        self.w._output_row.set_text(str(self.root))
        self.w._reload_product_list()
        self.w._update_state()
        self.pane = self.w._preview
        self.canvas = self.pane._canvas
        self.w.show()
        self.app.processEvents()

    def choose(self, path):
        QTest.mouseClick(self.pane._thumbnails._thumbs[str(path)], Qt.MouseButton.LeftButton)
        self.app.processEvents()

    def pixels(self):
        self.assertIsNotNone(self.canvas._pixmap, self.canvas._status)
        return fromqimage(self.canvas._pixmap.toImage()).convert("RGB")

    def drag(self, a, b, widget=None):
        target = widget or self.canvas
        QTest.mousePress(target, Qt.MouseButton.LeftButton, pos=a)
        QTest.mouseMove(target, b)
        QTest.mouseRelease(target, Qt.MouseButton.LeftButton, pos=b)
        self.app.processEvents()

    def test_source_and_thumbnails_immediately_preview_without_other_layers(self):
        self.assertEqual(self.pixels().getpixel((540, 0)), (255, 0, 0))
        self.assertEqual(self.pixels().getpixel((269, 540)), (255, 255, 255))
        self.assertEqual(self.pixels().getpixel((270, 540)), (255, 0, 0))
        self.assertTrue(self.w._action_btn.isEnabled())
        self.choose(self.b)
        self.assertEqual(self.pixels().getpixel((0, 540)), (0, 0, 255))
        self.assertEqual(self.pixels().getpixel((540, 269)), (255, 255, 255))
        self.choose(self.a)
        self.assertEqual(self.pixels().getpixel((540, 540)), (255, 0, 0))
        self.assertTrue(self.pane.product_panel().is_collapsed())

    def test_drag_move_resize_and_fine_tune_per_product(self):
        fit = self.canvas._fit_rect()
        c = fit.center().toPoint()
        self.drag(c, c + QPoint(34, 21))
        moved = self.w._current_product_transform()
        self.assertAlmostEqual(moved.offset_x, 34 * 1080 / fit.width(), delta=1)
        self.assertAlmostEqual(moved.offset_y, 21 * 1080 / fit.height(), delta=1)
        self.assertEqual(moved, self.pane.product_panel().transform())
        self.choose(self.b)
        self.assertTrue(self.w._current_product_transform().is_identity)
        self.choose(self.a)
        self.assertEqual(moved, self.w._current_product_transform())
        self.pane.reset_button.click()
        start = self.canvas.image_rect().bottomRight().toPoint()
        self.drag(start, start - QPoint(32, 64))
        t = self.w._current_product_transform()
        self.assertLess(t.scale, 1.0)
        self.assertLess(t.offset_y, 0)
        self.assertAlmostEqual(self.canvas.image_rect().top(), fit.top(), delta=1.0)
        self.pane.product_panel()._sliders[0].setValue(t.offset_x + 1)
        self.assertEqual(self.w._current_product_transform().offset_x, t.offset_x + 1)

    def test_cropped_fill_and_reset_are_synced_with_output(self):
        self.pane.fill_button.click()
        self.assertEqual(self.pixels().getpixel((1, 1)), (255, 0, 0))
        self.pane.fit_button.click()
        self.assertEqual(self.pixels().getpixel((1, 1)), (255, 255, 255))
        self.pane.crop_button.click()
        self.app.processEvents()
        self.assertFalse(self.w._action_btn.isEnabled())
        self.pane.lock_button.click()
        self.pane.apply_button.click()
        self.app.processEvents()
        t = self.w._current_product_transform()
        self.assertIsNotNone(t.crop)
        self.assertEqual(self.pixels().getpixel((0, 0)), (255, 0, 0))
        self.pane.product_panel()._sliders[0].setValue(111)
        self.w._update_preview()
        t = self.w._current_product_transform()
        self.assertIsNotNone(t.crop)
        out = list(batch_composite("1:1", self.a, self.root, product_transforms={self.a: t}))[0][2]
        with Image.open(out) as saved:
            self.assertEqual(saved.convert("RGB").tobytes(), self.pixels().tobytes())
        self.pane.crop_button.click()
        self.pane.crop_canvas.reset_crop()
        self.pane.cancel_button.click()
        self.assertEqual(self.w._current_product_transform(), t)
        self.pane.reset_button.click()
        self.assertTrue(self.w._current_product_transform().is_identity)

    def test_preview_layer_buttons_select_front_to_back(self):
        self.w._set_layer_selection("background", self.b)
        self.w._set_layer_selection("foreground", self.b)
        self.w._update_state()
        self.app.processEvents()
        buttons = sorted(self.pane.layer_buttons.values(), key=lambda b: b.x())
        self.assertEqual([b.text() for b in buttons], ["前景", "商品", "後景"])
        for button, key in zip(buttons, ("foreground", "product", "background")):
            self.assertTrue(button.isVisible())
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            self.assertTrue(button.isChecked())
            self.assertEqual(self.canvas.active, key)
            self.pane.crop_button.click()
            self.assertEqual(self.pane._crop_heading.text(), "裁切" + button.text())
            self.pane.cancel_button.click()
            self.app.processEvents()

    def test_layers_move_independently_and_fit_to_new_ratio(self):
        self.w._set_layer_selection("background", self.b)
        self.w._set_layer_selection("foreground", self.b)
        self.w._update_state()
        self.app.processEvents()
        for key in ("foreground", "background"):
            self.pane.layer_buttons[key].click()
            c = self.canvas._fit_rect().center().toPoint()
            self.drag(c, c + QPoint(-35, 5))
        self.assertLess(self.w._fg_transform.offset_x, 0)
        self.assertLess(self.w._bg_transform.offset_x, 0)
        self.assertTrue(self.w._current_product_transform().is_identity)
        self.w._on_preset_selected("9:16")
        self.assertEqual(self.pixels().size, (1080, 1920))
        self.assertTrue(self.w._fg_transform.is_identity)
        self.assertTrue(self.w._bg_transform.is_identity)
        self.w._set_processing(True)
        self.assertFalse(self.pane.crop_button.isEnabled())
        self.w._set_processing(False)

    def test_slider_and_arrow_precision_do_not_shrink_canvas_or_lose_crop(self):
        height = self.canvas.height()
        self.pane.crop_button.click()
        self.pane.lock_button.click()
        self.pane.apply_button.click()
        panel = self.pane.product_panel()
        panel._toggle.click()
        self.app.processEvents()
        self.assertGreaterEqual(self.canvas.height(), height)
        self.assertTrue(self.w._layers_section.isAncestorOf(panel))
        self.assertTrue(panel._values[0].isVisible())
        panel._values[0].setValue(41)
        self.assertEqual(panel._sliders[0].value(), 41)
        self.w._update_preview()
        self.canvas.setFocus()
        QTest.keyClick(self.canvas, Qt.Key.Key_Right)
        QTest.keyClick(self.canvas, Qt.Key.Key_Up, Qt.KeyboardModifier.ShiftModifier)
        t = self.w._current_product_transform()
        self.assertEqual((t.offset_x, t.offset_y), (42, -10))
        self.assertIsNotNone(t.crop)
        self.assertEqual(panel.transform(), t)

    def test_drag_can_start_immediately_after_slider_and_escape_rolls_back(self):
        self.pane.product_panel()._sliders[0].setValue(63)
        c = self.canvas._fit_rect().center().toPoint()
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=c)
        QTest.mouseMove(self.canvas, c + QPoint(60, 10))
        QTest.qWait(80)
        self.assertIsNotNone(self.canvas.drag)
        self.assertGreater(self.pane.product_panel().transform().offset_x, 63)
        QTest.keyClick(self.canvas, Qt.Key.Key_Escape)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=c + QPoint(60, 10))
        self.assertEqual(self.w._current_product_transform().offset_x, 63)
        self.assertEqual(self.pane.product_panel().transform(), self.w._current_product_transform())

    def test_ratio_keeps_separate_edits_and_new_source_uses_full_fit(self):
        self.pane.fill_button.click()
        self.w._on_preset_selected("16:9")
        self.assertTrue(self.w._current_product_transform().is_identity)
        self.w._on_preset_selected("1:1")
        self.assertEqual(self.w._current_product_transform().mode, "fill")
        self.w._on_preset_selected("3:4")
        self.w._input_row.set_text(str(self.a))
        self.w._reload_product_list()
        self.w._on_preset_selected("1:1")
        self.assertTrue(self.w._current_product_transform().is_identity)

    def test_crop_target_cannot_change_during_pending_adjustment(self):
        self.w._set_layer_selection("background", self.b)
        self.w._update_state()
        self.pane.product_panel()._sliders[0].setValue(45)
        self.pane.layer_buttons["background"].click()
        self.pane.crop_button.click()
        self.assertIn("後景", self.pane._crop_heading.text())
        QTest.qWait(90)
        self.pane.lock_button.click()
        self.pane.apply_button.click()
        self.assertIsNotNone(self.w._bg_transform.crop)
        self.assertIsNone(self.w._current_product_transform().crop)

    def test_clicking_text_from_media_does_not_jump_after_layout_changes(self):
        self.w._text_tab.click()
        self.w._text.editor.setPlainText("abc")
        self.w._update_preview()
        self.w._text.move_to(760, 860)
        self.w._update_preview()
        self.w._media_tab.click()
        self.app.processEvents()
        box = self.canvas.text_boxes[0]
        start = self.canvas._mapped(box).center().toPoint()
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=start)
        self.app.processEvents()
        QTest.mouseMove(self.canvas, start + QPoint(1, 1))
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=start + QPoint(1, 1))
        self.w._update_preview()
        self.assertTrue(self.w._text_tab.isChecked())
        delta = self.canvas.text_boxes[0].topLeft() - box.topLeft()
        self.assertLess(delta.manhattanLength(), 10)

    def test_first_preview_does_not_wait_for_entire_thumbnail_strip(self):
        from unittest.mock import patch
        from ui import thumbnail_strip
        for i in range(24):
            Image.new("RGB", (24, 48), "green").save(self.folder / f"C{i}.png")
        with patch.object(thumbnail_strip, "_load_thumb_pixmap", wraps=thumbnail_strip._load_thumb_pixmap) as load:
            self.w._reload_product_list()
            self.w._update_state()
            self.assertEqual(self.pixels().getpixel((540, 10)), (255, 0, 0))
            self.assertEqual(load.call_count, 0)
            QTest.qWait(80)
            self.assertLess(load.call_count, 26)
            self.assertIsNotNone(self.pane._thumbnails._thumbs[str(self.a)]._pixmap)

    def test_fine_tuning_cannot_lose_entire_object(self):
        panel = self.pane.product_panel()
        panel._sliders[0].setValue(-1080)
        self.w._update_preview()
        self.assertGreater(self.canvas.image_rect().width(), 0)
        self.assertEqual(panel.transform(), self.w._current_product_transform())

    def test_correcting_long_text_restores_picture_handles(self):
        self.w._text_tab.click()
        self.w._text.editor.setPlainText("x" * 4200)
        self.w._paint_text()
        self.assertFalse(self.w._preview_valid)
        self.w._text.editor.setPlainText("商品")
        self.w._paint_text()
        self.w._media_tab.click()
        self.assertTrue(self.w._preview_valid)
        self.assertTrue(self.pane.tools.isVisible())
        self.assertFalse(self.canvas.image_rect().isEmpty())

    def test_crop_keyboard_after_reset(self):
        from PySide6.QtWidgets import QPushButton
        self.pane.crop_button.click()
        self.app.processEvents()
        reset = next(b for b in self.pane._crop_page.findChildren(QPushButton) if b.text() == "重置")
        reset.setFocus()
        reset.click()
        self.app.processEvents()
        self.assertTrue(self.pane.crop_canvas.hasFocus())
        QTest.keyClick(self.pane.crop_canvas, Qt.Key.Key_Escape)
        self.assertFalse(self.pane.cropping)
