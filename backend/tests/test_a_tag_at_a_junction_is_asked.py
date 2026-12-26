"""A TAG WHOSE LEADER ENDS WHERE WALLS MEET IS ASKED, NEVER GUESSED (ruled 2026-12-23, walls on any set; lib.plan_walls
unattached tags, lib.plan_layer_questions TAG_Q, lib.plan_takeoff_trades.wall_lines).

A tag's leader names the wall it ends in or crosses. At a T junction the leader runs through the gap where one wall
meets another and ends in the wall that meets it: the drawing does not say which of the two the tag names, so the tag
names no wall. Then:

  1. THE WALLS IT REACHES ARE OFFERED: every wall without a type, at least a foot long, whose run the tag's leader
     touches. A picture of each, in red, with the tag boxed. One wall: it is pre-filled. Two or more: none is.
  2. A PICK TYPES THAT WALL as the tag, said to be a person's answer, never a tag; "None of these walls" types nothing;
     two people's different picks are a dispute and type nothing until somebody answers from the screen showing both.
  3. IT IS ASKED ONLY IF IT FITS IN THE SET'S 8 (most feet first); otherwise it is named with its feet, never asked.
"""
from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_layer_is_named_or_asked as G  # noqa: E402

Q = G.Q
T6 = 6 * Q
XA, XB = 300 - T6 / 2, 300 + T6 / 2
T0 = datetime(2026, 12, 23, 9, 0, tzinfo=timezone.utc)


def lq():
    from lib import plan_layer_questions as m
    assert hasattr(m, "TAG_Q"), "lib.plan_layer_questions has no TAG_Q"
    return m


def junction(extra=(), sliver=False):
    """An east-west 6" wall broken where a north-south 6" wall meets it from below; tag 2A above, its leader down through
    the gap, ending just inside the wall that meets it."""
    h = G._draw("A-WALL", G._seg(100, 300, XA, 300), G._seg(XB, 300, 500, 300),
                G._seg(100, 300 + T6, XA, 300 + T6), G._seg(XB, 300 + T6, 500, 300 + T6))
    v = G._draw("A-WALL", G._seg(XA, 300 + T6, XA, 600), G._seg(XB, 300 + T6, XB, 600))
    d, w = G.tag("2A", 300, 240, leader_to=(300, 300 + T6 + 6))
    dr = [h, v, d] + list(extra)
    if sliver:                                     # a 2" piece in the gap (a line at the junction)
        dr.append(G._draw("A-WALL", G._seg(298.5, 300, 298.5, 306), G._seg(301.5, 300, 301.5, 306)))
    return G._rows(G.read(dr, [w]))


def walls_of(rows):
    return [r for r in rows if (r.get("payload") or {}).get("kind") == "wall"]


def tag_units(rows):
    return [u for u in lq().units(rows) if u["kind"] == lq().TAG_Q]


def answer(u, value, who="u1", name="Ann", choice=None, prior=None, at=T0):
    return lq().make_answer("proj", "co", u, value, user_id=who, name=name, role="pm", now=at, choice=choice, prior=prior)


def figures(rows, answers):
    from lib import plan_takeoff_trades as tt
    res = tt.wall_lines(rows, [], {}, layer_answers=answers)
    out = {}
    for l in res.lines:
        if l.qty is not None and l.basis.startswith("Gross LF ("):
            out[l.item] = round(out.get(l.item, 0.0) + l.qty, 2)
    return out, res


def east_west(u):
    return next(c["value"] for c in lq().person_question(u, {}, 1, 1)["choices"] if "|h|" in c["value"])


class TheWallsItReachesAreOffered(unittest.TestCase):

    def test_the_tag_names_no_wall_and_both_walls_it_reaches_are_offered(self):
        rows = junction()
        self.assertEqual(sorted(r["payload"]["axis"] for r in walls_of(rows) if r["status"] == "untyped"), ["h", "v"])
        us = tag_units(rows)
        self.assertEqual(len(us), 1)
        q = lq().person_question(us[0], {}, 1, 1)
        self.assertIn("Which wall does tag 2A name?", q["question"])
        # this wall / that wall / both (ruled 2026-12-23, "a leader that crosses one wall and ends in another")
        self.assertEqual(len(q["choices"]), 3)
        self.assertEqual(q["choices"][-1]["value"], lq().TAG_ALL)
        self.assertIsNone(q["prefill"])
        self.assertEqual(q["buttons"]["no"], "None of these walls")
        self.assertEqual(len(lq().crop_targets(us[0])), 2)          # a picture of each wall it reaches
        for t in lq().crop_targets(us[0]):
            self.assertTrue(t["pieces"])
            self.assertTrue(t["box"])                              # the tag boxed

    def test_a_piece_under_a_foot_is_never_offered(self):
        q = lq().person_question(tag_units(junction(sliver=True))[0], {}, 1, 1)
        self.assertEqual(len(q["choices"]), 3)                     # the two walls, and both (no sliver)

    def test_one_wall_reached_is_prefilled(self):
        # the wall that meets it is a stub under a foot (never offered): only the east-west wall is
        h = G._draw("A-WALL", G._seg(100, 300, XA, 300), G._seg(XB, 300, 500, 300),
                    G._seg(100, 300 + T6, XA, 300 + T6), G._seg(XB, 300 + T6, 500, 300 + T6))
        v = G._draw("A-WALL", G._seg(XA, 300 + T6, XA, 300 + T6 + 10), G._seg(XB, 300 + T6, XB, 300 + T6 + 10))
        d, w = G.tag("2A", 300, 240, leader_to=(300, 300 + T6 + 3))
        us = tag_units(G._rows(G.read([h, v, d], [w])))
        self.assertEqual(len(us), 1)
        q = lq().person_question(us[0], {}, 1, 1)
        self.assertEqual(len(q["choices"]), 1)
        self.assertIn("|h|", q["choices"][0]["value"])
        self.assertEqual(q["prefill"], q["choices"][0]["value"])


class APickTypesThatWall(unittest.TestCase):

    def setUp(self):
        self.rows = junction()
        self.u = tag_units(self.rows)[0]

    def test_a_pick_counts_that_wall_as_the_tag_said_as_a_persons_answer(self):
        before, _ = figures(self.rows, {})
        a = answer(self.u, "yes", choice=east_west(self.u))
        got, res = figures(self.rows, {self.u["id"]: a})
        self.assertAlmostEqual(got["Wall type 2A"], 22.22, places=1)
        # the walls its leader reaches stand on the floor's "type asked" line until answered (ruled 2026-12-23: a guess
        # never beats a tag - they are not walls "no tag reaches"); once answered, the wall that was not picked waits for
        # nobody (2026-12-24: a line that says "asked" matches a question that waits)
        self.assertNotIn("Walls, type asked", got)
        self.assertAlmostEqual(got["Walls, type not settled"], before["Walls, type asked"] - 22.22, places=1)
        line = next(l for l in res.lines if l.item == "Wall type 2A")
        self.assertIn("Ann", line.note)
        self.assertIn("not tagged", line.note)

    def test_none_of_these_types_nothing(self):
        before, _ = figures(self.rows, {})
        got, _ = figures(self.rows, {self.u["id"]: answer(self.u, "no")})
        self.assertEqual({"Walls, type asked": got["Walls, type not settled"]}, before)      # the same feet, waiting for nobody

    def test_a_choice_not_offered_is_refused(self):
        with self.assertRaises(ValueError):
            answer(self.u, "yes", choice="not-a-wall")

    def test_two_peoples_different_picks_are_a_dispute(self):
        before, _ = figures(self.rows, {})
        cs = [c["value"] for c in lq().person_question(self.u, {}, 1, 1)["choices"]]
        a1 = answer(self.u, "yes", choice=cs[0])
        a2 = answer(self.u, "yes", who="u2", name="Bob", choice=cs[1], prior=a1, at=T0.replace(hour=10))
        q = lq().person_question(self.u, {self.u["id"]: a2}, 1, 1)
        self.assertTrue(q["disputed"])
        self.assertIn("Ann", q["callout"])
        self.assertIn("Bob", q["callout"])
        got, _ = figures(self.rows, {self.u["id"]: a2})
        self.assertEqual(got, before)


class ThroughTheApp(unittest.TestCase):

    def test_a_pm_picks_the_wall_and_the_takeoff_counts_it(self):
        import test_layer_questions_routes as R
        h = R.Harness()
        h.walls = junction()
        qs = R.run(h.send("pm_full", "GET", "layer-questions")).json()["questions"]
        q = next(x for x in qs if x["kind"] == "tag_wall")
        bad = R.run(h.send("pm_full", "POST", f"layer-questions/{q['id']}/answer", json=R.body(q, "yes", choice="x")))
        self.assertEqual(bad.status_code, 422, bad.text[:200])
        pick = next(c["value"] for c in q["choices"] if "|h|" in c["value"])
        ok = R.run(h.send("pm_full", "POST", f"layer-questions/{q['id']}/answer", json=R.body(q, "yes", choice=pick)))
        self.assertEqual(ok.status_code, 200, ok.text[:200])
        self.assertAlmostEqual(dict(h.wall_figures()).get("Wall type 2A", 0.0), 22.22, places=1)


class AskedOnlyIfItFits(unittest.TestCase):

    def test_with_eight_bigger_questions_it_is_named_and_not_asked(self):
        # eight layers nobody named, each drawing more feet than either wall the tag reaches
        extra = [G.h_wall(f"LAYER {i}", 700 + 30 * i, 100, 40 * 12, 4) for i in range(8)]
        rows = junction(extra)
        got = lq().asked(rows)
        self.assertNotIn(lq().TAG_Q, [u["kind"] for u in got["units"]])
        left = [n for n in got["not_asked"] if n["kind"] == lq().TAG_Q]
        self.assertEqual(len(left), 1)
        self.assertIn("2A", left[0]["what"])
        self.assertIn("not known", left[0]["what"])

    def test_with_room_in_the_eight_it_is_asked(self):
        self.assertIn(lq().TAG_Q, [u["kind"] for u in lq().asked(junction())["units"]])


if __name__ == "__main__":
    unittest.main()
