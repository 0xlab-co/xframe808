"""Exercise SVG layer selection, non-destructive editing and threaded export."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PIL.ImageQt import fromqimage
from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow


class SvgWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.product = self.root / "商品.png"
        Image.new("RGB", (20, 40), "red").save(self.product)
        self.w = MainWindow()
        self.addCleanup(self.w.close)
        self.w._input_row.set_text(str(self.product))
        self.w._output_row.set_text(str(self.root))
        self.w._reload_product_list()
        self.w._update_state()
        self.pane = self.w._preview

    def choose(self, name, view_box, shapes, browse):
        path = self.root / name
        path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}">'
                        f'{shapes}</svg>', encoding="utf-8")
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")) as picker:
            browse()
        self.assertIn("*.svg", picker.call_args.args[3])

    def test_svg_layers_survive_crop_preset_switch_and_threaded_export(self):
        self.choose("底圖.svg", "0 0 100 100", '<rect width="100" height="100" fill="blue"/>',
                    self.w._browse_background)
        self.choose("白邊 外框.svg", "0 0 200 100", '<path d="M0 0H200V10H0Z" fill="white"/>',
                    self.w._browse_foreground)
        self.assertTrue(self.w._preview_valid, self.pane._canvas._status)
        self.pane.layer_buttons["foreground"].click()
        self.pane.crop_button.click()
        self.assertTrue(self.pane.cropping)
        self.pane.lock_button.click()
        self.pane.apply_button.click()
        crop = self.w._fg_transform.crop
        self.assertIsNotNone(crop)

        self.w._preset_button_refs["16:9"].click()
        self.assertIsNone(self.w._fg_transform.crop)
        self.assertEqual(self.pane._canvas._pixmap.size().toTuple(), (1920, 1080))
        self.w._preset_button_refs["1:1"].click()
        self.assertEqual(self.w._fg_transform.crop, crop)
        preview = fromqimage(self.pane._canvas._pixmap.toImage()).convert("RGB")
        self.assertEqual(preview.getpixel((540, 12)), (255, 255, 255))
        self.assertEqual(preview.getpixel((540, 540)), (255, 0, 0))
        self.assertEqual(preview.getpixel((20, 540)), (0, 0, 255))
        with patch("ui.main_window.QMessageBox.exec", return_value=0), \
                patch("ui.main_window.QMessageBox.critical") as error:
            self.w._action_btn.click()
            self.assertTrue(self.w._worker.wait(10000))
            self.app.processEvents()
            error.assert_not_called()
        with Image.open(self.root / "商品_套框.png") as saved:
            self.assertEqual(saved.convert("RGB").tobytes(), preview.tobytes())

    def test_unoutlined_text_disables_export_until_layer_is_removed(self):
        self.choose("文案.svg", "0 0 100 100", "<text>price</text>", self.w._browse_foreground)
        self.assertIn("SVG", self.pane._canvas._status)
        self.assertFalse(self.w._action_btn.isEnabled())
        self.w._clear_foreground()
        self.assertTrue(self.w._action_btn.isEnabled())
