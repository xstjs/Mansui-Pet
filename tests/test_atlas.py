import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageChops
from atlas import (
    SIZE,
    STATES,
    TIMINGS,
    cell,
    direction,
    load,
    make_preview,
    pack,
    validate,
)
from demo import make_demo


class AtlasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sheet = make_demo()

    def test_clockwise(self):
        points = [
            (0, -10),
            (4, -10),
            (8, -8),
            (10, -4),
            (10, 0),
            (10, 4),
            (8, 8),
            (4, 10),
            (0, 10),
            (-4, 10),
            (-8, 8),
            (-10, 4),
            (-10, 0),
            (-10, -4),
            (-8, -8),
            (-4, -10),
        ]
        self.assertEqual([direction(x, y) for x, y in points], list(range(16)))
        self.assertIsNone(direction(0, 0))
        self.assertEqual(direction(-1, -100), 0)

    def test_reject_invalid(self):
        for im in [
            Image.new("RGBA", (16, 16)),
            Image.new("RGB", SIZE),
            Image.new("RGBA", SIZE),
            Image.new("RGBA", SIZE, "white"),
        ]:
            with self.assertRaises(ValueError):
                validate(im)
        for xy in [(7 * 192 + 2, 3), (0, 100)]:
            im = self.sheet.copy()
            im.putpixel(xy, (30, 40, 50, 255))
            with self.assertRaises(ValueError):
                validate(im)

    def test_optional_neutral(self):
        im = self.sheet.copy()
        im.paste((0, 0, 0, 0), (6 * 192, 0, 7 * 192, 208))
        validate(im)

    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            for r, action in enumerate((*STATES, "gaze")):
                (root / action).mkdir()
                for i in range(16 if action == "gaze" else len(TIMINGS[action])):
                    cell(self.sheet, r + i // 8, i % 8).save(
                        root / action / f"{i:02d}.png"
                    )
            result = pack(root)
            result.save(root / "test.png")
            diff = ImageChops.difference(load(root / "test.png"), self.sheet)
            self.assertIsNone(diff.getbbox(alpha_only=False))

    def test_preview(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "preview.gif"
            make_preview(self.sheet, path)
            with Image.open(path) as gif:
                self.assertEqual(gif.size, (192, 208))
                self.assertGreater(gif.n_frames, 40)
                self.assertEqual(gif.info["loop"], 0)
