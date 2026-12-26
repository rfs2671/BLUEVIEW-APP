"""ONE WALL BROKEN BY ITS OWN OPENINGS IS ONE WALL (ruled 2026-12-23, walls on any set; lib.plan_walls.join_runs).

Pieces on one line, of one thickness and one construction, separated only by a drawn door, an elevator door or a window,
are one wall: the tag on any one of them is the wall's tag. Layered set A drew a hatched corridor wall in three pieces
between two elevator doors with an "8" diamond on the middle one, and the other two stayed untyped; a 2 ft piece beside a
window stayed untyped though the wall it continues is tagged.

  * A drawn opening explains a gap when it spans the gap along the wall and crosses its line: then it joins the pieces
    however wide it is (an elevator door, a window is not on the door schedule). The opening is never wall length.
  * Doors and windows are read from a layer named for them: NCS (A-DOOR, A-GLAZ) or a plain DOOR / DOORS / WINDOW /
    WINDOWS / GLAZING - a closed vocabulary.
  * THE THREE STOPS: at a crossing wall where the thickness or the hatch changes; at a gap with no opening drawn; and
    where the pieces carry different tags - then the piece between them is asked, never chosen.

INVARIANT: joining across openings never changes a wall's length.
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
Y = 300.0


def piece(x0, x1, t=6.0, y=Y, layer="A-WALL"):
    return G._draw(layer, G._seg(x0, y, x1, y), G._seg(x0, y + t * Q, x1, y + t * Q))


def door(x0, x1, t=6.0, layer="DOORS"):
    """An elevator door: its panel drawn across the opening, a box spanning it on the wall's line."""
    return G._draw(layer, G._seg(x0, Y + 2, x1, Y + 2), G._seg(x1, Y + 2, x1, Y + t * Q - 2),
                   G._seg(x1, Y + t * Q - 2, x0, Y + t * Q - 2), G._seg(x0, Y + t * Q - 2, x0, Y + 2))


def window(x0, x1, t=6.0, layer="WINDOW"):
    """A window: its glass lines along the opening, inside the wall's thickness."""
    return G._draw(layer, G._seg(x0, Y + t * Q / 2 - 1, x1, Y + t * Q / 2 - 1), G._seg(x1, Y + t * Q / 2 - 1, x1, Y + t * Q / 2 + 1),
                   G._seg(x1, Y + t * Q / 2 + 1, x0, Y + t * Q / 2 + 1))


def tag_on(text, x, t=6.0):
    d, w = G.tag(text, x, Y - 50, leader_to=(x, Y + t * Q / 2))
    return d, w


def read(drawings, words, **kw):
    return G.read(drawings, words, widest_door_in=36.0, **kw)


def walls(res):
    return sorted(res["walls"], key=lambda w: min(r[0] for r in w["pieces"]))


# three pieces of a 6" wall, 100 pt each, two elevator doors 42" and 44" wide between them; "8" on the middle one
P = [(100, 200), (263, 363), (429, 529)]
LF_EACH = 100 / Q / 12


def elevator_wall(doors=True, tags=(("8", 313),)):
    dr = [piece(a, b) for a, b in P]
    if doors:
        dr += [door(200, 263), door(363, 429)]
    ws = []
    for text, x in tags:
        d, w = tag_on(text, x)
        dr.append(d)
        ws.append(w)
    return read(dr, ws)


class OneWallBrokenByItsOpenings(unittest.TestCase):

    def test_pieces_between_elevator_doors_share_the_tag_of_any_one(self):
        res = elevator_wall()
        got = [(w["status"], w.get("type")) for w in walls(res)]
        self.assertEqual(got, [("typed", "8")] * 3, [(w["status"], w.get("type"), w["lf"]) for w in walls(res)])
        self.assertAlmostEqual(sum(w["lf"] for w in walls(res)), 3 * LF_EACH, places=1)  # the doors are never length
        self.assertEqual([w.get("type_from") for w in walls(res)], ["opening", None, "opening"])

    def test_a_piece_beside_a_window_shares_the_wall_tag(self):
        dr = [piece(100, 400), piece(508, 538), window(400, 508)]           # a 72" window, then a 20" piece
        d, w = tag_on("2", 250)
        res = read(dr + [d], [w])
        self.assertEqual([(x["status"], x.get("type")) for x in walls(res)], [("typed", "2")] * 2)

    def test_a_door_drawn_as_two_leaves_just_outside_the_band_explains_the_gap(self):
        # layered set A's elevator door: two leaves, each half the opening, drawn 1-2 pt off the shaft wall's face
        y0, y1 = Y + 6.0 * Q + 1.5, Y + 6.0 * Q + 3.0
        leaf = lambda x0, x1: G._draw("DOORS", G._seg(x0, y0, x1, y0), G._seg(x1, y0, x1, y1), G._seg(x1, y1, x0, y1))
        dr = [piece(a, b) for a, b in P] + [door(200, 263), leaf(363, 396), leaf(396, 429)]
        dd, w = tag_on("8", 313)
        got = [(x["status"], x.get("type")) for x in walls(read(dr + [dd], [w]))]
        self.assertEqual(got, [("typed", "8")] * 3)

    def test_a_door_across_half_the_gap_does_not_explain_it(self):
        dr = [piece(a, b) for a, b in P] + [door(200, 263), door(363, 396)]          # the second gap half open
        dd, w = tag_on("8", 313)
        got = [(x["status"], x.get("type")) for x in walls(read(dr + [dd], [w]))]
        self.assertEqual(got, [("typed", "8"), ("typed", "8"), ("untyped", None)])

    def test_a_door_layer_named_plainly_is_a_door(self):
        from lib.plan_walls import opening_role
        self.assertEqual([opening_role(n, plain=True) for n in ("DOORS", "DOOR", "WINDOW", "WINDOWS", "GLAZING",
                                                                 "A-DOOR", "A-GLAZ", "X|DOORS")],
                         ["door", "door", "glaz", "glaz", "glaz", "door", "glaz", "door"])
        self.assertEqual([opening_role(n, plain=True) for n in ("DOOR TAGS", "WINDOW-IDEN", "DOORS2", "A-WALL")],
                         [None, None, None, "wall"])
        # A LAYER'S ROLE IS DECIDED ONCE (ruled 2026-12-23): DOORS is a door for every rule, not only where asked for -
        # the old "plain names only where asked for" left set A's doorway headers out of the framing gross
        self.assertEqual(opening_role("DOORS"), "door")


def pier(x0, x1, t=10.0):
    """A column wrap in the wall: thicker, one face on the wall's outer face, the rest standing proud inside."""
    return G._draw("A-WALL", G._seg(x0, Y, x1, Y), G._seg(x0, Y + t * Q, x1, Y + t * Q),
                   G._seg(x0, Y, x0, Y + t * Q), G._seg(x1, Y, x1, Y + t * Q))


class APierInLineIsPassedThrough(unittest.TestCase):
    """Layered set A's facade: tagged 2 at the ends, then window, column wrap (its own type 5), wall, window, wall,
    column wrap... the walls between windows and piers are drawn exactly as the tagged 2 and were all left untyped."""

    def facade(self, right_tag="2", cross=False):
        dr = [piece(100, 200), window(200, 280), pier(280, 320), piece(320, 360), window(360, 440), piece(440, 480),
              pier(480, 520), window(520, 600), piece(600, 700)]
        ws = []
        for text, x, t in (("2", 150, 6.0), ("5", 300, 10.0), ("5", 500, 10.0), (right_tag, 650, 6.0)):
            d, w = tag_on(text, x, t=t)
            dr.append(d)
            ws.append(w)
        if cross:          # a wall crossing the line in the gap: another wall past it
            dr.append(G._draw("A-WALL", G._seg(400, Y - 200, 400, Y + 200), G._seg(406, Y - 200, 406, Y + 200)))
        res = read(dr, ws, legend_tags={"2": 6.0, "5": 10.0})
        return [(round(min(r[0] for r in w["pieces"])), w["status"], w.get("type")) for w in walls(res)
                if w["axis"] == "h" and abs(w["thick_in"] - 6.0) < 0.6]

    def test_the_walls_between_windows_and_piers_take_the_facade_type(self):
        got = self.facade()
        self.assertEqual([(s, t) for _x, s, t in got], [("typed", "2")] * 4, got)

    def test_the_pier_keeps_its_own_type_and_length(self):
        dr = [piece(100, 200), window(200, 280), pier(280, 320), piece(320, 360)]
        d, w = tag_on("2", 150)
        d5, w5 = tag_on("5", 300, t=10.0)
        res = read(dr + [d, d5], [w, w5], legend_tags={"2": 6.0, "5": 10.0})
        p5 = [x for x in res["walls"] if x["axis"] == "h" and x["thick_in"] > 8]
        self.assertEqual([(x["type"], x["lf"]) for x in p5], [("5", round(40 / Q / 12, 2))], p5)

    def test_different_tags_beyond_the_pier_are_asked(self):
        got = self.facade(right_tag="9")
        self.assertEqual([s for _x, s, _t in got][1:3], ["ambiguous", "ambiguous"], got)

    def test_a_partition_standing_in_the_gap_still_stops_it(self):
        # past the partition the line is another wall. Each middle wall reaches a tag on ONE side only, past a pier:
        # asked, that side's type suggested, never typed (ruled 2026-12-23: past a pier the type is taken only from tags
        # on both sides; before, each took its one neighbour's tag)
        got = self.facade(right_tag="9", cross=True)
        self.assertEqual([t for _x, _s, t in got], ["2", None, None, "9"], got)
        self.assertEqual([s for _x, s, _t in got], ["typed", "untyped", "untyped", "typed"], got)

    def test_one_side_past_a_pier_is_asked_with_its_type_suggested(self):
        dr = [piece(100, 200), window(200, 280), pier(280, 320), piece(320, 360)]
        d, w = tag_on("2", 150)
        d5, w5 = tag_on("5", 300, t=10.0)
        res = read(dr + [d, d5], [w, w5], legend_tags={"2": 6.0, "5": 10.0})
        last = [x for x in res["walls"] if x["axis"] == "h" and x["thick_in"] < 8 and min(r[0] for r in x["pieces"]) > 300]
        self.assertEqual([(x["status"], x.get("type"), x.get("suggested_type")) for x in last], [("untyped", None, "2")])

    def test_both_sides_past_a_pier_with_a_same_thickness_type_on_the_line_is_asked(self):
        # the facade tagged 2 at both ends; further along the same line, past a plain gap, a wall tagged 3 - which the
        # legend draws as thick as 2: the walls between the piers are asked, never typed 2
        dr = [piece(100, 200), window(200, 280), pier(280, 320), piece(320, 360), window(360, 440), piece(440, 480),
              pier(480, 520), window(520, 600), piece(600, 700), piece(800, 900)]
        ws = []
        for text, x, t in (("2", 150, 6.0), ("5", 300, 10.0), ("5", 500, 10.0), ("2", 650, 6.0), ("3", 850, 6.0)):
            d, w = tag_on(text, x, t=t)
            dr.append(d)
            ws.append(w)
        res = read(dr, ws, legend_tags={"2": 6.0, "3": 6.0, "5": 10.0})
        got = [(round(min(r[0] for r in w["pieces"])), w["status"]) for w in walls(res)
               if w["axis"] == "h" and abs(w["thick_in"] - 6.0) < 0.6]
        self.assertEqual([s_ for x_, s_ in got if 300 < x_ < 500], ["ambiguous", "ambiguous"], got)


class TheThreeStops(unittest.TestCase):

    def test_a_gap_with_no_opening_drawn_stops_it(self):
        got = [(w["status"], w.get("type")) for w in walls(elevator_wall(doors=False))]
        self.assertEqual(got, [("untyped", None), ("typed", "8"), ("untyped", None)])

    def test_a_crossing_wall_where_the_thickness_changes_stops_it(self):
        cross = G._draw("A-WALL", G._seg(200, 200, 200, 500), G._seg(209, 200, 209, 500))
        dr = [piece(100, 200, t=6.0), piece(209, 309, t=8.0), cross]
        d, w = tag_on("8", 260, t=8.0)
        res = read(dr + [d], [w])
        got = sorted((w_["thick_in"], w_["status"]) for w_ in res["walls"] if w_["axis"] == "h")
        self.assertEqual(got, [(6.0, "untyped"), (8.0, "typed")])

    def test_a_crossing_wall_where_the_hatch_changes_stops_it(self):
        cross = G._draw("A-WALL", G._seg(200, 200, 200, 500), G._seg(209, 200, 209, 500))
        hatch = G._draw("FIRE RATING HATCH", *[G._seg(x, Y + 1, x + 6, Y + 6 * Q - 1) for x in range(212, 306, 6)])
        dr = [piece(100, 200), piece(209, 309), cross, hatch]               # the east piece hatched, the west not
        d, w = tag_on("8", 260)
        res = read(dr + [d], [w])
        got = sorted((min(r[0] for r in w_["pieces"]), w_["status"]) for w_ in res["walls"] if w_["axis"] == "h")
        self.assertEqual([s for _x, s in got], ["untyped", "typed"], got)

    def test_different_tags_are_never_chosen_between(self):
        res = elevator_wall(tags=(("8", 150), ("9", 479)))
        got = [(w["status"], w.get("type")) for w in walls(res)]
        self.assertEqual(got, [("typed", "8"), ("ambiguous", None), ("typed", "9")])

    def test_the_piece_between_two_tags_is_asked(self):
        from lib import plan_layer_questions as lq
        rows = G._rows(elevator_wall(tags=(("8", 150), ("9", 479))))
        us = [u for u in lq.units(rows) if u["kind"] == lq.BETWEEN_Q]
        self.assertEqual(len(us), 1)
        q = lq.person_question(us[0], {}, 1, 1)
        self.assertEqual(sorted(c["value"] for c in q["choices"]), ["8", "9"])
        self.assertIsNone(q["prefill"])
        a = lq.make_answer("p", "c", us[0], "yes", user_id="u", name="Ann", role="pm", now="2026-12-23", choice="9")
        from lib import plan_takeoff_trades as tt
        res = tt.wall_lines(rows, [], {}, layer_answers={us[0]["id"]: a})
        nine = sum(l.qty for l in res.lines if l.item == "Wall type 9" and l.qty and l.basis.startswith("Gross LF ("))
        self.assertAlmostEqual(nine, 2 * LF_EACH, places=1)
        self.assertIn("Ann", " ".join(l.note for l in res.lines if l.item == "Wall type 9"))


class TheRuleOverRandomWalls(unittest.TestCase):

    def test_joining_across_openings_never_changes_a_length(self):
        rnd = random.Random(1223)
        for _ in range(25):
            xs, x, dr_open = [], 100.0, []
            for _k in range(rnd.randint(2, 5)):
                n = rnd.uniform(40, 160)
                xs.append((x, x + n))
                x += n
                g = rnd.uniform(30, 140)
                if rnd.random() < 0.7:
                    dr_open.append((door if rnd.random() < 0.5 else window)(x, x + g))
                x += g
            base = [piece(a, b) for a, b in xs]
            tg, w = tag_on("8", (xs[0][0] + xs[0][1]) / 2)
            plain = read(base + [tg], [w])
            joined = read(base + dr_open + [tg], [w])
            self.assertAlmostEqual(sum(w_["lf"] for w_ in plain["walls"]), sum(w_["lf"] for w_ in joined["walls"]),
                                   delta=0.05, msg=xs)           # (each wall's length is rounded to 0.01 ft)


if __name__ == "__main__":
    unittest.main()
