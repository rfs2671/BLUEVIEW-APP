"""The glyph pass's "stacks" stage took 2354 s on Baily (39 min, 2026-12-16).
It spent that time on work it had already done:

  * the OCR read of an image it had already read: every tag with the same
    strokes composes to the same PNG in each of the RENDERINGS, and every
    note with the same strokes to the same image - one engine call each;
  * a scan of every segment or stroke of the sheet, in Python, for every tag
    (strokes x tags, segments x tags) to ask a question a coordinate
    comparison answers for nearly all of them;
  * registering each plumbing plan to its architectural plan: the offset
    search put one KD query per corner to each of 231,361 offsets, 820 s of
    the 2337 s, to find the one offset the answer is (the best peak);
  * the TEXT of two pages (31 s each) parsed to feed register_offset, which
    reads their corners and nothing else;
  * the text of a page parsed again by every stage that opens it (the pass
    opens the same sheet through a new PlanPage in each).

None of it may change a row: the votes still count every tag, and each
prefilter is only a NECESSARY condition - the exact test still decides - so
this file checks both halves: the work is not repeated, and what is kept is
what a scan of everything keeps (the original code, written out below).

WRITTEN TO FAIL ON A TREE WITHOUT THE CHANGE: the counts are asserted.
"""
from __future__ import annotations

import math
import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from tests.test_a_stack_is_the_pipe_its_tag_points_at import (  # noqa: E402
    _Page, _circle, _line, _poly, _sheet_with_one_stack, _tag, _width)
from lib import plan_stacks as PS  # noqa: E402


def _reader(calls):
    """A deterministic reader: V above, 3 below, whatever it is shown."""
    def read(png):
        calls.append(png)
        w = _width(png)
        return [(0.2 * w, 10, "V", 0.9), (0.55 * w, 10, "3", 0.9)]
    return read


class TheSameImageIsReadOnce(unittest.TestCase):

    def test_two_tags_with_the_same_strokes_cost_one_set_of_reads(self):
        a = PS.locate(_Page(_tag(300, 300)))["tags"]
        b = PS.locate(_Page(_tag(900, 700)))["tags"]
        calls = []
        PS.read_tags(a + b, _reader(calls))
        self.assertEqual(len(calls), len(PS.RENDERINGS),
                         "each rendering of the one glyph pair is read once, not once per tag")
        self.assertEqual([t["id"] for t in a + b], ["V-3", "V-3"])

    def test_every_tag_still_votes(self):
        """The shared read is not a shared vote: a tag whose own strokes differ
        keeps its own tally, and the pooled tally counts every instance."""
        a = PS.locate(_Page(_tag(300, 300)))["tags"]
        b = PS.locate(_Page(_tag(900, 700)))["tags"]
        PS.read_tags(a + b, _reader([]))
        # four renderings x two tags pooled for the one digit glyph and the one letter
        self.assertIn("V x8 of 8 renderings", a[0]["read_why"])
        self.assertIn("3 x8 of 8 renderings", a[0]["read_why"])
        self.assertEqual(a[0]["read_why"], b[0]["read_why"])

    def test_a_note_read_twice_is_read_once(self):
        polys = [_poly([(0, 0), (4, 0), (4, 8)], "P-TEXT")]
        pl = [p for d in polys for it in d["items"] for p in (it[1], it[2])]
        calls = []
        one = PS.read_note([pl], _reader(calls))
        two = PS.read_note([pl], _reader(calls))
        self.assertEqual(one, two)
        # a reader is memoized per call to read_note unless the caller shares one
        shared = PS.memo_reader(_reader(calls))
        calls.clear()
        PS.read_note([pl], shared)
        PS.read_note([pl], shared)
        self.assertEqual(len(calls), 1)

    def test_the_pass_shares_one_memo_between_tags_and_notes(self):
        page, _pc = _sheet_with_one_stack()
        p = {"sheet_number": "P-209.00", "sheet_title": "SANITARY & STORM PLAN",
             "page_id": "p209", "file_name": "PL.pdf", "page_number": 1}
        calls = []
        got = PS.run_stacks([("filed", [p])], lambda pg: page, reader=_reader(calls), place=False)
        (row,) = [r for r in got["rows"] if r.get("record_type") == "stack"]
        self.assertEqual(row["tag_id"], "V-3")
        self.assertEqual(len(calls), len(PS.RENDERINGS))

    def test_a_memo_hands_every_caller_its_own_list(self):
        r = PS.memo_reader(lambda png: [(1.0, 2.0, "A", 0.5)])
        first = r(b"x")
        first.append("mutated")
        self.assertEqual(r(b"x"), [(1.0, 2.0, "A", 0.5)])

    def test_a_memo_does_not_remember_a_failed_read(self):
        n = {"i": 0}

        def flaky(png):
            n["i"] += 1
            if n["i"] == 1:
                raise RuntimeError("engine hiccup")
            return [(0, 0, "A", 1.0)]
        r = PS.memo_reader(flaky)
        with self.assertRaises(RuntimeError):
            r(b"x")
        self.assertEqual(r(b"x"), [(0, 0, "A", 1.0)])


# ── the scans, written out as they were ─────────────────────────────────────

def _ref_diameter_line(sheet, c):
    cx, cy, r = c["x"], c["y"], c["r"]
    for i, (p, q, _l) in enumerate(sheet.segs):
        if abs(p[1] - cy) > PS.JOIN_PT or abs(q[1] - cy) > PS.JOIN_PT:
            continue
        a, b = sorted((p[0], q[0]))
        if abs(a - (cx - r)) <= PS.JOIN_PT and abs(b - (cx + r)) <= PS.JOIN_PT:
            return i
    return None


def _ref_split_circle_tags(sheet):
    out = []
    for c in sheet.circles:
        if not PS.TAG_MIN_DIAMETER_PT <= 2 * c["r"] <= PS.TAG_MAX_DIAMETER_PT:
            continue
        dl = _ref_diameter_line(sheet, c)
        if dl is None:
            continue
        cx, cy, r = c["x"], c["y"], c["r"]
        halves = {"top": [], "bottom": []}
        for pl, _layer, pid in sheet.strokes:
            if pid == c.get("pid") or not PS._inside(pl, cx, cy, r):
                continue
            if all(p[1] < cy - 0.3 for p in pl):
                halves["top"].append(pl)
            elif all(p[1] > cy + 0.3 for p in pl):
                halves["bottom"].append(pl)
        if halves["top"] and halves["bottom"]:
            out.append({"x": cx, "y": cy, "r": r, "layer": c["layer"],
                        "diameter_seg": dl, "top": halves["top"], "bottom": halves["bottom"]})
    return out


def _ref_note_strokes(sheet, tag, leaders, tags):
    cx, cy, r = tag["x"], tag["y"], tag["r"]
    lead_pts = [p for ld in leaders for p in ld["path"]]
    out = {"left": [], "right": []}
    for pl, layer, _pid in sheet.strokes:
        if PS.PIPE_LAYER.search(layer):
            continue
        if not all(cy - r <= p[1] <= cy + r for p in pl):
            continue
        if any(PS._inside(pl, t["x"], t["y"], t["r"] + PS.JOIN_PT) for t in tags):
            continue
        if len(pl) == 2 and any(PS._near(p, q) for p in pl for q in lead_pts):
            continue
        xs = [p[0] for p in pl]
        if all(cx + r < x <= cx + r + PS.NOTE_REACH_PT for x in xs):
            out["right"].append(pl)
        elif all(cx - r - PS.NOTE_REACH_PT <= x < cx - r for x in xs):
            out["left"].append(pl)
    return out


def _ref_lettering(sheet, t):
    return {i for i, (p, q, _l) in enumerate(sheet.segs)
            if math.dist(p, (t["x"], t["y"])) < t["r"] + PS.JOIN_PT
            and math.dist(q, (t["x"], t["y"])) < t["r"] + PS.JOIN_PT}


def _busy_page(seed=7, decoys=400):
    """Several tags (one on the edge of another's reach), notes beside them,
    leaders, and a crowd of strokes and segments that are none of them:
    on the rim to within float noise, level with the diameter, in the band."""
    rnd = random.Random(seed)
    d = []
    for i, (cx, cy) in enumerate([(300, 300), (330, 300), (900, 700), (905, 740)]):
        d += _tag(cx, cy)
        d.append(_poly([(cx + 14, cy - 3), (cx + 20, cy - 3), (cx + 20, cy + 3)], "P-TEXT"))
        d.append(_poly([(cx - 40, cy - 2), (cx - 30, cy - 2), (cx - 30, cy + 4)], "P-TEXT"))
    page, _pc = _sheet_with_one_stack()
    d += page.drawings
    for _ in range(decoys):
        x, y = rnd.uniform(0, 1500), rnd.uniform(0, 1000)
        d.append(_poly([(x, y), (x + rnd.uniform(-9, 9), y + rnd.uniform(-9, 9))],
                       rnd.choice(["P-TEXT", "P-Pipe-Sswr-Vent", "10 TEXT"])))
    for cx, cy in [(300, 300), (900, 700)]:                       # on the rim, level, in the band
        d.append(_poly([(cx + 11.3 + PS.JOIN_PT, cy), (cx + 30, cy)], "10 TEXT"))
        d.append(_poly([(cx + 11.3 + 2 * PS.JOIN_PT, cy + 1), (cx + 12, cy + 2)], "P-TEXT"))
    return _Page(d, width=2592.0, height=1728.0)


class TheScansAreFilteredAndKeepWhatTheyKept(unittest.TestCase):

    def test_split_circle_tags_keep_what_a_scan_of_every_stroke_keeps(self):
        sheet = PS.Sheet(_busy_page())
        got, want = PS.split_circle_tags(sheet), _ref_split_circle_tags(sheet)
        self.assertGreaterEqual(len(want), 4)
        self.assertEqual(got, want)

    def test_note_strokes_keep_what_a_scan_of_every_stroke_keeps(self):
        sheet = PS.Sheet(_busy_page())
        tags = PS.split_circle_tags(sheet)
        kept = 0
        for t in tags:
            self.assertEqual(PS.note_strokes(sheet, t, [], tags), _ref_note_strokes(sheet, t, [], tags))
            kept += sum(len(v) for v in PS.note_strokes(sheet, t, [], tags).values())
        self.assertGreater(kept, 0, "the fixture must have notes to keep")

    def test_the_lettering_of_a_circle_is_what_a_scan_of_every_segment_finds(self):
        sheet = PS.Sheet(_busy_page())
        for t in PS.split_circle_tags(sheet):
            self.assertEqual(PS._lettering_segs(sheet, t), _ref_lettering(sheet, t))

    def test_the_diameter_is_the_first_segment_a_scan_finds(self):
        sheet = PS.Sheet(_busy_page())
        for c in sheet.circles:
            self.assertEqual(PS._diameter_line(sheet, c), _ref_diameter_line(sheet, c))

    def test_locate_finds_what_it_found(self):
        got = PS.locate(_busy_page())
        self.assertEqual(len(got["tags"]), 5)
        for t in got["tags"]:
            self.assertIn("leaders", t)

    def test_a_stroke_far_from_every_tag_is_never_tested_against_it(self):
        """3000 decoy strokes: the exact `_inside` test runs on the handful
        near a tag, not on strokes x circles."""
        page = _busy_page(decoys=3000)
        real, calls = PS._inside, {"n": 0}

        def counting(pl, cx, cy, r):
            calls["n"] += 1
            return real(pl, cx, cy, r)
        PS._inside = counting
        try:
            PS.locate(page)
        finally:
            PS._inside = real
        self.assertLess(calls["n"], 1500,
                        f"{calls['n']} `_inside` tests for 3000 strokes: a scan of every stroke per tag")


# ── the registration, written out as it was ────────────────────────────────

def _ref_coarse(tree, A, seed, grid, r):
    import numpy as np
    from lib import plan_sheet as PSH
    best, bxy = -1, (seed[0], seed[1])
    for gx in grid:
        offs = np.stack([np.full(len(grid), seed[0] + gx), seed[1] + grid], 1)
        c = PSH._match_counts(tree, A, offs, r)
        k = int(np.argmax(c))
        if c[k] > best:
            best, bxy = int(c[k]), (float(offs[k, 0]), float(offs[k, 1]))
    return best, bxy


def _corners(seed, lattice):
    """Two corner sets of one drawing, the second shifted and cluttered. With
    `lattice` every coordinate sits on a 0.75pt lattice, so many corner pairs
    are EXACTLY one match radius apart (1.5pt) - the ties and the boundary."""
    import numpy as np
    rnd = np.random.default_rng(seed)
    A = rnd.uniform(0, 600, (700, 2))
    shift = np.array([37.5, -22.5]) if lattice else rnd.uniform(-90, 90, 2)
    B = np.vstack([A[rnd.random(len(A)) < 0.7] + shift, rnd.uniform(0, 600, (1500, 2))])
    if lattice:
        A, B = np.round(A / 0.75) * 0.75, np.round(B / 0.75) * 0.75
    return A, B


class TheRegistrationSearchFindsTheSameOffsetFaster(unittest.TestCase):

    def _setup(self, A, B, span):
        import numpy as np
        from scipy.spatial import cKDTree
        from lib import plan_sheet as PSH
        r = PSH._pts(1.0)
        seed = PSH._seed(A, B)
        steps = int(span / r)
        return PSH, cKDTree(B), r, seed, np.arange(-steps, steps + 1) * r

    def test_the_coarse_peak_is_the_one_the_grid_scan_finds(self):
        for case, lattice in enumerate([False, True, False, True]):
            A, B = _corners(case, lattice)
            PSH, tree, r, seed, grid = self._setup(A, B, 90.0)
            want = _ref_coarse(tree, A, seed, grid, r)
            got = PSH._coarse_peak(tree, A, B, seed, grid, r, r)
            self.assertEqual(got, want, f"case {case} (lattice={lattice})")

    def test_a_tie_goes_to_the_first_offset_in_column_order(self):
        """A corner set that repeats every 7.5pt holds the same count at many
        offsets: the scan keeps the first (x outer, y inner)."""
        import numpy as np
        g = np.arange(0, 150, 7.5)
        A = np.array([(x, y) for x in g for y in g])
        B = A[np.random.default_rng(1).random(len(A)) < 0.8] + np.array([15.0, 22.5])
        PSH, tree, r, seed, grid = self._setup(A, B, 90.0)
        self.assertEqual(PSH._coarse_peak(tree, A, B, seed, grid, r, r),
                         _ref_coarse(tree, A, seed, grid, r))

    def test_the_whole_grid_is_not_queried(self):
        """231,361 offsets on the real span: the search asks a few hundred."""
        from unittest.mock import patch
        A, B = _corners(5, False)
        from lib import plan_sheet as PSH
        asked = {"offsets": 0}
        real = PSH._match_counts

        def counting(tree, A_, offsets, r):
            asked["offsets"] += len(offsets)
            return real(tree, A_, offsets, r)
        with patch.object(PSH, "_match_counts", counting):
            PSH.best_translation(A, B)
        grid = 481 * 481
        self.assertLess(asked["offsets"], grid // 20,
                        f"{asked['offsets']} offsets queried of the {grid}-offset grid")

    def test_the_census_votes_are_the_ones_it_always_cast(self):
        import numpy as np
        from lib import plan_sheet as PSH
        A, B = _corners(2, True)
        got = PSH.peak_census(A[:300], B, span_pt=90.0)
        # the reference: one vote per (corner, cell), counted through np.unique
        r = PSH._pts(1.0)
        seed = PSH._seed(A[:300], B)
        S = 90
        n = 2 * S + 1
        k = np.arange(-int(math.floor(r)), int(math.floor(1 + r)) + 1)
        offs = np.array([(i, j) for i in k for j in k])
        votes = np.zeros(n * n, dtype=np.int64)
        for s0 in range(0, 300, 64):
            a = A[:300][s0:s0 + 64]
            d = B[None, :, :] - a[:, None, :] - seed
            who = np.broadcast_to(np.arange(len(a))[:, None], d.shape[:2])
            near = (np.abs(d) <= S + r + 1).all(-1)
            d, who = d[near], who[near]
            cells = np.floor(d).astype(np.int64)[:, None, :] + offs[None, :, :]
            ok = (np.hypot(*(cells - d[:, None, :]).transpose(2, 0, 1)) <= r) & (np.abs(cells) <= S).all(-1)
            cell = (cells[..., 0] + S) * n + (cells[..., 1] + S)
            key = np.unique(np.broadcast_to(who[:, None], ok.shape)[ok] * (n * n) + cell[ok])
            votes += np.bincount(key % (n * n), minlength=n * n)
        g = votes.reshape(n, n)
        bi, bj = np.unravel_index(int(np.argmax(g)), g.shape)
        self.assertEqual(got["best"][0], int(g[bi, bj]))
        self.assertEqual(got["best"][1], (float(seed[0] + bi - S), float(seed[1] + bj - S)))


class _CountedPage(_Page):
    """A page whose text is counted: `words` is a parse, not an attribute."""
    rotation = 0
    directed_word_boxes = ()

    def __init__(self, drawings, reads):
        super().__init__(drawings)
        self._reads = reads

    @property
    def words(self):
        self._reads.append(1)
        return []


class TheTextOfAPageIsReadOnlyWhenItIsUsed(unittest.TestCase):

    def _run(self, usable):
        from unittest.mock import patch
        page, _pc = _sheet_with_one_stack()
        reads = []
        cp = _CountedPage(page.drawings, reads)
        p = {"sheet_number": "P-201.00", "sheet_title": "FIRST FLOOR PLAN", "page_id": "p201",
             "file_name": "PL.pdf", "page_number": 1}
        a = {"sheet_number": "A-101.00", "sheet_title": "FIRST FLOOR PLAN", "page_id": "a101",
             "file_name": "AR.pdf", "page_number": 1}
        reg = {"dx": 0.0, "dy": 0.0, "anchors": 900, "best_peak_anchors": 900,
               "second_peak_anchors": 100, "margin": 9.0}
        membership = []
        with patch.object(PS, "register_pair", lambda A, O: (reg, usable, [] if usable else ["no"])), \
                patch.object(PS, "_membership",
                             lambda pg, sheet, door: membership.append(list(sheet["words"]))
                             or (lambda x, y: ("1A", "x"))):
            got = PS.run_stacks([("filed", [p, a])], lambda pg: cp, reader=_reader([]), place=True)
        return got, len(reads), membership

    def test_registering_two_pages_reads_no_text(self):
        got, reads, membership = self._run(usable=False)
        self.assertEqual(membership, [])
        self.assertEqual(reads, 0, "the text of a page is parsed to register it")
        (row,) = [r for r in got["rows"] if r.get("record_type") == "stack"]
        self.assertIn("registration not usable", row["placement_refused"])

    def test_the_sheet_that_is_placed_on_has_its_text(self):
        got, reads, membership = self._run(usable=True)
        self.assertEqual(membership, [[]])            # _membership saw the sheet's own words
        self.assertEqual(reads, 1, "the architectural plan's text, once, for the membership map")
        (row,) = [r for r in got["rows"] if r.get("record_type") == "stack"]
        self.assertIsNotNone(row["footprint_arch"])


class TheTextOfAPageIsParsedOnceForTheProcess(unittest.TestCase):

    def _pdf(self, path, w=200):
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument.new()
        doc.new_page(w, w)
        doc.save(path)
        doc.close()

    def test_a_second_reader_of_the_same_page_does_not_parse_it_again(self):
        import tempfile
        from unittest.mock import patch
        from lib import plan_page as PP
        PP._WORDS.clear()
        parses = []

        class _Pg:
            def close(self):
                pass

        class _Pdf:
            pages = [_Pg()]

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_boxes(page):
            parses.append(1)
            return [("A", 0.0, 0.0, 2.0, 2.0, "ltr")]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = os.path.join(tmp, "a.pdf")
            self._pdf(path)
            with patch.object(PP, "_word_boxes_by_direction", fake_boxes), \
                    patch("pdfplumber.open", lambda p: _Pdf()):
                one, two = PP.PlanPage(path, 1), PP.PlanPage(path, 1)
                self.assertEqual(one.words, [("A", 1.0, 1.0)])
                self.assertEqual(two.words, [("A", 1.0, 1.0)])
                self.assertEqual(len(parses), 1, "the second PlanPage parsed the text again")
                one.directed_word_boxes.append("changed by its reader")
                self.assertEqual(PP.PlanPage(path, 1).directed_word_boxes,
                                 [("A", 0.0, 0.0, 2.0, 2.0, "ltr")], "a reader's change is its own")
                # the file is written again: it is read again
                self._pdf(path, w=300)
                PP.PlanPage(path, 1).words
                self.assertEqual(len(parses), 2)
            one.close(), two.close()

    def test_the_cache_is_bounded_by_the_words_it_holds(self):
        from lib import plan_page as PP
        c = PP._WordsCache(max_words=10)
        c.put("a", [1] * 6)
        c.put("b", [1] * 6)
        self.assertIsNone(c.get("a"), "the least recently used page goes first")
        self.assertIsNotNone(c.get("b"))
        c.put("huge", [1] * 11)
        self.assertIsNone(c.get("huge"))


if __name__ == "__main__":
    unittest.main()
