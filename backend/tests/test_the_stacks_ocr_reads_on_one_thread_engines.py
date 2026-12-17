"""The stacks stage read Baily's tags and notes on the shared OCR engine, one
onnxruntime thread per core: 217 s of engine for 1870 s of CPU, and on the
loaded production host (2026-12-17, load 120) 2080 s of wall for 440 s of
work. The stage now reads them on engines of its own with ONE thread each,
four images at a time, and opens each plumbing sheet once.

None of it may change a row. Synthetic images and a fake engine only.

WRITTEN TO FAIL ON A TREE WITHOUT THE CHANGE: it needs ocr_boxes, prefill,
the composed images handed to read_tags, and the one open per plumbing sheet.
"""
from __future__ import annotations

import os
import sys
import threading
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from tests.test_a_stack_is_the_pipe_its_tag_points_at import (  # noqa: E402
    _Page, _sheet_with_one_stack, _tag, _width)
from lib import plan_stacks as PS  # noqa: E402


def _reader(calls, lock=None):
    """Deterministic, and a function of the image alone: V above, 3 below."""
    def read(png):
        if lock:
            with lock:
                calls.append(png)
        else:
            calls.append(png)
        w = _width(png)
        return [(0.2 * w, 10, "V", 0.9), (0.55 * w, 10, "3", 0.9)]
    return read


def _tags():
    return (PS.locate(_Page(_tag(300, 300)))["tags"]
            + PS.locate(_Page(_tag(900, 700)))["tags"])


class ThePrewarmedMemoVotesAsTheSerialOne(unittest.TestCase):

    def _serial(self):
        tags, calls = _tags(), []
        PS.read_tags(tags, PS.memo_reader(_reader(calls)))
        return tags, calls

    def _prewarmed(self, workers):
        tags, calls = _tags(), []
        reader = PS.memo_reader(_reader(calls, threading.Lock()))
        composed = {id(t): PS.tag_renderings(t) for t in tags}
        reader.prefill([png for c in composed.values() for _r, (png, _g) in c], workers)
        after_prefill = len(calls)
        PS.read_tags(tags, reader, composed)
        return tags, calls, after_prefill

    def test_the_same_ids_and_the_same_votes(self):
        serial, _ = self._serial()
        for workers in (1, 4):
            warm, _calls, _n = self._prewarmed(workers)
            self.assertEqual([(t["id"], t["read_why"]) for t in warm],
                             [(t["id"], t["read_why"]) for t in serial])
            self.assertEqual([t["id"] for t in warm], ["V-3", "V-3"])

    def test_each_distinct_image_is_read_once_in_the_prefill_and_never_after(self):
        _s, serial_calls = self._serial()
        _w, calls, after_prefill = self._prewarmed(4)
        self.assertEqual(after_prefill, len(PS.RENDERINGS))
        self.assertEqual(len(calls), after_prefill, "read_tags found every image already read")
        self.assertEqual(sorted(calls), sorted(serial_calls))

    def test_the_prefill_really_reads_on_several_threads(self):
        seen, gate = set(), threading.Barrier(2, timeout=5)

        def slow(png):
            seen.add(threading.get_ident())
            try:
                gate.wait()
            except threading.BrokenBarrierError:
                pass
            return []
        r = PS.memo_reader(slow)
        r.prefill([b"a", b"b", b"c", b"d"], 4)
        self.assertGreater(len(seen), 1)

    def test_a_failed_prefill_read_is_not_remembered(self):
        n = {"i": 0}

        def flaky(png):
            n["i"] += 1
            if n["i"] == 1:
                raise RuntimeError("hiccup")
            return [(0, 0, "A", 1.0)]
        r = PS.memo_reader(flaky)
        r.prefill([b"x"], 1)
        self.assertEqual(r(b"x"), [(0, 0, "A", 1.0)])

    def test_the_pass_with_its_own_reader_reads_as_it_did(self):
        page, _pc = _sheet_with_one_stack()
        p = {"sheet_number": "P-209.00", "sheet_title": "SANITARY & STORM PLAN",
             "page_id": "p209", "file_name": "PL.pdf", "page_number": 1}
        calls = []
        got = PS.run_stacks([("filed", [p])], lambda pg: page, reader=_reader(calls), place=False)
        (row,) = [r for r in got["rows"] if r.get("record_type") == "stack"]
        self.assertEqual(row["tag_id"], "V-3")
        self.assertEqual(len(calls), len(PS.RENDERINGS))


class TheDefaultReaderIsOneThreadPerSession(unittest.TestCase):

    def setUp(self):
        self.made = []
        made = self.made

        class Eng:
            def __init__(self, **kw):
                made.append(kw)

            def __call__(self, img):
                return [([[0, 0], [10, 0], [10, 4], [0, 4]], " V ", 0.93),
                        ([[20, 2], [30, 2], [30, 6], [20, 6]], "  ", 0.5)], 0.0
        mod = types.ModuleType("rapidocr_onnxruntime")
        mod.RapidOCR = Eng
        self._saved = sys.modules.get("rapidocr_onnxruntime")
        sys.modules["rapidocr_onnxruntime"] = mod
        self._engines = PS._ocr_engines
        PS._ocr_engines = type(self._engines)()
        self._failed = list(PS._ocr_failed)
        PS._ocr_failed.clear()
        buf = __import__("io").BytesIO()
        __import__("PIL.Image", fromlist=["Image"]).new("L", (8, 8), 255).save(buf, format="PNG")
        self.png = buf.getvalue()

    def tearDown(self):
        PS._ocr_engines = self._engines
        PS._ocr_failed[:] = self._failed
        if self._saved is None:
            sys.modules.pop("rapidocr_onnxruntime", None)
        else:
            sys.modules["rapidocr_onnxruntime"] = self._saved

    def test_the_session_has_one_intra_and_one_inter_op_thread(self):
        PS.ocr_boxes(self.png)
        self.assertEqual(self.made, [{"intra_op_num_threads": 1, "inter_op_num_threads": 1}])

    def test_the_boxes_are_what_plan_ocr_gives_for_the_same_engine_answer(self):
        from lib import plan_ocr
        saved = plan_ocr._engine
        plan_ocr._engine = sys.modules["rapidocr_onnxruntime"].RapidOCR()
        try:
            theirs = plan_ocr._boxes(self.png)
        finally:
            plan_ocr._engine = saved
        self.assertEqual(PS.ocr_boxes(self.png), theirs)
        self.assertEqual(theirs, [(5.0, 2.0, "V", 0.93)])

    def test_a_session_is_reused_not_rebuilt_per_image(self):
        for _ in range(5):
            PS.ocr_boxes(self.png)
        self.assertEqual(len(self.made), 1)

    def test_no_engine_is_no_boxes(self):
        sys.modules["rapidocr_onnxruntime"] = types.ModuleType("rapidocr_onnxruntime")   # no RapidOCR
        self.assertEqual(PS.ocr_boxes(self.png), [])
        self.assertEqual(PS.ocr_boxes(self.png), [])


class APlumbingSheetIsOpenedOnce(unittest.TestCase):

    def test_locate_and_every_pair_share_one_open(self):
        page, _pc = _sheet_with_one_stack()
        p = {"sheet_number": "P-201.00", "sheet_title": "SANITARY & STORM PLAN - FIRST FLOOR",
             "page_id": "p201", "file_name": "PL.pdf", "page_number": 1}
        a = {"sheet_number": "A-100.01", "sheet_title": "FIRST FLOOR PLAN",
             "page_id": "a101", "file_name": "AR.pdf", "page_number": 1}
        opened = []

        def open_page(pg):
            opened.append(pg["page_id"])
            return page
        from unittest import mock
        with mock.patch("lib.plan_sheet.load_sheet", lambda pg: {}), \
                mock.patch.object(PS, "register_pair",
                                  lambda A, O: ({"dx": 0, "dy": 0, "usable": False}, False, ["test"])):
            got = PS.run_stacks([("filed", [p, a])], open_page, reader=_reader([]), place=False)
        self.assertEqual(got["pairing"]["filed"]["pairs"], [("P-201.00", "A-100.01", 1)])
        self.assertEqual(opened.count("p201"), 1, "locate and the pair's placement share one open")
        self.assertEqual(opened.count("a101"), 1)

    def test_an_architectural_page_is_not_cached(self):
        n = {"i": 0}

        def open_page(pg):
            n["i"] += 1
            return object()
        o = PS._page_opened_once(open_page)
        a = {"sheet_number": "A-101.00", "page_id": "a1"}
        o(a), o(a)
        self.assertEqual(n["i"], 2)


if __name__ == "__main__":
    unittest.main()
