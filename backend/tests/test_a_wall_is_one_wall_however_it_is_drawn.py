"""A WALL IS ONE WALL HOWEVER IT IS DRAWN, AND WHAT IS PRINTED ABOUT IT IS TRUE (2026-12-25; lib.plan_walls, lib.plan_walls_ink,
lib.plan_walls_unlayered, lib.plan_wall_gate, lib.plan_wall_legend, lib.plan_layer_questions, lib.plan_wall_type,
lib.plan_takeoff_trades, lib.plan_takeoff_plain), on invented plans.

Plans with layers: a line inside a toned wall is a layer of it, no window; brick, a cavity and the wall behind are one wall where a tag says so; the
walls between equal rooms are no dashed line; a tag may stand in a long outline and have a word printed over it. Printed plans:
a double wall runs on past a wall that meets one of its skins; a leader in the doorway of a wall names none; a tag that
gave a wall its type is on no list of tags that name none; a tagged solid strip is named with its feet. What is printed: openings
are in no length to order; an answer that could count no wall is not asked for; one wall is asked about once; an answer stays
with its wall when the reading changes.
"""
from __future__ import annotations

import copy
import datetime as dt
import math
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_stated_wall_is_its_own_feet_and_type as S  # noqa: E402
from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_takeoff_plain as plain  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_wall_gate as gate  # noqa: E402
from lib import plan_wall_legend as wl  # noqa: E402
from lib import plan_wall_type as wt  # noqa: E402

E, W, F, G, Q, R, L = S.E, S.W, S.F, S.G, S.Q, S.R, S.L


def tone(*boxes):
    return [dict(G._draw("A-WALL-PATT", *[G._seg(*a, *b) for a, b in zip(R(*q), R(*q)[1:] + R(*q)[:1])]), filled=True, colour=(150, 150, 150))
            for q in boxes]


class PlansWithLayers(unittest.TestCase):
    LEG = {"1": 4.0, "2": 8.0, "5": 13.0, "6": 10.0, "7": 12.0, "9": 6.0}

    def read(self, dr, words=(), **leg):
        leg = {**self.LEG, **leg}
        return E.read(dr, words, legend_tags=leg, legend_thicknesses=sorted(leg.values()))

    def test_a_line_inside_a_toned_wall_is_a_layer_of_it(self):
        # an 8" wall with a rating line down its middle, toned on both sides of a 3 ft door; the line is drawn in dashes
        for half in (42, 54, 84):
            a, b = 600 - half, 654 + half
            d, w = E.tag("2", 600 - half / 2, 440, 600 - half / 2, 506)
            dash = [(x, 506, min(x + 9, e), 506) for s, e in ((a, 600), (654, b)) for x in range(s, e - 3, 14)]
            res = self.read([W.seg(L, (a, 500, 600, 500), (a, 512, 600, 512), (a, 500, a, 512), (600, 500, 600, 512), (654, 500, b, 500), (654, 512, b, 512),
                                   (654, 500, 654, 512), (b, 500, b, 512)), W.seg("A-WALL-FIRE-SYMB", *dash), W.door(600, 654, y=500.0), d]
                            + tone((a, 500, 600, 512), (654, 500, b, 512)), [w])
            self.assertAlmostEqual(E.feet(res, type="2"), 2 * half / 18, delta=0.05, msg=half)
            self.assertEqual([n for n in res["not_counted"] if "window" in n["why"]], [], half)

    def test_the_fill_of_a_wall_across_is_not_this_walls(self):
        # an untoned 8" wall with a rating line, crossed by a toned one: its own tone it has none of
        res = self.read([W.seg(L, (300, 500, 594, 500), (606, 500, 900, 500), (300, 512, 594, 512), (606, 512, 900, 512), (300, 506, 900, 506),
                               (594, 300, 594, 500), (606, 300, 606, 500), (594, 512, 594, 700), (606, 512, 606, 700))] + tone((594, 300, 606, 700)))
        self.assertEqual([n for n in res["not_counted"] if "window" in n["why"]], [])

    #: a 13" wall drawn as 4" of brick, a 1" cavity and the 8" wall behind it
    def brick(self, *tags, y=500.0, more=(), leg=None):
        dr = [W.seg(L, *[(300, y + z * Q, 900, y + z * Q) for z in (0, 4, 5, 13)], (300, y, 300, y + 13 * Q), (900, y, 900, y + 13 * Q))] + list(more)
        words = []
        for t, x, y1 in tags:
            d, w = E.tag(t, x, y - 60, x, y1)
            dr.append(d)
            words.append(w)
        return self.read(dr, words, **(leg or {}))

    def said(self, res):
        return sorted((w["type"], round(w["thick_in"], 1), round(w["lf"], 1)) for w in res["walls"])

    def test_brick_a_cavity_and_the_wall_behind_are_one_wall(self):
        self.assertEqual(self.said(self.brick(("5", 600, 512.0))), [("5", 13.0, 33.3)])
        # (2026-12-25, changed on purpose: with no tag on it nobody says whether that is one wall or two, whatever the legend lists:
        # it was read as one 13" wall, and two walls standing side by side were too)
        for leg in ({"1": 2.5, "9": 3.0}, {}):
            res = self.brick(leg=leg)
            self.assertEqual((self.said(res), [(m["what"], round(m["lf"], 1)) for m in res["not_measured"]]), ([], [("one wall or two", 33.3)]))

    def test_two_walls_each_tagged_are_two(self):
        self.assertEqual(self.said(self.brick(("1", 450, 503.0), ("2", 750, 513.0))), [("1", 4.0, 33.3), ("2", 8.0, 33.3)])

    def test_layers_are_one_wall_at_an_angle_too(self):
        c, s = math.cos(math.radians(20)), math.sin(math.radians(20))
        at = lambda x, y: (600 + (x - 600) * c - (y - 500) * s, 500 + (x - 600) * s + (y - 500) * c)          # noqa: E731
        ends = [(450, 500 + z * Q, 750, 500 + z * Q) for z in (0, 4, 5, 13)] + [(450, 500, 450, 519.5), (750, 500, 750, 519.5)]
        wall = G._draw(L, *[G._seg(*at(*q[:2]), *at(*q[2:])) for q in ends])
        for tag_, y, want in (("5", 516.0, [("5", 13.0)]), ("2", 516.0, [("2", 8.0), (None, 4.0)])):
            x1, y1 = at(600, y)
            d, w = E.tag(tag_, x1, y1 - 80, x1, y1)
            got = self.read([wall, d], [w])["walls"]
            self.assertEqual(sorted(((z["type"], round(z["thick_in"], 1)) for z in got), key=str), sorted(want, key=str))

    def test_a_make_up_a_tag_proves_is_that_walls_alone(self):
        # (2026-12-25, changed on purpose: two walls elsewhere may stand as far apart as those layers; they are held, not counted as one)
        other = W.seg(L, *[(300, 800 - z * Q, 900, 800 - z * Q) for z in (0, 4, 5, 13)], (300, 800, 300, 800 - 13 * Q), (900, 800, 900, 800 - 13 * Q))
        res = self.brick(("5", 600, 512.0), more=[other])
        self.assertEqual(self.said(res), [("5", 13.0, 33.3)])
        self.assertEqual([(m["what"], round(m["lf"], 1)) for m in res["not_measured"]], [("one wall or two", 33.3)])

    def test_the_walls_between_equal_rooms_are_no_dashed_line(self):
        for n in (3, 4, 5, 6):
            t, w, X = 12.0, 150.0, 18.0
            x1 = 300 + 2 * X + n * w + (n - 1) * t
            dr = [E.box(300, 300, x1, 300 + X), E.box(300, 600, x1, 600 + X), E.box(300, 300 + X, 300 + X, 600), E.box(x1 - X, 300 + X, x1, 600)]
            for k in range(n):                                # a 4" wall across every room, in one line
                a = 300 + X + k * (w + t)
                dr.append(W.seg(L, (a, 450, a + w, 450), (a, 456, a + w, 456)))
                if k < n - 1:
                    dr.append(W.seg(L, (a + w, 300 + X, a + w, 450), (a + w, 456, a + w, 600), (a + w + t, 300 + X, a + w + t, 450), (a + w + t, 456, a + w + t, 600)))
            res = self.read(dr)
            got = {t_: sum(z["lf"] for z in res["walls"] if abs(z["thick_in"] - t_) < 0.2) for t_ in (4, 8)}
            self.assertAlmostEqual(got[4] + got[8] * 2, (n * w + (n - 1) * 2 * (300 - 18)) / 18, delta=0.3 + 2 * (n - 1) * 0.67, msg=(n, got))

    def test_lines_closer_together_than_any_wall_is_thick_are_no_wall_to_ask_about(self):
        dr = [E.box(300, 500, 900, 512)] + [E.box(300 + 40 * k, 700, 303 + 40 * k, 730, "A-GENM") for k in range(8)]
        d, w = E.tag("2", 600, 440, 600, 506)
        for leg in (self.LEG, {}):                                    # the legend's thicknesses, or the tagged walls' of the plan
            res = E.read(dr + [d], [w], legend_tags=leg, legend_thicknesses=sorted(leg.values()))
            self.assertEqual([u["layer"] for u in res.get("unlisted_layers") or ()], [], leg)
            got = [n for n in res["not_counted"] if "closer together" in n["why"]]
            self.assertAlmostEqual(sum(n["lf"] for n in got), 8 * 30 / 18, delta=0.1, msg=leg)

    def test_a_tag_may_stand_in_a_long_outline(self):
        for ratio in (1.2, 1.7, 2.2, 2.8):
            r, m = 8.0, 8.0 * (ratio - 1)
            pts = [(400 + m + r * math.sin(a * math.pi / 8), 440 - r * math.cos(a * math.pi / 8)) for a in range(9)]
            pts += [(400 - m - r * math.sin(a * math.pi / 8), 440 + r * math.cos(a * math.pi / 8)) for a in range(9)]
            d = G._draw(G.TAGS, *[G._seg(*a, *b) for a, b in zip(pts, pts[1:] + pts[:1])], G._seg(400, 448, 400, 506))
            res = self.read([W.seg(L, (300, 500, 900, 500), (300, 512, 900, 512)), d], [("2", 400, 440)])
            self.assertAlmostEqual(E.feet(res, type="2"), 600 / 18, delta=0.05, msg=ratio)


class PrintedPlans(unittest.TestCase):
    TYPES = {"P-1": 4.0, "P-2": 6.0, "W-1": 12.0, "S-1": 10.0}

    def test_a_leader_that_ends_in_a_doorway_types_no_wall(self):
        # (another 6" type, so the thickness alone names nothing); the door's label stands in the doorway. 2026-12-25, changed on
        # purpose: it typed the walls on both sides, over their own tags too. A tag types the walls its leaders end in or cross.
        types = {**self.TYPES, "P-3": 6.0}
        for past in (True, False):                                    # (no wall past the opening: it is no doorway)
            sh = [[R(500, 230, 650, 239)]] + ([[R(704, 230, 850, 239)]] if past else [])
            with S.mock.patch.dict(F.TYPES, types, clear=True):
                rows = F.rows_of(F.read(F.INSIDE + sh, [], [("P-2", 677, 180, (677, 234))], rooms=[(668, 256, '36" x 84"')]))
            tagged = [r["payload"]["lf"] for r in rows if r["payload"].get("kind") == "wall" and r["payload"].get("tags") == ["P2"]]
            self.assertEqual(tagged, [], (past, S.all_said(rows)))
            self.assertEqual([r["payload"]["tag"] for r in rows if r["payload"].get("kind") == "unattached_tag"], ["P2"], past)

    def test_a_tagged_solid_strip_is_named_with_its_feet(self):
        # an L of dark strips of 16", no wall of the legend is painted so: the tag on one names both, a loose strip is not told of
        import fitz
        orig = F.plan

        def with_solids(*a, **kw):
            path = orig(*a, **kw).path
            doc = fitz.open(path)
            pg = doc[0]
            for q in ((980, 200, 1004, 700), (700, 676, 980, 700), (980, 800, 1200, 824)):
                pg.draw_rect(fitz.Rect(*q), color=None, fill=(.3, .3, .3))
            doc.save(path + ".b.pdf")
            doc.close()
            from lib.plan_page import PlanPage
            return PlanPage(path + ".b.pdf", 1)
        with S.mock.patch.dict(F.TYPES, self.TYPES, clear=True), S.mock.patch.object(F, "plan", with_solids):
            res = F.read(F.INSIDE, [], [("W-1", 1080, 400, (992, 430))])
        got = [m for m in res["not_measured"] if m["what"] == "tagged, drawn solid"]
        self.assertEqual([(m["n"], m["tags"]) for m in got], [(2, ["W1"])], res["not_measured"])
        self.assertAlmostEqual(got[0]["lf"], (500 + 280) / 18, delta=0.3)
        self.assertEqual([("solid strip" in u["why"]) for u in res["unattached"]], [True])


class TheGate(unittest.TestCase):

    def test_a_double_wall_runs_on_past_a_wall_that_meets_one_of_its_skins(self):
        def one(pieces, axis="h", kind="chase", ty="2"):
            w = {"axis": axis, "viewport": "PLAN", "pieces": pieces, "cover": [], "status": "typed", "type": ty, "kind": kind}
            t = min(pieces[0][2] - pieces[0][0], pieces[0][3] - pieces[0][1])
            return w, S.wall(100, "typed", ty, t / 1.5, sum(max(q[2] - q[0], q[3] - q[1]) for q in pieces) / 18, pieces=pieces, rect=pieces[0])
        for y0, more, ft in ((109.0, 0.5, 21.0), (90.0, 0.0, 20.5), (112.0, 0.0, 20.5)):     # it ends in the lower skin; runs through; stops short
            (a, ra), (b, rb) = one([[100.0, 100.0, 300.0, 115.0]]), one([[309.0, 100.0, 478.0, 115.0]])
            c, rc = one([[300.0, 109.0 if y0 == 109.0 else y0, 309.0, 300.0]] if y0 != 112.0 else [[300.0, 117.0, 309.0, 300.0]], "v", "partition", "3")
            gate._stems([a, b, c], [ra, rb, rc], lambda r: 1.5)
            self.assertAlmostEqual(ra["payload"]["lf"] + rb["payload"]["lf"], ft, delta=0.02, msg=y0)
            self.assertAlmostEqual(ra["payload"]["lf"] - 200 / 18, more, delta=0.02, msg=y0)

    def test_a_tag_that_gave_a_wall_its_type_names_a_wall(self):
        w = {"axis": "h", "viewport": "PLAN", "pieces": [[100.0, 100.0, 280.0, 109.0]], "cover": [], "status": "typed", "type": "2", "tags": [],
             "tag_beside": ["2", 180.0, 80.0]}
        r = S.wall(100, "typed", "2", 6.0, tags=[])
        for beside in (True, False):
            z = dict(w, **({} if beside else {"tag_beside": None}))
            rows = [copy.deepcopy(r)]
            gate.facts({"walls": [z], "leaders": [{"tag": "2", "x": 180.0, "y": 80.0, "segs": [], "state": "none"}]}, rows, lambda _r: 1.5, _lost)
            self.assertEqual(len(rows), 1 if beside else 2)


def _lost(tag, x, y, why):
    return {"record_type": "wall", "status": "ambiguous", "payload": {"kind": "unattached_tag", "tag": tag, "at": [x, y], "why": why}}


class WhatIsPrinted(unittest.TestCase):

    def test_a_length_to_order_holds_no_opening(self):
        rows = [S.wall(100, "typed", "2", 6.0, 30.0, opening_lf=6.0, windows=[{"lf": 6.0}])]
        ln = next(x for x in TT.wall_lines(rows, [], {}, layer_answers={}).lines if x.unit == "LF" and "Gross" in x.basis)
        self.assertEqual([ln.qty, ln.openings_lf], [36.0, 6.0])
        rows_ = plain.plain(SimpleNamespace(lines=[], refused=[], trades=SimpleNamespace(lines=[ln], totals=[], refused=[]))).rows
        self.assertEqual([(r.what, r.qty) for r in rows_ if "length" in r.what], [("Wall type 2 (length, 6 ft of openings left out)", 30)])

    def layer_row(self, titles, refused=None):
        base = dict(record_type="wall", page_id="p", file_id="f", file_hash="h", page_number=1, sheet_number="A-1", sheet_title="PLAN")
        rows = [dict(base, status="ambiguous", payload={"kind": "unlisted_layer", "track": "filed", "layer": "LIGHT", "paired_lf": 60.0, "n_pieces": 9,
                                                         "viewports": titles, "scale_text": '1/4" = 1\'-0"', "rects": [[100.0, 100.0, 400.0, 109.0]]})]
        if refused:
            rows.append(dict(base, status="refused", payload={"kind": "refused_sheet", "track": "filed", "why": refused}))
        return rows

    def test_a_layer_whose_answer_could_count_no_wall_is_not_asked_about(self):
        for titles, refused, asked in ((["FIRST FLOOR PLAN"], None, True), (["SITE PLAN"], None, False), (["FIRST FLOOR PLAN"], "scale not verified", False),
                                       (["FIRST FLOOR PLAN"], "no wall layer on this sheet", True), (["SITE PLAN - FIRST FLOOR"], None, True)):
            rows = self.layer_row(titles, refused)
            self.assertEqual(bool(lq.layer_units(rows)), asked, titles)
            if not asked:
                t = TT.wall_lines([S.wall(100, "typed", "2", 6.0)] + rows, [], {}, layer_answers={})
                self.assertTrue([x for x in t.refused if "LIGHT" in (x.detail or "") and "not asked whether they are walls" in x.reason], titles)

    def test_the_two_leaves_of_a_tagged_wall_are_no_walls_of_their_own_to_ask_about(self):
        def leaf(y):
            return S.wall(y, "untyped", None, 4.0, 10.0, rect=[280.0, y, 460.0, y + 6.0], pieces=[[280.0, y, 460.0, y + 6.0]])
        main = S.wall(100, "typed", "7", 12.0)
        a, b, alone = leaf(100.0), leaf(112.0), leaf(300.0)
        self.assertEqual({k: v for k, v in wl.leaves([main, a, b, alone]).items()}, {id(a): "7", id(b): "7"})
        self.assertEqual(wl.leaves([a, b, alone]), {})                                      # two walls beside a chase nobody tagged

    def between_rows(self):
        leg = {t: {"title": f"KIND {t}", "thick_in": x} for t, x in (("2", 8.0), ("3", 10.0))}
        a = S.wall(100, "ambiguous", None, 10.0, 20.0, between_types=["2", "3"], type_legends=leg, neighbours=[], why="between walls tagged 2 and 3")
        b = S.wall(100, "typed", "2", 10.0, 5.0, rect=[460.0, 100.0, 550.0, 115.0], pieces=[[460.0, 100.0, 550.0, 115.0]],
                   legend_mismatch=True, legend={"thick_in": 8.0, "thickness_in": 8.0, "sheet": "A-9"})
        return a, b

    def test_a_tagged_piece_of_the_same_wall_is_asked_about_with_it(self):
        a, b = self.between_rows()
        us = [u for u in lq.units([a, b]) if u["kind"] in (lq.BETWEEN_Q, lq.MISMATCH_Q)]
        self.assertEqual([(u["kind"], sorted(u["options"]), round(u["lf"], 1)) for u in us], [(lq.BETWEEN_Q, ["3"], 25.0)])
        far = copy.deepcopy(b)
        far["payload"].update(rect=[460.0, 400.0, 550.0, 415.0], pieces=[[460.0, 400.0, 550.0, 415.0]])
        self.assertEqual(sorted(u["kind"] for u in lq.units([a, far])), sorted([lq.BETWEEN_Q, lq.MISMATCH_Q]))
        u = us[0]
        ans = {u["id"]: lq.make_answer("p", "c", u, "yes", user_id="A", name="Ann", role="admin", now=dt.datetime(2026, 12, 1), choice="3")}
        rd = wt.Read([a, b], ans)
        self.assertEqual([(rd.of(r).type, rd.of(r).why) for r in (a, b)], [("3", ""), ("3", "")])

    def test_an_answer_stays_with_its_wall_when_the_reading_changes(self):
        a, _b = self.between_rows()
        u = next(u for u in lq.units([a]) if u["kind"] == lq.BETWEEN_Q)
        ans = {u["id"]: lq.make_answer("p", "c", u, "yes", user_id="A", name="Ann", role="admin", now=dt.datetime(2026, 12, 1), choice="3")}
        more = S.wall(400, "ambiguous", None, 10.0, 8.0, between_types=["2", "3"], type_legends=a["payload"]["type_legends"], neighbours=[], why="between")
        u2 = next(x for x in lq.units([a, more]) if x["kind"] == lq.BETWEEN_Q)
        self.assertNotEqual(u["id"], u2["id"])
        rd = wt.Read([a, more], ans)
        self.assertEqual([rd.of(r).type for r in (a, more)], ["3", None])                   # the wall nobody was shown is not answered for
        self.assertIn("Ann", repr(lq.person_question(u2, ans, 1, 1)))                       # ... and the screen says what was answered


if __name__ == "__main__":
    unittest.main()
