"""EVERY LINE ON THE WALL LAYERS ENDS SOMEWHERE (2026-12-24; lib.plan_walls, lib.plan_walls_offaxis).

A stated length and type is right, and every drawn wall is in exactly one figure, or named with its feet and a true
reason, or in one question. Invented plans; the straight ones in every mirror, turn and drawing order.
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

import test_a_tag_names_every_wall_its_leaders_reach as M  # noqa: E402
import test_a_wall_layer_is_named_or_asked as G  # noqa: E402

Q = G.Q
L = "A-WALL"
LEGEND = {"1": 4.0, "2": 6.0, "2A": 6.0, "6": 10.0}
ALL = [4.0, 6.0, 10.0]


def hb(y, x0, x1, t):
    return G._draw(L, G._seg(x0, y, x1, y), G._seg(x0, y + t * Q, x1, y + t * Q))


def vb(x, y0, y1, t):
    return G._draw(L, G._seg(x, y0, x, y1), G._seg(x + t * Q, y0, x + t * Q, y1))


def box(x0, y0, x1, y1, layer=L):
    return G._draw(layer, G._seg(x0, y0, x1, y0), G._seg(x1, y0, x1, y1), G._seg(x1, y1, x0, y1), G._seg(x0, y1, x0, y0))


def tag(text, x, y, tx, ty):
    """A diamond at (x, y) whose one leader ends at (tx, ty), straight above or below it."""
    return G.tag(text, x, y, leader_to=(tx, ty))


def read(dr, words=(), **kw):
    kw.setdefault("legend_tags", dict(LEGEND))
    kw.setdefault("legend_thicknesses", ALL)
    return G.read(dr, words, widest_door_in=36.0, **kw)


def everywhere(dr, words, seed=1):
    rng = random.Random(seed)
    for f in M.turns():
        d2, w2, _t = M.moved([d for d in dr if not d["layer"].startswith("S-")], words, [], f, rng)
        for d in dr:                                  # (a structural outline is one closed path: its order is its shape)
            if d["layer"].startswith("S-"):
                d2.append(G._draw(d["layer"], *[G._seg(*f(*it[1]), *f(*it[2])) for it in d["items"]]))
        yield f, read(d2, w2)


def feet(res, **want):
    return round(sum(w["lf"] for w in res["walls"] if all(w.get(k) == v for k, v in want.items())), 2)


def named(res):
    return res.get("not_measured") or []


class TwoWallsNeverBecomeOne(unittest.TestCase):

    def test_walls_of_two_thicknesses_end_to_end_stay_two(self):
        # a 4" and another wall, a little out of line, each meeting a side of a wall across (its faces broken there)
        for t, off in ((6.0, 3.0), (6.0, 2.0), (10.0, 2.0), (4.0, 4.0)):
            y1, y2 = 506.0, 500 + off + t * Q
            dr = [hb(500, 400, 700, 4.0), hb(500 + off, 709, 1100, t),
                  G._draw(L, G._seg(700, 300, 700, 500), G._seg(700, y1, 700, 900),
                          G._seg(709, 300, 709, 500 + off), G._seg(709, y2, 709, 900))]
            d, w = tag("1", 550, 440, 550, 503)
            for _f, res in everywhere(dr + [d], [w]):
                self.assertEqual(sorted((str(w_["type"]), round(w_["thick_in"], 1), round(w_["lf"], 1)) for w_ in res["walls"]),
                                 sorted([("1", 4.0, 16.7), ("None", t, 21.7), ("None", 6.0, 33.3)]), (t, off))

    def test_a_wall_built_against_another_is_its_own(self):
        for gap in (0.0, 0.5, 1.5):
            y2 = 500 + (10.0 + gap) * Q
            dr = [hb(500, 400, 1000, 10.0), hb(y2, 400, 1000, 4.0)]
            words = []
            for t, x, y, ty in (("6", 600, 440, 507), ("1", 800, y2 + 60, y2 + 3)):
                d, w = tag(t, x, y, x, ty)
                dr.append(d)
                words.append(w)
            for _f, res in everywhere(dr, words):
                self.assertEqual(sorted((w["type"], round(w["thick_in"], 1), round(w["lf"], 1)) for w in res["walls"]),
                                 [("1", 4.0, 33.3), ("6", 10.0, 33.3)], gap)
                self.assertEqual(res["unattached"], [])


class AHeadIsNoWallOfItsOwn(unittest.TestCase):
    """Where walls meet, the square is often drawn wider than the wall that ends in it (a head between two doors, a corner
    with its own outline, a finish wrapped round it). It is that junction's square: never a wall of another thickness."""

    def test_a_wider_head_in_line_with_a_wall_across_is_the_end_of_the_wall_it_is_on(self):
        for out in (1.0, 2.0):
            o = out * Q
            head = G._draw(L, G._seg(600, 640, 600 - o, 640), G._seg(600 - o, 640, 600 - o, 634), G._seg(600 - o, 634, 606 + o, 634),
                           G._seg(606 + o, 634, 606 + o, 640), G._seg(606 + o, 640, 606, 640))
            dr = [G._draw(L, G._seg(600, 640, 600, 900), G._seg(606, 640, 606, 900)), head,
                  box(300, 634, 546, 640), box(660, 634, 900, 640)]                  # a 4" wall across, past a door each side
            for _f, res in everywhere(dr, []):
                self.assertEqual(sorted(round(w["thick_in"], 1) for w in res["walls"]), [4.0] * len(res["walls"]), out)
                self.assertAlmostEqual(feet(res), (266 + 246 + 240) / 18, delta=0.05)

    def test_a_crossing_drawn_wider_does_not_cut_the_wall(self):
        # a 6" wall with a wall across it whose square carries a finish 2" proud of one face
        dr = [G._draw(L, G._seg(300, 500, 500, 500), G._seg(506, 500, 900, 500), G._seg(300, 509, 500, 509), G._seg(506, 509, 900, 509)),
              G._draw(L, G._seg(500, 500, 500, 497), G._seg(500, 497, 506, 497), G._seg(506, 497, 506, 500)),
              G._draw(L, G._seg(500, 509, 500, 800), G._seg(506, 509, 506, 800))]
        for _f, res in everywhere(dr, []):
            self.assertEqual(sorted((round(w["thick_in"], 1), round(w["lf"], 1)) for w in res["walls"]), [(4.0, 16.2), (6.0, 33.3)])

    def test_a_stub_that_stands_far_out_of_a_wall_leaves_the_wall_whole_and_typed(self):
        # a 6" wall, and against its face the 4" stub beside a door, standing out any distance
        for out in (2.0, 3.8, 6.0):
            x = 509 + out * Q
            dr = [G._draw(L, G._seg(500, 300, 500, 460), G._seg(500, 460, 509, 460), G._seg(509, 460, 509, 436), G._seg(509, 436, x, 436),
                          G._seg(x, 436, x, 430), G._seg(x, 430, 509, 430), G._seg(509, 430, 509, 300), G._seg(509, 300, 500, 300))]
            d, w = tag("2", 440, 380, 440, 380)
            d = G.tag("2", 440, 380, leader_to=(500, 380))[0]
            d = G._draw(d["layer"], *[G._seg(*a, *b) for _k, a, b in d["items"][:-1]], G._seg(450, 380, 500, 380))
            for _f, res in everywhere(dr + [d], [w]):
                main = [w_ for w_ in res["walls"] if w_["type"] == "2"]
                self.assertEqual([(round(w_["thick_in"], 1), round(w_["lf"], 1)) for w_ in main], [(6.0, 8.9)], out)
                self.assertLessEqual(feet(res) - main[0]["lf"], out / 12 + 0.05, out)

    def test_a_short_return_at_a_walls_end_is_counted_once(self):
        # a 4" wall whose end turns back 3": the wall whole to its end, the return at most its own 3"
        dr = [G._draw(L, G._seg(560, 500, 506, 500), G._seg(506, 500, 506, 495.5), G._seg(506, 495.5, 500, 495.5),
                      G._seg(500, 495.5, 500, 506), G._seg(500, 506, 560, 506), G._seg(560, 506, 560, 500))]
        for _f, res in everywhere(dr, []):
            got = sorted((round(w["thick_in"], 1), round(w["lf"], 2)) for w in res["walls"])
            self.assertIn((4.0, 3.33), got)
            self.assertLessEqual(sum(f for _t, f in got), 3.33 + 0.26, got)

    def test_a_type_change_at_a_junction_drawn_wide_is_cut_at_the_junction(self):
        # one 6" line, type 2 above and 2A below a wall that crosses it; the square there stands 2" out of the line
        for reach in (3.0, 60.0):                       # what crosses: a 2" nub, or a wall
            dr = [G._draw(L, G._seg(500, 200, 500, 600), G._seg(500, 600, 509, 600), G._seg(509, 600, 509, 346),
                          G._seg(509, 346, 509 + reach, 346), G._seg(509 + reach, 346, 509 + reach, 337), G._seg(509 + reach, 337, 509, 337),
                          G._seg(509, 337, 509, 200), G._seg(509, 200, 500, 200)),
                  box(560, 337, 800, 346)]
            words = []
            for t, y in (("2", 260), ("2A", 500)):
                d, w = G.tag(t, 440, y, leader_to=(440, y + 20))
                dr.append(G._draw(d["layer"], *[G._seg(*a, *b) for _k, a, b in d["items"][:-1]], G._seg(450, y, 500, y)))
                words.append(w)
            for _f, res in everywhere(dr, words):
                got = {t: round(sum(w["lf"] for w in res["walls"] if w["type"] == t), 1) for t in ("2", "2A")}
                self.assertAlmostEqual(got["2"], 141.5 / 18, delta=0.3, msg=(reach, got))
                self.assertAlmostEqual(got["2A"], 258.5 / 18, delta=0.3, msg=(reach, got))

    def test_a_nib_at_a_walls_end_is_named_and_the_wall_keeps_its_thickness(self):
        # an 8" wall, its last 4" standing 4" out of one face
        dr = [G._draw(L, G._seg(512, 300, 512, 500), G._seg(512, 500, 494, 500), G._seg(494, 500, 494, 494), G._seg(494, 494, 500, 494),
                      G._seg(500, 494, 500, 300), G._seg(500, 300, 512, 300))]
        seen = set()
        for _f, res in everywhere(dr, []):
            got = [(round(w["thick_in"], 1), round(w["lf"], 1)) for w in res["walls"]]
            self.assertIn((8.0, 11.1), got)
            nib = sum(w["lf"] for w in res["walls"] if w["thick_in"] < 5) + sum(m["lf"] for m in named(res))
            self.assertAlmostEqual(nib, 0.33, delta=0.02)                 # the nib once: counted or named, never both
            seen.add(tuple(sorted(got)))
        self.assertEqual(len(seen), 1, seen)                              # ... and the same whichever way it is drawn


class ATagNamesTheWallItEndsIn(unittest.TestCase):

    def test_sliding_a_leader_along_a_wall_across_a_joint_never_changes_the_wall(self):
        # another wall joins the far side of the wall the leader ends in; between tag and wall a thin wall is crossed
        dr = [hb(500, 400, 1000, 4.0), hb(560, 400, 700, 6.0), hb(560, 709, 1000, 6.0), vb(700, 569, 800, 6.0),
              G._draw(L, G._seg(400, 560, 1000, 560))]
        for x in (640, 690, 704, 720, 760):
            d, w = tag("2", x, 440, x, 564)
            for _f, res in everywhere(dr + [d], [w]):
                typed = [w_ for w_ in res["walls"] if w_["type"]]
                self.assertEqual([(w_["type"], round(w_["thick_in"], 1)) for w_ in typed if w_["lf"] > 5], [("2", 6.0)], x)

    def test_a_second_leader_that_settles_nothing_is_asked_whatever_the_first_names(self):
        # one leader into a wall, the other crosses a wall and ends in the end of another
        d, w = tag("2", 700, 440, 700, 507)
        d["items"].append(G._seg(710, 440, 903, 440))
        d["rect"] = (690, 430, 903, 507)
        dr = [hb(503, 500, 850, 6.0), vb(880, 300, 700, 4.0), hb(437, 886, 1100, 4.0), d]
        for _f, res in everywhere(dr, [w]):
            self.assertEqual(round(feet(res, type="2"), 1), round(350 / 18, 1))
            self.assertEqual(len([u for u in res["unattached"] if "ends in the end of another" in u["why"]]), 1)

    def test_a_leader_that_ends_in_a_column_names_what_stands_at_the_column(self):
        # a 6" wall whose faces stop at a structural column; type 2 on the wall, type 6 in the column
        dr = [hb(500, 400, 650, 6.0), hb(500, 686, 1000, 6.0), G._draw(L, G._seg(400, 500, 1000, 500)),
              box(650, 497, 686, 521, "S-COLS")]
        d1, w1 = tag("2", 500, 440, 500, 504)
        d2, w2 = tag("6", 668, 580, 668, 515)
        for _f, res in everywhere(dr + [d1, d2], [w1, w2]):
            self.assertEqual({w["type"] for w in res["walls"]}, {"2"})
            self.assertAlmostEqual(feet(res), (250 + 314) / 18, delta=0.05)
            at = [m for m in named(res) if m["what"] == "wall at a column"]
            self.assertEqual([(m["tags"], m["lf"]) for m in at], [(["6"], 2.0)])

    def test_a_structural_outline_round_rooms_is_no_place_a_leader_ends_in(self):
        # a core's outline on the structural layer, a junction in its side far from the leader: the tag names its own wall
        core = box(380, 290, 760, 440, layer="S-COLS")
        side = [G._draw(L, G._seg(300, 290, 460, 290), G._seg(469, 290, 900, 290), G._seg(300, 299, 460, 299), G._seg(469, 299, 900, 299)),
                G._draw(L, G._seg(460, 299, 460, 296), G._seg(460, 296, 469, 296)), vb(460, 200, 290, 6.0)]
        inner = hb(360, 420, 700, 4.0)
        for x in (440, 560, 680):
            d, w = tag("1", x, 330, x, 385)
            for _f, res in everywhere(side + [inner, core, d], [w]):
                self.assertEqual([round(w_["lf"], 1) for w_ in res["walls"] if w_["type"] == "1"], [15.6], x)
                self.assertEqual(res["unattached"], [], x)


class ATypeChangeIsCutWhereItIsDrawn(unittest.TestCase):

    def scene(self, both):
        # one line of 6" wall, tag 2 at one end and 2A at the other; a door on it, and (both) a wall meeting it
        dr = [hb(500, 400, 560, 6.0), hb(500, 610, 1000, 6.0),
              {"layer": "A-DOOR", "items": [G._seg(560, 500, 610, 500), G._seg(560, 500, 560, 550), G._seg(560, 550, 610, 500)],
               "rect": (560, 500, 610, 550), "colour": None}]
        if both:
            dr = dr + [vb(800, 509, 700, 4.0)]
        d1, w1 = tag("2", 450, 440, 450, 504)
        d2, w2 = tag("2A", 950, 440, 950, 504)
        return dr + [d1, d2], [w1, w2]

    def test_one_place_is_the_cut(self):
        dr, words = self.scene(False)
        for _f, res in everywhere(dr, words):
            self.assertAlmostEqual(feet(res, type="2"), 160 / 18, delta=0.1)
            self.assertAlmostEqual(feet(res, type="2A"), 390 / 18, delta=0.1)

    def test_between_two_places_it_is_in_neither_figure(self):
        dr, words = self.scene(True)
        for _f, res in everywhere(dr, words):
            self.assertAlmostEqual(feet(res, type="2"), 160 / 18, delta=0.1)
            self.assertAlmostEqual(feet(res, type="2A"), 197 / 18, delta=0.4)
            mid = [w for w in res["walls"] if w.get("between_types")]
            self.assertEqual([w["between_types"] for w in mid], [["2", "2A"]])
            self.assertAlmostEqual(feet(res), 550 / 18 + 191 / 18, delta=0.4)


class WhatIsNotAWallIsNamed(unittest.TestCase):

    def test_a_shelf_in_front_of_a_wall_leaves_the_wall_as_it_is(self):
        # a box 15" deep closed by returns in front of a 6" wall: the wall keeps its faces and its length
        dr = [hb(500, 400, 1000, 6.0), G._draw(L, G._seg(600, 509, 600, 530), G._seg(660, 509, 660, 530), G._seg(600, 530, 660, 530))]
        for _f, res in everywhere(dr, []):
            ws = [w for w in res["walls"]]
            self.assertEqual([(round(w["thick_in"], 1), round(w["lf"], 1)) for w in ws], [(6.0, 33.3)])

    def test_a_gap_in_a_wall_is_never_a_wall_whatever_its_length(self):
        for gap in (6, 9, 12, 18, 24, 40):
            t = 9.0
            dr = [box(400, 500, 700, 500 + t), box(700 + gap, 500, 1000, 500 + t)]
            for _f, res in everywhere(dr, []):
                on = sum((p[2] - p[0]) * (p[3] - p[1]) for w in res["walls"] for p in w["pieces"])
                self.assertAlmostEqual(on, (600 - gap) * t, delta=gap * t * 0.05 + 1, msg=gap)

    def test_a_free_standing_box_is_column_like(self):
        dr = [hb(500, 400, 1000, 6.0), box(600, 650, 618, 674)]
        for _f, res in everywhere(dr, []):
            self.assertAlmostEqual(feet(res), 600 / 18, delta=0.05)
            self.assertTrue(any("column-like" in n["why"] for n in res["not_counted"]))

    def test_a_line_with_no_second_face_is_named_with_its_feet(self):
        dr = [hb(500, 400, 1000, 6.0), G._draw(L, G._seg(400, 800, 700, 800))]
        for _f, res in everywhere(dr, []):
            got = [m for m in named(res) if m["what"] == "one face only"]
            self.assertAlmostEqual(sum(m["lf"] for m in got), 300 / 18, delta=0.05)

    def test_a_dashed_line_is_one_line_and_no_face(self):
        dash = [G._seg(400 + 24 * k, 530, 416 + 24 * k, 530) for k in range(25)]
        dr = [hb(500, 400, 1000, 6.0), G._draw(L, *dash)]
        for _f, res in everywhere(dr, []):
            self.assertEqual([(round(w["thick_in"], 1), round(w["lf"], 1)) for w in res["walls"]], [(6.0, 33.3)])
            self.assertEqual([(m["what"], m["n"]) for m in named(res)], [("dashed lines", 1)])

    def test_the_corner_square_goes_to_the_wall_drawn_through_it(self):
        # a T at the end of a longer wall: the partition's faces stop at the short wall's face, which is drawn through
        dr = [vb(700, 500, 560, 10.0), hb(551, 715, 1100, 6.0), G._draw(L, G._seg(700, 500, 715, 500), G._seg(700, 560, 715, 560))]
        for _f, res in everywhere(dr, []):
            self.assertEqual(sorted((round(w["thick_in"], 1), round(w["lf"], 2)) for w in res["walls"]),
                             [(6.0, round(385 / 18, 2)), (10.0, round(60 / 18, 2))])


class WallsAtAnAngleAndCurved(unittest.TestCase):

    PLAN = [hb(300, 300, 900, 6.0), hb(700, 300, 900, 6.0), vb(300, 309, 700, 6.0), vb(891, 309, 700, 6.0), vb(600, 309, 500, 4.0)]

    def turned(self, deg):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        f = lambda x, y: (1000 + (x - 600) * c - (y - 500) * s, 750 + (x - 600) * s + (y - 500) * c)     # noqa: E731
        return M.moved(self.PLAN, [], [], f, random.Random(3))[0]

    def test_a_plan_turned_by_any_angle_keeps_every_length(self):
        want = sorted((round(w["thick_in"], 1), round(w["lf"], 1)) for w in read(self.PLAN)["walls"])
        for deg in (3, 11.7, 27, 45, 61.3, 88):
            got = sorted((round(w["thick_in"], 1), round(w["lf"], 1)) for w in read(self.turned(deg))["walls"])
            self.assertEqual(got, want, deg)

    def test_a_curved_wall_is_measured_on_its_centre_line(self):
        def arc(r, a0, a1, chords):
            pt = lambda a: (1000 + r * math.cos(a), 750 + r * math.sin(a))        # noqa: E731
            if chords:
                n = 16
                ps = [pt(a0 + (a1 - a0) * i / n) for i in range(n + 1)]
                return [G._seg(*p, *q) for p, q in zip(ps, ps[1:])]
            k = 4 / 3 * math.tan((a1 - a0) / 4) * r
            p, q = pt(a0), pt(a1)
            return [("c", p, (p[0] - k * math.sin(a0), p[1] + k * math.cos(a0)), (q[0] + k * math.sin(a1), q[1] - k * math.cos(a1)), q)]
        for chords in (False, True):
            its = arc(300, 0.2, 1.4, chords) + arc(312, 0.2, 1.4, chords)
            dr = [hb(300, 300, 900, 6.0), {"layer": L, "items": its, "rect": (900, 700, 1320, 1070), "colour": None}]
            res = read(dr)
            curved = [w for w in res["walls"] if w.get("shape") == "curved"]
            self.assertEqual([round(w["thick_in"], 1) for w in curved], [8.0])
            self.assertAlmostEqual(curved[0]["lf"], 306 * 1.2 / 18, delta=0.15)
            self.assertAlmostEqual(feet(res) - curved[0]["lf"], 600 / 18, delta=0.05)

    def test_an_angled_line_with_no_second_face_is_named_with_its_feet(self):
        dr = [hb(300, 300, 900, 6.0), G._draw(L, G._seg(300, 500, 600, 900))]
        got = [m for m in named(read(dr)) if m["what"] == "drawn curved or at an angle"]
        self.assertEqual([round(m["lf"], 1) for m in got], [round(500 / 18, 1)])


if __name__ == "__main__":
    unittest.main()
