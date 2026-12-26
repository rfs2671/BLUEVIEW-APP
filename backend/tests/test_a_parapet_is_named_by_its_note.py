"""A PARAPET IS NAMED BY ITS OWN PRINTED NOTE (ruled 2026-12-23, walls on any set; lib.plan_walls.floor_walls,
lib.plan_takeoff_trades.wall_lines).

A roof plan draws its parapets on the wall layer like any wall, with no wall-type tag: they were counted under "type not
shown" (layered set A's upper floors: 138.8 ft on one floor, 368.6 ft on the roof). The drawing names them in a note -
"3'-6" HIGH PARAPET WITH METAL CAP & FLASHING AS PER ..." - whose leader ends in an arrowhead on the wall.

  1. A WALL THE NOTE REACHES IS A PARAPET: by the note's leader (a line from the note whose far end carries an
     arrowhead, the arrow's tip on the wall), or by the note's word written on the wall itself. It becomes its own
     "Parapet" line, with the printed height when the note prints one ("3'-6" HIGH": 42 in).
  2. A PARAPET-LOOKING WALL WITH NO NOTE STAYS UNTYPED. Nothing is a parapet by its thickness or its place.
  3. A LINE FROM THE NOTE WITH NO ARROWHEAD IS NOT A LEADER: a hatch clipped around the note's text starts at the note
     and runs to a wall too.
  4. THE NOTE'S HEAD WORDS ARE A CLOSED VOCABULARY: [height [HIGH]] PARAPET [WALL] [WITH ...]. "PARAPET ABOVE" names
     nothing; the note is listed as not read, with its words.
  5. NEVER A WALL AREA FROM FLOOR TO FLOOR: the Parapet line is length only; no square feet are made for it.

INVARIANT, over random layouts: a wall is a parapet exactly when a known note's arrow tip, or its word, lies on it; and
every wall's length is in exactly one of typed, untyped, ambiguous, parapet.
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
WALL = "A-WALL"
NOTE_LAYER = "DIMENSION"
H = 9.0                     # text height (points)


def _seg(x1, y1, x2, y2):
    return ("l", (x1, y1), (x2, y2))


def _draw(layer, *segs, filled=False):
    xs = [v for s in segs for v in (s[1][0], s[2][0])]
    ys = [v for s in segs for v in (s[1][1], s[2][1])]
    return {"layer": layer, "items": list(segs), "rect": (min(xs), min(ys), max(xs), max(ys)), "colour": (0, 0, 0),
            "filled": filled, "width": 0.0}


def h_band(y, x0, x1, t_in, layer=WALL):
    return [_draw(layer, _seg(x0, y, x1, y)), _draw(layer, _seg(x0, y + t_in * Q, x1, y + t_in * Q))]


def v_band(x, y0, y1, t_in, layer=WALL):
    return [_draw(layer, _seg(x, y0, x, y1)), _draw(layer, _seg(x + t_in * Q, y0, x + t_in * Q, y1))]


class Page:
    def __init__(self, drawings, boxes=(), width=4000.0, height=3000.0):
        self.drawings, self.width, self.height = list(drawings), width, height
        self.directed_word_boxes = list(boxes)
        self.words = [(t, (a + c) / 2, (b + d) / 2) for t, a, b, c, d, _dir in boxes]


class VP:
    def __init__(self, bbox, title="ROOF PLAN"):
        self.drawing_bbox = self.bbox = bbox
        self.verified = True
        self.pt_per_in = Q
        self.title = title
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


def note_lines(x, y, lines):
    """Word boxes of a note whose first line's top-left is (x, y): [(text, x0, top, x1, bottom, "ltr")]."""
    out = []
    for n, line in enumerate(lines):
        cx, top = x, y + n * (H + 4.0)
        for word in line.split():
            w = 6.0 * len(word)
            out.append((word, cx, top, cx + w, top + H, "ltr"))
            cx += w + 3.5
    return out


def leader(start, end, tip, arrow=True, layer=NOTE_LAYER, underline_to=None):
    """A leader from `start` (at the note) to `end`, its arrowhead's tip at `tip`: [drawings]. A leader drawn as one
    polyline with the note's underline when `underline_to` is given."""
    segs = [_seg(end[0], end[1], start[0], start[1])]
    if underline_to is not None:
        segs.append(_seg(start[0], start[1], underline_to, start[1]))
    out = [_draw(layer, *segs)]
    if arrow:
        dx, dy = tip[0] - end[0], tip[1] - end[1]
        nx, ny = -dy * 0.25, dx * 0.25
        a, b = (end[0] + nx, end[1] + ny), (end[0] - nx, end[1] - ny)
        out.append(_draw(layer, _seg(a[0], a[1], tip[0], tip[1]), _seg(tip[0], tip[1], b[0], b[1]),
                         _seg(b[0], b[1], a[0], a[1]), filled=True))
    return out


def parapet_note(x, y, tip, head="3'-6\" HIGH PARAPET", arrow=True, rest=("WITH METAL CAP &", "FLASHING AS PER")):
    """A note at (x, y) whose leader leaves its first line's bottom-left corner and ends with its arrow's tip at `tip`."""
    boxes = note_lines(x, y, [head, *rest])
    start = (x - 2.0, y + H)
    k = 7.0 / max(1.0, ((tip[0] - start[0]) ** 2 + (tip[1] - start[1]) ** 2) ** 0.5)
    end = (tip[0] - (tip[0] - start[0]) * k, tip[1] - (tip[1] - start[1]) * k)
    return leader(start, end, tip, arrow=arrow, underline_to=x + 120.0), boxes


def read(drawings, boxes=()):
    from lib import plan_walls as pw
    return pw.floor_walls(Page(drawings, boxes), scale_sheet=Sheet(VP((0, 0, 4000, 3000))), legend_thickest_in=12.0)


def by_status(res, status):
    return [w for w in res["walls"] if w["status"] == status]


def _rows(res):
    from lib import plan_walls as pw
    page = {"page_id": "p9", "file_id": "f1", "file_name": "AR.pdf", "page_number": 9, "sheet_number": "A-109",
            "sheet_title": "ROOF PLAN", "file_hash": "h1"}
    return pw.wall_rows(res, page, track="filed")


def _takeoff(rows):
    from lib import plan_takeoff_trades as tt
    return tt.wall_lines(rows, [], {}, layer_answers={})


# a roof: the parapet (8") on the south, and a second 8" wall on the north that nothing names
SOUTH = h_band(1000, 200, 1400, 8)
NORTH = h_band(400, 200, 1400, 8)


class ANoteNamesItsWall(unittest.TestCase):

    def test_the_wall_the_leaders_arrow_reaches_is_a_parapet_with_the_printed_height(self):
        dr, boxes = parapet_note(300, 900, tip=(292.0, 1000.0))
        res = read(SOUTH + NORTH + dr, boxes)
        par = by_status(res, "parapet")
        self.assertEqual(len(par), 1, [(w["status"], w["center_pt"]) for w in res["walls"]])
        w = par[0]
        self.assertAlmostEqual(w["center_pt"], 1006.0, delta=0.6)
        self.assertEqual(w["parapet"]["height_in"], 42.0)
        self.assertEqual(w["parapet"]["how"], "leader")
        self.assertIn("PARAPET", w["parapet"]["note"])
        self.assertAlmostEqual(res["parapet_lf"], w["lf"], places=2)
        # the wall nothing names stays untyped, and the parapet's feet are in no other figure
        self.assertEqual([round(x["center_pt"]) for x in by_status(res, "untyped")], [406])
        self.assertAlmostEqual(res["untyped_lf"], by_status(res, "untyped")[0]["lf"], places=2)

    def test_a_note_set_just_under_its_wall_has_a_short_leader(self):
        dr, boxes = parapet_note(300, 1016, tip=(296.0, 1012.0))
        res = read(SOUTH + NORTH + dr, boxes)
        par = by_status(res, "parapet")
        self.assertEqual([round(w["center_pt"]) for w in par], [1006], res["parapet_notes"])

    def test_the_word_written_on_the_wall_names_it_and_no_height_is_made_up(self):
        boxes = [("PARAPET", 600.0, 1001.5, 642.0, 1010.5, "ltr")]
        res = read(SOUTH + NORTH, boxes)
        par = by_status(res, "parapet")
        self.assertEqual(len(par), 1)
        self.assertEqual(par[0]["parapet"]["how"], "written on it")
        self.assertIsNone(par[0]["parapet"]["height_in"])

    def test_a_parapet_looking_wall_with_no_note_stays_untyped(self):
        res = read(SOUTH + NORTH)
        self.assertEqual(by_status(res, "parapet"), [])
        self.assertEqual(res.get("parapet_lf", 0.0), 0.0)
        self.assertEqual(len(by_status(res, "untyped")), 2)

    def test_a_line_with_no_arrowhead_is_not_a_leader(self):
        dr, boxes = parapet_note(300, 900, tip=(292.0, 1000.0), arrow=False)
        res = read(SOUTH + NORTH + dr, boxes)
        self.assertEqual(by_status(res, "parapet"), [])
        notes = res["parapet_notes"]
        self.assertEqual(len(notes), 1)
        self.assertIsNone(notes[0]["wall"])
        self.assertIn("reaches no wall", notes[0]["why"])

    def test_a_note_whose_head_words_are_not_all_known_names_nothing(self):
        for head in ("PARAPET ABOVE", "LOW PARAPET", "3'-6\" HIGH PARAPET BEYOND"):
            dr, boxes = parapet_note(300, 900, tip=(292.0, 1000.0), head=head, rest=())
            res = read(SOUTH + NORTH + dr, boxes)
            self.assertEqual(by_status(res, "parapet"), [], head)
            self.assertEqual(len(res["parapet_notes"]), 1, head)
            self.assertIn("not all known", res["parapet_notes"][0]["why"], head)

    def test_a_general_note_that_mentions_parapets_is_text_not_a_note(self):
        boxes = note_lines(300, 600, ["2. AREAS OCCUPIED BY TOWERS, PARAPETS, GUARDRAILS AND APPURTENANCES."])
        res = read(SOUTH + NORTH, boxes)
        self.assertEqual(res["parapet_notes"], [])
        self.assertEqual(by_status(res, "parapet"), [])

    def test_an_arrow_at_a_corner_of_two_walls_names_neither(self):
        dr, boxes = parapet_note(300, 900, tip=(203.0, 1003.0))
        res = read(SOUTH + v_band(200, 400, 1012, 8) + dr, boxes)
        self.assertEqual(by_status(res, "parapet"), [])
        self.assertIn("walls", res["parapet_notes"][0]["why"])


class TheParapetLine(unittest.TestCase):

    def test_the_takeoff_has_a_parapet_line_in_feet_and_no_area(self):
        dr, boxes = parapet_note(300, 900, tip=(292.0, 1000.0))
        res = read(SOUTH + NORTH + dr, boxes)
        rows = _rows(res)
        wall_rows = [r for r in rows if (r.get("payload") or {}).get("kind") == "wall"]
        self.assertEqual(sorted(r["status"] for r in wall_rows), ["parapet", "untyped"])
        t = _takeoff(rows)
        par = [l for l in t.lines if l.item.startswith("Parapet")]
        self.assertEqual(len(par), 1, [(l.item, l.basis, l.qty) for l in t.lines])
        self.assertEqual(par[0].item, "Parapet, 3'-6\" high")
        self.assertEqual(par[0].basis, "Gross LF (parapet)")
        self.assertEqual(par[0].unit, "LF")
        self.assertAlmostEqual(par[0].qty, by_status(res, "parapet")[0]["lf"], places=1)
        self.assertFalse([l for l in t.lines + t.refused if l.item.startswith("Parapet") and l.unit == "SF"])
        ut = [l for l in t.lines if l.item == "Walls, type not shown"]
        self.assertEqual(len(ut), 1)
        self.assertAlmostEqual(ut[0].qty, by_status(res, "untyped")[0]["lf"], places=1)

    def test_a_note_that_reaches_no_wall_is_named_in_the_takeoff(self):
        dr, boxes = parapet_note(300, 900, tip=(292.0, 1000.0), arrow=False)
        t = _takeoff(_rows(read(SOUTH + dr, boxes)))
        named = [l for l in t.refused if l.item == "Parapet note"]
        self.assertEqual(len(named), 1)
        self.assertIn("reaches no wall", named[0].reason)


class TheRuleOverRandomLayouts(unittest.TestCase):

    def test_a_wall_is_a_parapet_exactly_when_a_note_reaches_it(self):
        rnd = random.Random(20261223)
        for trial in range(40):
            dr, boxes, walls = [], [], []
            for i in range(rnd.randint(2, 5)):
                y = 300 + i * 400
                t_in = rnd.choice([6, 8, 10])
                x0, x1 = 200 + rnd.randint(0, 50), 1200 + rnd.randint(0, 400)
                dr += h_band(y, x0, x1, t_in)
                walls.append((y, y + t_in * Q, x0, x1))
            named = set()
            for i, (y0, y1, x0, x1) in enumerate(walls):
                if rnd.random() < 0.5:
                    continue
                tip = (rnd.uniform(x0 + 20, x0 + 200), y0 if rnd.random() < 0.5 else rnd.uniform(y0 + 1, y1 - 1))
                arrow = rnd.random() < 0.75
                d, b = parapet_note(x0 + 100, y0 - 120, tip=tip, arrow=arrow)
                dr += d
                boxes += b
                if arrow:
                    named.add(i)
            res = read(dr, boxes)
            got = {i for i, (y0, y1, _a, _b) in enumerate(walls)
                   for w in by_status(res, "parapet") if abs(w["center_pt"] - (y0 + y1) / 2) < 1.0}
            self.assertEqual(got, named, trial)
            total = sum(w["lf"] for w in res["walls"])
            parts = (sum(res["by_type"].values()) + res["untyped_lf"] + res["ambiguous_lf"] + res["parapet_lf"])
            self.assertAlmostEqual(total, parts, places=1)


if __name__ == "__main__":
    unittest.main()
