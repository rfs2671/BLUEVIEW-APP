"""A TAG BEATS A SHAPE, AN ANSWER BELONGS TO ITS TAG, A TAG IS ALL ITS WORDS, A PLACE IS WHERE THE INK IS (2026-12-25;
lib.plan_walls, lib.plan_walls_offaxis, lib.plan_layer_questions, lib.plan_wall_type, lib.plan_takeoff_trades), on invented plans.

A closed frame in which a type tag's leader ends is wall; with no tag, one longer than a window is held as "wall or window". Two
tags of one type each name their own walls, whoever answers. Every word inside a tag is the tag's, only a dimension printed over it
is not. Two walls side by side are one only where the tagged type's own thickness says so. Every place of every row lies on the
plan. A window's symbol takes off only what it covers of the wall's own gap. A tagged wall with a doorway, beside a shorter wall,
is still the wall its tag names.
"""
from __future__ import annotations

import copy
import datetime as dt
import math
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_stated_wall_is_its_own_feet_and_type as S  # noqa: E402
from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_wall_type as wt  # noqa: E402
from lib import plan_walls as pw  # noqa: E402

E, W, G, Q, R, L = S.E, S.W, S.G, S.Q, S.R, S.L
LEG = {"1": 4.0, "2": 8.0, "5": 8.0, "6": 10.0, "7": 12.0, "9": 6.0}


def read(dr, words=(), leg=None):
    leg = dict(LEG if leg is None else leg)
    return E.read(dr, words, legend_tags=leg, legend_thicknesses=sorted(t for t in leg.values() if t))


def tagged(*tags):
    got = [E.tag(t, x, y - 60, x, y) for t, x, y in tags]
    return [d for d, _w in got], [w for _d, w in got]


def tone(*boxes):
    return [dict(G._draw("A-WALL-PATT", *[G._seg(*a, *b) for a, b in zip(R(*q), R(*q)[1:] + R(*q)[:1])]), filled=True, colour=(150, 150, 150))
            for q in boxes]


def feet(res):
    out = {}
    for w in res["walls"]:
        out[str(w["type"])] = out.get(str(w["type"]), 0.0) + w["lf"]
    return {k: round(v + 0.004, 1) for k, v in out.items()}


def held(res, what):
    return [round(m["lf"], 1) for m in res["not_measured"] if m["what"] == what]


def windows(res):
    return [round(n["lf"], 1) for n in res["not_counted"] if n["why"].startswith("window")]


class ATagBeatsAShape(unittest.TestCase):

    def wall(self, a, b, *tags, toned=False, middle=(6.0,)):
        """An 8" wall 300..900 whose stretch a..b has lines in its middle and a line across at each end."""
        dr, words = tagged(*tags)
        dr += [E.box(300, 500, 900, 512), W.seg(L, *[(a, 500 + z, b, 500 + z) for z in middle], (a, 500, a, 512), (b, 500, b, 512))]
        return read(dr + (tone((300, 500, a, 512), (b, 500, 900, 512)) if toned else []), words)

    def test_a_stretch_a_tag_points_into_is_wall(self):
        for toned in (False, True):
            for a, b in ((450, 750), (540, 648)):                                       # 16.7 ft; 6 ft
                res = self.wall(a, b, ("2", 350, 502), ("2", 850, 502), ("5", 600, 502), toned=toned)
                self.assertEqual((feet(res), windows(res), held(res, "wall or window")),
                                 ({"2": round((600 - (b - a)) / 18, 1), "5": round((b - a) / 18, 1)}, [], []), (toned, a))

    def test_a_leader_through_it_or_a_tag_against_it_tells_as_on_any_wall(self):
        for toned in (False, True):
            for a, b in ((450, 750), (555, 645)):                                       # 16.7 ft; 5 ft
                want = {"2": round((600 - (b - a)) / 18, 1), "5": round((b - a) / 18, 1)}
                for past in (1.5, 6, 24):                                               # the leader runs on past the far face
                    res = self.wall(a, b, ("2", 350, 502), ("2", 850, 502), ("5", 600, 512 + past), toned=toned)
                    self.assertEqual((feet(res), windows(res), held(res, "wall or window"), res["unattached"]), (want, [], [], []), (toned, a, past))
                # a tag with no leader, its symbol touching the wall and its middle off it
                dr, words = tagged(("2", 350, 502), ("2", 850, 502))
                d, w = E.tag("5", 600, 492, 600, 492)
                dr += [d, E.box(300, 500, 900, 512), W.seg(L, (a, 506, b, 506), (a, 500, a, 512), (b, 500, b, 512))]
                res = read(dr + (tone((300, 500, a, 512), (b, 500, 900, 512)) if toned else []), words + [w])
                self.assertEqual((feet(res), windows(res), res["unattached"]), (want, [], []), (toned, a))

    def test_a_leader_that_only_passes_through_a_window_unsays_nothing(self):
        # it ends in another wall, or runs through a frame on a window layer
        dr, words = tagged(("2", 350, 502), ("2", 850, 502), ("5", 600, 562))
        frame = lambda ly: W.seg(ly, (540, 506, 648, 506), (540, 500, 540, 512), (648, 500, 648, 512))                 # noqa: E731
        res = read(dr + [E.box(300, 500, 900, 512), frame(L), E.box(300, 560, 900, 572)], words)
        self.assertEqual((feet(res), windows(res)), ({"2": 27.3, "5": 33.3}, [6.0]))

    def test_an_untagged_frame_longer_than_a_window_is_held_with_its_place(self):
        for toned in (False, True):
            res = self.wall(450, 750, ("2", 350, 502), ("2", 850, 502), toned=toned)
            self.assertEqual((feet(res), windows(res), held(res, "wall or window")), ({"2": 16.7}, [], [16.7]), toned)
            row = next(m for m in res["not_measured"] if m["what"] == "wall or window")
            self.assertEqual([[round(z) for z in q] for q in row["places"]], [[450, 500, 750, 512]])
            self.assertEqual(len(res["not_measured"]), 1, res["not_measured"])                          # (never named twice)

    def test_a_frame_as_long_as_a_window_is_a_window(self):
        self.assertEqual(windows(self.wall(540, 648, ("2", 350, 502), ("2", 850, 502))), [6.0])

    def test_a_long_window_on_a_window_layer_stays_a_window(self):
        dr, words = tagged(("2", 350, 502), ("2", 850, 502))
        res = read(dr + [E.box(300, 500, 900, 512), W.seg("A-GLAZ", (450, 505, 750, 505), (450, 507, 750, 507), (450, 505, 450, 507), (750, 505, 750, 507))], words)
        self.assertEqual((feet(res), held(res, "wall or window")), ({"2": 16.7}, []))


class AnAnswerBelongsToItsTag(unittest.TestCase):

    def rooms(self):
        """A 6" wall across, met from below by two others; at each meeting a tag whose leader runs down through the gap."""
        t, h, words, dr = 6 * Q, [], [], []
        ends = [100] + [z for x in (300, 600) for z in (x - t / 2, x + t / 2)] + [800]
        for a, b in zip(ends[::2], ends[1::2]):
            h += [G._seg(a, 300, b, 300), G._seg(a, 300 + t, b, 300 + t)]
        for x, text in ((300, "2A"), (600, "2A")):
            dr.append(G._draw("A-WALL", G._seg(x - t / 2, 300 + t, x - t / 2, 600), G._seg(x + t / 2, 300 + t, x + t / 2, 600)))
            d, w = G.tag(text, x, 240, leader_to=(x, 300 + t + 6))
            dr.append(d)
            words.append(w)
        rows = G._rows(G.read([G._draw("A-WALL", *h)] + dr, words))
        us = [u for u in lq.asked(rows)["units"] if u["kind"] == lq.TAG_Q]
        self.assertEqual(len(us), 2)
        return rows, us

    def say(self, u, who, day, axis, prior=None):
        c = next(c for c in u["choice_covers"] if f"|{axis}|" in c)
        return lq.make_answer("p", "c", u, "yes", user_id=who, name=who, role="admin", now=dt.datetime(2026, 12, day), choice=c, prior=prior)

    def test_two_tags_of_one_type_each_name_their_own_wall(self):
        rows, (u, v) = self.rooms()
        for who in ("Ann", "Bob"):
            ans = {u["id"]: self.say(u, "Ann", 1, "v"), v["id"]: self.say(v, who, 2, "v")}
            rd = wt.Read(rows, ans)
            got = [rd.of(r) for r in rows if r["payload"].get("kind") == "wall" and r["payload"].get("axis") == "v"]
            self.assertEqual([(s.type, bool(s.why)) for s in got], [("2A", False)] * 2, who)
            self.assertEqual([lq.person_question(z, ans, 1, 2)["disputed"] for z in (u, v)], [False, False], who)

    def test_an_answer_goes_with_its_tag_when_a_revised_sheet_moves_or_drops_it(self):
        rows, (u, v) = self.rooms()
        old = {u["id"]: self.say(u, "Ann", 1, "h")}
        named = lambda rs, ans: [r["payload"]["axis"] for r in rs if r["payload"].get("kind") == "wall" and wt.Read(rs, ans).of(r).type == "2A"]  # noqa: E731
        self.assertEqual(named(rows, old), ["h"])
        at, other = u["tag_places"][0][1:], round(v["tag_places"][0][1])
        mine = lambda r: r["payload"].get("kind") == "unattached_tag" and math.dist(r["payload"]["at"], at) < 1                  # noqa: E731
        for by in (3.0, 12.0, None):                              # moved a little; moved to another place; gone
            new = copy.deepcopy(rows)
            if by is None:
                new = [r for r in new if not mine(r)]
            for r in new:
                if mine(r):
                    p = r["payload"]
                    p["at"] = [p["at"][0], p["at"][1] - by]
            us = [z for z in lq.asked(new, old)["units"] if z["kind"] == lq.TAG_Q]
            said = {round(z["tag_places"][0][1]): lq.person_question(z, old, 1, 2)["answer"] for z in us}
            self.assertEqual(said, {round(at[0]): "yes" if by == 3.0 else None, other: None} if by else {other: None}, by)
            self.assertEqual(named(new, old), ["h"] if by == 3.0 else [], by)
            # the next answer is the only one that stands
            z = next(z for z in us if (round(z["tag_places"][0][1]) == other) == (by is None))
            self.assertEqual(named(new, dict(old, **{z["id"]: self.say(z, "Ann", 3, "v", prior=old.get(z["id"]))})), ["v"], by)

    def test_two_answers_to_one_tag_disagree(self):
        rows, (u, _v) = self.rooms()
        one = self.say(u, "Ann", 1, "v")
        ans = {u["id"]: self.say(u, "Bob", 2, "h", prior=one)}
        self.assertTrue(lq.person_question(u, ans, 1, 2)["disputed"])


class ATagIsAllItsWords(unittest.TestCase):
    AT = (600.0, 440.0)

    def plan(self, word, leg, more=(), lines=()):
        """An 8" wall tagged P4 with a smaller `word` under it, inside the same diamond."""
        cx, cy = self.AT
        dr, words = tagged(("P4", 600, 502))
        words = [("P4", cx, cy)] + ([(word, cx, cy + 6.5)] if word else []) + [(t, (a + c) / 2, (b + d) / 2) for t, a, b, c, d in more]
        boxes = [("P4", cx - 5, cy - 3, cx + 5, cy + 3, "ltr")] + ([(word, cx - 6, cy + 4, cx + 6, cy + 9, "ltr")] if word else []) \
            + [(*q, "ltr") for q in more]
        with mock.patch.object(G.Page, "directed_word_boxes", boxes, create=True):
            return read(dr + [E.box(300, 500, 900, 512)] + list(lines), words, leg)

    def test_a_word_that_is_not_understood_is_never_left_off(self):
        for word in ("1HR", "2HR", "120", "STC", '8"', "A"):
            # (the whole tag is what the wall is said to be tagged; the gate then finds no such type in the set's legend)
            self.assertEqual(feet(self.plan(word, {"P4": 8.0, "P3": 6.0})), {"P4" + word: 33.3}, word)

    def test_a_type_of_exactly_those_words_is_that_type(self):
        for name in ("P4-1HR", "P4 1HR", "P41HR"):
            self.assertEqual(feet(self.plan("1HR", {"P4": 8.0, name: 8.0})), {name: 33.3}, name)

    def test_a_dimension_printed_over_a_tag_is_not_its_word(self):
        # 2'-6" printed across the foot of the diamond, its line drawn under it; with no such line it may be the tag's
        cx, cy = self.AT
        dim = [("2'-6", cx - 24, cy + 1.0, cx - 8, cy + 7.0), ('"', cx - 5, cy + 1.0, cx - 2, cy + 7.0)]
        line = [G._draw("A-ANNO-DIMS", G._seg(cx - 60, cy + 8.0, cx + 40, cy + 8.0))]
        self.assertEqual(feet(self.plan(None, {"P4": 8.0}, more=dim, lines=line)), {"P4": 33.3})
        self.assertEqual(feet(self.plan(None, {"P4": 8.0}, more=dim)).get("P4"), None)

    def fraction(self, leg, low, tag="1", under=None, x=0.0):
        """5'-6 1/2" printed over the foot of the tag: 5'-61, the small 2 whose middle is `low` of the letters' height lower, the inch
        mark. `under`: the tag's own second word."""
        cx, cy = self.AT
        b = lambda t, mx, my, w, h: (t, mx - w / 2, my - h / 2, mx + w / 2, my + h / 2)                                 # noqa: E731
        more = [b("5'-61", cx + x - 9.5, cy + 4, 22, 10), b("2", cx + x, cy + 4 + low * 10, 3, 6), b('"', cx + x + 4, cy + 4, 2, 10)]
        own = [b(tag, cx, cy - (3 if under else 0), 5, 6)] + ([b(under, cx, cy + 5, 3, 5)] if under else [])
        dr, words = tagged((tag, 600, 502))
        line = G._draw("A-ANNO-DIMS", G._seg(cx - 60, cy + 12, cx + 40, cy + 12))
        with mock.patch.object(G.Page, "directed_word_boxes", [(*q, "ltr") for q in own + more], create=True):
            return read(dr + [E.box(300, 500, 900, 512), line], [(q[0], (q[1] + q[3]) / 2, (q[2] + q[4]) / 2) for q in own + more], leg)

    def test_the_lower_digit_of_a_dimensions_fraction_is_never_a_type(self):
        self.assertEqual(feet(self.fraction({"1": 8.0, "12": 8.0}, 0.1, x=3.0)), {"1": 33.3})
        for low in (0.4, 0.5, 0.7):
            for x in (-1.0, 0.0, 1.0):
                got = feet(self.fraction({"1": 8.0, "12": 8.0}, low, x=x))
                self.assertFalse({"1", "2", "12"} & set(got), (low, x, got))                 # (quoted whole, with a question mark)
                self.assertTrue(all(t.endswith("?") for t in got), (low, x, got))

    def test_a_tags_own_second_word_near_a_dimension_is_never_dropped_in_silence(self):
        for low in (0.1, 0.4):
            for x in (-8.0, -4.0, 0.0, 4.0, 8.0):
                got = feet(self.fraction({"P4": 8.0, "P4-2": 8.0}, low, tag="P4", under="2", x=x))
                self.assertNotIn("P4", got, (low, x))

    def test_a_symbol_with_a_line_across_it_is_one_tag(self):
        cx, cy = self.AT
        hexagon = [(cx - 12, cy), (cx - 7, cy - 11), (cx + 7, cy - 11), (cx + 12, cy), (cx + 7, cy + 11), (cx - 7, cy + 11)]
        d = G._draw("A-WALL-IDEN", *[G._seg(*a, *b) for a, b in zip(hexagon, hexagon[1:] + hexagon[:1])], G._seg(cx - 12, cy, cx + 12, cy),
                    G._seg(cx + 12, cy, cx + 60, 502))
        for low in ((("1HR", 0.0, 8.0),), (("1", -4.0, 2.0), ("HR", 1.5, 6.0))):
            at = [("P4", cx, cy - 5, 8.0)] + [(t, cx + x, cy + 4, w) for t, x, w in low]
            boxes = [(t, x - w / 2, y - 2.5, x + w / 2, y + 2.5, "ltr") for t, x, y, w in at]
            for leg, want in (({"P4": 8.0, "P4-1HR": 8.0}, "P4-1HR"), ({"P4": 8.0, "P3": 6.0}, "P4")):
                with mock.patch.object(G.Page, "directed_word_boxes", boxes, create=True):
                    res = read([d, E.box(300, 500, 900, 512)], [(t, x, y) for t, x, y, _w in at], leg)
                self.assertEqual((feet(res), res["unattached"]), ({want: 33.3}, []), (low, want))

    def test_a_tag_of_a_symbol_layer_with_a_word_too_many_stays_in_a_list(self):
        cx, cy = self.AT
        dr, words = [], []
        for x in (400.0, 600.0):
            d, w = G.tag("P4", x, cy, leader_to=(x, 502))
            dr.append(dict(d, layer="SYMBOL"))
            words.append(w)
        words = [words[0], ("P4", cx, cy - 3), ("STC", cx, cy + 3.5)]
        boxes = [("P4", 395, cy - 3, 405, cy + 3, "ltr"), ("P4", cx - 5, cy - 6, cx + 5, cy, "ltr"), ("STC", cx - 4, cy + 1.5, cx + 4, cy + 5.5, "ltr")]
        with mock.patch.object(G.Page, "directed_word_boxes", boxes, create=True):
            res = read(dr + [E.box(300, 500, 500, 512), E.box(540, 500, 900, 512)], words, {"P4": 8.0})
        self.assertEqual(feet(res), {"P4": 11.1, "None": 20.0})
        self.assertIn("P4STC", repr([w.get("why") for w in res["walls"]] + res["unattached"]))


class TwoSideBySide(unittest.TestCase):

    def pair(self, legend_thick, t=(3.625, 8.0), at=1, x=(300, 900), turn=0.0):
        """Two walls 1" apart, the one `at` tagged 2 whose type is `legend_thick` inches in the legend."""
        ys, y = [], 500.0
        for th in t:
            ys.append((y, y + th * Q))
            y += (th + 1.0) * Q
        dr = [E.box(x[0], a, x[1], b) for a, b in ys]
        if turn:
            c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
            f = lambda p: (600 + (p[0] - 600) * c - (p[1] - 500) * s, 500 + (p[0] - 600) * s + (p[1] - 500) * c)          # noqa: E731
            dr = [G._draw(L, *[G._seg(*f(i[1]), *f(i[2])) for i in d["items"]]) for d in dr]
            return read(dr, [], {"5": 12.625, "1": 3.625, "2": 8.0})
        d, w = tagged(("2", 600, ys[at][0] + 1.0)) if at == 0 else (lambda z: ([z[0]], [z[1]]))(E.tag("2", 600, ys[1][1] + 60, 600, ys[1][1] - 2))
        return read(dr + d, w, {"5": 12.625, "1": 3.625, "2": legend_thick})

    def test_the_tagged_types_own_thickness_says_whether_they_are_one(self):
        both = lambda r: sorted((round(w["thick_in"], 1), round(w["lf"], 1)) for w in r["walls"])                      # noqa: E731
        self.assertEqual(both(self.pair(8.0)), [(3.6, 33.3), (8.0, 33.3)])
        self.assertEqual(both(self.pair(7.25)), [(3.6, 33.3), (8.0, 33.3)])              # (a type 3/4" thinner is not the two together)
        self.assertEqual(both(self.pair(12.625)), [(12.6, 33.3)])

    def test_with_no_thickness_both_are_held_with_the_feet_of_both(self):
        res = self.pair(None)
        self.assertEqual((res["walls"], held(res, "one wall or two")), ([], [33.3]))
        why = next(m["why"] for m in res["not_measured"])
        self.assertIn("Tagged 2", why)
        self.assertRegex(why, r"33\.3\d* ft as one wall, 66\.\d+ ft as two")

    def test_a_type_as_thick_as_one_of_them_is_said_to_be(self):
        # its leader runs through both and ends in neither
        dr = [E.box(300, 500, 900, 512), E.box(300, 513.5, 900, 513.5 + 3.625 * Q)]
        for thick, words_ in ((8.0, "as thick as one of them by itself"), (7.25, "not as thick as both together")):
            d, w = tagged(("2", 600, 530))
            res = read(dr + d, w, {"5": 12.625, "1": 3.625, "2": thick})
            whys = [m["why"] for m in res["not_measured"] if m["what"] == "one wall or two"]
            self.assertEqual((len(whys), feet(res)), (1, {}), res["walls"])
            self.assertIn(words_, whys[0])
            self.assertNotIn("neither", whys[0])

    def test_a_layered_wall_drawn_off_its_legend_is_asked_about(self):
        for thick in (14.0, 13.5, 12.0):
            res = self.pair(thick)
            self.assertEqual((feet(res), held(res, "one wall or two")), ({"2": 33.3}, []), thick)
            rows = G._rows(res)
            for r in rows:                                          # (what the set's legend step says of it: lib.plan_wall_legend)
                self.assertEqual(round(r["payload"]["thick_in"], 1), 12.6)

    def test_a_tagged_wall_with_a_doorway_beside_a_shorter_wall_keeps_its_feet(self):
        # a 3 1/2" wall tagged 9 with a 3 ft door in it, and an 8" one of 6.7 ft beside its end: past the door it runs on alone
        t = 3.5 * Q
        dr, words = tagged(("9", 900, 501))
        dr += [E.box(580, 500, 700, 500 + t), E.box(754, 500, 1100, 500 + t), W.door(700, 754, y=500.0), E.box(580, 500 + t + 1.5, 700, 500 + t + 1.5 + 12)]
        res = read(dr, words, {"9": 3.5, "2": 8.0, "5": 12.5, "7": 11.5})
        self.assertAlmostEqual(feet(res).get("9", 0), (120 + 346) / 18, delta=0.15, msg=(feet(res), res["not_measured"]))


class APlaceIsWhereTheInkIs(unittest.TestCase):

    def test_two_walls_held_at_an_angle_are_shown_on_their_own_ink(self):
        for turn in (30.0, 45.0, 60.0, -20.0, -45.0):
            res = TwoSideBySide.pair(self, None, turn=turn)
            rows = [m for m in res["not_measured"] if m["what"] == "one wall or two"]
            self.assertTrue(rows, (turn, res["not_measured"], feet(res)))
            c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
            for m in rows:
                for q in m["places"]:
                    x, y = (q[0] + q[2]) / 2 - 600, (q[1] + q[3]) / 2 - 500
                    self.assertLessEqual(abs(x * c + y * s), 300 + 10, (turn, q))
                    self.assertLessEqual(abs(-x * s + y * c - 9.5), 12, (turn, q))
            self.assertEqual(pw.off_the_plan(res), [], turn)

    def test_a_place_off_the_plan_is_found_and_nobody_is_sent_there(self):
        out = {"viewports": [{"title": "PLAN", "bbox": [100, 100, 500, 500]}], "walls": [{"viewport": "PLAN", "pieces": [[120, 120, 300, 130]]}],
               "not_measured": [{"what": "one wall or two", "viewport": "PLAN", "lf": 9.0, "why": "two", "places": [[90, 200, 110, 300], [600, 40, 700, 60]]}]}
        self.assertEqual(pw.off_the_plan(out), [("one wall or two", "PLAN", [600, 40, 700, 60])])
        pw.only_on_the_plan(out)
        m = out["not_measured"][0]
        self.assertEqual((m["places"], m["lf"], pw.off_the_plan(out)), ([[90, 200, 110, 300]], 9.0, []))
        self.assertIn("1 of its places could not be shown", m["why"])


class AWindowSymbolIsTakenOffOnce(unittest.TestCase):

    def test_only_what_it_covers_of_the_gap_is_taken_off(self):
        # a 6 ft window gap in a wall of 20 ft each side; its symbol drawn from 5 to 8 ft wide
        f = 18.0
        row = lambda: S.wall(100, "typed", "2", 6.0, 40.0, rect=[100.0, 100.0, 928.0, 109.0], pieces=[[100.0, 100.0, 460.0, 109.0], [568.0, 100.0, 928.0, 109.0]],  # noqa: E731
                             opening_lf=6.0, window_lf=6.0, windows=[{"lf": 6.0}])
        for wide in (5.0, 6.0, 6.5, 7.0, 8.0):
            box = [514 - wide / 2 * f, 101.0, 514 + wide / 2 * f, 108.0]
            op = {"_id": "o1", "page_id": "p", "file_id": "f", "file_hash": "h", "page_number": 1, "sheet_number": "A-1", "sheet_title": "PLAN", "label": "W1",
                  "glyph_status": "resolved", "record_type": "opening", "bbox": box,
                  "payload": {"kind": "opening", "track": "filed", "family": "WINDOW", "symbol_bbox": box, "symbol_at": [514.0, 104.5]}}
            t = TT.build(wall_rows=[row()], opening_rows=[op], sources={}, layer_answers={})
            ln = next(x for x in t.lines if x.unit == "LF" and "Gross" in x.basis)
            self.assertEqual(round(ln.qty - (ln.openings_lf or 0), 2), 40.0, wide)


if __name__ == "__main__":
    unittest.main()
