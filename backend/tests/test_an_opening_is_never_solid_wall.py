"""AN OPENING IS NEVER SOLID WALL, HOWEVER ITS FACES ARE DRAWN (2026-12-24; lib.plan_walls.join_runs, glazing_stretches,
door_stretches, without_curbs).

A window or a door may be drawn with both faces of its wall broken, with one face running through (a sill, a header, a
threshold, the face of a furring built against it) or with both. The solid feet are the same. One face alone proves a
wall solid only over a joint (a wall that meets it, a column, a drafting gap): a longer gap with no opening drawn in it is
named with its feet and is in no figure.

PROPERTY: adding any one face line across any opening never changes a wall's solid length, in every mirror and turn.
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

import test_every_wall_line_ends_somewhere as E  # noqa: E402

G, Q, L = E.G, E.Q, E.L
Y, T = 500.0, 6.0


def seg(layer, *pts):
    return G._draw(layer, *[G._seg(*p) for p in pts])


def wall(gaps, t=T, x0=300.0, x1=900.0, through=(), layer=L, jambs=True):
    """A wall along x, broken at `gaps`; the faces named in `through` ("top", "bottom") are drawn unbroken."""
    out, y = [], {"top": Y, "bottom": Y + t * Q}
    for f, c in y.items():
        if f in through:
            out.append((x0, c, x1, c))
            continue
        a = x0
        for g0, g1 in gaps:
            out.append((a, c, g0, c))
            a = g1
        out.append((a, c, x1, c))
    if jambs:
        for g in gaps:
            out += [(g_, Y, g_, Y + t * Q) for g_ in g]
    return seg(layer, *out)


def window(g0, g1, t=T, layer="A-GLAZ"):
    m = Y + t * Q / 2
    return seg(layer, (g0, m - 1.2, g1, m - 1.2), (g0, m + 1.2, g1, m + 1.2))


def door(g0, g1, t=T):
    w = g1 - g0
    return seg("A-DOOR", (g0, Y, g0, Y - w), (g0, Y - w, g1, Y))


def solid(res):
    return round(sum(w["lf"] for w in res["walls"]), 2)


def ways():
    return [(), ("top",), ("bottom",), ("top", "bottom")]


class AnOpeningIsNeverSolidWall(unittest.TestCase):

    def test_a_window_is_the_same_window_however_its_faces_are_drawn(self):
        for width in (40.0, 90.0, 360.0):
            g = (450.0, 450.0 + width)
            for thr in ways():
                for _f, res in E.everywhere([wall([g], through=thr), window(*g)], []):
                    self.assertAlmostEqual(solid(res), (600 - width) / 18, delta=0.05, msg=(width, thr))
                    self.assertAlmostEqual(sum(w["opening_lf"] for w in res["walls"]), width / 18, delta=0.05, msg=(width, thr))
                    self.assertAlmostEqual(sum(w.get("window_lf", 0) for w in res["walls"]), width / 18, delta=0.05, msg=(width, thr))
                    self.assertEqual(len([n for n in res["not_counted"] if n["why"].startswith("window")]), 1, (width, thr))

    def test_a_door_is_the_same_door_however_its_faces_are_drawn(self):
        g = (450.0, 504.0)
        for thr in ways():
            for _f, res in E.everywhere([wall([g], through=thr), door(*g)], []):
                self.assertAlmostEqual(solid(res), (600 - 54) / 18, delta=0.05, msg=thr)

    def test_a_pair_of_doors_with_a_threshold_is_an_opening(self):
        g = (450.0, 558.0)
        for thr in ((), ("top",)):
            for _f, res in E.everywhere([wall([g], through=thr), door(450.0, 504.0), door(504.0, 558.0)], []):
                self.assertAlmostEqual(solid(res), (600 - 108) / 18, delta=0.05, msg=thr)

    def test_a_cased_opening_under_a_header_line_is_named_not_added(self):
        for width in (54.0, 108.0):
            g = (450.0, 450.0 + width)
            d, w = E.tag("2", 350, 440, 350, Y + 4)
            for _f, res in E.everywhere([wall([g], through=("top",)), d], [w]):
                self.assertAlmostEqual(solid(res), (600 - width) / 18, delta=0.05, msg=width)
                self.assertEqual({w_["type"] for w_ in res["walls"]}, {"2"})
                self.assertAlmostEqual(sum(n["lf"] for n in E.named(res)), width / 18, delta=0.1, msg=width)

    def test_the_face_of_the_wall_behind_is_not_this_walls_own(self):
        # a 4" stud wall broken 13 ft, against a 10" concrete wall whose face runs on
        x0, x1, g = 300.0, 900.0, (450.0, 684.0)
        dr = [E.hb(Y, x0, x1, 10.0),
              seg(L, (x0, Y + 21, g[0], Y + 21), (g[1], Y + 21, x1, Y + 21), (g[0], Y + 15, g[0], Y + 21), (g[1], Y + 15, g[1], Y + 21))]
        words = []
        for t, x, y, ty in (("6", 400, 440, Y + 7), ("1", 380, Y + 80, Y + 18)):
            d, w = E.tag(t, x, y, x, ty)
            dr.append(d)
            words.append(w)
        for _f, res in E.everywhere(dr, words):
            self.assertAlmostEqual(E.feet(res, type="1"), (600 - 234) / 18, delta=0.05)
            self.assertAlmostEqual(E.feet(res, type="6"), 600 / 18, delta=0.05)

    def test_a_joint_is_still_wall(self):
        # one face broken by a wall that meets it, and by a column standing in the wall
        dr = [seg(L, (300, Y, 900, Y), (300, Y + 9, 500, Y + 9), (506, Y + 9, 900, Y + 9)),
              seg(L, (500, Y + 9, 500, 800), (506, Y + 9, 506, 800))]
        for _f, res in E.everywhere(dr, []):
            self.assertAlmostEqual(max(w["lf"] for w in res["walls"]), 600 / 18, delta=0.05)

    def test_any_one_line_across_any_opening_changes_nothing(self):
        rng = random.Random(4)
        for n in range(25):
            t, x, gaps, syms = rng.choice([4.0, 6.0, 10.0]), 300.0, [], []
            for _k in range(rng.choice([1, 2, 3])):
                x += rng.choice([40.0, 70.0, 110.0])
                kind = rng.choice(["win", "win", "door"])
                wd = rng.choice([40.0, 60.0, 90.0, 180.0]) if kind == "win" else rng.choice([45.0, 54.0])
                gaps.append((x, x + wd))
                syms.append(window(x, x + wd, t) if kind == "win" else door(x, x + wd, t))
                x += wd
            x1 = x + 60.0
            want = solid(E.read([wall(gaps, t, x1=x1)] + syms))
            self.assertAlmostEqual(want, (x1 - 300 - sum(b - a for a, b in gaps)) / 18, delta=0.05)
            k = rng.randrange(len(gaps))
            c = Y + rng.choice([0.0, t * Q])
            extra = seg(L, (gaps[k][0], c, gaps[k][1], c))
            for _f, res in E.everywhere([wall(gaps, t, x1=x1), extra] + syms, []):
                self.assertAlmostEqual(solid(res), want, delta=0.05, msg=(n, gaps, k))


class AThinStripAlongTheFaceIsNoColumn(unittest.TestCase):

    def test_a_property_line_drawn_as_filled_strips_on_the_face_hides_no_window(self):
        g = (450.0, 540.0)
        for off in (-0.8, T * Q - 0.8):
            strips = [{"layer": "A-PROPERTY LINE", "filled": True, "fill": (0, 0, 0), "colour": (0, 0, 0), "stroke": None, "width": 0.0,
                       "items": [], "rect": (x, Y + off, x + 45, Y + off + 1.5)} for x in range(300, 880, 54)]
            res = E.read([wall([g], through=("top", "bottom")), window(*g), *strips], [])
            self.assertAlmostEqual(solid(res), (600 - 90) / 18, delta=0.05, msg=off)
        # ... and a column that fills the wall's depth behind a line of glass is wall still
        col = {"layer": "S-COLS", "filled": True, "fill": (0, 0, 0), "colour": (0, 0, 0), "stroke": None, "width": 0.0, "items": [],
               "rect": (g[0], Y, g[1], Y + T * Q)}
        res = E.read([wall([g], through=("top", "bottom")), window(*g), col], [])
        self.assertAlmostEqual(solid(res), 600 / 18, delta=0.05)


class AWindowThatFillsItsWholeBay(unittest.TestCase):

    def test_glass_from_column_to_column_is_no_wall(self):
        # the wall filled each side of two columns, glass between the columns: the faces run on over it
        t = 10.0
        fill = lambda a, b: seg("A-WALL-PATT", *[(x + 0.5, Y + 1, x + 2.0, Y + t * Q - 1) for x in [a + 3 * i for i in range(int((b - a) / 3))]])
        for ends in ("both", "left", "none"):
            dr = [seg(L, (300, Y, 900, Y), (300, Y + 15, 900, Y + 15), (500, Y, 500, Y + 15), (700, Y, 700, Y + 15)),
                  seg("A-GLAZ", (500, Y + 5, 700, Y + 5), (500, Y + 9, 700, Y + 9))]
            dr += [fill(300, 500)] if ends != "none" else []
            dr += [fill(700, 900)] if ends == "both" else []
            for _f, res in E.everywhere(dr, []):
                self.assertAlmostEqual(solid(res), 400 / 18, delta=0.05, msg=ends)


class ACurbIsNoFace(unittest.TestCase):

    def test_a_line_a_hair_from_the_breaking_face_is_that_faces_skin(self):
        # the outer line runs through the window, 1/4 inch off one that breaks at the jambs: the wall is as thick as drawn
        g = (450.0, 540.0)
        for off in (0.2, 0.28, 0.45):
            y = Y + off * Q
            res = E.read([wall([g], through=("top",)), window(*g), seg(L, (300.0, y, g[0], y), (g[1], y, 900.0, y))], [])
            self.assertEqual({round(w["thick_in"], 2) for w in res["walls"]}, {T}, off)
            self.assertAlmostEqual(solid(res), (600 - 90) / 18, delta=0.05, msg=off)
            # ... whatever other skins of the wall stop at the jambs farther in
            more = [seg(L, (300.0, y + k, g[0], y + k), (g[1], y + k, 900.0, y + k)) for k in (0.7, 1.9)]
            res = E.read([wall([g], through=("top",)), window(*g), seg(L, (300.0, y, g[0], y), (g[1], y, 900.0, y)), *more], [])
            self.assertEqual({round(w["thick_in"], 2) for w in res["walls"]}, {T}, off)

    def test_an_outer_face_drawn_in_strokes_that_end_at_the_jambs_is_the_walls_face(self):
        # wall, window, wall: three strokes in one line, 0.8 inch outside the wall's next skin
        g = (450.0, 540.0)
        for off in (0.55, 0.8, 1.5):
            y = Y + off * Q
            face = seg(L, (300.0, Y, g[0], Y), (g[0], Y, g[1], Y), (g[1], Y, 900.0, Y))
            res = E.read([wall([g]), face, window(*g), seg(L, (300.0, y, g[0], y), (g[1], y, 900.0, y))], [])
            self.assertEqual({round(w["thick_in"], 2) for w in res["walls"]}, {T}, off)
            self.assertAlmostEqual(solid(res), (600 - 90) / 18, delta=0.05, msg=off)

    def test_a_line_running_past_the_jambs_beside_the_true_face_is_a_curb(self):
        # the inner face stops at each window's jambs, 1/2" outside it a sill line runs on past them all
        t, gaps = 10.0, [(400.0, 490.0), (600.0, 690.0)]
        y = Y
        parts = [(300.0, 400.0), (490.0, 600.0), (690.0, 900.0)]
        dr = [seg(L, *[(a, y, b, y) for a, b in parts], (300, y - 0.9, 900, y - 0.9), *[(a, y + 15, b, y + 15) for a, b in parts])]
        dr += [seg("A-GLAZ", (a, y, b, y), (a, y + 6, b, y + 6), (a, y + 9, b, y + 9)) for a, b in gaps]
        d, w = E.tag("6", 350, 440, 350, y + 7)
        for _f, res in E.everywhere(dr + [d], [w]):
            self.assertAlmostEqual(E.feet(res, type="6"), 420 / 18, delta=0.05)
            self.assertEqual({round(w_["thick_in"], 1) for w_ in res["walls"]}, {10.0})


if __name__ == "__main__":
    unittest.main()
