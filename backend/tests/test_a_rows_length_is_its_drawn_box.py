"""A ROW'S LENGTH IS ITS DRAWN BOX (lib.plan_walls_area.box_gap_ft): gross may differ from the drawn box along the axis
only by the corner squares the corner-square rule adds. The instrument that lists the offenders over every row of a
set; here it is shown to catch a length its box does not draw, and to pass a corner square."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_walls_area as A  # noqa: E402

PPI = 1.5


def row(rect, lf, **kw):
    return {"page_id": "p", "status": "typed", "payload": dict(kind="wall", axis="v", rect=rect, lf=lf, **kw)}


class ARowsLengthIsItsDrawnBox(unittest.TestCase):

    def test_a_length_past_the_box_is_an_offender(self):
        r = row([0, 0, 17, 88.9], 5.55)                    # the drawn box is 4.94 ft: 0.61 ft not drawn
        got = A.box_offenders([r], lambda _r: PPI)
        self.assertEqual([o["ft"] for o in got], [0.61])

    def test_a_corner_square_explains_its_feet(self):
        r = row([0, 0, 17, 88.9], 5.55, corner_lf=0.61)
        self.assertEqual(A.box_offenders([r], lambda _r: PPI), [])

    def test_a_corner_trim_explains_a_shorter_row(self):
        r = row([0, 0, 17, 88.9], 4.33, corner_trim_lf=0.61)
        self.assertEqual(A.box_offenders([r], lambda _r: PPI), [])
        r = row([0, 0, 17, 88.9], 4.0, corner_trim_lf=0.61)    # 0.33 ft shorter than the trim explains
        self.assertEqual([o["ft"] for o in A.box_offenders([r], lambda _r: PPI)], [-0.33])

    def test_a_trim_of_the_joint_alone_leaves_the_row_at_its_box(self):
        r = row([0, 0, 17, 88.9], 4.94, corner_trim_lf=0.39)
        self.assertEqual(A.box_offenders([r], lambda _r: PPI), [])

    def test_a_corner_square_inside_the_box_is_no_offence(self):
        # the square is one of the row's own pieces: the row is its box, the square explains nothing beyond it
        r = row([0, 0, 17, 88.9], 4.94, corner_lf=1.5)
        self.assertEqual(A.box_offenders([r], lambda _r: PPI), [])

    def test_openings_count_in_the_gross(self):
        r = row([0, 0, 17, 180.0], 8.0, opening_lf=2.0)    # 10 ft box: 8 ft solid + a 2 ft doorway
        self.assertEqual(A.box_offenders([r], lambda _r: PPI), [])


if __name__ == "__main__":
    unittest.main()
