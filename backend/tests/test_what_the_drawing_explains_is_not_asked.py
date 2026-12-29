"""NOBODY IS ASKED "IS THIS A COLUMN?" ABOUT WHAT THE DRAWING ITSELF EXPLAINS (lib.plan_explained, plan_column_proof._settled).

A note symbol (a cloud of curves, a solid dot in it, a leader that ends on the dot) and the end of a hatched wall are settled only where
the drawing carries every part of the evidence AND the architect draws no column there. One part missing, and it is asked as before.
All shapes are invented, at many sizes and angles. Run alone: python -m pytest tests/test_what_the_drawing_explains_is_not_asked.py"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_column_proof as F  # noqa: E402

PPI = 1.125


def ink(items, filled=False):
    pts = [p for it in items for p in it[1:]]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "filled": filled, "colour": (0, 0, 0), "width": 0.5}


def symbol(size=24.0, deg=0.0, lobes=5, bulge=0.55, straight=False, gap=False, dot=True, leader=6.0, beside=0.0, oval=False):
    """(page, box) of an invented note symbol about (500, 400): `lobes` arcs that bulge out by `bulge` of their chord."""
    cx, cy, R, a0 = 500.0, 400.0, size / 2, math.radians(deg)
    on = [(cx + R * math.cos(a0 + 2 * math.pi * k / lobes), cy + 0.8 * R * math.sin(a0 + 2 * math.pi * k / lobes)) for k in range(lobes)]
    out = []
    for k, p in enumerate(on):
        q = on[(k + 1) % lobes]
        m = math.atan2((p[1] + q[1]) / 2 - cy, (p[0] + q[0]) / 2 - cx)
        b = bulge * math.dist(p, q)
        c = lambda z: (z[0] + b * math.cos(m), z[1] + b * math.sin(m))      # noqa: E731
        if gap and k == 0:
            q = (p[0] + (q[0] - p[0]) * .6, p[1] + (q[1] - p[1]) * .6)
        if oval:                                        # the controls lie along the outline: no corner anywhere
            f = 4 / 3 * math.tan(math.pi / lobes / 2)
            t = lambda z, w: (z[0] - w * f * (z[1] - cy) / .8, z[1] + w * f * (z[0] - cx) * .8)      # noqa: E731
            out.append(ink([("c", p, t(p, 1), t(q, -1), q)]))
            continue
        out.append(ink([("l", p, q)] if straight and k == 0 else [("c", p, c(p), c(q), q)]))
    ps = [z for d in out for it in d["items"] for z in ([it[1], it[2]] if it[0] == "l" else _bez(it))]
    box = [min(z[0] for z in ps), min(z[1] for z in ps), max(z[0] for z in ps), max(z[1] for z in ps)]
    r = 0.12 * min(box[2] - box[0], box[3] - box[1])
    if dot:
        ring = [(cx + r * math.cos(t * math.pi / 8), cy + r * math.sin(t * math.pi / 8)) for t in range(17)]
        out.append(ink([("l", a, b) for a, b in zip(ring, ring[1:])], filled=True))
    if leader:
        w = a0 + 0.3
        s = (cx - math.sin(w) * beside * r, cy + math.cos(w) * beside * r)
        out.append(ink([("l", s, (s[0] + math.cos(w) * leader * size, s[1] + math.sin(w) * leader * size))]))
    return NS(drawings=out), box


def _bez(it, n=12):
    return [tuple((1 - t) ** 3 * it[1][i] + 3 * (1 - t) ** 2 * t * it[2][i] + 3 * (1 - t) * t * t * it[3][i] + t ** 3 * it[4][i] for i in (0, 1))
            for t in (k / n for k in range(n + 1))]


class ANoteSymbol(unittest.TestCase):
    def test_a_cloud_with_a_dot_and_a_leader_on_it_is_a_note_symbol_at_every_size_and_angle(self):
        from lib.plan_explained import note_symbol
        for size in (12.0, 20.0, 34.0, 60.0):
            for deg in (0, 17, 45, 90, 133, 210, 301):
                for lobes in (4, 5, 7):
                    with self.subTest(size=size, deg=deg, lobes=lobes):
                        self.assertTrue(note_symbol(*symbol(size, deg, lobes)))

    def test_one_part_missing_and_it_is_not_settled(self):
        from lib.plan_explained import note_symbol
        for why, kw in (("a straight side", {"straight": True}), ("no dot", {"dot": False}), ("no leader", {"leader": 0}), ("the leader passes beside the dot", {"beside": 3.0}),
                        ("a short line on the dot", {"leader": 0.6}), ("a smooth oval has no inward corner", {"oval": True, "lobes": 8}), ("an open outline", {"gap": True})):
            for size in (14.0, 34.0):
                for deg in (0, 45, 133):
                    with self.subTest(why, size=size, deg=deg):
                        self.assertFalse(note_symbol(*symbol(size, deg, **kw)))


def wall(deg=0.0, thick_in=12.0, hatch=45.0, step=4.0, box_in=16.0, long_in=120.0, end=True, divide=None, patch_hatch=None, patch_step=None, patch_thick=None, drop=False, dots=0):
    """(ink, box) of the end of a hatched wall that runs in at `deg` (0, 90, 180 or 270) and stops at (500, 400)."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    to = lambda x, y: (500 + x * c - y * s, 400 + x * s + y * c)      # noqa: E731
    L, t, w = long_in * PPI, thick_in * PPI, box_in * PPI
    H = []

    def fill(x0, x1, y0, y1, ang, st):
        a = math.radians(ang)
        d, n = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
        for k in range(-200, 201):
            o = k * st
            ts = [((v - n[i] * o) / d[i]) for i, v in ((0, x0), (0, x1), (1, y0), (1, y1))]
            lo, hi = max(min(ts[0], ts[1]), min(ts[2], ts[3])), min(max(ts[0], ts[1]), max(ts[2], ts[3]))
            if hi - lo > 1.0:
                p, q = (n[0] * o + d[0] * lo, n[1] * o + d[1] * lo), (n[0] * o + d[0] * hi, n[1] * o + d[1] * hi)
                H.append((*to(*p), *to(*q)))
    if patch_hatch is None and patch_step is None and patch_thick is None:
        fill(-L, 0, -t / 2, t / 2, hatch, step)
    else:
        pt = (patch_thick or thick_in) * PPI
        fill(-L, -w, -t / 2, t / 2, hatch, step)
        fill(-w, 0, -pt / 2, pt / 2, patch_hatch or hatch, patch_step or step)
    if drop:
        mid = to(-w / 2, 0)
        i = min(range(len(H)), key=lambda i: math.dist(((H[i][0] + H[i][2]) / 2, (H[i][1] + H[i][3]) / 2), mid))
        del H[i]
    segs = [(*to(-L, y), *to(0, y)) for y in (-t / 2, t / 2)]
    if end:
        segs.append((*to(0, -t / 2), *to(0, t / 2)))
    if divide is not None:
        segs.append((*to(-w * divide, -t / 2), *to(-w * divide, t / 2)))
    a, b = to(-w, -t / 2 - 1), to(0.5, t / 2 + 1)
    speck = [to(-w * (k + 1) / (dots + 1), 0) for k in range(dots)]
    return {"hatch": H, "segs": segs, "speckle": speck}, [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]


class TheEndOfAHatchedWall(unittest.TestCase):
    def test_a_patch_that_is_only_the_last_piece_of_the_wall_is_settled(self):
        from lib.plan_explained import wall_end
        for deg in (0, 90, 180, 270):
            for thick in (8.0, 12.0, 20.0):
                for hatch in (45.0, 60.0, 120.0):
                    for step in (2.5, 4.0):
                        with self.subTest(deg=deg, thick=thick, hatch=hatch, step=step):
                            i, box = wall(deg, thick, hatch, step, box_in=max(16.0, 1.2 * thick))
                            self.assertTrue(wall_end(i, box, PPI, []))

    def test_what_could_be_a_column_at_the_walls_end_is_not_settled(self):
        from lib.plan_explained import wall_end
        for why, kw in (("a line divides it from the wall", {"divide": 1.0}), ("a line inside it", {"divide": 0.5}), ("concrete dots", {"dots": 6}), ("a hatch line is missing", {"drop": True}),
                        ("hatched the other way", {"patch_hatch": 135.0}), ("hatched closer", {"patch_step": 2.5}), ("thicker than the wall", {"patch_thick": 24.0}), ("nothing ends the band", {"end": False}),
                        ("too short to be a wall", {"long_in": 34.0})):
            for deg in (0, 90, 270):
                with self.subTest(why, deg=deg):
                    i, box = wall(deg, **kw)
                    self.assertFalse(wall_end(i, box, PPI, []))


class TheFloorFinishesWithoutAQuestion(unittest.TestCase):
    rows, S = F.IsThisAColumn.rows[:2], F.IsThisAColumn.S[:2]

    def go(self, *skips, rows=None, answers=None):
        from lib import plan_column_questions as CQ
        rows = self.rows if rows is None else rows
        sr = self.S + [F.track_of((F.PAGE, list(skips), 0.0, 0.0, "S-201"))]
        r = F.build(wall_rows=rows, structure_rows=sr, **({"column_answers": answers} if answers else {}))
        return CQ.questions(rows, sr, {}), [l.qty for l in F.whole_counts(r)]

    @staticmethod
    def seen(x, y, what="note symbol", proven=True, **kw):
        return {**F.skip(x, y, **kw), "what": what, **({"proven": True} if proven else {})}

    def test_a_proven_one_where_the_architect_draws_nothing_is_not_asked_and_the_floor_counts(self):
        for what in ("note symbol", "end of a hatched wall"):
            with self.subTest(what):
                self.assertEqual(self.go(self.seen(700, 800, what)), ([], [2.0]))

    def test_everything_else_is_still_asked(self):
        for why, skips, rows in (("not proven", [self.seen(700, 800, proven=False)], None), ("another thing", [self.seen(700, 800, "concrete outline")], None),
                                 ("the architect draws a column there", [self.seen(700, 800)], self.rows + [F.col_row(700, 800, cid=7)])):
            with self.subTest(why):
                qs, n = self.go(*skips, rows=rows)
                self.assertEqual((len(qs), n), (1, []))

    def test_one_place_short_of_the_proof_keeps_the_question_for_all(self):
        self.assertEqual(len(self.go(self.seen(700, 800), self.seen(703, 801, proven=False))[0]), 1)

    def test_a_persons_yes_stands(self):
        q, = self.go(self.seen(700, 800, proven=False))[0]
        _qs, _n = self.go(self.seen(700, 800), answers=F.answer(q, "yes"))
        r = F.build(wall_rows=self.rows, structure_rows=self.S + [F.track_of((F.PAGE, [self.seen(700, 800)], 0.0, 0.0, "S-201"))], column_answers=F.answer(q, "yes"))
        self.assertIn("Columns, size not measured", [l.item for l in F.count_lines(r)])


if __name__ == "__main__":
    unittest.main()
