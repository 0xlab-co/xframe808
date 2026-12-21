from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from core.compositor import IDENTITY_TRANSFORM, LayerTransform
from ui import theme
from ui.preview import PreviewPane


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(theme.build_global_stylesheet())

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.pane = PreviewPane()
        self.addCleanup(self.pane.close)
        self.pane.resize(500, 490)
        self.pane.set_preset("9:16", (1080, 1920))
        self.pane.show()
        self.app.processEvents()

    def products(self, count):
        paths = [self.directory / f"{'長檔名' * 10}-{i}.png" for i in range(count)]
        for path in paths:
            Image.new("RGB", (16, 24), "#345678").save(path)
        return paths

    def test_empty_and_cleared_sources_give_space_back_to_the_canvas(self):
        strip = self.pane._thumbnails
        panel = self.pane.product_panel()
        self.assertFalse(strip.isVisible())
        self.assertFalse(panel.isVisible())
        height = self.pane._canvas.height()
        paths = self.products(1)
        self.pane.set_products(paths)
        self.pane.set_current_product(paths[0], LayerTransform(5, 0, 0.9))
        self.app.processEvents()
        self.assertTrue(strip.isVisible())
        self.assertTrue(panel.isVisible())
        self.assertLess(self.pane._canvas.height(), height)
        self.assertLessEqual(self.pane.minimumSizeHint().height(), 490)
        self.assertLessEqual(self.pane.minimumSizeHint().width(), 500)
        self.pane.set_products([])
        self.app.processEvents()
        self.assertFalse(strip.isVisible())
        self.assertFalse(panel.isVisible())
        self.assertTrue(panel.is_collapsed())
        self.assertEqual(panel.transform(), IDENTITY_TRANSFORM)
        self.assertEqual(self.pane._canvas.height(), height)

    def test_keyboard_selects_and_reveals_offscreen_products(self):
        paths = self.products(14)
        strip = self.pane._thumbnails
        seen = []

        def select(path):
            seen.append(path)
            self.pane.set_current_product(Path(path), IDENTITY_TRANSFORM, expand=False)

        self.pane.thumbnail_clicked.connect(select)
        self.pane.set_products(paths)
        self.pane.set_current_product(paths[0], IDENTITY_TRANSFORM, expand=False)
        self.app.processEvents()
        first = strip._thumbs[str(paths[0])]
        first.setFocus()
        QTest.keyClick(first, Qt.Key.Key_Right)
        self.assertEqual(seen, [str(paths[1])])
        self.assertEqual(strip._selected_path, str(paths[1]))
        second = strip._thumbs[str(paths[1])]
        QTest.keyClick(second, Qt.Key.Key_End)
        self.app.processEvents()
        last = strip._thumbs[str(paths[-1])]
        self.assertEqual(strip._selected_path, str(paths[-1]))
        self.assertTrue(last.hasFocus())
        self.assertTrue(last.isChecked())
        self.assertFalse(first.isChecked())
        self.assertIn(paths[-1].name, last.accessibleName())
        viewport = strip._scroll.viewport()
        self.assertTrue(viewport.rect().contains(last.mapTo(viewport, last.rect().center())))
        QTest.keyClick(last, Qt.Key.Key_Return)
        self.assertEqual(seen, [str(paths[1]), str(paths[-1]), str(paths[-1])])
        self.assertTrue(last.isChecked())
        strip.setEnabled(False)
        QTest.keyClick(last, Qt.Key.Key_Left)
        self.assertEqual(len(seen), 3)

    def test_error_remains_accessible_at_narrow_ratios_until_pixmap_arrives(self):
        canvas = self.pane._canvas
        message = "預覽失敗\n" + "folder/" * 100 + "商品.png"
        self.pane.set_status(message, error=True)
        self.assertEqual(canvas.accessibleDescription(), message)
        self.assertEqual(canvas.toolTip(), message)
        self.assertIsNone(canvas._pixmap)
        pixmap = QPixmap(90, 160)
        pixmap.fill(QColor("#2487ce"))
        self.pane.set_pixmap(pixmap)
        self.assertNotIn(message, canvas.accessibleDescription())
        self.assertEqual(canvas.toolTip(), "")
        self.assertIsNone(canvas._status)
        image = canvas.grab().toImage()
        self.assertEqual(image.pixelColor(image.rect().center()), QColor("#2487ce"))
        fitted = canvas._fit_rect()
        self.assertAlmostEqual(fitted.width() / fitted.height(), 9 / 16, places=2)
        self.assertGreaterEqual(fitted.height(), canvas.height() - 8)
        self.pane.set_status("請選擇商品")
        self.assertIsNone(canvas._pixmap)
        self.assertNotEqual(canvas.grab().toImage().pixelColor(image.rect().center()), QColor("#2487ce"))
