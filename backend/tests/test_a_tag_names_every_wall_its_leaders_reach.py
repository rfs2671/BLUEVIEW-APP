"""A TAG WITH SEVERAL LEADERS NAMES EVERY WALL A LEADER ENDS IN OR CROSSES (ruled 2026-12-23; lib.plan_walls.attach_all).

Layered set B draws its tags with two to four leaders, all of one length: its "3" diamond at a building corner has a
leader into the short leg AND one into the facade. Reading only the longest leader (and the others only when it reached
nothing) made the facade's type a coin toss between equal lengths. Each leader is attached on its own; the tag types
each distinct wall reached; two leaders into one wall are one tag; a leader that reaches nothing or several walls says
nothing while another names one; with none, the tag is unattached. A leg no leader reaches stays untyped (suggested
only, CORNER_TAG_IN).

PROPERTY, over invented L's, T's and crosses with 1-4 leaders of equal and unequal lengths, some ending in the band
and some crossing it, in all eight mirrors and turns and with the drawing order shuffled: a wall is typed by the tag
exactly when a leader's end or crossing lies in it.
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
T = 6.0 * Q
X, Y, LEG = 1000.0, 750.0, 200.0
CX, CY = X + T / 2, Y + T / 2


def faces(legs):
    """The paired face lines of walls meeting at the square [X, X+T] x [Y, Y+T], broken where a leg leaves it."""
    E, W, N, S = ("E" in legs), ("W" in legs), ("N" in legs), ("S" in legs)
    segs = []

    def side(fixed, lo_leg, hi_leg, lo, hi, gap_leg, horizontal):
        a0 = lo - LEG if lo_leg else lo
        a1 = hi + LEG if hi_leg else hi
        parts = [(a0, lo), (hi, a1)] if gap_leg else [(a0, a1)]
        for p0, p1 in parts:
            if p1 - p0 > 0.5:
                segs.append(G._seg(p0, fixed, p1, fixed) if horizontal else G._seg(fixed, p0, fixed, p1))
    if E or W:
        side(Y, W, E, X, X + T, N, True)
        side(Y + T, W, E, X, X + T, S, True)
    else:
        segs += [G._seg(X, Y, X + T, Y), G._seg(X, Y + T, X + T, Y + T)]
    if N or S:
        side(X, N, S, Y, Y + T, W, False)
        side(X + T, N, S, Y, Y + T, E, False)
    else:
        segs += [G._seg(X, Y, X, Y + T), G._seg(X + T, Y, X + T, Y + T)]
    return [G._draw("A-WALL", s) for s in segs]


def scene(rng):
    """(drawings, words, targets): a junction of 2-4 legs, a "2" diamond in its north-east inside, 1-4 leaders."""
    legs = set()
    while not (legs & {"E", "W"} and legs & {"N", "S"}):
        legs = {g for g in "EWNS" if rng.random() < 0.6}
    dx = rng.choice([24.0, 36.0, 50.0])
    dy = dx if rng.random() < 0.5 else rng.choice([24.0, 36.0, 50.0])      # equal leader lengths half the time
    cx, cy = X + T + dx, Y - dy
    half = 10.0
    segs = [G._seg(cx, cy - half, cx + half, cy), G._seg(cx + half, cy, cx, cy + half),
            G._seg(cx, cy + half, cx - half, cy), G._seg(cx - half, cy, cx, cy - half)]
    which = [k for k in ("down", "left", "up", "right") if rng.random() < 0.6] or [rng.choice(["down", "left"])]
    targets = []
    for k in which:
        over = rng.choice([0.0, 0.0, 14.0])                                   # some cross the band and go on
        if k == "down":
            segs.append(G._seg(cx, cy + half, cx, (Y + T + over) if over else CY))
            if "E" in legs:
                targets.append((cx, CY))
        elif k == "left":
            segs.append(G._seg(cx - half, cy, (X - over) if over else CX, cy))
            if "N" in legs:
                targets.append((CX, cy))
        elif k == "up":
            segs.append(G._seg(cx, cy - half, cx, cy - half - rng.choice([dy - half + T / 2, 30.0])))
        else:
            segs.append(G._seg(cx + half, cy, cx + half + rng.choice([dx - half + T / 2, 30.0]), cy))
    return faces(legs) + [G._draw(G.TAGS, *segs)], [("2", cx, cy)], targets, legs, which


def turns():
    out = []
    for k in range(4):
        for m in (False, True):
            def f(x, y, k=k, m=m):
                u, v = x - 1000.0, y - 750.0
                if m:
                    u = -u
                for _ in range(k):
                    u, v = -v, u
                return 1000.0 + u, 750.0 + v
            out.append(f)
    return out


def moved(dr, words, targets, f, rng):
    out = []
    for d in dr:
        items = [(it[0],) + ((f(*it[2]), f(*it[1])) if rng.random() < 0.5 else (f(*it[1]), f(*it[2]))) for it in d["items"]]
        rng.shuffle(items)
        xs = [v for it in items for v in (it[1][0], it[2][0])]
        ys = [v for it in items for v in (it[1][1], it[2][1])]
        out.append(dict(d, items=items, rect=(min(xs), min(ys), max(xs), max(ys))))
    rng.shuffle(out)
    return out, [(t, *f(x, y)) for t, x, y in words], [f(*p) for p in targets]


def typed_by_tag(res, targets):
    """[(holds a leader's target, the wall's type)] for every wall."""
    out = []
    for w in res["walls"]:
        hit = any(r[0] - 1.5 <= x <= r[2] + 1.5 and r[1] - 1.5 <= y <= r[3] + 1.5
                  for r in w["pieces"] for x, y in targets)
        out.append((hit, w.get("type")))
    return out


class ATagNamesEveryWallItsLeadersReach(unittest.TestCase):

    def test_over_invented_junctions_in_every_mirror_turn_and_drawing_order(self):
        rng = random.Random(20261223)
        n = 0
        for _case in range(36):
            dr, words, targets, legs, which = scene(rng)
            for f in turns():
                d2, w2, t2 = moved(dr, words, targets, f, rng)
                res = G.read(d2, w2, widest_door_in=36.0, legend_tags={"2": 6.0})
                got = typed_by_tag(res, t2)
                bad = [(h, t) for h, t in got if (t == "2") != h]
                self.assertEqual(bad, [], (sorted(legs), which, got))
                self.assertEqual(bool(res["unattached"]), not targets, (sorted(legs), which, res["unattached"]))
                n += 1
        self.assertEqual(n, 36 * 8)

    def test_a_corner_tag_with_a_leader_into_each_leg_types_both(self):
        dr = faces({"E", "N"})
        cx, cy = X + T + 30.0, Y - 30.0
        d, w = G.tag("2", cx, cy, leader_to=(cx, CY))
        d["items"].append(G._seg(cx - 10.0, cy, CX, cy))
        res = G.read(dr + [d], [w], widest_door_in=36.0, legend_tags={"2": 6.0})
        self.assertEqual(sorted((x["axis"], x.get("type")) for x in res["walls"]), [("h", "2"), ("v", "2")])
        self.assertEqual(res["unattached"], [])

    def test_a_leader_into_nothing_says_nothing_beside_one_that_names_a_wall(self):
        dr = faces({"E", "W", "N"})
        cx, cy = X + T + 30.0, Y - 30.0
        d, w = G.tag("2", cx, cy, leader_to=(cx, CY))
        d["items"].append(G._seg(cx + 10.0, cy, cx + 10.0 + 30.0, cy))      # into nothing
        res = G.read(dr + [d], [w], widest_door_in=36.0, legend_tags={"2": 6.0})
        h = [x for x in res["walls"] if x["axis"] == "h" and x.get("type") == "2"]
        self.assertEqual([x["tags"] for x in h], [["2"]])


class OnASetWithNoLayers(unittest.TestCase):
    """The layerless reader (lib.plan_walls_unlayered) kept only the longest leader, ties by the order its lines were
    stored in, and lib.plan_walls_ink attached that one: the same fault. walls_its_leaders_reach attaches each."""

    def test_each_leader_names_its_wall_in_any_order(self):
        from shapely.geometry import box
        from lib import plan_walls_ink as K
        h = box(100, 300, 400, 309)                     # an L: a 6" wall along y 300, a 6" wall up its east end
        v = box(391, 100, 400, 300)
        lds = [(370.0, 285.0, 370.0, 304.5), (360.0, 275.0, 395.5, 275.0), (370.0, 265.0, 370.0, 240.0)]
        rng = random.Random(7)
        for _ in range(12):
            polys = [h, v]
            order = list(lds)
            rng.shuffle(order)
            flip = rng.random() < 0.5
            if flip:
                polys = [v, h]
            got, _how = K.walls_its_leaders_reach({"text": "2", "x": 370, "y": 275, "box": (360, 265, 380, 285),
                                     "leader": order[0], "others": order[1:]}, polys)
            self.assertEqual(sorted(got), [0, 1], order)

    def test_a_tag_whose_leaders_reach_nothing_is_unattached(self):
        from shapely.geometry import box
        from lib import plan_walls_ink as K
        got, how = K.walls_its_leaders_reach({"text": "2", "x": 370, "y": 275, "box": (360, 265, 380, 285),
                                "leader": (370.0, 265.0, 370.0, 240.0), "others": []}, [box(100, 300, 400, 309)])
        self.assertEqual((got, how), ([], "its leader reaches no wall"))


if __name__ == "__main__":
    unittest.main()
