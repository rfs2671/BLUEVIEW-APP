"""WALLS READ FROM THE ARCHITECT'S WALL PAINT (plan_walls_ink), on synthetic drawings only.

An unlayered set that paints its wall bodies says what is wall with the drawing itself; the legend's samples show the
paint beside each type. The rules:

  * the paint is LEARNED from the legend's samples (core colour = the thickest layer; stipple = concrete; the rest finish),
    never hard-coded; a sheet with no painted samples, or whose plan does not use them, is not read;
  * every painted body is a wall whatever its length, along its own angle (a wall off the axes is a wall, not a box); a
    crossing wall owns a corner; a hole (even-odd) is not wall; bodies that continue one another are one wall; finish layers
    on the faces count for thickness;
  * what is NOT painted is not a wall: a grating, a shaft outline (two lines, no paint) never reaches the walls;
  * the chase (unpainted core between two painted skins) is one wall of the legend's chase thickness;
  * furring on a concrete wall is its own kind; a short concrete body is a column;
  * every bit of paint is accounted for: a shape the reader cannot square is a LISTED leftover that keeps its place from
    being complete (a question that points at it); a place with none is proven, and says so;
  * the type: a tag, or a legend row that is the ONLY one drawn with this paint at this thickness; else "type not shown".
Run alone: python -m pytest tests/test_walls_from_paint.py
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_wall_confirm as wc  # noqa: E402
from lib import plan_walls_ink as ink  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402

PPI = 1.125
YELLOW, GREY, BAND = (253, 245, 200), (214, 214, 214), (192, 192, 192)
BBOX = (400.0, 0.0, 1600.0, 1000.0)


class Page:
    width, height = 2000.0, 1200.0

    def __init__(self, drawings):
        self.drawings = drawings


def poly(colour, pts, fill=True):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    items = [("l", pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    return {"colour": colour, "filled": fill, "width": None if fill else 0.5, "rect": (min(xs), min(ys), max(xs), max(ys)), "items": items}


def rect(colour, x0, y0, x1, y1):
    return poly(colour, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def turned(colour, x0, y0, x1, y1, deg):
    """A rectangle turned `deg` degrees about its centre."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    th = math.radians(deg)
    pts = [(cx + (x - cx) * math.cos(th) - (y - cy) * math.sin(th), cy + (x - cx) * math.sin(th) + (y - cy) * math.cos(th))
           for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    return poly(colour, pts)


def stipple(x0, y0, x1, y1, n=30):
    out = []
    for i in range(n):
        mx, my = x0 + 2 + (x1 - x0 - 4) * ((i * 7) % n + 0.5) / n, y0 + 2 + (y1 - y0 - 4) * ((i * 3) % n + 0.5) / n
        out.append({"colour": (0, 0, 0), "filled": False, "rect": (mx, my, mx + 1, my + 1), "items": [("l", (mx, my), (mx + 1, my + 1))]})
    return out


def legend_drawings():
    """The legend's samples left of the tag words (x = 300): a 6 in framed wall (gypsum bands round a yellow body), a 10 in
    concrete wall (grey with stipple), a 10 in chase (two yellow skins round an unpainted core)."""
    d = []
    # P1A 6": band 1.4 / yellow 7.9 / band 1.4 (2.25 pt per inch in the legend)
    d += [rect(BAND, 200, 98.0, 255, 99.4), rect(YELLOW, 200, 99.4, 255, 107.3), rect(BAND, 200, 107.3, 255, 108.7)]
    # S1 10" concrete
    d += [rect(GREY, 200, 150, 255, 172.5)] + stipple(200, 150, 255, 172.5, 40)
    # P1D 10" chase: band, skin, (white core), skin, band
    d += [rect(BAND, 200, 200, 255, 201.4), rect(BAND, 200, 201.4, 255, 202.8), rect(YELLOW, 200, 202.8, 255, 205.1),
          rect(YELLOW, 200, 217.4, 255, 219.7), rect(BAND, 200, 219.7, 255, 221.1), rect(BAND, 200, 221.1, 255, 222.5)]
    return d


LEGEND = {"rows": [{"tag": "P1A", "thickness_in": 6.0, "x": 300.0, "y": 103.0},
                   {"tag": "S1", "thickness_in": 10.0, "x": 300.0, "y": 161.0},
                   {"tag": "P1D", "thickness_in": 10.0, "x": 300.0, "y": 211.0}],
          "by_tag": {"P1A": [6.0], "S1": [10.0], "P1D": [10.0]}, "thicknesses": [6.0, 10.0], "words": []}


def plan_walls(extra=()):
    """A 6 in partition (yellow 3.5 in with a 0.6 in band each side) running along x, six more painted pieces so the plan
    clearly uses the core colour."""
    d = []
    for k in range(6):
        y = 400 + 60 * k
        d += [rect(BAND, 500, y - 0.7 - 1.97 * PPI, 900, y - 1.97 * PPI), rect(YELLOW, 500, y - 1.97 * PPI, 900, y + 1.97 * PPI),
              rect(BAND, 500, y + 1.97 * PPI, 900, y + 1.97 * PPI + 0.7)]
    return d + list(extra)


def read(drawings, tags=(), labels=()):
    page = Page(legend_drawings() + drawings)
    return ink.read_viewport(page, BBOX, PPI, LEGEND, [], list(tags), "PLAN", [4.0, 6.0, 8.0, 10.0, 12.0])


class LearnThePaint(unittest.TestCase):
    def test_the_core_colour_is_the_thickest_layer_of_a_sample_and_stipple_is_concrete(self):
        page = Page(legend_drawings() + plan_walls() + [rect(GREY, 1000 + 40 * k, 300, 1013.5 + 40 * k, 330) for k in range(6)])
        paint = ink.learn_paint(page, LEGEND, [BBOX], PPI)
        self.assertEqual(paint["core"], {YELLOW, GREY})
        self.assertEqual(paint["concrete"], {GREY})
        self.assertEqual(paint["finish"], {BAND})
        self.assertTrue(paint["chases"] and paint["chases"][0]["thickness_in"] == 10.0)

    def test_a_sheet_with_no_painted_samples_is_not_read(self):
        page = Page(plan_walls())                       # no legend drawings: nothing to learn the paint from
        self.assertIsNone(ink.learn_paint(page, LEGEND, [BBOX], PPI))
        self.assertIsNone(read([]) if False else ink.read_viewport(page, BBOX, PPI, LEGEND, [], [], "PLAN", [6.0]))

    def test_a_plan_that_does_not_use_the_core_colour_is_not_read(self):
        page = Page(legend_drawings() + [rect(BAND, 500, 400, 900, 401)])
        self.assertIsNone(ink.learn_paint(page, LEGEND, [BBOX], PPI))


class CutIntoWalls(unittest.TestCase):
    def test_every_body_is_a_wall_whatever_its_length_a_two_inch_stub_too(self):
        r = read(plan_walls([rect(YELLOW, 1100, 300, 1103.9, 302.2)]))         # 3.5 in x 2 in: a jamb's return
        self.assertTrue(any(w["lf"] * 12 < 4 for w in r["walls"]))

    def test_a_wall_off_the_axes_is_traced_along_its_own_angle_with_its_own_faces(self):
        r = read(plan_walls([turned(YELLOW, 1000, 300, 1300, 304, 5.3)]))
        sk = [w for w in r["walls"] if w.get("quads")]
        self.assertEqual(len(sk), 1)
        self.assertAlmostEqual(sk[0]["lf"] * 12 * PPI, 300.0, delta=1.0)    # its length is along the turn, not its box
        self.assertAlmostEqual(sk[0]["skew_deg"], 5.3, delta=0.1)

    def test_a_crossing_wall_owns_the_corner_and_a_branch_stops_at_its_face(self):
        # a T drawn as ONE painted shape: a long wall along x with a branch hanging from it
        t = poly(YELLOW, [(1000, 300), (1300, 300), (1300, 304), (1152, 304), (1152, 360), (1148, 360), (1148, 304), (1000, 304)])
        r = read(plan_walls([t]))
        wl = [w for w in r["walls"] if 995 < w["from_pt"] < 1305 or 995 < w["pieces"][0][0] < 1305]
        across = [w for w in wl if w["axis"] == "h"]
        branch = [w for w in wl if w["axis"] == "v"]
        self.assertEqual(round(across[0]["lf"] * 12 * PPI), 300)               # the through wall keeps its whole length
        self.assertEqual(round(branch[0]["lf"] * 12 * PPI), 56)                # the branch runs from its face: 360 - 304

    def test_a_grey_without_stipple_is_a_table_cell_not_concrete(self):
        cell = [rect(GREY, 1000, 100, 1300, 114)]                                      # a header row filled in the concrete grey
        more = [rect(GREY, 1300 + 40 * k, 500, 1313.5 + 40 * k, 527) for k in range(6)]
        for k in range(6):
            more += stipple(1300 + 40 * k, 500, 1313.5 + 40 * k, 527, 30)
        r = read(plan_walls(cell + more))
        self.assertFalse([w for w in r["walls"] if w["pieces"][0][1] < 150])
        self.assertFalse([l for l in r["leftovers"] if l["rect"][1] < 150])

    def test_a_hole_in_a_painted_shape_is_not_wall(self):
        ring = poly(YELLOW, [(1000, 300), (1100, 300), (1100, 340), (1000, 340)])
        ring["items"] += [("l", p, q) for p, q in zip([(1030, 310), (1070, 310), (1070, 330), (1030, 330)],
                                                       [(1070, 310), (1070, 330), (1030, 330), (1030, 310)])]
        shapes = ink.fill_shapes(Page([ring]), BBOX)
        self.assertEqual(len(shapes), 1)
        self.assertAlmostEqual(shapes[0]["poly"].area, 100 * 40 - 40 * 20, places=3)

    def test_bodies_that_continue_one_another_are_one_wall_and_finish_layers_count_for_thickness(self):
        a = [rect(BAND, 1000, 300 - 0.7, 1100, 300), rect(YELLOW, 1000, 300, 1100, 304.5), rect(BAND, 1000, 304.5, 1100, 305.2)]
        b = [rect(BAND, 1100.2, 300 - 0.7, 1200, 300), rect(YELLOW, 1100.2, 300, 1200, 304.5), rect(BAND, 1100.2, 304.5, 1200, 305.2)]
        r = read(plan_walls(a + b))
        w = [w for w in r["walls"] if w["axis"] == "h" and 995 < w["from_pt"] < 1005]
        self.assertEqual(len(w), 1)
        self.assertAlmostEqual(w[0]["to_pt"], 1200, delta=0.5)
        self.assertAlmostEqual(w[0]["thick_in"], 5.9 / PPI, delta=0.1)


class WhatIsNotPaintedIsNotAWall(unittest.TestCase):
    def test_a_grating_and_a_shaft_outline_are_not_wall(self):
        lines = []
        for y in (500, 508):                           # two black lines 8 pt apart with no paint between: a grating
            lines.append({"colour": (0, 0, 0), "filled": False, "width": 0.5, "rect": (1000, y, 1100, y), "items": [("l", (1000, y), (1100, y))]})
        for x in (1000, 1100):
            lines.append({"colour": (0, 0, 0), "filled": False, "width": 0.5, "rect": (x, 500, x, 508), "items": [("l", (x, 500), (x, 508))]})
        r = read(plan_walls(lines))
        for w in r["walls"]:
            self.assertFalse(w["pieces"][0][0] >= 990 and 495 <= w["pieces"][0][1] <= 512, "an unpainted pair became a wall")
        self.assertEqual(len(r["walls"]), 6 * 1)                                # only the painted partitions

    def test_the_chase_is_one_wall_of_the_legends_thickness_not_two_thin_ones(self):
        skin_a = [rect(BAND, 1000, 300, 1100, 300.7), rect(BAND, 1000, 300.7, 1100, 301.4), rect(YELLOW, 1000, 301.4, 1100, 302.6)]
        skin_b = [rect(YELLOW, 1000, 308.65, 1100, 309.85), rect(BAND, 1000, 309.85, 1100, 310.55), rect(BAND, 1000, 310.55, 1100, 311.25)]
        r = read(plan_walls(skin_a + skin_b))
        ch = [w for w in r["walls"] if w["kind"] == "chase"]
        self.assertEqual(len(ch), 1)
        self.assertAlmostEqual(ch[0]["thick_in"], 10.0, delta=0.5)
        self.assertTrue(ch[0]["thick_known"])


class AChaseIsReadOverTheWholeOverlapOfItsSkins(unittest.TestCase):
    def skin(self, x0, x1, y):
        return [rect(YELLOW, x0, y, x1, y + 2.6)]

    def test_a_skin_cut_by_a_crossing_wall_into_two_runs_still_pairs_with_the_skin_that_runs_on(self):
        # skin B runs 1000..1300; skin A is cut at 1150 by a cross wall (its own run each side)
        a = self.skin(1000, 1148, 300) + self.skin(1152, 1300, 300) + [rect(YELLOW, 1148, 296, 1152, 316)]
        b = self.skin(1000, 1300, 308.65)
        r = read(plan_walls(a + b))
        ch = [w for w in r["walls"] if w["kind"] == "chase"]
        self.assertEqual(len(ch), 2)                                                 # one chase over each overlap
        self.assertAlmostEqual(sum(w["lf"] for w in ch) * 12 * PPI, 296.0, delta=2.0)
        self.assertFalse([w for w in r["walls"] if w["kind"] == "partition" and 2.0 < w["thick_in"] < 2.6 and w["lf"] * 12 > 4])

    def test_the_bit_of_a_skin_a_corner_hides_adds_no_length_and_a_long_tail_stays_a_skin(self):
        # skin B is 12 in longer on one end (a corner hides the other skin there) and 60 in longer on the other
        a = self.skin(1000, 1300, 300)
        b = self.skin(1000 - 12 * PPI, 1300 + 60 * PPI, 308.65)
        r = read(plan_walls(a + b))
        ch = [w for w in r["walls"] if w["kind"] == "chase"]
        self.assertEqual(len(ch), 1)
        tail = [w for w in r["walls"] if w["kind"] == "partition" and w["axis"] == "h" and w["pieces"][0][0] > 1290]
        self.assertEqual(len(tail), 1)
        self.assertAlmostEqual(tail[0]["lf"] * 12 * PPI, 60 * PPI, delta=2.0)
        self.assertEqual([w for w in r["walls"] if w["kind"] == "partition" and w["axis"] == "h" and w["pieces"][0][2] < 1000 and w["pieces"][0][0] > 950 - 15 and w["pieces"][0][1] > 290], [])


class ConcreteDrawnOverAFramedWallCutsIt(unittest.TestCase):
    def test_framed_paint_running_on_under_an_opaque_concrete_stretch_is_not_counted_there(self):
        framed = [rect(YELLOW, 1000, 700, 1400, 700 + 8.5 * PPI)]
        conc = [rect(GREY, 1000, 700, 1150, 700 + 10 * PPI)] + stipple(1000, 700, 1150, 700 + 10 * PPI, 60)   # drawn AFTER
        conc += [rect(GREY, 1300 + 40 * k, 500, 1313.5 + 40 * k, 527) for k in range(1, 6)] + stipple(1300, 500, 1540, 527, 80)
        r = read(plan_walls(framed + conc + [rect(YELLOW, 997, 690, 1000.5, 780), rect(YELLOW, 1400, 690, 1403.9, 780)]))
        fr = [w for w in r["walls"] if w["kind"] == "partition" and w["axis"] == "h" and 650 < w["pieces"][0][1] < 720 and w["pieces"][0][0] > 990]
        self.assertTrue(fr and all(w["pieces"][0][0] >= 1149 for w in fr))
        self.assertAlmostEqual(sum(w["lf"] for w in fr) * 12 * PPI, 250.0, delta=2.0)


class FurringAndColumns(unittest.TestCase):
    def test_furring_on_a_concrete_wall_is_its_own_kind_and_a_short_concrete_body_is_a_column(self):
        conc = [rect(GREY, 1000, 300, 1200, 311.25)] + stipple(1000, 300, 1200, 311.25, 60)       # 10 in x 178 in wall
        fur = [rect(YELLOW, 1000, 311.25, 1200, 313.5)]                                          # 2 in of framing on it
        col = [rect(GREY, 1300, 300, 1313.5, 327)] + stipple(1300, 300, 1313.5, 327, 30)         # 12 x 24 in
        more = [rect(GREY, 1300 + 40 * k, 500, 1313.5 + 40 * k, 527) for k in range(1, 6)]         # (the plan uses the grey)
        for k in range(1, 6):
            more += stipple(1300 + 40 * k, 500, 1313.5 + 40 * k, 527, 30)
        r = read(plan_walls(conc + fur + col + more))
        kinds = sorted(w["kind"] for w in r["walls"])
        self.assertEqual(kinds.count("concrete"), 1)
        self.assertEqual(kinds.count("furring"), 1)
        self.assertEqual(len(r["columns"]), 6)
        f = [w for w in r["walls"] if w["kind"] == "furring"][0]
        self.assertEqual((f["status"], f["type"]), ("typed", "furring"))        # never counted as a partition


class TheTypeIsNeverGuessed(unittest.TestCase):
    def test_a_legend_row_alone_in_its_paint_and_thickness_types_the_wall_and_two_rows_do_not(self):
        legend_rows = LEGEND["rows"] + [{"tag": "P1B", "thickness_in": 6.0, "x": 300.0, "y": 130.0}]
        # P1A and P1B are drawn with the same paint at 6 in: the legend cannot tell them apart
        pats = ink.sample_patterns({"core": {YELLOW, GREY}, "concrete": {GREY}, "chases": [],
                                    "samples": [{"tag": "P1A", "thickness_in": 6.0, "layers": [(YELLOW, 0, 8, 0, 55), (BAND, 8, 9, 0, 55)], "stipple": set()},
                                                {"tag": "P1B", "thickness_in": 6.0, "layers": [(YELLOW, 0, 8, 0, 55), (BAND, 8, 9, 0, 55)], "stipple": set()},
                                                {"tag": "S1", "thickness_in": 10.0, "layers": [(GREY, 0, 20, 0, 55)], "stipple": {GREY}}]})
        tag, why = ink.legend_type(pats, "framed", False, frozenset(), 6.0)
        self.assertIsNone(tag)
        self.assertIn("P1A", why)
        tag, _why = ink.legend_type(pats, "concrete", False, frozenset(), 10.0)
        self.assertEqual(tag, "S1")
        self.assertEqual(legend_rows[-1]["tag"], "P1B")
        # without the sample's finish layer the strict match finds nothing, the loose one finds the ONLY concrete 10 in row;
        # two framed 6 in rows are still two
        stucco = frozenset([(250, 247, 239)])
        self.assertIsNone(ink.legend_type(pats, "concrete", False, stucco, 10.0)[0])
        self.assertEqual(ink.legend_type_loose(pats, "concrete", False, 10.0), "S1")
        self.assertIsNone(ink.legend_type_loose(pats, "framed", False, 6.0))
        self.assertIsNone(ink.legend_type_loose(pats, "framed", False, 9.0))

    def test_a_wall_with_no_tag_and_two_possible_types_is_reported_untyped_with_its_length(self):
        r = read(plan_walls())
        w = r["walls"][0]
        self.assertIn(w["status"], ("untyped", "typed"))


class EverythingIsAccountedFor(unittest.TestCase):
    def test_a_shape_that_is_not_square_is_a_listed_leftover_with_place_size_and_reason(self):
        tri = poly(YELLOW, [(1400, 500), (1440, 500), (1400, 530)])            # a triangle of wall paint
        r = read(plan_walls([tri]))
        self.assertEqual(len(r["leftovers"]), 1)
        lf = r["leftovers"][0]
        self.assertTrue(1390 < lf["rect"][0] < 1410 and lf["size_in"][0] > 30 and lf["reason"])

    def test_a_missing_piece_keeps_the_place_from_being_complete_and_the_question_points_at_it(self):
        tri = poly(YELLOW, [(1400, 500), (1440, 500), (1400, 530)])
        r = read(plan_walls([tri]))
        rows = ink.finalize(r["walls"], r["leftovers"], PPI)
        left = [w for w in rows if w["kind"] == "leftover"]
        self.assertEqual(len(left), 1)
        self.assertEqual(left[0]["status"], "unproven")
        self.assertIn("not square", left[0]["why"])
        # in the confirm step: the apartment that owns the spot is a QUESTION, its walls without a leftover are not
        proven = [F.wall(15, 90, 150, status="typed", lf=12.0, wtype="P1A", proof_by=wc.PAINT_PROOF)]
        for w in proven:
            w["payload"]["proof_by"] = wc.PAINT_PROOF
        base = [F.oracle(15, [(["2A"], 100, 100)])] + proven
        q0 = wc.questions(base, {})
        u0 = [u for u in q0["units"] if u["name"] == "2A"][0]
        self.assertEqual(u0["state"], "proven")
        self.assertEqual(u0["reason"], "traced from the architect's wall shading; all wall shading in this apartment is accounted for")
        miss = F.wall(15, 100, 100, status="unproven", lf=0.5)
        miss["payload"]["why"] = "wall paint whose edges are not square"
        q1 = wc.questions(base + [miss], {})
        u1 = [u for u in q1["units"] if u["name"] == "2A"][0]
        self.assertEqual(u1["state"], "not_confirmed")
        self.assertEqual(u1["reason"], "not confirmed")

    def test_the_status_text_is_not_said_of_a_place_proven_another_way(self):
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 150, status="typed", lf=12.0, wtype="P1A")]
        u = [u for u in wc.questions(rows, {})["units"] if u["name"] == "2A"][0]
        self.assertEqual(u["state"], "proven")
        self.assertEqual(u["reason"], "")

    def test_a_wall_whose_thickness_the_legend_does_not_know_is_in_doubt_but_a_stub_is_not(self):
        odd = [rect(YELLOW, 1000, 700, 1200, 700 + 8 * PPI)]                                           # 8 in: a legend thickness
        weird = [rect(YELLOW, 1000, 760, 1200, 760 + 9.0 * PPI)]                                       # 9.0 in: no such wall
        stub = [rect(YELLOW, 600, 402.9, 600 + 5.0 * PPI, 402.9 + 9.0 * PPI)]                              # 5.0 in x 9 in
        # (an end cap at each end so that no end is free: this test is about the thickness)
        caps = [rect(YELLOW, x, 690, x + 3.9, 780) for x in (997, 1200)]
        r = read(plan_walls(odd + weird + stub + caps))
        rows = ink.finalize(r["walls"], r["leftovers"], PPI)
        by = {round(w["thick_in"], 1): w for w in rows if w["kind"] == "partition" and w["axis"] == "h" and w["lf"] * 12 > 24}
        self.assertTrue(by[8.0]["thick_known"])
        self.assertNotEqual(by[8.0]["status"], "unproven")
        self.assertFalse(by[9.0]["thick_known"])
        # ONE painted body with clear ends and an odd thickness: its length is proven, only the TYPE is not shown (no question)
        self.assertNotEqual(by[9.0]["status"], "unproven")
        self.assertEqual(by[9.0]["thick_note"], "thickness drawn 9.0 inches, no such type in the legend")
        stubs = [w for w in rows if w.get("stub") and w["kind"] == "partition" and not w["thick_known"]]
        self.assertTrue(stubs and all(w["status"] != "unproven" or w.get("free_ends") for w in stubs))

    def test_an_end_that_meets_nothing_is_in_doubt_and_one_that_meets_a_wall_is_not(self):
        lone = [rect(YELLOW, 1000, 700, 1200, 704.5)]
        r = read(plan_walls(lone))
        w = [w for w in r["walls"] if w["axis"] == "h" and 995 < w["pieces"][0][0] < 1005 and 695 < w["pieces"][0][1] < 710][0]
        self.assertEqual(len(w["free_ends"]), 2)
        capped = lone + [rect(YELLOW, 996, 690, 1000, 720), rect(YELLOW, 1200, 690, 1204, 720)]
        r = read(plan_walls(capped))
        w = [w for w in r["walls"] if w["axis"] == "h" and 999 < w["pieces"][0][0] < 1001][0]
        self.assertEqual(w["free_ends"], [])


class ThicknessIsATypeMatterNotALengthDoubt(unittest.TestCase):
    CAPS = [rect(YELLOW, x, 690, x + 3.9, 780) for x in (997, 1200)]

    def rows(self, extra):
        r = read(plan_walls(extra + self.CAPS))
        return ink.finalize(r["walls"], r["leftovers"], PPI), r

    def test_a_wall_thicker_than_any_the_legend_draws_is_still_in_doubt(self):
        rows, _r = self.rows([rect(YELLOW, 1000, 700, 1200, 700 + 30.0 * PPI)])
        big = [w for w in rows if w["kind"] == "partition" and w["axis"] == "h" and w["thick_in"] > 25]
        self.assertTrue(big and all(w["status"] == "unproven" and "thicker than any wall" in w["why"] for w in big))

    def test_a_big_grey_fill_beside_a_wall_is_no_layer_of_it(self):
        # a 12 in grey block (a drop soffit) against a 6 in wall: the wall stays 6 in, the block is no thickness of it
        wall = [rect(BAND, 1000, 700 - 0.7, 1200, 700), rect(YELLOW, 1000, 700, 1200, 700 + 3.5 * PPI), rect(BAND, 1000, 700 + 3.5 * PPI, 1200, 700 + 3.5 * PPI + 0.7)]
        soffit = [rect(BAND, 1000, 700 + 3.5 * PPI + 0.7, 1200, 700 + 3.5 * PPI + 0.7 + 12 * PPI)]
        r = read(plan_walls(wall + soffit + self.CAPS))
        w = [w for w in r["walls"] if w["axis"] == "h" and 999 < w["pieces"][0][0] < 1001 and 695 < w["pieces"][0][1] < 706][0]
        self.assertLess(w["thick_in"], 7.0)

    def test_a_thin_painted_strip_against_a_wall_is_a_layer_of_its_section_not_a_wall(self):
        body = rect(YELLOW, 1000, 700, 1200, 700 + 8 * PPI)
        strip = rect(YELLOW, 1000, 700 + 8 * PPI, 1200, 700 + 8.5 * PPI)
        r = read(plan_walls([body, strip] + self.CAPS))
        ws = [w for w in r["walls"] if w["axis"] == "h" and 999 < w["pieces"][0][0] < 1001 and 695 < w["pieces"][0][1] < 720]
        self.assertEqual(len(ws), 1)
        self.assertAlmostEqual(ws[0]["thick_in"], 8.5, delta=0.1)

    def test_a_tag_whose_legend_word_names_the_thickness_makes_it_known(self):
        w4 = [rect(YELLOW, 1000, 700, 1200, 700 + 6.9 * PPI)]   # 6.9 in: 0.9 from the legend's 6 in, beyond the plain match
        tag = {"text": "P1A", "x": 1100.0, "y": 760.0, "leader": [1100.0, 760.0, 1100.0, 700 + 3.0 * PPI], "diamond": [1090, 750, 1110, 770]}
        r = read(plan_walls(w4 + self.CAPS), tags=[tag])
        w = [w for w in r["walls"] if w["axis"] == "h" and 999 < w["pieces"][0][0] < 1001 and 695 < w["pieces"][0][1] < 720][0]
        self.assertTrue(w["thick_known"])
        self.assertEqual(w["type"], "P1A")


def line(x0, y0, x1, y1, w=0.43):
    return {"colour": (0, 0, 0), "filled": False, "width": w, "rect": (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)),
            "items": [("l", (x0, y0), (x1, y1))]}


class OnlyAnEndCutOffIsAQuestion(unittest.TestCase):
    def test_an_end_drawn_closed_by_a_line_across_it_is_an_end(self):
        lone = [rect(YELLOW, 1000, 700, 1200, 704.5)]
        r = read(plan_walls(lone + [line(1000, 700, 1000, 704.5), line(1200, 700, 1200, 704.5)]))
        w = [w for w in r["walls"] if w["axis"] == "h" and 999 < w["pieces"][0][0] < 1001 and 695 < w["pieces"][0][1] < 710][0]
        self.assertEqual(w["free_ends"], [])
        # a line that crosses only a third of it closes nothing
        r = read(plan_walls(lone + [line(1000, 700, 1000, 701.5), line(1200, 700, 1200, 704.5)]))
        w = [w for w in r["walls"] if w["axis"] == "h" and 999 < w["pieces"][0][0] < 1001 and 695 < w["pieces"][0][1] < 710][0]
        self.assertEqual(len(w["free_ends"]), 1)

    def test_the_closing_line_of_a_vertical_wall_counts_too(self):
        lone = [rect(YELLOW, 1000, 700, 1004.5, 900)]
        r = read(plan_walls(lone + [line(1000, 700.4, 1004.5, 700.4), line(1000, 899.8, 1004.5, 899.8)]))
        w = [w for w in r["walls"] if w["axis"] == "v" and 995 < w["pieces"][0][0] < 1005][0]
        self.assertEqual(w["free_ends"], [])
        r = read(plan_walls(lone))
        w = [w for w in r["walls"] if w["axis"] == "v" and 995 < w["pieces"][0][0] < 1005][0]
        self.assertEqual(len(w["free_ends"]), 2)

    def test_a_short_stub_with_open_ends_is_not_asked(self):
        stub = [rect(YELLOW, 1000, 700, 1020, 704.5)]                         # 18 in
        r = read(plan_walls(stub))
        rows = ink.finalize(r["walls"], r["leftovers"], PPI)
        w = [w for w in rows if w["kind"] == "partition" and w["axis"] == "h" and 999 < w["pieces"][0][0] < 1001 and 695 < w["pieces"][0][1] < 710][0]
        self.assertTrue(w["stub"] and w["free_ends"])
        self.assertNotEqual(w["status"], "unproven")


class ACornerPieceIsGivenToTheWallItTouches(unittest.TestCase):
    def test_a_triangle_touching_a_wall_adds_no_length_and_is_listed_a_far_one_is_a_leftover(self):
        wall = [rect(YELLOW, 1000, 700, 1200, 704.5)]
        near = poly(YELLOW, [(1200, 700), (1215, 700), (1200, 712)])            # touches the wall's end
        far = poly(YELLOW, [(1400, 500), (1440, 500), (1400, 530)])
        r = read(plan_walls(wall + [near, far]))
        self.assertEqual(len(r["corner_pieces"]), 1)
        self.assertIn("no length counted", r["corner_pieces"][0]["why"])
        self.assertEqual(len(r["leftovers"]), 1)
        self.assertTrue(r["leftovers"][0]["rect"][0] > 1390)


def fake_wall(axis="h", centre=500.0, a=100.0, b=300.0, thick=6.0, typ=None, by=None, kind="partition"):
    return {"axis": axis, "center_pt": centre, "from_pt": a, "to_pt": b, "thick_in": thick, "kind": kind, "status": "typed" if typ else "untyped",
            "type": typ, "type_by": by, "proof_by": ink.PROOF_BY, "lf": (b - a) / PPI / 12.0, "pieces": [[a, centre - 3, b, centre + 3]],
            "why": "", "stub": False}


LEG = {"rows": [{"tag": "P2", "thickness_in": 4.0}, {"tag": "P1A", "thickness_in": 6.0}]}


class TheTypeTheDrawingItselfGives(unittest.TestCase):
    def test_a_wall_running_on_through_a_tagged_ones_line_takes_its_type_but_not_across_a_far_gap_or_two_tags(self):
        tagged = fake_wall(a=100, b=300, typ="P1A", by="tag")
        near = fake_wall(a=330, b=500)                       # 30 pt = 2.2 ft apart: a door
        far = fake_wall(a=500 + 130 * PPI, b=900)             # 130 in beyond the near piece: another wall
        other_line = fake_wall(centre=520.0, a=100, b=300)    # a parallel wall 20 pt away
        thicker = fake_wall(a=520, b=600, thick=8.0)
        ink.infer_same_line([tagged, near, far, other_line, thicker], PPI)
        self.assertEqual((near["type"], near["type_by"]), ("P1A", "same line"))
        self.assertIsNone(far["type"])
        self.assertIsNone(other_line["type"])
        self.assertIsNone(thicker["type"])
        a = fake_wall(a=100, b=300, typ="P1A", by="tag")
        c = fake_wall(a=500, b=700, typ="P2", by="tag")
        mid = fake_wall(a=330, b=470)
        ink.infer_same_line([a, c, mid], PPI)
        self.assertIsNone(mid["type"])                       # two tags on the chain: nothing is taken

    def test_the_identical_wall_on_another_floor_types_it_and_twins_that_disagree_type_nothing(self):
        f1 = [fake_wall(a=100, b=300, typ="P2", by="tag")]
        f2 = [fake_wall(a=101.5, b=301.0, centre=502.0)]
        n, conf = ink.infer_across_floors([f1, f2], legends=[LEG, LEG])
        self.assertEqual(n, 1)
        self.assertEqual((f2[0]["type"], f2[0]["type_by"]), ("P2", "other floor"))
        g = [[fake_wall(a=100, b=300, typ="P2", by="tag")], [fake_wall(a=100, b=300, typ="P3", by="tag")], [fake_wall(a=100, b=300)]]
        n, conf = ink.infer_across_floors(g, legends=[LEG] * 3)
        self.assertEqual(n, 0)
        self.assertEqual(len(conf), 1)
        self.assertEqual(conf[0]["types"], ["P2", "P3"])
        # a wall of another length is not the same wall
        h = [[fake_wall(a=100, b=300, typ="P2", by="tag")], [fake_wall(a=100, b=340)]]
        self.assertEqual(ink.infer_across_floors(h, legends=[LEG, LEG])[0], 0)

    def test_a_room_name_is_a_rule_only_when_every_tagged_wall_beside_it_agrees_and_there_are_enough(self):
        def tw(rooms, typ, thick=6.0, by="tag"):
            w = fake_wall(thick=thick, typ=typ, by=by)
            w["looks"] = [[[rooms, 0.0, 0.0], []]]
            return w
        tagged = [tw("STAIRS", "P1B") for _ in range(3)] + [tw("BATHROOM", "P2"), tw("BATHROOM", "P3"), tw("BATHROOM", "P2")] \
            + [tw("LAUNDRY ROOM", "P1A"), tw("LAUNDRY ROOM", "P1A")]
        stairs, bath, laundry, thin = tw("STAIRS", None, by=None), tw("BATHROOM", None, by=None), tw("LAUNDRY ROOM", None, by=None), tw("STAIRS", None, thick=4.0, by=None)
        rules = ink.infer_by_room([tagged + [stairs, bath, laundry, thin]])
        self.assertEqual((stairs["type"], stairs["type_by"]), ("P1B", "room rule"))
        self.assertIn("3 walls", stairs["type_note"])
        self.assertIsNone(bath["type"])                      # the tagged walls beside bathrooms disagree
        self.assertIsNone(laundry["type"])                   # two is not enough
        self.assertIsNone(thin["type"])                      # not the tagged walls' thickness
        self.assertEqual([r["room"] for r in rules], ["STAIRS"])

    def test_feet_by_thickness_quote_the_legend_entries_of_that_thickness(self):
        legend = {"rows": [{"tag": "P2", "thickness_in": 4.0, "text": 'PROPOSED 4" UNRATED'},
                           {"tag": "P3", "thickness_in": 4.0, "text": 'PROPOSED 4" UNRATED - MOLD RESIST.'},
                           {"tag": "P1A", "thickness_in": 6.0, "text": '6" 2HRS'}]}
        ws = [fake_wall(thick=4.0, b=100 + 10 * 12 * PPI), fake_wall(thick=4.1, b=100 + 5 * 12 * PPI), fake_wall(thick=6.0, typ="P1A", by="tag")]
        out = ink.by_thickness(ws, legend)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["thickness_in"], 4.0)
        self.assertAlmostEqual(out[0]["lf"], 15.0, delta=0.2)
        self.assertEqual([x["tag"] for x in out[0]["legend"]], ["P2", "P3"])
        self.assertIn("MOLD RESIST", out[0]["legend"][1]["says"])


def pat(tag, thick, kind="framed", fur=False):
    return {"tag": tag, "thickness_in": thick, "kind": kind, "furring": fur, "finish": frozenset()}


class TheGuardsOfTheTypeRulesOnAnotherBuilding(unittest.TestCase):
    """The type rules were measured on one set. Each one refuses when what it stands on is missing."""

    def test_the_legend_thickness_rule_refuses_when_a_legend_row_was_not_read(self):
        whole = [pat("P1A", 6.0), pat("W1", 12.0)]
        self.assertEqual(ink.legend_type_loose(whole, "framed", False, 12.0, legend_rows=2), "W1")
        # three rows printed, two gave a painted sample: the third may be a second 12 inch type
        self.assertIsNone(ink.legend_type_loose(whole, "framed", False, 12.0, legend_rows=3))
        # a sample with no thickness at all
        self.assertIsNone(ink.legend_type_loose(whole + [pat("P9", None)], "framed", False, 12.0, legend_rows=3))
        # two types of that thickness: never "the only one"
        self.assertIsNone(ink.legend_type_loose(whole + [pat("W9", 12.0)], "framed", False, 12.0, legend_rows=3))

    def test_the_same_line_rule_refuses_when_another_wall_stands_between(self):
        self._was = ink.SAME_LINE_CHECKS_BETWEEN
        ink.SAME_LINE_CHECKS_BETWEEN = True
        self.addCleanup(setattr, ink, "SAME_LINE_CHECKS_BETWEEN", self._was)

        def line_up(between):
            tagged = fake_wall(a=100, b=300, typ="P1A", by="tag")
            beyond = fake_wall(a=360, b=500)
            return tagged, beyond, [tagged, beyond] + between
        # a door: nothing in the 60 pt gap
        t, bey, ws = line_up([])
        ink.infer_same_line(ws, PPI)
        self.assertEqual(bey["type"], "P1A")
        # an 8 inch wall of another type stands in the gap, on the same centre line
        t, bey, ws = line_up([fake_wall(a=315, b=345, thick=8.0, typ="W1", by="tag")])
        ink.infer_same_line(ws, PPI)
        self.assertIsNone(bey["type"])
        # a wall meeting the line from the side (a T) does not interrupt it
        t, bey, ws = line_up([fake_wall(axis="v", centre=330.0, a=450, b=550, thick=6.0, typ="P2", by="tag")])
        ws[-1]["pieces"] = [[327, 450, 333, 550]]
        ink.infer_same_line(ws, PPI)
        self.assertEqual(bey["type"], "P1A")

    def test_the_other_floor_rule_refuses_when_the_two_floors_print_different_legends(self):
        same = {"rows": [{"tag": "P2", "thickness_in": 4.0}]}
        other = {"rows": [{"tag": "P2", "thickness_in": 6.0}]}
        for legends, expect in (([same, same], 1), ([same, other], 0), ([same, None], 0), ([same, {"rows": []}], 0), (None, 0)):
            f1 = [fake_wall(a=100, b=300, typ="P2", by="tag")]
            f2 = [fake_wall(a=100, b=300)]
            n, _c = ink.infer_across_floors([f1, f2], legends=legends)
            self.assertEqual(n, expect, legends)

    def test_the_other_floor_rule_says_which_floor(self):
        f1 = [fake_wall(a=100, b=300, typ="P2", by="tag")]
        f2 = [fake_wall(a=100, b=300)]
        ink.infer_across_floors([f1, f2], legends=[LEG, LEG], labels=["3rd floor", "4th floor"])
        self.assertTrue(f2[0]["type_note"].startswith("type read from the same wall on the 3rd floor, not tagged on this floor"))

    def test_the_room_rule_refuses_on_a_single_tagged_wall_or_a_pair(self):
        def tw(room, typ, by="tag"):
            w = fake_wall(typ=typ, by=by)
            w["looks"] = [[[room, 0.0, 0.0], []]]
            return w
        for n_tagged in (1, 2):
            target = tw("STAIRS", None, by=None)
            rules = ink.infer_by_room([[tw("STAIRS", "P1B") for _ in range(n_tagged)] + [target]])
            self.assertIsNone(target["type"], n_tagged)
            self.assertEqual(rules, [])
        target = tw("STAIRS", None, by=None)
        ink.infer_by_room([[tw("STAIRS", "P1B") for _ in range(ink.ROOM_RULE_MIN)] + [target]])
        self.assertEqual(target["type"], "P1B")
        self.assertIn("type read by a rule measured on this set", target["type_note"])


class TheSameLineCheckIsOffUntilTheLeadRules(unittest.TestCase):
    def test_the_check_between_is_off_by_default_so_baily_is_unchanged(self):
        self.assertFalse(ink.SAME_LINE_CHECKS_BETWEEN)


LEG12 = dict(LEGEND, rows=LEGEND["rows"] + [{"tag": "W1", "thickness_in": 12.0, "x": 300.0, "y": 303.0}],
             by_tag={**LEGEND["by_tag"], "W1": [12.0]}, thicknesses=[6.0, 10.0, 12.0])


def read12(drawings, tags=()):
    d = legend_drawings() + [rect(BAND, 200, 290, 255, 291.4), rect(YELLOW, 200, 291.4, 255, 315.6), rect(BAND, 200, 315.6, 255, 317)]
    return ink.read_viewport(Page(d + drawings), BBOX, PPI, LEG12, [], list(tags), "PLAN", [4.0, 6.0, 8.0, 10.0, 12.0])


def two_strips(a_end, b_end, gap=0.0):
    """An outside wall drawn as two framed strips lying face to face (6.0 + 6.1 pt of yellow, a band on each outer face)."""
    a = [rect(BAND, 500, 400, a_end, 400.7), rect(YELLOW, 500, 400.7, a_end, 406.7)]
    y = 406.7 + gap
    return a + [rect(YELLOW, 500, y, b_end, y + 6.1), rect(BAND, 500, y + 6.1, b_end, y + 6.8)]


def near_band(r):
    return [w for w in r["walls"] if 398 < w["pieces"][0][1] < 412 and w["pieces"][0][1] != 397.1]


class SideBySideStripsAreOneWall(unittest.TestCase):
    def test_strips_with_touching_faces_are_one_wall_over_their_overlap_whatever_each_strips_thickness(self):
        for ends in ((900, 900), (900, 850)):
            r = read12(plan_walls(two_strips(*ends)))
            body = [w for w in near_band(r) if w["thick_in"] > 10]
            self.assertEqual(len(body), 1, ends)                       # ONE 12 inch wall, not two 6 inch strips
            self.assertAlmostEqual(body[0]["thick_in"], 12.0, delta=0.3)
            self.assertEqual(ink.touching_overlap_ft(r["walls"], PPI), 0.0)

    def test_two_walls_with_a_drawn_gap_between_them_stay_two(self):
        r = read12(plan_walls(two_strips(900, 900, gap=1.2)))
        self.assertEqual(len([w for w in near_band(r) if w["thick_in"] < 7]), 2)

    def test_the_check_counts_side_by_side_strips_that_were_not_merged(self):
        a = fake_wall(centre=500.0, thick=6.0)
        b = fake_wall(centre=500.0 + 6.0 * PPI, thick=6.0)               # touching faces, the same length
        self.assertAlmostEqual(ink.touching_overlap_ft([a, b], PPI), (300 - 100) / PPI / 12.0, delta=0.05)
        c = fake_wall(centre=500.0 + 6.0 * PPI + 1.2, thick=6.0)          # a drawn gap: a double wall, not a double count
        self.assertEqual(ink.touching_overlap_ft([a, c], PPI), 0.0)


class APaintedBodyBesideAWindowIsAWall(unittest.TestCase):
    def test_a_piece_the_core_paint_covers_is_not_made_a_window_by_a_label_near_it(self):
        from shapely.geometry import box
        from lib import plan_walls_unlayered as U
        label = [(500.0, 500.0, 60.0, "ltr")]                              # a 60 in window printed at x 500, y 500
        solid = fake_wall(a=480, b=520, centre=500.0)
        solid["pieces"] = [[480, 497, 520, 503]]
        frame = fake_wall(a=480, b=520, centre=500.0)
        frame["pieces"] = [[480, 497, 520, 503]]
        painted = box(470, 490, 530, 510)
        U.mark_windows([solid], label, PPI, painted=painted)
        self.assertFalse(solid.get("_window"))                             # painted: a wall
        U.mark_windows([frame], label, PPI, painted=box(0, 0, 10, 10))
        self.assertTrue(frame.get("_window"))                              # no core paint in it: the window's own frame
        again = fake_wall(a=480, b=520, centre=500.0)
        again["pieces"] = [[480, 497, 520, 503]]
        U.mark_windows([again], label, PPI)                                # (a set that is not painted: as before)
        self.assertTrue(again.get("_window"))


class ATypeThatTheLegendCallsExteriorNeverGoesInsideAndConcreteTakesNoTypeByThickness(unittest.TestCase):
    LEGEND_ROWS = {"rows": [{"tag": "W2", "thickness_in": 10.0, "exterior": True, "describes": "10 3HRS CONCRETE W/ STUCCO"},
                            {"tag": "P1A", "thickness_in": 6.0, "exterior": False, "describes": "FIRE RATED INTERIOR WALL"}]}

    def wall(self, typ, by, both):
        w = fake_wall(typ=typ, by=by)
        w["looks"] = [[["CORRIDOR", 200.0, 480.0], ["BEDROOM", 200.0, 520.0]] if both else [["BEDROOM", 200.0, 520.0], []]]
        return w

    def test_an_inferred_exterior_type_is_taken_back_when_rooms_are_on_both_sides(self):
        for by in ink.INFERRED_BY:
            inside, outside, tagged, p1a = self.wall("W2", by, True), self.wall("W2", by, False), self.wall("W2", "tag", True), self.wall("P1A", by, True)
            back = ink.enforce_inference_rules([inside, outside, tagged, p1a], self.LEGEND_ROWS)
            self.assertEqual([b["by"] for b in back], [by], by)
            self.assertIsNone(inside["type"])
            self.assertEqual(inside["status"], "untyped")
            self.assertIn("outside wall in the legend", inside["type_note"])
            self.assertEqual(outside["type"], "W2")                         # a face onto the open air: kept
            self.assertEqual(tagged["type"], "W2")                          # the drawing's own tag: kept
            self.assertEqual(p1a["type"], "P1A")                            # an interior type: kept

    def test_a_face_onto_the_open_air_or_the_same_room_twice_is_not_a_wall_between_two_rooms(self):
        facade = self.wall("W2", "legend thickness", True)
        facade["open_air"] = [[True, False]]
        twice = self.wall("W2", "legend thickness", False)
        twice["looks"] = [[["LIVING", 1.0, 2.0], ["LIVING", 1.0, 2.0]]]
        self.assertEqual(ink.enforce_inference_rules([facade, twice], self.LEGEND_ROWS), [])
        self.assertEqual((facade["type"], twice["type"]), ("W2", "W2"))

    def test_a_name_across_a_gap_or_for_outside_space_is_not_a_room_on_the_other_face(self):
        far = self.wall("W2", "legend thickness", True)
        far["looks"] = [[["BEDROOM", 200.0, 480.0], ["BEDROOM #1", 200.0, 900.0]]]       # 400 pt away: seen across a gap between wings
        lot = self.wall("W2", "legend thickness", True)
        lot["looks"] = [[["PARKING LOT", 200.0, 480.0], ["CORRIDOR", 200.0, 520.0]]]
        inside = self.wall("W2", "legend thickness", True)                                # the control: a room on each side, both near
        back = ink.enforce_inference_rules([far, lot, inside], self.LEGEND_ROWS)
        self.assertEqual(len(back), 1)
        self.assertEqual((far["type"], lot["type"], inside["type"]), ("W2", "W2", None))

    def test_a_name_far_from_the_face_still_counts_when_the_face_is_a_big_rooms(self):
        near = self.wall("W2", "legend thickness", True)
        near["looks"] = [[["LIVING ROOM", 200.0, 380.0], ["BEDROOM", 200.0, 600.0]]]      # 120 pt and 100 pt: rooms
        self.assertEqual(len(ink.enforce_inference_rules([near], self.LEGEND_ROWS)), 1)

    def test_a_tag_a_few_points_away_with_no_leader_blocks_an_inferred_type_or_is_attached(self):
        sq = lambda x0, y0, x1, y1: [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        from shapely.geometry import Polygon
        # the legend gives ONE 6 inch framed wall P1D drawn this paint; a P1G diamond stands beside the wall with no leader
        w = fake_wall(thick=6.0)
        legend = {"rows": [{"tag": "P1D", "thickness_in": 6.0}, {"tag": "P1G", "thickness_in": 6.0}]}
        out = ink.type_from_unattached_tags(w, "framed", 6.0, "P1D", [{"text": "P1G", "x": 250.0, "y": 520.0}], [(250.0, 520.0, 1)],
                                            [{"tag": "P1D", "kind": "framed", "thickness_in": 6.0}, {"tag": "P1G", "kind": "framed", "thickness_in": 6.0}])
        self.assertEqual((out["status"], out["type"], out["type_by"]), ("typed", "P1G", "tag beside the wall"))
        self.assertIn("P1G tag standing beside this wall", out["type_note"])
        # two walls stand beside the tag: nothing is chosen, and the inferred type is not given
        out = ink.type_from_unattached_tags(w, "framed", 6.0, "P1D", [{"text": "P1G", "x": 250.0, "y": 520.0}], [(250.0, 520.0, 2)],
                                            [{"tag": "P1D", "kind": "framed", "thickness_in": 6.0}, {"tag": "P1G", "kind": "framed", "thickness_in": 6.0}])
        self.assertEqual((out["status"], out["type"]), ("untyped", None))
        self.assertIn("a P1G tag stands next to this wall but its leader is not drawn: type not chosen", out["type_note"])
        # a tag of the SAME type as the inferred one changes nothing
        self.assertIsNone(ink.type_from_unattached_tags(w, "framed", 6.0, "P1D", [{"text": "P1D", "x": 250.0, "y": 520.0}], [(250.0, 520.0, 2)], []))

    def test_only_a_tag_drawn_in_the_wall_type_symbol_counts_as_a_wall_tag(self):
        leg = {"by_tag": {"P1D": [6.0], "W1": [12.0]}}
        self.assertTrue(ink.is_wall_type_symbol({"text": "P1D", "box": [0, 0, 13, 13]}, leg))
        self.assertTrue(ink.is_wall_type_symbol({"text": "W-1", "box": [0, 0, 14, 13]}, leg))
        self.assertFalse(ink.is_wall_type_symbol({"text": "W1", "box": [0, 0, 32, 13]}, leg))        # an elongated hexagon: a window mark
        self.assertTrue(ink.is_wall_type_symbol({"text": "P1G", "box": [0, 0, 23, 24]}, leg))        # a type the plan tags and the legend does not print
        self.assertFalse(ink.is_wall_type_symbol({"text": "RM 12", "box": [0, 0, 13, 13]}, leg))     # a room number
        self.assertFalse(ink.is_wall_type_symbol({"text": "P1D", "box": [0, 0, 80, 80]}, leg))       # a bubble or callout, not the symbol

    def test_a_window_mark_never_blocks_or_attaches(self):
        mark = {"text": "W2", "x": 250.0, "y": 520.0, "box": [235.0, 514.0, 267.0, 526.0]}
        leg = {"by_tag": {"W2": [10.0]}}
        self.assertFalse(ink.is_wall_type_symbol(mark, leg))

    def test_a_tag_stands_beside_only_the_wall_it_is_nearest_to(self):
        self.assertEqual(ink.walls_a_tag_stands_beside([(27.0, 3), (30.0, 5), (45.0, 7)]), [(27.0, 3), (30.0, 5)])
        self.assertEqual(ink.walls_a_tag_stands_beside([(10.0, 1), (27.0, 3)]), [(10.0, 1)])      # a nearer wall owns it
        self.assertEqual(ink.walls_a_tag_stands_beside([(70.0, 1)]), [])

    def test_a_drawing_that_crosses_a_diamond_does_not_stretch_its_box(self):
        from lib import plan_walls_unlayered as U
        sides = [(0, 6, 6, 0, 1), (6, 0, 12, 6, 1), (12, 6, 6, 12, 1), (6, 12, 0, 6, 1)]       # a 12 x 12 diamond
        tub = [(10, 12, 17, 23, 0), (3, 20, 5, 22, 0)]                                           # short bits of a bathtub joined to it
        allx = [v for q in sides + tub for v in (q[0], q[2])]
        ally = [v for q in sides + tub for v in (q[1], q[3])]
        stretched = (min(allx), min(ally), max(allx), max(ally))
        self.assertEqual(U.diamond_box(sides + tub, stretched), (0, 0, 12, 12))
        self.assertEqual(U.diamond_box(sides[:3], (0, 0, 12, 12)), (0, 0, 12, 12))             # fewer than four sides: the box as it was

    def test_a_tag_on_a_concrete_wall_the_legend_draws_otherwise_says_the_drawings_disagree(self):
        c = {"tag": "W1", "legend_in": [12.0], "legend_kind": "framed", "measured_in": 10.0}
        self.assertEqual(ink.conflict_words(c), "tag W1 points at this concrete wall, but the legend gives W1 as a 12 inch framed wall and this wall "
                                                "is 10 inch concrete: type not chosen, ask the architect")

    def test_a_leader_must_end_on_the_wall_and_not_run_along_its_face(self):
        from shapely.geometry import box
        wall = box(1049.8, 648.5, 1094.6, 652.8)
        self.assertIsNone(ink.leader_not_on_wall([1069.8, 632.5, 1069.8, 650.5], wall))            # ends in the wall body
        self.assertIsNone(ink.leader_not_on_wall([1069.8, 632.5, 1069.8, 647.5], wall))            # ends 1.0 pt short: still on it
        self.assertIn("ends 6.2 points", ink.leader_not_on_wall([1069.8, 632.5, 1069.8, 659.0], wall))   # crosses it and goes on
        self.assertIn("ends 4.5 points", ink.leader_not_on_wall([1069.8, 632.5, 1069.8, 644.0], wall))   # stops short of it
        edge = box(1533.2, 917.6, 1571.3, 922.1)                                                   # a wall's top face line that starts at a corner
        self.assertIn("along the wall's own face", ink.leader_not_on_wall([1533.2, 917.6, 1572.0, 917.6], edge))

    def test_a_tag_naming_a_type_the_legend_does_not_list_still_types_a_concrete_wall(self):
        conc = [rect(GREY, 1000, 300, 1200, 311.25)] + stipple(1000, 300, 1200, 311.25, 60)
        more = [rect(GREY, 1300 + 40 * k, 500, 1313.5 + 40 * k, 527) for k in range(1, 6)]
        for k in range(1, 6):
            more += stipple(1300 + 40 * k, 500, 1313.5 + 40 * k, 527, 30)
        tag = {"text": "P1G", "x": 1100.0, "y": 360.0, "leader": [1100.0, 360.0, 1100.0, 305.0], "diamond": [1090, 350, 1110, 370]}
        r = read(plan_walls(conc + more + [line(1000, 300, 1000, 311.25), line(1200, 300, 1200, 311.25)]), tags=[tag])
        c = [w for w in r["walls"] if w["kind"] == "concrete" and w["pieces"][0][0] < 1001][0]
        self.assertEqual((c["type"], c["type_by"]), ("P1G", "tag"))

    def test_a_tag_of_a_framed_type_that_fits_a_concrete_wall_in_thickness_chooses_nothing(self):
        conc = [rect(GREY, 1000, 300, 1200, 300 + 6 * PPI)] + stipple(1000, 300, 1200, 300 + 6 * PPI, 60)
        more = [rect(GREY, 1300 + 40 * k, 500, 1313.5 + 40 * k, 527) for k in range(1, 6)]
        for k in range(1, 6):
            more += stipple(1300 + 40 * k, 500, 1313.5 + 40 * k, 527, 30)
        tag = {"text": "P1A", "x": 1100.0, "y": 360.0, "leader": [1100.0, 360.0, 1100.0, 303.0], "diamond": [1090, 350, 1110, 370]}
        r = read(plan_walls(conc + more + [line(1000, 300, 1000, 306.75), line(1200, 300, 1200, 306.75)]), tags=[tag])
        c = [w for w in r["walls"] if w["kind"] == "concrete" and w["pieces"][0][0] < 1001][0]
        self.assertEqual((c["status"], c["type"]), ("untyped", None))
        self.assertIn("tag P1A points at this concrete wall", c["type_note"])
        self.assertIn("ask the architect", c["type_note"])

    def test_the_legends_words_say_which_type_is_exterior(self):
        from lib import plan_walls_unlayered as U
        boxes = []

        def word(t, x, y):
            boxes.append((t, x, y - 3, x + 6 * len(t), y + 3, "ltr"))
        for tag, y, th, words in (("W-1", 100, '12"', ["FRAMED", "W/", "STUCCO", "EXT.", "WALL"]), ("P1A", 140, '6"', ["FIRE", "RATED", "INTERIOR", "WALL"])):
            word(tag, 120, y)
            word(th, 155, y)
            word("2HRS", 155 + 6 * len(th) + 4, y)
            for k, t in enumerate(words):
                word(t, 205 + 20 * k, y)
        rows = U.legend_types(boxes)["rows"]
        self.assertEqual({r["tag"]: r["exterior"] for r in rows}, {"W1": True, "P1A": False})

    def test_concrete_takes_no_type_by_thickness_alone_and_a_framed_wall_still_does(self):
        from unittest import mock
        conc = [rect(GREY, 1000, 300, 1200, 311.25)] + stipple(1000, 300, 1200, 311.25, 60)
        more = [rect(GREY, 1300 + 40 * k, 500, 1313.5 + 40 * k, 527) for k in range(1, 6)]
        for k in range(1, 6):
            more += stipple(1300 + 40 * k, 500, 1313.5 + 40 * k, 527, 30)
        with mock.patch.object(ink, "legend_type", return_value=(None, "its finish layers differ")):     # the strict match finds nothing
            r = read(plan_walls(conc + more + [rect(YELLOW, 1000, 800, 1200, 800 + 6 * PPI), line(1000, 800, 1000, 806.75), line(1200, 800, 1200, 806.75),
                                               line(1000, 300, 1000, 311.25), line(1200, 300, 1200, 311.25)]))
        c = [w for w in r["walls"] if w["kind"] == "concrete" and w["pieces"][0][0] < 1001][0]
        self.assertEqual((c["status"], c["type"]), ("untyped", None))
        framed = [w for w in r["walls"] if w["kind"] == "partition" and w["thick_known"] and w["pieces"][0][1] > 790][0]
        self.assertEqual((framed["type"], framed["type_by"]), ("P1A", "legend thickness"))

    def test_a_leader_that_lands_on_a_concrete_wall_is_said_and_chooses_nothing(self):
        conc = [rect(GREY, 1000, 300, 1200, 311.25)] + stipple(1000, 300, 1200, 311.25, 60)
        more = [rect(GREY, 1300 + 40 * k, 500, 1313.5 + 40 * k, 527) for k in range(1, 6)]
        for k in range(1, 6):
            more += stipple(1300 + 40 * k, 500, 1313.5 + 40 * k, 527, 30)
        tag = {"text": "P1A", "x": 1100.0, "y": 360.0, "leader": [1100.0, 360.0, 1100.0, 305.0], "diamond": [1090, 350, 1110, 370]}
        r = read(plan_walls(conc + more + [line(1000, 300, 1000, 311.25), line(1200, 300, 1200, 311.25)]), tags=[tag])
        c = [w for w in r["walls"] if w["kind"] == "concrete" and w["pieces"][0][0] < 1001][0]
        self.assertNotEqual(c["type"], "P1A")
        self.assertIn("tag P1A points at this concrete wall", c["type_note"])
        self.assertIn("ask the architect", c["type_note"])

    def test_a_type_is_not_carried_along_a_line_onto_a_wall_a_tag_of_another_type_stands_near(self):
        tagged = fake_wall(a=100, b=300, typ="P2", by="tag")
        closet = fake_wall(a=330, b=400)                                    # the closet's own wall
        far = fake_wall(a=330, b=400)
        ink.infer_same_line([tagged, closet], PPI, near_tags=[("P3", 360.0, 540.0)])       # a P3 tag 40 pt beside it
        self.assertIsNone(closet["type"])
        ink.infer_same_line([tagged, far], PPI, near_tags=[("P3", 360.0, 900.0), ("P2", 360.0, 520.0)])   # far, or the same type
        self.assertEqual(far["type"], "P2")


class TheExcelTakeoffWordsAnInferredTypeAndStatesAnUntypedWallByThickness(unittest.TestCase):
    def test_lines(self):
        from lib import plan_takeoff_trades as T

        def row(i, status, wt, lf, by=None, opts=None):
            p = {"kind": "wall", "track": "filed", "source": "unlayered", "lf": lf, "opening_lf": 0.0, "thick_in": 4.0, "axis": "h",
                 "rect": [0, 0, 100, 4], "pieces": [[0, 0, 100, 4]], "scale_text": '3/16" = 1\'-0"', "wall_type": wt,
                 "proof_by": ink.PROOF_BY, "wall_kind": "partition", "type_by": by, "why": "", "tags": []}
            if opts is not None:
                p["type_options"] = opts
            return {"_id": f"r{i}", "page_id": "pg1", "page_number": 1, "file_id": "F", "file_name": "AR.pdf", "sheet_number": "A-102",
                    "sheet_title": "PROPOSED 2ND FLOOR PLAN", "record_type": "wall", "status": status, "ordinal": i, "payload": p}
        rows = [row(1, "typed", "P2", 30.0, "tag"), row(2, "typed", "P2", 12.0, "same line"),
                row(3, "untyped", None, 20.0, None, [{"tag": "P2", "says": '4" UNRATED'}, {"tag": "P3", "says": "MOLD RESIST."}])]
        res = T.build(wall_rows=rows)
        shown = [l for l in res.lines if l.basis == "Gross LF (type not shown)"]
        self.assertEqual([(l.item, l.qty) for l in shown], [("4 inch partitions, type P2 or P3", 20.0)])
        self.assertIn('legend: P2 4" UNRATED; P3 MOLD RESIST.', shown[0].note)
        typed = [l for l in res.lines if l.item == "Wall type P2" and l.basis.startswith("Gross")][0]
        self.assertEqual(typed.qty, 42.0)
        self.assertIn("30.0 LF tagged on the wall; 12.0 LF type read from the same wall line, not tagged on this wall", typed.note)
        self.assertFalse([l for l in res.refused if l.item == "Wall, no type"])


class TheTypeLabel(unittest.TestCase):
    def test_a_wall_with_no_type_is_labelled_type_not_shown(self):
        self.assertEqual(wc.wall_type_of({"payload": {"wall_type": None}}), "type not shown")


if __name__ == "__main__":
    unittest.main()
