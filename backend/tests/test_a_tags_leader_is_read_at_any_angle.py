"""A WALL TAG IS ITS OWN CLOSED SHAPE, AND ITS LEADER IS READ AT ANY ANGLE (2026-12-24; lib.plan_walls.read_tags_on, attach).

The symbol is four equal sides closing round its word. A line leaving it is a leader, never a side, whatever its angle, and
a leader drawn in several strokes is one leader: it is tested where it ends, or crosses a wall. A tag whose word cannot be
read is reported so and types nothing.

PROPERTY: turning a leader about its end in the wall, or moving the diamond round it, never changes the type.

TWO TAGS OF TWO TYPES ON ONE STRAIGHT WALL (lib.plan_walls.cut_types): with nothing drawn between them where a type could
change, the stretch between belongs to neither and is asked; each tag keeps its own side out to the wall's end. Two tags at
one place leave the whole wall asked. Mirroring the plan or swapping the tags' order mirrors the answer.
"""
from __future__ import annotations

import math
import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_every_wall_line_ends_somewhere as E  # noqa: E402

G, Q, L = E.G, E.Q, E.L


def diamond(text, cx, cy, *leaders, half=10.0):
    """leaders: each a list of points, the first one a point of the outline."""
    segs = [G._seg(cx, cy - half, cx + half, cy), G._seg(cx + half, cy, cx, cy + half),
            G._seg(cx, cy + half, cx - half, cy), G._seg(cx - half, cy, cx, cy - half)]
    for pts in leaders:
        segs += [G._seg(*a, *b) for a, b in zip(pts, pts[1:])]
    return G._draw(G.TAGS, *segs), (text, cx, cy)


def types(res):
    return sorted((str(w["type"]), w["status"], round(w["lf"], 1)) for w in res["walls"])


class ALeaderAtAnyAngle(unittest.TestCase):

    def test_turning_the_leader_changes_nothing(self):
        walls = [E.hb(500, 300, 900, 4.0), E.hb(700, 300, 900, 6.0)]
        for deg in (0, 10, 20, 30, 45, 60, 70):
            for side in (-1, 1):
                a = math.radians(deg) * side
                ex, ey, ln = 600.0, 503.0, 90.0
                vx, vy = ex + ln * math.sin(a), ey - ln * math.cos(a)          # the diamond's lower corner
                d, w = diamond("1", vx, vy - 10, [(vx, vy), (ex, ey)])
                for _f, res in E.everywhere(walls + [d], [w]):
                    self.assertEqual(types(res), [("1", "typed", 33.3), ("None", "untyped", 33.3)], (deg, side))
                    self.assertEqual([t["text"] for t in res["tags"]], ["1"])

    def test_a_leader_from_the_middle_of_a_side(self):
        d, w = diamond("1", 600, 440, [(605, 445), (650, 503)])
        for _f, res in E.everywhere([E.hb(500, 300, 900, 4.0), d], [w]):
            self.assertEqual(types(res), [("1", "typed", 33.3)])

    def test_a_leader_with_an_elbow(self):
        for pts in ([(610, 440), (650, 440), (650, 503)], [(607, 443), (640, 470), (640, 503)], [(610, 440), (640, 440), (670, 503)]):
            d, w = diamond("1", 600, 440, pts)
            for _f, res in E.everywhere([E.hb(500, 300, 900, 4.0), d], [w]):
                self.assertEqual(types(res), [("1", "typed", 33.3)], pts)

    def test_an_arrowhead_at_its_end_is_not_the_leader_going_on(self):
        d, w = diamond("1", 600, 440, [(600, 450), (640, 503)], [(640, 503), (634, 499)], [(640, 503), (640, 496)])
        for _f, res in E.everywhere([E.hb(500, 300, 900, 4.0), d], [w]):
            self.assertEqual(types(res), [("1", "typed", 33.3)])

    def test_a_slanted_leader_that_crosses_a_wall_and_ends_in_nothing_names_it(self):
        d, w = diamond("1", 600, 440, [(600, 450), (660, 560)])
        for _f, res in E.everywhere([E.hb(500, 300, 900, 4.0), d], [w]):
            self.assertEqual(types(res), [("1", "typed", 33.3)])

    def test_one_that_ends_past_two_walls_names_neither(self):
        d, w = diamond("1", 600, 440, [(600, 450), (660, 620)])
        for _f, res in E.everywhere([E.hb(500, 300, 900, 4.0), E.hb(560, 300, 900, 4.0), d], [w]):
            self.assertEqual({s for _t, s, _l in types(res)}, {"untyped"})
            self.assertEqual(len(res["unattached"]), 1)

    def test_a_tag_whose_word_cannot_be_read_types_nothing(self):
        d, _w = diamond("1", 600, 440, [(600, 450), (600, 503)])
        for _f, res in E.everywhere([E.hb(500, 300, 900, 4.0), d], []):
            self.assertEqual(types(res), [("None", "untyped", 33.3)])
            self.assertEqual(len(res["unattached"]), 1)
            self.assertIn("could not be read", res["unattached"][0]["why"])

    def test_another_diamond_beside_the_leader_lends_no_word(self):
        d, w = diamond("1", 600, 440, [(605, 445), (663, 503)])
        d2, w2 = diamond("2", 650, 463)
        for _f, res in E.everywhere([E.hb(500, 300, 900, 4.0), d, d2], [w, w2]):
            self.assertEqual(types(res), [("1", "typed", 33.3)])


class TwoTagsOnOneWall(unittest.TestCase):

    WALL = (300.0, 864.0)                                     # 31.33 ft

    def scene(self, *marks):
        dr, ws = [E.hb(500, *self.WALL, 4.0)], []
        for t, x in marks:
            up = len(ws) % 2 == 0
            d, w = E.tag(t, x, 440 if up else 566, x, 502 if up else 504)
            dr.append(d)
            ws.append(w)
        return dr, ws

    def test_the_stretch_between_belongs_to_neither(self):
        dr, ws = self.scene(("1", 372.0), ("2", 762.0))
        for _f, res in E.everywhere(dr, ws):
            self.assertEqual(sorted((w["status"], w["type"], round(w["lf"], 2)) for w in res["walls"] if w["type"]),
                             [("typed", "1", 4.0), ("typed", "2", 5.67)])
            mid = [w for w in res["walls"] if not w["type"]]
            self.assertEqual([(w["status"], w["between_types"], round(w["lf"], 2)) for w in mid], [("ambiguous", ["1", "2"], 21.67)])

    def test_two_tags_at_one_place_leave_the_wall_asked(self):
        dr, ws = self.scene(("1", 500.0), ("2", 501.0))
        for _f, res in E.everywhere(dr, ws):
            self.assertEqual([(w["status"], w["between_types"], round(w["lf"], 2)) for w in res["walls"]], [("ambiguous", ["1", "2"], 31.33)])

    def test_any_tags_anywhere(self):
        rng = random.Random(8)
        for n in range(25):
            xs = sorted(rng.sample(range(330, 850, 40), rng.choice([2, 3, 4])))
            marks = [(rng.choice(["1", "2", "6"]), float(x)) for x in xs]
            want, total = {}, 0.0
            edges = [self.WALL[0]] + [x for _t, x in marks] + [self.WALL[1]]
            sides = [marks[0][0]] + [t for t, _x in marks] + [marks[-1][0]]
            for (a, b), (ta, tb) in zip(zip(edges, edges[1:]), zip(sides, sides[1:])):
                k = ta if ta == tb else "between"
                want[k] = want.get(k, 0.0) + (b - a) / 18
            shuffled = marks[:]
            rng.shuffle(shuffled)
            dr, ws = self.scene(*shuffled)
            for _f, res in E.everywhere(dr, ws, n):
                got = {}
                for w in res["walls"]:
                    k = w["type"] or ("between" if w.get("between_types") else "none")
                    got[k] = got.get(k, 0.0) + w["lf"]
                for k in set(want) | set(got):
                    self.assertAlmostEqual(got.get(k, 0), want.get(k, 0), delta=0.06, msg=(marks, k, got, want))


if __name__ == "__main__":
    unittest.main()
