"""A SET IS ASKED EIGHT WALL QUESTIONS AT MOST, whatever their kind (ruled 2026-12-24): apartments, cores, wall types and the
floor question share the eight places. What is not asked is said, stays out of every confirmed figure, and is asked when a
place comes free. No drawing, no database.

  python -m pytest tests/test_a_set_is_asked_eight_wall_questions.py
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_wall_confirm as wc  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402


def a_floor(n):
    """`n` apartments of the 2nd floor, each with one unproven wall; the longest wall is in the last."""
    names = [f"2{chr(65 + i)}" for i in range(n)]
    rows = [F.oracle(15, [([a], 100 + 600 * i, 100) for i, a in enumerate(names)])]
    return rows + [F.wall(15, 90 + 600 * i, 90, status="unproven", lf=20.0 + 3 * i, measured="P1A") for i in range(n)]


def answered(units, value="yes"):
    return {u["id"]: wc.make_answer("P", "C", u, value, user_id="u1", name="Dana", role="pm", now=datetime(2026, 12, 24, tzinfo=timezone.utc))
            for u in units}


class EightAtMost(unittest.TestCase):

    def test_whatever_the_count_no_more_than_eight_are_asked_and_the_rest_are_named(self):
        for n in (1, 7, 8, 9, 14):
            q = wc.questions(a_floor(n), {})
            self.assertEqual(len(q["questions"]), min(n, 8), n)
            self.assertEqual(len(q["not_asked"]), max(0, n - 8), n)

    def test_the_longest_unproven_walls_are_asked_first(self):
        q = wc.questions(a_floor(12), {})
        self.assertEqual({u["name"] for u in q["questions"]}, {f"2{c}" for c in "EFGHIJKL"})
        self.assertEqual({u["what"] for u in q["not_asked"]}, {f"apartment 2{c} on A-15" for c in "ABCD"})

    def test_a_place_not_asked_is_in_no_confirmed_figure_and_says_why(self):
        rows = a_floor(12)
        eight = wc.questions(rows, {})["questions"]
        t = wc.takeoff(rows, answered(eight))
        self.assertEqual((t["questions_left"], len(t["not_asked"])), (0, 4))
        self.assertEqual([f["left"] for f in t["floors"]], [4])                       # the floor is not finished
        self.assertIn("4 more places are not proven and not asked", wc.headline(t))
        units = wc.questions(rows, answered(eight))["units"]
        self.assertEqual(sum(1 for u in units if u["reason"] == wc.WALLS_NOT_ASKED), 4)

    def test_a_given_answer_stays_listed_and_stands(self):
        rows = a_floor(12)
        first = wc.questions(rows, {})["questions"][:3]
        q = wc.questions(rows, answered(first))
        self.assertTrue({u["id"] for u in first} <= {u["id"] for u in q["questions"]})
        self.assertEqual(sum(1 for u in q["questions"] if u.get("answer")), 3)


if __name__ == "__main__":
    unittest.main()
