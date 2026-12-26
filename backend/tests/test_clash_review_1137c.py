"""Third independent review of PR #1137: the sheet-role module is ONE grammar, a size is measured from the worse of the printed and the
drawn geometry, and the words of an item come from the numbers measured. Each test is over a shape space, through the real functions."""
from __future__ import annotations

import itertools
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_concrete as X  # noqa: E402

PPI = 1.125
WALL = [(100, 100), (100 + 8 * PPI, 100), (100 + 8 * PPI, 300), (100, 300)]       # an 8 in wall, its face at x = 109


def rect(cx, cy, w_in, h_in):
    w, h = w_in * PPI / 2, h_in * PPI / 2
    return [[cx - w, cy - h], [cx + w, cy - h], [cx + w, cy + h], [cx - w, cy + h]]


def opening(gap_in, w_in, h_in, printed):
    cx = 109 + (gap_in + w_in / 2) * PPI
    fp = {"type": "rect", "x": cx, "y": 200, "w": w_in * PPI, "h": h_in * PPI, "polygon": rect(cx, 200, w_in, h_in), "size_confirmed": False}
    return {"footprint_arch": fp, "source": "sleeve", "printed_size_in": printed}


def ring(gap_in, d_in, printed):
    fp = {"type": "circle", "x": 109 + (gap_in + d_in / 2) * PPI, "y": 200, "r": d_in / 2 * PPI, "size_confirmed": False}
    return {"footprint_arch": fp, "source": "sleeve", "printed_size_in": printed}


class OneGlyphRule(unittest.TestCase):
    def test_no_shape_matching_is_left_anywhere(self):
        from lib import plan_glyph_text as G, plan_sleeves as SL
        for name in ("classify_glyph", "decode_chars_by_shape", "shape_dpi", "templates", "reference_fonts"):
            self.assertFalse(hasattr(G, name), name)
        self.assertFalse(hasattr(SL, "words_with_shapes"))
        self.assertNotIn("glyphs", SL.read_sheet.__code__.co_names)

    def test_macintosh_roman_is_never_a_table(self):
        import inspect
        from lib import plan_glyph_text as G
        src = inspect.getsource(G._cmap_gid_to_unicode)
        self.assertNotIn("(1, 0): 7", src)


class SizeFromTheWorseGeometry(unittest.TestCase):
    RES = {"residual_in": 1.0}

    def test_a_printed_size_that_reaches_the_wall_makes_an_entry_the_drawn_one_does_not(self):
        e = X.vertical_entry(opening(2.0, 6, 6, [24, 24]), WALL, PPI, self.RES)
        self.assertIsNotNone(e)                                   # was: no item at all
        self.assertGreater(e["overlap_in"], 5)
        self.assertFalse(e["within_tolerance"])
        self.assertEqual(e["measured_from"], "printed size placed at the drawn centre")
        self.assertIn("printed size placed at the drawn centre", e["size_disagreement"])

    def test_the_worse_of_the_two_is_the_one_measured_whichever_is_larger(self):
        # the drawn symbol is the larger one here: the printed size would not reach, the drawn one does
        e = X.vertical_entry(opening(-1.0, 12, 12, [4, 4]), WALL, PPI, self.RES)
        self.assertEqual(e["measured_from"], "drawn symbol")
        self.assertGreater(e["overlap_in"], 0.9)

    def test_the_usual_drawn_clearance_is_not_a_disagreement_and_a_real_one_is(self):
        # a ring one size up, a duct opening drawn with clearance, a rounded number: the same size
        for printed, drawn, fires in ((4, 4, False), (4, 4.4, False), (4, 6, False), (4, 3.6, False), (4, 8, True), (4, 2, True)):
            e = X.vertical_entry(ring(-0.2, drawn, printed), WALL, PPI, self.RES)
            self.assertEqual(bool(e and e["size_disagreement"]), fires, (printed, drawn))
        for printed, drawn, fires in (([12, 12], [12, 12], False), ([12, 12], [14, 14], False), ([12, 12], [18, 18], True), ([24, 24], [6, 6], True)):
            e = X.vertical_entry(opening(-0.2, drawn[0], drawn[1], printed), WALL, PPI, self.RES)
            self.assertEqual(bool(e and e["size_disagreement"]), fires, (printed, drawn))

    def test_a_difference_is_never_rounded_away_in_the_words(self):
        e = X.vertical_entry(ring(-0.2, 8.4, 4), WALL, PPI, self.RES)
        self.assertIn('8.4" across', e["size_disagreement"])
        self.assertIn("2 in larger", e["size_disagreement"])        # the convention is stated


class WordsFromTheNumbers(unittest.TestCase):
    def test_the_smallest_gap_is_quoted_never_the_largest(self):
        m = lambda g: {"what": "sleeve", "overlap_in": 0.0, "centre_depth_in": 0.0, "gap_in": g}     # noqa: E731
        t = X.site_sentence([{"_geo": {"measures": [m(0.0), m(0.8)]}}])
        self.assertIn("0.8 in", t)
        self.assertIn("touching the concrete in some places", t)
        for gaps in ((0.3, 2.4), (2.4, 0.3), (0.3, 0.3, 5.0)):
            t = X.site_sentence([{"_geo": {"measures": [m(g) for g in gaps]}}])
            self.assertEqual(float(re.search(r"about ([\d.]+) in", t).group(1)), min(gaps), (gaps, t))

    def test_a_circle_that_overlaps_the_wall_says_so_with_the_measured_overlap(self):
        fp = {"type": "circle", "x": 109 + 0.3 * PPI, "y": 200, "r": 4 * PPI, "size_confirmed": False}
        e = X.vertical_entry({"footprint_arch": fp, "source": "riser"}, WALL, PPI, {"residual_in": 1.0})
        self.assertAlmostEqual(e["symbol_overlap_in"], 3.7, delta=0.06)
        self.assertNotIn("no overlap is claimed", e["tolerance_basis"].split(":")[0])
        self.assertIn("3.7 in into it", e["tolerance_basis"])
        t = X.site_sentence([{"entries": [dict(e, what="riser")]}])
        self.assertNotIn("width of one drawn line", t)
        self.assertIn("3.7 in", t)

    def test_a_touch_names_the_width_of_the_line_it_measured(self):
        e = X.vertical_entry(opening(0.4, 6, 6, [6, 6]), WALL, PPI, {"residual_in": 1.0})
        self.assertIn("0.9 in at this scale", e["tolerance_basis"])


class OneSheetRoleModule(unittest.TestCase):
    PREFIXES = {"A": "A", "AR": "A", "S": "S", "ST": "S", "P": "P", "PL": "P", "M": "M", "MH": "M"}
    NUMBERINGS = ["{L}-1{n:02d}", "{L}1{n:02d}", "{L}.1{n:02d}", "{L}1.{n:02d}", "{L}-1{n:02d}.00"]
    TITLES = ["FIRST FLOOR PLAN", "ROOF & MECHANICAL BULKHEAD PLAN", "FIRST FLOOR & SITE PLAN", "CELLAR PLAN", "5TH-7TH FLOOR PLAN"]

    def test_discipline_is_the_prefix_in_every_length_and_separator_and_combined_sheets_are_both(self):
        from lib import plan_sheet_kind as K
        for (pre, code), fmt, title in itertools.product(self.PREFIXES.items(), self.NUMBERINGS, self.TITLES):
            page = {"sheet_number": fmt.format(L=pre, n=3), "sheet_title": title}
            self.assertEqual(K.disciplines_of(page), (code,), page)
        for pre in ("MEP", "MP"):
            for fmt in self.NUMBERINGS:
                page = {"sheet_number": fmt.format(L=pre, n=1), "sheet_title": "FIRST FLOOR PLAN"}
                self.assertTrue(K.is_discipline(page, "P") and K.is_discipline(page, "M"), page)

    def test_a_combined_sheet_is_read_as_plumbing_by_every_plumbing_reader(self):
        from lib import plan_stacks as PS
        for pre, fmt in itertools.product(("MEP", "MP"), self.NUMBERINGS):
            self.assertTrue(PS._is_p({"sheet_number": fmt.format(L=pre, n=1), "sheet_title": "FIRST FLOOR PLAN"}), (pre, fmt))

    def test_every_prefix_length_pairs_through_the_real_pairing(self):
        from lib import plan_structural as ST
        for s_pre, a_pre, fmt in itertools.product(("S", "ST"), ("A", "AR"), ("{L}-1{n:02d}", "{L}1{n:02d}", "{L}.1{n:02d}", "{L}-1{n:02d}.00")):
            pages = []
            for i, (st, at) in enumerate([("FIRST FLOOR FRAMING PLAN", "FIRST FLOOR PLAN"), ("SECOND FLOOR FRAMING PLAN", "SECOND FLOOR PLAN")]):
                pages.append({"page_id": f"s{i}", "sheet_number": fmt.format(L=s_pre, n=i + 1), "sheet_title": st})
                pages.append({"page_id": f"a{i}", "sheet_number": fmt.format(L=a_pre, n=i + 1), "sheet_title": at})
            res = ST.pair_by_level(pages)
            self.assertEqual(len(res["pairs"]), 2, (s_pre, a_pre, fmt, res["refused"]))

    def test_a_sheet_that_should_pair_and_does_not_is_refused_with_a_reason(self):
        from lib import plan_structural as ST
        pages = [{"page_id": "s", "sheet_number": "S-101", "sheet_title": "FIRST FLOOR FRAMING PLAN"},
                 {"page_id": "a", "sheet_number": "AR-FIRST", "sheet_title": "FIRST FLOOR PLAN"}]
        res = ST.pair_by_level(pages)
        self.assertEqual(res["pairs"], [])
        self.assertTrue(res["refused"] and all(r["reason"] for r in res["refused"]), res)

    def test_compound_titles_give_the_same_floors_through_every_caller(self):
        from lib import plan_sheet_kind as K, plan_sleeves as SL, plan_structural as ST
        for title, keys in (("ROOF & MECHANICAL BULKHEAD PLAN", ["roof", "bulkhead"]), ("CELLAR PLAN", ["cellar"]),
                            ("FIRST FLOOR & SITE PLAN", ["1"]), ("5TH-7TH FLOOR PLAN", ["5", "6", "7"])):
            self.assertEqual(K.floor_keys(title), keys, title)
            self.assertEqual(X.floors_of(title), keys, title)
            self.assertEqual(SL.floors_of_title(title), keys, title)
            self.assertEqual([k[len("FLOOR_"):] if k.startswith("FLOOR_") else k.lower() for k in (ST.title_levels(title) or ())], keys, title)
            pages = [{"page_id": "a", "sheet_number": "A-101", "sheet_title": title}]
            self.assertEqual(sorted(SL.a_plans_by_floor(pages)), sorted(keys), title)

    def test_the_roof_pairs_with_a_compound_roof_plan_only_when_the_rule_is_widened_and_otherwise_says_why(self):
        from lib import plan_structural as ST
        pages = [{"page_id": "s", "sheet_number": "S-104", "sheet_title": "ROOF FRAMING PLAN"},
                 {"page_id": "a", "sheet_number": "A-104", "sheet_title": "ROOF & MECHANICAL BULKHEAD PLAN"}]
        res = ST.pair_by_level(pages, allow_compound=False)
        self.assertEqual(res["pairs"], [])
        self.assertIn("names it together with other levels", res["refused"][0]["reason"])
        res = ST.pair_by_level(pages)
        self.assertEqual([(p["s"]["sheet_number"], p["a"]["sheet_number"]) for p in res["pairs"]], [("S-104", "A-104")])

    def test_a_title_the_shared_parser_cannot_read_is_refused_with_its_reason_never_empty(self):
        from lib import plan_sheet_kind as K, plan_structural as ST
        self.assertEqual(K.floors_status("2ND FLOOR TO ROOF FRAMING PLAN")[0], "unparsed")
        res = ST.pair_by_level([{"page_id": "s", "sheet_number": "S-102", "sheet_title": "2ND FLOOR TO ROOF FRAMING PLAN"},
                                {"page_id": "a", "sheet_number": "A-101", "sheet_title": "SECOND FLOOR PLAN"}])
        self.assertEqual(res["pairs"], [])
        self.assertIn("does not say plainly which floor it is (", res["refused"][0]["reason"])
        self.assertIn("cannot be read", res["refused"][0]["reason"])
        st, lv, why = K.floors_status("MECHANICAL ROOF PLAN")
        self.assertEqual((st, lv), ("other", ()))
        self.assertEqual(K.floors_status("CELLAR & MECHANICAL BULKHEAD PLAN")[:2], ("named", ("BULKHEAD", "CELLAR")))
        self.assertIn("does not model", why)

    def test_a_compound_pair_is_recorded_and_names_the_level(self):
        from lib import plan_sheet_kind as K, plan_structural as ST
        pages = [{"page_id": "s", "sheet_number": "S-106", "sheet_title": "ROOF FRAMING PLAN"},
                 {"page_id": "a", "sheet_number": "A-105.01", "sheet_title": "ROOF AND BULKHEAD PLAN"}]
        pr = ST.pair_by_level(pages)["pairs"][0]
        self.assertEqual(pr["compared_with"], "S-106 (roof) is compared with A-105.01, which shows the roof and the bulkhead")
        self.assertEqual(pr["level"], "ROOF")                       # the level the item names
        self.assertIsNone(K.compared_with("S-104", ("FLOOR_4",), "A-103", ("FLOOR_4",)))
        # the gate keeps the same line on the item's basis and applies the same registration floors
        from tests import test_clash_pairs_runs_sensitivity as T
        rows = T.srows(a_title="ROOF AND BULKHEAD PLAN", s_title="ROOF FRAMING PLAN", level="ROOF")
        res = C.check_gated(rows, T.plumbing(), T.pages(a_title="ROOF AND BULKHEAD PLAN", s_title="ROOF FRAMING PLAN"))
        bases = [b for b in (res.get("pair_bases") or {}).values()] if isinstance(res.get("pair_bases"), dict) else []
        allits = res["flags"] + res["within_tolerance"]
        self.assertTrue(allits, res["not_checked"])
        self.assertTrue(any("is compared with A-103.00, which shows the roof and the bulkhead" in str((i.get("pair_basis") or {}).get("compared_with"))
                            for i in allits), [i.get("pair_basis") for i in allits])
        bad = T.srows(a_title="ROOF AND BULKHEAD PLAN", s_title="ROOF FRAMING PLAN", level="ROOF", reg={"usable": False})
        res = C.check_gated(bad, T.plumbing(), T.pages(a_title="ROOF AND BULKHEAD PLAN", s_title="ROOF FRAMING PLAN"))
        self.assertEqual(res["flags"] + res["within_tolerance"], [])          # a compound plan gets no looser registration gate

    def test_the_plumbing_pair_gate_reads_a_compound_title_as_naming_the_floor(self):
        from lib import plan_sheet_kind as K
        self.assertTrue(K.same_floor(K.floors_of("ROOF FRAMING PLAN"), K.floors_of("ROOF & MECHANICAL BULKHEAD PLAN")))
        self.assertFalse(K.same_floor(K.floors_of("FIRST FLOOR PLAN"), K.floors_of("ROOF & MECHANICAL BULKHEAD PLAN")))
        self.assertFalse(K.same_floor(K.floors_of("5TH FLOOR PLAN"), K.floors_of("5TH-7TH FLOOR PLAN")))       # a typical set is not one floor
        self.assertEqual(K.shared_levels(("ROOF",), ("BULKHEAD", "ROOF")), ("ROOF",))

    def test_every_word_of_the_full_not_a_plan_list_keeps_a_sheet_out(self):
        from lib import plan_sheet_kind as K, plan_sheet_roles as R, plan_sleeves as SL
        words = ["ELEVATION", "SECTION", "DETAIL", "SCHEDULE", "DIAGRAM", "RISER", "NOTES", "SYMBOLS", "LEGEND", "REFLECTED", "CEILING", "RCP",
                 "LIGHTING", "SLEEVES", "KEY PLAN", "ENLARGED", "UNIT PLAN", "PLOT", "SURVEY", "ZONING", "LIFE SAFETY", "EGRESS", "DEMOLITION",
                 "DEMO", "FINISH", "FURNITURE", "COVER", "INDEX", "ENERGY", "ADA", "ACCESSIBILITY", "ISOMETRIC", "HEIGHT", "DEDUCTIONS",
                 "FLOOR AREA", "LOT", "COVERAGE", "GRIDLINES", "RENDERS", "UNDERGROUND"]
        for w in words:
            self.assertTrue(R._NOT_A_PLAN.search(w), w)                                 # the list is plan_sheet_roles' own
            title = f"FIRST FLOOR {w} PLAN"
            self.assertIsNone(K.floor_plan_info({"sheet_number": "A-101", "sheet_title": title}), title)
            pages = [{"page_id": "a", "sheet_number": "A-101", "sheet_title": "FIRST FLOOR PLAN"},
                     {"page_id": "b", "sheet_number": "A-050", "sheet_title": title}]
            self.assertEqual([p["sheet_number"] for p in SL.a_plans_by_floor(pages)["1"]], ["A-101"], title)
        self.assertIsNotNone(K.floor_plan_info({"sheet_number": "A-101", "sheet_title": "FIRST FLOOR & SITE PLAN"}))

    def test_the_wall_section_pages_keep_every_title_the_old_rule_kept(self):
        for t in ("SHEAR WALL ELEVATIONS", "FOUNDATION WALL REINFORCING", "CONCRETE WALLS", "WALL SECTIONS", "SHEAR WALL SCHEDULE", "TYPICAL DETAILS"):
            for fmt in OneSheetRoleModule.NUMBERINGS:
                p = {"page_id": "x", "sheet_number": fmt.format(L="ST", n=1), "sheet_title": t}
                self.assertEqual(C.wall_section_pages([p]), [p], (t, fmt))
        self.assertEqual(C.wall_section_pages([{"page_id": "x", "sheet_number": "S-101", "sheet_title": "FIRST FLOOR FRAMING PLAN"}]), [])

    def test_the_pick_shows_on_the_floors_checked_lines_the_screen_already_lists(self):
        pick = "Compared with A-102, the plain 2nd floor plan; the fire separation plan A-002 was set aside."
        parts = {"coverage": [{"track": "filed", "floor": "2", "checked": ["x"]}, {"track": "filed", "floor": "3", "checked": []}]}
        out = C._with_plan_picks(parts, [{"track": "filed", "floor": "2", "plan_pick": pick}, {"track": "filed", "floor": "3", "plan_pick": None}])
        self.assertEqual(out["coverage"][0]["checked"], ["x", pick])
        self.assertEqual(out["coverage"][1]["checked"], [])

    def test_the_sleeve_path_records_the_plan_it_picked_between_two_plans_of_a_floor(self):
        from lib import plan_sleeves as SL
        pages = [{"page_id": "a1", "sheet_number": "A-102", "sheet_title": "SECOND FLOOR PLAN"},
                 {"page_id": "a2", "sheet_number": "A-002", "sheet_title": "SECOND FLOOR FIRE SEPARATION PLAN"},
                 {"page_id": "sl", "sheet_number": "S-210", "sheet_title": "SECOND FLOOR SLEEVES"}]

        class Pg:
            words, drawings, directed_word_boxes = [], [], []
            def close(self): pass
        reg = {"usable": True}
        with mock.patch.object(SL, "candidate_pages", lambda ps: [ps[2]]), mock.patch.object(SL, "is_sleeve_sheet", lambda *a: (True, None)), \
                mock.patch.object(SL, "read_sheet", lambda pg: {"sleeves": [], "legend": {"entries": {}}, "skipped": {}, "refused": None}), \
                mock.patch.object(SL, "page_scale", lambda pg: (9.0, "x")), mock.patch.object(SL, "symbol_scale", lambda r: {}), \
                mock.patch.object(SL, "_try_registrations", lambda *a: (1.0, reg)), mock.patch.object(SL, "sleeve_rows", lambda *a, **k: []), \
                mock.patch.object(SL, "read_redraw", lambda pg, limits=None: {"columns": [], "walls": []}), mock.patch.object(SL, "redraw_rows", lambda *a, **k: []), \
                mock.patch("lib.plan_sheet.load_sheet", lambda pg: {}):
            out = SL.read_sleeve_sheets([("t", pages)], lambda p: Pg())
        row = out["sheets"][0]
        self.assertEqual(row["status"], "read", row)
        self.assertIn("A-002", row["plan_pick"])
        self.assertEqual(row["plan_pick"], "Compared with A-102, the plain 2nd floor plan; the fire separation plan A-002 was set aside.")


if __name__ == "__main__":
    unittest.main()


class PartialPlansAreNeverTheWholeFloor(unittest.TestCase):
    """A plan titled for PART of a floor (EAST, WEST ...) is not the floor. An item outside its extent must never read as clear or as
    "no wall here": nothing is compared on a floor that has only partial plans, and the refusal says why."""

    def test_the_structure_pairing_refuses_partial_plans_only_floors(self):
        from lib import plan_structural as ST
        s = {"page_id": "s", "sheet_number": "S-202", "sheet_title": "2ND FLOOR FRAMING PLAN"}
        east = {"page_id": "e", "sheet_number": "A-102", "sheet_title": "SECOND FLOOR PLAN - EAST"}
        west = {"page_id": "w", "sheet_number": "A-103", "sheet_title": "SECOND FLOOR PLAN - WEST"}
        for plans in ([east, west], [east]):
            res = ST.pair_by_level([s] + plans, series="2", arch_series="1")
            self.assertEqual(res["pairs"], [], plans)
            self.assertIn("no architect plan covers this place", res["refused"][0]["reason"])
            self.assertIn("east part", res["refused"][0]["reason"])
        whole = {"page_id": "f", "sheet_number": "A-101", "sheet_title": "SECOND FLOOR PLAN"}
        res = ST.pair_by_level([s, east, whole], series="2", arch_series="1")                 # a whole-floor plan beside a partial one: the whole plan is the partner
        self.assertEqual([(p["s"]["sheet_number"], p["a"]["sheet_number"]) for p in res["pairs"]], [("S-202", "A-101")])

    def test_the_clash_gate_never_calls_a_partial_plans_floor_clear(self):
        from tests import test_clash_pairs_runs_sensitivity as T
        for a_title in ("FOURTH FLOOR PLAN - EAST", "FOURTH FLOOR PLAN - WEST"):
            res = C.check_gated(T.srows(a_title=a_title), T.plumbing(), T.pages(a_title=a_title))
            self.assertEqual(res["flags"] + res["within_tolerance"], [], a_title)
            sp = [n for n in res["not_checked"] if n["what"] == "structure pair"]
            self.assertTrue(sp, a_title)
            self.assertIn("no architect plan covers this place", sp[0]["reason"])
        res = C.check_gated(T.srows(), T.plumbing(), T.pages(p_title="FOURTH FLOOR SANITARY & STORM PLAN - EAST"))
        pp = [n for n in res["not_checked"] if n["what"] == "plumbing pair"]
        self.assertTrue(pp)
        self.assertIn("no architect plan covers this place", pp[0]["reason"])

    def test_the_wording_names_the_part(self):
        from lib import plan_sheet_kind as K
        self.assertEqual(K.plan_area("SECOND FLOOR PLAN - EAST"), "east")
        self.assertIsNone(K.plan_area("SECOND FLOOR PLAN"))
        self.assertIsNone(K.partial_why("A-102", "SECOND FLOOR PLAN"))

    def test_the_coverage_line_carries_the_area_in_its_own_field(self):
        cov = [{"track": "filed", "level": "FLOOR_2", "floor": "2", "checked": [], "not_checked": [],
                "a_sheet": {"sheet_number": "A-102", "sheet_title": "SECOND FLOOR PLAN - EAST"}},
               {"track": "filed", "level": "FLOOR_3", "floor": "3", "checked": [], "not_checked": [],
                "a_sheet": {"sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}}]
        out = C._coverage_parts(cov)["coverage"]
        self.assertEqual(out[0]["area"], "east")
        self.assertNotIn("area", out[1])
