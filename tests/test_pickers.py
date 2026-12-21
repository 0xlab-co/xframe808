import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from ui import theme
from ui.main_window import MainWindow


class PickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(theme.build_global_stylesheet())

    def setUp(self):
        self.w = MainWindow()
        self.addCleanup(self.w.close)
        self.w.show()
        self.w._text_tab.click()
        self.panel = self.w._text
        self.panel.editor.setPlainText("春日\n香氛祭")
        self.w._update_preview()
        self.app.processEvents()
        self.assertTrue(hasattr(self.panel, "page"), "Missing in-panel controls")

    def open(self, widget):
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertIsNone(self.app.activePopupWidget())
        self.assertIsNone(self.app.activeModalWidget())
        self.assertIsNotNone(self.panel.page)
        self.assertTrue(self.panel.isAncestorOf(self.panel.page))
        self.assertTrue(self.w._preview.isVisible())
        return self.panel.page

    def test_samples_and_action_buttons_have_enough_vertical_space(self):
        p = self.panel
        page = self.open(p.family)
        row = page.rows[p.family.currentIndex()]
        self.assertGreaterEqual(row.height(), row.layout().minimumSize().height())
        page.cancelled.emit()
        page = self.open(p.color_button)
        self.assertGreaterEqual(page.apply_button.height(), 44)
        self.assertGreaterEqual(page.cancel_button.height(), 44)

    def test_custom_rgb_hsv_and_restore(self):
        p = self.panel
        initial = p.current.color
        page = self.open(p.color_button)
        page.custom_tab.click()
        self.assertTrue(page.field.isVisible())
        for spin, value in zip(page.channels, (171, 34, 117)):
            spin.setValue(value)
        self.assertEqual(p.current.color, "#ab2275")
        page.channel_mode.click()
        for spin, value in zip(page.channels, (120, 255, 255)):
            spin.setValue(value)
        self.assertEqual(p.current.color, "#00ff00")
        page.restore.click()
        self.assertEqual(p.current.color, initial)
        self.assertEqual(page.hex_input.text(), initial.upper())

    def test_font_list_only_has_usable_entries_and_escape_restores_selection(self):
        p = self.panel
        original = p.current.family
        page = self.open(p.family)
        for i, row in page.rows.items():
            self.assertTrue(row.isEnabled())
            self.assertIsNotNone(p.family.itemData(i))
        QTest.keyClick(page.rows[p.family.currentIndex()], Qt.Key.Key_Escape)
        self.app.processEvents()
        self.assertIsNone(p.page)
        self.assertEqual(p.current.family, original)
        self.assertTrue(p.editor.isVisible())

    def test_all_choices_work_by_keyboard_or_mouse(self):
        p = self.panel
        page = self.open(p.style)
        QTest.keyClick(page.rows[p.style.currentIndex()], Qt.Key.Key_Home)
        QTest.keyClick(self.app.focusWidget(), Qt.Key.Key_Return)
        self.assertEqual(p.current.style, "Thin")
        p.new_button.click()
        p.editor.setPlainText("85 折")
        page = self.open(p.switcher)
        page.rows[0].click()
        self.assertEqual(p.editor.toPlainText(), "春日\n香氛祭")
        self.assertIsNone(p.page)

    def test_palette_is_live_and_cancel_restores_initial_color(self):
        p = self.panel
        initial = p.current.color
        image = self.w._preview._canvas._pixmap.toImage()
        page = self.open(p.color_button)
        page.swatches[0].click()
        QTest.qWait(75)
        self.assertNotEqual(p.current.color, initial)
        self.assertNotEqual(self.w._preview._canvas._pixmap.toImage(), image)
        page.cancel_button.click()
        self.w._update_preview()
        self.assertEqual(p.current.color, initial)
        self.assertEqual(self.w._preview._canvas._pixmap.toImage(), image)
        self.assertIsNone(p.page)

    def test_recent_color_can_be_reused_without_pushing_apply_out_of_view(self):
        p = self.panel
        self.w.resize(1192, 794)
        page = self.open(p.color_button)
        page.choose(QColor("#aa5566"))
        page.apply_button.click()
        page = self.open(p.color_button)
        self.assertEqual(self.w._settings_scroll.verticalScrollBar().maximum(), 0)
        page.choose(QColor("#987321"))
        page.recent_tab.click()
        self.app.processEvents()
        recent = next(s for s in page.swatches if s.code == "#aa5566")
        self.assertTrue(recent.isVisible())
        recent.click()
        self.assertEqual(p.current.color, "#aa5566")

    def test_invalid_hex_cannot_apply_or_corrupt_a_color(self):
        p = self.panel
        page = self.open(p.color_button)
        page.hex_input.selectAll()
        QTest.keyClicks(page.hex_input, "BE")
        self.assertFalse(page.apply_button.isEnabled())
        page.hex_input.selectAll()
        QTest.keyClicks(page.hex_input, "#be4567")
        self.assertTrue(page.apply_button.isEnabled())
        page.apply_button.click()
        self.assertEqual(p.current.color, "#be4567")
        self.assertIn("#BE4567", p.color_button.text())
        page = self.open(p.color_button)
        self.assertIn("#be4567", p.recent_colors)
        page.field.colorEdited.emit(QColor("#551177"))
        self.assertEqual(p.current.color, "#551177")
        self.w._media_tab.click()
        self.assertEqual(p.current.color, "#be4567")
        self.assertIsNone(p.page)

    def test_sample_from_canvas_uses_pixels_and_excludes_letterboxing(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)/"bg.png"
        Image.new("RGB", (100, 100), "#ab5787").save(path)
        self.w._set_layer_selection("background", path)
        self.w._update_state()
        p = self.panel
        page = self.open(p.color_button)
        page.dropper.click()
        canvas = self.w._preview._canvas
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=QPoint(2, 6))
        self.assertNotEqual(p.current.color, "#ab5787")
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=canvas._fit_rect().center().toPoint())
        self.assertEqual(p.current.color, "#ab5787")
        self.assertFalse(page.dropper.isChecked())
        page.apply_button.click()
        self.assertEqual(p.current.color, "#ab5787")
        self.assertEqual(canvas.cursor().shape(), Qt.CursorShape.ArrowCursor)

    def test_both_panels_fit_the_narrow_sidebar_and_do_not_lose_the_layer(self):
        p = self.panel
        self.w.resize(960, 640)
        for button in (p.color_button, p.family, p.style):
            page = self.open(button)
            self.assertLessEqual(page.minimumSizeHint().width(), p.width())
            self.assertEqual(self.w._settings_scroll.horizontalScrollBar().maximum(), 0)
            QTest.keyClick(page, Qt.Key.Key_Escape)
            self.app.processEvents()
            self.assertIsNone(p.page)
            self.assertEqual(p.current.text, "春日\n香氛祭")
