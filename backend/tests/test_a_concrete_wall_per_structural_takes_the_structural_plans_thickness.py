"""A CONCRETE WALL "AS PER STRUCTURAL" TAKES THE STRUCTURAL PLAN'S THICKNESS (2026-12-23; lib.plan_wall_legend).

Layered set B's wall type 5 is "CAST-IN-PLACE CONCRETE SHEAR WALL (AS PER STRUCTURAL)": its legend lists only the
finishes on it (furring, board, stucco). The structural plan decides its thickness. The structural set draws its
concrete walls as closed outlines on a concrete wall layer; in a drawing whose scale VERIFIED, a wall's drawn
thickness is its outline's short side. When every such wall is one thickness, that is the type's - cited; when they
are several, which one a wall is needs its place, and it is asked; when none can be read, it is asked.

  - a framed wall outline on the same layer (a braced frame's crossed diagonals, a stud wall's ticks) is not concrete;
  - an outline in a drawing whose scale did not verify says nothing;
  - a column (an outline under 3:1) is not a wall.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_wall_legend as L          # noqa: E402

KEY = 0.5625                    # 3/32" = 1'-0": points per real inch
LAYER = "XR FDN & STRCT.|SET_CONCRETE_COLUMN_WALL"


def rect(x0, y0, x1, y1, layer=LAYER):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return {"layer": layer, "items": [("l", pts[i], pts[i + 1]) for i in range(4)], "rect": (x0, y0, x1, y1),
            "filled": False, "colour": None, "width": 0.5}


def hatch(x0, y0, x1, y1, both=True):
    segs = []
    for k in range(4):
        a = x0 + (x1 - x0) * k / 4
        segs.append(("l", (a, y0), (a + 4, y1)))
        if both:
            segs.append(("l", (a + 4, y0), (a, y1)))
    return {"layer": "SET_GENERAL_HATCH_LIGHT", "items": segs, "rect": (x0, y0, x1, y1), "filled": False,
            "colour": None, "width": 0.2}


class VP:
    def __init__(self, bbox, verified=True, ppi=KEY, title="SHEAR WALL KEY PLAN"):
        self.drawing_bbox = self.bbox = bbox
        self.verified, self.pt_per_in, self.title = verified, (ppi if verified else None), title
        self.scale_text, self.refusal, self.note = '3/32" = 1\'-0"', "", None


class Sheet:
    def __init__(self, *vps):
        self.viewports = list(vps)

    def at(self, x, y):
        hits = [v for v in self.viewports
                if v.drawing_bbox[0] <= x <= v.drawing_bbox[2] and v.drawing_bbox[1] <= y <= v.drawing_bbox[3]]
        return hits[0] if len(hits) == 1 else None


class Page:
    def __init__(self, drawings):
        self.drawings, self.words, self.width, self.height = list(drawings), [], 2592.0, 1728.0


def read(drawings, sheet=None):
    pages = [{"sheet_number": "S-201.00", "page_number": 11, "sheet_title": "SHEAR WALLS"}]
    sheet = sheet or Sheet(VP((100, 50, 900, 450)), VP((1000, 50, 1400, 1100), verified=False, title="SHEAR WALL 1"))
    return L.structural_thickness(pages, lambda p: Page(drawings), read_sheet=lambda pg: sheet)


T10 = 10 * KEY


def type5():
    e = L.Entry(tag="5", sheet="A-300", page=14, title="CAST IN PLACE CONCRETE SHEAR WALL", bbox=(0, 0, 9, 9),
                text=["NOTE:", "CAST-IN-PLACE CONCRETE SHEAR WALL (AS PER STRUCTURAL)", "5/8'' METAL FURRING STRIPS",
                      "1 LAYER OF GYP. BD. (INTERIOR SIDE)", "1 LAYER OF 1/2\" STUCCO ON MTL LATH - EXTERIOR SIDE"],
                drawing=["1 LAYER OF 1/2\" STUCCO", "ON MTL LATH", "CAST IN PLACE", "CONCRETE WALL"])
    L._settle(e)
    return e


class TheStructuralPlanDecides(unittest.TestCase):

    def test_the_entry_says_its_thickness_is_the_structural_engineers(self):
        e = type5()
        self.assertTrue(e.per_structural)
        self.assertIsNone(e.thick_in)
        self.assertIn("structural", e.layer_why)
        self.assertEqual(L.readings_of(e), [])
        self.assertEqual([c for c in L.index([e])["contradictions"] if c["tag"] == "5"], [])

    def test_one_thickness_on_the_key_plan_is_the_types(self):
        ws = [rect(456.12, 198.3, 456.12 + T10, 252.36), rect(434.64, 97.62, 484.14, 97.62 + T10),
              rect(663.72, 324.36, 710.94, 324.36 + T10), rect(208.08, 324.36, 255.3, 324.36 + T10)]
        t, why, found = read(ws)
        self.assertEqual(t, 10.0)
        self.assertIn("S-201.00", why)
        self.assertIn("SHEAR WALL KEY PLAN", why)
        self.assertEqual(len(found), 4)

    def test_an_unverified_drawing_says_nothing(self):
        t, why, _f = read([rect(1081.44, 137.76, 1345.5, 167.82)])           # 30 pt in the unverified elevation
        self.assertIsNone(t)
        self.assertIn("verified", why)

    def test_two_thicknesses_are_asked_with_both_named(self):
        t, why, _f = read([rect(200, 100, 300, 100 + T10), rect(200, 300, 300, 300 + 12 * KEY)])
        self.assertIsNone(t)
        self.assertIn("10\"", why)
        self.assertIn("1'-0\"", why)

    def test_a_braced_frame_and_a_column_are_not_concrete_walls(self):
        bf = (200, 100, 300, 100 + 12 * KEY)
        t, _why, found = read([rect(*bf), hatch(*bf), rect(400, 100, 400 + 12 * KEY, 100 + 12 * KEY),
                               rect(200, 300, 300, 300 + T10)])
        self.assertEqual(t, 10.0)
        self.assertEqual(len(found), 1)

    def test_settled_it_is_the_types_thickness_and_bounds_the_floor(self):
        e = type5()
        one = L.Entry(tag="1", sheet="A-300", page=14, title="NON FIRE RATED INTERIOR NON-BEARING PARTITION",
                      bbox=(0, 0, 9, 9), text=["1 LAYER OF 5/8\" G.W.B EACH SIDE OF 2 1/2\" METAL STUD @ 16\" O.C."])
        L._settle(one)
        self.assertIsNone(L.thickest_in([e, one])[0])                          # open: bounds nothing
        L.settle_structural([e, one], (10.0, "S-201.00 SHEAR WALL KEY PLAN: 4 concrete walls, every one 10\"", []))
        self.assertEqual(e.thick_in, 10.0)
        self.assertIn("structural", e.thick_from)
        self.assertEqual(one.thick_in, 3.75)                                    # only a per-structural entry moves
        self.assertEqual(L.thickest_in([e, one])[0], 10.0)

    def test_not_settled_it_is_asked(self):
        e = type5()
        L.settle_structural([e], (None, "no concrete wall is drawn on a structural plan whose scale verified", []))
        asks = [a for a in L.index([e])["asks"] if a["tag"] == "5"]
        self.assertEqual([a["kind"] for a in asks], ["structural_thickness"])
        self.assertIn("verified", asks[0]["why"])


if __name__ == "__main__":
    unittest.main()
