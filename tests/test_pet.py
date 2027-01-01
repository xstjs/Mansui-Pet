import os
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from pathlib import Path

from PIL import ImageChops
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from atlas import STATES, TIMINGS, load
from pet import Pet, load_companion


class PetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        path = os.environ.get("MANSUI_TEST_SHEET")
        cls.sheet = load_companion(path)

    def test_bundled_sheet(self):
        bundled = Path(__file__).resolve().parents[1] / "mansui" / "spritesheet.png"
        diff = ImageChops.difference(load_companion(), load(bundled))
        self.assertIsNone(diff.getbbox(alpha_only=False))

    def setUp(self):
        self.pet = Pet(self.sheet, 1)
        self.pet.timer.stop()
        self.pet.show()
        self.pet.move(220, 220)
        self.app.processEvents()

    def tearDown(self):
        self.pet.close()
        self.pet.deleteLater()

    def test_render_and_scale(self):
        self.pet.set_scale(1.5)
        self.assertEqual(self.pet.width(), 288)
        self.assertEqual(self.pet.height(), 312)
        self.assertEqual(self.pet.y() + self.pet.height(), 428)
        self.assertFalse(self.pet.grab().isNull())
        self.pet.set_scale(5)
        self.assertEqual(self.pet.scale, 3)
        self.pet.set_scale(0)
        self.assertEqual(self.pet.scale, 0.5)

    def test_click_jump_and_drag(self):
        left = Qt.MouseButton.LeftButton
        QTest.mouseClick(self.pet, left)
        self.assertEqual(self.pet.state, "wave")
        QTest.mouseDClick(self.pet, left)
        self.assertEqual(self.pet.state, "jump")
        QTest.mousePress(self.pet, left, pos=QPoint(90, 90))
        QTest.mouseMove(self.pet, QPoint(140, 90))
        self.assertEqual(self.pet.state, "right")
        QTest.mouseRelease(self.pet, left, pos=QPoint(90, 90))
        self.assertEqual(self.pet.state, "idle")

    def test_cycle(self):
        self.pet.follow = False
        for row, state in enumerate(STATES):
            self.pet.play(state)
            for i in range(len(TIMINGS[state])):
                self.assertEqual(self.pet.frame, (row, i))
                self.pet.deadline = 0
                self.pet.tick()
            self.assertEqual(self.pet.frame, (0, 0))

    def test_look_then_idle(self):
        target = self.pet.mapToGlobal(QPoint(300, 69))
        with patch("pet.QCursor") as cursor:
            cursor.pos.return_value = target
            self.pet.tick()
            self.assertEqual(self.pet.frame, (9, 4))
            self.pet.last_motion -= 2
            self.pet.tick()
            self.assertEqual(self.pet.frame, (0, 0))
