"""A rotated page whose drawing carries no words of its own (outlined text) is
checked against its title block's words (lib.plan_takeoff.sweep). The page here
is generated; the engine is replaced by what it would read on each tile."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from PIL import Image  # noqa: E402

from lib import plan_takeoff as T  # noqa: E402
from lib.plan_sheet_edge import Area  # noqa: E402

W, H, EDGE = 1000.0, 600.0, 800.0
WORDS = [("SIGNATURE", 900.0, 100.0), ("PROJECT", 900.0, 200.0), ("DRAWING", 900.0, 300.0)]


class Page:
    width, height = W, H
    directed_words = [(w, x, y, "ltr") for w, x, y in WORDS]

    def __init__(self, rotation):
        self.rotation = rotation

    def render(self, box, dpi):
        img = Image.new("RGB", (int(box[2] - box[0]), int(box[3] - box[1])), "black")
        img.info["box"] = box
        self.last = box
        return img


def reader(page, shift=0.0):
    """One read per word whose centre lies in the tile just rendered."""
    class Now:
        def __init__(self, fn, png):
            x0, y0, x1, y1 = page.last
            self.got = [(x - x0 + shift, y - y0, w, (x - x0 - 20 + shift, y - y0 - 5, x - x0 + 20 + shift, y - y0 + 5))
                        for w, x, y in WORDS if x0 <= x < x1 and y0 <= y < y1]

        def result(self):
            return self.got

    class Pool:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def submit(self, fn, png):
            return Now(fn, png)
    return Pool


class ARotatedOutlinedSheet(unittest.TestCase):

    def run_sweep(self, page, shift=0.0):
        with patch("lib.plan_sheet_edge.of_page", lambda page, segs=None: Area((0.0, 0.0, EDGE, page.height), "right", True, "test")), \
                patch.object(T, "ThreadPoolExecutor", reader(page, shift)):
            return T.sweep(page, [])

    def test_the_title_block_words_hold_the_frame_and_are_not_counted(self):
        for rotation in (90, 180, 270):
            self.assertEqual(self.run_sweep(Page(rotation)), [], rotation)

    def test_reads_that_land_elsewhere_still_refuse_the_sheet(self):
        with self.assertRaises(ValueError):
            self.run_sweep(Page(270), shift=150.0)


if __name__ == "__main__":
    unittest.main()
