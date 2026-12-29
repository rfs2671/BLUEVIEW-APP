"""A HATCHED BAND IS NAMED BY THE DRAWINGS WHERE THEY NAME IT, AND ASKED ONCE A STYLE WHERE THEY DO NOT (lib.plan_hatch_meaning).

An engineer hatches, on the plan of a floor, the wall that stands under its slab. The structural plan of the floor below draws that wall solid
at the same place, and the legend prints the hatching with its words. All shapes are invented, at many sizes and angles.
Run alone: python -m pytest tests/test_a_hatching_says_what_it_is.py"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_clash_concrete_rules import REG, stack  # noqa: E402

I = 1.125
S2, S3 = {"page_id": "s2", "sheet_number": "S-201.00"}, {"page_id": "s3", "sheet_number": "S-202.00"}
A2, A3 = {"page_id": "a2", "sheet_number": "A-102", "sheet_title": "SECOND FLOOR PLAN"}, {"page_id": "a3", "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}
PAGES = [dict(A2, track="t"), dict(A3, track="t"), {"page_id": "s2", "sheet_number": "S-201", "sheet_title": "2ND FLOOR FRAMING PLAN", "track": "t"},
         {"page_id": "s3", "sheet_number": "S-202", "sheet_title": "3RD FLOOR FRAMING PLAN", "track": "t"},
         {"page_id": "p3", "sheet_number": "P-103", "sheet_title": "THIRD FLOOR PLUMBING PLAN", "track": "t"}]
LAID = dict(REG, dx=30.0, dy=-20.0, rotation=0)
DASHED, SOLID = "diagonal hatching with dashed edges", "diagonal hatching with solid edges"
COLUMNS = [(150, 150), (400, 150), (650, 150), (150, 600), (400, 600), (650, 600), (900, 380)]


def bar(cx, cy, long_in, thick_in, deg=0.0):
    """A straight piece of wall about (cx, cy), in points at I points an inch."""
    a, b = long_in * I / 2, thick_in * I / 2
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[cx + x * c - y * s, cy + x * s + y * c] for x, y in ((-a, -b), (a, -b), (a, b), (-a, b))]


def row(element, poly, level, s, a, drawn_as="at_level"):
    from lib import plan_structural as S
    return {"record_type": "structure", "track": "t", "level": level, "element": element, "tag": None, "polygon_s": poly, "polygon_a": S.to_arch(poly, LAID),
            "attrs": {"material": "concrete", "drawn_as": drawn_as}, "s_sheet": dict(s), "a_sheet": dict(a), "registration": dict(LAID), "placement": "placed"}


def columns(level, s, a, at=(0.0, 0.0)):
    return [row("column", bar(x + at[0], y + at[1], 20, 20), level, s, a) for x, y in COLUMNS]


def area(poly, style=DASHED, tone="grey", step=5.0):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    e = sorted(math.dist(poly[i], poly[i + 1]) / I for i in (0, 1))
    return {"box": [min(xs), min(ys), max(xs), max(ys)], "size_in": [round(e[1]), round(e[0])], "poly": poly, "pieces": 40, "style": style, "tone": tone, "step_pt": step}


def pair(areas, level="FLOOR_3", s=S3, a=A3):
    return {"track": "t", "s_sheet": dict(s), "a_sheet": dict(a), "levels": [level], "registration": dict(LAID), "areas": areas, "ppi": I, "members": [], "refused": None}


def settle(below, areas, at=(0.0, 0.0), **kw):
    """The floor below draws `below` [(element, outline)]; this floor hatches `areas`. `at`: how far this sheet's drawing stands from the other's."""
    from lib import plan_hatch_meaning as H
    rows = columns("FLOOR_2", S2, A2) + [row(el, p, "FLOOR_2", S2, A2) for el, p in below] + columns("FLOOR_3", S3, A3, at)
    return H.settle(rows, [pair(areas)], **kw)


def told(answer, areas):
    from lib import plan_hatch_meaning as H
    return {H.style_id("t", areas[0]): {"answer": answer, "answered_by_name": "Site person"}}


class OneBandIsOneQuestion(unittest.TestCase):
    def styles(self, *areas):
        from lib import plan_hatch_meaning as H
        return len(H.questions(settle([], list(areas))))

    def test_the_pieces_of_one_band_are_one_style_and_another_band_is_not(self):
        for deg in (0.0, 5.3, 37.0, 90.0):
            c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
            at = lambda x, y, w: bar(500 + x * c - y * s, 400 + x * s + y * c, w, 12, deg)      # noqa: E731
            with self.subTest(deg=deg):
                self.assertEqual(self.styles(area(at(0, 0, 120), step=5.5), area(at(180, 0, 40), step=2.5)), 1)
                self.assertEqual(self.styles(area(at(0, 0, 120), step=5.5), area(at(180, 90, 40), step=2.5)), 2)      # beside it, not in line
                self.assertEqual(self.styles(area(at(0, 0, 120), step=5.5), area(at(180, 0, 40), step=2.5, tone="black")), 2)


class TheSheetBelowNamesIt(unittest.TestCase):
    def test_a_dashed_hatched_band_on_a_wall_of_the_floor_below_is_that_wall(self):
        for deg in (0, 5, 30, 90, 117):
            for long_in, thick in ((60, 8), (200, 12), (430, 16)):
                with self.subTest(deg=deg, long_in=long_in, thick=thick):
                    g = settle([("shear_wall", bar(500, 380, long_in, thick, deg))], [area(bar(500.6, 379.5, long_in - 1, thick, deg))])
                    self.assertEqual([(r["element"], r["level"], r["attrs"]["drawn_as"], r["attrs"]["material"]) for r in g["rows"]],
                                     [("shear_wall", "FLOOR_3", "below", "concrete")])
                    self.assertEqual((g["open"], g["skips"][0]["areas"]), ([], []))
                    self.assertAlmostEqual(g["rows"][0]["polygon_a"][0][0], g["rows"][0]["polygon_s"][0][0] - 30.0, places=1)
                    self.assertIn("S-201", g["rows"][0]["structure_note"])

    def test_a_column_size_patch_on_a_column_below_is_that_column(self):
        for w, h in ((12, 30), (20, 30), (24, 24)):
            with self.subTest(w=w):
                g = settle([("column", bar(520, 300, h, w))], [area(bar(520, 300, h, w))])
                self.assertEqual([(r["element"], r["attrs"]["drawn_as"]) for r in g["rows"]], [("column", "below")])

    def test_a_wall_with_columns_in_its_line_is_one_band(self):
        g = settle([("shear_wall", bar(420, 380, 120, 12)), ("column", bar(500, 380, 22, 24)), ("shear_wall", bar(580, 380, 120, 12))], [area(bar(500, 380, 262, 12))])
        self.assertEqual(len(g["rows"]), 1)

    def test_the_two_sheets_may_stand_a_little_apart(self):
        g = settle([("shear_wall", bar(500, 380, 200, 12))], [area(bar(506, 383, 200, 12))], at=(6.0, 3.0))
        self.assertEqual(len(g["rows"]), 1)

    def test_what_does_not_lie_on_it_is_not_named(self):
        wall = ("shear_wall", bar(500, 380, 200, 12))
        for why, below, band, at in (
                ("beside it", [wall], bar(500, 380 + 12 * I, 200, 12), (0, 0)),
                ("thicker", [wall], bar(500, 380, 200, 20), (0, 0)),
                ("crossing it", [wall], bar(500, 380, 200, 12, 90), (0, 0)),
                ("a wall under half of it only", [wall], bar(500 + 100 * I, 380, 400, 12), (0, 0)),
                ("three columns in a row and no wall", [("column", bar(500 + d, 380, 24, 12)) for d in (-90, 0, 90)], bar(500, 380, 200, 12), (0, 0)),
                ("nothing below", [], bar(500, 380, 200, 12), (0, 0)),
                ("the sheets stand 40 points apart and nobody says so", [wall], bar(500, 380, 200, 12), (40, 0))):
            with self.subTest(why):
                g = settle(below, [area(band)], at=at)
                self.assertEqual((g["rows"], len(g["open"])), ([], 1))

    def test_solid_edges_are_not_a_wall_below_by_place_alone(self):
        g = settle([("shear_wall", bar(500, 380, 200, 12))], [area(bar(500, 380, 200, 12), SOLID)])
        self.assertEqual((g["rows"], len(g["open"])), ([], 1))

    def test_a_floor_missing_between_the_two_proves_nothing(self):
        from lib import plan_hatch_meaning as H
        wall = bar(500, 380, 200, 12)
        rows = columns("FLOOR_2", S2, A2) + [row("shear_wall", wall, "FLOOR_2", S2, A2)] + columns("FLOOR_5", S3, A3)
        self.assertEqual(len(H.settle(rows, [pair([area(wall)], "FLOOR_5")])["open"]), 1)

    def test_what_is_itself_only_below_on_that_sheet_proves_nothing(self):
        from lib import plan_hatch_meaning as H
        wall = bar(500, 380, 200, 12)
        rows = columns("FLOOR_2", S2, A2) + [row("shear_wall", wall, "FLOOR_2", S2, A2, "below")] + columns("FLOOR_3", S3, A3)
        self.assertEqual(len(H.settle(rows, [pair([area(wall)])])["open"]), 1)


class TheListSaysIt(unittest.TestCase):
    """The product's own comparison: the pipe through the band is a finding, not a place to look at on site."""

    def go(self, below, areas, answers=None):
        from lib import plan_clash_run as R
        rows = columns("FLOOR_2", S2, A2) + [row("shear_wall", p, "FLOOR_2", S2, A2) for p in below] + columns("FLOOR_3", S3, A3)
        pipe = stack(470, 400, 2.0, a=A3)
        job = {"structure": rows, "plumbing": [pipe], "pages": PAGES, "sleeves": [], "scales": {"a2": I, "a3": I}, "sleeve_sheets": [], "redraw": [],
               "facts": {}, "floor_tracks": {}, "pair_refusals": [], "doors": [], "hatch_answers": answers or {}}
        return R.gated(job, [pair(areas)])

    @staticmethod
    def found(res):
        return [f["kind"] for f in [*res["flags"], *res["within_tolerance"], *res["inconsistencies"]]]

    @staticmethod
    def asked_on_site(res):
        return [n for n in res["not_checked"] if n.get("crosses")]

    def test_a_pipe_through_a_wall_the_sheet_below_draws_is_checked(self):
        wall = bar(500, 380, 200, 12)
        res = self.go([wall], [area(wall)])
        self.assertEqual((len(self.found(res)), self.asked_on_site(res)), (1, []))
        self.assertNotIn("hatch_questions", res["summary"])

    def test_what_nobody_names_stays_and_is_one_question(self):
        areas = [area(bar(500, 380, 200, 12)), area(bar(300, 500, 100, 12)), area(bar(700, 250, 90, 12), SOLID)]
        res = self.go([], areas)
        self.assertEqual((self.found(res), len(self.asked_on_site(res))), ([], 1))
        on = self.asked_on_site(res)[0]["crop"]["drawn_on"]
        self.assertEqual((on["page_id"], on["sheet"]), ("s3", "S-202"))
        qs = res["summary"]["hatch_questions"]
        self.assertEqual([(q["style"], q["count"], q["crossed"]) for q in qs], [(DASHED + "|grey|usual", 2, 1), (SOLID + "|grey|usual", 1, 0)])
        self.assertEqual(qs[0]["question"], "What does this hatching mean on the structural drawings?")
        self.assertEqual([a["label"] for a in qs[0]["answers"]], ["Concrete wall below", "Concrete wall on this floor", "Not concrete", "Not sure"])
        self.assertTrue(all(p["page_id"] == "s3" for p in qs[0]["places"]))

    def test_a_line_of_the_list_says_which_questions_cover_all_of_it(self):
        areas = [area(bar(500, 380, 200, 12)), area(bar(300, 500, 100, 12)), area(bar(300, 700, 100, 12), tone="dark"), area(bar(700, 250, 90, 12), SOLID)]
        res = self.go([], areas)
        asked = {q["id"]: q["style"] for q in res["summary"]["hatch_questions"]}
        got = {n["fill_style"]: sorted(asked[i] for i in n["hatch_questions"]) for n in res["not_checked"] if n.get("fill_style")}
        self.assertEqual(got, {DASHED: [DASHED + "|dark|usual", DASHED + "|grey|usual"], SOLID: [SOLID + "|grey|usual"]})

    def test_a_line_with_something_no_question_asks_about_is_not_covered(self):
        odd = area(bar(300, 500, 100, 12))
        odd["poly"] = odd["poly"] + [[290.0, 495.0]]                       # no straight band: nobody is asked what it is
        res = self.go([], [area(bar(500, 380, 200, 12)), odd])
        self.assertEqual({str(n.get("hatch_questions")) for n in res["not_checked"] if n.get("fill_style")}, {"None"})

    def test_the_screen_gets_it(self):
        from lib import plan_clash as C
        self.assertEqual(C._unread_view({"what": "x", "fill_style": DASHED, "hatch_questions": ["hatch_1"]})["hatch_questions"], ["hatch_1"])
        self.assertNotIn("hatch_questions", C._unread_view({"what": "x", "fill_style": DASHED}))

    def test_an_answer_goes_for_every_place_of_the_style_and_for_no_other(self):
        areas = [area(bar(500, 380, 200, 12)), area(bar(300, 500, 100, 12)), area(bar(700, 250, 90, 12), SOLID)]
        for answer, drawn in (("below", "below"), ("here", "at_level")):
            res = self.go([], areas, told(answer, areas))
            self.assertEqual((len(self.found(res)), self.asked_on_site(res)), (1, []), answer)
            self.assertEqual([q["style"] for q in res["summary"]["hatch_questions"]], [SOLID + "|grey|usual"])
            g = settle([], areas, answers=told(answer, areas))
            self.assertEqual([r["attrs"]["drawn_as"] for r in g["rows"]], [drawn] * 2)
            self.assertIn("Site person", g["rows"][0]["structure_note"])

    def test_not_concrete_takes_the_place_off_and_not_sure_leaves_it(self):
        areas = [area(bar(500, 380, 200, 12))]
        off = self.go([], areas, told("not", areas))
        self.assertEqual((self.found(off), self.asked_on_site(off)), ([], []))
        left = self.go([], areas, told("not_sure", areas))
        self.assertEqual((self.found(left), len(self.asked_on_site(left)), len(left["summary"]["hatch_questions"])), ([], 1, 1))

    def test_the_sheet_below_stands_over_an_answer(self):
        wall = bar(500, 380, 200, 12)
        self.assertEqual(len(self.found(self.go([wall], [area(wall)], told("not", [area(wall)])))), 1)

    def test_another_tone_or_another_spacing_is_another_question(self):
        from lib import plan_hatch_meaning as H
        g = settle([], [area(bar(500, 380, 200, 12)), area(bar(300, 500, 100, 12), tone="black"), area(bar(700, 250, 90, 12), step=2.0)])
        self.assertEqual(len(H.questions(g)), 3)


def swatch(x, y, w, h, deg=45.0, step=5.0, dashed=True, grey=150.0, words=""):
    """A legend's sample at (x, y): hatch lines inside a box with broken or whole edges, and its words to the right."""
    out, c, s = [], math.cos(math.radians(deg)), math.sin(math.radians(deg))
    n = int((w + h) / step) + 2
    for i in range(-n, n + 1):
        px, py = x + w / 2 - s * step * i, y + h / 2 + c * step * i
        ts = sorted(t for t in ([(b - px) / c for b in (x, x + w)] if abs(c) > 1e-6 else []) + ([(b - py) / s for b in (y, y + h)] if abs(s) > 1e-6 else [])
                    if x - .01 <= px + t * c <= x + w + .01 and y - .01 <= py + t * s <= y + h + .01)
        if len(ts) >= 2 and ts[-1] - ts[0] > 1.0:
            out.append({"items": [("l", (px + ts[0] * c, py + ts[0] * s), (px + ts[-1] * c, py + ts[-1] * s))], "filled": False, "colour": (grey,) * 3, "width": 0.15})
    for a, b in (((x, y), (x + w, y)), ((x + w, y), (x + w, y + h)), ((x + w, y + h), (x, y + h)), ((x, y + h), (x, y))):
        L = math.dist(a, b)
        at = lambda t: (a[0] + (b[0] - a[0]) * t / L, a[1] + (b[1] - a[1]) * t / L)      # noqa: E731
        for t in ([0.0] if not dashed else [6.0 * k for k in range(int(L / 6.0) + 1)]):
            out.append({"items": [("l", at(t), at(L if not dashed else min(L, t + 3.5)))], "filled": False, "colour": (0,) * 3, "width": 0.5})
    return out, [(t, x + w + 15 + 32 * i, y + h / 2) for i, t in enumerate(words.split())]


def legend_page(*samples):
    dr, wo = [], []
    for a in samples:
        d, w = a
        dr += d
        wo += w
    for d in dr:
        xs, ys = [q[0] for it in d["items"] for q in it[1:3]], [q[1] for it in d["items"] for q in it[1:3]]
        d["rect"] = (min(xs), min(ys), max(xs), max(ys))
    return NS(drawings=dr, words=wo, width=1000.0, height=800.0, too_dense=False)


class TheLegendNamesIt(unittest.TestCase):
    LEGEND = {"page_id": "n", "sheet_number": "S-102.00", "sheet_title": "GENERAL NOTES AND LEGEND", "track": "t", "discipline": "S"}

    def legend(self, page, areas):
        from lib import plan_hatch_meaning as H
        g = settle([], areas)
        return g, H.legend_of(g, [self.LEGEND], lambda p: page, read=lambda *a, **k: None)

    def test_only_known_words_name_a_hatching(self):
        from lib import plan_hatch_meaning as H
        for text, means in (("INDICATES WALL BELOW", "below"), ("Indicates concrete column below", "below"), ("INDICATESWALLBELOW", "below"), ("SHEAR WALL", "here"),
                            ("INDICATES CONCRETE WALL", "here"), ("CONCRETE WALL UNDER SLAB", "below"), ("INDICATES WALL", None), ("WALL BELOW TO BE REMOVED", None),
                            ("INDICATES CMU WALL BELOW", None), ("INDICATES BEARING STUD WALL BELOW", None), ("CONCRETE SLAB", None), ("NO WALL BELOW", None), ("", None)):
            with self.subTest(text):
                self.assertEqual(H.legend_means(text), means)

    def test_the_swatch_with_the_same_look_gives_its_words(self):
        areas = [area(bar(500, 380, 200, 12))]
        for w, h, deg in ((60, 14, 45), (90, 12, 135), (40, 20, 60)):
            with self.subTest(w=w, deg=deg):
                g, said = self.legend(legend_page(swatch(200, 100, w, h, deg, words="INDICATES WALL BELOW"),
                                                  swatch(200, 300, w, h, deg, dashed=False, words="INDICATES EXISTING FILL")), areas)
                self.assertEqual([(v["says"], v["sheet"]) for v in said.values()], [("below", "S-102")])
                self.assertEqual([r["attrs"]["drawn_as"] for r in settle([], areas, legend=said)["rows"]], ["below"])

    def test_words_not_understood_or_two_meanings_name_nothing_and_the_swatch_is_still_shown(self):
        from lib import plan_hatch_meaning as H
        areas = [area(bar(500, 380, 200, 12))]
        for page in (legend_page(swatch(200, 100, 60, 14, words="INDICATES MASONRY PIER BELOW")),
                     legend_page(swatch(200, 100, 60, 14, words="INDICATES WALL BELOW"), swatch(200, 300, 60, 14, words="INDICATES CONCRETE WALL"))):
            g, said = self.legend(page, areas)
            self.assertEqual([v["says"] for v in said.values()], [None])
            self.assertEqual(len(settle([], areas, legend=said)["open"]), 1)
            self.assertEqual(H.questions(g, legend=said)[0]["legend"]["page_id"], "n")

    def test_another_look_is_not_this_hatching(self):
        for kw in ({"tone": "black"}, {"step": 2.0}, {"step": 9.0}, {"style": SOLID}):      # (9 points is still "usual": it is not this sample's 5)
            with self.subTest(**kw):
                _g, said = self.legend(legend_page(swatch(200, 100, 60, 14, words="INDICATES WALL BELOW")), [area(bar(500, 380, 200, 12), **kw)])
                self.assertEqual(said, {})


class ThePictureShowsTheEngineersSheet(unittest.TestCase):
    def test_the_same_place_is_cut_from_the_structural_sheet_and_put_first(self):
        from PIL import Image
        from lib import plan_clash_concrete as X
        crop = {"page_id": "a3", "sheet": "A-103", "box": [530.0, 300.0, 730.0, 400.0], "tint": [bar(600, 350, 90, 12)], "marks": [[600, 350, 4]],
                "drawn_on": {"page_id": "s3", "sheet": "S-202", "dx": 30.0, "dy": -20.0, "ratio": None, "rotation": None}}
        on = X.drawn_on(crop)
        self.assertEqual((on["page_id"], [round(v, 3) for v in on["box"]]), ("s3", [560.0, 280.0, 760.0, 380.0]))
        self.assertEqual([round(v, 3) for v in on["marks"][0]], [630.0, 330.0, 4.0])
        self.assertIsNone(X.drawn_on({k: v for k, v in crop.items() if k != "drawn_on"}))
        two = X.one_picture([(Image.new("RGB", (400, 200), (255, 0, 0)), "S-202"), (Image.new("RGB", (400, 200), (0, 0, 255)), "A-103")])
        self.assertEqual(two.width, 400)
        self.assertEqual((two.getpixel((200, 150)), two.getpixel((200, two.height - 20))), ((255, 0, 0), (0, 0, 255)))


class TheAnswerIsKeptAndStaleOnesAreRefused(unittest.TestCase):
    def test_the_hash_moves_with_the_answer_and_with_the_places(self):
        from lib import plan_hatch_meaning as H
        areas = [area(bar(500, 380, 200, 12))]
        q, = H.questions(settle([], areas))
        more, = H.questions(settle([], areas + [area(bar(300, 500, 100, 12))]))
        self.assertEqual(q["id"], more["id"])
        self.assertNotEqual(H.evidence_hash(q, {}), H.evidence_hash(more, {}))
        doc = dict(H.make_answer("p", "c", q, "below", user_id="u", name="Site person", role="pm", now=None), rev=1)
        self.assertNotEqual(H.evidence_hash(q, {}), H.evidence_hash(q, {q["id"]: doc}))
        self.assertEqual(H.person_question(q, {q["id"]: doc})["answer"], "below")

    def test_the_answers_are_registered(self):
        from lib import plan_answers, plan_hatch_meaning as H
        self.assertIn(H.COLLECTION, plan_answers.ANSWER_COLLECTIONS)


if __name__ == "__main__":
    unittest.main()
