"""AN EMPTY LIST OF CROSSINGS NEVER READS AS "NOTHING CROSSES". Where the 3D did not work the crossings of a floor out, it says so, by floor, with the
reason ("not_crossed"). Made-up rows only."""
import os
import sys
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

import test_plan_model3d as T  # noqa: E402
from lib import plan_model3d as M, plan_model3d_heights as H  # noqa: E402


def lines(level, many):
    pid, number, _t = T.PAGES[level]
    drawn = [{"id": f"d{i}", "kind": "duct", "pts": [[150 + i % 900, 130 + i % 500], [200 + i % 900, 130 + i % 500]], "width_pt": 9.0, "system": "supply", "size": None} for i in range(many)]
    return {"_id": f"l{level}", "record_type": M.RECORD_LINES, "track": "filed", "trade": "mechanical", "sheet": "M-9", "page_id": "m9", "arch_page_id": pid, "arch_sheet": number, "level": level,
            "levels": [level], "registration": dict(T.SREG, dx=0.0, dy=0.0), "frame": "arch_page_pt", "lines": drawn}


def model(*rows):
    W, S, K, A = T.rows()
    return M.build_track("filed", wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A, level_record=T.LEVELS, registrations=T.REGS, line_rows=rows)


class WhereCrossingsAreNotWorkedOut(unittest.TestCase):
    def test_a_floor_with_too_many_lines_says_so_and_the_others_say_nothing(self):
        with patch.object(H, "MOST_PIECES", 20):
            m = model(lines("FLOOR_1", 4), lines("FLOOR_2", 60))
        self.assertEqual(m["not_crossed"], [{"level": "FLOOR_2", "said": "Crossings were not worked out on the 2nd floor: too many lines."}])
        self.assertFalse([c for c in m["ceiling"] if c["level"] == "FLOOR_2"])
        self.assertEqual(M.summary({"filed": m}, "p")["tracks"][0]["not_crossed"], m["not_crossed"])

    def test_a_floor_whose_heights_failed_says_that(self):
        with patch.object(H, "hang", side_effect=ValueError("no number")):
            m = model(lines("FLOOR_3", 3))
        self.assertEqual(m["not_crossed"], [{"level": "FLOOR_3", "said": "Crossings were not worked out on the 3rd floor: the app could not work out the heights of its lines."}])

    def test_a_sheet_whose_place_is_not_confirmed_is_named(self):
        m = model(dict(lines("FLOOR_1", 3), registration=dict(T.SREG, dx=0.0, dy=0.0, independently_confirmed=False)))
        self.assertEqual([u["level"] for u in m["not_crossed"]], ["FLOOR_1"])
        self.assertIn("Crossings with the lines of M-9 were not worked out on the 1st floor: the place of that sheet is not confirmed.", m["not_crossed"][0]["said"])

    def test_where_they_were_worked_out_nothing_is_said(self):
        self.assertEqual(model(lines("FLOOR_1", 4))["not_crossed"], [])


if __name__ == "__main__":
    unittest.main()
