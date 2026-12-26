"""AN APARTMENT ON FLOOR 10 AND UP IS AN APARTMENT (2026-12-23).

The layerless wall reader found an apartment's printed name with a pattern of ONE digit and one letter: 10A, 12C,
101 and 1203 were never apartments, so a building's top floors had no apartment questions and no floor from their
names. There is now ONE rule for an apartment's name, lib.plan_wall_confirm.APARTMENT_NAME, read by both the marks
on the plan (lib.plan_walls_unlayered.apartment_marks) and the floor a name says (plan_wall_confirm._floors_of).

A floor number and a letter (3M, 12B) needs a # beside it, as before. A BARE number (101, 1203) can also be a room
number, a dimension or a column, so it is an apartment only with more proof from the drawing: an apartment word
beside it (APT, UNIT, APARTMENT) or an area line under it (SQ. FT.). A door is not read as proof yet: a bare number
with only a door beside it is not an apartment, so it is asked about, never assumed.
"""
from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_wall_confirm as wc  # noqa: E402
from lib import plan_walls_unlayered as U  # noqa: E402

BOX = (0, 0, 2000, 2000)


def b(t, x, y, w=20):
    return (t, x, y, x + w, y + 8, "ltr")


def names(boxes):
    return [a["name"] for a in U.apartment_marks(boxes, BOX)]


class AFloorAndALetter(unittest.TestCase):
    def test_two_digit_floors_are_apartments(self):
        boxes = [b("UNIT", 100, 100), b("#", 140, 100), b("10A", 150, 100),
                 b("APT", 100, 300), b("#", 140, 300), b("12C", 150, 300)]
        self.assertEqual(names(boxes), ["10A", "12C"])

    def test_a_hash_written_against_the_name_is_the_hash(self):
        self.assertEqual(names([b("UNIT", 100, 100), b("#12C", 140, 100)]), ["12C"])

    def test_the_typical_sheets_list_keeps_two_digit_floors(self):
        got = U.apartment_marks([b("#", 125, 291), b("9A,10A,11A", 135, 300, 60)], BOX)
        self.assertEqual(got[0]["names"], ["9A", "10A", "11A"])

    def test_no_hash_is_still_no_apartment(self):
        # the Light & Air table's "APT 12C" sits beside the drawing with no #
        self.assertEqual(names([b("APT", 100, 100), b("12C", 130, 100)]), [])

    def test_three_digits_and_a_letter_are_not_a_floor(self):
        self.assertEqual(names([b("#", 140, 100), b("123A", 150, 100)]), [])


class ABareNumberNeedsProof(unittest.TestCase):
    def test_an_apartment_word_proves_it(self):
        self.assertEqual(names([b("APT.", 100, 100), b("#", 135, 100, 6), b("1203", 145, 100)]), ["1203"])

    def test_an_area_line_proves_it(self):
        boxes = [b("#", 135, 100, 6), b("101", 145, 100), b("524", 130, 125), b("SQ.", 160, 125), b("FT.", 185, 125)]
        self.assertEqual(names(boxes), ["101"])

    def test_the_area_figure_is_not_an_apartment(self):
        boxes = [b("UNIT", 100, 80), b("#", 135, 100, 6), b("524", 145, 100), b("SQ.", 175, 100), b("FT.", 200, 100)]
        self.assertEqual(names(boxes), [])

    def test_a_hash_after_the_number_does_not(self):
        self.assertEqual(names([b("APT", 100, 100), b("101", 125, 100), b("#", 150, 100, 6)]), [])

    def test_a_hash_alone_does_not(self):
        # "ROOM # 101", a door number, a keynote: a hash and a number are not an apartment
        self.assertEqual(names([b("#", 135, 100, 6), b("101", 145, 100)]), [])

    def test_a_number_alone_does_not(self):
        self.assertEqual(names([b("APT", 100, 100), b("101", 145, 100), b("SQ.", 160, 125)]), [])

    def test_proof_far_away_does_not(self):
        self.assertEqual(names([b("#", 135, 100, 6), b("101", 145, 100), b("APT", 900, 900), b("SQ.", 900, 1200)]), [])

    def test_a_bare_number_in_a_list_needs_the_proof_too(self):
        self.assertEqual(names([b("#", 125, 300, 6), b("501,601", 135, 300, 50)]), [])
        self.assertEqual(names([b("UNIT", 90, 300), b("#", 125, 300, 6), b("501,601", 135, 300, 50)]), ["501"])


class OneRuleForTheNameAndTheFloor(unittest.TestCase):
    def test_the_floor_a_name_says(self):
        for n, f in (("3M", 3), ("10A", 10), ("12C", 12), ("101", 1), ("1203", 12), ("10-A", 10)):
            self.assertEqual(wc.apartment_floor(n), f, n)
        for n in ("PH1", "C12", "123A", "12", "12345", "A10", "", "1A2"):
            self.assertIsNone(wc.apartment_floor(n), n)

    def test_a_tenth_floor_drawing_is_floor_10_by_its_names(self):
        self.assertEqual(wc.drawing_floors("", None, ["10A", "10B"]), [10])
        self.assertEqual(wc.drawing_floors("", None, ["1001", "1002"]), [10])

    def test_every_mark_on_the_plan_has_the_floor_the_shared_rule_reads(self):
        # THE IDENTITY: a name is an apartment on the plan only when the one rule gives it a floor
        rnd = random.Random(1210)
        alphabet = "0123456789ABCMZ-#,"
        for _ in range(4000):
            tok = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(1, 7)))
            boxes = [b("APT", 90, 100), b("#", 130, 100, 6), b(tok, 140, 100, 40), b("SQ.", 140, 120), b("FT.", 165, 120)]
            for a in U.apartment_marks(boxes, BOX):
                for n in a["names"]:
                    self.assertIsNotNone(wc.apartment_floor(n), (tok, n))

    def test_the_reader_has_no_pattern_of_its_own(self):
        self.assertIs(U.APT_TAG, wc.APARTMENT_NAME)


if __name__ == "__main__":
    unittest.main()
