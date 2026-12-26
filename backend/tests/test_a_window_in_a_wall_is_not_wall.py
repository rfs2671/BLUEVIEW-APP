"""A WINDOW DRAWN IN A WALL IS NOT WALL (ruled 2026-12-23, walls on any set; lib.plan_walls.window_stretches).

Layered set B draws its exterior walls' two faces straight through every window: the pair never breaks, so 63 to
72 ft of windows per floor were counted as wall. What marks the window is the wall's OWN FILL: the hatch stops at the
jambs and a frame or glass is drawn between (lines along the wall, inside its faces). Set A stops the faces at the
jambs, so its windows were already cut.

  * SOLID FEET END where the wall's fill ends and a frame or glass line is drawn inside the faces, whatever the layer
    of either is called. The stretch is a window: the piece is cut there and the wall runs on past it as an opening
    (opening_lf: gross = lf + opening_lf, lf is solid), the window also named in not_counted with its length.
  * Only a FILLED wall is cut, at a stretch at least WINDOW_MIN_IN long, and only by lines that lie within the
    stretch: a wall drawn with a middle line its whole length is not cut where its hatch happens to stop.

INVARIANT: the solid feet and the windows named add up to the run's length before the cut.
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
Y, T = 300.0, 10.0            # a 10" exterior wall


def faces(x0, x1, layer="A-Wall"):
    return G._draw(layer, G._seg(x0, Y, x1, Y), G._seg(x0, Y + T * Q, x1, Y + T * Q))


def fill(x0, x1, step=3.0, layer="A-Wall"):
    """The wall's own hatch: short strokes across it, evenly spaced."""
    xs, x = [], x0 + 1.0
    while x < x1 - 0.5:
        xs.append(G._seg(x, Y + 0.5, x, Y + T * Q - 0.5))
        x += step
    return G._draw(layer, *xs)


def glass(x0, x1, layer="A-Glaz"):
    m = Y + T * Q / 2
    return G._draw(layer, G._seg(x0, m - 1.5, x1, m - 1.5), G._seg(x0, m + 1.5, x1, m + 1.5),
                   G._seg(x0, Y, x0, Y + T * Q), G._seg(x1, Y, x1, Y + T * Q))


def read(dr, words=()):
    return G.read(dr, list(words), widest_door_in=36.0, legend_thicknesses=[10.0])


def h_walls(res):
    return sorted((w for w in res["walls"] if w["axis"] == "h"), key=lambda w: w["from_pt"])


def windows(res):
    return [n for n in res["not_counted"] if n["why"].startswith("window")]


# a 30 ft run: filled 100-300, a 68" window 300-402, filled 402-640
RUN = (100.0, 640.0)
WIN = (300.0, 402.0)


class AWindowInAWallIsNotWall(unittest.TestCase):

    def test_the_window_is_cut_out_and_named(self):
        res = read([faces(*RUN), fill(RUN[0], WIN[0]), fill(WIN[1], RUN[1]), glass(*WIN)])
        lf = sum(w["lf"] for w in h_walls(res))
        self.assertAlmostEqual(lf, ((RUN[1] - RUN[0]) - (WIN[1] - WIN[0])) / Q / 12, delta=0.1)
        self.assertEqual(len(windows(res)), 1)
        self.assertAlmostEqual(windows(res)[0]["lf"], (WIN[1] - WIN[0]) / Q / 12, delta=0.1)

    def test_the_cut_runs_jamb_to_jamb_not_frame_to_frame(self):
        # layered set B: the fill stops at the jamb, a 2" frame box sits at each jamb and the glass runs between the
        # boxes. The window is the masonry opening (the hand count's 6'-0"), never the glass's 5'-8"
        m, b = Y + T * Q / 2, 3.0
        box = lambda x0, x1: G._draw("A-Glaz", G._seg(x0, m - 3, x1, m - 3), G._seg(x0, m + 3, x1, m + 3))
        dr = [faces(*RUN), fill(RUN[0], WIN[0]), fill(WIN[1], RUN[1]), box(WIN[0], WIN[0] + b),
              box(WIN[1] - b, WIN[1]), glass(WIN[0] + b, WIN[1] - b)]
        res = read(dr)
        self.assertEqual(len(windows(res)), 1)
        self.assertAlmostEqual(windows(res)[0]["lf"], (WIN[1] - WIN[0]) / Q / 12, delta=0.02)
        # solid + window = gross: the run's length before the cut
        gross = sum(w["lf"] + w["opening_lf"] for w in h_walls(res))
        self.assertAlmostEqual(gross, (RUN[1] - RUN[0]) / Q / 12, delta=0.05)
        self.assertAlmostEqual(sum(w["lf"] for w in h_walls(res)) + windows(res)[0]["lf"], gross, delta=0.02)

    def test_a_window_at_the_end_of_a_run_stays_in_its_gross(self):
        # a corner window: the run's faces stop at its far jamb, no wall beyond it to join to
        res = read([faces(RUN[0], WIN[1]), fill(RUN[0], WIN[0]), glass(*WIN)])
        ws = h_walls(res)
        self.assertEqual(len(windows(res)), 1)
        self.assertAlmostEqual(sum(w["lf"] for w in ws), (WIN[0] - RUN[0]) / Q / 12, delta=0.05)
        self.assertAlmostEqual(sum(w["lf"] + w["opening_lf"] for w in ws), (WIN[1] - RUN[0]) / Q / 12, delta=0.05)

    def test_the_takeoff_says_which_feet_it_shows(self):
        from lib import plan_takeoff_trades as tt
        d, w = G.tag("2", 200, Y - 50, leader_to=(200, Y + T * Q / 2))
        res = G.read([faces(*RUN), fill(RUN[0], WIN[0]), fill(WIN[1], RUN[1]), glass(*WIN), d], [w],
                     widest_door_in=36.0, legend_thicknesses=[10.0])
        out = tt.wall_lines(G._rows(res), [], {})
        gross = [l for l in out.lines if l.basis.startswith("Gross LF (") and l.item == "Wall type 2"]
        self.assertEqual(len(gross), 1, [(l.item, l.basis) for l in out.lines])
        self.assertAlmostEqual(gross[0].qty, (RUN[1] - RUN[0]) / Q / 12, delta=0.05)
        solid = ((RUN[1] - RUN[0]) - (WIN[1] - WIN[0])) / Q / 12
        self.assertIn(f"solid wall {round(solid, 2):g} LF", gross[0].note)
        self.assertIn(f"{round((WIN[1] - WIN[0]) / Q / 12, 2):g} LF windows", gross[0].note)

    def test_whatever_the_glass_layer_is_called(self):
        res = read([faces(*RUN), fill(RUN[0], WIN[0]), fill(WIN[1], RUN[1]), glass(*WIN, layer="0")])
        self.assertEqual(len(windows(res)), 1)

    def test_an_unfilled_wall_is_cut_only_by_a_layer_named_for_glass(self):
        # (2026-12-24: glass drawn on a glazing layer is a window whatever the wall's fill; a line of an unknown layer is not)
        res = read([faces(*RUN), glass(*WIN)])
        self.assertAlmostEqual(sum(w["lf"] for w in h_walls(res)), ((RUN[1] - RUN[0]) - (WIN[1] - WIN[0])) / Q / 12, delta=0.05)
        # (2026-12-25, changed on purpose: panes closed by a jamb from face to face at both ends are a window whatever their layer -
        # drawn on the wall's own layer they were counted solid; two loose lines on an unknown layer are still none)
        res = read([faces(*RUN), glass(*WIN, layer="0")])
        self.assertAlmostEqual(sum(w["lf"] for w in h_walls(res)), ((RUN[1] - RUN[0]) - (WIN[1] - WIN[0])) / Q / 12, delta=0.05)
        m = Y + T * Q / 2
        res = read([faces(*RUN), G._draw("0", G._seg(WIN[0], m - 1.5, WIN[1], m - 1.5), G._seg(WIN[0], m + 1.5, WIN[1], m + 1.5))])
        self.assertAlmostEqual(sum(w["lf"] for w in h_walls(res)), (RUN[1] - RUN[0]) / Q / 12, delta=0.05)
        self.assertEqual(windows(res), [])

    def test_where_the_fill_stops_with_nothing_drawn_it_is_still_wall(self):
        res = read([faces(*RUN), fill(RUN[0], WIN[0]), fill(WIN[1], RUN[1])])
        self.assertAlmostEqual(sum(w["lf"] for w in h_walls(res)), (RUN[1] - RUN[0]) / Q / 12, delta=0.05)
        self.assertEqual(windows(res), [])

    def test_a_middle_line_the_whole_length_is_not_glass(self):
        m = Y + T * Q / 2
        mid = G._draw("A-Wall", G._seg(RUN[0], m, RUN[1], m))
        res = read([faces(*RUN), fill(RUN[0], WIN[0]), fill(WIN[1], RUN[1]), mid])
        self.assertEqual(windows(res), [])

    def test_a_short_unfilled_stretch_is_not_a_window(self):
        res = read([faces(*RUN), fill(RUN[0], 300), fill(318, RUN[1]), glass(300, 318)])   # 12": under WINDOW_MIN_IN
        self.assertEqual(windows(res), [])

    def test_a_solid_filled_column_in_the_wall_is_not_a_window(self):
        # a concrete column drawn inside the wrap: its outline runs along the wall and the wall's hatch stops at it
        col = G._draw("S-COLS", G._seg(WIN[0], Y + 2, WIN[1], Y + 2), G._seg(WIN[1], Y + 2, WIN[1], Y + T * Q - 2),
                      G._seg(WIN[1], Y + T * Q - 2, WIN[0], Y + T * Q - 2), G._seg(WIN[0], Y + T * Q - 2, WIN[0], Y + 2))
        poche = dict(G._draw("CONCRETE", G._seg(WIN[0], Y + 2, WIN[1], Y + 2), G._seg(WIN[1], Y + 2, WIN[1], Y + T * Q - 2)),
                     filled=True, colour=(0, 0, 0))
        poche["rect"] = (WIN[0], Y + 2, WIN[1], Y + T * Q - 2)
        res = read([faces(*RUN), fill(RUN[0], WIN[0]), fill(WIN[1], RUN[1]), col, poche])
        self.assertEqual(windows(res), [])

    def test_the_type_reaches_past_the_window(self):
        d, w = G.tag("3", 200, Y - 50, leader_to=(200, Y))
        res = read([faces(*RUN), fill(RUN[0], WIN[0]), fill(WIN[1], RUN[1]), glass(*WIN), d], [w])
        self.assertEqual({(x["status"], x.get("type")) for x in h_walls(res)}, {("typed", "3")})
        # one wall past its window: the window is its opening (gross = lf + opening_lf), never its length
        self.assertAlmostEqual(sum(x["opening_lf"] for x in h_walls(res)), (WIN[1] - WIN[0]) / Q / 12, delta=0.1)


class SolidAndWindowsAddUp(unittest.TestCase):

    def test_over_random_runs(self):
        rnd = random.Random(1223)
        for _ in range(20):
            x, dr, wins = 100.0, [], 0.0
            pieces = []
            for _k in range(rnd.randint(1, 4)):
                n = rnd.uniform(40, 140)
                pieces.append((x, x + n))
                x += n
                g = rnd.uniform(40, 120)
                dr.append(glass(x, x + g))
                wins += g
                x += g
            n = rnd.uniform(40, 140)
            pieces.append((x, x + n))
            x += n
            dr += [faces(100.0, x)] + [fill(a, b) for a, b in pieces]
            res = read(dr)
            solid = sum(w["lf"] for w in h_walls(res))
            named = sum(n_["lf"] for n_ in windows(res))
            self.assertAlmostEqual(solid + named, (x - 100.0) / Q / 12, delta=0.1)
            self.assertAlmostEqual(named, wins / Q / 12, delta=0.1)


if __name__ == "__main__":
    unittest.main()
