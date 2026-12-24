"""WALL PAINT IS KNOWN BY ITS FORM, AND NOTHING DRAWN IS LOST WITHOUT A WORD (2026-12-24; lib.plan_walls_ink,
lib.plan_walls_unlayered), on invented plans printed without layers.

  * the feet read never depend on how many shapes draw the walls: N rectangles, one joined outline, a ring, a cut ring;
  * a wall that gets thinner along its line is cut across: each stretch as thick as it is drawn, face to face;
  * the legend's only type of a thickness is a guess only while no tag on any plan names another of that look;
  * a drawing whose walls cannot be read is refused by name with the feet of its double lines, its tags listed;
  * a concrete body drawn as one shape the reader cannot measure is named with its feet, and its tags say so.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_walls_from_paint as P  # noqa: E402
from lib import plan_walls as pw  # noqa: E402
from lib import plan_walls_ink as ink  # noqa: E402

PPI = 1.5
YEL, GRY = (255, 240, 150), (205, 205, 205)
TYPES = {"P-1": 4.0, "P-2": 6.0, "S-1": 10.0}


class VP:
    def __init__(self, bbox):
        self.drawing_bbox = self.bbox = bbox
        self.verified, self.pt_per_in, self.title, self.scale_text, self.refusal = True, PPI, "PLAN", '1/4" = 1\'-0"', ""


class Sheet:
    def __init__(self, *v):
        self.viewports = list(v)

    def at(self, x, y):
        return next((v for v in self.viewports if v.bbox[0] <= x <= v.bbox[2] and v.bbox[1] <= y <= v.bbox[3]), None)


def plan(framed, concrete, tags=(), sample_paint=True, plan_paint=True, rooms=(), plain=()):
    """A printed sheet: the legend's samples at the left, then the plan. `framed` / `concrete`: lists of shapes, each a list
    of rings [(x, y)...] (even-odd); `plain`: shapes of the concrete's grey with none of its dots. `tags`: (text, x, y, (leader end) or None)."""
    import fitz
    from lib.plan_page import PlanPage
    W, H = 1500, 1000
    doc = fitz.open()
    pg = doc.new_page(width=W, height=H)
    o, T = [], []
    pt = lambda q: f"{q[0]:.3f} {H - q[1]:.3f}"          # noqa: E731

    def line(a, b, w=0.5):
        o.append(f"{w} w 0 G {pt(a)} m {pt(b)} l S")

    def shape(rings, col, paint=True):
        if paint:
            o.append("%.4f %.4f %.4f rg " % tuple(c / 255 for c in col)
                     + " ".join(pt(r[0]) + " m " + " ".join(pt(z) + " l" for z in r[1:]) + " h" for r in rings) + " f*")
        for r in rings:
            for a, b in zip(r, r[1:] + r[:1]):
                line(a, b)

    def dots(rings):
        from shapely.geometry import Point, Polygon
        p = Polygon(rings[0], rings[1:]).buffer(-1.6)
        x0, y0, x1, y1 = p.bounds
        y, k = y0, 0
        while y <= y1:
            x = x0 + (k % 2) * 1.5
            while x <= x1:
                if p.contains(Point(x, y)):
                    line((x, y), (x + .6, y + .5), .3)
                x += 4
            y, k = y + 3, k + 1
    for i, (tag, t) in enumerate(TYPES.items()):
        y, h = 100 + 60 * i, t * PPI
        r = [[(60, y - h / 2), (120, y - h / 2), (120, y + h / 2), (60, y + h / 2)]]
        shape(r, GRY if tag[0] == "S" else YEL, sample_paint)
        if tag[0] == "S":
            dots(r)
        T += [(tag, 143, y + 2.4, 7), (f'{t:g}" 1HR', 190, y + 2.4, 7),
              ("CONCRETE WALL" if tag[0] == "S" else "INTERIOR PARTITION", 165, y + 12, 6)]
    for r in framed:
        shape(r, YEL, plan_paint)
    for r in concrete:
        shape(r, GRY, plan_paint)
        if plan_paint:
            dots(r)
    for r in plain:
        shape(r, GRY)
    for text, x, y, end in tags:
        for a, b in (((x, y - 11), (x + 11, y)), ((x + 11, y), (x, y + 11)), ((x, y + 11), (x - 11, y)), ((x - 11, y), (x, y - 11))):
            line(a, b, .4)
        T.append((text, x - fitz.get_text_length(text, fontsize=7) / 2, y + 2.4, 7))
        line((x, y + 11) if end[1] > y else (x, y - 11), end, .4)
    for x, y, words in rooms:
        T.append((words, x, y, 6))
    x = doc.get_new_xref()
    doc.update_object(x, "<<>>")
    doc.update_stream(x, ("q\n" + "\n".join(o) + "\nQ\n").encode())
    pg.set_contents(x)
    for t, tx, ty, fs in T:
        pg.insert_text((tx, ty), t, fontsize=fs)
    f = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    f.close()
    doc.save(f.name)
    doc.close()
    return PlanPage(f.name, 1)


def read(*a, **kw):
    return pw.floor_walls(plan(*a, **kw), scale_sheet=Sheet(VP((330, 60, 1400, 950))), widest_door_in=36.0)


def R(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def rows_of(res):
    return pw.wall_rows(res, dict(project_id="p", company_id="c", file_id="f", file_hash="h", file_name="x", page_id="1",
                                  page_number=1, sheet_number="A-1", sheet_title="FIRST FLOOR PLAN", discipline="A"), track="filed")


INSIDE = [[R(600, 400 + 40 * k, 900, 409 + 40 * k)] for k in range(6)]          # six 6" partitions, 16.67 ft each


class TheFeetNeverDependOnHowManyShapesDrawThem(unittest.TestCase):

    def test_n_concrete_walls_from_one(self):
        for n in range(0, 7):
            conc = [[R(420, 100 + 40 * k, 420 + 180 + 18 * k, 115 + 40 * k)] for k in range(n)]
            res = read(INSIDE, conc)
            got = round(sum(w["lf"] for w in res["walls"] if w.get("kind") == "concrete"), 1)
            self.assertAlmostEqual(got, sum((180 + 18 * k) / 18 for k in range(n)), delta=0.2, msg=n)

    def test_four_walls_a_ring_and_a_cut_ring(self):
        a, b = R(450, 200, 1000, 800), R(465, 215, 985, 785)
        four = [[R(450, 200, 1000, 215)], [R(450, 785, 1000, 800)], [R(450, 215, 465, 785)], [R(985, 215, 1000, 785)]]
        cut = [(450, 200), (1000, 200), (1000, 800), (450, 800), (450, 500), (465, 500), (465, 785), (985, 785), (985, 215),
               (465, 215), (465, 499.9), (450, 499.9)]
        feet = {name: round(sum(w["lf"] for w in read(INSIDE, conc)["walls"] if w.get("kind") == "concrete"), 1)
                for name, conc in (("four", four), ("ring", [[a, b]]), ("cut ring", [[cut]]))}
        want = (2 * 550 + 2 * 570) / 18
        for name, got in feet.items():
            self.assertAlmostEqual(got, want, delta=0.4, msg=(name, feet))

    def test_a_body_is_a_wall_by_its_form(self):
        from shapely.geometry import Polygon
        ring = Polygon(R(0, 0, 500, 500), [R(15, 15, 485, 485)])
        for poly, want in ((ring, True), (Polygon(R(0, 0, 200, 9)), True), (Polygon(R(0, 0, 30, 30)), False),
                           (Polygon(R(0, 0, 300, 200)), False), (Polygon(R(0, 0, 200, 0.9)), False)):
            self.assertEqual(ink.has_wall_form([poly], PPI, 16.0), want, poly.bounds)


class AWallIsAsThickAsItIsDrawnThere(unittest.TestCase):

    def test_a_wall_that_gets_thinner_is_two_lengths_not_a_strip(self):
        for a, b in ((6.0, 4.0), (4.0, 6.0)):
            y0 = 300
            step = [(500, y0), (900, y0), (900, y0 + b * PPI), (700, y0 + b * PPI), (700, y0 + a * PPI), (500, y0 + a * PPI)]
            res = read(INSIDE + [[step]], [])
            got = sorted((round(w["thick_in"], 1), round(w["lf"], 1)) for w in res["walls"] if w["pieces"][0][1] < 350)
            self.assertEqual(got, sorted([(a, 11.1), (b, 11.1)]))

    def test_the_feet_of_a_stepped_wall_are_its_length_whatever_the_steps(self):
        import random
        rng = random.Random(5)
        for _ in range(60):
            xs = [500.0]
            ts = []
            for _k in range(rng.randint(2, 4)):
                t = rng.choice([x for x in (4.0, 6.0, 8.0, 10.0) if not ts or x != ts[-1]])
                ts.append(t)
                xs.append(xs[-1] + t * PPI * rng.uniform(1.5, 9))
            low = [p for k, t in enumerate(ts) for p in ((xs[k], 300 + t * PPI), (xs[k + 1], 300 + t * PPI))]
            from shapely.geometry import Polygon
            _th, rs = ink.cut_rectangles(Polygon([(xs[0], 300), (xs[-1], 300)] + low[::-1]))
            self.assertEqual(sorted(round((r[4] - r[2]) / PPI, 1) for r in rs), sorted(ts))
            self.assertAlmostEqual(sum(r[3] - r[1] for r in rs), xs[-1] - xs[0], delta=0.5)


class ALooksOnlyTypeIsAGuessUntilATagNamesAnother(unittest.TestCase):

    def test_two_tagged_types_of_one_look_leave_the_rest_not_chosen(self):
        for other in (None, "P-9"):
            tags = [("P-2", 700, 370, (700, 404))] + ([(other, 760, 370, (760, 444))] if other else [])
            far = [R(1000, 400, 1200, 409)]
            walls = [INSIDE[0], INSIDE[1], INSIDE[5], [far[0]]]
            res = read(walls, [], tags)
            got = [w for w in res["walls"] if w["pieces"][0][0] > 950]
            self.assertEqual(len(got), 1)
            if other is None:
                self.assertEqual((got[0]["status"], got[0]["type"]), ("typed", "P2"))
            else:
                p = next(r["payload"] for r in rows_of(res) if r["payload"].get("rect", [0])[0] > 950 and r["payload"]["kind"] == "wall")
                self.assertEqual((got[0]["status"], got[0]["type"]), ("untyped", None))
                self.assertEqual(sorted(o["tag"] for o in p["type_options"]), ["P2", "P9"])

    def test_the_guess_is_off_on_every_floor(self):
        def w(typ, by, t=6.0):
            return dict(status="typed", type=typ, type_by=by, kind="partition", thick_in=t, pieces=[[0, 0, 90, 9]], lf=5.0,
                        paint_look=["partition", False, []], type_options=[{"tag": "P2", "says": "x"}])
        a, b = [w("P2", "legend"), w("P1", "legend", 4.0)], [w("P9", "tag"), w("P2", "tag")]
        self.assertEqual(len(ink.guess_among_the_tagged([a, b])), 1)
        self.assertEqual([(x["status"], x["type"]) for x in a + b],
                         [("untyped", None), ("typed", "P1"), ("typed", "P9"), ("typed", "P2")])
        self.assertEqual(ink.guess_among_the_tagged([[w("P2", "legend")], [w("P2", "tag")]]), [])

    def test_a_tag_on_the_line_across_a_door_ranks_above_the_look(self):
        def w(x0, x1, typ, by):
            return dict(P.ink._row("partition", 0.0, [(x0, x1, 400.0, 409.0)], PPI, "PLAN", 6.0), status="typed", type=typ,
                        type_by=by, proof_by=ink.PROOF_BY, stub=False)
        a, b = w(400, 700, "P3", "tag"), w(750, 900, "P2", "legend")
        ink.infer_same_line([a, b], PPI)
        self.assertEqual((b["type"], b["type_by"]), ("P3", "same line"))


class ADrawingThatCannotBeReadSaysSo(unittest.TestCase):

    def test_plain_double_lines_are_refused_by_name_with_their_feet(self):
        walls = [[R(450, 200, 900, 209)], [R(450, 600, 900, 609)]]
        res = read(walls, [], [("P-2", 700, 150, (700, 204))], sample_paint=False, plan_paint=False)
        self.assertEqual(res["walls"], [])
        rs = [r for r in rows_of(res) if r["payload"]["kind"] == "refused_viewport"]
        self.assertEqual(len(rs), 1)
        self.assertIn("unfilled double lines", rs[0]["payload"]["why"])
        self.assertAlmostEqual(rs[0]["payload"]["lf"], 50.0, delta=0.5)
        self.assertEqual(rs[0]["payload"]["tags_in_it"], ["P2"])

    def test_an_empty_drawing_is_refused_by_name_too(self):
        res = read([], [], sample_paint=False, plan_paint=False)
        self.assertEqual([r["payload"]["kind"] for r in rows_of(res)], ["refused_viewport"])

    def test_concrete_drawn_as_one_ring_is_named_and_its_tag_says_so(self):
        ring = [R(450, 200, 1000, 800), R(465, 215, 985, 785)]
        res = read(INSIDE, [ring], [("S-1", 700, 150, (700, 208))], sample_paint=False)
        m = [x for x in res.get("not_measured") or [] if x["what"] == "concrete, not measured"]
        self.assertEqual(len(m), 1)
        self.assertAlmostEqual(m[0]["lf"], (2 * 550 + 2 * 570) / 18, delta=1.5)
        why = [u["why"] for u in res["unattached"] if u["text"] == "S1"]
        self.assertTrue(why and why[0].startswith("the wall it reaches is a concrete body"), why)


if __name__ == "__main__":
    unittest.main()
