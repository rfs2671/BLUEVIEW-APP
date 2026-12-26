"""A DASHED OPENING IS NAMED, NOT ASKED (2026-12-23, walls on any set; lib.plan_walls.floor_walls).

Layered set B draws its openings (a pass-through above a counter, a cased opening) on a layer named A-Wall-Open:
paired lines, but each line DASHED - short collinear strokes with gaps. Its own name says "open", and its ink says
"not a solid wall face". BOTH together mean it is not a wall: it is named "opening, not counted" and nobody is asked.

  - one fact alone is not enough: a SOLID pair on a layer named open is still asked (it may be an opening's head
    drawn as a wall), and a dashed pair on a layer NOT named open is still asked (a wall above, a demolition line);
  - the vocabulary is closed: OPEN, OPENING, OPENINGS as a word of the layer's own name.

Every test reaches the new behaviour through the result's keys, so a tree without it fails by assertion.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

Q = 1.5                     # 1/4" = 1'-0": points per real inch


def _draw(layer, *segs):
    xs = [v for s in segs for v in (s[1][0], s[2][0])]
    ys = [v for s in segs for v in (s[1][1], s[2][1])]
    return {"layer": layer, "items": list(segs), "rect": (min(xs), min(ys), max(xs), max(ys)), "colour": None,
            "filled": False, "width": 0.72}


def solid(layer, y, x0, x1):
    return _draw(layer, ("l", (x0, y), (x1, y)))


def dashed(layer, y, x0, x1, dash=9.0, gap=4.5):
    segs, x = [], x0
    while x < x1:
        segs.append(("l", (x, y), (min(x + dash, x1), y)))
        x += dash + gap
    return _draw(layer, *segs)


def vdashed(layer, x, y0, y1, dash=9.0, gap=4.5):
    segs, y = [], y0
    while y < y1:
        segs.append(("l", (x, y), (x, min(y + dash, y1))))
        y += dash + gap
    return _draw(layer, *segs)


class Page:
    def __init__(self, drawings):
        self.drawings, self.words, self.width, self.height = list(drawings), [], 4000.0, 3000.0
        self.directed_word_boxes = []


class VP:
    def __init__(self, bbox):
        self.drawing_bbox = self.bbox = bbox
        self.verified = True
        self.pt_per_in = Q
        self.title = "FIRST FLOOR PLAN"
        self.scale_text = '1/4" = 1\'-0"'
        self.refusal = ""
        self.note = None


class Sheet:
    def __init__(self, *vps):
        self.viewports = list(vps)

    def at(self, x, y):
        hits = [v for v in self.viewports
                if v.drawing_bbox[0] <= x <= v.drawing_bbox[2] and v.drawing_bbox[1] <= y <= v.drawing_bbox[3]]
        return hits[0] if len(hits) == 1 else None


def read(drawings):
    from lib import plan_walls as pw
    wall = [solid("A-WALL", 100, 100, 900), solid("A-WALL", 100 + 6 * Q, 100, 900)]
    return pw.floor_walls(Page(wall + list(drawings)), scale_sheet=Sheet(VP((0, 0, 4000, 3000))),
                          legend_thickest_in=12.0)


def asked(res):
    return [u["layer"] for u in res.get("unlisted_layers") or []]


def named(res):
    return [(n.get("layer"), n["why"]) for n in res.get("not_counted") or [] if n.get("layer")]


class ADashedOpeningIsNamed(unittest.TestCase):

    def test_a_dashed_pair_on_an_open_layer_is_an_opening_not_counted(self):
        res = read([dashed("A-Wall-Open", 400, 200, 600), dashed("A-Wall-Open", 400 + 5 * Q, 200, 600)])
        self.assertEqual(asked(res), [])
        got = named(res)
        self.assertEqual([g[0] for g in got], ["A-Wall-Open"])
        self.assertTrue(got[0][1].startswith("opening, not counted"), got)
        from lib import plan_walls as pw
        rows = pw.wall_rows(res, {"sheet_number": "A-101", "sheet_title": "FIRST FLOOR PLAN", "page_number": 5})
        self.assertTrue(any(str(r["payload"].get("why", "")).startswith("opening, not counted") for r in rows))

    def test_a_solid_pair_on_an_open_layer_is_still_asked(self):
        res = read([solid("A-Wall-Open", 400, 200, 600), solid("A-Wall-Open", 400 + 5 * Q, 200, 600)])
        self.assertEqual(asked(res), ["A-Wall-Open"])
        self.assertEqual(named(res), [])

    def test_a_dashed_pair_on_a_layer_not_named_open_is_still_asked(self):
        res = read([dashed("A-WALL-ABOVE", 400, 200, 600), dashed("A-WALL-ABOVE", 400 + 5 * Q, 200, 600)])
        self.assertEqual(asked(res), ["A-WALL-ABOVE"])
        self.assertEqual(named(res), [])

    def test_a_row_of_boxes_is_no_dashed_line(self):
        # columns of one size at one spacing on a layer of their own: closed boxes, never one long wall
        def box(x, y, w, h):
            return _draw("S-MISC", ("l", (x, y), (x + w, y)), ("l", (x, y + h), (x + w, y + h)),
                         ("l", (x, y), (x, y + h)), ("l", (x + w, y), (x + w, y + h)))
        res = read([box(200 + i * 27, 400, 13.5, 9) for i in range(20)])
        self.assertEqual(asked(res), [])
        self.assertTrue(named(res)[0][1].startswith("boxes: "), named(res))

    def test_the_open_words_are_a_closed_list(self):
        from lib import plan_walls as pw
        for name, want in (("A-Wall-Open", True), ("A-WALL-OPENING", True), ("OPENINGS", True), ("A-OPEN", True),
                           ("A-WALL-OPENER", False), ("REOPEN", False), ("A-WALL-PEN", False), ("A-WALL", False)):
            self.assertEqual(pw.is_opening_layer(name), want, name)

    def test_random_dashes_and_solids(self):
        # over random dash patterns, gaps and solid/dashed mixes: named iff BOTH the name says open and most of the
        # layer's ink is dashed; asked otherwise
        rng = random.Random(1223)
        bad = []
        for n in range(80):
            dash, gap = rng.uniform(3.0, 16.0), rng.uniform(1.5, 12.0)
            is_open = rng.random() < 0.5
            is_dashed = rng.random() < 0.5
            layer = "A-Wall-Open" if is_open else "A-WALL-HEAD"
            y, t = rng.uniform(300, 2000), rng.choice((3.5, 4.0, 5.0, 6.0))
            x0, x1 = rng.uniform(200, 800), rng.uniform(1100, 1900)
            if is_dashed:
                ink = [dashed(layer, y, x0, x1, dash, gap), dashed(layer, y + t * Q, x0, x1, dash, gap),
                       vdashed(layer, x0, y + 50, y + 400, dash, gap), vdashed(layer, x0 + t * Q, y + 50, y + 400, dash, gap)]
            else:
                ink = [solid(layer, y, x0, x1), solid(layer, y + t * Q, x0, x1)]
            res = read(ink)
            want_named = is_open and is_dashed
            if want_named != bool(named(res)) or want_named == bool(asked(res)):
                bad.append((n, layer, is_dashed, round(dash, 1), round(gap, 1), asked(res), named(res)[:1]))
        self.assertEqual(bad[:5], [], f"{len(bad)} of 80")


if __name__ == "__main__":
    unittest.main()
