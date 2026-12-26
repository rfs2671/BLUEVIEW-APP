"""A drawing file is opened once, in worker processes, and what comes out is what opening it page by page here gives
(lib.open_pages against plan_text.file_context and page_layout_at). The pages are made here, of many
kinds, drawn symbols among them.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from reportlab.pdfgen import canvas  # noqa: E402

from lib import open_pages, page_clock, plan_set_health, plan_text, work_memory  # noqa: E402

GB = 1 << 30


def draw(path, pages, seed):
    r = random.Random(seed)
    c = canvas.Canvas(str(path), pagesize=(1224, 792))
    c.beginForm("title")
    c.rect(1000, 20, 200, 100)
    c.drawString(1010, 60, "TITLE BLOCK")
    c.endForm()
    for n in range(1, pages + 1):
        c.setPageRotation(r.choice((0, 0, 0, 90)))
        for _ in range(r.choice((0, 30, 400))):
            x, y = r.uniform(0, 1200), r.uniform(0, 780)
            c.setLineWidth(r.choice((.2, .5, 2)))
            c.line(x, y, x + r.uniform(-200, 200), y)
        for _ in range(r.choice((0, 5, 120))):
            c.saveState()
            c.translate(r.uniform(50, 1100), r.uniform(50, 700))
            c.rotate(r.choice((0, 0, 90)))
            c.setFont("Helvetica", r.choice((6, 8, 12)))
            c.drawString(0, 0, r.choice(("W12x26", "3'-0\"", "GAS METER ROOM", "A-10%d.00" % n, "4\" SAN", "SEE DETAIL")))
            c.restoreState()
        for _ in range(r.choice((3, 40))):                  # drawn symbols: a shape kept as a set of strokes
            x, y = r.uniform(300, 900), r.uniform(50, 700)
            at = [(x + r.uniform(0, 14), y + r.uniform(0, 14)) for _ in range(r.randint(9, 16))]
            for a, b in zip(at, at[1:]):
                c.line(*a, *b)
        if r.random() < .5:
            for i in range(6):
                for j in range(4):
                    c.rect(100 + 80 * j, 100 + 20 * i, 80, 20)
                    c.drawString(104 + 80 * j, 106 + 20 * i, f"{i}{j}")
        if r.random() < .7:
            c.doForm("title")
        c.showPage()
    c.save()


def exact(x):
    """Every value with its kind and its place. Only a set has no order of its own."""
    if isinstance(x, (set, frozenset)):
        return "set", sorted(map(repr, x))
    if isinstance(x, dict):
        return "dict", [(k, exact(v)) for k, v in x.items()]
    if isinstance(x, (list, tuple)):
        return type(x).__name__, [exact(v) for v in x]
    return type(x).__name__, repr(x)


class _Folder(unittest.TestCase):

    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.dir = t.name

    def pdf(self, pages, seed):
        path = os.path.join(self.dir, f"{seed}.pdf")
        draw(path, pages, seed)
        return path, [w[0] for w in page_clock.weigh(path)]

    def read(self, path, weights, full=None, workers="2", **kw):
        f = open_pages.OpenedFile(self.dir)
        seen = []
        with patch.dict(os.environ, {"PLAN_OPEN_WORKERS": workers}):
            got = asyncio.run(f.read(path, weights, full or range(1, len(weights) + 1), lambda p, s: seen.append(p)))
        return f, got, seen


class TheSameAsOpenedHere(_Folder):

    def test_facts_and_layouts_of_made_drawings(self):
        symbols = 0
        for seed in range(3):
            pages = 4 + 2 * seed
            path, weights = self.pdf(pages, seed)
            self.assertEqual(len(weights), pages)
            with self.subTest(seed=seed):
                f, got, seen = self.read(path, weights)
                self.assertEqual(got, plan_text.file_context(path))
                self.assertEqual(sorted(seen), list(range(1, pages + 1)))
                for p in range(1, pages + 1):
                    kept = f.layout(p)
                    fresh = plan_text.page_layout_at(path, p)
                    self.assertEqual(kept, fresh)
                    self.assertEqual(exact(kept), exact(fresh), "the order and the kinds of numbers too")
                    symbols += len(fresh["glyph_clusters"])
                    self.assertIsNone(f.layout(p), "it is taken once, and its file is gone")
        self.assertGreater(symbols, 50, "the drawings hold symbols, or the test does not see them compared")
        self.assertEqual([x for x in os.listdir(self.dir) if x.startswith("layout-")], [])

    def test_only_the_pages_that_will_be_read_are_kept(self):
        path, weights = self.pdf(5, 9)
        f, got, _ = self.read(path, weights, full=[2, 4])
        self.assertEqual(sorted(f.kept), [2, 4])
        self.assertEqual(got, plan_text.file_context(path))

    def test_a_page_that_cannot_be_read_fails_the_file_as_it_does_here(self):
        path, weights = self.pdf(4, 3)
        with self.assertRaises(Exception):
            self.read(path, weights + [0.0])
        self.assertEqual(work_memory.promised(), 0)


class WhenAWorkerGivesOut(_Folder):

    def test_the_rest_is_opened_here_and_the_answer_is_the_same(self):
        from concurrent.futures.process import BrokenProcessPool
        path, weights = self.pdf(6, 4)
        real = plan_set_health._make_pool

        class Dies:
            def __init__(self, pool):
                self.pool, self.n = pool, 0

            def submit(self, fn, *a, **k):
                self.n += 1
                if self.n > 2:
                    raise BrokenProcessPool("gone")
                return self.pool.submit(fn, *a, **k)

            def __getattr__(self, name):
                return getattr(self.pool, name)
        held = []

        def make(n):
            held.append(real(n))
            return Dies(held[-1])

        def stop(pool, ok=False):
            real_stop(getattr(pool, "pool", pool), ok)
        real_stop = plan_set_health._stop_pool
        with patch.object(plan_set_health, "_make_pool", make), patch.object(plan_set_health, "_stop_pool", stop):
            f, got, seen = self.read(path, weights)
        self.assertEqual(got, plan_text.file_context(path))
        self.assertEqual(sorted(seen), [1, 2, 3, 4, 5, 6])
        self.assertEqual(work_memory.promised(), 0)

    def test_a_kept_layout_that_is_damaged_is_parsed_again(self):
        f = open_pages.OpenedFile(self.dir)
        bad = os.path.join(self.dir, "layout-1.bin")
        Path(bad).write_bytes(b"half")
        f.kept[1] = bad
        self.assertIsNone(f.layout(1))
        self.assertFalse(os.path.exists(bad))

    def test_no_workers_means_as_before(self):
        path, weights = self.pdf(4, 5)
        self.assertIsNone(self.read(path, weights, workers="0")[1])


class TheMemoryIsNeverPromisedTwice(unittest.TestCase):

    def test_pages_start_only_while_all_of_them_fit(self):
        r = random.Random(1)
        for _ in range(3000):
            room = r.uniform(-2, 30) * GB
            going = [open_pages.need(r.choice((.1, 2, 10, 66))) for _ in range(r.randint(0, 3))]
            page = open_pages.need(r.choice((.1, 2, 10, 66)))
            if open_pages.can_start(going, page, int(room)):
                self.assertTrue(not going or sum(going) + page <= room)
        self.assertTrue(open_pages.can_start([], 99 * GB, 0), "a page heavier than all of it runs alone, as it always did")
        self.assertFalse(open_pages.can_start([1], 1, None), "memory that cannot be read: one at a time")

    def test_what_a_page_needs_is_more_than_was_measured(self):
        for content, peak in ((6.0, 407), (4.6, 318)):          # MB of content, MB of memory
            self.assertGreater(open_pages.need(content), 2 * peak * (1 << 20))

    def test_two_pools_do_not_count_the_same_free_memory(self):
        with patch.object(plan_set_health, "_memory_headroom_bytes", lambda: 12 * GB):
            alone = open_pages.room()
            work_memory.promise("set_health", 5 * GB)
            try:
                self.assertEqual(alone - open_pages.room(), 5 * GB)
                work_memory.promise(open_pages.WHO, 9 * GB)
                self.assertEqual(alone - open_pages.room(), 5 * GB, "its own promise is not taken off twice")
                with patch.dict(os.environ, clear=False), contextlib.suppress(KeyError):
                    os.environ.pop("SET_HEALTH_WORKERS", None)
                    self.assertLessEqual(plan_set_health._worker_count(100),
                                         plan_set_health._workers_for_headroom(3 * GB))
            finally:
                work_memory.give_back("set_health")
                work_memory.give_back(open_pages.WHO)

    def test_little_memory_means_as_before(self):
        env = {k: v for k, v in os.environ.items() if k != "PLAN_OPEN_WORKERS"}
        with patch.dict(os.environ, env, clear=True):
            for free in (None, 0, 2 * GB, 2.5 * GB):
                with patch.object(plan_set_health, "_memory_headroom_bytes", lambda: free):
                    self.assertEqual(open_pages.workers_for(50), 0)
            with patch.object(plan_set_health, "_memory_headroom_bytes", lambda: 30 * GB):
                self.assertLessEqual(open_pages.workers_for(50), open_pages.MOST_WORKERS)
                self.assertEqual(open_pages.workers_for(3), 0)


class AFormIsWeighedWithItsPage(_Folder):

    def test_a_drawing_placed_as_a_form(self):
        path = os.path.join(self.dir, "form.pdf")
        c = canvas.Canvas(path, pagesize=(600, 600))
        c.beginForm("big")
        for i in range(20000):
            c.line(i % 600, 0, 600, i % 600)
        c.endForm()
        for _ in range(2):
            c.doForm("big")
            c.showPage()
        c.save()
        one, two = page_clock.weigh(path)
        self.assertGreater(one[0], .3)
        self.assertAlmostEqual(one[0], two[0], places=3)
        self.assertEqual(one[1], page_clock.DRAWING)

    def test_a_symbol_weighs_as_often_as_it_is_placed(self):
        """Control on 521c5e60: a symbol placed 1000 times weighed 0.03 MB, 403 MB were promised and 981 MB used."""
        def page(times, nested=1):
            path = os.path.join(self.dir, f"s{times}-{nested}.pdf")
            c = canvas.Canvas(path, pagesize=(600, 600))
            c.beginForm("mark")
            for i in range(200):
                c.line(i % 40, i % 31, i % 37, i % 23)
            c.endForm()
            c.beginForm("group")
            for _ in range(nested):
                c.doForm("mark")
            c.endForm()
            for _ in range(times):
                c.doForm("group")
            c.showPage()
            c.save()
            return page_clock.weigh(path)[0][0]
        one = page(1)
        self.assertGreater(page(1000), 500 * one)
        self.assertGreater(page(100, 50), 2500 * one)
        # measured 2026-12-24: that page took 981 MB, an idle worker 24
        self.assertGreater(open_pages.need(page(1000)), 981 << 20)

    def test_a_placing_cut_by_the_end_of_a_piece_counts_once(self):
        import zlib
        from pypdf.generic import NameObject, StreamObject
        body = b"q 1 0 0 1 5 5 cm /Sym#20A Do Q\n" * 3000
        s = StreamObject()
        s._data = zlib.compress(body)
        s[NameObject("/Filter")] = NameObject("/FlateDecode")
        for piece in (7, 64, 201, 1 << 20):
            with patch.object(page_clock, "_CHUNK", piece):
                size, _marks, placed = page_clock._unpacked(s)
            self.assertEqual((size, page_clock._by_name(placed)["/Sym A"]), (len(body), 3000), piece)


if __name__ == "__main__":
    unittest.main()
