"""No closed, concrete-textured outline is dropped without a record (walls review): a round column drawn with curves or
as a many-sided polygon is a round member (true circle outline, diameter, box); any other closed textured outline that is
not read is in `skipped` with what / why / at / box / size_in. All drawings are synthetic (the repo is public)."""
from __future__ import annotations

import math
import random
import unittest

from lib import plan_structural_concrete as SC
from lib import plan_structure_vs_arch as VA
from tests.test_a_concrete_frame_is_read_from_its_own_geometry import PPI, FakePage, _d, rect_path, speckle

C = (500.0, 500.0)


def ngon(d_in, n, c=C, rx=1.0):
    r = d_in * PPI / 2
    return [(c[0] + rx * r * math.cos(2 * math.pi * k / n), c[1] + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def path(pts, **kw):
    return _d([("l", pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))], **kw)


def circle_path(d_in, c=C, arcs=4, **kw):
    """A true circle as cubic Beziers, the way a CAD export draws it."""
    r = d_in * PPI / 2
    k = 4.0 / 3.0 * math.tan(math.pi / (2 * arcs))
    items = []
    for i in range(arcs):
        a0, a1 = 2 * math.pi * i / arcs, 2 * math.pi * (i + 1) / arcs
        p0 = (c[0] + r * math.cos(a0), c[1] + r * math.sin(a0))
        p3 = (c[0] + r * math.cos(a1), c[1] + r * math.sin(a1))
        p1 = (p0[0] - k * r * math.sin(a0), p0[1] + k * r * math.cos(a0))
        p2 = (p3[0] + k * r * math.sin(a1), p3[1] - k * r * math.cos(a1))
        items.append(("c", p0, p1, p2, p3))
    return _d(items, **kw)


def tex(w_in, h_in, c=C, n=24):
    w, h = w_in * PPI, h_in * PPI
    return speckle(c[0] - w / 2, c[1] - h / 2, c[0] + w / 2, c[1] + h / 2, n)


def cham(w_in, h_in, cut_in, c=C):
    w, h, k = w_in * PPI / 2, h_in * PPI / 2, cut_in * PPI
    x, y = c
    return [(x - w + k, y - h), (x + w - k, y - h), (x + w, y - h + k), (x + w, y + h - k), (x + w - k, y + h),
            (x - w + k, y + h), (x - w, y + h - k), (x - w, y - h + k)]


def read(drawings):
    return SC.read_concrete(FakePage(drawings))


class RoundColumns(unittest.TestCase):
    def _is_round_column(self, got):
        cols = [e for e in got["elements"] if e["element"] == "column"]
        self.assertEqual(len(cols), 1, got)
        a = cols[0]["attrs"]
        self.assertEqual((a["shape"], a["diameter_in"]), ("round", 24.0))
        self.assertEqual((a["length_in"], a["thickness_in"]), (24.0, 24.0))
        self.assertGreaterEqual(len(cols[0]["polygon"]), 24)
        for x, y in cols[0]["polygon"]:
            self.assertAlmostEqual(math.hypot(x - C[0], y - C[1]), 12 * PPI, delta=0.3)

    def test_a_circle_drawn_with_curves_is_a_round_column(self):
        self._is_round_column(read([circle_path(24)] + tex(14, 14)))

    def test_a_circle_drawn_with_two_curves_is_a_round_column(self):
        self._is_round_column(read([circle_path(24, arcs=2)] + tex(14, 14)))

    def test_a_36_sided_polygon_is_a_round_column(self):
        self._is_round_column(read([path(ngon(24, 36))] + tex(14, 14)))

    def test_a_16_sided_polygon_is_a_round_column(self):
        self._is_round_column(read([path(ngon(24, 16))] + tex(14, 14)))

    def test_a_circle_bigger_than_a_column_is_skipped_with_its_size(self):
        got = read([circle_path(96)] + tex(60, 60, n=60))
        self.assertEqual(got["elements"], [])
        self.assertEqual(got["skipped"][0]["size_in"], [96.0, 96.0])
        self.assertIn("round", got["skipped"][0]["why"])


class EverythingElseIsRecorded(unittest.TestCase):
    def _skipped_only(self, drawings):
        got = read(drawings)
        self.assertEqual([e for e in got["elements"]], [])
        self.assertEqual(len(got["skipped"]), 1, got["skipped"])
        k = got["skipped"][0]
        for key in ("what", "why", "at", "box", "size_in"):
            self.assertIsNotNone(k[key])
        return k

    def test_a_chamfered_square_is_not_read_as_round(self):
        self._skipped_only([path(cham(24, 24, 4))] + tex(14, 14))

    def test_an_ellipse_is_recorded(self):
        self._skipped_only([path(ngon(24, 36, rx=1.6))] + tex(14, 14))

    def test_a_triangle_is_recorded(self):
        self._skipped_only([path(ngon(30, 3))] + tex(8, 8))

    def test_a_many_sided_outline_that_is_no_circle_is_recorded(self):
        pts = [(x, y + (4.0 if i % 2 else 0.0)) for i, (x, y) in enumerate(ngon(30, 40))]
        self._skipped_only([path(pts)] + tex(12, 12))

    def test_a_closed_curve_shape_that_is_no_circle_is_recorded(self):
        d = circle_path(24)
        p0, p1, p2, p3 = d["items"][0][1:]
        items = [("c", p0, (p1[0] + 12, p1[1] + 12), (p2[0] + 12, p2[1] + 12), p3)] + d["items"][1:]
        self._skipped_only([_d(items)] + tex(12, 12))

    def test_a_circle_in_a_thin_pen_is_recorded_not_lost(self):
        self._skipped_only([circle_path(24, width=0.3)] + tex(14, 14))

    def test_a_circle_in_the_hairline_pen_is_recorded_not_lost(self):
        self._skipped_only([circle_path(24, width=0.12)] + tex(14, 14))

    def test_two_outlines_in_one_path_are_both_recorded(self):
        a, b = path(ngon(24, 3)), path(ngon(24, 3, c=(700.0, 500.0)))
        d = _d(a["items"] + b["items"])
        got = read([d] + tex(8, 8) + tex(8, 8, c=(700.0, 500.0)))
        self.assertEqual(len(got["skipped"]), 2, got["skipped"])

    def test_an_outline_around_an_opening_is_still_recorded(self):
        w, h = 100 * PPI, 100 * PPI
        outer = [(C[0] - w, C[1] - h), (C[0] + w, C[1] - h), (C[0], C[1] + h)]
        x0, y0, x1, y1 = C[0] - 10, C[1] - 10, C[0] + 10, C[1] + 10
        opening = [rect_path(x0, y0, x1, y1), path([(x0, y0), (x1, y1)]), path([(x0, y1), (x1, y0)])]
        got = read([path(outer)] + opening + tex(100, 60, n=60))
        self.assertTrue(any(k["box"] and k["box"][2] - k["box"][0] > 100 for k in got["skipped"]), got["skipped"])

    def test_a_thin_line_over_a_read_column_is_that_column_one_reaching_past_it_is_recorded(self):
        w, h = 12 * PPI, 24 * PPI
        col = [rect_path(400, 400, 400 + w, 400 + h)] + speckle(400, 400, 400 + w, 400 + h, 12)
        inside = rect_path(400, 400, 400 + w, 400 + h / 2, width=0.3)
        past = rect_path(400, 400, 400 + w * 2, 400 + h, width=0.3)
        self.assertEqual(read(col + [inside])["skipped"], [])
        self.assertEqual(len(read(col + [past])["skipped"]), 1)

    def test_property_every_closed_textured_outline_ends_as_a_member_or_a_skip(self):
        rng = random.Random(7)
        for n_case in range(300):
            n = rng.choice([3, 4, 5, 6, 8, 12, 16, 24, 25, 40, 64])
            d_in, sx = rng.uniform(8, 120), rng.choice([1.0, 1.0, 1.4, 3.0, 8.0])
            pts = [(x + rng.choice([0.0, 0.0, 2.5]) * rng.random(), y) for x, y in ngon(d_in, n, rx=sx)]
            kind = rng.choice(["lines", "curves", "thin", "grey"])
            if kind == "curves":
                shape = circle_path(d_in, arcs=rng.choice([2, 4, 8]))
                size = (d_in, d_in)
            else:
                shape = path(pts, **({"width": 0.3} if kind == "thin" else {}), **({"colour": (152, 152, 152)} if kind == "grey" else {}))
                size = (d_in * sx, d_in)
            got = read([shape] + tex(size[0] * 0.4, size[1] * 0.4, n=80))
            if not got["elements"] and not got["skipped"]:
                self.fail(f"case {n_case}: dropped without a record: {kind} n={n} d={d_in:.1f} sx={sx}")


class OutlineOfAnLShapeIsStoredOnce(unittest.TestCase):
    def test_one_part_carries_the_joined_outline(self):
        t = 12 * PPI
        x, y, W = 300.0, 300.0, 40 * PPI
        L = [(x, y), (x + W, y), (x + W, y + t), (x + t, y + t), (x + t, y + 40 * PPI), (x, y + 40 * PPI)]
        d = [path(L)] + speckle(x, y, x + W, y + t, 30) + speckle(x, y, x + t, y + 40 * PPI, 30)
        els = read(d)["elements"]
        self.assertEqual(len(els), 2, els)
        self.assertEqual(len({e["attrs"]["outline_group"] for e in els}), 1)
        holders = [e for e in els if "outline_polygon" in e["attrs"]]
        self.assertEqual(len(holders), 1)
        self.assertEqual(len(holders[0]["attrs"]["outline_polygon"]), 6)


class ARoundColumnIsNotComparedAsARectangle(unittest.TestCase):
    def test_the_architect_comparison_says_it_did_not_check_it(self):
        row = {"element": "column", "level": "FLOOR_2", "label": "S-201 column", "attrs": {"shape": "round", "diameter_in": 24.0, "material": "concrete", "drawn_as": "at_level"},
               "placement": "placed",
               "polygon_a": [[0, 0], [1, 0], [1, 1]], "s_sheet": {"sheet_number": "S-201"}, "a_sheet": {"page_id": "a", "sheet_number": "A-102"}}
        # the plan is opened for the parking check only (a round column counts there); it is still not compared
        out = VA.check({"rows": [row], "summary": {"pairs": []}}, lambda ref: FakePage([]), index_rows=[])
        self.assertEqual(out["items"], [])
        self.assertTrue(any("round column" in (n.get("why") or "") for n in out["not_checked"]), out["not_checked"])


if __name__ == "__main__":
    unittest.main()
