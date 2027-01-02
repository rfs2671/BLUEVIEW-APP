"""A TILE OF AN UNCHANGED DRAWING IS READ ONCE (2026-12-20).

"Update from drawings" on Baily took 3155 s on production; ~80 % of sheet_scope is
RapidOCR on sweep tiles and the stacks stage reads images too. A re-press on drawings
that have not changed read every tile again. The same bytes on the same engine give
the same answer, so lib.plan_ocr_cache stores the engine's raw read keyed on
sha256(bytes) + the engine's identity, and plan_takeoff._read and
plan_stacks.ocr_boxes read through it.

WRITTEN TO FAIL ON A TREE WITHOUT THE CHANGE: the second read of the same bytes must
not reach the engine. (On the base tree there is no cache module: the engine counts
below are what fail.)

Synthetic images, a fake engine and a fake database only.
"""
from __future__ import annotations

import io
import os
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from PIL import Image  # noqa: E402

from lib import plan_takeoff as T  # noqa: E402
from lib.plan_sheet_edge import Area  # noqa: E402
from lib import plan_stacks as PS  # noqa: E402
from tests.async_fake_mongo import AsyncFakeDB  # noqa: E402

try:
    from lib import plan_ocr_cache as C
except ImportError:                      # the base tree
    C = None


def _png(v):
    b = io.BytesIO()
    Image.new("RGB", (40, 40), (v, v, v)).save(b, format="PNG")
    return b.getvalue()


class _Engine:
    calls = 0
    lock = threading.Lock()

    def __init__(self, **kw):
        pass

    def __call__(self, arr):
        with _Engine.lock:
            _Engine.calls += 1
        v = int(arr[0, 0, 0])
        if v == 7:
            return None, 0.0                                   # an image with no text
        return [(__import__("numpy").array([[1, 1], [9, 1], [9, 5], [1, 5]], dtype="float32"),
                 f" T{v} ", 0.9 + v / 1000.0)], 0.0


class TheReadsAreCached(unittest.TestCase):
    def setUp(self):
        _Engine.calls = 0
        while not T._engines.empty():
            T._engines.get_nowait()
        T._engines_failed.clear()
        self._ps_engines, PS._ocr_engines = PS._ocr_engines, type(PS._ocr_engines)()
        PS._ocr_failed.clear()
        self.fake = types.SimpleNamespace(RapidOCR=_Engine)
        self._mod = patch.dict(sys.modules, {"rapidocr_onnxruntime": self.fake})
        self._mod.start()
        self.db = AsyncFakeDB()
        if C is not None:
            C.set_store(self.db)
            C.reset_stats()

    def tearDown(self):
        self._mod.stop()
        while not T._engines.empty():                          # the stand-in reads nothing: no later test may be handed one
            T._engines.get_nowait()
        PS._ocr_engines = self._ps_engines
        if C is not None:
            C.flush()
            C.set_store(None)

    def _flush(self):
        if C is not None:
            self.assertTrue(C.flush())

    def test_the_same_bytes_are_read_once(self):
        png = _png(5)
        first = T._read(png)
        self._flush()
        second = T._read(png)
        self.assertEqual(first, [(5.0, 3.0, "T5", (1.0, 1.0, 9.0, 5.0))])
        self.assertEqual(second, first)
        self.assertEqual(_Engine.calls, 1, "the second read of the same bytes reached the engine")

    def test_other_bytes_are_read(self):
        T._read(_png(5)); self._flush()
        T._read(_png(6))
        self.assertEqual(_Engine.calls, 2)

    def test_a_stored_read_is_the_read_the_engine_gives(self):
        """cold, then warm, then with the cache off: one answer, in both callers' shapes"""
        png = _png(9)
        cold_t, cold_s = T._read(png), PS.ocr_boxes(png)
        self._flush()
        warm_t, warm_s = T._read(png), PS.ocr_boxes(png)
        with patch.dict(os.environ, {"PLAN_OCR_CACHE": "0"}):
            off_t, off_s = T._read(png), PS.ocr_boxes(png)
        self.assertEqual((cold_t, cold_s), (warm_t, warm_s))
        self.assertEqual((warm_t, warm_s), (off_t, off_s))
        self.assertEqual(cold_s, [(5.0, 3.0, "T9", 0.909)])

    def test_the_two_callers_share_one_read(self):
        png = _png(11)
        T._read(png); self._flush()
        PS.ocr_boxes(png)
        self.assertEqual(_Engine.calls, 1)

    def test_an_image_with_no_text_is_a_stored_read_too(self):
        png = _png(7)
        self.assertEqual(T._read(png), [])
        self._flush()
        self.assertEqual(T._read(png), [])
        self.assertEqual(_Engine.calls, 1)

    def test_a_failed_read_is_never_stored(self):
        class Boom(_Engine):
            def __call__(self, arr):
                raise RuntimeError("onnx died")
        self.fake.RapidOCR = Boom
        png = _png(5)
        self.assertEqual(T._read(png), [])
        self._flush()
        self.fake.RapidOCR = _Engine
        while not T._engines.empty():
            T._engines.get_nowait()
        self.assertEqual(T._read(png), [(5.0, 3.0, "T5", (1.0, 1.0, 9.0, 5.0))])
        self.assertEqual(_Engine.calls, 1)

    def test_a_new_engine_identity_misses(self):
        png = _png(5)
        T._read(png); self._flush()
        with patch.object(C, "engine_identity", lambda: "another model"):
            T._read(png)
        self.assertEqual(_Engine.calls, 2)

    def test_the_engine_params_are_in_the_key(self):
        png = _png(5)
        self.assertNotEqual(C.key_for(png, "t1"), C.key_for(png, "t4"))
        self.assertNotEqual(C.key_for(png), C.key_for(png + b"x"))

    def test_the_identity_names_the_models_and_versions(self):
        parts = " ".join(C.identity_parts())
        self.assertIn("rapidocr_onnxruntime=", parts)
        self.assertIn("onnxruntime=", parts)
        self.assertIn(".onnx=", parts)

    def test_a_document_carries_only_the_read(self):
        T._read(_png(5)); self._flush()
        docs = self.db[C.COLLECTION].docs
        self.assertEqual(len(docs), 1)
        self.assertEqual(set(docs[0]), {"_id", "v", "n", "data", "created_at"})

    def test_a_broken_database_changes_no_read_and_switches_the_cache_off(self):
        class Dead:
            async def find_one(self, *a, **k):
                raise RuntimeError("mongo down")

            async def insert_many(self, *a, **k):
                raise RuntimeError("mongo down")

            async def create_index(self, *a, **k):
                raise RuntimeError("mongo down")

        class DeadDB:
            def __getitem__(self, n):
                return Dead()
        C.set_store(DeadDB())
        outs = [T._read(_png(v)) for v in (1, 2, 3, 4, 5)]
        self.assertEqual([o[0][2] for o in outs], ["T1", "T2", "T3", "T4", "T5"])
        self.assertEqual(_Engine.calls, 5)
        self.assertGreaterEqual(C.stats()["errors"], 3)
        self.assertGreater(C._off_until, 0)
        C._off_until = 0.0

    def test_a_second_sweep_of_an_unchanged_sheet_reads_nothing(self):
        class Page:
            width, height, rotation = 600.0, 300.0, 0

            def render(self, clip, dpi):
                return Image.new("RGB", (40, 40), (int(clip[0]) % 250 + 1, int(clip[1]) % 200 + 20, 0))

        def sweep():
            with patch("lib.plan_sheet_edge.of_page", lambda page, segs=None: Area((0.0, 0.0, 600.0, page.height), "right", True, "test")):
                return T.sweep(Page(), [])
        first = sweep()
        cold_calls = _Engine.calls
        self._flush()
        second = sweep()
        self.assertGreater(cold_calls, 4)
        self.assertEqual(second, first)
        self.assertEqual(_Engine.calls, cold_calls, "the unchanged sheet's tiles were read again")


if __name__ == "__main__":
    unittest.main()
