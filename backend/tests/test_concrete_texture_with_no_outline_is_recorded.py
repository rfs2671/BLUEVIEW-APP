"""A column drawn as separate open strokes has no closed outline: it is caught from its concrete TEXTURE. Every cluster of
3 or more texture pieces in the drawing lies in a member, a recorded (skipped) shape or a region of concrete, else it is
recorded as `concrete texture with no closed outline` with box and size_in. All drawings are synthetic."""
from __future__ import annotations

import random
import unittest

from lib import plan_structural_concrete as SC
from tests.test_a_concrete_frame_is_read_from_its_own_geometry import PPI, FakePage, _d, rect_path, speckle

WHY = "concrete texture with no closed outline"


def strokes(pts_pairs, **kw):
    return [_d([("l", a, b)], **kw) for a, b in pts_pairs]


def square(x, y, w, gap=0.0):
    c = [(x, y), (x + w, y), (x + w, y + w), (x, y + w)]
    sides = [(c[i], c[(i + 1) % 4]) for i in range(4)]
    if gap:
        (a, b) = sides[0]
        sides[0] = ((a[0] + gap, a[1]), b)
    return sides


def read(d):
    return SC.read_concrete(FakePage(d))


def left(got):
    return [k for k in got["skipped"] if k["why"] == WHY]


class TextureWithNoOutline(unittest.TestCase):
    W = 24 * PPI

    def _one_leftover(self, d):
        got = read(d)
        self.assertEqual(got["elements"], [])
        k = left(got)
        self.assertEqual(len(k), 1, got["skipped"])
        self.assertEqual(len(k[0]["box"]), 4)
        self.assertEqual(len(k[0]["size_in"]), 2)
        self.assertTrue(400 - 1 <= k[0]["box"][0] <= 400 + self.W and 400 - 1 <= k[0]["box"][1] <= 400 + self.W)

    def test_a_square_column_drawn_as_four_open_strokes(self):
        self._one_leftover(strokes(square(400, 400, self.W)) + speckle(400, 400, 400 + self.W, 400 + self.W, 14))

    def test_one_with_a_gap_at_a_corner(self):
        self._one_leftover(strokes(square(400, 400, self.W, gap=4.0)) + speckle(400, 400, 400 + self.W, 400 + self.W, 14))

    def test_a_region_of_concrete_longer_than_60_in_does_not_account_for_what_is_inside(self):
        side = 200 * PPI
        region = [rect_path(400, 400, 400 + side, 400 + side)]
        tex = []
        for i in range(8):
            for j in range(8):
                x, y = 400 + side * i / 8, 400 + side * j / 8
                tex += speckle(x, y, x + side / 8, y + side / 8, 4)
        self.assertTrue(left(read(region + tex)))          # it would hide a column drawn inside it

    def test_texture_under_a_big_outline_that_is_mostly_empty_is_still_recorded(self):
        side = 600 * PPI
        frame = [rect_path(100, 100, 100 + side, 100 + side)]
        patch = speckle(400, 400, 400 + self.W, 400 + self.W, 14)
        self.assertEqual(len(left(read(frame + patch))), 1)

    def test_texture_of_a_read_column_is_not_recorded(self):
        col = [rect_path(400, 400, 400 + self.W / 2, 400 + self.W)] + speckle(400, 400, 400 + self.W / 2, 400 + self.W, 14)
        self.assertEqual(left(read(col)), [])

    def test_fewer_than_three_pieces_are_not_a_cluster(self):
        self.assertEqual(left(read(speckle(400, 400, 410, 410, 2))), [])

    def test_property_every_texture_cluster_has_an_outcome(self):
        rng = random.Random(11)
        for case in range(120):
            d, centres = [], []
            for _ in range(rng.randint(1, 5)):
                x, y = rng.uniform(100, 1800), rng.uniform(100, 1200)
                w = rng.choice([12, 24, 48]) * PPI
                shape = rng.choice(["closed", "open", "gap", "none"])
                if shape == "closed":
                    d.append(rect_path(x, y, x + w, y + w))
                elif shape in ("open", "gap"):
                    d += strokes(square(x, y, w, gap=3.0 if shape == "gap" else 0.0))
                d += speckle(x, y, x + w, y + w, rng.randint(8, 20))
                centres.append((x + w / 2, y + w / 2))
            got = read(d)
            boxes = [k["box"] for k in got["skipped"] if k["box"]] + [SC._bbox_of(e["polygon"]) for e in got["elements"]]
            ink = SC._ink(FakePage(d))
            for px, py in ink["speckle"]:
                if not any(b[0] - 3 <= px <= b[2] + 3 and b[1] - 3 <= py <= b[3] + 3 for b in boxes):
                    near = ((ink["speckle"][:, 0] - px) ** 2 + (ink["speckle"][:, 1] - py) ** 2 <= (8 * PPI) ** 2).sum()
                    self.assertLess(near, 3, f"case {case}: texture at {px:.0f},{py:.0f} has no outcome: {got['skipped']}")


class HatchNotOutlinedOnAllSides(unittest.TestCase):
    def test_it_is_recorded(self):
        from tests.test_a_concrete_frame_is_read_from_its_own_geometry import hatch
        W = 24 * PPI
        d = hatch(400, 400, W, W * 2) + strokes(square(400, 400, W)[:2])
        got = read(d)
        self.assertTrue(any("outline" in k["why"] and k["what"].startswith("hatched") for k in got["skipped"]), got["skipped"])


if __name__ == "__main__":
    unittest.main()
