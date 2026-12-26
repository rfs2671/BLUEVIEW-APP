"""A SHORT WALL BETWEEN TWO OPENINGS IS WALL (2026-12-24; lib.plan_walls.piers_of).

A closed box in a wall's own band, as thick as the wall, with only drawn openings between them, is that wall's pier,
whatever its length: counted. A box in line with a wall and nothing drawn between is named with its feet. A box in line with
no wall is column-like, and so is one the structural plan draws as a column. In every mirror, turn and drawing order.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_an_opening_is_never_solid_wall as O  # noqa: E402

E, G, Q = O.E, O.G, O.Q


class APierIsWall(unittest.TestCase):

    def test_a_pier_of_any_length_between_two_windows(self):
        for pier in (6.0, 9.0, 15.0, 24.0, 60.0):
            for t in (4.0, 6.0, 12.0):
                gaps = [(450.0, 540.0), (540.0 + pier, 630.0 + pier)]
                for layer in ("A-GLAZ", "WINDOW", "0"):                      # a window on a layer of any name
                    dr = [O.wall(gaps, t)] + [O.window(*g, t, layer) for g in gaps]
                    for _f, res in E.everywhere(dr, []):
                        self.assertAlmostEqual(O.solid(res), 420 / 18, delta=0.05, msg=(pier, t, layer))

    def test_a_row_of_piers(self):
        gaps = [(400.0 + 100 * i, 490.0 + 100 * i) for i in range(4)]
        dr = [O.wall(gaps, 6.0)] + [O.window(*g, 6.0) for g in gaps]
        for _f, res in E.everywhere(dr, []):
            self.assertAlmostEqual(O.solid(res), (600 - 360) / 18, delta=0.05)

    def test_a_box_in_line_with_a_wall_and_nothing_between_is_named_with_its_feet(self):
        dr = [O.wall([(450.0, 540.0), (555.0, 645.0)], 6.0)]
        for _f, res in E.everywhere(dr, []):
            self.assertAlmostEqual(O.solid(res), 405 / 18, delta=0.05)
            got = [n for n in E.named(res) if n["what"] == "box in line with a wall"]
            self.assertEqual([round(n["lf"], 2) for n in got], [round(15 / 18, 2)])

    def test_a_structural_column_there_is_no_pier(self):
        gaps = [(450.0, 540.0), (555.0, 645.0)]
        dr = [O.wall(gaps, 10.0)] + [O.window(*g, 10.0) for g in gaps]
        dr.append(G._draw("S-Cols", G._seg(540, 500, 555, 500), G._seg(555, 500, 555, 515), G._seg(555, 515, 540, 515), G._seg(540, 515, 540, 500)))
        for _f, res in E.everywhere(dr, []):
            self.assertAlmostEqual(O.solid(res), 405 / 18, delta=0.05)

    def test_a_box_standing_alone_is_column_like(self):
        dr = [E.hb(300, 300, 900, 6.0), E.box(500, 500, 520, 515)]
        for _f, res in E.everywhere(dr, []):
            self.assertAlmostEqual(O.solid(res), 600 / 18, delta=0.05)
            self.assertTrue([n for n in res["not_counted"] if "column-like" in n["why"]])
            self.assertFalse([n for n in E.named(res) if n["what"] == "box in line with a wall"])


if __name__ == "__main__":
    unittest.main()
