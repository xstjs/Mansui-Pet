import os
import unittest
import tempfile
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from pathlib import Path

from PIL import ImageChops
from PySide6.QtCore import QPoint, QSettings, Qt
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

    def test_left_drag_keeps_stride_until_a_real_reversal(self):
        p = self.pet
        p.set_sheet(load_companion())
        p.set_scale(1.25)
        button = Qt.MouseButton.LeftButton
        QTest.mousePress(p, button, pos=QPoint(90, 90))
        # Positions are relative to the moving window. 90 means no change in x.
        for i, x in enumerate((66, 90, 88, 91, 87, 89, 90, 89)):
            QTest.mouseMove(p, QPoint(x, 94))
            self.assertEqual(p.frame, (2, i))
            p.deadline = 0
            p.tick()
        self.assertEqual(p.frame, (2, 2))  # resume the built-in three-pose gait
        for x in (91, 91, 91):
            QTest.mouseMove(p, QPoint(x, 90))
        self.assertEqual(p.state, "right")
        QTest.mouseMove(p, QPoint(89, 90))
        self.assertEqual(p.state, "right")
        QTest.mouseMove(p, QPoint(80, 90))
        self.assertEqual(p.state, "left")
        QTest.mouseRelease(p, button, pos=QPoint(90, 90))
        self.assertEqual(p.state, "idle")

    def test_ink_mode_is_reversible_and_bundled_only(self):
        p = self.pet
        folder = self.enterContext(tempfile.TemporaryDirectory())
        p.settings = QSettings(folder + "/settings.ini", QSettings.Format.IniFormat)
        sheet = load_companion()
        p.set_sheet(sheet)
        p.set_ink_hair(False)
        original = p.grab().toImage()
        p.set_ink_hair(True)
        styled = p.grab().toImage()
        self.assertTrue(p.settings.value("inkHair", type=bool))
        self.assertLess(styled.pixelColor(90, 40).red(), 24)
        self.assertGreater(styled.pixelColor(107, 39).red(), 40)
        for point in ((85, 72), (60, 50), (105, 79), (96, 158), (100, 179)):
            self.assertEqual(styled.pixel(*point), original.pixel(*point))
        p.set_ink_hair(False)
        self.assertEqual(p.grab().toImage(), original)
        p.set_ink_hair(True)
        sheet.info.clear()
        p.set_sheet(sheet)
        self.assertEqual(p.grab().toImage(), original)
        self.assertFalse(p.ink_frames)

    def test_ink_mode_works_for_all_actions_and_looks(self):
        p = self.pet
        p.set_sheet(load_companion())
        p.ink_hair = True
        counts = [len(v) for v in TIMINGS.values()] + [8, 8]
        for row, count in enumerate(counts):
            for col in range(count):
                p.display(row, col)
                p.grab()
                frame = p.ink_frames[row, col].toImage()
                original = p.pixmap.copy(col * 192, row * 208, 192, 208).toImage()
                self.assertEqual(frame.createAlphaMask(), original.createAlphaMask())
                self.assertNotEqual(frame, original)
                self.assertEqual(
                    frame.copy(0, 165, 192, 43), original.copy(0, 165, 192, 43)
                )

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
