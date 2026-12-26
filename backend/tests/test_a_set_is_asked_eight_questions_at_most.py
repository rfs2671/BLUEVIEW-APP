"""EIGHT QUESTIONS AT MOST PER SET, MOST FEET FIRST (ruled 2026-12-23, walls on any set; lib.plan_layer_questions.asked).

Every question the walls of one set raise - is this layer walls, which sheet defines a type, a stud with no width, walls
drawn off their legend's thickness, what type the walls no tag reaches are - is weighed by the feet its answer decides.
The set is asked the MAX_PER_SET (8) with the most feet; every other one is NAMED with its feet as "type not known",
never asked, never waited on:

  1. the questions route lists at most 8 per set, most feet first, and names the rest with their feet;
  2. a question that is not asked cannot be answered (404), and nothing waits on it: a layer not asked says so on the
     floor ("not asked"), never "answer Are these walls?"; walls drawn off their legend's thickness that are not asked
     are "type not known", never "until a person answers";
  3. each set (drawing track) has its own 8.

INVARIANT, over random sets: at most 8 asked per set; no question left out has more feet than one asked; asked and not
asked together are every question.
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
import test_a_wall_legend_is_read_across_the_set as LG  # noqa: E402

Q = G.Q
#: ten legend types, 1" apart, so each wall is offered exactly one
THICK = [3.0 + i for i in range(10)]
LEG = ("A-102", 37, [x for i, t in enumerate(THICK)
                     for x in LG.entry(str(21 + i), "INTERIOR PARTITION", 100, 100 + 120 * i, ["(1 HOUR RATED)"],
                                       side_dims=[f'{t:g}"'])])


def lq():
    from lib import plan_layer_questions as m
    return m


def legend(rows, track="filed"):
    from lib import plan_wall_legend as wl
    return wl.apply(LG._found(LEG), rows, track=track)


def a_set(feet, track="filed", extra=(), words=(), page_id="p2"):
    """One floor: an untagged wall of each THICK[i], feet[i] long, plus `extra` drawings."""
    dr = [G.h_wall("A-WALL", 100 + 60 * i, 100, f * 12, THICK[i]) for i, f in enumerate(feet)]
    return G._rows(G.read(dr + list(extra), list(words)), page_id=page_id, track=track)


FEET = [10, 55, 20, 45, 30, 50, 15, 40, 25, 35]             # ten questions, every one a different number of feet


def takeoff(rows, answers=None):
    from lib import plan_takeoff_trades as tt
    return tt.wall_lines(rows, [], {}, layer_answers=answers or {})


class EightAtMostMostFeetFirst(unittest.TestCase):

    def test_ten_questions_ask_the_eight_with_the_most_feet_and_name_the_other_two(self):
        rows = legend(a_set(FEET))
        self.assertEqual(len(lq().units(rows)), 10)
        got = lq().asked(rows)
        self.assertEqual([round(u["lf"]) for u in got["units"]], [55, 50, 45, 40, 35, 30, 25, 20])
        self.assertEqual([(n["lf"], n["kind"]) for n in got["not_asked"]], [(15.0, "wall_thickness"), (10.0, "wall_thickness")])
        for n in got["not_asked"]:
            self.assertIn("type not known", n["what"])
            self.assertIn("walls with no tag", n["what"])

    def test_a_layer_that_is_not_asked_says_so_and_never_asks_to_be_answered(self):
        small = G.h_wall("INT-PTN", 800, 100, 48, 4)            # 4 ft of paired faces on a layer nobody named
        rows = legend(a_set(FEET, extra=[small]))
        got = lq().asked(rows)
        self.assertNotIn("layer_confirm", [u["kind"] for u in got["units"]])
        self.assertIn("layer_confirm", [n["kind"] for n in got["not_asked"]])
        why = " ".join(l.reason for l in takeoff(rows).refused)
        self.assertIn("INT-PTN", why)
        self.assertIn("not asked", why)
        self.assertNotIn("Are these walls?", why)

    def test_a_big_layer_is_asked_first(self):
        big = G.h_wall("INT-PTN", 800, 100, 70 * 12, 4)
        got = lq().asked(legend(a_set(FEET, extra=[big])))
        self.assertEqual(got["units"][0]["kind"], "layer_confirm")
        self.assertEqual(len(got["units"]), 8)

    def test_walls_drawn_off_their_legend_thickness_that_are_not_asked_are_type_not_known(self):
        # a 4 ft wall tagged 21 (the legend's 3") drawn 4 1/2" thick: the least feet of eleven questions
        d, w = G.tag("21", 150, 700 + 60, leader_to=(150, 700 + 4.5 * Q))
        rows = legend(a_set(FEET, extra=[G.h_wall("A-WALL", 700, 100, 48, 4.5), d], words=[w]))
        got = lq().asked(rows)
        self.assertIn("legend_mismatch", [n["kind"] for n in got["not_asked"]])
        why = " ".join(l.reason for l in takeoff(rows).refused)
        self.assertIn("type not known", why)
        self.assertIn("not asked", why)
        self.assertNotIn("until a person answers", why)

    def test_each_set_has_its_own_eight(self):
        rows = legend(a_set(FEET, "filed")) + legend(a_set(FEET, "post_co", page_id="p9"), "post_co")
        got = lq().asked(rows)
        self.assertEqual(len(got["units"]), 16)
        self.assertEqual(sorted({u["track"] for u in got["units"]}), ["filed", "post_co"])
        self.assertEqual(len(got["not_asked"]), 4)


class ThroughTheApp(unittest.TestCase):

    def test_the_route_lists_eight_names_the_rest_and_refuses_an_answer_to_one_not_asked(self):
        import test_layer_questions_routes as R
        h = R.Harness()
        h.walls = legend(a_set(FEET))
        res = R.run(h.send("pm_full", "GET", "layer-questions")).json()
        self.assertEqual(len(res["questions"]), 8)
        self.assertEqual([round(n["lf"]) for n in res["not_asked"]], [15, 10])
        left = lq().asked(h.walls)["not_asked"][0]
        fake = {"id": left["id"], "geometry_hash": "x", "rev": None, "evidence_hash": None}
        r = R.run(h.send("pm_full", "POST", f"layer-questions/{left['id']}/answer", json=R.body(fake, "no")))
        self.assertEqual(r.status_code, 404, r.text[:200])


class TheRuleOverRandomSets(unittest.TestCase):

    def test_never_more_than_eight_and_never_a_bigger_one_left_out(self):
        rnd = random.Random(20261223)
        for _ in range(12):
            n = rnd.randint(1, 10)
            feet = [rnd.randint(3, 60) for _i in range(n)]
            extra = [G.h_wall("INT-PTN", 800, 100, rnd.randint(4, 70) * 12, 4)] if rnd.random() < 0.5 else []
            rows = legend(a_set(feet, extra=extra))
            got = lq().asked(rows)
            every = {u["id"] for u in lq().units(rows)}
            self.assertLessEqual(len(got["units"]), lq().MAX_PER_SET)
            self.assertEqual({u["id"] for u in got["units"]} | {x["id"] for x in got["not_asked"]}, every)
            if got["not_asked"]:
                self.assertGreaterEqual(min(lq().feet(u, rows) for u in got["units"]),
                                        max(x["lf"] for x in got["not_asked"]), (feet, extra))


if __name__ == "__main__":
    unittest.main()
