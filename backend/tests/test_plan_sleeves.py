"""PLAN SLEEVES: the engineer's floor-sleeve sheet, read from a synthetic page (no customer drawing).

A sheet is recognised by its TITLE and its LEGEND (never by file name); each ring and box is read with its printed
size and the system its legend colour names; the sheet's pair to a plan is by the floor its title names.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

from lib import plan_sleeves as SL  # noqa: E402

COL = {"vent": (0, 0, 0), "sanitary": (0, 184, 0), "sprinkler": (255, 0, 0), "dcw": (0, 0, 255),
       "dhw": (255, 0, 255), "gas": (0, 255, 255)}


def ring(x, y, d):
    r = d / 2
    k = 0.5523 * r
    pts = [(x + r, y), (x, y + r), (x - r, y), (x, y - r)]
    return {"items": [("c", pts[i], (pts[i][0], pts[i][1]), (pts[(i + 1) % 4][0], pts[(i + 1) % 4][1]),
                       pts[(i + 1) % 4]) for i in range(4)],
            "rect": (x - r, y - r, x + r, y + r), "filled": False, "colour": None, "layer": "Sleeves sanitary", "width": 1}


def with_col(d, c):
    return dict(d, colour=c)


def swatch(x, y, c):
    return {"items": [], "rect": (x, y - 6, x + 20, y + 6), "filled": True, "colour": c, "layer": "Sleeves TB", "width": 0}


def box(x, y, w, h, c):
    p = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    return {"items": [("l", p[i], p[(i + 1) % 4]) for i in range(4)], "rect": (x, y, x + w, y + h), "filled": False,
            "colour": c, "layer": "Sleeves ducts", "width": 1}


class Page:
    def __init__(self, drawings, words):
        self.drawings, self.words, self.width, self.height, self.rotation = drawings, words, 1000, 800, 0
        self.directed_word_boxes = []

    def close(self):
        pass


def legend():
    d, w = [], []
    for i, (n, c) in enumerate(COL.items()):
        y = 700 + i * 14
        d.append(swatch(700, y, c))
        w.append((n.upper(), 760, y))
    d.append(swatch(700, 700 + 6 * 14, (0, 0, 0)))
    w.append(("DUCT", 760, 700 + 6 * 14))
    w.append(("OPENINGS", 790, 700 + 6 * 14))
    return d, w


def sheet():
    d, w = legend()
    # 1.125 pt per inch: a 4 inch sleeve is 4.5 pt across
    d.append(with_col(ring(100, 100, 4.5), COL["sanitary"])); w.append(("4", 100, 100))
    d.append(with_col(ring(200, 100, 9.0), COL["vent"])); w.append(("8", 200, 100))
    d.append(with_col(ring(300, 100, 6.75), COL["dcw"])); w.append(("6", 300, 100))
    d.append(box(400, 100, 15.75, 13.5, (0, 0, 0))); w.append(('14"x12"', 407, 106))
    return Page(d, w)


class Recognise(unittest.TestCase):
    def test_a_sleeve_sheet_is_known_by_title_and_legend_not_by_file_name(self):
        pg = sheet()
        ok, _ = SL.is_sleeve_sheet("3RD FLOOR SLEEVES", pg.words, pg.drawings)
        self.assertTrue(ok)

    def test_a_title_without_a_legend_is_refused_with_the_reason(self):
        ok, why = SL.is_sleeve_sheet("3RD FLOOR SLEEVES", [], [])
        self.assertFalse(ok)
        self.assertIn("legend", why)

    def test_a_legend_without_the_title_is_not_a_sleeve_sheet(self):
        pg = sheet()
        self.assertFalse(SL.is_sleeve_sheet("THIRD FLOOR PLAN", pg.words, pg.drawings)[0])

    def test_floor_by_title_only(self):
        self.assertEqual(SL.floors_of_title("3RD FLOOR SLEEVES"), ["3"])
        self.assertEqual(SL.floors_of_title("ROOF FLOOR SLEEVES"), ["roof"])


class Read(unittest.TestCase):
    def test_rings_and_a_box_are_read_with_size_and_system(self):
        r = SL.read_sheet(sheet())
        by = {(s["system"], str(s["printed_size_in"])) for s in r["sleeves"]}
        self.assertIn(("sanitary", "4"), by)
        self.assertIn(("vent", "8"), by)
        self.assertIn(("dcw", "6"), by)
        self.assertEqual(len(r["sleeves"]), 4)
        box_ = [s for s in r["sleeves"] if s["kind"] == "opening"][0]
        self.assertEqual(box_["printed_size_in"], [14, 12])
        self.assertEqual(box_["system"], "duct openings")

    def test_a_ring_drawn_twice_is_one_sleeve(self):
        pg = sheet()
        pg.drawings.append(with_col(ring(100.2, 100.1, 4.5), COL["sanitary"]))
        self.assertEqual(len(SL.read_sheet(pg)["sleeves"]), 4)

    def test_a_ring_with_no_readable_size_is_kept_and_counted(self):
        pg = sheet()
        pg.drawings.append(with_col(ring(500, 300, 4.5), COL["sanitary"]))
        r = SL.read_sheet(pg)
        self.assertEqual(len(r["sleeves"]), 5)
        self.assertEqual(r["skipped"]["rings_without_readable_size"], 1)

    def test_the_symbols_own_scale_is_read_from_ring_against_printed_size(self):
        pg = sheet()
        for k in range(12):                      # enough rings to measure a scale
            pg.drawings.append(with_col(ring(100 + k * 20, 300, 4.5), COL["sanitary"])); pg.words.append(("4", 100 + k * 20, 300))
        self.assertAlmostEqual(SL.symbol_scale(SL.read_sheet(pg))["pt_per_in"], 1.125, places=3)

    def test_a_shared_colour_is_told_apart_by_shape(self):
        # black is the vent legend colour and the duct-opening colour: a ring is a vent, a box an opening
        r = SL.read_sheet(sheet())
        self.assertEqual({s["kind"]: s["system"] for s in r["sleeves"] if s["system"] in ("vent", "duct openings")},
                         {"round": "vent", "opening": "duct openings"})


class Place(unittest.TestCase):
    def test_a_sheet_that_fails_never_raises_and_is_listed(self):
        class Bad:
            def __getattr__(self, n):
                raise RuntimeError("boom")
        pages = [{"page_id": "x", "sheet_number": None, "sheet_title": "3RD FLOOR SLEEVES"},
                 {"page_id": "a3", "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}]
        out = SL.read_sleeve_sheets([("t", pages)], lambda p: Bad())
        self.assertEqual(out["sleeves"], [])
        self.assertTrue(out["sheets"] and out["sheets"][0]["status"] == "refused")


    def test_a_sheet_that_redraws_the_columns_still_gives_its_sleeves(self):
        # the background's columns are read beside the sleeves, 4 to 60 in a side at the sheet's own scale (1.125 pt an inch here)
        from unittest import mock
        from lib import plan_sheet as PS
        pages = [{"page_id": "x", "sheet_number": None, "sheet_title": "3RD FLOOR SLEEVES"},
                 {"page_id": "a3", "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}]
        reg = lambda a, o: {"usable": True, "dx": 0.0, "dy": 0.0}                       # noqa: E731
        for side, seen in ((13.5, 1), (60.0, 1), (4.0, 0), (120.0, 0)):
            pg = sheet()
            pg.drawings.append(dict(with_col(box(400, 200, side, side, None), None), layer="S-CON-COL"))
            self.assertEqual(len(SL.read_redraw(pg, SL.symbol_limits([1.125]))["columns"]), seen, side)
            with mock.patch.object(PS, "load_sheet", lambda p: {}), mock.patch("lib.plan_align.describe", lambda *k: None), \
                    mock.patch.object(SL, "page_scale", lambda p: (1.125, "stated")):
                out = SL.read_sleeve_sheets([("t", pages)], lambda p: pg, register=reg)
            self.assertEqual([(r["status"], r.get("reason")) for r in out["sheets"]], [("read", None)])
            self.assertEqual((len(out["sleeves"]), len(out["redraw"])), (len(SL.read_sheet(pg)["sleeves"]), seen), side)


if __name__ == "__main__":
    unittest.main()


def test_an_occupant_load_note_names_no_room():
    from lib import plan_sleeves as SL

    class P:
        words = [("OCCUPANT", 100, 100), ("LOAD", 140, 100), ("STORAGE", 118, 110), ("300", 100, 121), ("PER", 118, 121), ("SF", 140, 121),
                 ("LAUNDRY", 300, 100), ("ROOM", 340, 100), ("STORAGE", 500, 100), ("120", 490, 111), ("SF", 510, 111)]

        def close(self):
            pass
    got = SL.sheet_labels([("t", [{"page_id": "a"}])], lambda _p: P(), ["a"])["a"]
    assert [l["text"] for l in got] == ["LAUNDRY ROOM", "STORAGE"]
    assert got[1]["x"] == 500
