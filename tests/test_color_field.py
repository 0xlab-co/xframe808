import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


class ColorFieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from ui.color_field import ColorField
        self.field = ColorField()
        self.addCleanup(self.field.close)
        self.edits = []
        self.field.colorEdited.connect(self.edits.append)
        self.field.resize(320, 146)
        self.field.show()
        self.app.processEvents()
        self.plane = self.field.childAt(150, 50)
        self.hue = self.field.childAt(150, 132)

    @property
    def color(self):
        self.assertTrue(self.edits, "An edit must notify the color panel")
        return self.edits[-1]

    def test_external_update_is_silent_and_both_axes_support_keys(self):
        self.field.set_color(QColor("#00ff00"))
        self.assertEqual(self.edits, [])
        QTest.keyClick(self.plane, Qt.Key.Key_Left)
        self.assertGreater(self.color.red(), 0)
        self.assertEqual(self.color.green(), 255)
        QTest.keyClick(self.plane, Qt.Key.Key_Down)
        self.assertLess(self.color.green(), 255)
        QTest.keyClick(self.hue, Qt.Key.Key_Right)
        self.assertGreater(self.color.hsvHue(), 120)
        QTest.keyClick(self.hue, Qt.Key.Key_Left)
        self.assertEqual(self.color.hsvHue(), 120)

    def test_drag_reaches_endpoints_at_different_widths(self):
        for width in (310, 332):
            self.field.resize(width, 400)
            self.assertEqual(self.field.height(), 146)
            self.field.set_color(QColor("#ff0000"))
            QTest.mousePress(self.plane, Qt.MouseButton.LeftButton, pos=QPoint(3, 2))
            self.assertEqual(self.color.name(), "#ffffff")
            QTest.mouseMove(self.plane, QPoint(width - 2, 2))
            self.assertEqual(self.color.name(), "#ff0000")
            QTest.mouseRelease(self.plane, Qt.MouseButton.LeftButton, pos=QPoint(width - 2, 2))
            QTest.mousePress(self.hue, Qt.MouseButton.LeftButton, pos=QPoint(20, 10))
            QTest.mouseMove(self.hue, QPoint(width // 2, 10))
            QTest.mouseRelease(self.hue, Qt.MouseButton.LeftButton, pos=QPoint(width // 2, 10))
            self.assertAlmostEqual(self.color.hsvHue(), 180, delta=1)

    def test_neutral_round_trip_keeps_chosen_hue(self):
        for gray in ("#808080", "#000000"):
            self.field.set_color(QColor(gray))
            QTest.mouseClick(self.hue, Qt.MouseButton.LeftButton, pos=QPoint(160, 10))
            self.assertEqual(self.color.name(), gray)
            self.field.set_color(QColor(gray))
            QTest.mouseClick(self.plane, Qt.MouseButton.LeftButton, pos=QPoint(315, 4))
            self.assertAlmostEqual(self.color.hsvHue(), 180, delta=1)
            self.assertEqual(self.color.saturation(), 255)

    def test_black_preserves_saturation_when_raising_brightness(self):
        self.field.set_color(QColor("#0000ff"))
        self.field.set_color(QColor("black"))
        QTest.keyClick(self.plane, Qt.Key.Key_Up)
        self.assertGreater(self.color.blue(), 0)
        self.assertEqual(self.color.red(), 0)
