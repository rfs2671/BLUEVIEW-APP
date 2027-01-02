"""A SHEET COUNTED AT SHEET SCOPE IS READ ONCE, NOT ONCE PER FAMILY (2026-12-18).

Baily's six M-3xx plans took 886 s in production (the profile: the OCR sweep is
two thirds of it, which no one can skip; the rest included re-reading the same
sheet's segments, words and symbol objects for every equipment family, scanning
every object of the sheet for every label, and encoding and reading tiles of
blank paper). None of that may change a count, so these tests pin the equalities:

  1. symbol_at_label answers the same on PreparedObjects as on the plain list,
     for labels at every place, with the label's own glyphs, tie colours and
     layers in the mix;
  2. a sweep leaves out a tile that is one flat white and reads every other, and
     its reads are those the unskipped loop returns;
  3. run_takeoff given the sheet and its objects returns what it returns without.

Synthetic inputs only: no drawing content.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from PIL import Image  # noqa: E402

from lib import plan_symbols as S  # noqa: E402
from lib import plan_takeoff as T  # noqa: E402
from lib.plan_sheet_edge import Area  # noqa: E402


def _world(seed):
    rnd = random.Random(seed)
    objs = []
    for _ in range(400):
        x, y = rnd.uniform(0, 1500), rnd.uniform(0, 1000)
        n = rnd.choice([2, 3, 4, 5, 8])
        w = rnd.choice([3.0, 10.0, 40.0, 90.0, 300.0])
        pts = [(x + rnd.uniform(0, w), y + rnd.uniform(0, w)) for _ in range(n)]
        objs.append({"points": pts, "layer": rnd.choice(["M-EQPM", "A-WALL", "TEXT", "", None, "M-HVAC-EQPM"]),
                     "colour": rnd.choice([None, (0, 0, 0), (169, 169, 169), (77, 77, 77)])})
    objs.append({"points": [], "layer": "X", "colour": None})
    objs.append({"points": [(float("nan"), 5.0), (30.0, 40.0), (31.0, 41.0)], "layer": "M-EQPM", "colour": None})
    objs.append(([(1.0, 1.0), (9.0, 1.0), (9.0, 9.0), (1.0, 9.0)], "M-EQPM", (0, 0, 0)))     # a tuple object
    return objs, rnd


class PreparedObjectsAnswerTheSame(unittest.TestCase):
    def test_every_label_gets_the_answer_the_plain_list_gives(self):
        for seed in range(6):
            objs, rnd = _world(seed)
            prep = S.prepared(objs)
            self.assertIs(S.prepared(prep), prep)
            for _ in range(60):
                lx, ly = rnd.uniform(-20, 1520), rnd.uniform(-20, 1020)
                boxes = [(lx - 8, ly - 3, lx + 8, ly + 3)] if rnd.random() < 0.8 else []
                for kw in ({}, {"same_pass": True}, {"prefer_pass": True}):
                    a, b = {}, {}
                    ra = S.symbol_at_label((lx, ly), objs, 60.0, 90.0, label_boxes=boxes, report=a, **kw)
                    rb = S.symbol_at_label((lx, ly), prep, 60.0, 90.0, label_boxes=boxes, report=b, **kw)
                    self.assertEqual(repr(ra), repr(rb))      # repr: the NaN object compares unequal to itself
                    self.assertEqual(repr(a), repr(b))

    def test_the_search_edge_is_kept(self):
        # a vertex exactly search_pt from the label is inside, as the plain test says
        objs = [{"points": [(100.0, 0.0), (112.0, 0.0), (112.0, 12.0), (100.0, 12.0)], "layer": "M-EQPM", "colour": None}]
        a = S.symbol_at_label((40.0, 0.0), objs, 60.0, 90.0)
        b = S.symbol_at_label((40.0, 0.0), S.prepared(objs), 60.0, 90.0)
        self.assertEqual(a, b)
        self.assertIsNotNone(a[0])


class ABlankTileIsNotRead(unittest.TestCase):
    class _Page:
        width, height, rotation = 300.0, 300.0, 0

        def __init__(self, inked):
            self.inked, self.rendered = inked, []

        def render(self, clip, dpi):
            self.rendered.append(clip)
            img = Image.new("RGB", (40, 40), (255, 255, 255))
            if clip[0] in self.inked:
                img.putpixel((3, 3), (0, 0, 0))
            return img

    def _sweep(self, page, reader):
        with patch.object(T, "_read", reader), patch("lib.plan_sheet_edge.of_page", lambda page, segs=None: Area((0.0, 0.0, 300.0, page.height), "right", True, "test")):
            return T.sweep(page, [])

    def test_only_a_tile_with_ink_is_handed_to_the_engine(self):
        seen = []

        def reader(png):
            seen.append(len(png))
            return [(5.0, 5.0, "EF-1", (1.0, 1.0, 9.0, 9.0))]
        page = self._Page(inked={0, 140})
        out = self._sweep(page, reader)
        # three columns of tiles (x 0, 140, 280) by three rows: the two inked columns are read, the third is not
        self.assertEqual(len(seen), 6)
        self.assertEqual(len(out), 6)
        self.assertEqual(len(page.rendered), 9)
        self.assertEqual(sorted({o[1] for o in out}), [20.0, 160.0])

    def test_a_grey_tile_is_still_read(self):
        seen = []

        class Grey(self._Page):
            def render(self, clip, dpi):
                return Image.new("RGB", (40, 40), (254, 255, 255))
        self._sweep(Grey(inked=set()), lambda png: seen.append(1) or [])
        self.assertEqual(len(seen), 9)


class TheSheetHandedInIsTheSheetRead(unittest.TestCase):
    def test_run_takeoff_reads_the_sheet_only_when_it_is_not_handed_in(self):
        calls = {"load": 0, "objs": 0}

        def load(page):
            calls["load"] += 1
            return {"segs": [], "att": [], "corners": [], "words": [], "page": (1, 1), "rotation": 0}

        def objs(page):
            calls["objs"] += 1
            return []
        with patch.object(T, "load_sheet", load), patch.object(T, "symbol_objects", objs), \
                patch.object(T.plan_ocr, "probe", lambda: (True, "")):
            for _ in range(3):
                T.run_takeoff(None, object(), ["EF-1"], {}, [], None, reads=[])
            self.assertEqual(calls, {"load": 3, "objs": 3})
            calls.update(load=0, objs=0)
            shared = {}
            a = [T.run_takeoff(None, object(), ["EF-1"], {}, [], None, reads=[], shared=shared) for _ in range(3)]
            self.assertEqual(calls, {"load": 1, "objs": 1})
            b = T.run_takeoff(None, object(), ["EF-1"], {}, [], None, reads=[])
            self.assertEqual(a[0], b)


if __name__ == "__main__":
    unittest.main()
