"""ONE QUESTION, ONE LOOK, CHOICES THAT CAN BE TOLD APART (2026-12-24; lib.plan_wall_legend.apply, lib.plan_layer_questions,
lib.plan_walls.mark_fill).

A question holds only walls of one thickness and one body: a wall is filled as concrete when the fill is spread through its
depth, not when a neighbour's hatch lies along its edge, and one solid shape on a concrete layer fills it as hatching does.
Two choices whose title, thickness and rating read the same show the first legend layer that differs, and the legend is
pictured. A choice is pre-filled only when everything the question shows agrees with it.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_an_answer_stands_wall_by_wall as A  # noqa: E402
import test_every_wall_line_ends_somewhere as E  # noqa: E402
from lib import plan_layer_questions as lq  # noqa: E402

G = E.G


def strokes(layer, x0, x1, y0, y1, step=3.0):
    out, x = [], x0
    while x < x1:
        out.append(G._draw(layer, G._seg(x, y0, x + 1.0, y1)))
        x += step
    return out


def solid(layer, x0, y0, x1, y1):
    d = G._draw(layer, G._seg(x0, y0, x1, y0), G._seg(x1, y0, x1, y1), G._seg(x1, y1, x0, y1), G._seg(x0, y1, x0, y0))
    return dict(d, filled=True)


class TheBodyOfAWall(unittest.TestCase):

    def fills(self, *more):
        return [{w.get("fill") for w in res["walls"]} for _f, res in E.everywhere([E.hb(300, 300, 600, 12.0), *more], [])]

    def test_hatching_through_its_depth(self):
        self.assertEqual({frozenset(x) for x in self.fills(*strokes("CONCRETE", 302, 598, 303, 315))}, {frozenset({"concrete"})})

    def test_a_neighbours_hatch_along_its_edge(self):
        # the hatch of the wall behind it reaches one point into its band
        self.assertEqual({frozenset(x) for x in self.fills(*strokes("CONCRETE", 302, 598, 316, 318))}, {frozenset({None})})

    def test_one_solid_shape(self):
        self.assertEqual({frozenset(x) for x in self.fills(solid("CONCRETE", 300, 300, 600, 318))}, {frozenset({"concrete"})})

    def test_a_solid_column_in_a_long_wall_fills_it_not(self):
        self.assertEqual({frozenset(x) for x in self.fills(solid("CONCRETE", 420, 300, 450, 318))}, {frozenset({None})})


SAME_A = A.entry("2", "EXTERIOR STUD WALL", '4" EIFS STUCCO, 5/8" GYPSUM BOARD EACH SIDE OF 6" STL STUDS', 11.25)
SAME_B = A.entry("3", "EXTERIOR STUD WALL", '4" RIGID INSULATION, 5/8" GYPSUM BOARD EACH SIDE OF 6" STL STUDS', 11.25)
CONC = A.entry("8", "CONCRETE WALL", '10" POURED CONCRETE WALL', 11.0)


class ChoicesThatReadTheSame(unittest.TestCase):

    def test_the_first_layer_that_differs_is_shown_with_the_legend(self):
        rows = A.rows_of([A.wall(1, thick=11.25)], [SAME_A, SAME_B])
        u = A.ask(rows)[0]
        q = lq.person_question(u, {}, 1, 1)
        texts = {c["value"]: c["text"] for c in q["choices"]}
        self.assertIn("EIFS", texts["2"])
        self.assertIn("RIGID INSULATION", texts["3"])
        self.assertNotIn("GYPSUM", texts["2"])
        self.assertGreaterEqual(len([t for t in lq.crop_targets(u) if t.get("box")]), 2)

    def test_choices_that_read_apart_are_left_short(self):
        rows = A.rows_of([A.wall(1, thick=6.0)], [A.STUD, A.entry("4", "SHAFT WALL PARTITION", '1" LINER', 6.0)])
        self.assertNotIn("GYPSUM", " ".join(c["text"] for c in lq.person_question(A.ask(rows)[0], {}, 1, 1)["choices"]))


class MaterialAndPrefill(unittest.TestCase):

    def test_a_wall_not_filled_is_not_offered_concrete_beside_a_framed_type(self):
        rows = A.rows_of([A.wall(1, thick=11.25), A.wall(2, thick=11.25, fill="concrete")], [SAME_A, CONC])
        got = {u["fill"]: set(u["options"]) for u in A.ask(rows)}
        self.assertEqual(got, {None: {"2"}, "concrete": {"8"}})

    def test_the_prefill_never_goes_against_its_own_evidence(self):
        rows = A.rows_of([A.wall(1, thick=11.25)], [SAME_A])
        u = A.ask(rows)[0]
        self.assertEqual(lq._thick_prefill(u), "2")
        same = {"tag": "2", "lf": 5.0, "n": 1, "sheets": ["A-1"], "offered": True}
        self.assertEqual(lq._thick_prefill(dict(u, elsewhere=[same])), "2")
        other = dict(same, tag="3", offered=False)
        self.assertIsNone(lq._thick_prefill(dict(u, elsewhere=[same, other])))
        self.assertIsNone(lq._thick_prefill(dict(u, suggested={"2": 4.0}, elsewhere=[other])))


if __name__ == "__main__":
    unittest.main()
