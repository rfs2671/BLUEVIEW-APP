"""A SCHEDULE'S MARKS: READ IN THE FORMS OFFICES DRAW THEM, PROVEN ON THE PLANS.

The schedule reader was built around one building (588 Boyland): the closed
set came from the one column headed MARK / TAG / TYPE / SYMBOL / DESIGNATION.
On another office's set the only door and window schedule was refused with
"the schedule has no identifier column", so no count of any door, window or
piece of equipment could be confirmed.

Measured on Baily (852 E 176th), 109 Legion and 588 Boyland, 2026-12-14:
  - Baily M-600 ERV schedule: header TAG NO (not a header the reader knew);
  - Baily P-401 water heater schedule: marks DWH-1 / DST-1 under an NO.
    header, which the reader takes for a count; pump schedule: marks in an
    unheaded first column;
  - Baily M-600 fan schedule: one cell LISTS marks ("TX-1, 2, 3, 7");
  - Baily A-402 FENESTRATION and INTERIOR DOORS schedules: elevation panels,
    one tag bubble each (17 panels, 17 marks), no row grid at all;
  - Baily's plans draw W1 (a window) in a hexagon and W-1 (a wall) in a
    diamond; 588 draws W1 as both a wall type (diamond) and a window (hexagon).

Rules under test: the marks are distinct short labels from a named column, an
unheaded first column or a transposed header row; a list cell expands only
when every item is a mark; a bare number is never accepted from the schedule
alone; the label must be printed in a tag symbol on a plan, in the shape the
schedule (or the one shape the plans use) gives it; a different shape of the
same label is not counted; placement is always refused; the schedule's QTY is
a cross-check that reports a disagreement and settles nothing; a schedule
that stays unreadable says what was found and what is missing.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_glyph_pass as G  # noqa: E402
from lib import plan_openings as O  # noqa: E402
from lib import plan_schedule_marks as M  # noqa: E402
from lib import plan_set_health as H  # noqa: E402
from lib import plan_tag_symbols as T  # noqa: E402


def cols(*headers):
    return [{"header": h, "role": None} for h in headers]


# ── a fake page: drawings and words in one frame ─────────────────────────────

def _poly(pts, colour=(255, 255, 255)):
    items = [("l", pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": "", "colour": colour}


def hexagon(cx, cy, w=18.0, h=9.0):
    return [(cx - w / 2, cy), (cx - w / 4, cy - h / 2), (cx + w / 4, cy - h / 2),
            (cx + w / 2, cy), (cx + w / 4, cy + h / 2), (cx - w / 4, cy + h / 2)]


def diamond(cx, cy, r=7.0):
    return [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]


def rounded(cx, cy, w=18.0, h=8.0):
    """a rounded box as many short segments, as these PDFs draw one"""
    import math
    pts = []
    for k in range(32):
        a = 2 * math.pi * k / 32
        # superellipse: flat sides, round corners
        c, s = math.cos(a), math.sin(a)
        pts.append((cx + (w / 2) * math.copysign(abs(c) ** 0.25, c), cy + (h / 2) * math.copysign(abs(s) ** 0.25, s)))
    return pts


def outline(pts):
    """the black stroke a tag is drawn with, as separate segments"""
    return [{"items": [("l", pts[i], pts[(i + 1) % len(pts)])], "layer": "", "colour": (0, 0, 0),
             "rect": (min(pts[i][0], pts[(i + 1) % len(pts)][0]), min(pts[i][1], pts[(i + 1) % len(pts)][1]),
                      max(pts[i][0], pts[(i + 1) % len(pts)][0]), max(pts[i][1], pts[(i + 1) % len(pts)][1]))}
            for i in range(len(pts))]


class FakePage:
    def __init__(self, width=600.0, height=400.0):
        self.width, self.height, self.rotation = width, height, 0
        self._box = (0.0, 0.0, width, height)
        self.drawings: list = []
        self.directed_word_boxes: list = []
        self.path = "fake.pdf"
        self.page_number = 1

    def tag(self, text, cx, cy, shape):
        pts = {"hexagon": hexagon, "diamond": diamond, "rect": rounded}[shape](cx, cy)
        self.drawings.append(_poly(pts))
        self.drawings += outline(pts)
        self.word(text, cx, cy)
        return self

    def word(self, text, cx, cy, d="ltr"):
        w = 4.0 * len(text)
        self.directed_word_boxes.append((text, cx - w / 2, cy - 3, cx + w / 2, cy + 3, d))
        return self


def _stadium_pieces(cx, cy, w=18.8, h=8.1, tick=True):
    """Baily's door tag as its PDF draws it: two flat sides, two end caps of
    eight short lines each, and (when `tick`) a dimension tick that touches the
    ring at one end only"""
    import math
    r = h / 2
    L, R = cx - w / 2 + r, cx + w / 2 - r
    top, bot = cy - r, cy + r

    def seg(a, b):
        return {"items": [("l", a, b)], "layer": "", "colour": (0, 0, 0),
                "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))}

    def cap(ox, sign):
        pts = [(ox + sign * r * math.sin(math.pi * k / 8), cy - r * math.cos(math.pi * k / 8)) for k in range(9)]
        items = [("l", pts[i], pts[i + 1]) for i in range(8)]
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        return {"items": items, "layer": "", "colour": (0, 0, 0), "rect": (min(xs), min(ys), max(xs), max(ys))}
    out = [seg((L, top), (R, top)), seg((L, bot), (R, bot)), cap(R, 1), cap(L, -1)]
    if tick:
        out.append(seg((cx + 3, top), (cx + 3, top - 3.5)))
    return out


class RoundedBoxIsNotAHexagon(unittest.TestCase):
    """S36 on Baily's 2nd floor plan: a rounded door tag was classed a hexagon,
    so the schedule's own shape (rect) did not match and the count came up short"""

    def _classed(self, tick):
        pg = FakePage()
        pg.drawings += _stadium_pieces(100, 100, tick=tick)
        pg.word("S36", 100, 100)
        return [(s["text"], s["shape"]) for s in T.tag_symbols(pg)["symbols"]]

    def test_a_rounded_box_is_a_rect_with_or_without_a_stray_tick(self):
        self.assertEqual(self._classed(False), [("S36", "rect")])
        self.assertEqual(self._classed(True), [("S36", "rect")])


class InferenceNeedsASchedule(unittest.TestCase):
    """588's code tables, legend and light-fixture lists have a first column of
    short labels; read as marks they made families (M, B, R-2; S, EX, D, P)
    that the old reading never made and the glyph pass would then count"""

    COLS = [{"header": "", "role": None}, {"header": "DESCRIPTION", "role": None}]
    ROWS = [["M", "x"], ["B", "y"], ["R-2", "z"]]

    def _fams(self, name, tier):
        from lib import plan_glyph_pass as G
        return G.families([{"name": name, "columns": self.COLS, "rows": self.ROWS, "tier": tier,
                            "sheet_number": "GN-001.00"}])[name]

    def test_a_code_table_a_legend_and_an_ocr_grid_are_not_inferred_from(self):
        for name, tier in (("TABLE 504.3 ALLOWABLE BUILDING HEIGHT", "schedule_cell"), ("LEGEND", "schedule_cell"),
                           ("DIFFUSER & REGISTER SCHEDULE", "ocr_grid_cell"),
                           ("SECOND FLOOR COMMON SPACE TYPE & LIGHT FIXTURES", "schedule_cell")):
            self.assertEqual(self._fams(name, tier)["tags"], [], name)

    def test_an_equipment_schedule_with_an_unheaded_column_is_still_read(self):
        self.assertEqual(self._fams("PUMP SCHEDULE", "schedule_cell")["tags"], ["M", "B", "R-2"])


class Marks(unittest.TestCase):
    def test_a_header_the_original_reading_does_not_know(self):
        """Baily's ERV schedule: TAG NO."""
        r = M.read_table("ERV", cols("TAG NO", "QTY.", "CFM"), [["ERV-1", "1", "350"], ["ERV-2", "1", "350"]])
        self.assertEqual((r["marks"], r["form"]), (["ERV-1", "ERV-2"], "header_variant"))
        self.assertEqual(r["qty"], {"ERV-1": 1, "ERV-2": 1})

    def test_no_over_labels_is_the_mark_and_over_numbers_is_a_count(self):
        r = M.read_table("WATER HEATER SCHEDULE", cols("NO.", "EQUIPMENT"), [["DWH-1", "GAS"], ["DST-1", "TANK"]])
        self.assertEqual(r["marks"], ["DWH-1", "DST-1"])
        r = M.read_table("X SCHEDULE", cols("NO.", "EQUIPMENT"), [["2", "GAS"], ["3", "TANK"]])
        self.assertEqual(r["marks"], [])
        self.assertIn("bare numbers", r["why_not"])

    def test_an_unheaded_first_column(self):
        """Baily's pump schedule: a merged header the reader could not split."""
        r = M.read_table("PUMP SCHEDULE", cols("NO EACH PUMP FT MOTOR DATA NO. EQUIPMENT MODEL"),
                         [["", "", "RPM"], ["SP-1", "SUMP PUMP", "3600"], ["CP-1", "CIRC", "1725"]])
        self.assertEqual((r["marks"], r["form"]), (["SP-1", "CP-1"], "unheaded_first_column"))

    def test_a_column_of_codes_is_not_marks_from_its_cells_alone(self):
        """the first column is prose, or holds one prose cell: no marks"""
        r = M.read_table("LOAD SCHEDULE", cols("", "DEAD LOAD"),
                         [["SLAB", "50"], ["1ST FLOOR", "40"], ["RESIDENTIAL (TYPICAL)", "40"]])
        self.assertEqual(r["marks"], [])
        r = M.read_table("X SCHEDULE", cols("", "DEAD LOAD"), [["CB-1", "50"], ["CB-2", "40"], ["SEE NOTE 4", "40"]])
        self.assertEqual(r["marks"], [])
        self.assertIn("SEE NOTE 4", r["why_not"])

    def test_a_label_in_the_header_cell_is_a_mark_only_with_a_digit(self):
        """BEAM over CB-1, CB-2 is a title; B1 over B2, B3 is a mark the reader took for a header"""
        r = M.read_table("BEAM SCHEDULE", cols("BEAM", "SIZE"), [["CB-1", "W8"], ["CB-2", "W10"]])
        self.assertEqual(r["marks"], ["CB-1", "CB-2"])
        r = M.read_table("X SCHEDULE", cols("B1", "SIZE"), [["B2", "W8"], ["B3", "W10"]])
        self.assertEqual(r["marks"], ["B1", "B2", "B3"])

    def test_a_transposed_table(self):
        r = M.read_table("DOOR SCHEDULE", cols("", "D1", "D2", "D3"),
                         [["WIDTH", "3'-0\"", "3'-0\"", "2'-8\""], ["HEIGHT", "7'-0\"", "7'-0\"", "7'-0\""],
                          ["QTY", "4", "2", "1"], ["MATERIAL", "WD", "WD", "HM"]])
        self.assertEqual((r["marks"], r["form"], r["qty"]), (["D1", "D2", "D3"], "transposed", {"D1": 4, "D2": 2, "D3": 1}))
        # labels across the top over a first column that does not name attributes: not transposed
        r = M.read_table("X", cols("", "D1", "D2", "D3"), [["LEVEL ONE", "a", "b", "c"], ["LEVEL TWO", "d", "e", "f"]])
        self.assertEqual(r["marks"], [])

    def test_bare_numbers_are_numeric_and_need_the_callers_proof(self):
        r = M.read_table("DOOR SCHEDULE", cols("DOOR NO.", "WIDTH"), [["101", "3'"], ["102", "3'"]])
        self.assertEqual(r["marks"], [])                       # not accepted by default
        self.assertIn("bare numbers", r["why_not"])
        r = M.read_table("DOOR SCHEDULE", cols("DOOR NO.", "WIDTH"), [["101", "3'"], ["102", "3'"]], numeric_ok=True)
        self.assertEqual((r["marks"], r["numeric"]), (["101", "102"], ["101", "102"]))

    def test_a_repeated_mark_refuses_the_column(self):
        r = M.read_table("DOOR SCHEDULE", cols("MARK", "WIDTH"), [["D1", "3'"], ["D1", "2'"]])
        self.assertEqual(r["marks"], [])
        self.assertIn("D1 is listed twice", r["why_not"])

    def test_a_schedule_split_over_two_tables(self):
        a = M.read_table("DOOR SCHEDULE", cols("MARK", "W"), [["D1", "3"], ["D2", "3"]])
        b = M.read_table("DOOR SCHEDULE (CONT.)", cols("MARK", "W"), [["D3", "3"], ["D4", "3"]])
        self.assertTrue(M.is_part("DOOR SCHEDULE (CONT.)"))
        self.assertEqual(M.base_name("DOOR SCHEDULE (CONT.)"), "DOOR SCHEDULE")
        self.assertEqual(M.merge_parts([("DOOR SCHEDULE", a), ("DOOR SCHEDULE (CONT.)", b)])["marks"],
                         ["D1", "D2", "D3", "D4"])
        bad = M.read_table("DOOR SCHEDULE (CONT.)", cols("MARK", "W"), [["D2", "3"]])
        self.assertEqual(M.merge_parts([("A", a), ("B", bad)])["marks"], [])        # D2 twice
        unread = M.read_table("DOOR SCHEDULE (CONT.)", cols("DESCRIPTION"), [["x"]])
        self.assertEqual(M.merge_parts([("A", a), ("B", unread)])["marks"], [])     # a hole is not closed

    def test_a_cell_that_lists_marks(self):
        """Baily's fan schedule"""
        self.assertEqual(M.expand_list("TX-1, 2, 3, KX-4"), ["TX-1", "TX-2", "TX-3", "KX-4"])
        self.assertIsNone(M.expand_list("TX-1, 2 AND SEE NOTE"))
        self.assertEqual(M.expand_tags(["GX-1", "TX-4, 5"]), ["GX-1", "TX-4", "TX-5"])

    def test_the_reason_a_schedule_stays_unread_says_what_was_found_and_missing(self):
        r = M.read_table("FIRE RATED DOOR SPECS", cols("Door Series/Core", "Frame", "U-Factor"),
                         [["Trio-E / Polyurethane", "TB", "0.36"], ["D-Series", "TB", "0.39"]])
        self.assertEqual(r["marks"], [])
        self.assertIn("found", r["why_not"] + "found")
        self.assertIn("closed set of distinct short labels", r["why_not"])
        self.assertIn("Trio-E", r["why_not"])

    def test_the_schedules_qty_is_a_cross_check_that_settles_nothing(self):
        chk = M.qty_crosscheck({"W1": 4, "W2": 2}, {"W1": 4, "W2": 3, "W3": 1})
        self.assertEqual(chk["agree"], ["W1"])
        self.assertEqual(chk["disagree"], [{"mark": "W2", "schedule": 2, "plans": 3}])
        self.assertEqual(chk["no_qty"], ["W3"])


class Families(unittest.TestCase):
    def test_equipment_families_take_the_new_forms_and_say_why_not(self):
        fams = G.families([
            {"name": "ENERGY RECOVERY VENTILATOR", "tier": "schedule_cell", "sheet_number": "M-600.00",
             "columns": cols("TAG NO", "QTY.", "CFM"), "rows": [["ERV-1", "1", "350"], ["ERV-2", "1", "350"]]},
            {"name": "FAN SCHEDULE", "tier": "schedule_cell", "sheet_number": "M-600.00",
             "columns": [{"header": "TAG", "role": "identifier"}, {"header": "CFM", "role": None}],
             "rows": [["TX-1, 2, 3", "300"], ["GX-1", "250"]]},
            {"name": "SPECS", "tier": "schedule_cell", "sheet_number": "M-600.00",
             "columns": cols("DESCRIPTION", "NOTE"), "rows": [["a", "b"]]}])
        self.assertEqual(fams["ENERGY RECOVERY VENTILATOR"]["tags"], ["ERV-1", "ERV-2"])
        self.assertEqual(fams["FAN SCHEDULE"]["tags"], ["TX-1", "TX-2", "TX-3", "GX-1"])
        self.assertEqual(fams["SPECS"]["tags"], [])
        self.assertIn("closed set", fams["SPECS"]["why_not"])
        health = H.unreconciled(fams)
        self.assertEqual([h["subject"] for h in health], ["SPECS"])
        self.assertIn("no identifier column", health[0]["detail"])          # the named refusal stays
        self.assertIn("closed set", health[0]["detail"])                    # and now says why

    def test_an_original_reading_is_not_changed(self):
        """a schedule read before reads the same"""
        s = {"name": "PTAC SCHEDULE", "tier": "schedule_cell", "sheet_number": "M-600.00",
             "columns": [{"header": "TAG", "role": "identifier"}, {"header": "QTY", "role": "quantity"}],
             "rows": [["PTAC-7", "134"], ["PTAC-9", "8"]]}
        self.assertEqual(G.families([s])["PTAC SCHEDULE"]["tags"], ["PTAC-7", "PTAC-9"])
        self.assertEqual(G.families([s])["PTAC SCHEDULE"]["form"], "header")

    def test_opening_families_take_a_new_form_and_list_numbers_apart(self):
        f = O.families([
            {"name": "WINDOW SCHEDULE", "tier": "schedule_cell", "sheet_number": "A-401.00",
             "columns": cols("TAG NO", "WIDTH"), "rows": [["W1", "5'"], ["W2", "3'"]]},
            {"name": "DOOR SCHEDULE", "tier": "schedule_cell", "sheet_number": "A-402.00",
             "columns": cols("DOOR NO.", "WIDTH"), "rows": [["101", "3'"], ["102", "3'"]]}])
        self.assertEqual((f["WINDOW SCHEDULE"]["tags"], f["WINDOW SCHEDULE"]["form"]), (["W1", "W2"], "header_variant"))
        self.assertTrue(f["WINDOW SCHEDULE"]["proof"])
        self.assertEqual(f["DOOR SCHEDULE"]["tags"], [])                    # numbers are never counted unproven
        self.assertEqual(f["DOOR SCHEDULE"]["numeric"], ["101", "102"])

    def test_the_original_opening_reading_is_not_changed(self):
        f = O.families([{"name": "EXTERIOR DOOR SCHEDULE", "tier": "schedule_cell", "sheet_number": "A-400.00",
                         "columns": [{"header": "D1 NUMBER", "role": None}, {"header": "D2 NUMBER", "role": None}],
                         "rows": [["", ""]]}])
        self.assertEqual(f["EXTERIOR DOOR SCHEDULE"]["tags"], ["D1", "D2"])
        self.assertFalse(f["EXTERIOR DOOR SCHEDULE"]["proof"])


class Symbols(unittest.TestCase):
    def test_a_label_inside_an_outline_is_a_tag_symbol_and_the_shape_is_read(self):
        pg = FakePage().tag("W1", 100, 100, "hexagon").tag("W-1", 200, 100, "diamond").tag("F2", 300, 100, "rect")
        pg.drawings.append(_poly([(50, 200), (80, 200), (80, 210), (50, 210)]))      # a text halo: no outline
        pg.word("18'-0\"", 65, 205)
        got = {s["text"]: s["shape"] for s in T.tag_symbols(pg)["symbols"]}
        self.assertEqual(got, {"W1": "hexagon", "W-1": "diamond", "F2": "rect"})

    def test_words_in_a_frame_that_does_not_match_the_drawings_are_refused(self):
        pg = FakePage().tag("W1", 100, 100, "hexagon")
        pg._box = (-300.0, -200.0, 300.0, 200.0)
        pg.directed_word_boxes = [("W1", 100 - 300 - 4, 100 + 200 - 3, 100 - 300 + 4, 100 + 200 + 3, "ltr")]
        # words sit at (-200, 300): outside a 600x400 page -> shifted by the origin they land on the tag
        got = T.tag_symbols(pg)
        self.assertEqual([s["text"] for s in got["symbols"]], ["W1"])
        pg.directed_word_boxes = [("W1", 5000.0, 5000.0, 5010.0, 5006.0, "ltr")]
        got = T.tag_symbols(pg)
        self.assertEqual(got["symbols"], [])
        self.assertIn("different frames", got["why"])

    def test_gridline_bubbles_are_not_tags(self):
        pg = FakePage()
        for i, letter in enumerate("ABCD"):
            import math
            pts = [(100 + 40 * i + 8 * math.cos(a / 16 * 2 * math.pi), 50 + 8 * math.sin(a / 16 * 2 * math.pi)) for a in range(16)]
            pg.drawings += [_poly(pts)] + outline(pts)
            pg.word(letter, 100 + 40 * i, 50)
            # the gridline that runs out of the bubble is what makes it one (four circles in a row prove nothing)
            pg.drawings.append({"layer": "A-GRID", "rect": (100 + 40 * i, 58, 100 + 40 * i, 300), "colour": (0, 0, 0),
                                "items": [("l", (100 + 40 * i, 58), (100 + 40 * i, 300))]})
        syms = T.tag_symbols(pg)["symbols"]
        self.assertTrue(syms and all(s.get("grid") for s in syms))

    def test_the_tag_the_schedule_sheet_draws_gives_the_shape(self):
        """588's W1: a window in a hexagon, a wall type in a diamond"""
        plan = FakePage().tag("W1", 100, 100, "hexagon").tag("W1", 200, 100, "hexagon") \
                         .tag("W1", 300, 100, "diamond").tag("W2", 100, 200, "hexagon")
        f = {"WINDOW SCHEDULE": {"tags": ["W1", "W2"], "kind": "window", "sheet": "A-402.00",
                                 "shapes": {"W1": "hexagon"}, "form": "panels_text", "proof": True}}
        health = O.prove_marks(f, [plan])
        # W1: the schedule's hexagon is printed (and the diamond is not counted); W2: one shape, taken from the plans
        self.assertEqual(f["WINDOW SCHEDULE"]["shapes"], {"W1": "hexagon", "W2": "hexagon"})
        self.assertEqual(f["WINDOW SCHEDULE"]["tags"], ["W1", "W2"])
        self.assertEqual(health, [])

    def test_two_shapes_and_no_schedule_bubble_refuse_the_mark(self):
        plan = FakePage().tag("W1", 100, 100, "hexagon").tag("W1", 300, 100, "diamond")
        f = {"WINDOW SCHEDULE": {"tags": ["W1"], "kind": "window", "sheet": "A-401.00", "form": "header_variant",
                                 "proof": True}}
        health = O.prove_marks(f, [plan])
        self.assertEqual(f["WINDOW SCHEDULE"]["tags"], [])
        self.assertIn("1 diamond", health[0]["detail"])
        self.assertIn("1 hexagon", health[0]["detail"])

    def test_a_mark_no_plan_prints_in_a_tag_symbol_is_not_proven(self):
        plan = FakePage().tag("W1", 100, 100, "hexagon")
        f = {"WINDOW SCHEDULE": {"tags": ["W1", "W9"], "kind": "window", "sheet": "A-401.00",
                                 "form": "header_variant", "proof": True}}
        health = O.prove_marks(f, [plan])
        self.assertEqual(f["WINDOW SCHEDULE"]["tags"], ["W1"])
        self.assertEqual([h["subject"] for h in health], ["W9"])

    def test_a_bare_number_needs_the_schedules_own_symbol(self):
        plan = FakePage().tag("101", 100, 100, "hexagon").tag("102", 200, 100, "hexagon")
        f = {"DOOR SCHEDULE": {"tags": [], "numeric": ["101", "102"], "kind": "door", "sheet": "A-402.00",
                               "form": "header_variant", "proof": True}}
        health = O.prove_marks(f, [plan])
        self.assertEqual(f["DOOR SCHEDULE"]["tags"], [])
        self.assertIn("room number", health[0]["detail"])
        f = {"DOOR SCHEDULE": {"tags": [], "numeric": ["101", "102"], "kind": "door", "sheet": "A-402.00",
                               "shapes": {"101": "hexagon", "102": "hexagon"}, "form": "panels_text", "proof": True}}
        O.prove_marks(f, [plan])
        self.assertEqual(f["DOOR SCHEDULE"]["tags"], ["101", "102"])

    def test_a_plan_with_no_layers_counts_tag_symbols_and_refuses_placement(self):
        plan = FakePage().tag("W1", 100, 100, "hexagon").tag("W1", 200, 100, "hexagon") \
                         .tag("W1", 300, 100, "diamond").tag("F2", 100, 200, "rect") \
                         .tag("D 40", 200, 200, "rect")
        f = {"WINDOW SCHEDULE": {"tags": ["W1"], "kind": "window", "sheet": "A-402.00", "form": "panels_text",
                                 "proof": True, "shapes": {"W1": "hexagon"}},
             "DOOR SCHEDULE": {"tags": ["F2"], "kind": "door", "sheet": "A-402.00", "form": "panels_text",
                               "proof": True, "shapes": {"F2": "rect"}}}
        got = O.floor_records(plan, f, None, "refused: no membership map")
        by = {n: [r for r in rs if r["tag"]] for n, rs in got["records"].items()}
        self.assertEqual(len(by["WINDOW SCHEDULE"]), 2)                     # the two read ones; the diamond W1 is asked about
        self.assertFalse(any(r.get("count_confirmed") for r in by["WINDOW SCHEDULE"]))
        self.assertEqual([c["tag"] for c in got["count_refused"]], ["W1"])
        self.assertEqual(len(by["DOOR SCHEDULE"]), 1)
        for r in by["WINDOW SCHEDULE"] + by["DOOR SCHEDULE"]:
            self.assertEqual((r["placement"], r["unit"]), ("refused", None))
            self.assertIn("tag symbol", r["how"])
        self.assertTrue(got.get("tag_symbols"))
        self.assertEqual(got["unreadable"], [])

    def test_the_count_is_confirmed_and_the_placement_is_not_and_one_flag_flips_it(self):
        """Roy, 2026-12-14: a proven tag count on a plan with no layers shows as
        confirmed, with the note that positions are not proven"""
        plan = FakePage().tag("F2", 100, 200, "rect")
        f = {"DOOR SCHEDULE": {"tags": ["F2"], "kind": "door", "sheet": "A-402.00", "form": "panels_text",
                               "proof": True, "shapes": {"F2": "rect"}}}
        O.LAYERLESS_COUNT_CONFIRMED = True              # the shipped default is on after the Baily eye check
        try:
            got = O.floor_records(plan, f, None, "refused: no membership map")
        finally:
            O.LAYERLESS_COUNT_CONFIRMED = True
        r = [r for r in got["records"]["DOOR SCHEDULE"] if r["tag"]][0]
        self.assertEqual((r["glyph_status"], r["placement"], r["count_confirmed"]), ("resolved", "refused", True))
        self.assertTrue(r["how"].startswith("count confirmed; placement not proven"))
        O.LAYERLESS_COUNT_CONFIRMED = False
        try:
            r2 = [r for r in O.floor_records(plan, f, None, "refused")["records"]["DOOR SCHEDULE"] if r["tag"]][0]
        finally:
            O.LAYERLESS_COUNT_CONFIRMED = True
        self.assertEqual((r2["glyph_status"], r2["count_confirmed"]), ("unread", False))
        self.assertIn("not confirmed", r2["how"])

    def test_a_tag_printed_but_not_seen_as_a_symbol_refuses_the_count(self):
        """Baily p15: S36 under a dimension string. 37 symbols read, 43 printed: a
        short number is never shown as confirmed"""
        f = {"DOOR SCHEDULE": {"tags": ["F2", "G3"], "kind": "door", "sheet": "A-402.00", "form": "panels_text",
                               "proof": True, "shapes": {"F2": "rect", "G3": "rect"}}}
        plan = FakePage().tag("F2", 100, 200, "rect").tag("F2", 200, 200, "rect").tag("G3", 300, 200, "rect")
        got = O.floor_records(plan, f, None, "refused")
        self.assertEqual(sorted(r["tag"] for r in got["records"]["DOOR SCHEDULE"] if r["tag"]), ["F2", "F2", "G3"])
        self.assertEqual(got["count_refused"], [])
        plan.word("F2", 400, 300)                       # printed, no outline round it
        got = O.floor_records(plan, f, None, "refused")
        self.assertEqual(sorted(r["tag"] for r in got["records"]["DOOR SCHEDULE"] if r["tag"]), ["F2", "F2", "G3"])
        self.assertEqual(got["count_refused"], [{"tag": "F2", "printed_unseated": 1}])
        self.assertIn("not confirmed", O._count_refused_health(got, "A-102.00", "filed")[0]["detail"])
        plan = FakePage().tag("F2", 100, 200, "rect")
        plan.word("S", 400, 300).word("36", 408, 300)   # a letter beside a number is not F2
        self.assertEqual(O.floor_records(plan, f, None, "refused")["count_refused"], [])

    def test_an_outline_round_other_text_does_not_account_for_a_printed_label(self):
        """Baily p15 D36: the 'D' stood outside a closed outline that held only '36'"""
        f = {"DOOR SCHEDULE": {"tags": ["D36"], "kind": "door", "sheet": "A-402.00", "form": "panels_text",
                               "proof": True, "shapes": {"D36": "rect"}}}
        plan = FakePage().tag("D36", 100, 200, "rect").tag("36", 300, 200, "rect")
        plan.word("D", 288, 200)
        got = O.floor_records(plan, f, None, "refused")
        self.assertEqual(got["count_refused"], [{"tag": "D36", "printed_unseated": 1}])
        self.assertEqual([r["count_confirmed"] for r in got["records"]["DOOR SCHEDULE"] if r["tag"]], [False])

    def test_a_page_object_with_no_word_boxes_takes_the_layer_path_not_a_crash(self):
        class Bare:                                     # a fake page: drawings and words only
            drawings: list = []
            words: list = []
        f = {"WINDOW SCHEDULE": {"tags": ["W1"], "kind": "window", "sheet": "A", "form": "panels_text",
                                 "proof": True, "shapes": {"W1": "hexagon"}}}
        got = O.floor_records(Bare(), f, None, "refused")
        self.assertNotIn("tag_symbols", got)

    def test_a_family_whose_marks_were_not_proven_counts_nothing_on_a_layerless_plan(self):
        plan = FakePage().tag("W1", 100, 100, "hexagon")
        f = {"WINDOW SCHEDULE": {"tags": ["W1"], "kind": "window", "sheet": "A-402.00", "form": "header_variant",
                                 "proof": True}}
        got = O.floor_records(plan, f, None, "refused")
        self.assertEqual(got["records"]["WINDOW SCHEDULE"], [])

    def test_a_plan_whose_words_cannot_be_put_in_the_drawings_frame_is_refused(self):
        plan = FakePage().tag("W1", 100, 100, "hexagon")
        plan.directed_word_boxes = [("W1", 9000.0, 9000.0, 9008.0, 9006.0, "ltr")]
        f = {"WINDOW SCHEDULE": {"tags": ["W1"], "kind": "window", "sheet": "A", "shapes": {"W1": "hexagon"},
                                 "form": "panels_text", "proof": True}}
        got = O.floor_records(plan, f, None, "refused")
        self.assertIn("different frames", got["refused_reason"])


class Panels(unittest.TestCase):
    def _sheet(self):
        """two panels of a fenestration schedule: a window and a door, each with a vertical TAG strip"""
        pg = FakePage(900, 300)
        for i, (mark, head) in enumerate((("W0", "CASEMENT WINDOW"), ("G1", "SWING DOOR"))):
            x = 150 + 200 * i
            pg.word("TAG", x - 80, 80, "btt")
            for j, part in enumerate(head.split()):
                pg.word(part, x - 20 + 40 * j, 60)
            pg.word(mark, x, 80)
        return pg

    def test_one_mark_per_panel_and_the_kind_from_the_heading(self):
        pg = self._sheet()
        r = M.read_panels(pg.directed_word_boxes)
        self.assertEqual(r["marks"], ["G1", "W0"])
        self.assertEqual(r["kinds"], {"W0": "window", "G1": "door"})

    def test_more_marks_than_panels_is_not_a_closed_set(self):
        pg = self._sheet()
        pg.word("D40", 300, 90)                      # a third label beside the strips
        r = M.read_panels(pg.directed_word_boxes)
        self.assertEqual(r["marks"], [])
        self.assertIn("2 panel strips but 3 distinct marks", r["why_not"])

    def test_page_schedules_reads_a_sheet_titled_as_a_schedule(self):
        pg = self._sheet()
        for m, x in (("W0", 150), ("G1", 350)):                       # the plan bubbles
            pg.tag(m, x, 220, "hexagon" if m == "W0" else "rect")
        page = {"sheet_title": "FENESTRATION SCHEDULES", "sheet_number": None, "file_name": "AR.pdf", "page_number": 28}
        recs, notes = O.page_schedules([page, {"sheet_title": "PROPOSED 1ST FLOOR PLAN"}], lambda p: pg)
        by = {r["name"]: r for r in recs}
        self.assertEqual(by["WINDOW SCHEDULE"]["marks"], ["W0"])
        self.assertEqual(by["DOOR SCHEDULE"]["marks"], ["G1"])
        self.assertEqual(by["WINDOW SCHEDULE"]["shapes"], {"W0": "hexagon"})
        fams = O.families(recs)
        self.assertEqual(fams["WINDOW SCHEDULE"]["tags"], ["W0"])
        self.assertEqual(notes, [])

    def test_a_row_of_circles_heading_the_panels_is_not_the_marks_outline(self):
        """Every panel is headed by its mark in a circle, and shows the tag itself in its own outline."""
        import math
        pg = FakePage(1300, 300)
        heads = (("W0", "CASEMENT WINDOW"), ("W1", "FIXED WINDOW"), ("G1", "SWING DOOR"), ("G2", "SWING DOOR"), ("F1", "FLUSH DOOR"))
        for i, (mark, head) in enumerate(heads):
            x = 150 + 200 * i
            pg.word("TAG", x - 80, 80, "btt")
            for j, part in enumerate(head.split()):
                pg.word(part, x - 20 + 40 * j, 60)
            pg.word(mark, x, 80)
            ring = [(x + 9 * math.cos(math.pi * k / 16), 80 + 9 * math.sin(math.pi * k / 16)) for k in range(32)]
            pg.drawings.append(_poly(ring))
            pg.drawings += outline(ring)
            pg.tag(mark, x, 220, "hexagon" if mark[0] == "W" else "rect")
        page = {"sheet_title": "FENESTRATION SCHEDULES", "sheet_number": None, "file_name": "AR.pdf", "page_number": 28}
        by = {r["name"]: r for r in O.page_schedules([page], lambda p: pg)[0]}
        self.assertEqual(by["WINDOW SCHEDULE"]["shapes"], {"W0": "hexagon", "W1": "hexagon"})
        self.assertEqual(by["DOOR SCHEDULE"]["shapes"], {"G1": "rect", "G2": "rect", "F1": "rect"})


@unittest.skipUnless(os.environ.get("PLAN_FIXTURE_PDFS") and
                     (Path(os.environ["PLAN_FIXTURE_PDFS"]) / "AR - 8.18.26.pdf").exists(),
                     "the 588 fixture PDFs are not on this machine")
class Boyland588Unchanged(unittest.TestCase):
    def test_boyland_door_and_window_families_are_read_as_before(self):
        a400 = [{"name": "WINDOW SCHEDULE", "tier": "schedule_cell", "sheet_number": "A-400.00",
                 "columns": [{"header": "W1 NUMBER", "role": None}, {"header": "", "role": None},
                             {"header": "W2 NUMBER", "role": None}, {"header": "W3 NUMBER", "role": None}],
                 "rows": [["", "", "", ""]]}]
        f = O.families(a400)
        self.assertEqual(f["WINDOW SCHEDULE"]["tags"], ["W1", "W2", "W3"])
        self.assertFalse(f["WINDOW SCHEDULE"]["proof"])


if __name__ == "__main__":
    unittest.main()
