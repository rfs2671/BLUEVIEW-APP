"""Three rules of the drawn doors, each on a drawing made here. A door with a tag's words or outline at it has a tag, read or
not: it is never "a door with no tag". A dimension is a door's size only where its ends stand at the clear opening. The lines
of a threshold are no wall between a door and its tag. Synthetic drawings only.
Run alone: python -m pytest tests/test_doors_with_a_tag_that_was_not_read.py"""
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

fitz = pytest.importorskip("fitz")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from door_sheet import MODES, Read, Sheet, schedule  # noqa: E402
from test_what_the_fourth_review_of_drawn_doors_found import FEET, _least, _marks, _place, _said, _sure  # noqa: E402

W36, PAIR24 = ('Doors with no tag, by width 36" doors', 'Doors with no tag, by width pair of 24" doors')


@pytest.fixture(autouse=True)
def _every_sheet_is_read(caplog):
    """A sheet whose reading breaks is told as "at least", and a test of these would pass on that."""
    yield
    assert not [r.getMessage() for r in caplog.get_records("call") if r.exc_info]


def _over(s, x, y, mark, length="17'-6\""):
    """A door's tag with the number of a dimension printed over its mark."""
    s.oval(x, y, mark)
    s.text(x - 4, y, length, 7)


def _dimension(s, a, b, y, words, ends="slash"):
    """A dimension along the wall from `a` to `b`, `y` inches off it: its line, its two ends, the number upright beside it."""
    s.line((a, y), (b, y), "note", 0.15)
    for x, to in ((a, 1), (b, -1)):
        s.line((x, y - 5), (x, y + 5), "note", 0.1)
        if ends == "slash":
            s.line((x - 2.5, y - 2.5), (x + 2.5, y + 2.5), "note", 0.5)
        elif ends == "arrow":
            for off in (1.2, -1.2):
                s.line((x, y), (x + 4 * to, y + off), "note", 0.3)
    s.text((a + b) / 2, y - 9, words, 6)


def _doors_named(got):
    return [x for x in got.left if "no tag and" in x]


# ── 1. a tag that was not read ───────────────────────────────────────────────

@pytest.mark.parametrize("mode", MODES)
def test_a_door_whose_tag_is_printed_over_is_no_door_with_no_tag(mode, tmp_path):
    s = Sheet(mode)
    _place(s, [lambda: s.door(36, None, "D1")] * 5 + [lambda: (s.door(36), _over(s, 18, 24, "D1"))]
           + [lambda: s.door(30, None, "D2")] * 3)
    got = Read(s.read(tmp_path), [_marks(D1=36, D2=30)])
    assert not _doors_named(got), got.left
    assert _sure(got, "D1 door") in (None, 6), got.order
    assert _sure(got, "D2 door") == 3, (got.order, got.left)
    if _sure(got, "D1 door") is None:
        assert _least(got, "D1 door") == 5 and _said(got, "D1 (1)"), (got.at_least_widths, got.left)


def test_a_tag_with_no_words_to_read_holds_every_type_it_could_be(tmp_path):
    """The outline is the door tags' own. The door is 36 wide: it may be a D1, and is no D2."""
    s = Sheet("ncs")
    _place(s, [lambda: s.door(36, None, "D1")] * 4 + [lambda: s.door(30, None, "D2")] * 3
           + [lambda: (s.door(36), s.oval(18, 24, "#*~"))])
    got = Read(s.read(tmp_path), [_marks(D1=36, D2=30)])
    assert not _doors_named(got), got.left
    assert _said(got, "tag that could not be read"), got.left
    assert _least(got, "D1 door") == 4 and _sure(got, "D2 door") == 3, (got.order, got.at_least_widths)


def test_letters_in_the_doors_round_tags_are_tags(tmp_path):
    """The marks are bare letters in circles on a plan with no layers."""
    s = Sheet("")
    draws = [lambda: (s.door(36), s.box(18, 24, "A", shape="circle"))] * 3 + [lambda: (s.door(30), s.box(15, 24, "B", shape="circle"))] * 3
    _place(s, draws + [lambda: s.door(32)] * 2)
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    assert not [x for x in _doors_named(got) if not x.startswith("2 doors")], got.left
    for m in "AB":
        assert _sure(got, f"Type {m} door") == 3 or _said(got, f"{m} (3)"), (got.order, got.left)


@pytest.mark.parametrize("mode", ["", "doors"])
def test_a_number_in_brackets_is_the_doors_mark(mode, tmp_path):
    """The doors are numbered as their rooms are: 101, 101B; the number of the door stands in brackets."""
    s = Sheet(mode)

    def one(mark, room=None):
        s.door(36)
        s.text(18, 24, f"({mark})", 7)
        if room:
            s.text(18, 60, "OFFICE", 7)
            s.text(18, 68, room, 7)
    _place(s, [lambda: one("101", "101"), lambda: one("101B"), lambda: one("102", "102"), lambda: one("102B"),
               lambda: one("103", "103"), lambda: one("103B")])
    got = Read(s.read(tmp_path), [schedule({m: FEET[36] for m in ("101", "101B", "102", "102B", "103", "103B")})])
    assert not _doors_named(got), got.left
    for m in ("101", "102B"):
        assert _sure(got, f"{m} door") == 1 or _least(got, f"{m} door") == 1 or _said(got, f"{m} (1)"), (got.at_least_widths, got.left)


# neighbours: what stands near an ordinary door with no tag and is no tag of it

def _room(s):
    s.text(18, 40, "OFFICE", 7)
    s.text(18, 48, "101", 7)


def _wall_type(s):
    x, y = -14, 14
    s.outline([(x - 9, y), (x, y - 9), (x + 9, y), (x, y + 9)], "note")
    s.text(x, y, "1", 7)


def _window(s):
    s.outline([(-24 + 9 * math.cos(math.radians(a)), 16 + 9 * math.sin(math.radians(a))) for a in range(0, 360, 60)], "glaz")
    s.text(-24, 16, "W1", 7)


def _far_dimension(s):
    _dimension(s, -60, 150, 34, "17'-6\"")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("near", [_room, _wall_type, _window, _far_dimension])
def test_what_is_no_door_tag_makes_no_unread_tag(near, mode, tmp_path):
    s = Sheet(mode)
    _place(s, [lambda: s.door(30, None, "D1")] * 4 + [lambda: (s.door(36, '36"'), near(s))] * 3)
    got = Read(s.read(tmp_path), [_marks(D1=30, D2=32)])
    assert _sure(got, "D1 door") == 4 and _sure(got, W36) == 3, (got.order, got.left)
    assert not _said(got, "could not be read"), got.left


def test_a_window_tag_with_a_door_marks_letter_makes_no_unread_tag(tmp_path):
    """The doors' letters stand in circles; C, a window type too, stands in a hexagon beside a door with no tag."""
    s = Sheet("")

    def door(w, mark):
        s.door(w)
        s.box(w / 2, 26, mark, shape="circle")

    def beside():
        s.door(32)
        s.outline([(18 + 9 * math.cos(math.radians(a)), -26 + 9 * math.sin(math.radians(a))) for a in range(0, 360, 60)], "glaz")
        s.text(18, -26, "C", 7)
    _place(s, [lambda: door(36, "A")] * 3 + [lambda: door(32, "C")] * 3 + [beside] * 2)
    windows = schedule({"C": "4'-0\"", "F": "3'-0\""}, name="WINDOW SCHEDULE")
    got = Read(s.read(tmp_path), [_marks(A=36, C=32), windows])
    assert _sure(got, "Type A door") == 3 and _said(got, "2 doors have no tag"), (got.order, got.left)
    assert not _said(got, "tag could not be read, so"), got.left


@pytest.mark.parametrize("apart, marks", [((8, 7), None), ((60, 0), ["3"])])
def test_a_hardware_number_in_a_read_tag_is_no_other_doors_mark(apart, marks, monkeypatch):
    """Mark 4 is read as one door's. The 3 in the same tag is its hardware set, not the mark of the next door; a 3 of its own is."""
    from lib import plan_door_leaves as dl, plan_plan_tags as ppt
    four, three = (100.0, 100.0), (400.0, 100.0)
    tagged = {"tags": [{"text": "4", "x": four[0], "y": four[1]}], "at": four}
    other = {"tags": [{"text": "3", "x": three[0], "y": three[1]}], "at": three}
    bare = {"tags": [], "at": (130.0 + apart[0], 100.0)}
    places = [("4", *four), ("3", *three), ("3", four[0] + apart[0], four[1] + apart[1])]
    monkeypatch.setattr(ppt, "_printed_marks", lambda *_a: [{"text": t, "x": x, "y": y, "look": "plain", "strange": 0} for t, x, y in places])
    monkeypatch.setattr(dl, "_walls_of", lambda *_a: None)
    monkeypatch.setattr(dl, "wall_between", lambda *_a: False)
    monkeypatch.setattr(dl, "_reach", lambda o, p, _ppi: 20 + math.dist(o["at"], p))
    ppt._tags_not_read(None, [tagged, other, bare], [bare], ["3", "4"], [], [], {}, 1.5)
    assert bare.get("text_marks") == marks


# ── 2. where a dimension's ends stand ────────────────────────────────────────

def _framed(s, w, n, frame, words, outside, ends):
    """A door of `n` leaves in a frame `frame` inches wide, with a dimension over the opening or over the outside of the frame."""
    gap = n * w
    s.pair(w) if n == 2 else s.door(w)
    for x in (-frame, gap):
        s.outline([(x, -5), (x + frame, -5), (x + frame, 0), (x, 0)], "door")
    _dimension(s, -frame if outside else 0, gap + frame if outside else gap, -16, words, ends)


TURNS, ENDS = pytest.mark.parametrize("turn", [0, 22, 90, 135]), pytest.mark.parametrize("ends", ["slash", "arrow", "lines"])


def _three(turn, tmp_path, *how):
    s = Sheet("")
    for k in range(3):
        s.cell(400 + 500 * k, 600, turn)
        _framed(s, *how)
    return Read(s.read(tmp_path))


@TURNS
@ENDS
@pytest.mark.parametrize("w, n, frame, words", [(24, 2, 1.5, "4'-3\""), (30, 2, 2.0, "5'-4\""), (36, 1, 1.0, "3'-2\""), (36, 1, 1.0, '38"'),
                                                (34, 1, 1.0, "3'-0\"")])
def test_a_dimension_over_the_outside_of_the_frame_is_no_doors_width(w, n, frame, words, ends, turn, tmp_path):
    got = _three(turn, tmp_path, w, n, frame, words, True, ends)
    assert not got.order, got.order
    assert _said(got, "3 doors have no tag"), got.left


@TURNS
@ENDS
@pytest.mark.parametrize("w, n, words, what", [(36, 1, '36"', W36), (24, 2, '48"', PAIR24)])
def test_a_dimension_over_the_clear_opening_is_the_width(w, n, words, what, ends, turn, tmp_path):
    got = _three(turn, tmp_path, w, n, 1.5, words, False, ends)
    assert _sure(got, what) == 3, (got.order, got.left)


@pytest.mark.parametrize("turn", [0, 90])
@pytest.mark.parametrize("ends", ["slash", "lines"])
def test_a_doors_own_label_by_another_things_dimension_is_the_width(ends, turn, tmp_path):
    """(2)24" is said of two leaves. The line by it, one leaf long, measures something else."""
    s = Sheet("")
    for k in range(3):
        s.cell(400 + 500 * k, 600, turn).pair(24)
        _dimension(s, 12, 36, -16, '(2)24"', ends)
    got = Read(s.read(tmp_path))
    assert _sure(got, PAIR24) == 3, (got.order, got.left)


@pytest.mark.parametrize("off, more", [(0, False), (10, True)])
def test_a_leaf_drawn_short_of_its_opening_has_the_openings_width(off, more):
    """A leaf 22 wide drawn in an opening of 24, 27 with its frame: 24 between the jambs is its size, 24 off them is not."""
    from lib import plan_door_leaves as dl
    a = 100 + off
    lines = [((a, 100), (a + 24, 100)), *(((x - 3, 103), (x + 3, 97)) for x in (a, a + 24))]
    page = SimpleNamespace(drawings=[{"items": [("l", *q)]} for q in lines])
    door = {"n": 1, "drawn_in": 22.0, "gaps": [24.0, 27.0], "hinges": None, "doorways": [((100, 112), (124, 112))],
            "leaves": [{"a": (100, 112), "b": (100, 134), "hinge": (100, 112), "len": 22.0}], "centre": (100, 123)}
    said = {"at": (a + 12, 92), "width": 24.0, "n": None, "box": (a + 7, 89, a + 17, 95)}
    assert dl._measures_more(page, door, said, 1.0) is more


# ── 3. a threshold is no wall ────────────────────────────────────────────────

SPLIT = {"door": "A-DOOR-PANL", "swing": "A-DOOR-SWNG", "iden": "A-DOOR-IDEN", "glaz": "A-GLAZ", "wall": "A-WALL"}


def _aslant(s, w, n, words, tag, sill):
    """A door of `n` solid leaves 85 degrees open, drawn before its wall; its width on its own side, its tag on the other, and the
    outline of a threshold from jamb to jamb between them."""
    for hinge, side in (((0, 0), 1), ((n * w, 0), -1))[:n]:
        a, t = math.radians(85 if side == 1 else 95), 1.75 * side
        u = (math.cos(a), math.sin(a))
        tip = (hinge[0] + u[0] * w, hinge[1] + u[1] * w)
        s.outline([hinge, tip, (tip[0] - u[1] * t, tip[1] + u[0] * t), (hinge[0] - u[1] * t, hinge[1] + u[0] * t)], "door", 0.1, (0, 0, 0))
        s.curve(hinge, w, 0 if side == 1 else 180, 90, "swing")
    for a, b in ((-30, 0), (n * w, n * w + 30)):
        s.outline([(a, -5), (b, -5), (b, 0), (a, 0)], "wall", 1.4, (0.8, 0.8, 0.8))
    s.outline([(0, -5), (n * w, -5), (n * w, 0), (0, 0)], sill, 0.12)
    s.text(n * w / 2, w * 0.4, words)
    s.oval(n * w / 2, -18, tag)


@pytest.mark.parametrize("ppi", [1.5, 2.25])
@pytest.mark.parametrize("sill", ["wall", "door"])
def test_a_tag_across_the_threshold_is_the_doors(sill, ppi, tmp_path):
    s = Sheet("ncs", layers=SPLIT, ppi=ppi)
    _place(s, [lambda: s.door(36, None, "D1")] * 4 + [lambda: _aslant(s, 32, 1, '32"', "D2", sill)] * 2
           + [lambda: _aslant(s, 36, 2, "6'-0\"", "D3", sill)] * 2)
    got = Read(s.read(tmp_path), [_marks(D1=36, D2=32, D3=72)])
    assert got.order == {"D1 door": 4, "D2 door": 2, "D3 door": 2}, (got.order, got.left)


def test_a_mark_with_no_door_beside_a_door_with_no_tag_leaves_no_sure_number(tmp_path):
    """A wall runs on past the door between it and the mark: the mark is not read as the door's, and the door is no sure one either."""
    s = Sheet("ncs", layers=SPLIT)

    def across():
        _aslant(s, 32, 1, '32"', "D2", "wall")
        s.wall(-60, 92, -12, -9)
    _place(s, [lambda: s.door(36, None, "D1")] * 4 + [across] * 2)
    got = Read(s.read(tmp_path), [_marks(D1=36, D2=32)])
    assert not [w for w in got.order if "no tag" in w], got.order
    assert _sure(got, "D1 door") == 4, (got.order, got.left)
    assert _sure(got, "D2 door") == 2 or _said(got, "D2"), got.left


# ── 4. the same letters name the walls ───────────────────────────────────────

def _bubble(s, x, words, off=26, shape="circle", to=0.0):
    """A wall's type: the letter in an outline, with a line from it to the wall's face at `x`."""
    r = (10 if shape == "circle" else 6.25) / s.ppi
    s.box(x, off, words, shape=shape)
    s.line((x, off - r), (x, to), "note", 0.25)


def _on_the_leaf(s, w, mark, **how):
    """A door open 30 degrees with its mark printed small on the leaf."""
    s.door(w, deg=30, **how)
    a = math.radians(30)
    s.text(0.5 * w * math.cos(a), 0.5 * w * math.sin(a), mark, 5)


@pytest.mark.parametrize("turn", [0, 90])
@pytest.mark.parametrize("shape", ["circle", "box"])
def test_a_letter_with_a_line_to_a_wall_counts_no_door(shape, turn, tmp_path):
    """The walls are named A and C in outlines with a line to the wall; the doors are, too, in plain letters on their leaves."""
    s = Sheet("")

    def one(w, mark, wall):
        s.turn = turn
        _on_the_leaf(s, w, mark)
        s.wall(w + 30, w + 90)
        _bubble(s, w + 50, wall, shape=shape)
    _place(s, [lambda: one(36, "C", "A")] * 3 + [lambda: one(36, "C", "C")] + [lambda: one(32, "A", "A")] * 2)
    got = Read(s.read(tmp_path), [_marks(A=32, C=36)])
    assert _sure(got, "Type C door") in (None, 4) and _sure(got, "Type A door") in (None, 2), (got.order, got.left)
    assert not _doors_named(got), got.left
    assert _sure(got, "Type C door") == 4 or _said(got, "C (4)"), got.left


def test_a_door_tag_with_a_line_to_its_door_is_the_doors(tmp_path):
    """Its line ends in the doorway, between the ends of the wall."""
    s = Sheet("")

    def one(w, mark):
        s.door(w)
        s.box(w / 2, -40, mark, shape="circle")
        s.line((w / 2, -40 + 10 / s.ppi), (w / 2, -5), "note", 0.25)
    _place(s, [lambda: one(36, "A")] * 3 + [lambda: one(30, "B")] * 3)
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    assert _sure(got, "Type A door") == 3 and _sure(got, "Type B door") == 3, (got.order, got.left)


def test_a_door_tag_beside_a_wall_with_other_lines_at_it_is_the_doors(tmp_path):
    """Two lines leave the tag (a hatch, a counter's edge): neither is a leader."""
    s = Sheet("")

    def one(w, mark):
        s.door(w)
        s.box(w / 2, 26, mark, shape="circle")
        r = 10 / s.ppi
        for k in (-1, 1):
            s.line((w / 2 + k * r, 26), (w / 2 + k * (r + 30), 26), "note", 0.25)
    _place(s, [lambda: one(36, "A")] * 3 + [lambda: one(30, "B")] * 3)
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    assert _sure(got, "Type A door") == 3 and _sure(got, "Type B door") == 3, (got.order, got.left)


def test_one_line_to_a_wall_does_not_make_the_doors_outline_the_walls(tmp_path):
    """The mark of two roll-up doors, whose leaves could not be read: a line runs from each to the wall over the opening. The other
    doors have their marks in the same outline."""
    s = Sheet("")

    def roll_up():
        s.wall(-30, 150)
        _bubble(s, 60, "C")
    _place(s, [lambda: (s.door(36), s.box(18, 24, "A", shape="circle"))] * 3 + [lambda: (s.door(30), s.box(15, 24, "B", shape="circle"))] * 3
           + [roll_up] * 2)
    got = Read(s.read(tmp_path), [_marks(A=36, B=30, C=36)])
    assert _sure(got, "Type A door") == 3 and _sure(got, "Type B door") == 3, (got.order, got.left)
    assert _said(got, "no door could be read at these marks") and not _said(got, "wall types"), got.left


def test_the_walls_letters_do_not_take_the_doors_letter_and_number(tmp_path):
    """Walls A and B, doors D1 and D2, all in one kind of circle."""
    s = Sheet("")

    def one(w, mark, wall):
        s.door(w)
        s.box(w / 2, 24, mark, shape="circle")
        s.wall(w + 30, w + 110)
        _bubble(s, w + 70, wall)
    _place(s, [lambda: one(36, "D1", "A")] * 3 + [lambda: one(30, "D2", "B")] * 3)
    got = Read(s.read(tmp_path), [_marks(D1=36, D2=30)])
    assert _sure(got, "D1 door") == 3 and _sure(got, "D2 door") == 3, (got.order, got.left)


# ── 5. the last look at the doors said to have no tag ────────────────────────

@pytest.mark.parametrize("mode", MODES)
def test_a_mark_that_stands_on_a_door_is_its_tag_whatever_the_other_tags_look_like(mode, tmp_path):
    """The sheet's tags are letters in circles; two more doors have the letter alone, on the leaf."""
    s = Sheet(mode)
    _place(s, [lambda: (s.door(36), s.box(18, 24, "A", shape="circle"))] * 3 + [lambda: (s.door(30), s.box(15, 24, "B", shape="circle"))] * 3
           + [lambda: _on_the_leaf(s, 36, "A")] * 2)
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    assert _sure(got, "Type A door") in (None, 5), (got.order, got.left)
    assert _sure(got, "Type B door") == 3, (got.order, got.left)
    assert not _doors_named(got), got.left


@pytest.mark.parametrize("mode", MODES)
def test_a_letter_that_stands_beside_a_door_and_not_on_it_is_not_settled(mode, tmp_path):
    """A letter past the jamb, by the wall. That it stands beside the door says neither that it is its tag nor that it is another
    thing's: type A and the doors counted by their printed width are both "at least", and the letter is named."""
    s = Sheet(mode)
    _place(s, [lambda: (s.door(36), s.box(18, 24, "A", shape="circle"))] * 3 + [lambda: (s.door(30), s.box(15, 24, "B", shape="circle"))] * 3
           + [lambda: (s.door(36, '36"'), s.text(-22, 16, "A", 7))] * 2)
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    assert _sure(got, "Type A door") is None and _least(got, "Type A door") == 3, (got.order, got.left)
    assert _sure(got, "Type B door") == 3 and _said(got, "A (2)") and _sure(got, W36) is None, (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
def test_a_number_in_a_diamond_in_the_swing_is_not_counted_where_door_tags_are_circles(mode, tmp_path):
    """Doors 1 and 2 in circles; a door with its width printed and, in its swing, a 1 in a diamond with no line to a wall: it is not
    counted as a door 1, and that it looks unlike the others does not settle it."""
    s = Sheet(mode)

    def other():
        s.door(36, '36"')
        s.outline([(9, 24), (18, 15), (27, 24), (18, 33)], "note")
        s.text(18, 24, "1", 7)
    _place(s, [lambda: (s.door(36), s.box(18, 24, "1", shape="circle"))] * 3 + [lambda: (s.door(30), s.box(15, 24, "2", shape="circle"))] * 3
           + [other])
    got = Read(s.read(tmp_path), [_marks(**{"1": 36, "2": 30})])
    assert _sure(got, "Type 1 door") is None and _least(got, "Type 1 door") == 3, (got.order, got.left)
    assert _sure(got, "Type 2 door") == 3 and _said(got, "1 (1): "), (got.order, got.left)
    assert not _said(got, "1 (1): the door at this tag"), got.left


@pytest.mark.parametrize("doors, walls, theirs", [(3, 1, True), (1, 3, False)])
def test_a_number_in_an_outline_that_stands_on_door_after_door_is_the_doors(doors, walls, theirs, tmp_path):
    """The door tags are circles. The same diamond on three doors and one elsewhere is a door's tag too; on one door and at three
    walls it is not shown to be."""
    s = Sheet("")

    def diamond(door):
        if door:
            s.door(36)
        else:
            s.wall(-30, 60)
        s.outline([(9, 24), (18, 15), (27, 24), (18, 33)], "note")
        s.text(18, 24, "1", 7)
    _place(s, [lambda: (s.door(36), s.box(18, 24, "1", shape="circle"))] * 3 + [lambda: (s.door(30), s.box(15, 24, "2", shape="circle"))] * 3
           + [lambda: diamond(True)] * doors + [lambda: diamond(False)] * walls)
    got = Read(s.read(tmp_path), [_marks(**{"1": 36, "2": 30})])
    assert _sure(got, "Type 1 door") is None and _sure(got, "Type 2 door") == 3, (got.order, got.left)
    assert bool(_said(got, f"1 ({doors}): the door at ")) == theirs, got.left


# ── 6. two tags that touch ───────────────────────────────────────────────────

def _tall(s, x, mark, y=26):
    """A tag with the door's mark over its hardware set."""
    c = s.at(x, y)
    s.page.draw_rect(fitz.Rect(c.x - 13, c.y - 10, c.x + 13, c.y + 10), color=(0, 0, 0), width=0.6, oc=s.layers.get("iden", 0))
    s.text(x, y - 3.5 / s.ppi, mark, 7)
    s.text(x, y + 5 / s.ppi, "A3", 6)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("a, b", [("1", "3"), ("D1", "D2")])
def test_two_tags_that_touch_leave_both_marks_at_least(a, b, mode, tmp_path):
    s = Sheet(mode)
    _place(s, [lambda: (s.door(36), _tall(s, 18, a))] * 3 + [lambda: (s.door(30), _tall(s, 15, b))] * 3)
    s.cell(300 + 60 * s.ppi, 1100).door(30)
    s.cell(300, 1100).door(36)
    k = 13 / s.ppi
    _tall(s, 50 - k, a)
    _tall(s, 50 + k, b)
    got = Read(s.read(tmp_path), [_marks(**{a: 36, b: 30})])
    for m in (a, b):
        what = f"{m} door" if m[0] == "D" else f"Type {m} door"
        assert _sure(got, what) in (None, 4), (got.order, got.left)
        assert _sure(got, what) == 4 or _least(got, what) == 3, (got.order, got.at_least_widths, got.left)


def test_every_listed_word_of_an_unsettled_tag_is_at_least():
    """The door's tag reads 1/A3/4/A3: it may be a 1 or a 4. 2 is no word of it; A3 is listed nowhere."""
    from lib import plan_door_ledger as pdl
    marks = ["1", "2", "4"]
    assert pdl.words_of("1/A3/4/A3", marks) == ["1", "4"] and pdl.words_of("4", marks) == [] and pdl.words_of("14/A2", marks) == []
    led = {"rows": [], "items": []}
    pdl.unsettled(led, [{"subject": "1/A3/4/A3", "class": "other_kind", "count": 1, "counted": False, "places": [[1, 2, 3, 4]]}], lambda _m: True, marks)
    assert {r["row"][1] for r in led["rows"] if r["doubt"]} >= {"1", "4"} and "2" not in {r["row"][1] for r in led["rows"]}


def test_a_section_mark_beside_a_door_that_has_its_tag_changes_nothing(tmp_path):
    """1/A3 in a circle is a section's; the door beside it has a tag of its own."""
    s = Sheet("ncs")
    _place(s, [lambda: (s.door(36), s.box(18, 24, "1"))] * 3 + [lambda: (s.door(30), s.box(15, 24, "3"))] * 3)
    c = s.cell(300, 300).at(75, 40)
    s.page.draw_circle(c, 12, color=(0, 0, 0), width=0.6, oc=s.layers.get("note", 0))
    s.text(75, 40 - 4 / s.ppi, "1", 6)
    s.text(75, 40 + 4 / s.ppi, "A3", 6)
    got = Read(s.read(tmp_path), [_marks(**{"1": 36, "3": 30})])
    assert _sure(got, "Type 1 door") == 3 and _sure(got, "Type 3 door") == 3, (got.order, got.left)
