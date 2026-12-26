"""EVERY WALL ROW PASSES ONE LAST GATE (2026-12-24; lib.plan_wall_gate, lib.plan_walls, lib.plan_walls_unlayered), on
invented plans.

  * a type is stated only when every tag that reaches the wall, its drawn thickness and the legend agree: a tag the legend
    does not define, and a tag of another type that could mean the wall as well, hold its feet, with the reason;
  * no square foot of plan is in two rows, and every tag that is read ends at a wall, in a question or on a named line;
  * the readers behind it: a wall met from both sides, one too short to show its fill, a nib between two doors, a type
    that ends where its fill stops at a line, a leader that ends where one face is missing, a leader with an elbow.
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


def seg(layer, *pts):
    return G._draw(layer, *[G._seg(*p) for p in pts])


def door(g0, g1, y=500.0):
    w = g1 - g0
    return seg("A-DOOR", (g0, y, g0, y - w), (g0, y - w, g1, y))


def strokes(x0, x1, t, step=4.0, y=500.0):
    """A fill of strokes drawn across the wall, `step` inches apart."""
    out, x = [], x0 + step * Q / 2
    while x < x1:
        out.append((x, y, x, y + t * Q))
        x += step * Q
    return seg(L, *out)


def entries(**types):
    wl = G._mod("lib.plan_wall_legend", "Entry")
    pg = {"page_id": "leg", "file_id": "f1", "file_hash": "h1", "file_name": "AR.pdf", "page_number": 9, "sheet_number": "A-500"}
    return [(wl.Entry(tag=k, sheet="A-500", page=9, title="INTERIOR PARTITION", bbox=(0, 0, 1, 1), text=["METAL STUDS"],
                      thick_in=v, thick_from="sum"), pg) for k, v in types.items()]


def gated(rows, found):
    wl = G._mod("lib.plan_wall_legend", "apply")
    rows = wl.apply(found, rows, track="filed")
    try:
        from lib import plan_wall_gate as g
    except ImportError:
        return rows
    return g.check(found, rows, track="filed")


def said(rows):
    """[(type or None, stated, feet)] of every wall row, as every screen reads it."""
    wt = G._mod("lib.plan_wall_type", "Read")
    rd = wt.Read(rows)
    return [(s.type, s.status == "typed" and bool(s.type) and not s.why, r["payload"]["lf"]) for r in rows
            if r["payload"].get("kind") == "wall" for s in [rd.of(r)]]


def stated(rows, t):
    return round(sum(f for ty, ok, f in said(rows) if ok and ty == t), 2)


FOUND = {"1": 4.0, "2": 6.0, "2A": 6.0, "6": 10.0}


class TheGate(unittest.TestCase):

    def test_a_tag_the_legend_does_not_define_is_never_a_stated_type(self):
        d, w = E.tag("2B", 500, 440, 500, 503)
        for _f, res in E.everywhere([E.hb(500, 300, 900, 6.0), d], [w]):
            rows = gated(G._rows(res), entries(**FOUND))
            self.assertEqual(stated(rows, "2B"), 0.0)
            take = G._takeoff(rows)
            self.assertTrue([l for l in take.lines if "2B" in l.item and "not in the legend" in l.item and l.qty == 33.33],
                            [(l.item, l.qty) for l in take.lines])
            # no legend read at all: the tag is all there is, and it stands
            self.assertEqual(stated(gated(G._rows(res), []), "2B"), 33.33)

    def _rows(self, walls, **p):
        return [{"record_type": "wall", "status": st, "page_id": "p", "file_id": "f", "file_hash": "h", "page_number": 1,
                 "sheet_number": "A-1", "sheet_title": "PLAN", "payload": dict(
                     {"kind": "wall", "track": "filed", "wall_type": ty, "lf": 10.0, "drawn_lf": 10.0, "joint_lf": 0.0, "opening_lf": 0.0,
                      "thick_in": t, "axis": "h", "rect": [100, y, 280, y + t * Q], "pieces": [[100, y, 280, y + t * Q]], "viewport": "PLAN",
                      "tags": [ty] if ty else [], "scale_text": '1/4" = 1\'-0"', "why": ""}, **({"rivals": rv} if rv else {}), **p)}
                for y, (st, ty, t, rv) in zip(range(100, 2000, 100), walls)]

    def test_a_tag_that_could_mean_the_wall_as_well_holds_it(self):
        rv = lambda t, s, e=True: [{"tag": t, "state": s, "ends": e}]                      # noqa: E731
        for walls, ok in (
                ([("typed", "2", 6.0, None)], True),
                ([("typed", "2", 6.0, rv("2A", "unattached"))], False),                     # as thick, no other wall for it
                ([("typed", "2", 6.0, rv("1", "unattached"))], True),                       # 1 is 4 inches: it cannot be this
                ([("typed", "2", 6.0, rv("2A", "unattached")), ("untyped", None, 6.0, rv("2A", "unattached"))], True),
                ([("typed", "2", 6.0, rv("2A", "named"))], False),                          # both end in it
                ([("typed", "2", 6.0, rv("1", "named"))], True),
                ([("typed", "2", 6.0, rv("2A", "named", False))], True),                    # it only passes over
                ([("typed", "2", 6.0, rv("2B", "unknown"))], False)):
            rows = gated(self._rows(walls), entries(**FOUND))
            self.assertEqual(stated(rows, "2") > 0, ok, walls)
            if not ok:
                take = G._takeoff(rows)
                self.assertTrue([l for l in take.refused if l.held_tag == "2" and l.held_lf == 10.0 and "tag" in l.held_why], walls)

    def test_no_square_foot_is_in_two_rows(self):
        pw = G._mod("lib.plan_walls", "wall_rows")
        rng = random.Random(3)
        for _ in range(40):
            walls = []
            for i in range(rng.randint(2, 5)):
                x, y, n = rng.randint(100, 300), 100 + rng.randint(0, 8), rng.randint(40, 300)
                ty = rng.choice(["2", None])
                walls.append({"axis": "h", "status": "typed" if ty else "untyped", "type": ty, "tags": [ty] if ty else [], "thick_in": 6.0,
                              "pieces": [[x, y, x + n, y + 9]], "lf": round(n / 18, 2), "drawn_lf": round(n / 18, 2), "joint_lf": 0.0,
                              "opening_lf": 0.0, "viewport": "PLAN"})
            from shapely.geometry import box
            from shapely.ops import unary_union
            area = unary_union([box(*w["pieces"][0]) for w in walls]).area
            res = {"walls": walls, "viewports": [{"title": "PLAN", "scale": '1/4" = 1\'-0"', "bbox": [0, 0, 900, 900]}]}
            rows = pw.wall_rows(res, {"page_id": "p", "sheet_title": "PLAN"}, track="filed")
            got = sum(r["payload"]["lf"] for r in rows if r["payload"]["kind"] == "wall")
            self.assertLessEqual(got, area / 9 / 18 + 0.06 * len(walls))
            self.assertGreaterEqual(got, area / 9 / 18 - 0.06 * len(walls))

    def test_a_tag_that_was_read_is_never_lost(self):
        # its leader ends at lines the reader made no wall of
        pw = G._mod("lib.plan_walls", "wall_rows")
        res = {"walls": [], "unattached": [], "viewports": [], "leaders": [
            {"tag": "2", "x": 200.0, "y": 200.0, "state": "named", "segs": [(200, 210, 200, 260)]}]}
        rows = pw.wall_rows(res, {"page_id": "p", "sheet_title": "PLAN"}, track="filed")
        self.assertEqual([r["payload"].get("tag") for r in rows if r["payload"]["kind"] == "unattached_tag"], ["2"])


class TheReadersBehindIt(unittest.TestCase):

    def test_a_wall_met_from_its_two_sides_a_little_out_of_line_is_one_wall(self):
        for apart in (2.0, 4.0, 6.0, 8.0, 21.0):
            y1, a, b = 509.0, 600.0, 609.0 + apart
            dr = [seg(L, (300, 500, a, 500), (a + 9, 500, 900, 500), (300, y1, b, y1), (b + 9, y1, 900, y1),
                      (a, 300, a, 500), (a + 9, 300, a + 9, 500), (b, y1, b, 700), (b + 9, y1, b + 9, 700))]
            d, w = E.tag("2", 400, 440, 400, 503)
            for _f, res in E.everywhere(dr + [d], [w]):
                self.assertEqual(E.feet(res, type="2"), 33.33, apart)

    def test_two_thick_walls_and_the_short_stretch_between_them(self):
        # each as thick as the wall they meet, with less than its thickness between them: near three thicknesses in all
        for between in (4.0, 9.0, 14.0):
            a, b, t = 600.0, 615.0 + between, 15.0
            dr = [seg(L, (300, 500, a, 500), (a + t, 500, 900, 500), (300, 500 + t, b, 500 + t), (b + t, 500 + t, 900, 500 + t),
                      (a, 300, a, 500), (a + t, 300, a + t, 500), (b, 500 + t, b, 700), (b + t, 500 + t, b + t, 700))]
            d, w = E.tag("6", 400, 440, 400, 503)
            for _f, res in E.everywhere(dr + [d], [w]):
                self.assertEqual(E.feet(res, type="6"), 33.33, between)

    def test_a_stretch_too_short_to_show_its_fill_is_the_wall_it_stands_in_line_with(self):
        for nib in (6.0, 9.0):
            g0, g1 = 700.0, 754.0
            end = g1 + nib
            dr = [seg(L, (300, 500, g0, 500), (300, 509, g0, 509), (g0, 500, g0, 509), (g1, 500, end, 500), (g1, 509, end, 509),
                      (g1, 500, g1, 509), (end, 500, end, 300), (end, 509, end, 700), (end + 15, 300, end + 15, 700)),
                  strokes(300, g0, 6.0), door(g0, g1)]
            d, w = E.tag("2", 400, 440, 400, 503)
            for _f, res in E.everywhere(dr + [d], [w]):
                self.assertAlmostEqual(E.feet(res, type="2"), (g0 - 300 + nib) / 18, delta=0.03, msg=nib)

    def test_a_nib_between_two_doors_is_their_wall(self):
        for nib in (2.5, 3.5):
            a, b = 600.0, 654.0
            c = b + nib * Q
            e = c + 54.0
            dr = [seg(L, (300, 500, a, 500), (300, 512, a, 512), (a, 500, a, 512), (b, 500, c, 500), (b, 512, c, 512), (b, 500, b, 512),
                      (c, 500, c, 512), (e, 500, 1000, 500), (e, 512, 1000, 512), (e, 500, e, 512)), door(a, b), door(c, e)]
            d, w = E.tag("3", 400, 440, 400, 503)
            for _f, res in E.everywhere(dr + [d], [w]):
                ws = [x for x in res["walls"]]
                self.assertEqual({round(x["thick_in"], 1) for x in ws}, {8.0}, nib)
                self.assertAlmostEqual(E.feet(res), (a - 300 + 1000 - e + nib * Q) / 18, delta=0.05)

    def test_a_type_ends_where_its_fill_stops_at_a_line(self):
        # one pair of faces, filled up to a line drawn across it, bare past it; each part has its own tag past a door
        dr = [E.hb(500, 300, 700, 6.0), seg(L, (600, 500, 600, 509)), strokes(300, 600, 6.0),
              E.hb(500, 754, 1000, 6.0), seg(L, (700, 500, 700, 509), (754, 500, 754, 509)), door(700, 754)]
        d1, w1 = E.tag("2", 400, 440, 400, 503)
        d2, w2 = E.tag("2A", 900, 440, 900, 503)
        for _f, res in E.everywhere(dr + [d1, d2], [w1, w2]):
            self.assertLessEqual(E.feet(res, type="2"), 16.7)
            self.assertAlmostEqual(E.feet(res, type="2"), 300 / 18, delta=0.05)

    def test_a_leader_that_ends_where_one_face_is_missing_names_its_wall(self):
        dr = [seg(L, (300, 500, 900, 500), (300, 509, 580, 509), (640, 509, 900, 509))]
        d, w = E.tag("2", 610, 440, 610, 503)
        for _f, res in E.everywhere(dr + [d], [w]):
            self.assertAlmostEqual(E.feet(res, type="2"), (280 + 260) / 18, delta=0.05)
            self.assertFalse(res["unattached"])

    def test_past_a_column_the_reason_names_the_column(self):
        dr = [E.hb(500, 300, 600, 6.0), E.hb(500, 624, 900, 6.0), E.box(600, 490, 624, 519, "S-COLS")]
        d, w = E.tag("2", 400, 440, 400, 503)
        for _f, res in E.everywhere(dr + [d], [w]):
            whys = [x["why"] for x in res["walls"] if x["status"] == "untyped"]
            self.assertTrue(all("a column" in y or "tag" not in y for y in whys) and len(whys) <= 1, whys)
            self.assertTrue(not whys or "past a column" in whys[0], whys)


class ALeaderWithAnElbow(unittest.TestCase):

    def test_it_is_followed_on_a_drawing_with_no_layers(self):
        import test_wall_paint_is_known_by_its_form as F
        from shapely.geometry import box
        un = G._mod("lib.plan_walls_unlayered", "elbow")
        ink = G._mod("lib.plan_walls_ink", "walls_its_leaders_reach")
        ld = (500.0, 311.0, 500.0, 350.0)
        def ends(*ss):
            t = {}
            for s in ss:
                for p in ((round(s[0]), round(s[1])), (round(s[2]), round(s[3]))):
                    t.setdefault(p, []).append(s)
            return t
        turn = (500.0, 350.0, 590.0, 350.0)
        got = un.elbow(ld, ends(ld, turn, (590.0, 350.0, 586.0, 347.0)))               # (an arrowhead turns back)
        self.assertEqual(got, [turn])
        self.assertEqual(un.elbow(ld, ends(ld, turn, (500.0, 350.0, 410.0, 350.0))), [])  # two ways on: not followed
        tag = {"text": "P-2", "x": 500, "y": 300, "box": (489, 289, 511, 311), "leader": ld, "others": [], "elbows": {ld: got}}
        self.assertEqual(ink.walls_its_leaders_reach(tag, [box(588, 200, 597, 600)])[0], [0])
        # ... and never for a leader whose first stroke already ends in a wall
        self.assertEqual(ink.walls_its_leaders_reach(tag, [box(588, 200, 597, 600), box(400, 349, 560, 358)])[0], [1])
        self.assertTrue(F)


class OnPaintedPlans(unittest.TestCase):
    """The same promise on a drawing printed without layers: its walls are fills, its legend stands on the sheet."""

    WALLS = [[[(500, 400), (900, 400), (900, 409), (500, 409)]], [[(500, 600), (900, 600), (900, 609), (500, 609)]]]

    def _read(self, tags, more=(), curve=None, drawing=(330, 60, 1400, 950)):
        import fitz
        import tempfile
        import test_wall_paint_is_known_by_its_form as F
        from lib.plan_page import PlanPage
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as t:
            pass
        kept = []
        real = PlanPage.__init__

        def spy(me, path, n, *a, **kw):
            kept.append(path)
            real(me, path, n, *a, **kw)
        PlanPage.__init__ = spy
        try:
            F.plan(F.INSIDE[:1] + self.WALLS, [], tags=tags)
        finally:
            PlanPage.__init__ = real
        doc = fitz.open(kept[0])
        for p in more:
            doc[0].draw_line(p[:2], p[2:], color=(0, 0, 0), width=0.4)
        if curve:
            doc[0].draw_bezier(*curve, color=(0, 0, 0), width=0.4)
        doc.save(t.name)
        doc.close()
        return F, F.pw.floor_walls(PlanPage(t.name, 1), scale_sheet=F.Sheet(F.VP(drawing)), widest_door_in=36.0)

    def _by_tag(self, res):
        return sorted((round(w["pieces"][0][1]), w["type"]) for w in res["walls"] if w.get("tags"))

    def test_a_leader_with_an_elbow_names_the_wall_it_ends_in(self):
        _F, res = self._read([("P-2", 700, 500, (700, 540))], [(700, 540, 760, 540), (760, 540, 760, 603)])
        self.assertEqual(self._by_tag(res), [(600, "P2")])
        self.assertFalse(res["unattached"])

    def test_a_tag_its_own_sheet_does_not_define_is_never_a_stated_type(self):
        F, res = self._read([("P-9", 700, 500, (700, 603))])
        rows = gated(F.rows_of(res), [])
        self.assertEqual(stated(rows, "P-9") + stated(rows, "P9"), 0.0)
        take = G._takeoff(rows)
        self.assertTrue([l for l in take.lines if "not in the legend" in l.item and abs(l.qty - 400 / 18) < 0.1], [(l.item, l.qty) for l in take.lines])

    def test_a_type_another_sheet_of_the_set_prints_is_not_called_undefined(self):
        # the plan's own legend does not list P-9; the set's wall types sheet does, in a form no entry was read from
        F, res = self._read([("P-9", 700, 500, (700, 603)), ("P-2", 560, 330, (560, 404))])
        plan_, types, other = ({"page_id": i, "page_number": n, "sheet_number": s} for i, n, s in (("1", 1, "A-1"), ("t", 9, "A-9"), ("o", 5, "A-5")))
        words = {"1": ["P-9", "P-2", "P-1", "S-1"], "t": ["P-1", "P-2", "P-9", "S-1", "PARTITION"], "o": ["P-9"]}

        class Pg:
            def __init__(self, p):
                self.words = [(w, 0.0, 0.0) for w in words[p["page_id"]]]
        from lib import plan_wall_gate as g
        for pages, want in (([plan_, types, other], 400 / 18), ([plan_, other], 0.0), ([plan_], 0.0)):
            rows = g.check([], F.rows_of(res), track="filed", pages=pages, open_page=Pg)
            self.assertAlmostEqual(stated(rows, "P9"), want, delta=0.1)
            take = G._takeoff(rows)
            notes = [l.note for l in take.lines if l.item == "Wall type P9"]
            self.assertEqual(any("A-9" in n and "not checked" in n for n in notes), want > 0, notes)

    def test_a_tag_in_the_margin_beside_the_drawing_names_its_wall(self):
        # the drawing's bounds end 10 points past its walls; the tag stands outside them, its leader ends in the wall
        _F, res = self._read([("P-2", 700, 660, (700, 606))], drawing=(330, 60, 910, 619))
        self.assertEqual(self._by_tag(res), [(600, "P2")])

    def test_a_door_leaf_that_starts_at_the_diamond_is_no_leader(self):
        # the tag's own leader ends in the lower wall; a leaf starts at the diamond's other corner, where its swing ends
        leaf = (700, 489, 700, 409)
        _F, res = self._read([("P-2", 700, 500, (700, 603))], [leaf], curve=((700, 489), (656, 489), (620, 453), (620, 409)))
        self.assertEqual(self._by_tag(res), [(600, "P2")])


class OneLookOneQuestion(unittest.TestCase):

    def _wall(self, x0, x1, page=2, t=10.0, types=("2", "3")):
        return {"record_type": "wall", "status": "ambiguous", "page_id": f"p{page}", "file_id": "f", "file_hash": "h", "page_number": page,
                "sheet_number": f"A-{page}", "payload": {"kind": "wall", "track": "filed", "axis": "h", "thick_in": t, "lf": round((x1 - x0) / 18, 2),
                "rect": [x0, 100, x1, 100 + t * Q], "pieces": [[x0, 100, x1, 100 + t * Q]], "between_types": list(types), "tags": [],
                "scale_text": '1/4" = 1\'-0"'}}

    def test_two_walls_between_the_same_types_are_one_question(self):
        lq = G._mod("lib.plan_layer_questions", "between_units", "person_question", "make_answer")
        rows = [self._wall(100, 300), self._wall(500, 760), self._wall(100, 300, t=6.0), self._wall(100, 300, types=("2", "6"), page=3)]
        us = lq.between_units(rows)
        self.assertEqual(sorted(len(u["covers"]) for u in us), [1, 1, 2])
        u = next(u for u in us if len(u["covers"]) == 2)
        self.assertEqual((u["lf"], len(u["tiles"])), (25.55, 2))
        q = lq.person_question(u, {}, 1, 1)
        self.assertIn("2 walls", q["question"])
        self.assertIn("Look at every picture", q["help"])
        from datetime import datetime, timezone
        wt = G._mod("lib.plan_wall_type", "Read")
        a = lq.make_answer("p", "c", u, "yes", user_id="u", name="Ann", role="admin", now=datetime(2026, 12, 24, tzinfo=timezone.utc), choice="3")
        rd = wt.Read(rows, {u["id"]: a})
        self.assertEqual([rd.of(r).type for r in rows[:2]], ["3", "3"])
        self.assertNotEqual(rd.of(rows[2]).status, "typed")

    def test_the_help_of_a_thickness_that_differs_is_plain(self):
        lq = G._mod("lib.plan_layer_questions", "person_question")
        u = {"kind": "legend_mismatch", "id": "x", "key": "MISMATCH:2:10", "track": "filed", "tag": "2", "lf": 5.0, "drawn_in": 10.0, "covers": [],
             "legend": {"sheet": "A-1", "thick_in": 6.125, "thick_from": 'the layers its note lists (the section names the stud with no width, "ROW OF STUD")'},
             "pages": [{"sheet": "A-2", "paired_lf": 5.0}], "geometry_hash": "g"}
        h = lq.person_question(u, {}, 1, 1)["help"]
        self.assertNotIn("section names", h)
        self.assertTrue(all(len(s.split()) <= 24 for s in h.split(". ")), h)


if __name__ == "__main__":
    unittest.main()
