"""WHOSE SIZE IS IT: a printed size is ordered for the door it stands at, and for no other door, hole or thing. Two single doors that
face each other are two doors; a mark across a hall names the door it stands before; a rough opening, a frame and a range are not a
door's width; a door that cannot be read keeps the size printed with its mark; and the architect is told how many doors his
answer is for. Every drawing here is generated. Run alone: python -m pytest tests/test_every_door_has_its_own_size.py"""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fitz = pytest.importorskip("fitz")

import test_every_printed_width_is_accounted_for as T  # noqa: E402
from lib import plan_printed_widths as printed, plan_size_questions as sq, plan_takeoff_export as export  # noqa: E402
from test_a_door_is_counted_where_it_is_drawn import PPI  # noqa: E402

VIF = "WIDTH V.I.F."


class Walled(T.Sheet):
    """A plan with walls: a doorway is a gap in one, a leaf stands open at any angle, and a swing is drawn round its hinge."""

    def __init__(self, layer="DOORS"):
        super().__init__()
        self.oc = self.oc if layer else 0

    def heavy(self, *points):
        for p, q in zip(points, points[1:]):
            self.page.draw_line(p, q, color=(0, 0, 0), width=1.4)

    def wall(self, a, b, thick=6 * PPI):
        """One piece of wall round the line a-b, closed at both ends."""
        n = math.dist(a, b)
        ox, oy = -(b[1] - a[1]) / n * thick / 2, (b[0] - a[0]) / n * thick / 2
        self.heavy((a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy), (b[0] - ox, b[1] - oy), (a[0] - ox, a[1] - oy), (a[0] + ox, a[1] + oy))

    def hung(self, hinge, wide, shut, opened, drawn=None):
        """A leaf hinged at `hinge`: shut it points to `shut` degrees, and it is drawn standing at `opened`, its swing from one to the other."""
        r, o = (drawn or wide) * PPI, math.radians(opened)
        self.leaf(hinge, (hinge[0] + (r - PPI) * math.cos(o), hinge[1] + (r - PPI) * math.sin(o)))
        self.swing(hinge, r, shut, 1 if (opened - shut) % 360 < 180 else -1)
        return self

    def plain(self, n=1):
        for _ in range(n):
            self.put("D-1", 36, '36"')
        return self


def _items(tmp_path, plan, *rows):
    return T._job(tmp_path, [(T.ONE, "A-900", T.COLS, [["D-1", "3'-0\" x 8'-0\"", "HM", ""], *[list(r) for r in rows]])], {T.FIRST: plan})


def _sizes(items, mark):
    return sorted((round(w["width_in"]), w["leaves"], w["count"]) for i in items if i.get("kind") in (sq.BY_DOOR, sq.DOUBT) and i["subject"] == mark for w in i.get("by_width") or [])


def _qty(items, mark):
    return [ln.qty for ln in T._order(items, mark) if ln.scope == export.BUILDING]


# ── two single doors are not one pair ──────────────────────────────────────

def _corridor(plan, marks, texts, wide=32, clear=58, opened=30):
    """Two doors in the two walls of a corridor, each standing open into its own room."""
    x, y, w = 700, 700, wide * PPI
    for side, hx, mark, text in ((-1, x, marks[0], texts[0]), (1, x + clear * PPI, marks[1], texts[1])):
        plan.wall((hx, y - 200), (hx, y - w))
        plan.wall((hx, y), (hx, y + 200))
        plan.hung((hx, y), wide, -90, -90 + side * opened)
        plan.text((hx - side * 22, y - w / 2 + 12), text)
        if mark:
            plan.oval((hx - side * 22, y - w / 2 - 4), mark)
    return plan


@pytest.mark.parametrize("layer", ["DOORS", None])
def test_two_doors_that_face_each_other_across_a_corridor_are_two_doors(tmp_path, layer):
    items = _items(tmp_path, _corridor(Walled(layer), ("D-3", "D-3"), ('32"', '30"')), ["D-3", "2'-10\" x 8'-0\"", "WD", VIF])
    assert _qty(items, "D-3") == [2] and _sizes(items, "D-3") == [(30, 1, 1), (32, 1, 1)], T._words(items, "D-3")


def test_an_unmarked_door_across_from_a_marked_one_is_not_swallowed(tmp_path):
    items = _items(tmp_path, _corridor(Walled().plain(3), ("D-3", None), ('32"', '32"')), ["D-3", "2'-8\" x 8'-0\"", "WD", ""])
    got = [ln for ln in export.build([dict(i) for i in items]).lines if ln.tag == '32" doors']
    assert _qty(items, "D-3") == [1] and [ln.qty for ln in got] == [1]


@pytest.mark.parametrize("pier", [6, 18])
@pytest.mark.parametrize("opened", [30, 90])
def test_two_doors_hung_on_the_two_sides_of_one_pier_are_two_doors(tmp_path, pier, opened):
    plan, x, y, w = Walled(), 700, 700, 32 * PPI
    plan.wall((x - pier * PPI / 2, y), (x + pier * PPI / 2, y))
    plan.heavy((x, y + 6), (x, y + 200))
    for side, mark in ((-1, "D-3"), (1, "D-4")):
        h = x + side * pier * PPI / 2
        plan.wall((h + side * w, y), (h + side * (w + 150), y))
        plan.hung((h, y), 32, 0 if side > 0 else 180, opened if side > 0 else 180 - opened)
        plan.text((h + side * w / 2, y - 9), '32"')
        plan.oval((h + side * w / 2, y - 26), mark)
    items = _items(tmp_path, plan, ["D-3", "2'-10\" x 8'-0\"", "WD", VIF], ["D-4", "3'-0\" x 8'-0\"", "WD", VIF])
    assert _sizes(items, "D-3") == _sizes(items, "D-4") == [(32, 1, 1)], (T._words(items, "D-3"), T._words(items, "D-4"))


# ── a mark names the door it stands before ─────────────────────────────────

@pytest.mark.parametrize("remark", [VIF, ""])
@pytest.mark.parametrize("off", [-30, 0, 30])
@pytest.mark.parametrize("wide", [42, 54])
def test_a_width_over_one_doors_mark_is_not_the_door_across_the_halls(tmp_path, remark, off, wide):
    """D-4 opens away from the hall and its mark and width stand in the hall; D-3 across the hall opens into it, toward that mark."""
    plan, y0, y1, x = Walled(), 500, 500 + wide * PPI, 500 + off
    plan.hung((554, y0), 36, 180, 270)
    plan.wall((300, y0), (500, y0))
    plan.wall((554, y0), (900, y0))
    plan.hung((x, y1), 32, 0, -90)
    plan.wall((300, y1), (x, y1))
    plan.wall((x + 48, y1), (900, y1))
    plan.text((527, y0 + 14), "3'-0\"")
    plan.oval((527, y0 + 30), "D-4")
    plan.text((x + 24, y1 + 14), '32"')
    plan.oval((x + 24, y1 + 30), "D-3")
    items = _items(tmp_path, plan, ["D-3", "2'-6\" x 8'-0\"", "HM", remark], ["D-4", "2'-10\" x 8'-0\"", "WD", remark])
    assert _sizes(items, "D-3") == [(32, 1, 1)] and _sizes(items, "D-4") == [(36, 1, 1)], (T._words(items, "D-3"), T._words(items, "D-4"))


def test_a_width_under_a_mark_stays_with_it_where_the_door_beside_has_its_own(tmp_path):
    """D-3's leaf stands open into the hall, right beside the width under D-4's mark, and D-3 has a width under its own."""
    plan = Walled()
    plan.hung((427, 500), 30, 0, -90)
    plan.wall((300, 500), (427, 500))
    plan.wall((472, 500), (700, 500))
    plan.hung((464, 590), 34, 0, -90)
    plan.wall((300, 590), (464, 590))
    plan.wall((515, 590), (700, 590))
    for x, y, mark, text in ((448, 524, "D-4", '34"'), (488, 614, "D-3", '32"')):
        plan.oval((x, y), mark)
        plan.text((x, y + 15), text)
    items = _items(tmp_path, plan, ["D-3", "2'-6\" x 8'-0\"", "HM", VIF], ["D-4", "3'-0\" x 8'-0\"", "WD", VIF])
    assert _sizes(items, "D-3") == [(32, 1, 1)] and _sizes(items, "D-4") == [(34, 1, 1)], (T._words(items, "D-3"), T._words(items, "D-4"))


def test_a_mark_whose_own_door_is_not_read_does_not_take_a_room_door_away(tmp_path):
    """D-5 stands beyond the free end of a room door that has no mark, on the other side from its doorway: no line may drop that door."""
    plan = Walled().plain(3)
    for x in (300, 600, 900):
        plan.hung((x, 703), 36, 180, 270)
        plan.wall((x, 703), (x + 40, 703))
        plan.wall((x - 54 - 40, 703), (x - 54, 703))
        plan.text((x - 20, 680), '36"')
    plan.oval((936, 634), "D-5")
    items = _items(tmp_path, plan, ["D-5", "3'-0\" x 8'-0\"", "AL", ""])
    got = export.build([dict(i) for i in items])
    lines = [ln for ln in list(got.lines) + list(got.refused) if ln.item == "Doors with no tag, by width"]
    assert _qty(items, "D-5") == [1] and [ln.qty for ln in lines if ln.tag == '36" doors'] == [2]
    # the third is said, and the count of the 36" doors is a minimum (lib.plan_plan_tags._perhaps: two counts of one door)
    assert all(ln.minimum for ln in lines if ln.tag == '36" doors')
    assert any(ln.tag == "D-5" and 'a door that is also counted by the width printed at it (36" doors)' in ln.reason for ln in got.refused), got.refused


# ── the size of a hole, of a frame or of a thing is no door's width ────────

HOLES = ["R.O. 2'-10\"", "2'-10\" R.O.", "M.O. 2'-10\"", "2'-10\" FRAME", "2'-10\" O.D.", "2'-10\" C.O.", "ROUGH OPENING 2'-10\"", "2'-10\" MASONRY OPENING", "2'-10\" STUD OPNG"]


@pytest.mark.parametrize("text", HOLES)
def test_a_rough_opening_or_a_frame_is_named_and_never_ordered(tmp_path, text):
    items = T._one_type(tmp_path, "2'-4\" x 8'-0\"", VIF, T.Sheet().put("D-3", 30, text))
    said = T._words(items, "D-3")
    assert not T._asked(items) and "Sizes by door: 2'-4\" doors 1" in said, said
    assert text in said and "it is the opening in the wall or the frame, not the door" in said, said


@pytest.mark.parametrize("text", ['30" RANGE', '24" DW', '36" REF.', '36" WINDOW', '30" VANITY', 'CAB. 24"', '30" DUCT'])
def test_the_size_of_an_appliance_or_a_window_is_named_and_never_ordered(tmp_path, text):
    items = T._one_type(tmp_path, "2'-10\" x 8'-0\"", VIF, T.Sheet().put("D-3", 34, text))
    said = T._words(items, "D-3")
    assert "Sizes by door: 2'-10\" doors 1" in said and text in said and "its words say it is the size of something else" in said, said


@pytest.mark.parametrize("text", ['30" DOOR', "2'-6\" WINDOW DOOR", "DOOR FRAME & LEAF 30\"", '30" LEAF'])
def test_a_width_whose_words_say_it_is_the_doors_is_still_the_doors(text):
    ws, x = [], 10.0
    for w in text.split(" "):
        ws.append((w, x, 10.0, x + 5 * len(w), 18.0, "ltr"))
        x += 5 * len(w) + 4
    assert [(k["v"], k["clear"]) for k in printed.marks(ws)] == [(30.0, False)]


# ── a door that cannot be read keeps the size printed with its mark ────────

@pytest.mark.parametrize("kind", ["pocket", "one line"])
def test_a_width_with_the_mark_of_a_door_that_cannot_be_read_is_not_lost(tmp_path, kind):
    def plan():
        p = Walled().plain()
        p.wall((560, 700), (700, 700))
        p.wall((745, 700), (900, 700))
        p.line((700, 700), (745, 700)) if kind == "pocket" else p.line((700, 700), (700, 655))
        p.oval((722, 726), "D-3")
        p.text((722, 742), '30"')
        return p
    (tmp_path / "a").mkdir()
    items = _items(tmp_path / "a", plan(), ["D-3", "2'-10\" x 8'-0\"", "WD", VIF])
    assert _qty(items, "D-3") == [1] and "30\" doors 1" in T._words(items, "D-3"), T._words(items, "D-3")
    (tmp_path / "b").mkdir()
    items = _items(tmp_path / "b", plan(), ["D-3", "2'-10\" x 8'-0\"", "WD", ""])
    (q,) = sq.every("p", items)
    assert q["tag"] == "D-3" and "The floor plan says 30\"" in q["question"] and q["suggested"] == sq.SCHEDULE


@pytest.mark.parametrize("text", ['42" H W.I. RAIL', '42" RAILING', '42" HIGH GUARDRAIL'])
def test_the_height_of_a_railing_beside_a_balcony_doors_mark_is_no_width(tmp_path, text):
    """It is not asked and not ordered. It is named, as every figure with other words beside it is: nothing knows what a railing is."""
    plan = Walled().plain()
    plan.oval((722, 726), "D-3")
    plan.text((722, 742), text)
    items = _items(tmp_path, plan, ["D-3", "3'-0\" x 8'-0\"", "AL", ""])
    # (no door is drawn at the mark: the ledger of drawn doors counts none, and the figure is named all the same)
    assert _qty(items, "D-3") == [None] and not sq.every("p", items) and not _sizes(items, "D-3")
    said = T._words(items, "D-3")
    assert '42"' in said and "printed near it and not used" in said and "RAIL" in said, said


# ── however it is spelled ──────────────────────────────────────────────────

@pytest.mark.parametrize("text", ["2'-06\"", "2'-06\" x 8'-00\"", "2/6", "2/6 x 8/0", "2-6/8-0", "30W x 96H", "2'-6\" x 1 3/4\" x 8'-0\""])
def test_a_width_is_the_doors_however_it_is_spelled(tmp_path, text):
    items = T._one_type(tmp_path, "2'-10\" x 8'-0\"", VIF, T.Sheet().put("D-3", 30, text))
    assert _sizes(items, "D-3") == [(30, 1, 1)], T._words(items, "D-3")


def test_a_word_that_is_not_one_of_a_doors_own_width_is_settled_by_the_leaf(tmp_path):
    """Of two uneven leaves the long one may be meant. (These sheets draw a leaf 2" short: the one of 32 is 30 long.)"""
    for drawn, sizes in ((32, [(30, 1, 1)]), (30, [])):
        items = T._one_type(tmp_path, "2'-10\" x 8'-0\"", VIF, T.Sheet().put("D-3", drawn, "2'-6\" LONG LEAF"))
        assert _sizes(items, "D-3") == sizes, T._words(items, "D-3")
        assert sizes or "2'-6\" is printed near it and not used" in T._words(items, "D-3")


@pytest.mark.parametrize("text", ['30"+30"', "2'-6\" + 2'-6\""])
def test_a_figure_for_each_of_two_leaves_is_a_pair(tmp_path, text):
    items = T._one_type(tmp_path, "5'-8\" x 8'-0\"", "PAIR. " + VIF, T.Sheet().put("D-3", 30, text, T.PAIR))
    assert _sizes(items, "D-3") == [(30, 2, 1)], T._words(items, "D-3")


@pytest.mark.parametrize("text", ["1/2", "3/4", "12/25/26", "SEE 5/A-501"])
def test_a_fraction_a_date_and_a_detail_are_no_widths(text):
    assert not printed.marks([(w, 10.0 + 40 * i, 10.0, 40.0 + 40 * i, 18.0, "ltr") for i, w in enumerate(text.split(" "))])


# ── how many doors the architect answers for ───────────────────────────────

def test_the_architect_and_the_person_who_types_his_size_are_told_how_many_doors_it_is_for(tmp_path):
    items = T._one_type(tmp_path, "2'-10\" x 8'-0\"", "", T.Sheet().put("D-3", 30, '30"').put("D-3", 34).put("D-3", 34))
    (q,) = sq.every("p", items)
    assert q["about"] == "This is about 1 of 3 doors of this type. The other 2 stay 2'-10\"."
    assert q["architect_line"].endswith("Which width is right? " + q["about"])


def test_nothing_is_added_where_the_answer_is_for_every_door(tmp_path):
    (q,) = sq.every("p", T._one_type(tmp_path, "2'-10\" x 8'-0\"", "", T.Sheet().put("D-3", 30, '30"').put("D-3", 30, '30"')))
    assert q["about"] == "" and q["architect_line"].endswith("Which width is right?")
