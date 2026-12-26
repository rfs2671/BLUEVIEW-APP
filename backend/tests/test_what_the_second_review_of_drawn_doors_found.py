"""What a second review of the drawn-door reader found wrong, each as a rule of drawing and not as one job's sheet: a
room's size beside a door, a leaf standing open taken for a tag, doors marked with numbers, closet panels that slide, a
mark on a leader, dashed swings, leaves drawn with open lines, what is no door, one door drawn in two pieces, the ways a
width is written, a word off the page's edge, and the doors a number may be short of. Synthetic drawings only.
Run alone: python -m pytest tests/test_what_the_second_review_of_drawn_doors_found.py"""
import math
import re
import sys
from pathlib import Path

import pytest

pytest.importorskip("fitz")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from door_sheet import MODES, Read, Sheet, schedule  # noqa: E402

DS = {"D1": "3'-0\"", "D2": "2'-8\"", "D3": "2'-6\""}
CELLS = [(230 + 370 * i, 230 + 360 * j) for j in range(4) for i in range(6)]


def _w(w, pair=False):
    return f'Doors with no tag, by width {"pair of " if pair else ""}{w}" doors'


def _plan(tmp_path, mode, fn, *schedules, n=6, base=4, turned=True, extra=None, ppi=1.5, title="2ND FLOOR PLAN"):
    """`base` ordinary doors that print 36" and `n` of `fn`, on one sheet."""
    s = Sheet(mode, ppi=ppi)
    for c in CELLS[:base]:
        s.cell(*c).door(36, '36"')
    for k in range(n):
        fn(s.cell(*CELLS[6 + k], (0, 90, 180, 270)[k % 4] if turned else 0))
    if extra:
        extra(s.cell(0, 0))
    return Read(s.read(tmp_path), schedules, title)


def _said(got, words):
    return [x for x in got.left if words in x]


def _all(got):
    """Every drawn door the page counts or names."""
    return got.confirmed + sum(got.at_least_widths.values()) + got.at_least + got.named


# ── 1. the size of a room is no door's width ──

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("size", ["2'-11\" x 6'-0\"", "3'-1\" x 6'-0\"", "2'-11\" X 6'-8\"", "3'-1\" x 7'-0\"", "2'-10\" x 7'-2\"",
                                  "3'-2\" x 4'-0\""])
def test_a_closets_size_nearer_than_the_width_is_not_the_doors(mode, size, tmp_path):
    def one(s):
        s.door(36, '36"')
        s.text(18, 30, "CLOSET", 5)
        s.text(18, 35, size, 5)
    got = _plan(tmp_path, mode, one, turned=False)
    assert got.order == {_w(36): 10}, (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
def test_the_size_of_the_room_beyond_the_wall_gives_a_door_no_width(mode, tmp_path):
    def one(s):
        s.door(36)
        s.text(18, -22, "CLOSET", 5)
        s.text(18, -16, "2'-11\" x 6'-0\"", 5)
    got = _plan(tmp_path, mode, one, turned=False)
    assert (got.confirmed + sum(got.at_least_widths.values()), got.named) == (4, 6), (got.order, got.left)


@pytest.mark.parametrize("own", [None, '(2)36"'])
@pytest.mark.parametrize("size", ["5'-10\" x 8'-5\"", "5'-10\" x 7'-0\"", "6'-2\" x 8'-0\""])
def test_a_rooms_size_is_not_halved_into_a_pairs_width(own, size, tmp_path):
    def one(s):
        s.pair(36, own)
        s.text(36, 30, size, 5)
    got = _plan(tmp_path, "", one)
    assert set(got.order) | {k for k in got.at_least_widths} <= {_w(36), _w(36, True)}, got.order
    assert _all(got) == 10, got.left


@pytest.mark.parametrize("text,width", [("3'-0\" x 7'-0\"", 36), ("2'-8\" x 6'-8\"", 32), ("2'-6\" x 8'-0\"", 30)])
def test_a_doors_own_size_in_feet_is_still_its_width(text, width, tmp_path):
    got = _plan(tmp_path, "", lambda s: s.door(width, text))
    assert got.confirmed == 10 and got.order[_w(width)] == (10 if width == 36 else 6), (got.order, got.left)


def test_a_size_under_a_rooms_name_is_the_rooms():
    from lib import plan_door_sizes as pds

    def at(text, x, y):
        return [(w, x + 30 * i, y, x + 30 * i + 26, y + 8, "ltr") for i, w in enumerate(text.split())]
    size = at("2'-8\" X 7'-0\"", 100, 110)
    assert [t["width"] for t in pds.door_sizes(size)[0]] == [32]
    assert [t["width"] for t in pds.door_sizes(at("CLOSET", 100, 100) + size)[0]] == []
    assert [t["width"] for t in pds.door_sizes(at("DOOR", 100, 100) + size)[0]] == [32]


# ── 2. a leaf standing open is no round tag, and neither is a basin a dimension crosses ──

def _solid(s, deg, w=36, t=1.75, fill=None):
    """A leaf open `deg` degrees drawn as one closed path, with its swing."""
    s.walls(w)
    a = math.radians(deg)
    u = (math.cos(a), math.sin(a))
    s.outline([(0, 0), (u[0] * w, u[1] * w), (u[0] * w + u[1] * t, u[1] * w - u[0] * t), (u[1] * t, -u[0] * t)], fill=fill)
    s.arc((0, 0), w, 0, deg)
    return u[0] * w / 2, u[1] * w / 2


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("deg", [30, 45, 60, 90])
@pytest.mark.parametrize("text", ["5'-6\"", "7'-9\" X 5'-6\"", '48"'])
@pytest.mark.parametrize("fill", [None, (0, 0, 0)])
def test_a_dimension_across_an_open_leaf_is_no_tag(mode, deg, text, fill, tmp_path):
    def one(s):
        x, y = _solid(s, deg, fill=fill)
        s.text(x, y, text, 5)
    got = _plan(tmp_path, mode, one)
    assert set(got.order) | set(got.at_least_widths) == {_w(36)} and _all(got) == 10, (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("deg", [30, 60, 90])
def test_a_mark_that_covers_an_open_leaf_is_one_tag(mode, deg, tmp_path):
    def one(s):
        x, y = _solid(s, deg)
        s.box(1.2 * x + 4, 1.2 * y - 3, "D1")
    got = _plan(tmp_path, mode, one, schedule(DS))
    assert got.order == {"D1 door": 6, _w(36): 4} and not _said(got, "marked twice"), (got.order, got.left)


@pytest.mark.parametrize("mode", ["", "doors"])
def test_a_length_in_a_basin_is_no_door_tag(mode, tmp_path):
    def one(s):
        s.door(36)
        c = s.at(20, 24)
        import fitz
        s.page.draw_oval(fitz.Rect(c.x - 9, c.y - 12, c.x + 9, c.y + 12), color=(0, 0, 0), width=0.4)
        s.text(20, 24, "5'-1\" x 8'-0\"", 5)
    got = _plan(tmp_path, mode, one)
    assert set(got.order) | set(got.at_least_widths) == {_w(36)} and _all(got) == 10, (got.order, got.left)


def test_an_outline_is_round_only_when_it_fills_its_box_as_a_circle_does():
    from lib import plan_tag_symbols as pts

    def shape(pts_):
        xs, ys = [p[0] for p in pts_], [p[1] for p in pts_]
        return pts.shape_of([("l", pts_[i], pts_[(i + 1) % len(pts_)]) for i in range(len(pts_))],
                            (min(xs), min(ys), max(xs), max(ys)))
    for deg in (15, 25, 30, 60, 75):
        a = math.radians(deg)
        u, v = (54 * math.cos(a), 54 * math.sin(a)), (-2.6 * math.sin(a), 2.6 * math.cos(a))
        assert shape([(0, 0), u, (u[0] + v[0], u[1] + v[1]), v]) is None, deg
    for rx, ry in ((10, 10), (14, 7)):
        ring = [(rx * math.cos(k * math.pi / 18), ry * math.sin(k * math.pi / 18)) for k in range(36)]
        assert shape(ring) == "circle"


# ── 3. doors marked with numbers ──

NUMBERS = {"1": "3'-0\"", "2": "2'-8\"", "3": "2'-6\""}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("own", [False, True])
@pytest.mark.parametrize("base", [0, 4])
@pytest.mark.parametrize("line", [False, True])
def test_doors_marked_with_a_schedules_numbers_are_counted(mode, own, base, line, tmp_path):
    todo = [("1", 36), ("2", 32), ("3", 30), ("1", 36), ("2", 32), ("1", 36)]

    def one(s):
        mark, w = todo.pop(0)
        (s.line_door if line else s.door)(w, f'{w}"' if own else None)
        s.box(w * 0.6, w * 0.45 + 20, mark, shape="circle")
    got = _plan(tmp_path, mode, one, schedule(NUMBERS), base=base)
    want = {"Type 1 door": 3, "Type 2 door": 2, "Type 3 door": 1, **({_w(36): 4} if base else {})}
    assert got.order == want, (got.order, got.left)
    assert not _said(got, "could not be confirmed") and not _said(got, "no item numbers"), got.left


@pytest.mark.parametrize("mode", MODES)
def test_doors_marked_with_their_rooms_number(mode, tmp_path):
    marks = ["101", "102", "103", "104", "105", "106"]
    todo = list(marks)
    got = _plan(tmp_path, mode, lambda s: s.door(36, None, todo.pop(0)), schedule({m: "3'-0\"" for m in marks}))
    assert got.order == {_w(36): 4, **{f"{m} door": 1 for m in marks}}, (got.order, got.left)


@pytest.mark.parametrize("mode", ["", "doors"])
def test_a_rooms_number_beside_a_door_is_no_doors(mode, tmp_path):
    """The rooms are numbered in boxes under their names; no door is tagged. No door is counted by a room's number, and
    each is named."""
    todo = ["1", "2", "3", "1", "2", "3"]

    def one(s):
        s.door(36)
        s.text(24, 22, "OFFICE", 6)
        s.box(24, 30, todo.pop(0))
    got = _plan(tmp_path, mode, one, schedule(NUMBERS), turned=False)
    assert set(got.order) | set(got.at_least_widths) == {_w(36)} and _all(got) == 10, (got.order, got.left)


@pytest.mark.parametrize("mode", ["", "doors"])
def test_a_number_at_a_door_drawn_another_width_is_named_with_its_place(mode, tmp_path):
    """Three number tags stand at doors drawn as the schedule says; the fourth, "2", at a door drawn 24"."""
    todo = [("1", 36), ("2", 32), ("3", 30), ("2", 24)]

    def one(s):
        mark, w = todo.pop(0)
        s.door(w)
        s.box(w * 0.6, w * 0.45 + 20, mark, shape="circle")
    got = _plan(tmp_path, mode, one, schedule(NUMBERS), n=4)
    assert got.order.get("Type 1 door") == 1 and "Type 2 door" not in got.order, got.order
    assert [x for x in got.left + got.check if "2 (1)" in x], (got.left, got.check)


# ── 4. closet panels that slide are no hinged pair ──

@pytest.mark.parametrize("w", [24, 30, 36])
@pytest.mark.parametrize("over", [0.5, 2, 3])
def test_overlapping_panels_with_a_width_tag_are_a_sliding_door(w, over, tmp_path):
    got = _plan(tmp_path, "ncs", lambda s: s.sliding(w, over, tags=(f'{w}"',)))
    assert not [k for k in got.order if "pair of" in k], got.order
    assert sum(v for k, v in got.order.items() if k.startswith("Sliding door")) == 6, (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
def test_overlapping_panels_that_print_a_width_are_said_to_slide(mode, tmp_path):
    got = _plan(tmp_path, mode, lambda s: s.sliding(24, 2, text='(2)24"'))
    assert got.order == {_w(36): 4} and got.named == 6, (got.order, got.left)
    assert _said(got, "sliding panels") and not _said(got, "no wall opening"), got.left


# ── 5. a leader's end says which door a mark names ──

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("off", [14, 20, 28])
@pytest.mark.parametrize("line", [False, True])
def test_a_mark_on_a_leader_names_the_door_its_leader_touches(mode, off, line, tmp_path):
    def one(s):
        s.door(32, '32"')
        x = 32 + off
        s.line((x + (4.5 if s.turn % 180 else 9), 30), (110, 30), "iden", 0.3)
        s.box(x, 30, "D1")
        s.origin = tuple(s.at(110, 0))
        (s.line_door if line else s.door)(36)
    got = _plan(tmp_path, mode, one, schedule(DS))
    assert got.order == {"D1 door": 6, _w(32): 6, _w(36): 4}, (got.order, got.left)


# ── 6. the dashes of a swing are one door's ──

@pytest.mark.parametrize("ppi", [1.5, 2.25, 3.0])
@pytest.mark.parametrize("deg", [90, 85])
@pytest.mark.parametrize("own,tag", [('36"', None), (None, "D1"), (None, None)])
def test_a_dashed_swing_on_the_door_layer_is_its_doors(ppi, deg, own, tag, tmp_path):
    s = Sheet("ncs", ppi=ppi, width=3400, height=2400)
    for k in range(8):
        s.cell(350 + 700 * (k % 4), 350 + 800 * (k // 4), (0, 90, 180, 270)[k % 4]).door(36, own, tag, swing=False, deg=deg)
        s.dashes((0, 0), 36, 0, deg)
    got = Read(s.read(tmp_path), [schedule(DS)])
    assert got.order == ({_w(36): 8} if own else {"D1 door": 8} if tag else {}), (got.order, got.left)
    assert got.named == (0 if own or tag else 8), got.left


# ── 7. leaves drawn with open lines, on a sheet with no layers ──

def _open_lines(s, w, deg):
    """A leaf of two lines with nothing closing its ends."""
    a = math.radians(deg)
    u, t = (math.cos(a), math.sin(a)), 1.5
    s.line((0, 0), (w * u[0], w * u[1]))
    s.line((-u[1] * t, u[0] * t), (w * u[0] - u[1] * t, w * u[1] + u[0] * t))


@pytest.mark.parametrize("w", [24, 36])
@pytest.mark.parametrize("deg", [20, 30, 45, 60, 90])
@pytest.mark.parametrize("two", [True, False])
@pytest.mark.parametrize("dashed", [True, False])
def test_a_leaf_of_open_lines_is_named_at_any_angle(w, deg, two, dashed, tmp_path):
    def one(s):
        s.walls(w)
        _open_lines(s, w, deg) if two else s.line((0, 0), (w * math.cos(math.radians(deg)), w * math.sin(math.radians(deg))))
        (s.dashes if dashed else s.arc)((0, 0), w, 0, deg)
        s.text(w * 0.6, w * 0.45 + 5, f'{w}"')
    got = _plan(tmp_path, "", one)
    assert (_all(got), got.named) == (10, 6), (got.order, got.left)


def _one_line(s, deg):
    s.walls(36)
    s.line((0, 0), (36 * math.cos(math.radians(deg)), 36 * math.sin(math.radians(deg))))
    s.text(24, 12, '36"')


def _vee(s):
    s.walls(30)
    s.poly([(0, 0), (7.5, 13), (15, 0)], closed=False)
    s.text(18, 18, '30"')


def _shut(s):
    s.walls(32)
    s.leaf((0, -3.4), 0, 32, 1)
    s.text(16, 10, '32"')


@pytest.mark.parametrize("draw", [lambda s: _one_line(s, 45), lambda s: _one_line(s, 90), _vee, _shut],
                         ids=["one line at 45", "one line at 90", "a folding door of two lines", "shut in its opening"])
def test_a_door_with_a_printed_width_and_no_swing_is_named(draw, tmp_path):
    got = _plan(tmp_path, "", draw)
    assert (_all(got), got.named) == (10, 6), (got.order, got.left)
    assert not _said(got, "a door swing is drawn"), got.left


def test_an_opening_with_a_printed_width_and_nothing_drawn_is_not_called_a_door(tmp_path):
    def cased(s):
        s.walls(36)
        s.text(18, 14, '36"')
    got = _plan(tmp_path, "", cased)
    assert _all(got) == 4, got.left


# ── 8. what is no door is not said to be one ──

def _casement(s, two, lines):
    w = 60 if two else 30
    s.walls(w)
    for y in lines:
        s.line((0, y), (w, y), "glaz", 0.3)
    s.line((0, -5), (0, -35), "glaz", 0.3)
    s.arc((0, -5), 30, -90, 0, "glaz")
    if two:
        s.line((60, -5), (60, -35), "glaz", 0.3)
        s.arc((60, -5), 30, 180, 270, "glaz")


@pytest.mark.parametrize("mode", ["", "doors"])
@pytest.mark.parametrize("two,lines", [(True, (-5, -2.5, 0)), (False, (-5, 0)), (False, (-5, -2.5, 0))])
def test_a_window_that_opens_is_not_said_to_be_a_door(mode, two, lines, tmp_path):
    got = _plan(tmp_path, mode, lambda s: _casement(s, two, lines))
    assert got.order == {_w(36): 4} and not _said(got, "no tag and"), got.left


def test_the_doors_of_a_refrigerator_are_not_said_to_be_doors(tmp_path):
    def fridge(s):
        s.poly([(0, 0), (30, 0), (30, 30), (0, 30)])
        s.poly([(0, 30), (2, 30), (2, 60), (0, 60)])
        s.arc((0, 30), 30, 0, 90)
        s.text(15, 14, "REF")
    got = _plan(tmp_path, "", fridge)
    assert got.order == {_w(36): 4} and not _said(got, "no tag and"), got.left


def _north(s):
    s.line((0, 0), (0, -30), "none")
    s.line((0, 0), (30, 0), "none")
    s.arc((0, 0), 30, -90, 0, "none")
    s.text(-4, -36, "N")


def _corner_sink(s):
    s.poly([(-5, 60), (-5, -5), (60, -5), (60, 0), (0, 0), (0, 60)], "wall", 1.4)
    s.poly([(18, 0), (0, 0), (0, 18)], closed=False)
    s.arc((0, 0), 18, 0, 90)


def _pie(s):
    s.poly([(24, 0), (0, 0), (0, 24)], closed=False)
    s.arc((0, 0), 24, 0, 90)


@pytest.mark.parametrize("draw", [_north, _corner_sink, _pie], ids=["north arrow", "corner sink", "quarter-round chair"])
def test_a_quarter_round_thing_is_not_named_at_all(draw, tmp_path):
    got = _plan(tmp_path, "", draw)
    assert _all(got) == 4, got.left


# ── 9. one folding or pocket door is one door ──

@pytest.mark.parametrize("mode", MODES)
def test_a_folding_door_beside_another_doorway_is_one_door(mode, tmp_path):
    def one(s):
        s.folding(30, '30"')
        s.wall(-26, -5, -30, -25)               # a second opening as wide as one half, around the corner
        s.poly([(-5, -25), (0, -25), (0, -5), (-5, -5)], "wall", 1.4)
        s.poly([(-5, 16), (0, 16), (0, 40), (-5, 40)], "wall", 1.4)
    got = _plan(tmp_path, mode, one)
    assert got.named == 6, got.left


@pytest.mark.parametrize("mode", ["doors", "ncs"])
def test_a_pocket_door_and_its_pocket_are_one_door(mode, tmp_path):
    def one(s):
        s.wall(-40, 0)
        s.wall(32, 72)
        s.poly([(-34, -3.4), (0, -3.4), (0, -1.6), (-34, -1.6)], "door", 0.3)
        s.leaf((-16, -3.2), 0, 32, 1)
        s.text(16, 10, '32"')
    got = _plan(tmp_path, mode, one)
    assert got.order == {_w(36): 4} and got.named == 6, (got.order, got.at_least_widths, got.left)


# ── 10. the ways a width is written ──

@pytest.mark.parametrize("text", ["2'8\"", "2/8", "2-8", "2/8 x 6/8", '32" S.C.', '32" HM', '32" F.R.', '32" WD', "2 ft 8 in",
                                  "32\u2033", "2\u2032-8\u2033", "2' 8\"", '32" H.M. DOOR'])
def test_more_ways_to_write_a_width(text):
    from lib import plan_door_sizes as pds
    words = [(w, 100 + 30 * i, 100, 127 + 30 * i, 108, "ltr") for i, w in enumerate(text.split())]
    assert [t["width"] for t in pds.door_sizes(words)[0]] == [32], text


@pytest.mark.parametrize("text", ["3'0\"", '32" C.O.', '32" CLR', '32" MIN. CLR.', "810 mm"])
def test_a_length_at_a_door_that_is_not_read_is_said_to_be_there(text, tmp_path):
    got = _plan(tmp_path, "", lambda s: s.door(32, text))
    assert got.order == {_w(36): 4} and got.named == 6, (got.order, got.left)
    assert not _said(got, "no width is printed"), got.left


@pytest.mark.parametrize("text", ["2/8", '32" S.C.', "2 ft 8 in"])
def test_a_door_that_prints_one_of_them_is_counted(text, tmp_path):
    got = _plan(tmp_path, "", lambda s: s.door(32, text))
    assert got.order == {_w(36): 4, _w(32): 6}, (got.order, got.left)


def test_a_clearance_is_still_no_width():
    from lib import plan_door_sizes as pds
    words = [(w, 100 + 30 * i, 100, 127 + 30 * i, 108, "ltr") for i, w in enumerate('48" MIN. CLEAR SPACE'.split())]
    assert pds.door_sizes(words) == ([], [])


# ── 11. a word off the page's edge ──

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("tag", [None, "D1"])
def test_a_word_off_the_pages_edge_stops_nothing(mode, tag, tmp_path):
    def off(s):
        s.page.insert_text((300, -3), "SEE SHEET A-200", fontsize=8)
    got = _plan(tmp_path, mode, lambda s: s.door(36, None if tag else '36"', tag), schedule(DS), extra=off)
    assert got.order == ({"D1 door": 6, _w(36): 4} if tag else {_w(36): 10}), (got.order, got.left)


# ── 12. a number is short of every door that may be of its width ──

def test_a_door_left_out_puts_every_width_it_may_have_in_doubt():
    from lib import plan_plan_tags as ppt

    def door(**k):
        return dict({"n": 1, "drawn_in": 18.0, "gaps": [24.0], "prints": None, "kind": None, "sliding": False, "leaves": [],
                     "box": (0, 0, 27, 27), "ppi": 1.5}, **k)
    sizes = ppt._sizes([door(prints=(1, 24))])
    assert [ppt.as_wide(sizes, 1, w) for w in (18, 24, 30, 36)] == [1, 1, 0, 0]
    assert ppt.as_wide(ppt._sizes([door(gaps=[]), door()]), 1, 24) == 1
    assert ppt.as_wide(ppt._sizes([door(prints=(1, 24)), door(gaps=[24.0, 24.5])]), 1, 24) == 2     # each once
    assert ppt.as_wide(sizes, 2, 24) == 0


@pytest.mark.parametrize("mode", MODES)
def test_a_width_is_a_minimum_while_a_door_printing_it_is_left_out(mode, tmp_path):
    """Four doors print 24" and are drawn so; a fifth prints 24" at a 24" opening and its leaf is drawn 18"."""
    left = [True]

    def one(s):
        if left:
            left.pop()
            s.walls(24)
            s.leaf((0, 0), 90, 18, -1)
            s.arc((0, 0), 18, 0, 90)
            s.text(12, 14, '24"', 6)
        else:
            s.door(24, '24"')
    got = _plan(tmp_path, mode, one, n=5)
    assert _w(24) not in got.order and got.at_least_widths.get(_w(24)) == 4, (got.order, got.at_least_widths, got.left)


# ── 13. a sheet whose lines are not understood ──

def _strip(s):
    """Two lines closed at both ends as long as a door: a counter, a wall's layer."""
    s.leaf((0, 0), 0, 34, 1, "none")
    s.leaf((0, 60), 0, 30, 1, "none")
    s.leaf((60, 0), 90, 26, 1, "none")


def test_what_is_not_understood_is_not_said_to_be_drawn_doors(tmp_path):
    from lib import plan_plan_tags as ppt
    strips = [{"n": 1, "drawn_in": 30.0, "gaps": [30.0], "leaves": [{"a": (0, 0), "b": (45, 0), "len": 45, "hinge": None}],
               "box": (0, 0, 45, 2), "width_in": None, "tags": [], "kind": None, "sliding": False, "on_layer": False,
               "doorways": [], "why": "no width is printed at this door", "ppi": 1.5} for _ in range(5)]
    said = ppt.not_understood(strips)
    assert "drawn like a door" not in said["detail"] and not re.search(r"\d", said["detail"]) and not said.get("places")


@pytest.mark.parametrize("mode", ["", "doors"])
def test_plain_doors_that_print_nothing_are_named_with_their_number(mode, tmp_path):
    got = _plan(tmp_path, mode, lambda s: s.door(36), base=0)
    assert got.order == {} and got.named == 6 and _said(got, "of the sheet"), got.left


# ── 14. two pieces hung at the two ends of one opening are one door ──

def test_two_unread_pieces_of_one_pair_are_one_drawing(tmp_path):
    def one(s):
        s.walls(48)
        a = math.radians(60)
        # one leaf tapers, the other is one thin heavy line
        s.outline([(0, 0), (22 * math.cos(a), 22 * math.sin(a)), (22 * math.cos(a) + 0.4, 22 * math.sin(a) - 0.4), (3, 0)])
        s.line((48, 0), (48 - 22 * math.cos(a), 22 * math.sin(a)), pen=1.6)
    got = _plan(tmp_path, "doors", one)
    assert got.named == 6, got.left
    assert not [x for x in got.left if re.match(r"\d+ drawings .*: it is", x)], got.left


# ── 15. the width the drawing gives is taken from the opening the leaf hangs in ──

def test_a_second_longer_gap_in_the_wall_does_not_hide_the_leafs_own(tmp_path):
    """Doors that print their width, drawn as wide as their openings; and closets, a leaf as wide as its own opening,
    where the wall behind has a second end a little further on."""
    def closet(s):
        s.wall(-30, 0)
        s.wall(18, 50, -2.5, 0)
        s.wall(22, 50, -5, -2.5)
        s.leaf((0, 0), 90, 18, -1)
        s.arc((0, 0), 18, 0, 90)
    got = _plan(tmp_path, "", closet)
    asked = [i for i in got.items if i.get("confirm_width_in")]
    assert [(i["confirm_width_in"], i["count"]) for i in asked] == [(18, 6)], (asked, got.left)


def test_the_question_says_what_was_measured():
    from lib import plan_width_questions as wq
    it = {"kind": wq.ITEMS, "class": "untagged", "confirm_width_in": 20, "leaves": 1, "count": 1, "counted": False,
          "sheet": "A-1", "places": [[0, 0, 9, 9]], "measured": {"leaf": 18.0, "opening": 20.0}}
    q = wq.every("p", [it])[0]
    assert '18"' in q["help"] and '20"' in q["help"] and "opening" in q["help"], q["help"]


@pytest.mark.parametrize("ppi", [1.5, 2.25])
@pytest.mark.parametrize("mode", MODES)
def test_a_folding_door_with_the_wall_lines_at_its_fold_is_one_door(mode, ppi, tmp_path):
    """The dashed edges of the opening lie, by chance, where a swing round the fold would."""
    def one(s):
        s.wall(-30, 0)
        s.wall(24, 54)
        for y in (0, -5):
            for k in range(6):
                s.line((4 * k, y), (4 * k + 2.4, y), "wall", 0.25)
        s.leaf((24, 0), 120, 12, 1)
        s.leaf((11, 0), 60, 12, -1)
    got = _plan(tmp_path, mode, one, ppi=ppi)
    assert (got.order, got.named) == ({_w(36): 4}, 6) and _said(got, "a folding door is drawn here"), got.left


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("w", [30, 36])
def test_a_pairs_width_beyond_its_wall_is_the_pairs(mode, w, tmp_path):
    """(2)36" at the middle of the opening is as far from each leaf as it can be."""
    def one(s):
        s.pair(w)
        s.text(w, -24, f'(2){w}"')
    got = _plan(tmp_path, mode, one, turned=False)
    assert got.order == {_w(36): 4, _w(w, True): 6}, (got.order, got.left)


@pytest.mark.parametrize("swapped", [True, False])
def test_two_doors_that_may_have_each_others_tags_put_both_widths_in_doubt(swapped, tmp_path):
    def more(s):
        s.cell(*CELLS[12]).door(24, None, '24"')
        s.cell(*CELLS[13]).door(36, None, '36"')
        if swapped:
            s.cell(*CELLS[14]).door(36, None, '24"')
    got = _plan(tmp_path, "ncs", lambda s: s.door(24, None, '36"'), n=1, extra=more)
    counts = {'Door tags by width 24" doors': 2 if swapped else 1, 'Door tags by width 36" doors': 2}
    if swapped:
        assert got.at_least_widths == {**counts, _w(36): 4} and not got.order, (got.order, got.at_least_widths)
    else:                       # one tag that says another width than is drawn is said, and nothing is short of it
        assert got.order == {**counts, _w(36): 4}, (got.order, got.at_least_widths)
    assert any("the tag says" in x for x in got.check), got.check


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("w,over", [(28, 3), (28, 6), (32, 6), (36, 6)])
def test_panels_that_slide_past_each_other_are_no_pocket_door(mode, w, over, tmp_path):
    """The walls' faces, or the lines of a threshold, run past the panels on both sides, as they do past a pocket."""
    def one(s):
        gap = 2 * w - over
        s.walls(gap)
        for y in (0, -5):
            s.line((0, y), (gap, y), "wall", 1.4)
        s.leaf((0, -4.0), 0, w, 1)
        s.leaf((w - over, -2.4), 0, w, 1)
        s.oval(gap / 2, 14, f'{w}"')
    got = _plan(tmp_path, mode, one, n=3)
    if mode == "ncs":
        assert got.order == {_w(36): 4, f'Sliding door, tagged {w}"': 3}, (got.order, got.left)
    else:
        assert not any(k.startswith("Door tags") for k in {**got.order, **got.at_least_widths}), got.order


@pytest.mark.parametrize("mode", ["doors", "ncs"])
def test_a_width_printed_at_ink_on_the_door_layer_is_in_doubt_too(mode, tmp_path):
    def one(s):
        s.walls(36)
        s.line((0, 0), (25.5, 25.5))
        s.text(18, 34, '36"')
    got = _plan(tmp_path, mode, one, turned=False)
    assert (got.order, got.at_least_widths, got.named) == ({}, {_w(36): 4}, 6), (got.order, got.left)


def test_a_number_no_schedule_lists_is_said_to_be_not_counted(tmp_path):
    got = _plan(tmp_path, "ncs", lambda s: (s.door(36), s.box(18, 30, "77", shape="circle")), schedule(NUMBERS), n=1)
    assert not any("counted by its tag" in x and x.startswith("77") for x in got.check), got.check
    assert _said(got, "77 (1)"), got.left


def _lift(s, words=None):
    s.wall(-30, 0)
    s.wall(42, 72)
    for y in (-2.5, 7.5):
        s.leaf((0, y), 0, 21, 1)
        s.leaf((21, y), 0, 21, 1)
    if words:
        s.text(21, 40, words)


@pytest.mark.parametrize("mode", MODES)
def test_an_elevators_doors_at_a_shaft_with_no_label_are_one_opening_and_said_so(mode, tmp_path):
    got = _plan(tmp_path, mode, _lift, n=2)
    assert (got.order, got.named) == ({_w(36): 4}, 2) and _said(got, "as an elevator's doors are"), got.left


@pytest.mark.parametrize("mode", MODES)
def test_an_elevators_doors_at_a_labelled_shaft_are_its_elevator_door(mode, tmp_path):
    got = _plan(tmp_path, mode, lambda s: _lift(s, "ELEVATOR"), n=2)
    assert got.order == {_w(36): 4, "Elevator doors": 2}, (got.order, got.left)


def test_on_a_sheet_of_other_linework_the_elevators_doors_are_still_named(tmp_path):
    def many(s):
        for k in range(24):
            s.cell(*CELLS[k]).leaf((60, 60), 30, 30, 1)
            s.arc((60, 60), 30, 30, 120)
    got = _plan(tmp_path, "", _lift, n=2, base=0, extra=many)
    assert _said(got, "as an elevator's doors are"), got.left


@pytest.mark.parametrize("mode", MODES)
def test_the_glass_drawn_inside_a_leaf_is_no_second_door(mode, tmp_path):
    def one(s):
        s.door(36, '36"')
        s.poly([(0.5, 6), (0.5, 30), (1.1, 30), (1.1, 6)])
    got = _plan(tmp_path, mode, one)
    assert got.order == {_w(36): 10} and not got.named, (got.order, got.left)


@pytest.mark.parametrize("whole", [10, 12, 14])
def test_whole_doors_among_a_sheet_of_loose_lines_prove_no_reading(whole, tmp_path):
    """Of hundreds of lines read as doors some are drawn like a whole door: they do not vouch for the others."""
    def many(s):
        for k in range(whole, 24):
            s.cell(*CELLS[k])
            for x in (0, 90):
                s.leaf((x, 60), 30, 30, 1)
                s.arc((x, 60), 30, 30, 120)
    got = _plan(tmp_path, "", lambda s: s.door(36, None), n=0, base=4,
                extra=lambda s: ([s.cell(*CELLS[k]).door(36, None) for k in range(4, whole)], many(s)))
    assert not got.order and _said(got, "did not let us tell a door with no tag"), (got.order, got.left)
    assert not _said(got, "no width is printed"), got.left
