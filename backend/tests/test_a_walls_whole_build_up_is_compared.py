"""A WALL'S WHOLE BUILD-UP IS COMPARED WITH THE LEGEND (2026-12-24; lib.plan_walls.lines_beside, lib.plan_wall_legend.apply).

A 16" wall of 12" concrete and 4" of insulation may be drawn as the heavy lines of the concrete and a light line on another
layer 4" outside them. Before a wall is said to be drawn otherwise than its type, the lines drawn along its face at the
distance of a layer the legend prints are taken with it; and what is said of a mismatch says what was measured.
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

G, Q = E.G, E.Q


def light(y, x0, x1, layer="THIN-LINE"):
    return G._draw(layer, G._seg(x0, y, x1, y))


class TheReaderHandsWhatIsDrawnAlongTheWall(unittest.TestCase):

    def beside(self, *more):
        d, w = E.tag("6", 500, 400, 500, 315)
        return [[[z["in"] for z in w.get("beside") or []] for w in res["walls"]]
                for _f, res in E.everywhere([E.hb(300, 300, 800, 10.0), d, *more], [w])]

    def test_a_light_line_outside_the_heavy_ones(self):
        self.assertEqual(self.beside(light(294, 294, 806)), [[[4.0]]] * 8)

    def test_one_that_does_not_run_its_length_or_annotates_is_none(self):
        for more in (light(294, 300, 500), light(294, 294, 806, "A-ANNO-DIMS"), light(294, 294, 806, "HATCH"), light(294, 294, 806, "A-DOOR")):
            self.assertEqual(self.beside(more), [[[]]] * 8)


TYPE = A.entry("1", "EXTERIOR CONCRETE WALL", '4" EPS; 12" POURED CONCRETE WALL', 16.0)


def rows(beside, thick=12.0, entry=TYPE):
    return A.rows_of([A.wall(1, "typed", entry[0].tag, thick=thick, **({"beside": beside} if beside else {}))], [entry])


class TheLegendIsComparedWithAllOfIt(unittest.TestCase):

    def test_the_printed_layer_closes_the_difference(self):
        r = rows([{"in": 4.0, "layer": "THIN-LINE"}])
        self.assertFalse(r[0]["payload"].get("legend_mismatch"))
        said = A.wt.Read(r, {}).of(r[0])
        self.assertEqual((said.type, said.why), ("1", ""))
        self.assertIn("drawn 1'-0\" between its two face lines", said.note)

    def test_a_line_at_no_printed_layers_distance_closes_nothing(self):
        self.assertTrue(rows([{"in": 3.0, "layer": "THIN-LINE"}])[0]["payload"].get("legend_mismatch"))
        # 4" is the right sum, but the legend prints no 4" layer
        other = A.entry("1", "EXTERIOR WALL", '6" EPS; 10" POURED CONCRETE WALL', 16.0)
        self.assertTrue(rows([{"in": 4.0, "layer": "THIN-LINE"}], entry=other)[0]["payload"].get("legend_mismatch"))

    def test_what_was_measured_is_said(self):
        r = rows([])
        self.assertTrue(r[0]["payload"].get("legend_mismatch"))
        q = lq.person_question(A.ask(r, kind=lq.MISMATCH_Q)[0], {}, 1, 1)
        self.assertIn("between the wall's two face lines", q["help"])
        self.assertIn("between its two face lines", A.wt.Read(r, {}).of(r[0]).why)


if __name__ == "__main__":
    unittest.main()
