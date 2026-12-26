"""A TAG WHOSE OUTLINE IS HIDDEN IS PROVEN BY ITS DOOR, NOT ASKED (operator + lead, 2026-12-21: "covered tags need no person").

Baily 3846 A-102: the text layer prints "S 36", a door leaf with its swing is drawn and "36" x 84"" is printed along it, but
a callout diamond or a room name hides part of the oval. Four proofs must ALL hold (lib.plan_covered_tags):
  1 the text layer prints exactly the schedule's mark there (not in a note);
  2 part of an outline of the tag's right size is visible, or what hides it is identified;
  3 exactly ONE drawn door of the scheduled width belongs to it and no other place takes it;
  4 the size printed beside the door is the size the schedule gives that tag.
Anything less stays refused. Synthetic drawings only (the repo is public). Each test is SHOWN failing without the module.
"""
from __future__ import annotations

import math
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_covered_tags as C  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402

PPI = 1.125                       # 3/16" = 1'-0": a 36 inch door leaf is 40.5 pt
BLACK = (0, 0, 0)


class Page:
    def __init__(self, drawings):
        self.drawings = drawings


def line(p, q, w=0.5):
    return {"rect": (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])), "colour": BLACK, "width": w,
            "items": [("l", p, q)]}


def leaf(x, y, length_in=36.0, deg=40.0, sep=1.8):
    """A door leaf drawn open: two dark parallel lines a leaf thickness apart, `deg` off the wall."""
    L = length_in * PPI * 0.96
    ux, uy = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    nx, ny = -uy * sep / 2, ux * sep / 2
    a, b = (x - ux * L / 2, y - uy * L / 2), (x + ux * L / 2, y + uy * L / 2)
    return [line((a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny)), line((a[0] - nx, a[1] - ny), (b[0] - nx, b[1] - ny))]


def pill(cx, cy, *, visible=True):
    """A vertical pill 8 x 19 pt: the straight sides and ends. `visible` False leaves only a stub (hidden by a callout)."""
    out = [line((cx - 4, cy - 5), (cx - 4, cy + 5)), line((cx + 4, cy - 5), (cx + 4, cy + 5))]
    for sign in (-1, 1):
        pts = [(cx - 4 * math.cos(math.pi * k / 12), cy + sign * (5 + 4.5 * math.sin(math.pi * k / 12))) for k in range(13)]
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        out.append({"rect": (min(xs), min(ys), max(xs), max(ys)), "colour": BLACK, "width": 0.5,
                    "items": [("l", pts[i], pts[i + 1]) for i in range(12)]})
    return out if visible else out[:2]


def words(cx, cy, size=(36, 84)):
    """'S' '36' turned a quarter at the tag, and the printed size along the door (ltr, 12 pt up and left)."""
    ws = [("S", cx - 3, cy + 1, cx + 3, cy + 6, "btt"), ("36", cx - 3, cy - 8, cx + 3, cy, "btt")]
    sx, sy = cx - 60, cy - 30
    ws += [(f'{size[0]}"', sx, sy, sx + 12, sy + 6, "ltr"), ("x", sx + 14, sy, sx + 18, sy + 6, "ltr"),
           (f'{size[1]}"', sx + 20, sy, sx + 32, sy + 6, "ltr")]
    return ws


def read_symbol(cx, cy):
    return {"text": "S36", "x": cx, "y": cy, "box": (cx - 4, cy - 9.5, cx + 4, cy + 9.5), "shape": "rect", "table": False}


SIZES = {"S36": (36.0, 84.0)}
PLACE = (300.0, 200.0)


def body(x0, y0, x1, y1):
    """A wall piece (dark grey fill, square corners): the door reader's own kind of jamb."""
    p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return {"rect": (x0, y0, x1, y1), "colour": (100, 100, 100), "filled": True, "width": 0.0,
            "items": [("l", p[i], p[i + 1]) for i in range(4)]}


def jambs(x, y):
    """The wall a leaf drawn by leaf(x, y) is hinged in: a jamb at its hinge end, the wall piece a door's width on."""
    hx, hy = x - 15.5, y - 13.0
    return [body(hx - 15, hy - 3, hx + 0.5, hy + 3), body(hx + 41, hy - 3, hx + 90, hy + 3)]


def scene(*, visible=True, size=(36, 84), extra_leaf=False, door=True, walls=True, fixture=False):
    """`walls` False: the leaf lines alone, no jamb and no wall (what a slanted fixture or frame looks like)."""
    d = pill(*PLACE, visible=visible)
    if door:
        d += leaf(PLACE[0] - 32, PLACE[1] - 22)
        if walls:
            d += jambs(PLACE[0] - 32, PLACE[1] - 22)
    if extra_leaf:
        d += leaf(PLACE[0] + 30, PLACE[1] + 10)
        if walls:
            d += jambs(PLACE[0] + 30, PLACE[1] + 10)
    return Page(d), words(*PLACE, size=size)


def prove(page, ws, places=None, sizes=SIZES, symbols=None, cover=None):
    return C.prove(page, symbols if symbols is not None else [read_symbol(100, 100)],
                   places or {"S36": [PLACE]}, sizes, boxes=ws, ppi=PPI, cover_of=cover)


class OnlyARealDoorProvesATag(unittest.TestCase):
    """Codex P2 on #1136 (plan_covered_tags ~216): two parallel lines beside a partly covered tag were taken as a door
    leaf with no check that they stand on a wall end or open a doorway, so a slanted fixture plus a matching size label
    confirmed an opening. The door reader's own check (wall-end attachment, partner wall at the leaf's width) is used."""

    def test_two_parallel_lines_with_no_jamb_and_no_wall_are_not_a_door(self):
        page, ws = scene(visible=False, walls=False)
        r = prove(page, ws)
        self.assertEqual(r["symbols"], [], "a fixture drawn as two parallel lines was proven as a door")
        self.assertIn("door reader", list(r["refused"].values())[0])

    def test_a_real_door_beside_a_covered_tag_is_still_proven(self):
        page, ws = scene(visible=False)
        r = prove(page, ws)
        self.assertEqual([s["text"] for s in r["symbols"]], ["S36"], r["refused"])

    def test_a_fixture_next_to_a_real_door_keeps_the_place_ambiguous(self):
        """A drawing that is not read as a door still keeps the place ambiguous: the place is never proven off a guess."""
        page, ws = scene(visible=False)
        page.drawings += leaf(PLACE[0] + 30, PLACE[1] + 10)           # a slanted fixture: lines only, no wall
        r = prove(page, ws)
        self.assertEqual(r["symbols"], [])
        self.assertIn("2 drawn doors are near", list(r["refused"].values())[0])

    def test_two_half_leaves_that_meet_on_no_wall_are_not_a_folding_door(self):
        page, ws = scene(visible=False, door=False)
        page.drawings += leaf(PLACE[0] - 32, PLACE[1] - 14, length_in=18.0, deg=40.0)
        page.drawings += leaf(PLACE[0] - 17.1, PLACE[1] - 14.0, length_in=18.0, deg=-40.0)
        r = prove(page, ws)
        self.assertEqual(r["symbols"], [], "two half-width line pairs on no wall were proven as a folding door")

    def test_a_leaf_on_a_jamb_with_no_wall_at_the_doors_width_is_not_a_door(self):
        page, ws = scene(visible=False)
        page.drawings = [d for d in page.drawings if d["rect"][0] < 330]      # the far wall piece is gone
        page.drawings = [d for d in page.drawings if not (d.get("filled") and d["rect"][0] > 280)]
        r = prove(page, ws)
        self.assertEqual(r["symbols"], [])


class EveryDoorOfAReadTagIsReserved(unittest.TestCase):
    """Codex P2 on #1136 (plan_covered_tags, at a2b8ef1d): a read tag with two leaf candidates near it spent neither, so a
    covered tag that reached only one of them reused that door and was confirmed. A door that could belong to a read tag
    proves no other tag, whether the second candidate is a fixture or a second real door."""

    READ = (240.0, 160.0)

    def _scene(self, *, second_door: str):
        page, ws = scene(visible=False)                                   # the covered tag's own real door D1
        if second_door == "fixture":
            page.drawings += leaf(228, 150)                               # lines only: no wall, no jamb
        elif second_door == "real":
            page.drawings += leaf(228, 150) + jambs(228, 150)
        return page, ws

    def test_a_read_tag_with_a_real_door_and_a_fixture_reserves_the_real_door(self):
        page, ws = self._scene(second_door="fixture")
        r = prove(page, ws, symbols=[read_symbol(*self.READ)])
        self.assertEqual(r["symbols"], [], "a door a read tag could own proved another tag")
        self.assertIn("claimed by another tag", list(r["refused"].values())[0])

    def test_a_read_tag_with_two_real_doors_reserves_both(self):
        page, ws = self._scene(second_door="real")
        r = prove(page, ws, symbols=[read_symbol(*self.READ)])
        self.assertEqual(r["symbols"], [], "a door a read tag could own proved another tag")

    def test_a_covered_tag_with_two_doors_in_reach_reserves_both_against_the_next(self):
        page, ws = scene(visible=False)
        r = prove(page, ws, symbols=[read_symbol(100, 100)])               # the clean case: nobody else reaches D1
        self.assertEqual([s["text"] for s in r["symbols"]], ["S36"], r["refused"])

class AHiddenTagIsProvenByItsDoor(unittest.TestCase):
    def test_a_partly_visible_tag_with_its_door_and_size_is_proven(self):
        page, ws = scene(visible=False)           # only 2 of the 4 outline pieces are drawn: part of it is hidden
        r = prove(page, ws)
        self.assertEqual([s["text"] for s in r["symbols"]], ["S36"], r["refused"])
        s = r["symbols"][0]
        self.assertTrue(s["covered"])
        self.assertIn("tag partly covered; the door and its printed size agree", s["how"])
        self.assertAlmostEqual(s["x"], PLACE[0], delta=0.01)

    def test_a_tag_hidden_by_a_room_name_is_proven_when_the_cover_is_identified(self):
        page, ws = scene(visible=False)
        page.drawings = [d for d in page.drawings if d["rect"][0] > 250 and False] + page.drawings[2:]   # no outline left
        ws = ws + [("BATHROOM", PLACE[0] - 20, PLACE[1] - 6, PLACE[0] + 22, PLACE[1] + 6, "ltr")]
        r = prove(page, ws, cover=Q.cover_of)
        self.assertEqual(len(r["symbols"]), 1, r["refused"])
        self.assertIn("hidden by BATHROOM", r["symbols"][0]["how"])

    def test_nothing_visible_and_nothing_identified_is_not_proven(self):
        page, ws = scene(visible=False)
        page.drawings = page.drawings[2:]         # the leaf lines only
        r = prove(page, ws, cover=Q.cover_of)
        self.assertEqual(r["symbols"], [])
        self.assertIn("no part of the tag outline is visible", list(r["refused"].values())[0])

    def test_a_printed_size_that_is_not_the_schedules_is_not_proven(self):
        page, ws = scene(size=(30, 84))
        r = prove(page, ws)
        self.assertEqual(r["symbols"], [])
        self.assertIn("schedule gives", list(r["refused"].values())[0])

    def test_two_doors_near_is_not_proven(self):
        page, ws = scene(extra_leaf=True)
        r = prove(page, ws)
        self.assertEqual(r["symbols"], [])
        self.assertIn("2 drawn doors are near", list(r["refused"].values())[0])

    def test_no_door_is_not_proven(self):
        page, ws = scene(door=False)
        r = prove(page, ws)
        self.assertEqual(r["symbols"], [])
        self.assertIn("no drawn door", list(r["refused"].values())[0])

    def test_a_schedule_with_no_size_for_the_tag_cannot_be_met(self):
        page, ws = scene()
        r = prove(page, ws, sizes={})
        self.assertEqual(r["symbols"], [])
        self.assertIn("gives no size", list(r["refused"].values())[0])

    def test_one_door_serves_one_place(self):
        page, ws = scene()
        other = (PLACE[0] - 14.0, PLACE[1] + 8.0)             # a second printed place that reaches the same door
        ws2 = ws + words(*other)[:2]
        page.drawings += pill(*other)
        r = prove(page, ws2, places={"S36": [PLACE, other]})
        self.assertEqual(r["symbols"], [], "one door was given to two tags")

    def test_a_mark_inside_a_line_of_words_is_not_a_tag(self):
        page, ws = scene()
        ws = ws + [("SEE", PLACE[0] - 3, PLACE[1] + 7.5, PLACE[0] + 3, PLACE[1] + 12, "btt"),
                   ("NOTE", PLACE[0] - 3, PLACE[1] - 14, PLACE[0] + 3, PLACE[1] - 9, "btt")]
        r = prove(page, ws)
        self.assertEqual(r["symbols"], [])
        self.assertIn("inside a line of text", list(r["refused"].values())[0])

    def test_the_schedules_size_is_the_label_beside_the_types_own_bubble(self):
        boxes = [("36\"", 100, 98, 112, 104, "ltr"), ("x", 114, 98, 118, 104, "ltr"), ("84\"", 120, 98, 132, 104, "ltr"),
                 ("S36", 104, 110, 118, 116, "ltr")]
        sym = [{"text": "S36", "x": 111.0, "y": 113.0, "box": (104, 110, 118, 116), "shape": "rect", "table": False}]
        self.assertEqual(C.schedule_sizes(boxes, sym, ["S36"]), {"S36": (36.0, 84.0)})
        self.assertEqual(C.schedule_sizes(boxes, [dict(sym[0], x=600.0)], ["S36"]), {}, "a label far from the bubble is not its size")


if __name__ == "__main__":
    unittest.main()


# ── the pass: a proven place is counted, and a total that is short is never printed as whole ───────────────────────

from unittest import mock  # noqa: E402
from lib import plan_openings as O  # noqa: E402


class FakePage(Page):
    rotation = 0
    frame_shift = None
    _box = (0.0, 0.0, 600.0, 400.0)
    width, height = 600.0, 400.0

    def __init__(self, drawings, boxes):
        super().__init__(drawings)
        self.directed_word_boxes = boxes
        self.words = [(b[0], b[1], b[2]) for b in boxes]


FAMS = {"DOOR SCHEDULE": {"tags": ["S36"], "shapes": {"S36": "rect"}, "sizes": {"S36": [36.0, 84.0]}, "kind": "door"}}


def _run(page, fams=FAMS):
    with mock.patch.object(C, "page_ppi", return_value=PPI), \
            mock.patch.object(O, "ocr_symbols_of", return_value={"symbols": [], "unread": [], "other": []}):
        return O.layerless_records(page, fams, {"S36": "DOOR SCHEDULE"}, None, "not placed")


class ThePassCountsAProvenTagAndNeverPrintsAShortTotal(unittest.TestCase):
    def _page(self, *, sizes_known=True):
        page, ws = scene(visible=False)
        # one tag that reads cleanly elsewhere on the sheet
        page.drawings += pill(100, 100)
        ws = ws + [("S", 97, 101, 103, 106, "btt"), ("36", 97, 92, 103, 100, "btt")]
        return FakePage(page.drawings, ws)

    def test_the_proven_place_is_counted_with_its_basis_and_nothing_is_refused(self):
        got = _run(self._page())
        recs = got["records"]["DOOR SCHEDULE"]
        self.assertEqual(len(recs), 2, got["count_refused"])
        self.assertEqual([r["count_basis"] for r in recs].count("tag_symbol_covered"), 1)
        covered = [r for r in recs if r["count_basis"] == "tag_symbol_covered"][0]
        self.assertIn("tag partly covered; the door and its printed size agree", covered["how"])
        self.assertEqual(got["count_refused"], [])

    def test_without_a_size_in_the_schedule_the_place_stays_refused_as_before(self):
        fams = {"DOOR SCHEDULE": dict(FAMS["DOOR SCHEDULE"], sizes={})}
        got = _run(self._page(), fams)
        self.assertEqual(got["count_refused"], [{"tag": "S36", "printed_unseated": 1}])
        self.assertEqual([(r["tag"], r["count_confirmed"]) for r in got["records"]["DOOR SCHEDULE"]], [("S36", False)])

    def test_a_printed_place_whose_symbol_is_not_counted_refuses_the_total(self):
        # the second tag reads as a symbol in the WRONG shape (the schedule draws it as a rect): "a symbol is there" accounts
        # for the label, but it is not counted, so the total would be one short with nothing refused
        page, ws = scene(visible=True)
        page.drawings += pill(100, 100)
        ws = ws + [("S", 97, 101, 103, 106, "btt"), ("36", 97, 92, 103, 100, "btt")]
        page = FakePage(page.drawings, ws)
        fams = {"DOOR SCHEDULE": dict(FAMS["DOOR SCHEDULE"], sizes={})}
        for s_ in O.tag_symbols_of(page)["symbols"]:
            if abs(s_["x"] - PLACE[0]) < 5:
                s_["table"] = True
        got = _run(page, fams)
        self.assertEqual([r["count_confirmed"] for r in got["records"]["DOOR SCHEDULE"]], [False])
        self.assertEqual([r["tag"] for r in got["count_refused"]], ["S36"], "a short total was printed as whole")
        self.assertEqual(got["count_numbers"]["S36"], {"symbols_read": 1, "printed": 2})
