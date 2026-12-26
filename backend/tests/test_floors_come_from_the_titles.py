"""Which sheets are floor plans is read from their titles, not their numbers
(lib.plan_derive, lib.plan_structural). Every sheet here is invented."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_derive as D  # noqa: E402
from lib import plan_structural as T  # noqa: E402


def sheets(*rows):
    return [{"sheet_number": n, "sheet_title": t, "page_id": n, "page_number": k,
             "file_name": "set.pdf"} for k, (n, t) in enumerate(rows, 1)]


def nums(pages):
    return sorted(p.get("printed_sheet_number") or p["sheet_number"] for p in pages)


# schedules and a legend sit on the plan series' numbers; the plans are A-0xx
ELSEWHERE = sheets(
    ("A-001.00", "PROPOSED CELLAR FLOOR PLAN"), ("A-002.00", "1ST PROPOSED FLOOR PLAN"),
    ("A-003.00", "PROPOSED 2ND FLOOR PLAN"), ("A-100.00", "WINDOW / DOOR SCHEDULES"),
    ("A-101.00", "WINDOW / DOOR SCHEDULES"), ("A-102.00", "WALL LEGEND, SYMBOLS AND NOTES"),
    ("Z-100.00", "ZONING DIAGRAMS"), ("A-500.00", "1ST FLOOR REFLECTED CEILING PLAN"),
    ("A-501.00", "2ND FLOOR DEMOLITION PLAN"), ("A-502.00", "ENLARGED 2ND FLOOR PLAN"),
    ("M-100.00", "CELLAR FLOOR HVAC PLAN"), ("M-101.00", "1ST FLOOR HVAC PLAN"),
    ("S-101.00", "1ST FLOOR FRAMING PLAN"), ("S-102.00", "2ND FLOOR FRAMING PLAN"))


class TheTitleSaysWhatTheSheetIs(unittest.TestCase):

    def test_schedules_on_the_plan_numbers_are_never_floor_plans(self):
        got = D.pair_plan_sheets(ELSEWHERE)
        self.assertEqual(sorted((a["sheet_number"], m["sheet_number"]) for a, m in got["pairs"]),
                         [("A-001.00", "M-100.00"), ("A-002.00", "M-101.00")])
        self.assertEqual(nums(got["arch_only"]), ["A-003.00"])          # no partner: still read
        self.assertEqual(got["unpaired_mech"], [])
        self.assertNotIn("A-003.00", [p["sheet_number"] for p, _w, _r in got["refused"]])

    def test_two_plans_of_one_floor_are_both_named_and_neither_is_picked(self):
        got = D.pair_plan_sheets(ELSEWHERE + sheets(("A-004.00", "2ND FLOOR PLAN")))
        self.assertEqual(nums(got["arch_only"]), [])
        why = " ".join(w for _p, w, _r in got["refused"])
        self.assertIn("A-003.00", why)
        self.assertIn("A-004.00", why)

    def test_a_number_that_pairs_two_different_floors_is_not_believed(self):
        got = D.pair_plan_sheets(sheets(
            ("A-101.00", "2ND FLOOR PLAN"), ("M-101.00", "1ST FLOOR HVAC PLAN"),
            ("A-102.00", "1ST FLOOR PLAN")))
        self.assertEqual([(a["sheet_number"], m["sheet_number"]) for a, m in got["pairs"]],
                         [("A-102.00", "M-101.00")])

    def test_a_set_whose_numbers_hold_is_paired_by_number_as_before(self):
        got = D.pair_plan_sheets(sheets(
            ("A-100.01", "CELLAR FLOOR PLAN"), ("A-101.01", "1ST FLOOR PLAN"),
            ("A-102.01", "2ND FLOOR PLAN"), ("M-100.00", "CELLAR HVAC PLAN"),
            ("M-101.00", "1ST FLOOR HVAC PLAN")))
        self.assertEqual([(a["sheet_number"], m["sheet_number"]) for a, m in got["pairs"]],
                         [("A-100.01", "M-100.00"), ("A-101.01", "M-101.00")])
        self.assertEqual(nums(got["arch_only"]), ["A-102.01"])
        self.assertEqual(got["refused"], [])


class FramingPlansPairByFloorTitle(unittest.TestCase):

    def test_the_architects_plan_of_a_level_whatever_its_number(self):
        got = T.pair_by_level(ELSEWHERE)
        self.assertEqual(sorted((p["s"]["sheet_number"], p["a"]["sheet_number"]) for p in got["pairs"]),
                         [("S-101.00", "A-002.00"), ("S-102.00", "A-003.00")])
        self.assertEqual(got["offset"], -1)         # said for the record: since 2026-12-25 it decides nothing (the title names the floor)


if __name__ == "__main__":
    unittest.main()


class TheOtherReadersAgree(unittest.TestCase):
    def test_a_typical_title_names_every_floor_to_every_reader(self):
        from lib.plans.level_suggestion import tokens_in
        for t in ("PROPOSED 4th-6th FLOOR PLAN", "FOURTH - SIXTH FLOOR PLAN", "4TH, 5TH & 6TH FLOOR PLAN"):
            self.assertEqual(tokens_in(t)[0], ["FLOOR_4", "FLOOR_5", "FLOOR_6"], t)

    def test_the_top_of_the_bulkhead_is_not_the_bulkhead_floor(self):
        from lib.plan_sheet_roles import title_levels
        from lib.plans.level_suggestion import tokens_in
        for t in ("PROPOSED TOP OF BULKHEAD FLOOR PLAN", "PROPOSED T.O. BULKHEAD PLAN"):
            self.assertEqual(title_levels(t), ["bulkhead_top"], t)
            self.assertEqual(tokens_in(t)[0], [], t)
        self.assertEqual(title_levels("PROPOSED ROOF/BULKHEAD FLOOR PLAN"), ["bulkhead", "roof"])
