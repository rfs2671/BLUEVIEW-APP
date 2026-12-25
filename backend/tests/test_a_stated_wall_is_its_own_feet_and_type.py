"""A STATED WALL IS ITS OWN FEET, ITS OWN TYPE AND IS A WALL (2026-12-24; lib.plan_walls, lib.plan_walls_ink,
lib.plan_wall_gate, lib.plan_layer_questions, lib.plan_takeoff_trades), on invented plans.

Printed plans: a partition ends where the outside wall begins, windows or none; furring keeps its tag; a tag stands on a short
piece; the paint may be any colour and a type may have any name. Plans with layers: a type ends at a corner where the wall
goes on thicker; the square of a corner is in a figure; a solid fill cuts no wall; a tag may stand in any outline; a dashed
line beside a wall is not its face; a column is no wall; what is drawn below the cut is named. The gate: the feet of an opening
are the feet of a wall; one type is one answer on every plan; no trade is guessed. Questions: only of some length, only with
types that fit, and a sentence says a thing is asked only when it is.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_every_wall_line_ends_somewhere as E  # noqa: E402
import test_every_wall_row_passes_one_gate as W  # noqa: E402
import test_wall_paint_is_known_by_its_form as F  # noqa: E402
from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_wall_gate as gate  # noqa: E402
from lib import plan_wall_type as wt  # noqa: E402

G, Q, R, L = E.G, E.Q, F.R, E.L


def painted(types, framed, concrete=(), tags=(), colour=None):
    with mock.patch.dict(F.TYPES, types, clear=True), mock.patch.object(F, "YEL", colour or F.YEL):
        return F.rows_of(F.read(framed, list(concrete), tags))


def stated(rows, t):
    rd = wt.Read(rows)
    return round(sum(r["payload"]["lf"] for r in rows if r["payload"].get("kind") == "wall"
                     for s in [rd.of(r)] if s.status == "typed" and not s.why and s.type == t), 2)


def all_said(rows):
    rd = wt.Read(rows)
    return sorted((str(s.type), round(r["payload"]["lf"], 1)) for r in rows if r["payload"].get("kind") == "wall" for s in [rd.of(r)])


class PrintedPlans(unittest.TestCase):
    TYPES = {"P-1": 4.0, "P-2": 6.0, "W-1": 12.0, "S-1": 10.0}

    def test_a_partition_ends_where_the_outside_wall_begins(self):
        # a pier of the outside wall at each end, drawn in one shape with the partition, between windows or running on
        for half in (30, 80, 200):
            sh = [(700 - half, 300), (700 + half, 300), (700 + half, 318), (704.5, 318), (704.5, 600), (700 + half, 600), (700 + half, 618),
                  (700 - half, 618), (700 - half, 600), (695.5, 600), (695.5, 318), (700 - half, 318)]
            rows = painted(self.TYPES, [[sh]] + [[R(400, 700 + 40 * k, 600, 709 + 40 * k)] for k in range(3)], tags=[("P-2", 660, 400, (697, 440))])
            stem = [r for r in rows if r["payload"].get("axis") == "v"]
            self.assertAlmostEqual(stated(stem, "P2"), 282 / 18, delta=0.05, msg=(half, all_said(rows)))

    def test_furring_keeps_its_tag_and_ends_at_the_walls_across(self):
        types = {**self.TYPES, "P-5": 3.0}
        rows = painted(types, F.INSIDE + [[R(420, 165, 1000, 169.5)]], [[R(420, 150, 1000, 165)]], tags=[("P-5", 700, 240, (700, 168))])
        self.assertAlmostEqual(stated(rows, "P5"), 580 / 18, delta=0.05, msg=all_said(rows))
        self.assertEqual(stated(rows, "furring"), 0)

    def test_furring_ends_at_the_face_of_the_wall_across_its_end(self):
        # painted in one colour with the 12" wall across, it runs on to that wall's outer face
        types = {**self.TYPES, "P-5": 3.0}
        for off in (0.0, 1.5):                                    # against the wall it lines, or an inch off it
            x = 425 + off
            shape = [(x, 165), (x + 4.5, 165), (x + 4.5, 347), (580, 347), (580, 365), (x, 365)]
            rows = painted(types, F.INSIDE + [[shape]], [[R(410, 165, 425, 365)]], tags=[("P-5", 480, 250, (x + 2, 250))])
            self.assertAlmostEqual(stated(rows, "P5"), 182 / 18, delta=0.05, msg=(off, all_said(rows)))
            self.assertAlmostEqual(stated(rows, "W1"), (580 - x) / 18, delta=0.05, msg=(off, all_said(rows)))

    def test_furring_that_goes_on_past_a_wall_is_of_its_tag(self):
        types = {**self.TYPES, "P-5": 3.0}
        rows = painted(types, F.INSIDE + [[R(420, 165, 700, 169.5)], [R(709, 165, 1000, 169.5)], [R(700, 165, 709, 330)]],
                       [[R(420, 150, 1000, 165)]], tags=[("P-5", 560, 240, (560, 168))])
        self.assertAlmostEqual(stated(rows, "P5"), (280 + 291) / 18, delta=0.05, msg=all_said(rows))

    def test_a_tag_on_a_piece_under_two_feet_is_its_type(self):
        # an 18" pier with the tag, and the same wall past a window; another 6" type, so its thickness alone names nothing
        types = {**self.TYPES, "P-3": 6.0}
        rows = painted(types, F.INSIDE + [[R(500, 230, 527, 239)], [R(599, 230, 800, 239)]], tags=[("P-2", 513, 180, (513, 234))])
        self.assertAlmostEqual(stated(rows, "P2"), (27 + 201) / 18, delta=0.05, msg=all_said(rows))

    def test_the_paint_may_be_any_colour(self):
        for c in ((255, 240, 150), (190, 215, 240), (200, 230, 200), (245, 200, 200), (225, 205, 240), (250, 215, 170)):
            rows = painted(self.TYPES, F.INSIDE + [[R(500, 250, 700, 259)]], tags=[("P-2", 600, 200, (600, 253))], colour=c)
            self.assertAlmostEqual(stated(rows, "P2"), 300 / 18 * 6 + 200 / 18, delta=0.3, msg=(c, all_said(rows)))

    def test_a_type_may_have_any_name(self):
        for a, b in (("A1", "E2"), ("1", "2"), ("P-1", "P-2")):
            marks = [("", 147, 100 + 60 * k, (147, 89 + 60 * k)) for k in range(3)]            # the legend's marks stand in diamonds
            rows = painted({a: 4.0, b: 6.0, "S-1": 10.0}, F.INSIDE + [[R(500, 250, 700, 259)]], tags=[(b, 600, 200, (600, 253))] + marks)
            self.assertGreaterEqual(stated(rows, b.replace("-", "")), 11.1, (b, all_said(rows)))


class PlansWithLayers(unittest.TestCase):
    LEG = {"1": 4.0, "2": 8.0, "5": 11.5, "6": 10.0, "7": 12.0, "9": 14.0}

    def read(self, dr, words, **kw):
        return E.read(dr, words, legend_tags=dict(self.LEG), legend_thicknesses=sorted(self.LEG.values()), **kw)

    def test_a_type_ends_at_a_corner_where_the_wall_goes_on_thicker(self):
        # a tagged 11 1/2" partition down to a 12" wall across; past it, in the same line, a 12" outside wall with no tag
        dr = [W.seg(L, (600, 200, 600, 362), (617.25, 200, 617.25, 362)),
              W.seg(L, (600, 200, 617.25, 200), (300, 362, 600, 362), (617.25, 362, 930, 362), (300, 380, 600, 380), (618, 380, 930, 380),
                    (600, 380, 600, 800), (618, 380, 618, 800), (600, 800, 618, 800))]
        d, w = G.tag("5", 540, 260, leader_to=(540, 260))
        d = G._draw(d["layer"], *d["items"][:-1], G._seg(550, 260, 606, 260))
        res = self.read(dr + [d], [w])
        self.assertAlmostEqual(E.feet(res, type="5"), 162 / 18, delta=0.05)

    def test_the_square_of_a_corner_with_furring_is_in_a_figure(self):
        # a 10" wall between two 12" walls, 3" furring standing 1" off it: its corner squares are its own
        x0, x1 = 600.0, 615.0
        dr = [W.seg(L, (300, 200, x1, 200), (300, 218, 594, 218), (x1, 200, x1, 700), (x0, 218, x0, 682), (300, 682, 594, 682), (300, 700, x1, 700),
                    (300, 200, 300, 218), (300, 682, 300, 700)),
              W.seg(L, (594, 218, 594, 682), (598.5, 218, 598.5, 682), (598.5, 218, x0, 218), (598.5, 682, x0, 682))]
        d = G._draw(G.TAGS, *G.tag("6", 680, 450, leader_to=(680, 450))[0]["items"][:-1], G._seg(670, 450, 607, 450))
        res = self.read(dr + [d], [("6", 680, 450)])
        self.assertAlmostEqual(E.feet(res, type="6"), 500 / 18, delta=0.05)
        self.assertAlmostEqual(E.feet(res), (2 * 300 + 500 + 464) / 18, delta=0.1)

    def test_a_solid_fill_cuts_no_wall(self):
        # one fill over all the walls: its centre lies in one stretch only
        sh = [(300, 500), (500, 500), (500, 300), (512, 300), (512, 500), (900, 500), (900, 512), (518, 512), (518, 700), (506, 700), (506, 512), (300, 512)]
        fill = dict(G._draw("A-WALL-PATT", *[G._seg(*a, *b) for a, b in zip(sh, sh[1:] + sh[:1])]), filled=True, colour=(150, 150, 150))
        dr = [W.seg(L, (300, 500, 500, 500), (512, 500, 900, 500), (300, 512, 506, 512), (518, 512, 900, 512), (300, 500, 300, 512), (900, 500, 900, 512),
                    (500, 300, 500, 500), (512, 300, 512, 500), (506, 512, 506, 700), (518, 512, 518, 700)), fill]
        d, w = E.tag("2", 400, 440, 400, 506)
        from lib import plan_walls as pw
        with mock.patch.object(pw, "hatch_points", lambda page: [(400.0, 506.0)]):
            res = self.read(dr + [d], [w])
        self.assertAlmostEqual(E.feet(res, type="2"), 600 / 18, delta=0.05)

    def test_a_tag_may_stand_in_any_outline(self):
        import math
        for n in (4, 6, 8, 24):
            c, r = (400.0, 440.0), 11.0
            pts = [(c[0] + r * math.sin(2 * math.pi * k / n), c[1] + r * math.cos(2 * math.pi * k / n)) for k in range(n)]
            d = G._draw(G.TAGS, *[G._seg(*a, *b) for a, b in zip(pts, pts[1:] + pts[:1])], G._seg(400, 451, 400, 506))
            res = self.read([W.seg(L, (300, 500, 900, 500), (300, 512, 900, 512)), d], [("2", *c)])
            self.assertAlmostEqual(E.feet(res, type="2"), 600 / 18, delta=0.05, msg=n)

    def test_a_dashed_line_beside_a_wall_is_not_its_face(self):
        dash = [(x, 494.0, x + 8, 494.0) for x in range(300, 900, 12)]
        res = self.read([W.seg(L, (300, 500, 900, 500), (300, 515, 900, 515)), W.seg(L, *dash)], [])
        self.assertEqual([(round(w["thick_in"], 1), round(w["lf"], 1)) for w in res["walls"]], [(10.0, 33.3)])

    def test_a_window_begins_where_the_wall_beside_it_stops(self):
        # a 12" pier, a 6" wall 20" long going on from it, a 7 ft window, the next pier
        dr = [E.box(300, 500, 360, 518), W.seg(L, (360, 504, 390, 504), (360, 513, 390, 513), (390, 504, 390, 513)), E.box(516, 500, 576, 518),
              W.seg("A-GLAZ", (390, 504, 516, 504), (390, 508, 516, 508), (390, 513, 516, 513))]
        res = self.read(dr, [])
        self.assertAlmostEqual(sum(w["opening_lf"] for w in res["walls"]), 7.0, delta=0.05)

    def test_a_wall_left_out_behind_its_own_mark_is_one_wall(self):
        for text, ok in (("SW4", True), ("HALL", False)):
            res = self.read([W.seg(L, (300, 500, 500, 500), (300, 515, 500, 515), (540, 500, 900, 500), (540, 515, 900, 515))], [(text, 520, 507.5)])
            self.assertAlmostEqual(E.feet(res), (600 if ok else 560) / 18, delta=0.05, msg=text)
            self.assertEqual({w.get("struct_mark") for w in res["walls"]}, {text if ok else None})

    def test_a_partition_drawn_on_a_layer_of_things_below_is_named(self):
        dr = [W.seg(L, (300, 500, 900, 500), (300, 512, 900, 512)),
              W.seg("A-FLOR-BELOW", (400, 700, 460, 700), (400, 706, 460, 706), (514, 700, 560, 700), (514, 706, 560, 706)), W.door(460, 514, y=700.0)]
        res = self.read(dr, [])
        got = [m for m in res["not_measured"] if "below" in m["what"]]
        self.assertEqual([m["n"] for m in got], [2])
        self.assertAlmostEqual(got[0]["lf"], (60 + 46) / 18, delta=0.1)
        self.assertIn("A-FLOR-BELOW", got[0]["why"])


def wall(y, status, ty, thick, lf=10.0, page="p", sheet="A-1", **p):
    return {"record_type": "wall", "status": status, "page_id": page, "file_id": "f", "file_hash": "h", "page_number": 1, "sheet_number": sheet,
            "sheet_title": "PLAN", "payload": dict(
                {"kind": "wall", "track": "filed", "wall_type": ty, "lf": lf, "drawn_lf": lf, "joint_lf": 0.0, "opening_lf": 0.0, "thick_in": thick,
                 "axis": "h", "rect": [100.0, float(y), 100 + lf * 18, y + thick * Q], "pieces": [[100.0, float(y), 100 + lf * 18, y + thick * Q]],
                 "viewport": "PLAN", "tags": [ty] if ty else [], "scale_text": '1/4" = 1\'-0"', "why": "" if ty else "no wall-type tag reaches this wall"}, **p)}


class TheGate(unittest.TestCase):

    def test_an_opening_of_a_wall_is_a_window_or_a_door_drawn_in_it(self):
        # two pieces of one row 30 ft apart: in that gap one 3 ft window, and the stretches of another wall
        def w(pieces, opening):
            return {"axis": "h", "viewport": "PLAN", "pieces": pieces, "cover": [], "status": "typed", "type": "2"}, wall(
                100, "typed", "2", 6.0, sum(q[2] - q[0] for q in pieces) / 18, opening_lf=opening, pieces=pieces)
        a, ra = w([[100.0, 100.0, 280.0, 109.0], [820.0, 100.0, 1000.0, 109.0]], 30.0)
        b, rb = w([[400.0, 100.0, 760.0, 109.0]], 0.0)
        gate._openings([a, b], [ra, rb], [((290.0, 100.0, 344.0, 109.0), "window")], lambda r: 1.5)
        self.assertEqual([ra["payload"]["opening_lf"], ra["payload"]["gap_lf"]], [3.0, 27.0])
        c, rc = w([[100.0, 100.0, 280.0, 109.0], [334.0, 100.0, 1000.0, 109.0]], 3.0)
        gate._openings([c], [rc], [], lambda r: 1.5)
        self.assertEqual(rc["payload"]["opening_lf"], 3.0)                          # an ordinary door's width stays

    def test_a_structural_column_on_the_wall_layer_is_no_wall(self):
        def one(box, **more):
            w = {"axis": "h", "viewport": "PLAN", "pieces": [box], "cover": [], "status": "untyped", "type": None, "tags": [],
                 "rect": box, "leaders": [], **more}
            r = wall(box[1], "untyped", None, (box[3] - box[1]) / 1.5, (box[2] - box[0]) / 18, rect=box, pieces=[box])
            gate.facts({"walls": [w], "columns_drawn": [(500.0, 500.0, 540.0, 522.0)]}, [r], lambda _r: 1.5, lambda *a: {})
            return r
        col = one([499.0, 499.0, 541.0, 523.0])
        self.assertEqual([col["status"], col["payload"]["kind"]], ["not_counted", "not_counted"])
        self.assertIn("column", col["payload"]["why"])
        for box, more in (([460.0, 500.0, 541.0, 522.0], {}), ([500.0, 500.0, 540.0, 522.0], {"tags": ["2"]}),
                          ([500.0, 500.0, 540.0, 509.0], {})):              # a wall inside the box of a bent shear wall
            self.assertEqual(one(box, **more)["status"], "untyped", box)

    def crossed(self, ty, tx, others=()):
        """A leader of tag 5 that crosses X and ends in Y."""
        y = wall(200, "typed", "5", ty, 2.5)
        x = wall(300, "untyped", None, tx, 8.0, rivals=[{"tag": "5", "state": "named", "ends": False, "into": y["payload"]["rect"]}])
        rows = [y, x] + [wall(400 + 100 * k, "typed", "5", t) for k, t in enumerate(others)]
        rows = W.gated(rows, W.entries(**{"5": 10.0}))
        return (y["payload"].get("wall_type"), x["payload"].get("wall_type"))

    def test_a_leader_that_crosses_the_wall_drawn_as_its_type_names_that_wall(self):
        self.assertEqual(self.crossed(12.0, 10.0), (None, "5"))                       # X is the legend's 10", Y is not
        self.assertEqual(self.crossed(10.0, 10.0), ("5", None))                       # the wall it ends in fits: it is that one
        self.assertEqual(self.crossed(12.0, 8.0), ("5", None))                        # neither fits
        self.assertEqual(self.crossed(12.0, 8.0, (8.0, 8.0)), (None, "5"))            # the tag's other walls are drawn 8"
        self.assertEqual(self.crossed(12.0, 8.0, (8.0, 8.0, 12.0)), ("5", None))      # ... or as thick as Y as well

    def printed(self, *walls):
        proof = {"record_type": "wall", "status": "proven", "page_id": "p", "file_id": "f", "file_hash": "h", "page_number": 1, "sheet_number": "A-1",
                 "sheet_title": "PLAN", "payload": {"kind": "oracle_proof", "track": "filed", "legend_types": {"W1": [12.0], "S1": [10.0]}}}
        rows = [proof] + [dict(w, payload=dict(w["payload"], source="unlayered")) for w in walls]
        return gate.check([], rows, track="filed")

    def test_a_plan_with_no_legend_is_read_against_the_sets(self):
        rows = self.printed(wall(100, "typed", "W1", 9.5, page="q"), wall(200, "typed", "W1", 12.0, page="q"))
        self.assertEqual([stated(rows, "W1"), rows[1]["status"]], [10.0, "untyped"])
        self.assertIn("tagged W1, drawn 9.5", rows[1]["payload"]["type_note"])
        self.assertEqual([u["tag"] for u in lq.units(rows) if u["kind"] == lq.MISMATCH_Q], ["W1"])

    def test_what_a_wall_is_built_of_is_said_by_the_set_or_by_nobody(self):
        # (X9 is in no legend, and drawn as concrete on the plan that is painted)
        rows = self.printed(wall(100, "typed", "S1", 10.0, page="q"), wall(200, "typed", "W1", 12.0, page="q"), wall(300, "typed", "X9", 6.0, page="q"),
                            wall(400, "typed", "S1", 10.0, wall_kind="concrete"), wall(500, "typed", "W1", 12.0, wall_kind="partition"),
                            wall(600, "typed", "X9", 6.0, wall_kind="concrete"))
        mats = [TT._materials(r["payload"], None)[0] for r in rows[1:4]]
        self.assertEqual(mats, [["concrete"], ["studs", "gypsum"], ["concrete"]])
        rows = self.printed(wall(100, "typed", "W1", 12.0, page="q"))
        m, _b, why = TT._materials(rows[1]["payload"], None)
        self.assertEqual(m, [])
        self.assertIn("no trade is given", why)

    def test_a_note_and_a_drawing_on_one_sheet_are_one_sheet(self):
        wl = G._mod("lib.plan_wall_legend", "legend_for")
        (e, _p), = W.entries(**{"2": 6.0})
        idx = dict(wl.index([e]))
        for kind, ok in (("note_vs_section", True), ("legend_conflict", False)):
            idx["contradictions"] = [{"tag": "2", "kind": kind}]
            self.assertEqual(wl.legend_for(idx, "2")[0] is not None, ok, kind)


class TheQuestions(unittest.TestCase):

    def between(self, *thick):
        w = wall(100, "ambiguous", None, 10.0, 20.0, between_types=["2", "3"], type_legends={
            t: {"title": f"KIND {t}", "thick_in": x} for t, x in zip(("2", "3"), thick)}, neighbours=[], why="between walls tagged 2 and 3")
        return [u for u in lq.units([w]) if u["kind"] == lq.BETWEEN_Q]

    def test_a_choice_says_what_the_type_is_and_one_that_cannot_be_is_not_offered(self):
        for thick, want in (((6.0, None), ["3"]), ((10.0, 9.75), ["2", "3"]), ((6.0, 5.0), None)):
            us = self.between(*thick)
            self.assertEqual([sorted(u["options"]) for u in us], [want] if want else [], thick)
            for u in us:
                q = lq.person_question(u, {}, 1, 1)
                self.assertTrue(all("KIND" in c["text"] for c in q["choices"]), q["choices"])
                self.assertEqual("type 2 is not offered" in q["help"].lower(), thick == (6.0, None))

    def test_no_question_about_almost_no_wall(self):
        rows = W.gated([wall(100, "untyped", None, 9.0, 3.2), wall(200, "untyped", None, 5.0, 12.0)], W.entries(**{"5": 5.0, "9": 9.0}))
        a = lq.Asked(rows)
        got = lq.asked(rows)["units"]
        self.assertEqual([round(u["thickness_in"]) for u in got], [5])
        self.assertEqual(len(a.left_out), 1)
        self.assertIn("less than 4 ft", a.why_not(next(iter(a.left_out))))
        words = " ".join(f"{l.reason} {l.note}" for l in TT.wall_lines(rows, [], {}, layer_answers={}).refused
                         + TT.wall_lines(rows, [], {}, layer_answers={}).lines)
        self.assertNotIn("with the most feet", words)

    def test_a_sentence_says_asked_only_when_it_is(self):
        s = "its leader crosses one wall and ends in the end of another: which it names is asked"
        self.assertEqual(lq.as_asked(s, "open"), s)
        self.assertNotIn("asked", lq.as_asked(s, ""))
        self.assertIn("(not asked: too short)", lq.as_asked(s, "not asked", "not asked: too short"))
        self.assertIn("answered", lq.as_asked(s, "answered"))
        self.assertEqual(lq.as_asked("no wall-type tag reaches this wall", ""), "no wall-type tag reaches this wall")

    def test_a_loose_tag_nobody_asks_about_is_not_said_to_be_asked(self):
        r = {"record_type": "wall", "status": "ambiguous", "page_id": "p", "file_id": "f", "sheet_number": "A-1", "payload": {
            "kind": "unattached_tag", "track": "filed", "tag": "2", "at": [100, 100],
            "why": "its leader ends in the corner where two walls meet: which it names is asked"}}
        t = TT.wall_lines([wall(100, "typed", "2", 6.0), r], [], {}, layer_answers={})
        got = [x.reason for x in t.refused if "names no wall" in (x.reason or "")]
        self.assertEqual(len(got), 1)
        self.assertNotIn("is asked", got[0])


if __name__ == "__main__":
    unittest.main()
