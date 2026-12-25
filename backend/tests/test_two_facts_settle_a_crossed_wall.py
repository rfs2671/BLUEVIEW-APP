"""TWO INDEPENDENT FACTS SETTLE A LEADER THAT CROSSES ONE WALL AND ENDS IN THE END OF ANOTHER (ruled 2026-12-23;
lib.plan_walls.settle_crossings).

Such a leader names neither wall and is asked (test_a_guess_never_beats_a_tag). It names the wall it CROSSES, with no
question, when both hold:
  1. the wall it ends in already carries its OWN tag of another type, by a leader that settles it;
  2. the crossed wall is drawn at the thickness the legend gives the tag's type (the reader's normal tolerance).
Either one missing: the question it is today. A chain never starts from a tag this rule itself settled.

PROPERTY, over invented T's (the crossed wall open or closed at the junction), in all eight mirrors and turns and with
the drawing order shuffled: the crossed wall is the tag's type exactly when both facts hold; the wall ended in keeps
its own type; no feet are gained or lost; one question exactly when it is not settled.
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

import test_a_tag_names_every_wall_its_leaders_reach as M  # noqa: E402
import test_a_wall_layer_is_named_or_asked as G  # noqa: E402

Q = G.Q
SHAPES = ("open", "closed")
LEGEND = {"1": 4.0, "2": 6.0, "2A": 6.0, "3": None}
Y0 = 700.0                      # the crossed wall's near face
CX = 1000.0                     # the line the leader runs on, the middle of the wall it ends in


def scene(shape="open", tag="1", bar_in=4.0, own="2", stem_in=6.0, own_leader="across", bar_tag=None, others=()):
    """(drawings, words): a wall across (the bar), a wall below it that meets it (the stem), a tag above the bar whose
    leader runs down the stem's line, across the bar, and stops inside the stem's end.
    shape "open": the bar's near face is broken where the stem leaves it; "closed": the bar runs on through; "corner":
    an L, both outer faces drawn to the outer corner: the bar stops at the stem; "bar_corner": an L whose square is the
    bar's (its near face runs on under the stem's end).
    own: the stem's own tag (None: it has none); own_leader "across": its leader ends in the stem, "none": the diamond
    has no leader and stands on the stem, "loose": its leader stops short of it."""
    tb, ts = bar_in * Q, stem_in * Q
    xa, xb, y1 = CX - ts / 2, CX + ts / 2, Y0 + tb
    near = [G._seg(700, y1, xa, y1), G._seg(xb, y1, 1300, y1)] if shape == "open" else [G._seg(700, y1, 1300, y1)]
    dr = [G._draw("A-WALL", G._seg(700, Y0, 1300, Y0), *near),
          G._draw("A-WALL", G._seg(xa, y1, xa, 1100), G._seg(xb, y1, xb, 1100))]
    if shape in ("corner", "bar_corner"):
        dr = [G._draw("A-WALL", G._seg(700, Y0, xb, Y0), G._seg(700, y1, xa if shape == "corner" else xb, y1)),
              G._draw("A-WALL", G._seg(xa, y1, xa, 1100), G._seg(xb, Y0, xb, 1100))]
    words = []

    def diamond(text, x, y, *leads):
        d, w = G.tag(text, x, y, leader_to=(x, y - 40))
        d["items"] = d["items"][:4] + [G._seg(*ld) for ld in leads]
        ps = [p for it in d["items"] for p in it[1:]]
        d["rect"] = (min(p[0] for p in ps), min(p[1] for p in ps), max(p[0] for p in ps), max(p[1] for p in ps))
        dr.append(d)
        words.append(w)
    diamond(tag, CX, Y0 - 50, (CX, Y0 - 40, CX, y1 + 4.0), *others)
    if own:
        if own_leader == "none":
            diamond(own, CX, 950)
        else:
            diamond(own, xb + 60, 950, (xb + 50, 950, CX if own_leader == "across" else xb + 20, 950))
    if bar_tag:
        diamond(bar_tag, 800, Y0 - 50, (800, Y0 - 40, 800, Y0 + tb / 2))
    return dr, words


def read(dr, words, legend=LEGEND):
    return G.read(dr, words, widest_door_in=36.0, legend_tags=legend)


def split(res, f=lambda x, y: (x, y)):
    """(the crossed walls, the walls ended in): [(status, type)], and all feet."""
    a, b = f(700, Y0), f(1300, Y0)
    bar_ax = "h" if abs(a[1] - b[1]) < 1 else "v"
    ws = res["walls"]
    return (sorted((w["status"], str(w.get("type"))) for w in ws if w["axis"] == bar_ax),
            sorted((w["status"], str(w.get("type"))) for w in ws if w["axis"] != bar_ax),
            round(sum(w["lf"] for w in ws), 1))


SETTLED = ([("typed", "1")], [("typed", "2")])
#: every way a fact goes missing: (scene, what the two walls are then)
MISSING = {
    "the stem has no tag": (dict(own=None), ([("untyped", "None")], [("untyped", "None")])),
    "the stem's tag has a leader that stops short": (dict(own_leader="loose"), ([("untyped", "None")], [("untyped", "None")])),
    "the stem's tag has no leader": (dict(own_leader="none"), ([("untyped", "None")], [("typed", "2")])),
    "the stem's tag is the same type": (dict(own="1", stem_in=4.0), ([("untyped", "None")], [("typed", "1")])),
    "the stem is drawn at another thickness than its tag's": (dict(stem_in=9.0), ([("untyped", "None")], [("typed", "2")])),
    "the crossed wall is another thickness": (dict(bar_in=6.0), ([("untyped", "None")], [("typed", "2")])),
    "just outside the tolerance": (dict(bar_in=4.7), ([("untyped", "None")], [("typed", "2")])),
    "the legend gives the tag no thickness": (dict(tag="3"), ([("untyped", "None")], [("typed", "2")])),
}


class BothFactsNameTheCrossedWall(unittest.TestCase):

    def test_in_every_mirror_turn_and_order_the_crossed_wall_is_the_tags(self):
        rng = random.Random(202612232)
        for shape in SHAPES:
            for bar_in in (3.6, 4.0, 4.4):
                dr, words = scene(shape, bar_in=bar_in)
                feet = split(read(*scene(shape, bar_in=bar_in, own=None)))[2]
                for f in M.turns():
                    for _ in range(2):
                        d2, w2, _t = M.moved(dr, words, [], f, rng)
                        res = read(d2, w2)
                        bar, stem, lf = split(res, f)
                        self.assertEqual((bar, stem), SETTLED, (shape, bar_in))
                        self.assertEqual(res["unattached"], [])
                        self.assertAlmostEqual(lf, feet, places=1)

    def test_a_missing_fact_leaves_the_question_in_every_mirror_turn_and_order(self):
        rng = random.Random(202612233)
        for name, (kw, want) in MISSING.items():
            for shape in SHAPES:
                dr, words = scene(shape, **kw)
                for f in M.turns():
                    d2, w2, _t = M.moved(dr, words, [], f, rng)
                    res = read(d2, w2)
                    bar, stem, _lf = split(res, f)
                    self.assertEqual((bar, stem), want, (name, shape))
                    text = kw.get("tag", "1")
                    un = [u for u in res["unattached"] if u["text"] == text and "ends in the end of another" in u["why"]]
                    self.assertEqual(len(un), 1, (name, shape, res["unattached"]))
                    self.assertGreaterEqual(len(un[0]["candidates"]), 1, (name, shape))

    def test_without_a_legend_it_is_asked(self):
        bar, _stem, _lf = split(read(*scene(), legend=None))
        self.assertEqual(bar, [("untyped", "None")])


class TheRestOfTheReadersRulesHold(unittest.TestCase):

    def test_another_leader_of_the_tag_does_not_hide_the_crossed_wall(self):
        # the tag's other leader names a third wall: every wall one of its leaders settles is its type
        dr, words = scene("open", others=[(CX + 10.0, Y0 - 50, 1202.0, Y0 - 50)])
        dr.append(G._draw("A-WALL", G._seg(1200, 500, 1200, 680), G._seg(1200 + 4 * Q, 500, 1200 + 4 * Q, 680)))
        res = read(dr, words)
        self.assertEqual(sorted((w["axis"], w["type"]) for w in res["walls"]), [("h", "1"), ("v", "1"), ("v", "2")])

    def test_two_walls_crossed_is_still_asked(self):
        # a second 4" wall above the first, crossed by the same leader: which of the two is not said
        dr, words = scene("open")
        dr[2]["items"] = dr[2]["items"][:4] + [G._seg(CX, Y0 - 40, CX, Y0 + 4 * Q + 4.0)]
        dr.append(G._draw("A-WALL", G._seg(700, Y0 - 25, 1300, Y0 - 25), G._seg(700, Y0 - 25 + 4 * Q, 1300, Y0 - 25 + 4 * Q)))
        res = read(dr, words)
        self.assertEqual([w["status"] for w in res["walls"] if w["axis"] == "h"], ["untyped", "untyped"])
        self.assertEqual([u["text"] for u in res["unattached"]], ["1"])

    def test_a_wall_this_rule_named_never_settles_another_tag(self):
        # tag 2A crosses a 6" wall and ends in the end of the bar; the bar is a 1 only by this rule: 2A is still asked
        dr, words = scene("closed")
        t6 = 6 * Q
        x1 = 1300.0
        dr.append(G._draw("A-WALL", G._seg(x1, 500, x1, 1000), G._seg(x1 + t6, 500, x1 + t6, 1000)))
        d, w = G.tag("2A", x1 + 60, Y0 + 2 * Q, leader_to=(x1 + 60, Y0))
        d["items"] = d["items"][:4] + [G._seg(x1 + 50, Y0 + 2 * Q, x1 - 4.0, Y0 + 2 * Q)]
        d["rect"] = (x1 - 4.0, Y0 - 10, x1 + 70, Y0 + 20)
        want = None
        for order in (lambda z: z, lambda z: z[::-1]):
            res = read(order(dr + [d]), order(words + [w]))
            got = sorted((w_["axis"], round(w_["thick_in"]), w_["status"], str(w_.get("type"))) for w_ in res["walls"])
            self.assertIn(("h", 4, "typed", "1"), got)
            self.assertEqual([u["text"] for u in res["unattached"]], ["2A"])
            self.assertIn(("v", 6, "untyped", "None"), got)
            self.assertEqual(want or got, got)
            want = got

    def test_a_third_wall_that_stops_beside_the_leader_is_not_crossed(self):
        # layered set B: a 4" wall in line with a 6" wall tagged 2; where they meet, a 6" wall tagged 2 leaves sideways.
        # Tag 1's leader crosses the 4" wall and pokes into the sideways wall's end; the 6" wall in line stops beside it
        t4, t6 = 4 * Q, 6 * Q
        x0, y0 = 1000.0, 700.0
        dr = [G._draw("A-WALL", G._seg(x0, y0, x0, y0 + 60), G._seg(x0 + t4, y0, x0 + t4, y0 + 60)),
              G._draw("A-WALL", G._seg(x0, y0 - 150, x0, y0), G._seg(x0 + t6, y0 - 150, x0 + t6, y0)),
              G._draw("A-WALL", G._seg(x0 + t6, y0, x0 + 150, y0), G._seg(x0 + t6, y0 + t6, x0 + 150, y0 + t6))]
        words = []
        for text, x, y, ld in (("1", x0 - 40, y0 + t6 - 1, (x0 - 30, y0 + t6 - 1, x0 + t6 + 4, y0 + t6 - 1)),
                               ("2", x0 - 60, y0 - 80, (x0 - 50, y0 - 80, x0 + t6 / 2, y0 - 80)),
                               ("2", x0 + 110, y0 - 60, (x0 + 110, y0 - 50, x0 + 110, y0 + t6 / 2))):
            d, w = G.tag(text, x, y, leader_to=(x, y + 40))
            d["items"] = d["items"][:4] + [G._seg(*ld)]
            d["rect"] = (min(ld[0], ld[2], x - 10), min(ld[1], ld[3], y - 10), max(ld[0], ld[2], x + 10), max(ld[1], ld[3], y + 10))
            dr.append(d)
            words.append(w)
        rng = random.Random(202612235)
        for f in M.turns():
            d2, w2, _t = M.moved(dr, words, [], f, rng)
            res = read(d2, w2)
            self.assertEqual(sorted((w_["thick_in"], w_["status"], str(w_.get("type"))) for w_ in res["walls"]),
                             [(4.0, "typed", "1"), (6.0, "typed", "2"), (6.0, "typed", "2")])
            self.assertEqual(res["unattached"], [])

    def test_at_an_l_corner_only_a_wall_the_leader_crosses_is_named(self):
        # the corner's square drawn as the crossed wall's: the leader crosses it. Drawn as neither's (the wall stops at
        # the one the leader ends in): the leader never crosses it, and it is not typed by elimination
        rng = random.Random(202612234)
        for shape, bar_want, loose in (("bar_corner", ("typed", "1"), []), ("corner", ("untyped", "None"), ["1"])):
            dr, words = scene(shape)
            for f in M.turns():
                d2, w2, _t = M.moved(dr, words, [], f, rng)
                res = read(d2, w2)
                bar, stem, _lf = split(res, f)
                self.assertEqual((bar, stem), ([bar_want], [("typed", "2")]), shape)
                self.assertEqual([u["text"] for u in res["unattached"]], loose, shape)

    def test_a_leader_beside_a_wall_that_only_touches_the_end_never_names_it(self):
        # a 4" wall that meets the stem's SIDE near its end, on one side or on both (the stem's faces run on past it): the
        # leader runs into the stem and never crosses that wall
        ts, tb = 6 * Q, 4 * Q
        xa, xb = CX - ts / 2, CX + ts / 2
        for sides in (((700, xa),), ((700, xa), (xb, 1300))):
            dr = [G._draw("A-WALL", G._seg(xa, Y0, xa, 1100), G._seg(xb, Y0, xb, 1100))]
            dr += [G._draw("A-WALL", G._seg(x0, Y0 + 2, x1, Y0 + 2), G._seg(x0, Y0 + 2 + tb, x1, Y0 + 2 + tb)) for x0, x1 in sides]
            words = []
            for text, x, y, end in (("1", CX, Y0 - 50, (CX, Y0 + 14)), ("2", xb + 60, 950, None)):
                d, w = G.tag(text, x, y, leader_to=end or (x, y - 40))
                if end is None:
                    d["items"] = d["items"][:4] + [G._seg(xb + 50, 950, CX, 950)]
                dr.append(d)
                words.append(w)
            res = read(dr, words)
            self.assertEqual({w_["status"] for w_ in res["walls"] if w_["axis"] == "h"}, {"untyped"}, sides)
            self.assertEqual([w_.get("type") for w_ in res["walls"] if w_["axis"] == "v"], ["2"], sides)

    def test_the_crossed_wall_with_its_own_tag_of_the_same_type_is_one_wall_of_that_type(self):
        for shape in SHAPES:
            res = read(*scene(shape, bar_tag="1"))
            self.assertEqual(split(res)[:2], SETTLED, shape)
            self.assertEqual(res["unattached"], [])

    def test_a_crossed_wall_tagged_another_type_is_not_given_a_second_one_at_the_joint(self):
        res = read(*scene("open", bar_tag="1A"), legend={**LEGEND, "1A": 4.0})
        self.assertEqual(split(res)[:2], ([("typed", "1A")], [("typed", "2")]))
        self.assertEqual([u["text"] for u in res["unattached"]], ["1"])


class NoQuestionIsAsked(unittest.TestCase):

    def test_the_settled_tag_asks_nothing_and_its_feet_are_the_types(self):
        from lib import plan_layer_questions as lq
        from lib import plan_takeoff_trades as tt
        for own, n in (("2", 0), (None, 1)):
            res = read(*scene(own=own))
            rows = G._rows(res)
            self.assertEqual(len([u for u in lq.units(rows) if u["kind"] == lq.TAG_Q]), n)
            one = sum(l.qty for l in tt.wall_lines(rows, [], {}, layer_answers={}).lines
                      if l.item == "Wall type 1" and l.qty is not None and l.basis.startswith("Gross LF ("))
            bar = sum(w["lf"] for w in res["walls"] if w["axis"] == "h")
            self.assertAlmostEqual(one, 0.0 if n else bar, places=1)


if __name__ == "__main__":
    unittest.main()
