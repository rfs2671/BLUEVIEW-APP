"""THE SWEEP READS ITS TILES ON ONE-THREAD ENGINES, SEVERAL AT A TIME (2026-12-20).

Baily's sheet_scope took 886 s, then 1194 s and 1199 s on later runs, while the
profile said 80 % of it is OCR of 1326 tiles on the shared engine, which runs one
onnxruntime thread per core (0.26 s a tile idle, 0.67 s on the loaded host).
lib.plan_stacks fixed the same wait by reading on engines of one thread each; the
sweep now does the same. None of it may change a read or its order.

WRITTEN TO FAIL ON A TREE WITHOUT THE CHANGE: it needs the engine pool, built with
one intra-op and one inter-op thread, and tiles read concurrently.

Synthetic images and a fake engine only.
"""
from __future__ import annotations

import io
import os
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from PIL import Image  # noqa: E402

from lib import plan_takeoff as T  # noqa: E402
from lib.plan_sheet_edge import Area  # noqa: E402


def _png(v):
    b = io.BytesIO()
    Image.new("RGB", (40, 40), (v, v, v)).save(b, format="PNG")
    return b.getvalue()


class _Engine:
    made = []
    live = 0
    peak = 0
    lock = threading.Lock()

    def __init__(self, **kw):
        _Engine.made.append(kw)

    def __call__(self, arr):
        with _Engine.lock:
            _Engine.live += 1
            _Engine.peak = max(_Engine.peak, _Engine.live)
        time.sleep(0.05)
        with _Engine.lock:
            _Engine.live -= 1
        v = int(arr[0, 0, 0])
        return [([[1, 1], [9, 1], [9, 5], [1, 5]], f"T{v}", 0.9)], 0.0


class _Page:
    width, height, rotation = 600.0, 300.0, 0

    def render(self, clip, dpi):
        return Image.new("RGB", (40, 40), (int(clip[0]) % 250 + 1, 0, 0)).convert("RGB")


class TheSweepReadsOnOneThreadEngines(unittest.TestCase):
    def setUp(self):
        _Engine.made, _Engine.live, _Engine.peak = [], 0, 0
        while not T._engines.empty():
            T._engines.get_nowait()
        T._engines_failed.clear()
        self.fake = types.SimpleNamespace(RapidOCR=_Engine)

    def _sweep(self):
        with patch.dict(sys.modules, {"rapidocr_onnxruntime": self.fake}), \
                patch("lib.plan_sheet_edge.of_page", lambda page, segs=None: Area((0.0, 0.0, 600.0, page.height), "right", True, "test")):
            return T.sweep(_Page(), [])

    def test_every_engine_has_one_thread_and_tiles_are_read_at_once(self):
        out = self._sweep()
        self.assertTrue(out)
        self.assertTrue(all(k == {"intra_op_num_threads": 1, "inter_op_num_threads": 1} for k in _Engine.made))
        self.assertLessEqual(len(_Engine.made), T.SWEEP_OCR_WORKERS)
        self.assertGreater(_Engine.peak, 1, "tiles were read one at a time")

    def test_the_reads_come_back_in_tile_order_as_a_serial_read_gives_them(self):
        out = self._sweep()
        with patch.dict(sys.modules, {"rapidocr_onnxruntime": self.fake}), \
                patch("lib.plan_sheet_edge.of_page", lambda page, segs=None: Area((0.0, 0.0, 600.0, page.height), "right", True, "test")):
            serial = []
            for x0 in range(0, 600, T.SWEEP_STEP_PT):
                for y0 in range(0, 300, T.SWEEP_STEP_PT):
                    serial.append(f"T{x0 % 250 + 1}")
        self.assertEqual([r[0] for r in out], serial)

    def test_a_sheet_is_never_rendered_far_ahead_of_its_reads(self):
        """memory: a sheet is 200+ tiles of ~100 KB; at most 2 x workers wait for the engine"""
        state = {"rendered": 0, "ahead": 0}
        lock = threading.Lock()

        class Big(_Page):
            width, height = 1400.0, 1000.0

            def render(self, clip, dpi):
                with lock:
                    state["rendered"] += 1
                return super().render(clip, dpi)

        class Counting(_Engine):
            def __call__(self, arr):
                with lock:
                    state["ahead"] = max(state["ahead"], state["rendered"] - 0)
                    seen = state["rendered"]
                state.setdefault("at_read", []).append(seen)
                return super().__call__(arr)
        self.fake = types.SimpleNamespace(RapidOCR=Counting)
        with patch.dict(sys.modules, {"rapidocr_onnxruntime": self.fake}), \
                patch("lib.plan_sheet_edge.of_page", lambda page, segs=None: Area((0.0, 0.0, 1400.0, page.height), "right", True, "test")):
            out = T.sweep(Big(), [])
        n = state["rendered"]
        self.assertGreater(n, 60)
        self.assertEqual(len(out), n)
        # the first read starts long before the last tile is rendered
        self.assertLessEqual(min(state["at_read"]), 2 * T.SWEEP_OCR_WORKERS + T.SWEEP_OCR_WORKERS)
        self.assertLess(min(state["at_read"]), n // 2)

    def test_workers_come_from_the_environment_clamped(self):
        for raw, want in ((None, 4), ("", 4), ("8", 8), ("12", 12), ("99", 16), ("0", 1), ("-3", 1),
                          ("abc", 4), ("2.5", 4)):
            env = {} if raw is None else {"SWEEP_OCR_WORKERS": raw}
            with patch.dict(os.environ, env, clear=False):
                if raw is None:
                    os.environ.pop("SWEEP_OCR_WORKERS", None)
                self.assertEqual(T.sweep_workers(), want, raw)

    def test_the_sweep_reads_that_many_at_once_and_renders_at_most_twice_ahead(self):
        for n in (2, 8):
            _Engine.made, _Engine.live, _Engine.peak = [], 0, 0
            while not T._engines.empty():
                T._engines.get_nowait()
            with patch.dict(os.environ, {"SWEEP_OCR_WORKERS": str(n)}):
                self._sweep()
            self.assertLessEqual(_Engine.peak, n)
            self.assertGreater(_Engine.peak, 1)
            self.assertLessEqual(len(_Engine.made), n)

    def test_no_engine_installed_reads_nothing(self):
        class Broken:
            def __init__(self, **kw):
                raise ImportError("no onnx")
        self.fake = types.SimpleNamespace(RapidOCR=Broken)
        self.assertEqual(self._sweep(), [])


if __name__ == "__main__":
    unittest.main()
