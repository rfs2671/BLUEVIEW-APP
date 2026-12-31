"""A RISER ON A SHEET WITH NO LAYER NAMES IS FOLLOWED BY INK (lane CLASH_PIPES, 2026-12-21).

Baily's plumbing plans (P-301 to P-305) carry no layer names. Every stack tag was
refused ("the leader line runs into too many other lines to follow") and no riser
was placed, because the grey architectural underlay and the black annotation shared
the one layer "". What the sheets draw: a split circle with a ring, a black leader,
a SOLID arrowhead 20pt long, and at its tip a tight row of small circles, one per
pipe; real PDF text beside the tag names the pipes ("CW UP & DN").

  * the walk follows the leader's INK (colour), so the underlay is not the leader
  * a solid slender arrowhead may be 30pt long on such a sheet; a long stroked or
    layered head is still refused
  * the stack is the ROW of circles the arrow points at: one row per circle,
    the same row shape (footprint_arch {type circle, x, y, r})
  * the system of a circle is named ONLY when the drawing proves which is which:
    the note lists the group's systems, each circle's own `system` stays None
  * the row says whether its radius is a drawn symbol or a printed pipe size
  * a tag printed as real text is read from the text; strokes are voted strictly
  * one drawing titled for floors 5, 6, 7 pairs with the plan titled for the same
    floors and is labelled typical

Synthetic drawings only. Each test reaches lib.plan_stacks through `_ps()`, so a
tree without the change fails by assertion.
"""
from __future__ import annotations

import math
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from tests.test_a_stack_is_the_pipe_its_tag_points_at import (   # noqa: E402
    _ps, _arc, _circle, _line, _poly, _rect, _width)

BLACK, GREY = (0, 0, 0), (153, 153, 153)


def _ink(d, colour, width=0.72, filled=False):
    d = dict(d)
    d.update(colour=colour, width=width, filled=filled, layer="")
    return d


class _Page:
    directed_word_boxes = ()

    def __init__(self, drawings, words=(), width=2592.0, height=1728.0):
        self.drawings = drawings
        self.words = list(words)
        self.width, self.height = width, height


def _filled_tri(a, b, c):
    items = [("l", a, b), ("l", b, c), ("l", c, a)]
    return {"items": items, "rect": _rect(items), "colour": BLACK, "width": 0.0, "filled": True,
            "layer": ""}


def _polygon_circle(cx, cy, r, n=20):
    pts = [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n))
           for k in range(n)]
    items = [("l", pts[k], pts[(k + 1) % n]) for k in range(n)]
    return {"items": items, "rect": _rect(items), "colour": BLACK, "width": 1.86, "filled": False,
            "layer": ""}


TAG = (400.0, 400.0)
R_TAG = 16.65


def _tag_ink(cx, cy):
    """A split circle (ring 20.3, tag 16.65, diameter, a P above, a 1 below) in black,
    its ring also drawn as a FILLED polygon the way the PL set draws it."""
    ring = []
    n = 60
    for k in range(n):
        a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
        o0 = (cx + 20.3 * math.cos(a0), cy + 20.3 * math.sin(a0))
        o1 = (cx + 20.3 * math.cos(a1), cy + 20.3 * math.sin(a1))
        i0 = (cx + R_TAG * math.cos(a0), cy + R_TAG * math.sin(a0))
        ring += [("l", i0, o0), ("l", o0, o1), ("l", o1, i0)]
    ring_d = {"items": ring, "rect": _rect(ring), "colour": BLACK, "width": 0.0, "filled": True,
              "layer": ""}
    top = _poly([(cx - 2, cy - 8), (cx, cy - 2.5), (cx + 2, cy - 8)], "")
    bot = _poly([(cx - 1, cy + 4), (cx, cy + 3), (cx, cy + 10)], "")
    return [_ink(_circle(cx, cy, 20.3, ""), BLACK), _ink(_circle(cx, cy, R_TAG, ""), BLACK),
            _ink(_line((cx - R_TAG, cy), (cx + R_TAG, cy), ""), BLACK), ring_d,
            _ink(top, BLACK), _ink(bot, BLACK)]


def _lattice(x0, y0, n=14, step=6.0):
    """A grey lattice (the underlay) whose strokes touch the leader's path: on one
    layer "" this is the walk that never ends."""
    out = []
    for i in range(n):
        for j in range(n):
            x, y = x0 + i * step, y0 + j * step
            if i + 1 < n:
                out.append(_ink(_line((x, y), (x + step, y), ""), GREY, 0.6))
            if j + 1 < n:
                out.append(_ink(_line((x, y), (x, y + step), ""), GREY, 0.6))
    return out


def _row_sheet(n_circles=4, words=(), polygon_at=None, tag=TAG, lattice=True):
    """A tag at `tag`; a black leader runs right 200pt to a SOLID 20pt arrowhead whose
    tip is on a vertical column of `n_circles` touching circles r 2.25 (spacing 5.6)."""
    cx, cy = tag
    ex = cx + 200.0
    tip = (ex + 20.0, cy)
    drawings = _tag_ink(cx, cy)
    drawings += [_ink(_line((cx + 13.0, cy), (ex, cy), ""), BLACK, 0.734),
                 _filled_tri((ex, cy - 3.4), tip, (ex, cy + 3.4))]
    col_x = tip[0] + 3.0
    top_y = cy - 5.6 * (n_circles - 1) / 2
    centres = []
    for k in range(n_circles):
        y = top_y + 5.6 * k
        centres.append((col_x, y))
        if polygon_at == k:
            drawings.append(_polygon_circle(col_x, y, 2.25))
        else:
            drawings.append(_ink(_circle(col_x, y, 2.25, ""), BLACK, 1.86))
    if lattice:
        drawings += _lattice(cx + 30.0, cy - 40.0, n=30)
    return _Page(drawings, words), centres


def _note_words(cx, cy, lines, side=-1):
    """The real text beside the tag, one word per token, 11.4pt apart."""
    out = []
    for i, line in enumerate(lines):
        y = cy - 10.0 + 11.4 * i
        toks = line.split()
        for k, t in enumerate(reversed(toks)):
            out.append((t, cx + side * (R_TAG + 9.0 + 9.0 * k), y))
    return out


NOTE4 = ["CW UP & DN", "S UP & DN", "V RISE & DN", "HW UP & DN"]


class Locate(unittest.TestCase):

    def test_a_leader_is_followed_by_its_ink_through_the_underlay(self):
        PS = _ps("locate")
        page, centres = _row_sheet(words=_note_words(*TAG, NOTE4))
        got = PS.locate(page)
        (t,) = got["tags"]
        (ld,) = t["leaders"]
        self.assertIsNone(t.get("leader_refused"), t.get("leader_refused"))
        self.assertIsNotNone(ld["stack"], ld["why"])

    def test_the_stack_is_the_whole_row_the_arrow_points_at(self):
        PS = _ps("locate")
        page, centres = _row_sheet(n_circles=4, polygon_at=2, words=_note_words(*TAG, NOTE4))
        (t,) = PS.locate(page)["tags"]
        st = t["leaders"][0]["stack"]
        self.assertEqual(len(st["circles"]), 4)
        got = sorted((round(c["x"], 1), round(c["y"], 1)) for c in st["circles"])
        self.assertEqual(got, sorted((round(x, 1), round(y, 1)) for x, y in centres))

    def test_a_filled_ring_is_not_a_leader_and_not_the_tags_number(self):
        PS = _ps("locate")
        page, _c = _row_sheet(words=_note_words(*TAG, NOTE4))
        (t,) = PS.locate(page)["tags"]
        # the ring is 180 filled segments: none of them is a stroke of the tag's lettering
        self.assertLessEqual(len(t["bottom"]), 3)

    def test_a_stroked_head_longer_than_a_head_is_still_not_one(self):
        PS = _ps("locate")
        page, _c = _row_sheet(words=_note_words(*TAG, NOTE4))
        for d in page.drawings:
            if d.get("filled") and len(d["items"]) == 3:
                d["filled"] = False            # the same triangle, stroked: the 9pt rule holds
        (t,) = PS.locate(page)["tags"]
        self.assertEqual(t["leaders"], [])

    def test_an_arrow_that_reaches_two_rows_equally_refuses(self):
        PS = _ps("locate")
        page, _c = _row_sheet(n_circles=1, words=_note_words(*TAG, ["CW UP & DN"]))
        # the one circle at the tip is replaced by two rows of one (different pens, so not one row)
        # either side of the arrow's line
        page.drawings = [d for d in page.drawings if not (len(d["items"]) == 4 and d.get("width") == 1.86)]
        x = TAG[0] + 223.0
        page.drawings.append(_ink(_circle(x, TAG[1] + 3.0, 2.25, ""), BLACK, 1.86))
        page.drawings.append(_ink(_circle(x, TAG[1] - 3.0, 2.25, ""), BLACK, 1.0))
        (t,) = PS.locate(page)["tags"]
        (ld,) = t["leaders"]
        self.assertIsNone(ld["stack"])
        self.assertIn("2 rows", ld["why"])

    def test_two_arrows_on_one_row_refuse_both(self):
        PS = _ps("locate")
        page, centres = _row_sheet(words=_note_words(*TAG, NOTE4))
        ex = TAG[0] + 200.0
        # a second tag whose leader reaches the same column from below
        cx2, cy2 = TAG[0], TAG[1] + 200.0
        page.drawings += _tag_ink(cx2, cy2)
        col_x, bottom_y = centres[0][0], centres[-1][1]
        page.drawings += [_ink(_line((cx2 + 13.0, cy2), (col_x, cy2), ""), BLACK, 0.734),
                          _ink(_line((col_x, cy2), (col_x, bottom_y + 24.0), ""), BLACK, 0.734),
                          _filled_tri((col_x - 3.4, bottom_y + 24.0), (col_x, bottom_y + 4.0),
                                      (col_x + 3.4, bottom_y + 24.0))]
        tags = PS.locate(page)["tags"]
        whys = [l["why"] for t in tags for l in t["leaders"] if not l["stack"]]
        self.assertTrue(any("same row" in w for w in whys), whys)


TIP = (TAG[0] + 220.0, TAG[1])


def _column(page, n, x, y0, pitch=5.6, extra_at=None):
    """`n` touching circles down from (x, y0); one more at `extra_at` pitches (a slot's gap)."""
    ys = [y0 + pitch * k for k in range(n)]
    if extra_at is not None:
        ys.append(y0 + pitch * (n - 1) + pitch * extra_at)
    for y in ys:
        page.drawings.append(_ink(_circle(x, y, 2.25, ""), BLACK, 1.86))
    return ys


class ArrowThatStopsShortOrLiesOver(unittest.TestCase):
    """Baily P-301: the arrows of P-14, P-16 and P-304's tag stop 7 to 9pt from a plain row of three
    circles (aimed at it, not into it); P-304's arrowhead lies ON its row. Read as the tag's row only
    when it is the one row near and the note's count equals the row's."""

    def _beside(self, notes, dy=6.0, second_row=False):
        PS = _ps("locate")
        page, _c = _row_sheet(n_circles=0, words=_note_words(*TAG, notes), lattice=False)
        _column(page, 3, TIP[0] + 3.0, TIP[1] + dy)
        if second_row:
            _column(page, 3, TIP[0] + 3.0, TIP[1] - dy - 11.2)
        (t,) = PS.locate(page)["tags"]
        return t["leaders"][0]

    def test_a_row_of_three_beside_the_tip_with_three_notes_is_the_tags(self):
        ld = self._beside(["CW UP", "S UP", "V RISE"])
        self.assertIsNotNone(ld["stack"], ld["why"])
        self.assertEqual(len(ld["stack"]["circles"]), 3)
        self.assertEqual(ld["stack"]["via"], "tip beside the row")

    def test_the_same_row_with_a_different_note_count_is_not_proven(self):
        ld = self._beside(["CW UP", "S UP"])
        self.assertIsNone(ld["stack"])
        self.assertIn("not proven", ld["why"])

    def test_two_rows_as_near_refuse(self):
        ld = self._beside(["CW UP", "S UP", "V RISE"], second_row=True)
        self.assertIsNone(ld["stack"])

    def test_a_row_too_far_from_the_tip_is_not_read(self):
        ld = self._beside(["CW UP", "S UP", "V RISE"], dy=14.0)
        self.assertIsNone(ld["stack"])

    def test_an_arrowhead_lying_over_the_row_names_it(self):
        PS = _ps("locate")
        page, _c = _row_sheet(n_circles=0, words=_note_words(*TAG, ["CW UP", "S UP", "V RISE"]),
                              lattice=False)
        _column(page, 3, TIP[0] - 9.0, TIP[1] - 5.6)          # behind the tip, under the head
        (t,) = PS.locate(page)["tags"]
        ld = t["leaders"][0]
        self.assertIsNotNone(ld["stack"], ld["why"])
        self.assertEqual(ld["stack"]["via"], "arrowhead over the row")


class ACircleApartFromTheRow(unittest.TestCase):
    """3 touching + 1 a slot apart = 4 notes (Baily P-5, P-9, P-19): the note's count is the proof."""

    def _go(self, notes, extra_at=2.0):
        PS = _ps("locate")
        page, _c = _row_sheet(n_circles=0, words=_note_words(*TAG, notes), lattice=False)
        _column(page, 3, TIP[0] + 3.0, TIP[1] - 5.6, extra_at=extra_at)
        (t,) = PS.locate(page)["tags"]
        return t["leaders"][0]["stack"]

    def test_four_notes_take_the_circle_a_slot_apart(self):
        st = self._go(["CW UP", "S UP", "V RISE", "ST UP"])
        self.assertEqual(len(st["circles"]), 4)
        self.assertEqual(st["apart_added"], 1)

    def test_three_notes_leave_it_out(self):
        st = self._go(["CW UP", "S UP", "V RISE"])
        self.assertEqual(len(st["circles"]), 3)

    def test_a_circle_two_slots_away_is_not_a_candidate(self):
        st = self._go(["CW UP", "S UP", "V RISE", "ST UP"], extra_at=3.0)
        self.assertEqual(len(st["circles"]), 3)


class Notes(unittest.TestCase):

    def _rows(self, n_circles, note_lines, reg_ok=True):
        PS = _ps("locate", "stack_rows")
        page, _c = _row_sheet(n_circles=n_circles, words=_note_words(*TAG, note_lines))
        tags = PS.locate(page)["tags"]
        reg = {"dx": 10.0, "dy": -5.0, "anchors": 9000, "usable": True}
        return PS.stack_rows("filed", {"sheet_number": "P-303.00", "page_id": "p"},
                             {"sheet_number": "A-103.00", "page_id": "a"}, tags, reg, reg_ok, [])

    def test_one_row_per_circle_in_the_existing_row_shape(self):
        rows = self._rows(4, NOTE4)
        self.assertEqual(len(rows), 4)
        for r in rows:
            self.assertEqual(r["status"], "located")
            fp = r["footprint_arch"]
            self.assertEqual(fp["type"], "circle")
            self.assertEqual(sorted(fp), ["frame", "r", "type", "x", "y"])
        self.assertAlmostEqual(rows[0]["footprint_arch"]["x"] + 10.0, rows[0]["stack_at"][0], places=1)

    def test_the_group_is_named_and_no_single_circle_is_guessed(self):
        rows = self._rows(4, NOTE4)
        for r in rows:
            self.assertEqual(r["group_systems"], ["cold water", "sanitary", "vent", "hot water"])
            self.assertIsNone(r["system"])
            self.assertIn("which circle is which", r["system_why"])
            self.assertEqual(r["pipe_systems"], [])

    def test_a_count_that_differs_is_said_and_still_unguessed(self):
        rows = self._rows(3, NOTE4)
        self.assertEqual(len(rows), 3)
        self.assertIsNone(rows[0]["system"])
        self.assertIn("differ", rows[0]["system_why"])

    def test_one_circle_one_note_names_its_system(self):
        rows = self._rows(1, ["V RISE & DN"])
        self.assertEqual(rows[0]["system"], "vent")

    def test_an_unknown_note_word_leaves_the_group_unnamed(self):
        rows = self._rows(2, ["CW UP & DN", "XYZ UP & DN"])
        self.assertIsNone(rows[0]["group_systems"])
        self.assertIsNone(rows[0]["system"])

    def test_a_row_of_equal_circles_over_different_systems_is_a_drawn_symbol(self):
        rows = self._rows(4, NOTE4)
        self.assertEqual(rows[0]["radius_kind"], "drawn_symbol")
        self.assertIsNone(rows[0]["printed_size"])
        self.assertIn("same size", rows[0]["radius_kind_why"])

    def test_a_printed_size_is_carried(self):
        rows = self._rows(2, ['4" S UP & DN', '2" V RISE & DN'])
        self.assertEqual(rows[0]["radius_kind"], "printed_size")

    def test_notes_on_the_other_side_of_the_sheet_are_not_this_tags(self):
        PS = _ps("locate")
        far = _note_words(TAG[0] + 600.0, TAG[1], NOTE4)
        page, _c = _row_sheet(words=far)
        (t,) = PS.locate(page)["tags"]
        self.assertEqual(t["note_lines"], [])


class TagText(unittest.TestCase):

    def test_a_tag_printed_as_text_is_read_from_the_text(self):
        PS = _ps("locate", "tag_text_from_words")
        words = [("P", TAG[0], TAG[1] - 6.0), ("12", TAG[0], TAG[1] + 7.0)]
        page, _c = _row_sheet(words=words + _note_words(*TAG, NOTE4))
        (t,) = PS.locate(page)["tags"]
        self.assertEqual(t["text_id"]["id"], "P-12")

    def test_text_that_is_not_in_the_tag_is_not_its_number(self):
        PS = _ps("locate")
        page, _c = _row_sheet(words=[("P", TAG[0] + 90.0, TAG[1] - 6.0), ("12", TAG[0] + 90.0, TAG[1] + 7.0)])
        (t,) = PS.locate(page)["tags"]
        self.assertIsNone(t["text_id"])


class StrictVote(unittest.TestCase):

    def _tags(self, glyphs):
        """Tags whose bottom half is one stroke glyph each: distinct shapes by their strokes."""
        out = []
        for k, shape in enumerate(glyphs):
            cx, cy = 100.0 + 60 * k, 100.0
            out.append({"x": cx, "y": cy, "r": R_TAG,
                        "top": [[(cx - 2, cy - 8), (cx, cy - 3), (cx + 2, cy - 8)]],
                        "bottom": [[(cx + a, cy + 3 + b) for a, b in shape]]})
        return out

    def test_two_different_shapes_that_both_read_seven_are_both_refused(self):
        PS = _ps("read_tags")
        two = [(-2, 0), (2, 0), (-2, 6)]                 # a "2"-ish stroke
        seven = [(-2, 0), (2, 0), (0, 6)]                # a "7"-ish stroke
        tags = self._tags([two, seven])

        from tests.test_a_stack_is_the_pipe_its_tag_points_at import _width

        def reader(png):
            return [(0.2 * _width(png), 10, "V", 0.9), (0.55 * _width(png), 10, "7", 0.6)]
        PS.read_tags(tags, reader, strict=True)
        self.assertEqual([t["number"] for t in tags], [None, None])
        self.assertIn("two different glyph shapes", tags[0]["read_why"])
        # the same two tags read by the default (layered) rule: both are "7" - the wrong answer
        again = self._tags([two, seven])
        PS.read_tags(again, reader)
        self.assertEqual([t["number"] for t in again], ["7", "7"])

    def test_a_glyph_read_in_less_than_half_its_renderings_is_not_read(self):
        PS = _ps("read_tags")
        tags = self._tags([[(-2, 0), (2, 0), (-2, 6)]])
        from tests.test_a_stack_is_the_pipe_its_tag_points_at import _width
        flip = iter(["3", None, None, "3"])           # read in 2 of 4 renderings: exactly half

        def reader(png):
            d = next(flip)
            return [(0.2 * _width(png), 10, "V", 0.9)] + ([(0.55 * _width(png), 10, d, 0.6)] if d else [])
        PS.read_tags(tags, reader, strict=True)
        self.assertIsNone(tags[0]["number"])
        self.assertIn("only 2 of 4", tags[0]["read_why"])

    def test_the_default_reading_is_unchanged(self):
        PS = _ps("read_tags")
        import inspect
        self.assertIn("strict: bool = False", inspect.getsource(PS.read_tags))


class TypicalFloor(unittest.TestCase):

    def _pg(self, num, title):
        return {"sheet_number": num, "sheet_title": title, "page_id": num}

    def test_a_plan_for_floors_5_6_7_pairs_with_the_plan_titled_for_the_same_floors(self):
        PS = _ps("pair_by_title_level")
        arch = [self._pg("A-103.00", "THIRD FLOOR PLAN"), self._pg("A-105.00", "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN")]
        others = [self._pg("P-303.00", "PLUMBING - 3RD FLOOR PLAN"),
                  self._pg("P-305.00", "PLUMBING - 5TH, 6TH, & 7TH FLOOR PLAN")]
        got = PS.pair_by_title_level(others, arch)
        pairs = {p["sheet_number"]: a["sheet_number"] for p, a, _o in got["pairs"]}
        self.assertEqual(pairs.get("P-305.00"), "A-105.00")
        self.assertEqual([(p["sheet_number"], fl) for p, _a, fl in got["typical"]],
                         [("P-305.00", ["5", "6", "7"])])

    def test_floors_that_differ_pair_only_where_both_print_them(self):
        PS = _ps("pair_by_title_level")
        arch = [self._pg("A-103.00", "THIRD FLOOR PLAN"), self._pg("A-105.00", "PROPOSED 5TH, 6TH FLOOR PLAN")]
        others = [self._pg("P-303.00", "PLUMBING - 3RD FLOOR PLAN"),
                  self._pg("P-305.00", "PLUMBING - 5TH, 6TH, & 7TH FLOOR PLAN")]
        got = PS.pair_by_title_level(others, arch)
        # it is laid over the plan of the two floors both print, and the floor that has no plan is refused by name
        self.assertEqual([fl for p, _a, fl in got["typical"] if p["sheet_number"] == "P-305.00"], [["5", "6"]])
        self.assertEqual([(p["sheet_number"], lv) for p, lv, _w in got["floors_refused"]], [("P-305.00", "FLOOR_7")])

    def test_two_plans_for_the_same_floors_refuse(self):
        PS = _ps("pair_by_title_level")
        arch = [self._pg("A-103.00", "THIRD FLOOR PLAN"), self._pg("A-105.00", "5TH, 6TH, 7TH FLOOR PLAN"),
                self._pg("A-106.00", "5TH, 6TH, 7TH FLOOR PLAN")]
        others = [self._pg("P-303.00", "PLUMBING - 3RD FLOOR PLAN"),
                  self._pg("P-305.00", "PLUMBING - 5TH, 6TH, & 7TH FLOOR PLAN")]
        got = PS.pair_by_title_level(others, arch)
        self.assertNotIn("P-305.00", [p["sheet_number"] for p, _a, _o in got["pairs"]])

    def test_the_rows_carry_the_typical_label(self):
        PS = _ps("stack_rows")
        page, _c = _row_sheet(words=_note_words(*TAG, NOTE4))
        tags = _ps("locate").locate(page)["tags"]
        reg = {"dx": 0.0, "dy": 0.0, "anchors": 9000, "usable": True}
        rows = PS.stack_rows("filed", {"sheet_number": "P-305.00"}, {"sheet_number": "A-105.00"}, tags,
                             reg, True, [], typical=["5", "6", "7"])
        self.assertTrue(rows)
        for r in rows:
            self.assertTrue(r["typical"])
            self.assertEqual(r["typical_floors"], ["5", "6", "7"])
            self.assertEqual(r["typical_label"], "typical floor - drawn once, counted for floors 5, 6, 7")


class MembershipFailure(unittest.TestCase):
    """`_membership` raising (Baily's roof plan: its legend names no wall type) is not a
    placement failure: the registration is usable and the circles are where they are. The row
    keeps its footprint and says why no space is named."""

    def _run(self, boom):
        from unittest import mock
        PS = _ps("run_stacks")
        page, _centres = _row_sheet(n_circles=3, words=_note_words(
            TAG[0], TAG[1], ["CW UP & DN", "S UP", "V RISE"]))
        p = {"sheet_number": "P-303.00", "sheet_title": "PLUMBING 3RD FLOOR PLAN",
             "page_id": "p3", "file_name": "PL.pdf", "page_number": 6}
        a = {"sheet_number": "A-103.00", "sheet_title": "PROPOSED 3RD FLOOR PLAN", "page_id": "a3"}
        w = _width

        def reader(png):
            return [(0.2 * w(png), 10, "P", 0.9), (0.55 * w(png), 10, "3", 0.9)]
        reg = {"dx": 0.0, "dy": 0.0, "usable": True}
        with mock.patch.object(PS, "register_pair", lambda A, O: (reg, True, [])), \
                mock.patch.object(PS, "_membership", boom), \
                mock.patch("lib.plan_sheet.load_sheet", lambda pg: {"words": []}):
            return PS.run_stacks([("filed", [p, a])], lambda pg: page, reader=reader)

    def test_a_legend_that_names_no_wall_keeps_the_placement_and_says_why(self):
        def boom(*args, **kw):
            raise ValueError("no wall type in the legend")
        got = self._run(boom)
        rows = [r for r in got["rows"] if r.get("record_type") == "stack"]
        self.assertEqual(len(rows), 3)
        for r in rows:
            self.assertIsNotNone(r["footprint_arch"])
            self.assertIsNotNone(r["registration"])
            self.assertIn("no space named", json_of(r))
            self.assertNotIn("placement failed", json_of(r))


def json_of(row):
    import json
    return json.dumps(row, default=str)


if __name__ == "__main__":
    unittest.main()


class RegistrationWindow(unittest.TestCase):
    """Baily P-301 on A-101: the true offset lay 362.8pt from the search window's centre, 2.8pt past
    its +-360 edge. The census saw 403 anchors at the edge, the fit 1669 at the offset: refused
    ("anchor fraction 0.079 under 0.100"). register_offset itself is shared and unchanged; the
    stack pass runs it once more on a wider window when the offset sits on the edge, and the wider
    verdict stands only if it is usable."""

    CORNERS = {"corners": [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]]}   # seed (0, 0)

    def _reg(self, dx, usable, span=None):
        return {"dx": dx, "dy": 0.0, "best_peak": [dx + 2.8, 0.0], "usable": usable,
                "refused": None if usable else "refused: window clipped"}

    def _run(self, first, wide):
        from unittest import mock
        PS = _ps("register_pair")
        calls = []

        def fake(a, o, **kw):
            calls.append(kw)
            return dict(wide if kw.get("span_pt") else first)
        with mock.patch("lib.plan_sheet.register_offset", fake):
            got = PS.register_pair(self.CORNERS, self.CORNERS)
        return got, calls

    def test_no_offset_needs_a_second_wider_run(self):
        """register_offset itself looks over every place the two plans overlap (tests/test_clash_final_line_up.py)."""
        got, calls = self._run(self._reg(-362.8, False), self._reg(-362.8, True))
        self.assertFalse(got[1])
        self.assertEqual(calls, [{}])

    def test_a_wider_window_that_is_still_refused_keeps_the_first_refusal(self):
        got, _calls = self._run(self._reg(-362.8, False), self._reg(-362.8, False))
        reg, ok, why = got
        self.assertFalse(ok)
        self.assertEqual(why, ["refused: window clipped"])

    def test_an_offset_inside_the_window_is_never_run_again(self):
        got, calls = self._run(self._reg(-100.0, False), self._reg(-100.0, True))
        self.assertFalse(got[1])
        self.assertEqual(len(calls), 1)

    def test_a_usable_first_reading_is_never_run_again(self):
        got, calls = self._run(self._reg(-362.8, True), self._reg(-362.8, True))
        self.assertTrue(got[1])
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
