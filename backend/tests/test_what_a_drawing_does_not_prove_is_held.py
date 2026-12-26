"""WHAT A DRAWING DOES NOT PROVE IS HELD WITH ITS FEET, AND NO FEET ARE LOST BETWEEN TWO RULES (2026-12-25; lib.plan_walls,
lib.plan_walls_ink, lib.plan_walls_unlayered, lib.plan_wall_gate, lib.plan_wall_type, lib.plan_layer_questions,
lib.plan_takeoff_trades, lib.plan_takeoff_plain, lib.plan_wall_confirm), on invented plans.

Plans with layers: a word in two sizes of letter is one tag; a tagged wall is not taken into the wall beside it; two walls no tag
settles are held, once; the square of a crossing is the thicker wall's; a window drawn on the wall layer is no solid wall. Printed
plans: a leader in a doorway types no wall; a short body in a concrete wall's own line is that wall, any other as thick is named; a tagged wall under a room's
figure is not called a solid strip; a double wall runs on where one of its skins is broken. What is printed: a window is taken off
once; every feet that carry a tag are said beside it; an answer that stops counting says so.
"""
from __future__ import annotations

import copy
import datetime as dt
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_is_one_wall_however_it_is_drawn as M  # noqa: E402
from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_takeoff_plain as plain  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402
from lib import plan_wall_gate as gate  # noqa: E402
from lib import plan_wall_type as wt  # noqa: E402
from lib import plan_walls as pw  # noqa: E402
from lib import plan_walls_unlayered as un  # noqa: E402

S, E, W, F, G, Q, R, L, tone = M.S, M.E, M.W, M.F, M.G, M.Q, M.R, M.L, M.tone
PPI = 1.5


def held(res, what="one wall or two"):
    return [(round(m["lf"], 1), m["n"]) for m in res["not_measured"] if m["what"] == what]


class PlansWithLayers(unittest.TestCase):
    LEG = {"1": 4.0, "2": 8.0, "5": 13.0, "6": 10.0, "7": 12.0, "9": 6.0}

    def read(self, dr, words=(), **leg):
        leg = {**self.LEG, **leg}
        return E.read(dr, words, legend_tags=leg, legend_thicknesses=sorted(leg.values()))

    def pair(self, *tags, t=(4.0, 8.0), gap=1.0, x=(300, 900), fill=False, more=(), leg=None):
        """Two walls side by side, `t` thick with `gap` between them (inches), each with its own faces and ends."""
        y0, at = 500.0, []
        for th in t:
            at.append((x[0], y0, x[1], y0 + th * Q))
            y0 += (th + gap) * Q
        dr, words = [E.box(*q) for q in at] + (tone(*at) if fill else []) + list(more), []
        for text, tx, ty in tags:
            d, w = E.tag(text, tx, ty - 60 if ty < 512 else ty + 60, tx, ty)
            dr.append(d)
            words.append(w)
        return self.read(dr, words, **(leg or {}))

    def said(self, res):
        return sorted(((str(w["type"]), round(w["thick_in"], 1), round(w["lf"], 1)) for w in res["walls"]))

    def test_a_tag_in_two_lines_is_one_word(self):
        # P4 over a small A is P4A, whatever the sizes of the letters; never the P4 of the legend's other wall
        for size in (3.5, 6.0):
            words = [("P4", 400.0, 437.0), ("A", 400.0, 443.0)]
            boxes = [("P4", 394.0, 434.0, 406.0, 440.0), ("A", 400 - size / 2, 443 - size / 2, 400 + size / 2, 443 + size / 2)]
            self.assertEqual(pw.tag_text(pw.tag_words(words, boxes), ("P4", "P4A")), "P4A", size)
            self.assertEqual(pw.tag_text(pw.tag_words(words, boxes), ("P4",)), "P4A", size)

    def test_a_tagged_wall_is_not_taken_into_the_wall_beside_it(self):
        self.assertEqual(self.said(self.pair(("2", 600, 513.5)))[0][:2], ("2", 8.0))
        self.assertEqual(self.said(self.pair(("1", 450, 503.0), ("2", 750, 513.5))), [("1", 4.0, 33.3), ("2", 8.0, 33.3)])

    def test_a_tag_at_a_walls_face_is_not_the_two_walls_together(self):
        # an 8" wall tagged at either face, a 3 5/8" one 1" behind it that the legend does not list, and a 12 5/8" type that does
        for y in (500.0, 512.0):
            d, w = E.tag("2", 600, 440, 600, y)
            res = self.read([W.seg(L, *[(300, 500 + z * Q, 900, 500 + z * Q) for z in (0, 8, 9, 12.625)], (300, 500, 300, 500 + 12.625 * Q),
                                   (900, 500, 900, 500 + 12.625 * Q)), d], [w], **{"1": 2.5, "9": 3.0, "5": 12.625})
            self.assertEqual(self.said(res), [("2", 8.0, 33.3), ("None", 3.6, 33.3)], y)

    def test_a_lining_inside_a_shell_of_layers_is_a_wall_of_its_own(self):
        # inside to outside: a 3 5/8" lining between two walls, 1" of air, an 8" wall, 1" of air, 3 5/8" of brick; the shell is tagged
        y = 500.0
        for z in (4.7, 13.0, 15.0, 17.2):
            shell = W.seg(L, *[(300, y + q * Q, 900, y + q * Q) for q in (4.625, 12.625, 13.625, 17.25)],
                          *[(e, y + 4.625 * Q, e, y + 17.25 * Q) for e in (300, 900)])
            d, w = E.tag("5", 600, y + 17.25 * Q + 60, 600, y + z * Q)
            res = self.read([shell, E.box(319, y, 881, y + 3.625 * Q), d], [w], **{"1": 3.625, "5": 12.625})
            self.assertEqual(self.said(res), [("5", 12.6, 33.3), ("None", 3.6, 31.2)], z)

    def test_two_walls_no_tag_settles_are_held_once_with_their_feet(self):
        for fill in (False, True):
            res = self.pair(fill=fill)
            self.assertEqual((self.said(res), held(res)), ([], [(33.3, 1)]), fill)
            self.assertEqual([m["what"] for m in res["not_measured"]], ["one wall or two"], fill)            # (not named a second time)

    def test_a_held_wall_still_says_where_the_structure_stands(self):
        # one wall or two is a question of feet and type; where wall is drawn is settled, and the structure's sheet is checked against it
        from lib import plan_structural as ST
        lay = (0.0, 3.625, 4.625, 12.625)
        dr = [W.seg(L, *[s_ for q in (z * Q for z in lay) for s_ in (
            (300 + q, 300 + q, 900 - q, 300 + q), (300 + q, 700 - q, 900 - q, 700 - q), (300 + q, 300 + q, 300 + q, 700 - q), (900 - q, 300 + q, 900 - q, 700 - q))])]
        res = self.read(dr, [], **{"1": 3.625, "2": 8.0, "5": 12.625})
        self.assertEqual(res["walls"], [])                                             # in no figure of the takeoff
        bodies = dict(ST.bodies_of(res), ppi=Q)
        self.assertIsNone(bodies["why"])
        t = 12.625 * Q
        rects = [(320, 300, 520, 300 + t), (640, 700 - t, 840, 700), (300, 340, 300 + t, 500), (900 - t, 460, 900, 640)]
        S = [{"element": "shear_wall", "tag": None, "polygon": [[a, b], [c, b], [c, d], [a, d]]} for a, b, c, d in rects]
        for dx, dy, ok in ((0, 0, True), (10, 0, False), (0, -8, False), (4, 4, False)):
            got = ST.wall_check(S, {"bodies": bodies}, {"usable": True, "dx": dx * Q, "dy": dy * Q, "ratio": 1.0})
            self.assertEqual(got["ok"], ok, (dx, dy, got["why"]))

    def test_a_held_wall_is_shown_over_all_its_feet(self):
        # a shell of brick, a cavity and an 8" wall round a room, no tag: its corners are in its feet, and in the places shown for them
        lay = (0.0, 3.625, 4.625, 12.625)
        dr = [W.seg(L, *[s_ for z in lay for q in (z * Q,) for s_ in (
            (300 + q, 300 + q, 900 - q, 300 + q), (300 + q, 700 - q, 900 - q, 700 - q), (300 + q, 300 + q, 300 + q, 700 - q), (900 - q, 300 + q, 900 - q, 700 - q))])]
        res = self.read(dr, [], **{"1": 3.625, "2": 8.0, "5": 12.625})
        rows = [m for m in res["not_measured"] if m["what"] == "one wall or two"]
        self.assertTrue(rows, res["not_measured"])
        for m in rows:
            shown = sum(max(q[2] - q[0], q[3] - q[1]) for q in m["places"]) / (12 * Q)
            self.assertAlmostEqual(shown, m["lf"], delta=0.1)

    def test_two_walls_the_legend_knows_no_sum_of_are_two(self):
        leg = {"1": 4.0, "2": 8.0, "5": 20.0, "6": 10.0, "7": 9.0, "9": 6.0}
        res = self.pair(leg=leg)
        self.assertEqual((self.said(res), held(res)), ([("None", 4.0, 33.3), ("None", 8.0, 33.3)], []))

    def test_the_squares_of_a_row_of_rooms_are_the_thicker_walls(self):
        # a 6" partition in one line across four rooms, stopped by each 8" wall between them
        got, w = self.row_of_rooms(4)
        self.assertAlmostEqual(got[6], 4 * w / 18, delta=0.05)
        self.assertAlmostEqual(got[8], 3 * (300 - 18) / 18, delta=0.05)

    def test_at_a_single_crossing_the_longer_wall_runs_through(self):
        # nothing drawn tells whose the square is: on a real drawing the thinner wall's printed length runs through it
        got, w = self.row_of_rooms(2)
        self.assertAlmostEqual(got[6], (2 * w + 12) / 18, delta=0.05)
        self.assertAlmostEqual(got[8], (300 - 18 - 9) / 18, delta=0.05)

    def row_of_rooms(self, n):
        w, X, t = 150.0, 18.0, 12.0
        x1 = 300 + 2 * X + n * w + (n - 1) * t
        dr = [E.box(300, 300, x1, 300 + X), E.box(300, 600, x1, 600 + X), E.box(300, 300 + X, 300 + X, 600), E.box(x1 - X, 300 + X, x1, 600)]
        words = []
        for k in range(n):
            a = 300 + X + k * (w + t)
            dr.append(W.seg(L, (a, 450, a + w, 450), (a, 459, a + w, 459)))
            if k < n - 1:
                dr.append(W.seg(L, (a + w, 300 + X, a + w, 450), (a + w, 459, a + w, 600), (a + w + t, 300 + X, a + w + t, 450), (a + w + t, 459, a + w + t, 600)))
        res = self.read(dr, words)
        got = {t_: sum(z["lf"] for z in res["walls"] if abs(z["thick_in"] - t_) < 0.2) for t_ in (6, 8)}
        return got, w

    def test_a_window_drawn_on_the_wall_layer_is_no_solid_wall(self):
        # a 10" wall toned from end to end; two windows (4 and 6 ft) of two panes and two jambs, drawn on the wall's own layer
        wins = ((420, 492), (700, 808))
        frame = [z for a, b in wins for z in ((a, 505.2, b, 505.2), (a, 509.8, b, 509.8), (a, 505.2, a, 509.8), (b, 505.2, b, 509.8))]
        d, w = E.tag("6", 600, 440, 600, 506)
        res = self.read([E.box(300, 500, 900, 515), W.seg(L, *frame), d] + tone((300, 500, 900, 515)), [w])
        self.assertAlmostEqual(E.feet(res, type="6"), (600 - 72 - 108) / 18, delta=0.05)
        self.assertEqual(sorted(round(n["lf"], 1) for n in res["not_counted"] if n["why"].startswith("window")), [4.0, 6.0])

    def test_a_column_in_its_wrap_is_no_window(self):
        d, w = E.tag("7", 600, 440, 600, 506)
        res = self.read([E.box(300, 500, 900, 518), E.box(500, 503, 554, 515), d] + tone((300, 500, 900, 518)), [w])
        self.assertEqual([n for n in res["not_counted"] if n["why"].startswith("window")], [])


class PrintedPlans(unittest.TestCase):

    def test_a_short_body_in_a_concrete_walls_own_line_is_that_wall(self):
        box = lambda *q: tuple(float(v) for v in q)                                                              # noqa: E731
        wall, short = box(100, 100, 115, 180), box(100, 180, 115, 230)                 # 10" thick: 53" of it, then 33" more
        walls, cols = un.split_concrete([wall, short], PPI, [10.0])
        self.assertEqual(([[round(z) for z in p.rect()] for p in walls], cols), ([[100, 100, 115, 230]], []))
        for other in (box(100, 185, 115, 235), box(103, 180, 118, 230), box(98, 180, 122, 215)):   # apart; out of line; thicker: a column
            walls, cols = un.split_concrete([wall, other], PPI, [10.0])
            self.assertEqual((len(walls), len(cols)), (1, 1), other)
            self.assertEqual([round(z) for z in walls[0].rect()], [100, 100, 115, 180], other)

    def test_a_short_concrete_body_as_thick_as_a_wall_is_named_with_its_feet(self):
        wall = {"pieces": [[100.0, 100.0, 115.0, 230.0]]}
        cols = [{"rect": [300.0, 100.0, 345.0, 115.0]}, {"rect": [101.0, 180.0, 115.0, 230.0]}, {"rect": [500.0, 100.0, 536.0, 136.0]}]
        got = un.short_concrete(cols, [wall], [10.0], PPI, "PLAN")               # a pier; a bit of the counted wall; a 24" column
        self.assertEqual([(m["n"], m["lf"], m["places"]) for m in got], [(1, 2.5, [[300.0, 100.0, 345.0, 115.0]])])
        self.assertIn(got[0]["what"], TT.INK_WORDS)

    def double(self, *, stub=True, runs_on=True, stub_to=1152.8):
        """A 10" wall of two skins that ends at the wall above; a 6" wall meets its left skin just before that."""
        def one(q, axis, kind, ty, thick, **more):
            ft = max(q[2] - q[0], q[3] - q[1]) / 1.125 / 12
            return (dict({"axis": axis, "viewport": "PLAN", "pieces": [list(q)], "cover": [], "status": "typed" if ty else "untyped",
                          "type": ty, "kind": kind, "thick_in": thick}, **more),
                    S.wall(100, "typed" if ty else "untyped", ty, thick, round(ft, 2), pieces=[list(q)], rect=list(q)))
        two = one((1150.3, 863.9, 1161.5, 985.0), "v", "chase", "2", 10.0,
                  skins=[[1150.3, 863.9, 1152.8, 985.0], [1159.0, 850.0 if runs_on else 863.9, 1161.5, 985.0]])
        all_ = [two, one((1152.8, 850.0, 1223.0, 856.8), "h", "partition", "1", 6.0), one((1150.3, 850.0, 1152.8, 859.9), "v", "partition", None, 2.25)]
        if stub:
            all_.append(one((1081.3, 858.5, stub_to, 865.3), "h", "partition", None, 6.0))
        rows = [r for _w, r in all_]
        gate.facts({"walls": [w for w, _r in all_]}, rows, lambda _r: 1.125, None)
        return round(rows[0]["payload"]["lf"], 2)

    def test_a_double_wall_runs_on_where_one_skin_is_broken_at_its_end(self):
        self.assertAlmostEqual(self.double(), (985 - 856.8) / 13.5, delta=0.02)
        for k in ({"stub": False}, {"runs_on": False}, {"stub_to": 1200.0}):            # nothing breaks it; no paint goes on; a wall across it
            self.assertAlmostEqual(self.double(**k), (985 - 863.9) / 13.5, delta=0.02, msg=k)

    def test_a_tagged_wall_under_a_rooms_figure_is_said_to_be_that(self):
        page, g = SimpleNamespace(), SimpleNamespace(bounds=(500.0, 300.0, 700.0, 306.0))
        v = SimpleNamespace(drawing_bbox=(0, 0, 1000, 1000), title="PLAN")
        for thru in (True, False):
            end = {"axis": "h", "viewport": "PLAN", "pieces": [[700.0, 299.0, 750.0, 307.0]], "status": "untyped", "tags": [], "why": "no wall-type tag reaches this wall"}
            out = {"walls": [end], "columns": [], "refused_viewports": [], "legend": {}, "unattached": [{"text": "2", "x": 600.0, "y": 250.0, "why": "its leader reaches no wall"}],
                   "not_walls": [{"axis": "h", "rect": [498.0, 297.0, 702.0, 309.0], "viewport": "PLAN", "why": "its band runs through a printed room-area figure: a rail"}] if thru else []}
            with mock.patch.object(un, "concrete_not_read", return_value=[]), \
                    mock.patch.object(un, "tagged_solids", return_value=[([g], 11.1, [out["unattached"][0]])]):
                un.name_what_is_left(page, out, v, PPI, [6.0], [{"text": "2", "x": 600.0, "y": 250.0, "leader": (600.0, 261.0, 600.0, 303.0)}])
            m = out["not_measured"][0]
            self.assertEqual((m["lf"], m["tags"], "solid strip" in m["why"], "room-area figure" in m["why"]), (11.1, ["2"], not thru, thru))
            self.assertIn("a tag 2 names the wall it is an end of", end["why"])                       # (a tag does reach this wall)


class WhatIsPrinted(unittest.TestCase):

    def opening(self, box, n=1, label="W1"):
        return {"_id": f"o{n}", "page_id": "p", "file_id": "f", "file_hash": "h", "page_number": 1, "sheet_number": "A-1", "sheet_title": "PLAN", "label": label,
                "glyph_status": "resolved", "record_type": "opening", "bbox": box,
                "payload": {"kind": "opening", "track": "filed", "family": "WINDOW", "symbol_bbox": box,
                            "symbol_at": [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]}}

    def gross(self, rows, ops):
        t = TT.build(wall_rows=rows, opening_rows=ops, sources={}, layer_answers={})
        ln = next(x for x in t.lines if x.unit == "LF" and "Gross" in x.basis)
        return round(ln.qty, 2), round(ln.qty - (ln.openings_lf or 0), 2)

    def test_a_window_is_taken_off_once_and_never_left_in(self):
        gap = S.wall(100, "typed", "2", 6.0, 20.0, rect=[100.0, 100.0, 514.0, 109.0], pieces=[[100.0, 100.0, 280.0, 109.0], [334.0, 100.0, 514.0, 109.0]],
                     opening_lf=3.0, window_lf=3.0, windows=[{"lf": 3.0}])
        whole = S.wall(100, "typed", "2", 6.0, 23.0, rect=[100.0, 100.0, 514.0, 109.0], pieces=[[100.0, 100.0, 514.0, 109.0]])
        sym = self.opening([280.0, 101.0, 334.0, 108.0])
        for row, ops in ((gap, []), (gap, [sym]), (whole, [sym])):
            self.assertEqual(self.gross([copy.deepcopy(row)], ops)[1], 20.0, (row is gap, len(ops)))

    def test_every_feet_that_carry_a_tag_are_said_beside_it(self):
        base = {k: v for k, v in S.wall(100, "typed", "2", 6.0).items() if k not in ("payload", "status", "_id")}
        solid = lambda tags, lf, n: dict(base, _id=f"n{n}", status="ambiguous", payload={                         # noqa: E731
            "kind": "not_measured", "track": "filed", "what": "tagged, drawn solid", "why": "drawn as a solid strip", "lf": lf, "tags": tags, "viewport": "PLAN",
            "scale_text": '1/4" = 1\'-0"', "places": [[0, 0, 9, 9]]})
        rows = [S.wall(100, "typed", "2", 6.0, 10.0), solid(["2"], 40.0, 1), solid(["8"], 60.0, 2)]
        t = TT.build(wall_rows=rows, sources={}, layer_answers={})
        said = sorted((x.held_tag or x.held_why, x.held_lf) for x in t.refused if x.held_lf)
        self.assertEqual([lf for _t, lf in said], [40.0, 60.0], said)                               # (never 100 ft "tagged 2, 8")
        p = plain.plain(SimpleNamespace(lines=[], refused=[], trades=t))
        two = next(r for r in p.rows if r.what.startswith("Wall type 2 ") and "length" in r.what)
        self.assertIn("40 ft more is tagged 2", two.checked_text.replace("40.0", "40"))
        self.assertTrue([r for r in p.rows if r.what.startswith("Wall type 8")] or [n for n in p.not_checked if "8" in n.what], p)

    def test_the_wall_list_says_a_tag_whose_type_is_not_settled(self):
        rows = [S.wall(100, "typed", "2", 6.0, 12.0, legend_mismatch=True, legend={"thick_in": 10.0, "thickness_in": 10.0, "sheet": "A-9"})]
        read = wt.Read(rows, {})
        self.assertEqual(wc.type_as_it_stands(rows[0], read).split(",")[0], "tagged 2")
        ok = [S.wall(100, "typed", "2", 6.0, 12.0)]
        self.assertEqual(wc.type_as_it_stands(ok[0], wt.Read(ok, {})), "2")


    def test_thin_furring_is_in_the_figure_of_furring(self):
        thin = S.wall(100, "typed", "furring", 1.0, 25.0, wall_kind="furring", type_by="legend", source="unlayered", proof_by="shading")
        thin["payload"]["tags"] = []
        t = TT.build(wall_rows=[thin, S.wall(300, "typed", "2", 6.0, 10.0)], sources={}, layer_answers={})
        self.assertEqual(round(sum(x.qty for x in t.lines if x.unit == "LF" and "Gross" in x.basis and "urring" in x.item), 1), 25.0,
                         [(x.item, x.basis, x.qty) for x in t.lines])


class WhatAPersonAnswered(unittest.TestCase):
    between_rows = M.WhatIsPrinted.between_rows

    def say(self, u, who, day, ans="yes", choice=None):
        return {u["id"]: lq.make_answer("p", "c", u, ans, user_id=who, name=who, role="admin", now=dt.datetime(2026, 12, day), choice=choice)}

    def test_two_answers_about_one_tagged_wall_that_disagree_are_shown(self):
        a, b = self.between_rows()
        alone = next(u for u in lq.units([copy.deepcopy(b)]) if u["kind"] == lq.MISMATCH_Q)
        both = next(u for u in lq.units([a, b]) if u["kind"] == lq.BETWEEN_Q)
        ans = {**self.say(alone, "Ann", 1), **self.say(both, "Bob", 2, choice="3")}
        s = wt.Read([a, b], ans).of(b)
        self.assertTrue(s.why and "disagree" in s.why, s)
        self.assertIn("Ann", s.why)
        self.assertIn("Bob", s.why)

    def test_an_answer_stays_when_a_plan_with_the_same_walls_is_added(self):
        def tagged(page, y=100):
            r = S.wall(y, "typed", "2", 10.0, 10.0, page=page, sheet=f"A-{page}", legend_mismatch=True, legend={"thick_in": 8.0, "thickness_in": 8.0, "sheet": "A-9"})
            return r
        one = [tagged("p")]
        u = next(x for x in lq.units(one) if x["kind"] == lq.MISMATCH_Q)
        ans = self.say(u, "Ann", 1)
        both = one + [tagged("q", 160)]
        rd = wt.Read(both, ans)
        self.assertFalse(rd.of(both[0]).why, "the wall Ann was shown")
        now = [x for x in lq.units(both) if x["kind"] == lq.MISMATCH_Q]
        self.assertTrue(any("Ann" in repr(lq.person_question(x, ans, 1, 1)) for x in now), now)

    def test_a_no_is_never_said_to_be_not_asked(self):
        a, b = self.between_rows()
        u = next(u for u in lq.units([a, b]) if u["kind"] == lq.BETWEEN_Q)
        t = TT.build(wall_rows=[a, b], sources={}, layer_answers=self.say(u, "Ann", 1, "no"))
        whys = [x.held_why for x in t.refused if x.held_lf]
        self.assertTrue(whys)
        self.assertEqual([w for w in whys if "not asked" in w], [])


if __name__ == "__main__":
    unittest.main()
