import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PIL.ImageQt import fromqimage
from PySide6.QtCore import QEventLoop, QPoint, QTimer, Qt
from PySide6.QtGui import QFontDatabase, QRawFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from ui import theme
from ui.main_window import MainWindow


class TextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(theme.build_global_stylesheet())

    def setUp(self):
        self.w = MainWindow()
        self.addCleanup(self.w.close)
        self.w.show()
        self.app.processEvents()
        self.assertTrue(hasattr(self.w, "_text_tab"), "Missing text editing workspace")
        self.w._text_tab.click()
        self.panel = self.w._text
        self.canvas = self.w._preview._canvas

    def test_bundled_font_has_chinese_and_weight_control(self):
        from ui.text_render import TextLayer, render_text, noto_font
        layer = TextLayer(text="春日香氛祭 85 折", size=58, style="Bold")
        font = noto_font(layer.size, layer.style)
        raw = QRawFont(str(font.path), layer.size)
        self.assertEqual(raw.familyName(), "Noto Sans TC")
        self.assertTrue(all(raw.supportsCharacter(ord(c)) for c in "春日香氛祭折85"))
        bold = render_text([layer], (1080, 1080))[0]
        layer.style = "Regular"
        regular = render_text([layer], (1080, 1080))[0]
        self.assertNotEqual(regular.tobytes(), bold.tobytes())
        self.assertLess(regular.getchannel("A").histogram()[255], bold.getchannel("A").histogram()[255])

    def test_commercial_font_list_uses_installed_families_only(self):
        from ui.text_render import font_choices, TextLayer, make_font
        options = dict(font_choices(["jf-jinxuan-3.1", "jf-jinxuanlatte-2.1", "burnfont-1.3"]))
        self.assertEqual(options["jf 金萱"], "jf-jinxuan-3.1")
        self.assertEqual(options["jf 金萱那提"], "jf-jinxuanlatte-2.1")
        self.assertEqual(options["激燃體"], "burnfont-1.3")
        self.assertEqual(font_choices([]), [("Noto Sans TC", "Noto Sans TC")])
        for family in ("jf-jinxuanlatte-2.1", "burnfont-1.3"):
            if family in QFontDatabase.families():
                for style in QFontDatabase.styles(family):
                    f = make_font(TextLayer(family=family, style=style))
                    self.assertEqual(QRawFont.fromFont(f).familyName(), family)
                    self.assertEqual(f.italic(), "Italic" in style)

    def test_latte_only_does_not_offer_the_uninstalled_original(self):
        from ui.text_render import font_choices
        installed = ["jf-jinxuanlatte-2.1", "burnfont-1.3"]
        self.assertEqual(font_choices(installed), [
            ("Noto Sans TC", "Noto Sans TC"),
            ("jf 金萱那提", "jf-jinxuanlatte-2.1"),
            ("激燃體", "burnfont-1.3"),
        ])
        installed.append("jf-jinxuan-3.1")
        self.assertIn(("jf 金萱", "jf-jinxuan-3.1"), font_choices(installed))

    def test_windows_font_aliases_do_not_hide_real_styles(self):
        from ui.text_render import font_choices
        families = ["jf-jinxuanlatte-2.1", "jf-jinxuanlatte-2.1 Bold", "jf-jinxuanlatte-2.1 Book",
                    "jf-jinxuanlatte-2.1 Medium", "burnfont-1.3", "burnfont-1.3 Black"]
        choices = dict(font_choices(families))
        self.assertEqual(choices["jf 金萱那提"], "jf-jinxuanlatte-2.1")
        self.assertEqual(choices["激燃體"], "burnfont-1.3")
        self.assertNotIn("jf-jinxuanlatte-2.1 Medium", choices.values())
        self.assertEqual(dict(font_choices(["burnfont-1.3 Black"]))["激燃體"], "burnfont-1.3 Black")

    def test_multiline_alignment_color_and_canvas_clamping(self):
        from ui.text_render import TextLayer, render_text
        layer = TextLayer(text="春日香氛\n祭", size=64, x=0, y=0, color="#17483d")
        left, boxes = render_text([layer], (500, 300))
        self.assertGreater(boxes[0].height(), 120)
        self.assertIn((23, 72, 61, 255), [pixel for count, pixel in left.getcolors(4096)])
        layer.align = "right"
        right, _ = render_text([layer], (500, 300))
        self.assertGreater(right.crop((0, 80, 500, 300)).getbbox()[0],
                           left.crop((0, 80, 500, 300)).getbbox()[0] + 120)
        layer.x = layer.y = .99
        edge, bounds = render_text([layer], (500, 300))
        self.assertLessEqual(bounds[0].right(), 500)
        self.assertLessEqual(bounds[0].bottom(), 300)
        self.assertEqual(edge.crop(edge.getbbox()).size, right.crop(right.getbbox()).size)

    def test_numeric_fields_display_values_and_allow_precise_keyboard_input(self):
        p = self.panel
        self.app.processEvents()
        for field in (p.size_input, p.x_input, p.y_input):
            edit = field.lineEdit()
            self.assertGreaterEqual(edit.width(), edit.fontMetrics().horizontalAdvance(edit.text()))
        p.editor.setPlainText("85")
        for field, value in ((p.size_input, 110), (p.x_input, 125), (p.y_input, 292)):
            field.setFocus()
            field.selectAll()
            QTest.keyClicks(field, str(value))
            QTest.keyClick(field, Qt.Key.Key_Return)
        self.w._update_preview()
        self.assertEqual(self.canvas.text_boxes[0].topLeft().toTuple(), (125, 292))
        self.assertEqual(p.current.size, 110)

    def test_local_typeface_and_style_change_the_preview(self):
        p = self.panel
        p.editor.setPlainText("春日香氛祭")
        self.w._update_preview()
        previous = self.canvas._pixmap.toImage()
        for face in ("jf-jinxuanlatte-2.1", "burnfont-1.3"):
            if face in QFontDatabase.families():
                index = p.family.findData(face)
                self.assertGreaterEqual(index, 0)
                p.family.activated.emit(index)
                self.w._update_preview()
                self.assertNotEqual(self.canvas._pixmap.toImage(), previous)
                self.assertEqual(p.current.family, face)
                previous = self.canvas._pixmap.toImage()
        p.family.activated.emit(p.family.findData("Noto Sans TC"))
        p.style.setCurrentIndex(p.style.findData("Thin"))
        self.w._update_preview()
        self.assertNotEqual(self.canvas._pixmap.toImage(), previous)

    def test_all_noto_weights_advance_ink_coverage(self):
        from ui.text_render import TextLayer, render_text, WEIGHTS
        ink = []
        for style in WEIGHTS:
            layer = TextLayer(text="春日香氛祭 85 折", size=60, style=style, x=.02, y=.02)
            image, _ = render_text([layer], (720, 100))
            ink.append(sum(n * v for n, v in enumerate(image.getchannel("A").histogram())))
        self.assertEqual(len(set(ink)), 9)
        self.assertEqual(ink, sorted(ink))

    def test_deleted_text_cannot_still_be_dragged_before_next_paint(self):
        p = self.panel
        p.editor.setPlainText("第一段")
        p.add()
        p.editor.setPlainText("第二段")
        self.w._update_preview()
        self.assertEqual(len(self.canvas.text_boxes), 2)
        p.remove()
        self.assertEqual(len(self.canvas.text_boxes), 1)
        self.assertEqual(p.current.text, "第一段")

    def test_style_fallback_keeps_weight_when_switching_to_noto(self):
        p = self.panel
        for old, new in (("Book", "Regular"), ("Black Italic", "Black")):
            p.current.style = old
            p._choose_family(p.family.findData("Noto Sans TC"))
            self.assertEqual(p.current.style, new)

    def test_oversized_paste_has_readable_error_and_recovers(self):
        from ui.text_render import TextLayer, render_text
        with self.assertRaisesRegex(ValueError, "過長"):
            render_text([TextLayer(text="字"*10000, size=8)], (1080, 1080))
        self.panel.editor.setPlainText("商品")
        self.w._update_preview()
        self.assertIsNotNone(self.canvas._pixmap)

    def test_input_drag_select_remove_and_ratio_change(self):
        p = self.panel
        p.editor.setPlainText("春日\n香氛祭")
        p.size_input.setValue(76)
        p.new_button.click()
        p.editor.setPlainText("85 折")
        self.w._update_preview()
        self.app.processEvents()
        self.assertEqual(len(self.canvas.text_boxes), 2)
        def cursor(i):
            box = self.canvas.text_boxes[i]
            fit = self.canvas._fit_rect()
            return QPoint(round(fit.x()+box.center().x()*fit.width()/1080),
                          round(fit.y()+box.center().y()*fit.height()/1080))
        start = cursor(1)
        old = self.canvas.text_boxes[1].topLeft()
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(self.canvas, start + QPoint(-60, 14))
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=start + QPoint(-60, 14))
        self.w._update_preview()
        self.assertLess(self.canvas.text_boxes[1].left(), old.x() - 65)
        self.w._media_tab.click()
        QTest.mouseClick(self.canvas, Qt.MouseButton.LeftButton, pos=cursor(0))
        self.assertTrue(self.w._text_tab.isChecked())
        self.assertEqual(p.editor.toPlainText(), "春日\n香氛祭")
        self.assertEqual(p.size_input.value(), 76)
        self.w._on_preset_selected("9:16")
        self.assertEqual(self.canvas._pixmap.height(), 1920)
        self.assertEqual(p.editor.toPlainText(), "春日\n香氛祭")
        p.delete_button.click()
        self.assertEqual(p.editor.toPlainText(), "85 折")
        p.delete_button.click()
        self.w._update_preview()
        self.assertIsNone(self.canvas._pixmap)
        self.assertEqual(self.canvas.text_boxes, [])

    def test_text_without_frame_is_in_every_export_and_selection_is_not(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        folder = root / "商品"
        folder.mkdir()
        for name in ("A", "B"):
            Image.new("RGB", (80, 60), "white").save(folder / f"{name}.png")
        self.w._input_row.set_text(str(folder))
        self.w._output_row.set_text(str(root))
        self.w._reload_product_list()
        self.panel.editor.setPlainText("   \n")
        self.w._update_state()
        self.assertFalse(self.w._action_btn.isEnabled())
        self.panel.editor.setPlainText("全系列任選 85 折")
        self.w._update_preview()
        self.assertTrue(self.w._action_btn.isEnabled())
        expected = fromqimage(self.canvas._pixmap.toImage()).convert("RGB")
        self.assertLess(expected.getextrema()[0][0], 100)
        loop = QEventLoop()
        def close_message():
            dialog = self.app.activeModalWidget()
            if isinstance(dialog, QMessageBox):
                dialog.accept()
                loop.quit()
        poll = QTimer()
        poll.timeout.connect(close_message)
        poll.start(20)
        QTimer.singleShot(8000, loop.quit)
        self.w._action_btn.click()
        self.assertFalse(self.panel.isEnabled())
        loop.exec()
        poll.stop()
        self.assertTrue(self.w._worker.wait(1000))
        for name in ("A", "B"):
            with Image.open(root / f"{name}_套框.png") as out:
                self.assertEqual(out.convert("RGB").tobytes(), expected.tobytes())
