"""A YES ABOUT A LAYER ONLY ADDS WALLS (2026-12-24; lib.plan_walls.floor_walls, inner_lines, leave_a_row, mark_fill).

  * the walls read off the wall layers are the same before and after a person says another layer draws walls too: none is
    paired again, made thinner, split or untyped, whatever that layer draws beside, inside or across them;
  * what the layer draws in a counted wall is that wall's own line, named with its feet and never counted again; what it
    draws where no wall stands is added; the two together are all it drew;
  * a drawing on a wall layer always leaves a row: a drawing with nothing readable is refused by name;
  * a wall that a concrete fill layer fills says so, a wall beside the fill does not.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_layer_is_named_or_asked as G  # noqa: E402

Q = G.Q
X = "A-FULL HT"


def pair(layer, ax, c, a, b, t):
    p = (lambda u, v: (u, v)) if ax == "h" else (lambda u, v: (v, u))
    return G._draw(layer, G._seg(*p(a, c), *p(b, c)), G._seg(*p(a, c + t * Q), *p(b, c + t * Q)))


def key(w):
    return w["axis"], tuple(map(tuple, w["pieces"])), w["lf"], w["thick_in"], w["status"], w["type"]


def plan(rng):
    """(drawings, words) on the wall layer; [(axis, c, a, b, t)] of its walls."""
    dr, ws, walls = [], [], []
    for k in range(4):
        y, x0, n, t = 200 + 220 * k, 200 + rng.randint(0, 60), rng.randint(120, 260), rng.choice([4.0, 6.0, 10.0])
        dr.append(pair("A-WALL", "h", y, x0, x0 + n * Q, t))
        walls.append(("h", y, x0, x0 + n * Q, t))
        if rng.random() < .6:
            d, w = G.tag("P2", x0 + 60, y + 70, leader_to=(x0 + 60, y + t * Q))
            dr, ws = dr + [d], ws + [w]
    return dr, ws, walls


def other(rng, walls):
    """What the asked layer draws: lines in, along and across the walls, and walls of its own."""
    dr = []
    for ax, y, a, b, t in walls:
        what = rng.choice(["inside", "face", "beside", "across", "none"])
        if what == "inside":
            dr.append(pair(X, "h", y + 0.25 * t * Q, a + 5, b - 5, 0.5 * t))
        elif what == "face":
            dr.append(pair(X, "h", y - 1.0, a, b, t))
        elif what == "beside":
            dr.append(pair(X, "h", y + t * Q, a, b, 5.0))
        elif what == "across":
            dr.append(pair(X, "v", (a + b) / 2, y - 60, y + 60, 6.0))
    dr.append(pair(X, "v", 1200 + rng.randint(0, 100), 300, 300 + 180 * Q, 6.0))
    return dr


class AYesOnlyAdds(unittest.TestCase):

    def test_no_wall_read_before_the_answer_changes_with_it(self):
        for seed in range(40):
            rng = random.Random(seed)
            dr, ws, walls = plan(rng)
            dr += other(rng, walls)
            kw = dict(widest_door_in=36.0, legend_tags={"P2": 6.0}, legend_thicknesses=[4.0, 6.0, 10.0])
            before, after = G.read(dr, ws, **kw), G.read(dr, ws, wall_layers=(X,), **kw)
            a, b = {key(w) for w in before["walls"]}, {key(w) for w in after["walls"]}
            self.assertFalse(a - b, seed)
            self.assertGreaterEqual(round(sum(k[2] for k in b - a), 1), 14.9, seed)      # (its own 15 ft wall is added)

    def test_the_added_feet_stand_on_no_counted_wall(self):
        for seed in range(40):
            rng = random.Random(100 + seed)
            dr, ws, walls = plan(rng)
            got = G.read(dr + other(rng, walls), ws, wall_layers=(X,), widest_door_in=36.0)["walls"]
            boxes = [(w, q) for w in got for q in w["pieces"]]
            for i, (w, q) in enumerate(boxes):
                for w2, r in boxes[i + 1:]:
                    ox, oy = min(q[2], r[2]) - max(q[0], r[0]), min(q[3], r[3]) - max(q[1], r[1])
                    self.assertFalse(ox > 1.0 and oy > 1.0, (seed, q, r))

    def test_what_the_layer_draws_in_a_counted_wall_is_named_with_its_feet(self):
        dr = [pair("A-WALL", "h", 200, 200, 560, 10.0), pair(X, "h", 203, 200, 560, 6.0), pair(X, "h", 700, 200, 560, 6.0)]
        res = G.read(dr, wall_layers=(X,), widest_door_in=36.0)
        self.assertEqual(sorted((w["thick_in"], w["lf"]) for w in res["walls"]), [(6.0, 20.0), (10.0, 20.0)])
        mine = [n for n in res["not_counted"] if n.get("layer") == X]
        self.assertEqual([round(n["lf"]) for n in mine], [20])
        self.assertFalse(res.get("unlisted_layers"))


class EveryDrawingLeavesARow(unittest.TestCase):

    def test_a_drawing_with_wall_lines_that_pair_into_nothing_is_refused_or_named(self):
        res = G.read([G._draw("A-WALL", G._seg(200, 200, 700, 200)), G._draw("A-WALL", G._seg(200, 600, 700, 600))])
        self.assertEqual(res["walls"], [])
        self.assertTrue(res["refused_viewports"] or res.get("not_measured"))
        self.assertAlmostEqual(sum(m["lf"] for m in res["not_measured"]), 2 * 500 / 18, delta=0.2)

    def test_a_drawing_with_tags_and_no_wall_lines_is_refused_by_name(self):
        d, w = G.tag("P2", 400, 400, leader_to=(400, 450))
        res = G.read([d, pair("A-WALL", "h", 200, 1200, 1500, 6.0)], [w],
                     sheet=G.Sheet(G.VP((0, 0, 900, 900), title="ROOF PLAN"), G.VP((1000, 0, 2000, 900))))
        self.assertEqual([r["title"] for r in res["refused_viewports"]], ["ROOF PLAN"])
        self.assertIn("wall-type tags", res["refused_viewports"][0]["why"])


class ConcreteFillIsSeen(unittest.TestCase):

    def test_only_the_wall_the_fill_is_in_is_filled(self):
        rng = random.Random(2)
        dots = [G._draw("A-CONC-FILL", G._seg(x, 200 + rng.uniform(1, 13), x + 0.8, 200 + rng.uniform(1, 13)))
                for x in [201 + 3 * k for k in range(118)]]
        dr = [pair("A-WALL", "h", 200, 200, 560, 10.0), pair("A-WALL", "h", 500, 200, 560, 10.0)]
        res = G.read(dr + dots, widest_door_in=36.0)
        self.assertEqual({w["pieces"][0][1]: w.get("fill") for w in res["walls"]}, {200.0: "concrete", 500.0: None})


if __name__ == "__main__":
    unittest.main()
