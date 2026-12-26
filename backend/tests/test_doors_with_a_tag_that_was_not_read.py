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
