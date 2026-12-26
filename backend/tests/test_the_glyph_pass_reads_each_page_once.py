"""THE GLYPH PASS READS A PAGE'S INK ONCE, AND ASKS EACH QUESTION OF IT ONCE (speed, outputs unchanged).

Baily took 3155 s on prod (2026-12-20). Measured on the replay, the stages' time was mostly the same
work done again:

  * every stage opened its own PlanPage and parsed the page's 890,000 paths through pdfium again
    (floors, areas, walls, stairs, voids, openings, stacks, model3d: ten parses of each plan);
  * plan_tag_symbols._ring_symbols compared every end of every piece near a word with every end of
    every other piece (300 million distance calls), twice a plan;
  * plan_voids._diagonal walked all 380,000 segments of the sheet, running a regex on each one's
    layer, for each of the ~680 diagonals it was asked about.

Each fix must leave every stored row as it was. These tests pin that the answer is the same and that
the work is not done again. (The whole-pass proof - stored rows of every stage byte-identical, main
against this branch, on Baily and 588 Boyland - is in the PR.)
"""
from __future__ import annotations

import math
import os
import random
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from tests.test_plan_page_frame import make_pdf  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]


class DrawingsAreParsedOncePerPass(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.pdf = Path(self.tmp) / "t.pdf"
        make_pdf(self.pdf, (0, 0, 600, 400))
        self.cache = Path(self.tmp) / "cache"
        self.cache.mkdir()

    def _page(self, **kw):
        from lib.plan_page import PlanPage
        return PlanPage(str(self.pdf), 1, **kw)

    def test_a_second_page_of_the_same_file_does_not_parse_again_and_reads_an_equal_list(self):
        first = self._page(cache_dir=str(self.cache))
        fresh = self._page().drawings                        # no cache: the parse, as it always was
        got = first.drawings
        self.assertEqual(got, fresh)
        self.assertTrue(list(self.cache.glob("*.pkl")), "the parse was not kept")
        second = self._page(cache_dir=str(self.cache))
        with mock.patch("lib.plan_page.PlanPage._read_drawings", side_effect=AssertionError("parsed again")):
            again = second.drawings
        self.assertEqual(again, fresh)
        # same types all the way down (a tuple stays a tuple, a float a float)
        self.assertEqual(repr(again), repr(fresh))

    def test_each_page_gets_its_own_list_so_no_stage_can_change_what_another_reads(self):
        a, b = self._page(cache_dir=str(self.cache)), self._page(cache_dir=str(self.cache))
        da, db = a.drawings, b.drawings
        self.assertIsNot(da, db)
        self.assertIsNot(da[0], db[0])
        before = repr(db)
        da[0]["layer"] = "CHANGED"
        da[0]["items"].clear()
        self.assertEqual(repr(self._page(cache_dir=str(self.cache)).drawings), before)

    def test_a_pdf_that_changed_is_parsed_again(self):
        self._page(cache_dir=str(self.cache)).drawings
        make_pdf(self.pdf, (0, 0, 700, 500), words=[("ZZ", 100, 100), ("YY", 200, 200)])
        os.utime(self.pdf, (1, 1))
        fresh = self._page().drawings
        got = self._page(cache_dir=str(self.cache)).drawings
        self.assertEqual(got, fresh)

    def test_an_unreadable_cache_file_is_parsed_again(self):
        self._page(cache_dir=str(self.cache)).drawings
        for f in self.cache.glob("*.pkl"):
            f.write_bytes(b"not a pickle")
        self.assertEqual(self._page(cache_dir=str(self.cache)).drawings, self._page().drawings)

    def test_the_cache_is_bounded(self):
        with mock.patch.dict(os.environ, {"PLAN_DRAWINGS_CACHE_MB": "0"}):
            self._page(cache_dir=str(self.cache)).drawings
        self.assertEqual(list(self.cache.glob("*.pkl")), [])

    def test_no_cache_dir_writes_nothing(self):
        self._page().drawings
        self.assertEqual(list(Path(self.tmp).glob("**/*.pkl")), [])

    def test_the_pass_hands_every_page_its_scratch_directory(self):
        src = (BACKEND / "server.py").read_text(encoding="utf8")
        src = src[src.index("async def _plan_glyph_pass"):]
        m = re.search(r"def look_at\(page\):(?:(?!\n        def ).)*?\n            pg = PlanPage\(([^\n]*)\)\n(?:(?!\n        def ).)*?\n            return pg\n", src, re.S)
        self.assertIsNotNone(m)
        self.assertIn("cache_dir=tmp", m.group(1))
        self.assertRegex(src[m.end():], r"\A\s+def open_page\(page\):(?s:.*?)return look_at\(page\)")


def _piece(rng, cx, cy, n_ends, spread):
    ends = [(cx + rng.uniform(-spread, spread), cy + rng.uniform(-spread, spread)) for _ in range(n_ends)]
    xs, ys = [e[0] for e in ends], [e[1] for e in ends]
    return {"r": (min(xs), min(ys), max(xs), max(ys)), "ends": ends, "pts": ends, "n": len(ends) // 2}


from lib import plan_tag_symbols as T  # noqa: E402


def _old_ring_symbols(drawings, words) -> List[Dict[str, Any]]:
    """Symbols drawn as several dark pieces whose ends meet: the connected
    pieces around a label word, when together they enclose the word's whole
    box with a margin and are tag-sized. The class comes from the convex hull
    of the pieces. A glyph outline never encloses a word; a dimension line
    does not close."""
    allw = list(words)
    words = [wb for wb in words if wb[0] and len(wb[0]) <= T.MAX_TEXT and
             (any(c.isdigit() for c in wb[0]) or (len(wb[0]) <= 2 and wb[0].isalpha()))]
    if not words:
        return []
    seen_boxes: set = set()
    grid: Dict[Tuple[int, int], List[int]] = {}
    pieces: List[Dict[str, Any]] = []
    for d in drawings:
        r = d.get("rect")
        if not r or not T._is_dark(d.get("colour")):
            continue
        w, h = r[2] - r[0], r[3] - r[1]
        if max(w, h) > T.MAX_SYMBOL_PT or max(w, h) < 1.5:
            continue
        ends, pts = [], []
        for it in d["items"]:
            if it[0] == "l":
                ends += [it[1], it[2]]
                pts += [it[1], it[2]]
            elif it[0] == "c":
                ends += [it[1], it[4]]
                pts += [it[1], it[4]]
        if not ends:
            continue
        k = len(pieces)
        pieces.append({"r": r, "ends": ends, "pts": pts, "n": len(d["items"])})
        for ix in range(int(r[0] // 20), int(r[2] // 20) + 1):
            for iy in range(int(r[1] // 20), int(r[3] // 20) + 1):
                grid.setdefault((ix, iy), []).append(k)
    out: List[Dict[str, Any]] = []
    for wb in words:
        x0, y0, x1, y1 = wb[1], wb[2], wb[3], wb[4]
        near = set()
        for ix in range(int((x0 - 16) // 20), int((x1 + 16) // 20) + 1):
            for iy in range(int((y0 - 16) // 20), int((y1 + 16) // 20) + 1):
                near.update(grid.get((ix, iy), ()))
        near = [k for k in near if pieces[k]["r"][0] <= x1 + 16 and pieces[k]["r"][2] >= x0 - 16
                and pieces[k]["r"][1] <= y1 + 16 and pieces[k]["r"][3] >= y0 - 16]
        parent = {k: k for k in near}

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        for i, a in enumerate(near):
            for b in near[i + 1:]:
                if find(a) != find(b) and any(math.dist(p, q) <= 0.5 for p in pieces[a]["ends"]
                                              for q in pieces[b]["ends"]):
                    parent[find(a)] = find(b)
        comps: Dict[int, List[int]] = {}
        for k in near:
            comps.setdefault(find(k), []).append(k)
        for ks in comps.values():
            if len(ks) < 2:
                continue
            # a lone line with a loose end (a dimension tick, a leader) is not
            # part of the ring: left in, it stretches the outline and a
            # rounded box reads as a hexagon
            def _loose(k):
                pc = pieces[k]
                if pc["n"] != 1:
                    return False
                return any(not any(math.dist(e, f) <= 0.5 for j in ks if j != k
                                   for f in pieces[j]["ends"]) for e in pc["ends"])
            ks = [k for k in ks if not _loose(k)]
            if len(ks) < 2:
                continue
            rs = [pieces[k]["r"] for k in ks]
            bx = (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))
            w, h = bx[2] - bx[0], bx[3] - bx[1]
            if not (T.MIN_SYMBOL_PT <= max(w, h) <= T.MAX_SYMBOL_PT and min(w, h) >= 3.0):
                continue
            # a word's box is its font extent: judge the box by its width and its centre
            if x1 - x0 >= y1 - y0:
                fits = bx[0] + 1.0 <= x0 and x1 <= bx[2] - 1.0 and bx[1] + 1.0 <= (y0 + y1) / 2 <= bx[3] - 1.0
            else:                                           # a label turned a quarter
                fits = bx[1] + 1.0 <= y0 and y1 <= bx[3] - 1.0 and bx[0] + 1.0 <= (x0 + x1) / 2 <= bx[2] - 1.0
            if not fits:
                continue
            hull = T._hull([p for k in ks for p in pieces[k]["pts"]])
            if len(hull) < 4:
                continue
            shape = T.shape_of([("l", hull[i], hull[(i + 1) % len(hull)]) for i in range(len(hull))], bx)
            if shape is None:
                continue
            key = tuple(round(v) for v in bx)
            if key in seen_boxes:
                break
            seen_boxes.add(key)
            # every word inside the ring is its label ("S" and "36" are one tag)
            inside = [w2 for w2 in allw if bx[0] - 0.5 <= (w2[1] + w2[3]) / 2 <= bx[2] + 0.5
                      and bx[1] - 0.5 <= (w2[2] + w2[4]) / 2 <= bx[3] + 0.5]
            text = T._join(inside)
            if not text or len(text) > T.MAX_TEXT or not any(c.isdigit() for c in text):
                break
            out.append({"text": text, "x": (bx[0] + bx[2]) / 2, "y": (bx[1] + bx[3]) / 2,
                        "box": tuple(bx), "shape": shape, "table": False})
            break
    return out


def _scene(rng, n_tags, clutter):
    """Drawings (dark pieces: rounded tags drawn as 8 lines, plus scribbles whose ends sit near one
    another) and the words inside the tags."""
    d, words = [], []

    def line(p, q, colour=(0, 0, 0)):
        return {"items": [("l", p, q)], "rect": (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])),
                "colour": colour, "layer": ""}
    for t in range(n_tags):
        x0, y0 = 40.0 + 60 * (t % 8), 40.0 + 40 * (t // 8)
        x1, y1 = x0 + rng.choice([26.0, 30.0]), y0 + 16.0
        gap = rng.choice([0.0, 0.0, 0.3, 0.49, 0.51, 2.0])
        d += [line((x0 + 4, y0), (x1 - 4, y0)), line((x1, y0 + 4), (x1, y1 - 4)),
              line((x1 - 4, y1), (x0 + 4, y1)), line((x0, y1 - 4), (x0, y0 + 4)),
              line((x1 - 4 + gap, y0), (x1, y0 + 4)), line((x1, y1 - 4), (x1 - 4, y1)),
              line((x0 + 4, y1), (x0, y1 - 4)), line((x0, y0 + 4), (x0 + 4, y0))]
        words.append((str(rng.randint(1, 99)), x0 + 6, y0 + 3, x1 - 6, y1 - 3, "ltr"))
    for _ in range(clutter):
        c = (rng.uniform(30, 520), rng.uniform(30, 300))
        pts = [(c[0] + rng.uniform(-9, 9), c[1] + rng.uniform(-9, 9)) for _ in range(rng.randint(2, 6))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        d.append({"items": [("l", pts[i], pts[i + 1]) for i in range(len(pts) - 1)],
                  "rect": (min(xs), min(ys), max(xs), max(ys)), "colour": (10, 10, 10), "layer": ""})
        if rng.random() < 0.4:
            q = (pts[-1][0] + rng.choice([0.0, 0.4, 0.5, 0.6]), pts[-1][1])
            d.append({"items": [("l", pts[-1], q)], "rect": (min(pts[-1][0], q[0]), pts[-1][1], max(pts[-1][0], q[0]), pts[-1][1]),
                      "colour": (10, 10, 10), "layer": ""})
    return d, words


class RingSymbolsAreTheSameJoinedByCellNotByPair(unittest.TestCase):
    def test_the_symbols_are_the_ones_the_all_pairs_reading_gave(self):
        rng = random.Random(5)
        found = 0
        for trial in range(40):
            d, words = _scene(rng, rng.randint(1, 20), rng.randint(0, 60))
            got = T._ring_symbols(d, words)
            self.assertEqual(got, _old_ring_symbols(d, words), trial)
            found += len(got)
        self.assertGreater(found, 20, "the scenes must contain symbols for this to mean anything")

    def test_a_crowd_of_pieces_near_a_word_is_not_compared_end_by_end(self):
        """60 polylines of 30 ends laid over one another round one word (a dense plan): the all-pairs
        test made ~6 million distance calls; the cells make a few hundred thousand."""
        rng = random.Random(3)
        d = []
        for _ in range(60):
            pts = [(100 + rng.uniform(-9, 9), 100 + rng.uniform(-9, 9)) for _ in range(30)]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            d.append({"items": [("l", pts[i], pts[i + 1]) for i in range(29)],
                      "rect": (min(xs), min(ys), max(xs), max(ys)), "colour": (0, 0, 0), "layer": ""})
        words = [("7", 96.0, 98.0, 104.0, 102.0, "ltr")]
        calls = {"n": 0}
        real = math.dist

        def counting(p, q):
            calls["n"] += 1
            return real(p, q)
        with mock.patch.object(T.math, "dist", counting):
            got = T._ring_symbols(d, words)
        self.assertEqual(got, _old_ring_symbols(d, words))
        self.assertLess(calls["n"], 1_000_000)

    def test_a_non_finite_end_touches_nothing_and_breaks_nothing(self):
        nan, inf = float("nan"), float("inf")
        pieces = {0: {"ends": [(nan, 0.0), (0.0, 0.0)]}, 1: {"ends": [(inf, 0.0), (0.2, 0.0)]}, 2: {"ends": [(9.0, 9.0)]}}
        cells = T._end_index(pieces, [0, 1, 2])
        self.assertEqual(T._touching(cells, (0.0, 0.0)), {0, 1})
        self.assertEqual(T._touching(cells, (nan, 0.0)), set())
        self.assertEqual(T._touching(cells, (inf, 0.0)), set())
        self.assertEqual(T._touching(cells, (0.75, 0.0)), set())
        self.assertEqual(T._touching(cells, (9.5, 9.0)), {2})
        self.assertEqual(T._touching(cells, (9.5000001, 9.0)), set())

    def test_a_rounded_tag_drawn_as_eight_pieces_is_still_a_symbol(self):
        d, words = _scene(random.Random(1), 1, 0)
        for dd in d:
            pass
        got = T._ring_symbols(d, words)
        self.assertEqual([s["text"] for s in got], [words[0][0]])


def _old_diagonal(att, a, b, tol, layer_ok):
    """lib.plan_voids._diagonal as it was on main 0c92f9b7."""
    (ax, ay), (bx, by) = a, b
    L = float(np.hypot(bx - ax, by - ay))
    ux, uy = (bx - ax) / L, (by - ay) / L
    cov = np.zeros(400, bool)
    for (sx, sy, ex, ey), layer in att:
        if not layer_ok(layer):
            continue
        if abs((sx - ax) * uy - (sy - ay) * ux) > tol or abs((ex - ax) * uy - (ey - ay) * ux) > tol:
            continue
        t1, t2 = sorted((((sx - ax) * ux + (sy - ay) * uy) / L, ((ex - ax) * ux + (ey - ay) * uy) / L))
        if t2 < 0 or t1 > 1:
            continue
        cov[max(int(t1 * 400), 0):min(int(np.ceil(t2 * 400)), 400)] = True
    if not cov.any():
        return 0.0, L
    idx = np.nonzero(cov)[0]
    return float(cov.mean()), max(idx[0] / 400 * L, (1 - (idx[-1] + 1) / 400) * L)


class AVoidDiagonalIsReadFromArraysNotWalked(unittest.TestCase):
    def _sheet(self, rng, n):
        layers = ["XR|A-BELOW", "XR|A-WALL", "", None, "A-OPEN", "A-ABOVE"]
        att = []
        for _ in range(n):
            if rng.random() < 0.3:         # lies on the diagonal (0,0)-(90,60), or near it
                t0, t1 = sorted((rng.uniform(-0.1, 1.1), rng.uniform(-0.1, 1.1)))
                jit = rng.choice([0.0, 0.0, 0.4, 2.5])
                seg = (90 * t0, 60 * t0 + jit, 90 * t1, 60 * t1 + rng.choice([0.0, jit]))
            else:
                seg = tuple(rng.uniform(-20, 120) for _ in range(4))
            att.append((seg, rng.choice(layers)))
        return att

    def test_the_answer_is_the_loops_answer_on_random_sheets(self):
        from lib import plan_voids as V
        rng = random.Random(11)
        rules = [lambda l: True, lambda l: bool(V.MARK_LAYER.search(l or "")), lambda l: l == "A-ABOVE"]
        for trial in range(60):
            att = self._sheet(rng, rng.randint(0, 400))
            a = (np.float64(rng.uniform(-3, 3)), np.float64(rng.uniform(-3, 3)))
            b = (np.float64(90 + rng.uniform(-3, 3)), np.float64(60 + rng.uniform(-3, 3)))
            tol = rng.choice([0.5, 1.2, 3.0])
            arr = V._Att(att)
            for ok in rules:
                self.assertEqual(V._diagonal(arr, a, b, tol, ok), _old_diagonal(att, a, b, tol, ok), trial)
                self.assertEqual(V._diagonal(att, a, b, tol, ok), _old_diagonal(att, a, b, tol, ok), trial)

    def test_the_layer_rule_is_asked_once_per_layer_not_once_per_segment(self):
        from lib import plan_voids as V
        att = [((i, 0.0, i + 1.0, 0.0), "L%d" % (i % 3)) for i in range(5000)]
        asked = []

        def ok(layer):
            asked.append(layer)
            return True
        V._diagonal(V._Att(att), (0.0, 0.0), (90.0, 60.0), 1.0, ok)
        self.assertLessEqual(len(asked), 3)


class TheRegistrationSearchesVoteOnSeveralThreadsAndAddUpTheSame(unittest.TestCase):
    """peak_census, offset_census and _coarse_peak vote one chunk of a sheet's corners at a time (100+
    chunks of numpy work). Dealt to threads and summed, the integers are the same."""

    def _corners(self, seed, n=700):
        rng = np.random.default_rng(seed)
        A = rng.uniform(0, 900, (n, 2))
        shift = np.array([37.3, -12.9])
        B = np.vstack([A[:500] + shift + rng.normal(0, 0.15, (500, 2)), rng.uniform(0, 900, (300, 2))])
        return A, B

    def _both(self, fn, A, B, **kw):
        with mock.patch.dict(os.environ, {"PLAN_REG_THREADS": "1"}):
            one = fn(A, B, **kw)
        with mock.patch.dict(os.environ, {"PLAN_REG_THREADS": "6"}):
            many = fn(A, B, **kw)
        return one, many

    def test_the_census_peaks_are_the_same(self):
        from lib import plan_sheet as PS
        for seed in (1, 2):
            A, B = self._corners(seed)
            one, many = self._both(PS.peak_census, A, B, span_pt=120.0)
            self.assertEqual(one, many)
            one, many = self._both(PS.offset_census, A, B, span_pt=120.0)
            self.assertEqual(one, many)

    def test_the_best_translation_is_the_same(self):
        from lib import plan_sheet as PS
        A, B = self._corners(5)
        one, many = self._both(PS.best_translation, A, B, span_pt=120.0)
        self.assertEqual(one[0], many[0])
        self.assertTrue(np.array_equal(one[3], many[3]))

    def test_the_chunks_really_are_dealt_to_threads(self):
        import threading
        from lib import plan_sheet as PS
        seen = set()

        def tally(votes, s):
            seen.add(threading.get_ident())
            time.sleep(0.02)
            votes[s] += 1
        with mock.patch.dict(os.environ, {"PLAN_REG_THREADS": "4"}):
            votes = PS._tally_chunks(range(40), tally, 40)
        self.assertEqual(list(votes), [1] * 40)
        self.assertGreater(len(seen), 1)

    def test_a_worker_error_reaches_the_caller(self):
        from lib import plan_sheet as PS

        def tally(votes, s):
            raise ValueError("boom")
        with mock.patch.dict(os.environ, {"PLAN_REG_THREADS": "3"}):
            with self.assertRaises(ValueError):
                PS._tally_chunks(range(9), tally, 4)


if __name__ == "__main__":
    unittest.main()
