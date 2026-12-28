"""TWO SHEETS THAT WERE DROPPED FOR HOW THEY ARE WRITTEN, NOT FOR WHAT THEY SAY.

A plan whose title block says "4TH FLOOR AND ROOF PLAN" and whose drawing list says "4TH & ROOF PLANS" names the same two floors
twice; and DM-101 is the demolition set's first sheet, no second page of S-101: the letters are part of a sheet's number."""
from __future__ import annotations

import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_structural as S  # noqa: E402
from lib import plan_title_block as B  # noqa: E402

FLOORS = ["CELLAR", "1ST", "2ND", "3RD", "4TH", "ROOF"]


def full(fs):
    return " AND ".join(f if f in ("CELLAR", "ROOF") else f"{f} FLOOR" for f in fs) + " PLAN"


def short(fs):
    return " & ".join(fs) + " PLANS"


class TheFloorsAreCompared(unittest.TestCase):
    def settle(self, a, b):
        return B.settle({"title_block": a, "drawing_list": b})

    def test_the_same_floors_in_other_words_settle_and_others_never_do(self):
        pairs = list(itertools.combinations(FLOORS, 2))
        for x, y in itertools.product(pairs, pairs):
            for trade in ("PLUMBING - ", "MECHANICAL "):
                got = self.settle(trade + full(x), trade + short(y))
                with self.subTest(block=full(x), list=short(y)):
                    self.assertEqual(got["status"], "settled" if x == y else "conflict")
                    self.assertEqual(got["title"], trade + full(x) if x == y else None)

    def test_the_name_that_says_its_floors_plainly_is_kept(self):
        got = self.settle("PLUMBING 4TH & ROOF PLANS", "PLUMBING - 4TH FLOOR AND ROOF PLAN")
        self.assertEqual((got["status"], got["title"]), ("settled", "PLUMBING - 4TH FLOOR AND ROOF PLAN"))

    def test_a_run_of_floors_is_not_its_two_ends(self):
        self.assertEqual(self.settle("2ND AND 4TH FLOOR PLAN", "2ND - 4TH PLANS")["status"], "conflict")
        self.assertEqual(self.settle("2ND THRU 4TH FLOOR PLAN", "2ND & 4TH PLANS")["status"], "conflict")

    def test_another_kind_of_plan_of_the_same_floors_still_differs(self):
        self.assertEqual(self.settle("4TH FLOOR AND ROOF PLAN", "4TH & ROOF DEMOLITION PLANS")["status"], "conflict")


def page(n, number, title):
    return {"page_id": str(n), "page_number": n, "sheet_number": number, "sheet_title": title, "title_read": {"status": "single"}}


class TheLettersArePartOfTheNumber(unittest.TestCase):
    ARCH = [page(1, "A-101.00", "1ST FLOOR PLAN"), page(2, "A-102.00", "2ND FLOOR PLAN")]

    def pair(self, *more):
        got = S.pair_by_level([*self.ARCH, *more], disc="S", arch="A")
        return [p["s"]["sheet_number"] for p in got["pairs"]], {r["page"]["sheet_number"]: r["reason"] for r in got["refused"]}

    def test_a_demolition_sheet_of_the_same_digits_does_not_drop_the_framing_plan(self):
        pairs, refused = self.pair(page(3, "S-101.01", "1ST FLOOR FRAMING PLAN"), page(4, "S-102.01", "2ND FLOOR FRAMING PLAN"),
                                   page(5, "DM-101.01", "DEMOLITION CELLAR THRU ROOF FRAMING PLANS"))
        self.assertEqual(pairs, ["S-101.01", "S-102.01"])
        self.assertIn("demolition", refused["DM-101.01"])

    def test_two_pages_of_one_number_are_still_not_chosen_between(self):
        for other in ("S-101.02", "ST-101.01", "S-101.01"):
            pairs, refused = self.pair(page(3, "S-101.01", "1ST FLOOR FRAMING PLAN"), page(4, other, "1ST FLOOR FRAMING PLAN"))
            self.assertEqual(pairs, [], other)
            self.assertIn("2 pages", refused["S-101.01"])


if __name__ == "__main__":
    unittest.main()
