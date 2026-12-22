"""Pointer and keyboard behavior of the crop tool inside the preview."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ui.inline_crop import InlineCropCanvas


class InlineCropTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.canvas = InlineCropCanvas()
        self.addCleanup(self.canvas.close)
        self.source = QPixmap(800, 400)
        self.source.fill(QColor("#f4b894"))
        self.canvas.resize(620, 380)
        self.canvas.set_source(self.source, None, (1080, 1080))
        self.canvas.show()
        self.app.processEvents()

    def point(self, x, y):
        display = self.canvas._display_rect()
        return QPoint(round(display.x() + display.width() * x),
                      round(display.y() + display.height() * y))

    def drag(self, start, end):
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=self.point(*start))
        QTest.mouseMove(self.canvas, self.point(*end))
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=self.point(*end))

    def assert_crop(self, expected):
        self.assertIsNotNone(self.canvas.crop())
        for value, target in zip(self.canvas.crop(), expected):
            self.assertAlmostEqual(value, target, delta=0.005)

    def test_all_edges_and_corners_resize_from_full_image(self):
        self.assertIsNone(self.canvas.crop())
        for x, y in ((0, 0), (0.5, 0), (1, 0), (1, 0.5),
                     (1, 1), (0.5, 1), (0, 1), (0, 0.5)):
            with self.subTest(handle=(x, y)):
                self.canvas.reset_crop()
                self.drag((x, y), (0.2 + x * 0.6, 0.1 + y * 0.8))
                self.assert_crop((0.2 if x == 0 else 0, 0.1 if y == 0 else 0,
                                  0.8 if x == 1 else 1, 0.9 if y == 1 else 1))

    def test_move_clamps_preserves_size_and_small_view_keeps_crop(self):
        crop = (0.2, 0.2, 0.7, 0.6)
        self.canvas.set_source(self.source, crop, (1080, 1920))
        self.assert_crop(crop)
        self.drag((0.4, 0.4), (1, 1))
        self.assert_crop((0.5, 0.6, 1, 1))
        self.canvas.resize(196, 118)
        self.assert_crop((0.5, 0.6, 1, 1))
        self.drag((0.75, 0.8), (0.1, 0.1))
        self.assert_crop((0, 0, 0.5, 0.4))
        self.canvas.reset_crop()
        self.assertIsNone(self.canvas.crop())

    def test_lock_uses_source_pixels_not_widget_or_normalized_ratio(self):
        self.canvas.set_locked(True)
        self.assert_crop((0.25, 0, 0.75, 1))
        self.drag((0.75, 0.5), (0.5, 0.5))
        self.assert_crop((0.25, 0.25, 0.5, 0.75))
        self.drag((0.25, 0.25), (0, 0))
        left, top, right, bottom = self.canvas.crop()
        self.assertAlmostEqual((right - left) * 800, (bottom - top) * 400)
        self.assertGreaterEqual(left, 0)
        self.assertGreaterEqual(top, 0)
        self.canvas.reset_crop()
        self.assert_crop((0.25, 0, 0.75, 1))
        self.canvas.set_locked(False)
        self.canvas.reset_crop()
        self.assertIsNone(self.canvas.crop())

    def test_reduced_preview_locks_to_the_full_source_dimensions(self):
        self.canvas.set_source(self.source, None, (1080, 1440), source_size=(8001, 4000))
        self.canvas.set_locked(True)
        left, top, right, bottom = self.canvas.crop()
        self.assertAlmostEqual((right - left) * 8001, 3000)
        self.assertEqual((top, bottom), (0, 1))
        self.canvas.set_source(self.source, None, (1080, 1080))
        self.canvas.reset_crop()
        self.assertIsNone(self.canvas.crop())

    def test_handles_cannot_invert_crop_or_extend_beyond_photo(self):
        self.drag((0, 0), (1, 1))
        left, top, right, bottom = self.canvas.crop()
        self.assertTrue(0 < left < right <= 1 and 0 < top < bottom <= 1)
        self.canvas.reset_crop()
        self.drag((1, 1), (1.1, 1.1))
        self.assertIsNone(self.canvas.crop())

    def test_canvas_shades_only_excluded_area_and_clears_source(self):
        self.canvas.set_locked(True)
        grab = self.canvas.grab().toImage()
        scale = grab.devicePixelRatio()
        self.assertEqual(grab.pixelColor(self.point(0.5, 0.5) * scale), QColor("#f4b894"))
        self.assertLess(grab.pixelColor(self.point(0.1, 0.5) * scale).red(), 200)
        self.canvas.clear()
        self.assertIsNone(self.canvas.crop())
        self.assertNotEqual(self.canvas.grab().toImage().pixelColor(grab.rect().center()),
                            QColor("#f4b894"))

    def test_shortcuts_and_double_click(self):
        calls = []
        self.canvas.accepted.connect(lambda: calls.append("apply"))
        self.canvas.cancelled.connect(lambda: calls.append("cancel"))
        QTest.keyClick(self.canvas, Qt.Key.Key_Escape)
        QTest.keyClick(self.canvas, Qt.Key.Key_Return)
        QTest.mouseDClick(self.canvas, Qt.MouseButton.LeftButton, pos=self.point(0.5, 0.5))
        self.assertEqual(calls, ["cancel", "apply", "apply"])
