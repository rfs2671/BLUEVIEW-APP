"""A GUESS NEVER BEATS A TAG (ruled 2026-12-23, walls on any set; lib.plan_walls.guess_never_beats_a_tag and attach,
lib.plan_walls_ink.enforce_inference_rules, lib.plan_layer_questions TAG_Q, lib.plan_takeoff_trades.wall_lines).

Layered set B: tag 2A's only leader crosses a 6" wall and ends 5 pt inside the END of the 6" wall below it (a T). The
tag names no wall and its question asked only about the wall below; the crossed wall, with no tag of its own, was typed
2 because a wall tagged 2 continues its line past a door. A wall a 2A leader crosses was silently counted as type 2.

  1. NO INFERENCE (through a door, a run, a corner, paint, any other) TYPES A WALL that any tag's leader ends in,
     crosses or touches end-on when that tag is of another type, names no wall, or is not in the legend. The wall stays
     untyped with the true reason.
  2. A LEADER THAT CROSSES ONE WALL AND ENDS IN THE END OF ANOTHER names neither: ONE question for the tag, picturing
     both walls, answered this wall / that wall / both. Until it is answered neither is any type (no thickness question
     either). The same tag reaching the same walls on another floor at the same place is the same question.
  3. A HATCH FAMILY CUT SHORT IN THE MIDDLE (where the leader runs through it) is fill: its two short strokes were a
     2" phantom wall inside the 6" one.

PROPERTY, over invented T's, crosses and door-separated runs, in all eight mirrors and turns and with the drawing order
shuffled: no typed wall without its own tag has a leader on it of another type or of a tag that names no wall.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_tag_names_every_wall_its_leaders_reach as M  # noqa: E402
import test_a_wall_layer_is_named_or_asked as G  # noqa: E402
import test_a_wall_legend_is_read_across_the_set as LG  # noqa: E402

Q = G.Q
T6 = 6.0 * Q
Y0 = 750.0                                   # the upper wall's north face
XA, XB = 1000.0 - T6 / 2, 1000.0 + T6 / 2    # the stem's faces
LEGEND = {"2": 6.0, "2A": 6.0}
T0 = datetime(2026, 12, 23, 9, 0, tzinfo=timezone.utc)


def lq():
    from lib import plan_layer_questions as m
    return m


def band(x0, x1, y, layer="A-WALL"):
    return G._draw(layer, G._seg(x0, y, x1, y), G._seg(x0, y + T6, x1, y + T6))


def door(x0, x1, y):
    return G._draw("DOORS", G._seg(x0, y + 2, x1, y + 2), G._seg(x1, y + 2, x1, y + T6 - 2),
                   G._seg(x1, y + T6 - 2, x0, y + T6 - 2), G._seg(x0, y + T6 - 2, x0, y + 2))


def scene(kind, rng, widths=(42.0, 48.0)):
    """(drawings, words, leaders [(text, (x0, y0, x1, y1), (tag x, tag y))]) in the base frame.

    The upper wall runs west from a door; past the door its line goes on as a wall with its own tag 2 (so the upper
    wall is typed 2 through the door). The foreign tag reaches the upper wall:
      T          - it runs down through the junction and ends inside the end of the stem below (names neither)
      cross_end  - it crosses the upper wall and ends in a wall below (names the wall below)
      cross_two  - it crosses the upper wall and the wall below and ends past both (names neither)
      same       - as cross_end, but tagged 2: the tag the line already gives (no conflict)."""
    east = rng.choice([1150.0, 1180.0])
    dw = rng.choice(widths) * Q
    dr, words, leaders = [], [], []
    if kind == "T":
        dr.append(G._draw("A-WALL", G._seg(700, Y0, XA, Y0), G._seg(XB, Y0, east, Y0),
                          G._seg(700, Y0 + T6, XA, Y0 + T6), G._seg(XB, Y0 + T6, east, Y0 + T6)))
        dr.append(G._draw("A-WALL", G._seg(XA, Y0 + T6, XA, 1000), G._seg(XB, Y0 + T6, XB, 1000)))
        lx, end_y = 1000.0, Y0 + T6 + rng.choice([4.0, 6.0, 10.0])
    else:
        dr.append(band(700, east, Y0))
        dr.append(band(700, east, 820))
        lx = rng.choice([800.0, 900.0, 1050.0])
        end_y = 820 + T6 / 2 if kind in ("cross_end", "same") else 820 + T6 + rng.choice([12.0, 30.0])
    dr += [door(east, east + dw, Y0), band(east + dw, east + dw + 200, Y0)]
    d2, w2 = G.tag("2", east + dw + 100, Y0 - 50, leader_to=(east + dw + 100, Y0 + T6 / 2))
    dr.append(d2)
    words.append(w2)
    text = "2" if kind == "same" else "2A"
    d, w = G.tag(text, lx, Y0 - 60, leader_to=(lx, end_y))
    dr.append(d)
    words.append(w)
    leaders.append((text, (lx, Y0 - 50, lx, end_y), (lx, Y0 - 60)))
    leaders.append(("2", (east + dw + 100, Y0 - 40, east + dw + 100, Y0 + T6 / 2), (east + dw + 100, Y0 - 50)))
    return dr, words, leaders


def _meets(seg, box, tol=1.0):
    """The segment meets the box grown by tol (ends in it, crosses it, or touches it)."""
    (x0, y0, x1, y1), (bx0, by0, bx1, by1) = seg, (box[0] - tol, box[1] - tol, box[2] + tol, box[3] + tol)
    n = 200
    return any(bx0 <= x0 + (x1 - x0) * k / n <= bx1 and by0 <= y0 + (y1 - y0) * k / n <= by1 for k in range(n + 1))


def offenders(res, leaders):
    """[(the wall's type, its feet, the tag, why)] for every wall typed without a tag of its own that a leader reaches of
    another type, of a tag that names no wall, or of a tag the legend does not define."""
    un = [(u["text"], u["x"], u["y"]) for u in res["unattached"]]
    out = []
    for w in res["walls"]:
        if w["status"] != "typed" or (w.get("tags") and w.get("type_from") != "opening"):
            continue
        box = (min(r[0] for r in w["pieces"]), min(r[1] for r in w["pieces"]),
               max(r[2] for r in w["pieces"]), max(r[3] for r in w["pieces"]))
        for text, seg, at in leaders:
            if not _meets(seg, box):
                continue
            loose = any(t == text and abs(x - at[0]) <= 1.5 and abs(y - at[1]) <= 1.5 for t, x, y in un)
            if text != w["type"] or loose or text not in LEGEND:
                out.append((w["type"], w["lf"], text, "names no wall" if loose else "another type"))
    return out


def moved(dr, words, leaders, f, rng):
    d2, w2, _ = M.moved(dr, words, [], f, rng)
    ls = [(t, (*f(s[0], s[1]), *f(s[2], s[3])), f(*at)) for t, s, at in leaders]
    return d2, w2, ls


class NoGuessTypesAWallAForeignLeaderReaches(unittest.TestCase):

    def test_over_invented_ts_crosses_and_door_runs_in_every_mirror_turn_and_order(self):
        rng = random.Random(202612231)
        seen = {"T": 0, "cross_end": 0, "cross_two": 0, "same": 0}
        for _case in range(6):
            for kind in seen:
                dr, words, leaders = scene(kind, rng)
                for f in M.turns():
                    d2, w2, l2 = moved(dr, words, leaders, f, rng)
                    res = G.read(d2, w2, widest_door_in=36.0, legend_tags=LEGEND)
                    self.assertEqual(offenders(res, l2), [], (kind, [(w["axis"], w["status"], w.get("type"),
                                                                     w.get("type_from"), w["lf"]) for w in res["walls"]]))
                    seen[kind] += 1
        self.assertEqual(set(seen.values()), {48})

    def test_the_tag_the_line_already_gives_does_not_take_its_type_back(self):
        # a leader of the SAME type naming the wall below does not undo the upper wall's type through the door
        res = G.read(*scene("same", random.Random(3))[:2], widest_door_in=36.0, legend_tags=LEGEND)
        up = [w for w in res["walls"] if w["axis"] == "h" and min(r[1] for r in w["pieces"]) < Y0 + 1
              and min(r[0] for r in w["pieces"]) < 800]
        self.assertEqual([(w["status"], w.get("type")) for w in up], [("typed", "2")])

    def test_the_crossed_wall_says_the_true_reason(self):
        res = G.read(*scene("cross_two", random.Random(5))[:2], widest_door_in=36.0, legend_tags=LEGEND)
        up = [w for w in res["walls"] if w["axis"] == "h" and abs(min(r[1] for r in w["pieces"]) - Y0) < 1
              and min(r[0] for r in w["pieces"]) < 800]
        self.assertEqual([w["status"] for w in up], ["untyped"])
        self.assertIn("tag 2A's leader reaches this wall, and it is not settled which wall it names", up[0]["why"])


class ADoorNoWiderThanTheSchedulesIsStillAGuess(unittest.TestCase):
    """2026-12-26, layered set B: once the widest scheduled door was known (40 in), a doorway joined the crossed wall to
    the walls tagged 2 beyond its doors, so it stood as tagged itself: 10 ft a floor of type 2 across which tag 2A's
    leader runs, and the tag's question no longer offered that wall."""
    WIDTHS = (30.0, 36.0, 40.0)

    def test_the_same_over_invented_ts_crosses_and_door_runs(self):
        rng = random.Random(202612261)
        held = {"T": 0, "cross_end": 0, "cross_two": 0, "same": 0}
        for _case in range(6):
            for kind in held:
                dr, words, leaders = scene(kind, rng, self.WIDTHS)
                for f in M.turns():
                    d2, w2, l2 = moved(dr, words, leaders, f, rng)
                    res = G.read(d2, w2, widest_door_in=40.0, legend_tags=LEGEND)
                    x, y = f(720.0, Y0 + T6 / 2)                       # in the crossed wall, far from the tag past the door
                    w = next(w for w in res["walls"] if any(r[0] - 1 <= x <= r[2] + 1 and r[1] - 1 <= y <= r[3] + 1 for r in w["pieces"]))
                    self.assertEqual((w["status"], w.get("type")), ("typed", "2") if kind == "same" else ("untyped", None), (kind, w))
                    held[kind] += 1
        self.assertEqual(set(held.values()), {48})

    def test_between_two_doors_only_the_crossed_stretch_is_asked_with_the_wall_below(self):
        dr = [door(560, 560 + 40 * Q, Y0), band(300, 560, Y0)]
        x0 = 560 + 40 * Q
        dr += [G._draw("A-WALL", G._seg(x0, Y0, 1150, Y0), G._seg(x0, Y0 + T6, XA, Y0 + T6), G._seg(XB, Y0 + T6, 1150, Y0 + T6)),
               G._draw("A-WALL", G._seg(XA, Y0 + T6, XA, 1000), G._seg(XB, Y0 + T6, XB, 1000)),
               door(1150, 1150 + 40 * Q, Y0), band(1150 + 40 * Q, 1500, Y0)]
        words = []
        for text, x, end in (("2", 400.0, Y0 + T6 / 2), ("2", 1400.0, Y0 + T6 / 2), ("2A", 1000.0, Y0 + T6 + 5)):
            d, w = G.tag(text, x, Y0 - 60, leader_to=(x, end))
            dr.append(d)
            words.append(w)
        res = G.read(dr, words, widest_door_in=40.0, legend_tags=LEGEND)
        flat = sorted((min(r[0] for r in w["pieces"]), max(r[2] for r in w["pieces"]), w["status"], w.get("type"), w["lf"])
                      for w in res["walls"] if w["axis"] == "h")
        self.assertEqual([(round(a), round(b), s_, t) for a, b, s_, t, _lf in flat],
                         [(300, 560, "typed", "2"), (round(x0), 1150, "untyped", None), (round(1150 + 40 * Q), 1500, "typed", "2")])
        for a, b, _s, _t, lf in flat:
            self.assertAlmostEqual(lf, (b - a) / Q / 12, delta=0.05)         # its own feet, no more and no less
        u = [u for u in res["unattached"] if u["text"] == "2A"]
        self.assertEqual(sorted(c["axis"] for c in u[0]["candidates"]), ["h", "v"])

    def test_a_window_parts_nothing_and_a_wall_with_its_own_tag_stands(self):
        from lib import plan_walls as pw
        pieces = [pw.Piece("h", 0, 9, a, b, 0, False) for a, b in ((0, 100), (150, 250), (300, 400))]
        joints = [(0, 1, "opening", 33.0), (1, 2, "opening", 33.0)]
        lead = [("2A", [(200, -40, 200, 12)], "unattached")]
        for windows, tags, want in (([], {0: [(50, "2")]}, 3), ([(100, 0, 150, 9), (250, 0, 300, 9)], {0: [(50, "2")]}, 1),
                                    ([(250, 0, 300, 9)], {0: [(50, "2")]}, 2), ([], {0: [(50, "2")], 1: [(180, "2")]}, 1), ([], {}, 1)):
            run_of, js = [0, 0, 0], list(joints)
            pw.part_at_doorways(pieces, run_of, js, tags, lead, windows)
            self.assertEqual((len(set(run_of)), len(js)), (want, 3 - want), (windows, tags))


    def test_a_tag_that_names_the_wrap_between_two_pieces_says_nothing_of_them(self):
        # layered set A: tag 5 names the wrap of a column in the middle of a line tagged 2 past a door
        from lib import plan_walls as pw
        pieces = [pw.Piece("h", 0, 9, a, b, 0, False) for a, b in ((0, 100), (150, 190), (230, 300))]
        # (and a loose tag of the wall's own type agrees with it, whichever wall it names)
        for x, state, want, text in ((210, "named", 1, "5"), (210, "unattached", 2, "5"), (210, "unknown", 2, "5"),
                                     (170, "named", 2, "5"), (170, "unattached", 1, "2")):
            run_of, js = [0, 0, 0], [(0, 1, "opening", 33.0), (1, 2, "one face continues", 27.0)]
            pw.part_at_doorways(pieces, run_of, js, {0: [(50, "2")]}, [(text, [(x, -4, x, 13)], state)], [])
            self.assertEqual((len(set(run_of)), len(js)), (want, 3 - want), (x, state, text))


# ── 2. the T: one question, both walls ───────────────────────────────────────────────────────────────────────────────

LEG = ("A-102", 37, LG.entry("2", "INTERIOR PARTITION", 100, 100, ["(1 HOUR RATED)"], side_dims=['6"'])
       + LG.entry("2A", "INTERIOR PARTITION", 100, 400, ["(2 HOUR RATED)"], side_dims=['6"']))


def t_floor(page_id="p6", sheet="A-106", page_number=6, dx=0.0, dy=0.0, t_dx=0.0):
    """Layered set B's floor at the 2A tag: the T, the door run tagged 2, and walls around for the floors' register
    (t_dx moves the T alone: the tag at another place of the floor)."""
    dr, words, _l = scene("T", random.Random(11))
    if t_dx:
        dr, words, _ = M.moved(dr, words, [], lambda x, y: (x + t_dx, y), random.Random(2))
    for i in range(6):                                   # tagged walls elsewhere on the floor (the plans' register)
        y = 1150.0 + 60 * i
        dr.append(band(300 + 13 * i, 700 + 9 * i, y))
        d, w = G.tag("2", 500, y - 30, leader_to=(500, y + T6 / 2))
        dr.append(d)
        words.append(w)
    f = (lambda x, y: (x + dx, y + dy))
    d2, w2, _ = M.moved(dr, words, [], f, random.Random(1))
    res = G.read(d2, w2, widest_door_in=36.0, legend_tags=LEGEND)
    rows = G._rows(res, sheet=sheet, title="TYPICAL FLOOR PLAN", page_id=page_id)
    for r in rows:
        r["page_number"] = page_number
    return rows


def legend(rows):
    from lib import plan_wall_legend as wl
    return wl.apply(LG._found(LEG), rows, track="filed")


def stem_and_bar(rows):
    def at(r):
        x0, y0 = r["payload"]["rect"][:2]
        return (r["payload"]["axis"] == "h" and abs(y0 - Y0) < 12 and x0 < 900) or \
            (r["payload"]["axis"] == "v" and abs(x0 - XA) < 20 and abs(y0 - Y0 - T6) < 12)
    ws = [r for r in rows if (r.get("payload") or {}).get("kind") == "wall" and at(r)]
    return sorted(ws, key=lambda r: r["payload"]["axis"])


def tag_units(rows):
    return [u for u in lq().units(rows) if u["kind"] == lq().TAG_Q]


def answer(u, value, choice=None):
    return lq().make_answer("proj", "co", u, value, user_id="u1", name="Ann", role="pm", now=T0, choice=choice)


def figures(rows, answers):
    from lib import plan_takeoff_trades as tt
    out = {}
    for l in tt.wall_lines(rows, [], {}, layer_answers=answers).lines:
        if l.qty is not None and l.basis.startswith("Gross LF ("):
            out[l.item] = round(out.get(l.item, 0.0) + l.qty, 2)
    return out


class TheTIsOneQuestionAboutBothWalls(unittest.TestCase):

    def setUp(self):
        self.rows = legend(t_floor())

    def test_neither_wall_is_typed_and_neither_is_asked_by_its_thickness(self):
        sb = stem_and_bar(self.rows)
        self.assertEqual([(r["payload"]["axis"], r["status"]) for r in sb], [("h", "untyped"), ("v", "untyped")])
        for r in sb:
            self.assertEqual(r["payload"].get("thickness_options"), [], r["payload"].get("options_why"))
        thick = [u for u in lq().units(self.rows) if u["kind"] == "wall_thickness"]
        sigs = {lq().wall_sig(r) for r in sb}
        self.assertEqual([u["key"] for u in thick if sigs & set(u.get("covers") or ())], [])

    def test_one_question_pictures_both_walls_and_offers_both(self):
        us = tag_units(self.rows)
        self.assertEqual(len(us), 1)
        q = lq().person_question(us[0], {}, 1, 1)
        self.assertEqual(len(lq().crop_targets(us[0])), 2)
        self.assertEqual(len(q["choices"]), 3)
        self.assertEqual(q["choices"][-1]["value"], lq().TAG_ALL)
        self.assertIn("Both walls", q["choices"][-1]["text"])
        self.assertIsNone(q["prefill"])

    def test_until_it_is_answered_neither_is_any_types_feet(self):
        sb = stem_and_bar(self.rows)
        fig = figures(self.rows, {})
        bar_lf = next(r["payload"]["lf"] for r in sb if r["payload"]["axis"] == "h")
        two = fig.get("Wall type 2", 0.0)
        tagged_2 = sum(r["payload"]["lf"] + float(r["payload"].get("opening_lf") or 0) for r in self.rows
                       if (r.get("payload") or {}).get("kind") == "wall" and r["status"] == "typed"
                       and r["payload"].get("wall_type") == "2")
        self.assertAlmostEqual(two, round(tagged_2, 2), places=1)
        self.assertNotIn("Wall type 2A", fig)
        self.assertGreater(bar_lf, 5)
        # both stay in the floor's total, on a line that says why they are not typed
        self.assertAlmostEqual(fig.get("Walls, type asked", 0.0), round(sum(r["payload"]["lf"] for r in sb), 2), places=1)

    def test_both_types_both_walls_as_the_answer(self):
        u = tag_units(self.rows)[0]
        a = answer(u, "yes", choice=lq().TAG_ALL)
        fig = figures(self.rows, {u["id"]: a})
        sb = stem_and_bar(self.rows)
        self.assertAlmostEqual(fig.get("Wall type 2A", 0.0), round(sum(r["payload"]["lf"] for r in sb), 2), places=1)

    def test_one_wall_picked_types_only_that_wall(self):
        u = tag_units(self.rows)[0]
        bar = next(r for r in stem_and_bar(self.rows) if r["payload"]["axis"] == "h")
        pick = next(c["value"] for c in lq().person_question(u, {}, 1, 1)["choices"] if "|h|" in c["value"])
        fig = figures(self.rows, {u["id"]: answer(u, "yes", choice=pick)})
        self.assertAlmostEqual(fig.get("Wall type 2A", 0.0), round(bar["payload"]["lf"], 2), places=1)

    def test_the_same_look_on_two_floors_is_one_question_answered_for_both(self):
        rows = legend(t_floor() + t_floor("p7", "A-107", 7, dx=-12.0, dy=1.0))
        us = tag_units(rows)
        self.assertEqual(len(us), 1, [u["key"] for u in us])
        q = lq().person_question(us[0], {}, 1, 1)
        self.assertEqual(sorted(q["sheets"]), ["A-106", "A-107"])
        fig = figures(rows, {us[0]["id"]: answer(us[0], "yes", choice=lq().TAG_ALL)})
        both = sum(r["payload"]["lf"] for pid in ("p6", "p7") for r in stem_and_bar([x for x in rows if x["page_id"] == pid]))
        self.assertAlmostEqual(fig.get("Wall type 2A", 0.0), round(both, 2), places=1)

    def test_a_tag_at_another_place_on_the_next_floor_is_its_own_question(self):
        rows = legend(t_floor() + t_floor("p7", "A-107", 7, dx=-12.0, dy=1.0) + t_floor("p8", "A-108", 8, t_dx=400.0))
        self.assertEqual(len(tag_units(rows)), 2)


# ── 3. a hatch family cut short is fill ───────────────────────────────────────────────────────────────────────────────

class AHatchCutShortIsFill(unittest.TestCase):

    def test_two_strokes_cut_short_by_a_leader_are_not_a_wall(self):
        # layered set B at the 2A tag: a hatched 6" wall, its south face broken where a wall meets it from below; its
        # cross-hatch runs on through the junction, where two strokes are cut short beside the tag's leader
        y, x0, x1 = Y0, 700.0, 1150.0
        strokes = []
        x = x0 + 1.5
        while x < x1 - 1:
            short = {round(XA + 3.0, 1): 1.1, round(XA + 6.0, 1): 2.2}.get(round(x, 1), 0.0)
            strokes.append(G._seg(x, y, x, y + T6 - short))
            x += 3.0
        dr = [G._draw("A-WALL", G._seg(x0, y, x1, y), G._seg(x0, y + T6, XA, y + T6), G._seg(XB, y + T6, x1, y + T6)),
              G._draw("A-WALL", G._seg(XA, y + T6, XA, 1000), G._seg(XB, y + T6, XB, 1000)),
              G._draw("A-WALL", *strokes)]
        self.assertEqual(sorted(round(s_[1][0], 1) for s_ in strokes if s_[2][1] < y + T6 - 0.5),
                         [round(XA + 3.0, 1), round(XA + 6.0, 1)])        # the two cut short lie in the junction
        res = G.read(dr, [], widest_door_in=36.0)
        self.assertEqual(sorted((w["axis"], w["thick_in"]) for w in res["walls"]), [("h", 6.0), ("v", 6.0)],
                         [(w["axis"], w["thick_in"], w["lf"], w["pieces"]) for w in res["walls"]])
        self.assertAlmostEqual(sum(w["lf"] for w in res["walls"]), ((x1 - x0) + (1000 - y - T6)) / Q / 12, delta=0.05)

    def test_a_line_one_pitch_past_the_hatch_is_still_a_face(self):
        # the wall's END line, one pitch past the last stroke, is never taken as a stroke cut short
        y, x0, x1 = 300.0, 100.0, 400.0
        strokes = [G._seg(x, y, x, y + T6) for x in [x0 + 3.0 * k for k in range(2, 99)]]
        dr = [band(x0, x1, y), G._draw("A-WALL", *strokes), band(x0 - 120, x0, y)]
        res = G.read(dr, [], widest_door_in=36.0)
        self.assertAlmostEqual(sum(w["lf"] for w in res["walls"]), (x1 - x0 + 120) / Q / 12, places=1)


# ── 4. a wall trimmed at both its corners says both, and the takeoff says it ─────────────────────────────────────────

def pi_shape(tag_bar=None):
    """A short 6" wall between the ends of two long ones (a П), both corner squares closed (the faces of both walls are
    drawn through them: neither says whose the square is, 2026-12-24): the longer walls take the squares, the short one
    runs face to face - trimmed at BOTH ends."""
    t = T6
    dr = [G._draw("A-WALL", G._seg(200, 200, 500, 200), G._seg(200, 200 + t, 500, 200 + t)),
          G._draw("A-WALL", G._seg(200, 200, 200, 800), G._seg(200 + t, 200, 200 + t, 800)),
          G._draw("A-WALL", G._seg(500, 200, 500, 800), G._seg(500 - t, 200, 500 - t, 800))]
    words = []
    if tag_bar:
        d, w = G.tag(tag_bar, 350, 140, leader_to=(350, 200 + t / 2))
        dr.append(d)
        words.append(w)
    return G.read(dr, words, widest_door_in=36.0)


class ACornerTrimIsSummedAndSaid(unittest.TestCase):

    def test_a_wall_trimmed_at_both_corners_records_both(self):
        res = pi_shape()
        bar = [w for w in res["walls"] if w["axis"] == "h"]
        self.assertEqual(len(bar), 1, res["walls"])
        self.assertAlmostEqual(bar[0]["lf"], (300 - 2 * T6) / Q / 12, places=2)
        self.assertAlmostEqual(bar[0].get("corner_trim_lf") or 0.0, 2 * T6 / Q / 12, places=2)

    def test_the_takeoff_line_says_its_corners(self):
        rows = G._rows(pi_shape(tag_bar="2"))
        from lib import plan_takeoff_trades as tt
        ls = [l for l in tt.wall_lines(rows, [], {}, layer_answers={}).lines
              if l.item == "Wall type 2" and l.basis.startswith("Gross LF (")]
        self.assertEqual(len(ls), 1, [(l.item, l.basis) for l in tt.wall_lines(rows, [], {}, layer_answers={}).lines])
        self.assertIn("corners counted once", ls[0].note)
        self.assertIn(f"{round(2 * T6 / Q / 12, 2)} LF trimmed off these runs where the wall they meet holds the corner",
                      ls[0].note)


# ── 5. the sibling paths ─────────────────────────────────────────────────────────────────────────────────────────────

def upper_run(*tags_past):
    """The upper wall west of a door, and past each door a wall with its own tag: [(text, ...)]."""
    dr, words, x = [band(700, 1150, Y0)], [], 1150.0
    for text in tags_past:
        dr += [door(x, x + 63, Y0), band(x + 63, x + 263, Y0)]
        d, w = G.tag(text, x + 163, Y0 - 50, leader_to=(x + 163, Y0 + T6 / 2))
        dr.append(d)
        words.append(w)
        x += 263
    return dr, words


def upper(res):
    return [w for w in res["walls"] if w["axis"] == "h" and abs(min(r[1] for r in w["pieces"]) - Y0) < 1
            and min(r[0] for r in w["pieces"]) < 800]


class TheSiblingPaths(unittest.TestCase):

    def test_a_tag_the_legend_does_not_define_crossing_a_wall_typed_past_a_door(self):
        # a 14A diamond (the legend has 14, not 14A) on the symbol layer: its leader crosses the upper wall and ends in the
        # wall below it - the upper wall is not typed 2 past its door
        dr, words = upper_run("2")
        for d in dr:
            if d["layer"] == G.TAGS:
                d["layer"] = "XR FLOOR PLANS|SYMBOLS"
        dr.append(band(700, 1150, 820))
        d, w = G.tag("14A", 900, Y0 - 60, leader_to=(900, 820 + T6 / 2))
        dr.append(dict(d, layer="XR FLOOR PLANS|SYMBOLS"))
        res = G.read(dr, words + [w], widest_door_in=36.0, legend_tags={"2": 6.0, "14": 6.0})
        self.assertEqual([(w_["status"], w_.get("type")) for w_ in upper(res)], [("untyped", None)])
        self.assertIn("the legend does not define 14A", upper(res)[0]["why"])

    def test_a_wall_between_two_types_crossed_by_a_loose_leader_is_never_typed(self):
        # between-types: the wall between a 2 and a 3 is asked which it is - never typed by a guess, leader or not
        dr, words = [band(700, 1150, Y0)], []
        for text, x0 in (("2", 437.0), ("3", 1213.0)):
            dr += [band(x0, x0 + 200, Y0), door(x0 + 200 if x0 < 700 else 1150, 700 if x0 < 700 else x0, Y0)]
            d, w_ = G.tag(text, x0 + 100, Y0 - 50, leader_to=(x0 + 100, Y0 + T6 / 2))
            dr.append(d)
            words.append(w_)
        dr.append(band(700, 1150, 820))
        d, w_ = G.tag("2A", 900, Y0 - 60, leader_to=(900, 820 + T6 + 30))
        dr.append(d)
        res = G.read(dr, words + [w_], widest_door_in=36.0, legend_tags={"2": 6.0, "3": 6.0, "2A": 6.0})
        mid = [w for w in upper(res) if 690 < min(r[0] for r in w["pieces"]) < 710]
        self.assertEqual([w["status"] for w in mid], ["ambiguous"])
        # ... and the loose 2A offers it too: its question shows both walls its leader crosses, neither pre-filled
        un = [u for u in res["unattached"] if u["text"] == "2A"]
        self.assertEqual(len(un), 1)
        self.assertEqual(len(un[0]["candidates"]), 2, un[0]["candidates"])

    def test_every_layerless_inference_is_taken_back_under_a_foreign_or_loose_leader(self):
        from lib import plan_walls_ink as ink
        import test_walls_from_paint as P
        for by in tuple(ink.INFERRED_BY) + ("tag beside the wall",):
            for leader, why in ((("S1", "other"), "S1's leader reaches this wall, so it is not typed P1A"),
                                (("P1A", "unattached"), "not settled which wall it names"),
                                (("ZZ9", "unknown"), "the legend does not define ZZ9")):
                w = P.fake_wall(typ="P1A", by=by)
                w["tag_leaders"] = [leader]
                back = ink.enforce_inference_rules([w], P.LEGEND)
                self.assertEqual((w["status"], w["type"], len(back)), ("untyped", None, 1), (by, leader))
                self.assertIn(why, w["type_note"], (by, leader))
            ok = P.fake_wall(typ="P1A", by=by)
            ok["tag_leaders"] = [("P1A", "other")]                      # the same type, naming another wall: kept
            self.assertEqual((ink.enforce_inference_rules([ok], P.LEGEND), ok["type"]), ([], "P1A"))
        own = P.fake_wall(typ="P1A", by="tag")
        own["tag_leaders"] = [("S1", "other")]                          # its own tag wins over any other leader
        self.assertEqual((ink.enforce_inference_rules([own], P.LEGEND), own["type"]), ([], "P1A"))

    def test_on_a_painted_set_the_leaders_are_read_onto_the_walls_and_the_same_line_type_is_taken_back(self):
        from lib import plan_walls_ink as ink
        import test_walls_from_paint as P
        ppi = P.PPI

        def piece(x0, x1, y):
            return [P.rect(P.BAND, x0, y - 0.7 - 1.97 * ppi, x1, y - 1.97 * ppi),
                    P.rect(P.YELLOW, x0, y - 1.97 * ppi, x1, y + 1.97 * ppi),
                    P.rect(P.BAND, x0, y + 1.97 * ppi, x1, y + 1.97 * ppi + 0.7)]
        caps = [P.rect(P.YELLOW, x, 380, x + 3.9, 720) for x in (496.1, 900, 936.1, 1200)]
        own = {"text": "P1A", "x": 1100.0, "y": 340.0, "leader": [1100.0, 350.0, 1100.0, 400.0], "diamond": [1090, 330, 1110, 350]}
        got = {}
        for text, end in ((None, 0), ("S1", 460.0), ("P1A", 470.0), ("ZZ9", 460.0)):
            # a tag 150 pt away (no "tag beside the wall" check sees it): only its leader reaches the wall
            tags = [own] + ([] if text is None else [{"text": text, "x": 700.0, "y": 250.0, "leader": [700.0, 260.0, 700.0, end],
                                                      "diamond": [690, 240, 710, 260]}])
            r = P.read(P.plan_walls(piece(940, 1200, 400) + caps), tags=tags)
            ink.finalize(r["walls"], r["leftovers"], ppi)
            ink.infer_same_line(r["walls"], ppi, near_tags=[(t["text"], t["x"], t["y"]) for t in tags])
            ink.enforce_inference_rules(r["walls"], P.LEGEND)
            w0 = [w for w in r["walls"] if w["axis"] == "h" and w["kind"] == "partition" and 395 < w["pieces"][0][1] < 400
                  and w["pieces"][0][0] < 600]
            got[text] = [(w["status"], w["type"]) for w in w0]
        self.assertEqual(got, {None: [("typed", "P1A")], "S1": [("untyped", None)], "P1A": [("untyped", None)],
                               "ZZ9": [("untyped", None)]})


if __name__ == "__main__":
    unittest.main()
