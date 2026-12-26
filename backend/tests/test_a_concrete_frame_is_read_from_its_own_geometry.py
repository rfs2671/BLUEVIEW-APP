"""A CONCRETE FRAME IS READ FROM ITS OWN GEOMETRY, AND A TYPICAL PLAN COUNTS ONCE PER FLOOR IT NAMES.

Baily (852 E 176th St) draws its framing plans as S-200..S-206 on a PDF with NO layer names: concrete
columns and shear walls (a closed outline in the heavy pen, speckled), beams (dashed rectangles whose
dashes are filled slivers), slab openings (a plain rectangle crossed by both diagonals), and members that
stop under the slab (a hatched box with a dashed hairline outline). plan_structural paired only 1xx
sheets, read by layer name, and knew cold-formed steel: it returned nothing. All drawings here are
synthetic (the repo is public).
"""
from __future__ import annotations

import math
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_structural as ST  # noqa: E402
try:                                                   # absent on the code this change replaces:
    from lib import plan_structural_concrete as SC     # each test then FAILS, none is skipped
except ImportError:
    SC = None

class NeedsReader(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(SC, "lib.plan_structural_concrete does not exist: no reader for a concrete frame")


PPI = 72.0 * (3.0 / 16.0) / 12.0            # 3/16" = 1'-0": 1.125 pt per real inch
BLACK, GREY = (0, 0, 0), (152, 152, 152)


def _d(items, *, width=1.02, colour=BLACK, filled=False):
    xs = [p[0] for it in items for p in it[1:]]
    ys = [p[1] for it in items for p in it[1:]]
    return {"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": "", "filled": filled,
            "colour": colour, "width": width}


def poly_path(pts, **kw):
    return _d([("l", pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))], **kw)


def rect_path(x0, y0, x1, y1, **kw):
    return poly_path([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], **kw)


def speckle(x0, y0, x1, y1, n=8):
    """n hairline pieces inside the box: the concrete texture."""
    out = []
    for k in range(n):
        x = x0 + (x1 - x0) * (k + 1) / (n + 1)
        y = y0 + (y1 - y0) * (((k * 5) % n) + 1) / (n + 1)
        out.append(_d([("l", (x, y), (x + 1.0, y + 0.8))], width=0.12))
    return out


def dash(x0, y0, x1, y1):
    """A dash as drawn: a filled sliver of two triangles."""
    a, b, c, d = (x0, y0), (x1, y0), (x1, y1), (x0, y1)
    return _d([("l", a, b), ("l", b, c), ("l", c, a), ("l", a, c), ("l", c, d), ("l", d, a)],
              width=0.0, filled=True)


def dashed_line(x0, y0, x1, y1, dash_len=7.0, gap=3.0, thick=1.2):
    """Horizontal or vertical dashed line as filled slivers."""
    out = []
    if abs(y1 - y0) < 1e-6:
        x = x0
        while x < x1 - 1e-6:
            out.append(dash(x, y0 - thick / 2, min(x + dash_len, x1), y0 + thick / 2))
            x += dash_len + gap
    else:
        y = y0
        while y < y1 - 1e-6:
            out.append(dash(x0 - thick / 2, y, x0 + thick / 2, min(y + dash_len, y1)))
            y += dash_len + gap
    return out


def dashed_box(x0, y0, x1, y1):
    return (dashed_line(x0, y0, x1, y0) + dashed_line(x0, y1, x1, y1)
            + dashed_line(x0, y0, x0, y1) + dashed_line(x1, y0, x1, y1))


class FakePage:
    def __init__(self, drawings, words=None, width=2592.0, height=1728.0):
        self.drawings = drawings
        self.directed_words = words if words is not None else [
            ("3/16\"", 1421.0, 1563.0, "ltr"), ("=", 1448.0, 1563.0, "ltr"), ("1'-0\"", 1473.0, 1563.0, "ltr")]
        self.words = [(t, x, y) for t, x, y, _d in self.directed_words]
        self.width, self.height, self.rotation = width, height, 0

    def close(self):
        pass


def hatch(x0, y0, w, h, step=7.2):
    """45-degree hatch lines clipped to the box (x0, y0, w, h): they end ON its edges."""
    out, c = [], -w + step / 2
    while c < h:
        # the line y = y0 + c + (x - x0), for x in [x0, x0 + w], clipped to y in [y0, y0 + h]
        xa, xb = max(x0, x0 - c), min(x0 + w, x0 + (h - c))
        if xb - xa > 1.5:
            out.append(_d([("l", (xa, y0 + c + (xa - x0)), (xb, y0 + c + (xb - x0)))], width=0.12, colour=GREY))
        c += step
    return out


def rotate(pts, deg, about):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(about[0] + (x - about[0]) * c - (y - about[1]) * s,
             about[1] + (x - about[0]) * s + (y - about[1]) * c) for x, y in pts]


def column_at(x, y, w_in=12, d_in=24):
    w, d = w_in * PPI, d_in * PPI
    return [rect_path(x, y, x + w, y + d)] + speckle(x, y, x + w, y + d)


def below_box(x0, y0, w, h, hairline=True):
    """A hatched box whose outline is a dashed hairline: a member that stops under this slab."""
    d = []
    for (a, b) in (((x0, y0), (x0 + w, y0)), ((x0 + w, y0), (x0 + w, y0 + h)),
                   ((x0 + w, y0 + h), (x0, y0 + h)), ((x0, y0 + h), (x0, y0))):
        for t0, t1 in ((0.0, 0.3), (0.4, 0.7), (0.8, 1.0)):
            d.append(_d([("l", (a[0] + t0 * (b[0] - a[0]), a[1] + t0 * (b[1] - a[1])),
                          (a[0] + t1 * (b[0] - a[0]), a[1] + t1 * (b[1] - a[1])))], width=0.12))
    return d + hatch(x0, y0, w, h)


def by_kind(res):
    out = {}
    for e in res["elements"]:
        out.setdefault(e["element"], []).append(e)
    return out


class Scale(NeedsReader):
    def test_the_sheet_prints_its_scale(self):
        self.assertAlmostEqual(SC.sheet_pt_per_in(FakePage([])), PPI)

    def test_two_scales_means_unknown(self):
        w = [("3/16\"", 1, 1, "ltr"), ("=", 2, 1, "ltr"), ("1'-0\"", 3, 1, "ltr"),
             ("1/8\"", 9, 9, "ltr"), ("=", 10, 9, "ltr"), ("1'-0\"", 11, 9, "ltr")]
        self.assertIsNone(SC.sheet_pt_per_in(FakePage([], words=w)))


class Members(NeedsReader):
    def test_a_speckled_closed_outline_is_a_column(self):
        res = SC.read_concrete(FakePage(column_at(100, 100)))
        cols = by_kind(res).get("column") or []
        self.assertEqual(len(cols), 1)
        a = cols[0]["attrs"]
        self.assertEqual((a["material"], a["drawn_as"]), ("concrete", "at_level"))
        self.assertEqual((a["thickness_in"], a["length_in"]), (12.0, 24.0))
        self.assertIsNone(cols[0]["tag"])
        self.assertIn("stroke lettering", a["tag_reason"])

    def test_rebar_and_a_note_box_are_not_members(self):
        d = column_at(100, 100)
        d.append(_d([("l", (60.0, 113.0), (200.0, 113.0))], width=1.68))     # rebar through the column
        d.append(_d([("l", (113.0, 60.0), (113.0, 220.0))], width=1.44))
        d.append(rect_path(300, 300, 420, 330, width=0.72))                  # a note box: no texture
        res = SC.read_concrete(FakePage(d))
        self.assertEqual([e["element"] for e in res["elements"]], ["column"])

    def test_the_same_outline_drawn_twice_is_one_column(self):
        d = column_at(100, 100) + [rect_path(100, 100, 100 + 12 * PPI, 100 + 24 * PPI, width=1.68)]
        self.assertEqual(len(by_kind(SC.read_concrete(FakePage(d))).get("column") or []), 1)

    def test_a_skewed_column_keeps_its_skew_and_size(self):
        w, h = 12 * PPI, 24 * PPI
        pts = rotate([(400, 400), (400 + w, 400), (400 + w, 400 + h), (400, 400 + h)], 3.2, (400, 400))
        d = [poly_path(pts)] + speckle(398, 398, 430, 440)
        cols = by_kind(SC.read_concrete(FakePage(d))).get("column") or []
        self.assertEqual(len(cols), 1)
        self.assertAlmostEqual(cols[0]["attrs"]["skew_deg"], 3.2, delta=0.3)
        self.assertEqual((cols[0]["attrs"]["thickness_in"], cols[0]["attrs"]["length_in"]), (12.0, 24.0))

    def test_a_long_thin_outline_is_a_shear_wall_with_no_hold_down(self):
        L, T = 164 * PPI, 10 * PPI
        d = [rect_path(100, 100, 100 + L, 100 + T)] + speckle(100, 100, 100 + L, 100 + T, 20)
        res = SC.read_concrete(FakePage(d))
        walls = by_kind(res).get("shear_wall") or []
        self.assertEqual(len(walls), 1)
        self.assertEqual((walls[0]["attrs"]["thickness_in"], walls[0]["attrs"]["length_in"]), (10.0, 164.0))
        self.assertEqual(ST.hold_down_zones(res["elements"]), [])

    def test_one_outline_around_a_core_is_split_into_its_walls(self):
        # a U: two limbs and the web, ONE closed path (Baily's stair core)
        t, W, H = 12 * PPI, 288 * PPI, 120 * PPI
        x, y = 500.0, 500.0
        u = [(x, y), (x + W, y), (x + W, y + H), (x + W - t, y + H), (x + W - t, y + t), (x + t, y + t),
             (x + t, y + H), (x, y + H)]
        # the texture lies IN the limbs and the web, as drawn (not in the empty middle of the U)
        d = ([poly_path(u)] + speckle(x, y, x + W, y + t, 20) + speckle(x, y, x + t, y + H, 12)
             + speckle(x + W - t, y, x + W, y + H, 12))
        walls = by_kind(SC.read_concrete(FakePage(d))).get("shear_wall") or []
        self.assertEqual(len(walls), 3)
        self.assertEqual(sorted(w["attrs"]["length_in"] for w in walls), [108.0, 108.0, 288.0])
        self.assertEqual({w["attrs"]["thickness_in"] for w in walls}, {12.0})
        self.assertEqual(len({w["attrs"]["outline_group"] for w in walls}), 1)
        # the limbs and the web do not overlap
        area = sum(w["attrs"]["length_in"] * w["attrs"]["thickness_in"] for w in walls)
        self.assertAlmostEqual(area, 288 * 12 + 2 * 108 * 12, delta=1.0)

    def test_a_rectangle_that_is_neither_column_nor_wall_is_counted_not_read(self):
        w, h = 36 * PPI, 152 * PPI                         # measured on Baily's elevator ring
        d = [rect_path(100, 100, 100 + w, 100 + h)] + speckle(100, 100, 100 + w, 100 + h, 30)
        res = SC.read_concrete(FakePage(d))
        self.assertEqual(res["elements"], [])
        # (longer than 60 in, so the texture inside it is also grouped and recorded on its own)
        self.assertEqual(len([k for k in res["skipped"] if "neither a column" in k["why"]]), 1)
        self.assertEqual({k["why"] for k in res["skipped"] if "neither a column" not in k["why"]} - {"concrete texture with no closed outline"}, set())

    def test_a_band_that_encloses_other_members_is_not_itself_a_member(self):
        # an edge-of-slab strip drawn textured, with a shear wall box inside it: the wall is read,
        # the strip around it is refused and counted
        wall = (100.0, 100.0, 100.0 + 164 * PPI, 100.0 + 10 * PPI)
        band = (100.0, 99.0, 100.0 + 567 * PPI, 99.0 + 12 * PPI)
        d = [rect_path(*band)] + speckle(*band, 40) + [rect_path(*wall)] + speckle(*wall, 20)
        res = SC.read_concrete(FakePage(d))
        walls = by_kind(res).get("shear_wall") or []
        self.assertEqual([(w["attrs"]["length_in"]) for w in walls], [164.0])
        self.assertTrue(any("encloses" in k["why"] for k in res["skipped"]))

    def test_a_limb_of_an_outline_with_no_texture_of_its_own_is_not_a_wall(self):
        # an L-shaped outline: the long limb is textured, the short one (a stair's step) is not
        t = 12 * PPI
        x, y, W = 300.0, 300.0, 288 * PPI
        L = [(x, y), (x + W, y), (x + W, y + t), (x + 40 * PPI, y + t), (x + 40 * PPI, y + 90 * PPI), (x, y + 90 * PPI)]
        d = [poly_path(L)] + speckle(x, y, x + W, y + t, 30)
        res = SC.read_concrete(FakePage(d))
        walls = by_kind(res).get("shear_wall") or []
        self.assertEqual([w["attrs"]["length_in"] for w in walls], [288.0])
        self.assertTrue(any("texture" in k["why"] for k in res["skipped"]))

    def test_no_scale_means_no_sizes_and_nothing_guessed(self):
        res = SC.read_concrete(FakePage(column_at(100, 100), words=[]))
        self.assertEqual(res["elements"], [])
        self.assertIn("no single scale", res["skipped"][0]["why"])


class Openings(NeedsReader):
    def _opening(self, diagonals=True):
        x0, y0, x1, y1 = 200.0, 200.0, 360.0, 290.0
        d = [rect_path(x0, y0, x1, y1, width=0.72)]
        if diagonals:     # each diagonal with the middle left out, where a label sits
            for (a, b) in (((x0, y0), (x1, y1)), ((x0, y1), (x1, y0))):
                for t0, t1 in ((0.0, 0.42), (0.58, 1.0)):
                    p = (a[0] + t0 * (b[0] - a[0]), a[1] + t0 * (b[1] - a[1]))
                    q = (a[0] + t1 * (b[0] - a[0]), a[1] + t1 * (b[1] - a[1]))
                    d.append(_d([("l", p, q)], width=0.12))
        return d

    def test_a_rectangle_with_both_diagonals_is_a_slab_opening(self):
        res = SC.read_concrete(FakePage(self._opening()))
        self.assertEqual([e["element"] for e in res["elements"]], ["slab_opening"])
        self.assertIsNone(res["elements"][0]["tag"])

    def test_a_rectangle_without_diagonals_is_not(self):
        self.assertEqual(SC.read_concrete(FakePage(self._opening(diagonals=False)))["elements"], [])

    def test_a_stepped_stair_outline_is_one_opening_never_a_wall(self):
        # two offset flights drawn as ONE stepped outline with a diagonal across each half
        x, y = 200.0, 200.0
        S = [(x, y), (x + 150, y), (x + 150, y + 45), (x + 160, y + 45), (x + 160, y + 100),
             (x + 10, y + 100), (x + 10, y + 55), (x, y + 55)]
        d = [poly_path(S, width=1.02)]
        for a, b in (((x + 5, y + 5), (x + 70, y + 40)), ((x + 145, y + 5), (x + 85, y + 40)),
                     ((x + 15, y + 60), (x + 80, y + 95)), ((x + 155, y + 60), (x + 95, y + 95))):
            d.append(_d([("l", a, b)], width=0.72))
        res = SC.read_concrete(FakePage(d))
        kinds = by_kind(res)
        self.assertEqual(len(kinds.get("slab_opening") or []), 1)
        self.assertFalse(kinds.get("shear_wall"))
        self.assertEqual(kinds["slab_opening"][0]["attrs"]["stepped_outline"], 8)

    def test_a_stepped_outline_with_no_diagonals_is_not_an_opening(self):
        x, y = 200.0, 200.0
        S = [(x, y), (x + 150, y), (x + 150, y + 45), (x + 160, y + 45), (x + 160, y + 100),
             (x + 10, y + 100), (x + 10, y + 55), (x, y + 55)]
        self.assertEqual(SC.read_concrete(FakePage([poly_path(S, width=1.02)]))["elements"], [])


class Dashed(NeedsReader):
    def test_a_closed_dashed_rectangle_is_a_beam(self):
        W, L = 30 * PPI, 137.0                      # 137pt: the last dash ends ON the corner
        res = SC.read_concrete(FakePage(dashed_box(300, 300, 300 + L, 300 + W)))
        beams = by_kind(res).get("beam") or []
        self.assertEqual(len(beams), 1)
        self.assertEqual(beams[0]["attrs"]["width_in"], 30.0)
        self.assertEqual(beams[0]["attrs"]["material"], "concrete")
        self.assertIsNone(beams[0]["tag"])

    def test_a_long_dash_line_beam_closes_too(self):
        W, L = 30 * PPI, 494.0
        d = (dashed_line(300, 300, 300 + L, 300, 14, 10) + dashed_line(300, 300 + W, 300 + L, 300 + W, 14, 10)
             + dashed_line(300, 300, 300, 300 + W, 14, 10) + dashed_line(300 + L, 300, 300 + L, 300 + W, 14, 10))
        self.assertEqual(len(by_kind(SC.read_concrete(FakePage(d))).get("beam") or []), 1)

    def test_two_parallel_dashed_lines_with_no_ends_are_not_a_beam(self):
        L, W = 397.0, 30 * PPI
        d = dashed_line(300, 300, 300 + L, 300) + dashed_line(300, 300 + W, 300 + L, 300 + W)
        self.assertEqual(SC.read_concrete(FakePage(d))["elements"], [])

    def test_a_hatched_box_with_a_dashed_hairline_outline_is_a_column_below(self):
        x0, y0, w, h = 500.0, 500.0, 12 * PPI, 24 * PPI
        d = []
        for (a, b) in (((x0, y0), (x0 + w, y0)), ((x0 + w, y0), (x0 + w, y0 + h)),
                       ((x0 + w, y0 + h), (x0, y0 + h)), ((x0, y0 + h), (x0, y0))):
            for t0, t1 in ((0.0, 0.3), (0.4, 0.7), (0.8, 1.0)):
                d.append(_d([("l", (a[0] + t0 * (b[0] - a[0]), a[1] + t0 * (b[1] - a[1])),
                              (a[0] + t1 * (b[0] - a[0]), a[1] + t1 * (b[1] - a[1])))], width=0.12))
        d += hatch(x0, y0, w, h)
        cols = by_kind(SC.read_concrete(FakePage(d))).get("column") or []
        self.assertEqual(len(cols), 1)
        self.assertEqual(cols[0]["attrs"]["drawn_as"], "below")

    def test_hatch_with_no_outline_is_not_a_member(self):
        x0, y0, w, h = 500.0, 500.0, 12 * PPI, 24 * PPI
        d = hatch(x0, y0, w, h)
        self.assertEqual(SC.read_concrete(FakePage(d))["elements"], [])

    def test_a_hatched_body_around_a_solid_member_is_not_one_member(self):
        # a long hatched dashed strip (a facade body) with a textured shear wall inside it
        L, T = 567 * PPI, 12 * PPI
        wall = (130.0, 100.0, 130.0 + 164 * PPI, 100.0 + 10 * PPI)
        d = below_box(100.0, 99.0, L, T) + [rect_path(*wall)] + speckle(*wall, 20)
        res = SC.read_concrete(FakePage(d))
        self.assertEqual([e["attrs"]["drawn_as"] for e in res["elements"]], ["at_level"])
        self.assertTrue(any("hatched body" in k["why"] for k in res["skipped"]))

    def test_a_beam_may_bear_on_a_column_that_stops_under_the_slab(self):
        # two dashed lines, no end drawn, starting on the top face of a hatched column below
        cw, ch = 12 * PPI, 24 * PPI
        x0, y0 = 500.0, 700.0
        L = 257.0                                    # the last dash ends ON the column face
        d = below_box(x0, y0, cw, ch)
        d += dashed_line(x0, y0 - L, x0, y0, 7, 3) + dashed_line(x0 + cw, y0 - L, x0 + cw, y0, 7, 3)
        beams = by_kind(SC.read_concrete(FakePage(d))).get("beam") or []
        self.assertEqual(len(beams), 1)
        self.assertEqual(beams[0]["attrs"]["bears_on"], "column")


class Typical(unittest.TestCase):
    def test_a_title_naming_floors_by_range_or_list(self):
        t = ST.title_levels
        self.assertEqual(t("5TH-7TH FLOOR FRAMING PLAN"), ("FLOOR_5", "FLOOR_6", "FLOOR_7"))
        self.assertEqual(t("PROPOSED 5TH, 6TH, 7TH FLOOR PLAN"), ("FLOOR_5", "FLOOR_6", "FLOOR_7"))
        self.assertEqual(t("5TH THRU 7TH FLOOR PLAN"), ("FLOOR_5", "FLOOR_6", "FLOOR_7"))
        self.assertEqual(t("4TH FLOOR FRAMING PLAN"), ("FLOOR_4",))
        self.assertEqual(t("ROOF FRAMING PLAN"), ("ROOF",))

    def test_a_title_that_names_no_floors_names_no_set(self):
        t = ST.title_levels
        self.assertIsNone(t("TYPICAL FLOOR PLAN"))
        self.assertIsNone(t("5TH FLOOR AND ROOF PLAN"))
        self.assertEqual(t("5TH, 7TH FLOOR PLAN"), ("FLOOR_5", "FLOOR_7"))
        self.assertIsNone(t("7TH-5TH FLOOR PLAN"))
        self.assertIsNone(t("FIRST UNDERGROUND AND SECOND FLOOR PLAN"))

    @staticmethod
    def _pages(s_titles, a_titles, s0=0, a0=1, s_series="2"):
        out = []
        for i, t in enumerate(s_titles):
            out.append({"sheet_number": f"S-{s_series}{s0 + i:02d}.00", "sheet_title": t, "page_id": f"s{i}"})
        for i, t in enumerate(a_titles):
            out.append({"sheet_number": f"A-1{a0 + i:02d}.00", "sheet_title": t, "page_id": f"a{i}"})
        return out

    BAILEY_S = ["1ST FLOOR FRAMING PLAN", "2ND FLOOR FRAMING PLAN", "3RD FLOOR FRAMING PLAN",
                "4TH FLOOR FRAMING PLAN", "5TH-7TH FLOOR FRAMING PLAN", "ROOF FRAMING PLAN"]
    BAILEY_A = ["PROPOSED 1ST FLOOR PLAN", "PROPOSED 2ND FLOOR PLAN", "PROPOSED 3RD FLOOR PLAN",
                "PROPOSED 4TH FLOOR PLAN", "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN", "PROPOSED ROOF PLAN"]

    def test_the_series_is_the_digit_whose_sheets_name_floors(self):
        pages = self._pages(self.BAILEY_S, self.BAILEY_A)
        pages.append({"sheet_number": "S-400.00", "sheet_title": "COLUMN SCHEDULE"})
        self.assertEqual(ST.plan_series(pages, "S"), "2")
        self.assertEqual(ST.plan_series(pages, "A"), "1")
        # 588's cold-formed set: its framing plans are S-1xx, and stay series 1
        self.assertEqual(ST.plan_series(self._pages(self.BAILEY_S, self.BAILEY_A, s_series="1"), "S"), "1")
        self.assertEqual(ST.plan_series([], "S"), "1")

    def test_a_concrete_set_pairs_by_title_level_with_its_offset(self):
        pages = self._pages(self.BAILEY_S, self.BAILEY_A)
        got = ST.pair_by_level(pages, series=ST.plan_series(pages, "S"), arch_series=ST.plan_series(pages, "A"))
        self.assertEqual(got["offset"], -1)
        self.assertEqual(got["refused"], [])
        self.assertEqual([p["level"] for p in got["pairs"]],
                         ["FLOOR_1", "FLOOR_2", "FLOOR_3", "FLOOR_4", "FLOOR_5,FLOOR_6,FLOOR_7", "ROOF"])
        typ = got["pairs"][4]
        self.assertTrue(typ["typical"])
        self.assertEqual(typ["levels"], ["FLOOR_5", "FLOOR_6", "FLOOR_7"])
        self.assertEqual(typ["a"]["sheet_number"], "A-105.00")

    def test_a_set_in_another_hundred_series_than_asked_for_is_used_not_dropped(self):
        pages = self._pages(self.BAILEY_S, self.BAILEY_A)
        of = lambda got: [(p["s"]["sheet_number"], p["a"]["sheet_number"], p["levels"]) for p in got["pairs"]]              # noqa: E731
        self.assertEqual(of(ST.pair_by_level(pages)), of(ST.pair_by_level(pages, series="2")))
        self.assertTrue(of(ST.pair_by_level(pages)))

    def test_a_typical_framing_plan_pairs_for_the_floors_the_architects_plan_names_and_the_rest_are_refused_by_name(self):
        a = list(self.BAILEY_A)
        a[4] = "PROPOSED 5TH, 6TH FLOOR PLAN"            # the architect's typical plan stops at 6
        pages = self._pages(self.BAILEY_S, a)
        got = ST.pair_by_level(pages, series="2")
        self.assertEqual([p["levels"] for p in got["pairs"] if p["s"]["sheet_number"] == "S-204.00"], [["FLOOR_5", "FLOOR_6"]])
        self.assertEqual([r["levels"] for r in got["refused"] if r["page"]["sheet_number"] == "S-204.00"], [["FLOOR_7"]])
        self.assertIn("titled FLOOR_7", got["refused"][0]["reason"])

    def test_registration_does_not_choose_the_floor_for_a_typical_plan(self):
        pages = self._pages(self.BAILEY_S, self.BAILEY_A)
        a = [p for p in pages if p["sheet_number"].startswith("A-")]
        a[3]["sheet_title"], a[4]["sheet_title"] = a[4]["sheet_title"], a[3]["sheet_title"]    # A-104 <-> A-105
        got = ST.pair_by_level(pages, series="2")
        # S-203 (4TH) now sits at +1 from its A plan and S-204 at -1 -> not the majority offset
        self.assertTrue(got["refused"])


class RunTrack(NeedsReader):
    """The rows a concrete frame writes: the contract CLASH builds against."""

    def _run(self):
        pages = Typical._pages(["4TH FLOOR FRAMING PLAN", "5TH-7TH FLOOR FRAMING PLAN"],
                               ["PROPOSED 4TH FLOOR PLAN", "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN"], s0=3, a0=4)
        s_page = FakePage(column_at(100, 100) + [rect_path(300, 100, 300 + 164 * PPI, 100 + 10 * PPI)]
                          + speckle(300, 100, 300 + 164 * PPI, 100 + 10 * PPI, 20))
        reg = {"dx": 10.0, "dy": -5.0, "usable": True, "anchors": 3000, "best_peak_anchors": 3000,
               "second_peak_anchors": 600, "margin": 5.0, "second_peak": (0.0, 0.0), "corners_arch": 3100,
               "corners_other": 3100, "anchor_fraction": 0.96, "refused": None}
        ok = {"wall_share_best": 0.9, "wall_share_second": 0.2, "wall_length_pt": 100.0, "ok": True, "why": None}
        with patch.object(ST.PS, "load_sheet", return_value={"att": [], "segs": [], "corners": []}), \
                patch.object(ST, "register_pair", return_value=dict(reg)), \
                patch.object(ST, "wall_check", return_value=ok), \
                patch("lib.plan_structural_concrete.underlay_sheet", return_value=None), \
                patch("lib.plan_structural_concrete.dark_ink_points", return_value=[]):
            return ST.run_track(pages, lambda p: s_page, track="filed")

    def test_a_typical_plan_writes_its_rows_once_per_floor_labelled_typical(self):
        res = self._run()
        rows = res["rows"]
        by_level = {}
        for r in rows:
            by_level.setdefault(r["level"], []).append(r)
        self.assertEqual(sorted(by_level), ["FLOOR_4", "FLOOR_5", "FLOOR_6", "FLOOR_7"])
        self.assertEqual({len(v) for v in by_level.values()}, {2})
        self.assertFalse(any(r["attrs"].get("typical") for r in by_level["FLOOR_4"]))
        for fl in ("FLOOR_5", "FLOOR_6", "FLOOR_7"):
            for r in by_level[fl]:
                self.assertTrue(r["attrs"]["typical"])
                self.assertEqual(r["attrs"]["typical_levels"], ["FLOOR_5", "FLOOR_6", "FLOOR_7"])
                self.assertEqual(r["s_sheet"]["sheet_number"], "S-204.00")
                self.assertEqual(r["a_sheet"]["sheet_number"], "A-105.00")

    def test_rows_keep_the_contract(self):
        rows = self._run()["rows"]
        self.assertEqual({r["element"] for r in rows}, {"column", "shear_wall"})
        for r in rows:
            self.assertEqual(r["attrs"]["material"], "concrete")
            self.assertEqual(r["attrs"]["drawn_as"], "at_level")
            self.assertIsNone(r["tag"])
            self.assertEqual(r["placement"], "placed")
            self.assertEqual(r["polygon_a"][0], [round(r["polygon_s"][0][0] - 10.0, 2),
                                                 round(r["polygon_s"][0][1] + 5.0, 2)])
            for k in ("emit_version", "track", "level", "label", "s_sheet", "a_sheet", "polygon_s",
                      "polygon_a", "placement", "refused", "registration", "structure_note", "attrs", "evidence"):
                self.assertIn(k, r)
        self.assertFalse([r for r in rows if r["element"] == "hold_down"])

    def test_an_unregistered_pair_is_stored_refused_with_the_reason(self):
        pages = Typical._pages(["4TH FLOOR FRAMING PLAN"], ["PROPOSED 4TH FLOOR PLAN"], s0=3, a0=4)
        s_page = FakePage(column_at(100, 100))
        bad = {"dx": None, "dy": None, "usable": False, "refused": "too few corners to register (3 / 9)",
               "second_peak": None}
        with patch.object(ST.PS, "load_sheet", return_value={"att": [], "segs": [], "corners": []}), \
                patch.object(ST, "register_pair", return_value=dict(bad)), \
                patch("lib.plan_structural_concrete.underlay_sheet", return_value=None), \
                patch("lib.plan_structural_concrete.dark_ink_points", return_value=[]):
            rows = ST.run_track(pages, lambda p: s_page, track="filed")["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["placement"], rows[0]["polygon_a"]), ("refused", None))
        self.assertIn("too few corners", rows[0]["refused"])

    def _two_floors(self, upper_extra, lower_extra, floors=("3RD", "4TH")):
        pages = Typical._pages([f"{floors[0]} FLOOR FRAMING PLAN", f"{floors[1]} FLOOR FRAMING PLAN"],
                               [f"PROPOSED {floors[0]} FLOOR PLAN", f"PROPOSED {floors[1]} FLOOR PLAN"], s0=2, a0=3)
        lower = FakePage(column_at(100, 100) + lower_extra)
        upper = FakePage(column_at(100, 100) + upper_extra)
        by_sn = {"S-202.00": lower, "S-203.00": upper}
        reg = {"dx": 10.0, "dy": -5.0, "usable": True, "anchors": 3000, "best_peak_anchors": 3000,
               "second_peak_anchors": 600, "margin": 5.0, "second_peak": (0.0, 0.0), "corners_arch": 3100,
               "corners_other": 3100, "anchor_fraction": 0.96, "refused": None}
        ok = {"wall_share_best": 0.9, "wall_share_second": 0.2, "wall_length_pt": 100.0, "ok": True, "why": None}
        with patch.object(ST.PS, "load_sheet", return_value={"att": [], "segs": [], "corners": []}), \
                patch.object(ST, "register_pair", return_value=dict(reg)), \
                patch.object(ST, "wall_check", return_value=ok), \
                patch("lib.plan_structural_concrete.underlay_sheet", return_value=None), \
                patch("lib.plan_structural_concrete.dark_ink_points", return_value=[]):
            return ST.run_track(pages, lambda p: by_sn.get(p["sheet_number"], FakePage([])), track="filed")

    def test_a_member_drawn_as_stopping_under_the_slab_needs_the_floor_beneath_to_draw_it_solid(self):
        wall_w, wall_t = 164 * PPI, 10 * PPI
        below_wall = below_box(300.0, 300.0, wall_w, wall_t)
        solid_wall = [rect_path(300.0, 300.0, 300.0 + wall_w, 300.0 + wall_t)] + speckle(300.0, 300.0, 300.0 + wall_w, 300.0 + wall_t, 20)
        res = self._two_floors(upper_extra=below_wall, lower_extra=solid_wall)
        upper = [r for r in res["rows"] if r["level"] == "FLOOR_4"]
        self.assertEqual([(r["element"], r["attrs"]["drawn_as"]) for r in upper if r["element"] == "shear_wall"],
                         [("shear_wall", "below")])
        self.assertEqual([r["attrs"]["corroborated_by"] for r in upper if r["element"] == "shear_wall"], ["S-202.00"])

    def test_a_below_member_the_floor_beneath_does_not_draw_is_dropped_and_counted(self):
        below_wall = below_box(300.0, 300.0, 164 * PPI, 10 * PPI)
        res = self._two_floors(upper_extra=below_wall, lower_extra=[])
        self.assertFalse([r for r in res["rows"] if r["element"] == "shear_wall"])
        skipped = [p for p in res["summary"]["pairs"] if p["level"] == "FLOOR_4"][0]["skipped"]
        self.assertTrue(any("does not draw it solid" in k["why"] for k in skipped))

    def test_the_lowest_floor_has_no_floor_beneath_so_a_below_member_is_dropped(self):
        below_wall = below_box(300.0, 300.0, 164 * PPI, 10 * PPI)
        res = self._two_floors(upper_extra=[], lower_extra=below_wall)
        self.assertFalse([r for r in res["rows"] if r["element"] == "shear_wall"])
        skipped = [p for p in res["summary"]["pairs"] if p["level"] == "FLOOR_3"][0]["skipped"]
        self.assertTrue(any("no floor beneath" in k["why"] for k in skipped))

    def test_the_layered_readers_below_walls_are_left_alone(self):
        # 588's cold-formed set draws its own `below` walls: only the concrete reader's are corroborated
        wall = {"element": "wall", "polygon": [(0, 0), (9, 0), (9, 1), (0, 1)], "attrs": {"drawn_as": "below"}}
        got = {"elements": [wall], "skipped": None}
        staged = [({}, {"sheet_number": "S-106.00"}, {}, "ROOF", ["ROOF"], False, {}, got, None)]
        ST._corroborate_below(staged)
        self.assertEqual(got["elements"], [wall])
        self.assertIsNone(got["skipped"])


class Dispatch(NeedsReader):
    def test_a_layered_page_is_read_by_the_layered_reader_and_a_layerless_one_by_geometry(self):
        layered = FakePage([dict(rect_path(1, 1, 5, 5), layer="X-REF|WALL")])
        layered.words = [("6J16", 1, 1), ("6J18", 2, 2)]                  # it prints stud marks: a layered steel stud plan
        with patch.object(ST, "read_elements", return_value={"elements": [], "by": "layers"}) as le:
            self.assertEqual(ST.read_structure(layered)["by"], "layers")
            le.assert_called_once()
        self.assertEqual(ST.read_structure(FakePage(column_at(100, 100)))["elements"][0]["element"], "column")

    def test_a_rotated_concrete_wall_is_measured_along_its_own_edges(self):
        L, T = 100.0, 10.0
        poly = rotate([(0, 0), (L, 0), (L, T), (0, T)], 4.0, (0, 0))
        _centre, u, length, thick = ST._oriented(poly)
        self.assertAlmostEqual(length, L, delta=1e-6)          # never the bbox (which is longer and thicker)
        self.assertAlmostEqual(thick, T, delta=1e-6)
        self.assertAlmostEqual(abs(float(u[1] / u[0])), math.tan(math.radians(4.0)), delta=1e-6)

    def test_wall_faces_of_a_rotated_concrete_wall_are_its_long_edges(self):
        L, T = 100.0, 10.0
        poly = rotate([(0, 0), (L, 0), (L, T), (0, T)], 4.0, (0, 0))
        pts = ST._wall_faces([{"element": "shear_wall", "polygon": poly, "attrs": {"material": "concrete"}}])
        self.assertGreater(len(pts), 190)
        # every sampled point is on one of the two long edges (never on the bbox faces)
        import numpy as np
        a = np.array(poly)
        for p in pts[::20]:
            def off(i):
                e, v = a[(i + 1) % 4] - a[i], p - a[i]
                return abs(e[0] * v[1] - e[1] * v[0]) / np.linalg.norm(e)
            d = min(off(i) for i in (0, 2))
            self.assertLess(d, 1e-6)


if __name__ == "__main__":
    unittest.main()
