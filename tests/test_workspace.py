import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from core.compositor import LayerTransform
from ui import theme
from ui.main_window import MainWindow


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(theme.build_global_stylesheet())

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.products = self.root / "資料 2026"
        self.products.mkdir()
        self.bg = self.root / "背景.png"
        Image.new("RGB", (80, 80), "#578747").save(self.bg)
        self.w = MainWindow()
        self.addCleanup(self.w.close)
        self.w._set_layer_selection("background", self.bg)
        self.w._output_row.set_text(str(self.root))
        self.w._input_row.set_text(str(self.products))
        self.w._reload_product_list()
        self.w._update_state()

    def test_empty_or_missing_source_cannot_export(self):
        self.assertFalse(self.w._action_btn.isEnabled())
        empty_message = self.w._preview._canvas._status
        self.products.rmdir()
        self.w._reload_product_list()
        self.w._update_state()
        self.assertFalse(self.w._action_btn.isEnabled())
        self.assertNotEqual(self.w._preview._canvas._status, empty_message)

    def test_selecting_current_ratio_keeps_adjustments(self):
        self.w._on_bg_transform_changed(LayerTransform(23, 12, 1.2))
        self.w._on_preset_selected("1:1")
        self.assertEqual(self.w._bg_transform, LayerTransform(23, 12, 1.2))
        self.w._on_preset_selected("16:9")
        self.assertTrue(self.w._bg_transform.is_identity)
        self.assertFalse(self.w._action_btn.isEnabled())

    def test_keyboard_preset_change_and_processing_lock(self):
        self.w.show()
        self.app.processEvents()
        btn = self.w._preset_button_refs["3:4"]
        QTest.keyClick(btn, Qt.Key.Key_Space)
        self.assertEqual(self.w._current_preset_id, "3:4")
        self.w._set_processing(True, 3)
        self.assertFalse(self.w._preview._thumbnails.isEnabled())
        self.assertFalse(self.w._add_btn.isEnabled())
        self.assertFalse(self.w._menu_btn.isEnabled())
        self.assertTrue(self.w._action_btn.isEnabled())
        self.w._set_processing(False)
        self.assertTrue(self.w._add_btn.isEnabled())

    def test_selecting_valid_file_then_removing_layer(self):
        p = self.products / ("春季商品" * 14 + ".png")
        Image.new("RGB", (60, 80), "red").save(p)
        self.w._input_row.set_text(str(p))
        self.w._reload_product_list()
        self.w._update_state()
        self.w.show()
        self.w.resize(980, 660)
        self.app.processEvents()
        self.assertLessEqual(self.w.width(), 980)
        self.assertTrue(self.w._action_btn.isEnabled())
        self.assertEqual(self.w._input_row.text(), str(p))
        self.assertEqual(self.w._preview._canvas._pixmap.width(), 1080)
        self.w._clear_background()
        self.assertTrue(self.w._action_btn.isEnabled())
        self.assertEqual(self.w._preview._canvas._pixmap.width(), 1080)

    def test_failed_preview_blocks_export_until_replaced(self):
        p = self.products / "無法開啟.png"
        p.write_bytes(b"not an image")
        self.w._reload_product_list()
        self.w._update_state()
        self.assertFalse(self.w._action_btn.isEnabled())
        Image.new("RGB", (60, 80), "blue").save(p)
        self.w._reload_product_list()
        self.w._update_state()
        self.assertTrue(self.w._action_btn.isEnabled())

    def test_plus_is_fully_visible_on_retina(self):
        from ui.icons import make_pixmap
        image = make_pixmap("plus", 22, "#28302B", 2).toImage()
        mid = image.width() // 2
        for x, y in ((mid, 10), (10, mid), (mid, mid), (mid, 34), (34, mid)):
            self.assertGreater(image.pixelColor(x, y).alpha(), 100)

    def test_controls_keep_accessible_sizes_after_qt_style(self):
        self.w.show()
        self.app.processEvents()
        self.assertGreaterEqual(self.w._action_btn.height(), 44)
        self.assertGreaterEqual(self.w._bg_row.height(), 56)

    def test_layer_sliders_update_preview_and_export_settings(self):
        self.w._set_layer_selection("foreground", self.bg)
        self.w.show()
        self.app.processEvents()
        for panel, name in ((self.w._fg_transform_panel, "_fg_transform"),
                            (self.w._bg_transform_panel, "_bg_transform")):
            panel.set_collapsed(False)
            self.app.processEvents()
            QTest.keyClick(panel._sliders[0], Qt.Key.Key_Right)
            QTest.keyClick(panel._sliders[1], Qt.Key.Key_Left)
            QTest.keyClick(panel._sliders[2], Qt.Key.Key_Right)
            self.assertEqual(getattr(self.w, name), LayerTransform(1, -1, 1.01))
            self.assertTrue(self.w._preview_timer.isActive())
            panel._reset.click()
            self.assertTrue(getattr(self.w, name).is_identity)

    def test_center_crop_does_not_lose_one_pixel_at_half_pixel_edges(self):
        from ui.crop_dialog import CropDialog
        dialog = CropDialog(self.bg, "後景底圖", "9:16", (1080, 1920))
        self.addCleanup(dialog.close)
        x0, y0, x1, y1 = dialog.crop_box()
        self.assertEqual((x1 - x0, y1 - y0), (45, 80))

    def test_collision_does_not_overwrite_prior_work_or_another_product(self):
        from core.compositor import batch_composite
        for ext, color in (("jpg", "red"), ("png", "blue")):
            Image.new("RGB", (40, 40), color).save(self.products / f"商品.{ext}")
        original = self.root / "商品_套框.png"
        original.write_bytes(b"existing result")
        results = list(batch_composite("1:1", self.products, self.root, background_path=self.bg))
        self.assertEqual(original.read_bytes(), b"existing result")
        self.assertEqual({p.name for _, _, p in results}, {"商品_套框_2.png", "商品_套框_3.png"})
        for _, _, path in results:
            with Image.open(path) as img:
                self.assertEqual(img.size, (1080, 1080))

    def test_start_button_writes_same_pixels_as_adjusted_preview(self):
        from PySide6.QtCore import QTimer, QEventLoop
        from PySide6.QtWidgets import QMessageBox
        from PIL.ImageQt import fromqimage

        source = self.products / "品項.png"
        Image.new("RGB", (100, 150), "red").save(source)
        self.w._reload_product_list()
        self.w._update_state()
        self.w.show()
        self.w._bg_transform_panel.set_collapsed(False)
        self.w._bg_transform_panel._sliders[2].setValue(70)
        panel = self.w._preview.product_panel()
        panel.set_collapsed(False)
        panel._sliders[0].setValue(97)
        self.w._update_preview()
        expected = fromqimage(self.w._preview._canvas._pixmap.toImage()).convert("RGB").tobytes()
        loop = QEventLoop()
        dialogs = []

        def respond():
            dialog = self.app.activeModalWidget()
            if isinstance(dialog, QMessageBox):
                dialogs.append(dialog.icon())
                dialog.accept()
                loop.quit()

        poll = QTimer()
        poll.timeout.connect(respond)
        poll.start(20)
        deadline = QTimer()
        deadline.setSingleShot(True)
        deadline.timeout.connect(loop.quit)
        deadline.start(7000)
        self.w._action_btn.click()
        loop.exec()
        poll.stop()
        self.assertEqual(dialogs, [QMessageBox.Icon.Information])
        self.assertTrue(self.w._worker.wait(1000))
        self.assertTrue(self.w._action_btn.isEnabled())
        with Image.open(self.root / "品項_套框.png") as result:
            self.assertEqual(result.convert("RGB").tobytes(), expected)
