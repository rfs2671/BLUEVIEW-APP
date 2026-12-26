"""Each place a plan prints a listed door mark is counted, or is shown to be another thing's, or is named as not settled, and then
the mark's number is "at least". And one printed mark is one tag, however many outlines are read round it. Synthetic drawings only.
Run alone: python -m pytest tests/test_every_printed_door_mark_is_accounted_for.py"""
import math
import random
import sys
from pathlib import Path

import pytest

fitz = pytest.importorskip("fitz")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from door_sheet import MODES, Read, Sheet, schedule  # noqa: E402
from test_what_the_fourth_review_of_drawn_doors_found import _least, _place, _said, _sure  # noqa: E402
from test_doors_with_a_tag_that_was_not_read import _doors_named  # noqa: E402


@pytest.fixture(autouse=True)
def _every_sheet_is_read(caplog):
    """A sheet whose reading breaks is told as "at least", and a test of these would pass on that."""
    yield
    assert not [r.getMessage() for r in caplog.get_records("call") if r.exc_info]


def _tag(s, x, y, mark):
    """A mark in a square with round corners, each side and each corner a stroke of its own."""
    c, w, h, r, pen = s.at(x, y), 5.5, 6.0, 3.0, {"color": (0, 0, 0), "width": 0.5, "oc": s.layers.get("iden", 0)}
    k = 0.4477 * r
    for a, b in (((w - r, h), (r - w, h)), ((w, h - r), (w, r - h))):
        for z in (1, -1):
            s.page.draw_line(*[(c.x + z * p, c.y + z * q) for p, q in (a, b)], **pen)
    for u in (1, -1):
        for v in (1, -1):
            s.page.draw_bezier(*[(c.x + u * p, c.y + v * q) for p, q in ((w - r, h), (w - k, h), (w, h - k), (w, h - r))], **pen)
    s.page.insert_text((c.x - fitz.get_text_length(mark, fontsize=7) / 2, c.y + 2.5), mark, fontsize=7)


def _window(s, mark, w=48):
    """A window in a wall with its mark in a circle outside."""
    s.walls(w)
    for y in (-4, -2.5, -1):
        s.line((0, y), (w, y), "glaz", 0.3)
    s.box(w / 2, -24, mark, shape="circle", layer="glaz")


def _marks(name="DOOR SCHEDULE", **inches):
    return schedule({m: f"{v // 12}'-{v % 12}\"" for m, v in inches.items()}, name)


def _led(s, w, mark, kind="door", drain=False):
    """A door with its tag off the wall's other side and a line from the tag to the door. `drain`: a fixture's small circle stands
    round the tag's letter."""
    getattr(s, kind)(w)
    mid = w if kind == "sliding" else w / 2
    _tag(s, mid, -34, mark)
    s.line((mid, -34 + 6 / s.ppi), (mid, -4), "note", 0.25)
    if drain:
        c = s.at(mid, -34)
        s.page.draw_circle((c.x - 1.5, c.y), 4.5, color=(0, 0, 0), width=0.4)


# ── 1. no mark goes without a word ───────────────────────────────────────────

@pytest.mark.parametrize("shared", [3, 0])
def test_the_one_mark_in_a_fixtures_circle_is_not_the_types_whole_number(shared, tmp_path):
    """The outline of the tags could not be learned, and the one D that stands in a small circle was read: 1 of 4, and the other
    three went without a word. (The windows' marks are the doors' letters too.)"""
    s = Sheet("")
    _place(s, [lambda: _led(s, 36, "A")] * 2 + [lambda: _led(s, 30, "B")] * 2 + [lambda: _led(s, 32, "D", "sliding")] * 3
           + [lambda: _led(s, 32, "D", "sliding", True)] + [lambda: _led(s, 60, "F", "folding")] * 2
           + [lambda: _window(s, "A")] * 3 + [lambda: _window(s, "B")] * shared + [lambda: _led(s, 34, "E")] * 2)
    got = Read(s.read(tmp_path), [_marks(A=36, B=30, D=32, E=34, F=60), _marks("WINDOW SCHEDULE", A=48, B=48)])
    assert _sure(got, "Type D door") in (None, 4) and (_least(got, "Type D door") or 0) <= 4, (got.order, got.left)
    for mark, n in {"D": 3, "E": 2, "F": 2}.items():
        assert _said(got, f"{mark} ({n}): the door at each of these tags is drawn, and the tag could not be read"), (mark, got.left)
    assert not _said(got, "no door tag for it could be read") and not _doors_named(got), got.left
    assert not [x for x in got.left if x.startswith("it could not be confirmed")], got.left


@pytest.mark.parametrize("mode", MODES)
def test_a_door_mark_where_nothing_is_drawn_leaves_its_type_at_least(mode, tmp_path):
    """The doors' own outline, with the doors' mark, and no door that anyone can read near it."""
    s = Sheet(mode)
    _place(s, [lambda: s.door(36, None, "D1")] * 3 + [lambda: s.door(30, None, "D2")] * 3 + [lambda: (s.wall(-60, 60), s.oval(0, 30, "D1"))])
    got = Read(s.read(tmp_path), [_marks(D1=36, D2=30)])
    assert _sure(got, "D1 door") is None and (_least(got, "D1 door") == 3 or _said(got, "D1: at least 3")), (got.order, got.left)
    assert _sure(got, "D2 door") == 3 or _said(got, "D2: at least 3"), (got.order, got.left)


def _page(tmp_path, draw):
    s = Sheet("")
    draw(s)
    return s, s.read(tmp_path)


def _open(page, marks, taken=(), found=(), items=(), **how):
    from lib import plan_mark_account as pma
    printed = pma.places(page, marks)
    ledger = {"rows": []}
    out = pma.close(page, ledger, list(items), printed, {i: 0 for i in taken}, how.get("entries", ()), [], list(found), 1.5,
                    how.get("refused", ()))
    return {x["subject"]: x["count"] for x in out}


def test_whatever_step_loses_a_mark_it_is_named(tmp_path):
    """The lists come empty: each printed mark is named, at every turn, in an outline and in none."""
    rnd, want = random.Random(7), {}

    def draw(s):
        for k in range(40):
            mark = rnd.choice(["A", "B", "D3", "101A", "7"])
            want[mark] = want.get(mark, 0) + 1
            s.cell(120 + 210 * (k % 10), 200 + 300 * (k // 10))
            how = rnd.randrange(4)
            if how == 0:
                s.text(0, 0, mark)
            elif how == 1:
                c = s.at(0, 0)
                s.page.insert_text((c.x, c.y), mark, fontsize=8, rotate=rnd.choice([90, 180, 270]))
            else:
                s.box(0, 0, mark, shape="box" if how == 2 else "circle")
    _s, page = _page(tmp_path, draw)
    assert _open(page, ["A", "B", "D3", "101A", "7"]) == want


def test_a_place_that_is_counted_or_named_is_named_no_second_time(tmp_path):
    _s, page = _page(tmp_path, lambda s: _place(s, [lambda: s.oval(0, 0, "D1")] * 4))
    at = [(300 + 300 * k, 300) for k in range(4)]
    said = {"subject": "D1", "class": "number", "counted": False, "places": [[*at[2]]]}
    assert _open(page, ["D1"], taken=[0, 1]) == {"D1": 2}
    assert _open(page, ["D1"], taken=[0, 1], items=[said]) == {"D1": 1}
    assert _open(page, ["D1"], taken=[0, 1], items=[dict(said, counted=True)]) == {"D1": 2}    # (a line that only tells a count)
    assert _open(page, ["D1"], refused=["D1"]) == {}                                            # (its own line refuses the number)


# ── 2. what is no door's tag leaves the number sure ──────────────────────────

def _grid(s):
    """Bubbles at the ends of long dash-dot lines."""
    for k, m in enumerate(("1", "2", "3")):
        s.cell(400 + 500 * k, 1500)
        s.box(0, 0, m, "note", "circle")
        for j in range(60):
            y = -7 - 14 * j
            s.line((0, y), (0, y - 9), "note", 0.2)
            s.line((0, y - 11), (0, y - 12), "note", 0.2)


def _title(s):
    s.cell(700, 1600)
    s.text(0, 0, "HOUSE TYPE 2", 11)


def _wall_types(s):
    for k in range(3):
        s.cell(400 + 400 * k, 1300)
        s.wall(-60, 60)
        s.box(0, 26, "123"[k], "note")
        s.line((0, 26 - 6.25 / s.ppi), (0, 0), "note", 0.25)


def _room(s):
    s.cell(900, 1300)
    s.text(0, 0, "BEDROOM", 9)
    s.text(0, 8, "2", 9)


def _far_note(s):
    """A key note's hexagon in the open, away from every door."""
    s.cell(1500, 1450)
    c = s.at(0, 0)
    pts = [(c.x + 10 * math.cos(math.radians(60 * k)), c.y + 10 * math.sin(math.radians(60 * k))) for k in range(6)]
    s.page.draw_polyline(pts, color=(0, 0, 0), width=0.6, closePath=True)
    s.page.insert_text((c.x - 2, c.y + 2.5), "2", fontsize=7)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("other", [_grid, _title, _wall_types, _room, _far_note])
def test_another_things_number_takes_nothing_from_the_doors(other, mode, tmp_path):
    s = Sheet(mode)
    _place(s, [lambda: s.door(36, None, "1")] * 3 + [lambda: s.door(30, None, "2")] * 3 + [lambda: s.door(32, None, "3")] * 3)
    other(s)
    got = Read(s.read(tmp_path), [_marks(**{"1": 36, "2": 30, "3": 32})])
    assert [_sure(got, f"Type {m} door") for m in "123"] == [3, 3, 3], (got.order, got.left)


def _marked_1_to_3(s, other):
    _place(s, [lambda: s.door(36, None, "1")] * 3 + [lambda: s.door(30, None, "2")] * 3 + [lambda: (s.door(32, None, "3"), other())] * 3)


def test_a_line_to_a_wall_drawn_as_one_thick_stroke_is_the_walls(tmp_path):
    s = Sheet("")

    def thick():
        s.line((40, -2.5), (100, -2.5), "wall", 5 * s.ppi)
        _tag(s, 60, 22, "3")
        s.line((60, 22 - 6 / s.ppi), (60, 0), "note", 0.25)
    _marked_1_to_3(s, thick)
    got = Read(s.read(tmp_path), [_marks(**{"1": 36, "2": 30, "3": 32})])
    assert [_sure(got, f"Type {m} door") for m in "123"] == [3, 3, 3], (got.order, got.left)


def test_the_number_under_a_room_named_entry_is_the_rooms(tmp_path):
    s = Sheet("")
    _marked_1_to_3(s, lambda: (s.text(70, 20, "ENTRY", 9), s.text(70, 28, "3", 9)))
    got = Read(s.read(tmp_path), [_marks(**{"1": 36, "2": 30, "3": 32})])
    assert [_sure(got, f"Type {m} door") for m in "123"] == [3, 3, 3], (got.order, got.left)


@pytest.mark.parametrize("off, sure", [(24, False), (64, True)])
def test_a_mark_that_looks_unlike_the_others_is_settled_by_that_alone_nowhere(off, sure, tmp_path):
    """A number in an outline no door tag of the sheet has. In a door's reach it may be a door's all the same; far from every
    door, much further than the sheet's tags stand from theirs, and with no line to anything, it is a note's."""
    s = Sheet("")
    _marked_1_to_3(s, lambda: _tag(s, 16, -5 - off, "3"))
    got = Read(s.read(tmp_path), [_marks(**{"1": 36, "2": 30, "3": 32})])
    assert _sure(got, "Type 3 door") == (3 if sure else None), (got.order, got.left)
    assert sure or _least(got, "Type 3 door") == 3 and _said(got, "3 (3): "), (got.order, got.left)
    assert _sure(got, "Type 1 door") == 3 and _sure(got, "Type 2 door") == 3, (got.order, got.left)


def test_existing_in_brackets_is_no_type_e(tmp_path):
    s = Sheet("")
    _place(s, [lambda: s.door(36, None, "E")] * 3 + [lambda: s.door(30, None, "F")] * 3 + [lambda: (s.wall(-60, 60), s.text(0, 14, "(E)", 7))] * 2)
    got = Read(s.read(tmp_path), [_marks(E=36, F=30)])
    assert _sure(got, "Type E door") == 3 and _sure(got, "Type F door") == 3, (got.order, got.left)


def test_the_hardware_set_in_a_doors_tag_is_a_part_of_it(tmp_path):
    """Mark over hardware set, in one frame: the set's letter is a door's mark as well."""
    s = Sheet("")

    def one(w, mark, hardware):
        s.door(w)
        c = s.at(w / 2, 0.45 * w + 14)
        s.page.draw_rect(fitz.Rect(c.x - 13, c.y - 12, c.x + 13, c.y + 12), color=(0, 0, 0), width=0.6)
        s.page.draw_line((c.x - 13, c.y), (c.x + 13, c.y), color=(0, 0, 0), width=0.6)
        for m, y in ((mark, -3.5), (hardware, 8.5)):
            s.page.insert_text((c.x - fitz.get_text_length(m, fontsize=7) / 2, c.y + y), m, fontsize=7)
    _place(s, [lambda: one(36, "A", "B")] * 3 + [lambda: one(30, "B", "A")] * 3)
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    for m in "AB":
        assert (_sure(got, f"Type {m} door") or _least(got, f"Type {m} door") or 0) <= 3, (got.order, got.left)


# ── 3. one printed mark is one tag ───────────────────────────────────────────

def _entry(mark, at, box=None):
    from lib import plan_door_ledger as pdl
    return pdl.entry(("mark", mark), at, box, True, None, mark)


def test_two_outlines_round_one_mark_are_one_tag(tmp_path):
    """A sink's square stands in the tag, close round its letters."""
    from lib import plan_mark_account as pma
    _s, page = _page(tmp_path, lambda s: _place(s, [lambda: s.oval(0, 0, "DR-02")] * 2))
    printed = pma.places(page, ["DR-02"])
    assert len(printed) == 2
    es = [_entry("DR-02", (300, 300), (285, 293, 315, 307)), _entry("DR-02", (291, 296), (284, 286, 306, 301)),
          _entry("DR-02", (600, 300), (585, 293, 615, 307))]
    taken = pma.one_place_each(printed, es, lambda e: e["at"][0] != 291)
    assert sorted(taken.values()) == [0, 2] and [bool(e.get("again")) for e in es] == [False, True, False]


def test_a_tag_drawn_as_strokes_has_no_words_and_stays(tmp_path):
    from lib import plan_mark_account as pma
    _s, page = _page(tmp_path, lambda s: _place(s, [lambda: s.oval(0, 0, "D1")]))
    es = [_entry("D1", (300, 300), (285, 293, 315, 307)), _entry("D1", (900, 300), (885, 293, 915, 307))]
    assert pma.one_place_each(pma.places(page, ["D1"]), es, lambda e: True) == {0: 0} and not any(e.get("again") for e in es)


@pytest.mark.parametrize("seed", range(20))
def test_the_count_is_never_more_than_the_prints(seed, tmp_path):
    """Any number of readings about each print: as many are kept as there are prints with a reading at them."""
    from lib import plan_mark_account as pma
    rnd = random.Random(seed)
    _s, page = _page(tmp_path, lambda s: _place(s, [lambda: s.oval(0, 0, "D1")] * 5, step=rnd.choice([24, 40, 300])))
    printed = pma.places(page, ["D1"])
    es = []
    for p in printed:
        for _k in range(rnd.randrange(4)):
            x, y = p["x"] + rnd.uniform(-6, 6), p["y"] + rnd.uniform(-4, 4)
            es.append(_entry("D1", (x, y), (x - 13, y - 7, x + 13, y + 7)))
    taken = pma.one_place_each(printed, es, lambda e: rnd.random() < 0.5)
    kept = [e for e in es if not e.get("again")]
    assert len(printed) == 5 and len(kept) == len(taken) <= len(printed) and len(set(taken.values())) == len(taken)


@pytest.mark.parametrize("beside", [False, True])
def test_a_square_close_round_a_tags_letters_adds_no_door(beside, tmp_path):
    """An upright tag of a mark, a hardware set and a rating stands on a sink, whose square closes round the mark: two are printed, and
    neither is named as the second at its door, nor given to the door beside it."""
    s = Sheet("")

    def one(w, mark, kind="door", sink=False):
        getattr(s, kind)(w)
        c, pen = s.at(w / 2, -34), {"color": (0, 0, 0), "width": 0.6}
        s.page.draw_rect(fitz.Rect(c.x - 15, c.y - 17, c.x + 15, c.y + 17), **pen)
        s.page.draw_line((c.x, c.y - 17), (c.x, c.y + 17), **pen)
        s.page.draw_line((c.x, c.y), (c.x + 15, c.y), **pen)
        for words, x, y in ((mark, -5, fitz.get_text_length(mark, fontsize=7) / 2), ("3", 10, -6), ("A", 10, 11)):
            s.page.insert_text((c.x + x, c.y + y), words, fontsize=7, rotate=90)
        if sink:
            s.page.draw_rect(fitz.Rect(c.x - 16, c.y - 14, c.x - 2, c.y + 1.5), **pen)
            s.page.draw_circle((c.x - 9, c.y - 6.5), 4.7, **pen)
            if beside:                                      # (a folding door with no tag, on the sink's side)
                o = s.origin
                s.origin = (o[0] - 75, o[1])
                s.folding(30)
                s.origin = o
    _place(s, [lambda: one(36, "DR-01", "folding")] * 3 + [lambda: one(30, "DR-02", sink=True)] * 2 + [lambda: one(32, "DR-03")] * 4)
    got = Read(s.read(tmp_path), [_marks(**{"DR-01": 36, "DR-02": 30, "DR-03": 32})])
    for m, n in (("DR-01", 3), ("DR-02", 2), ("DR-03", 4)):
        assert (_sure(got, f"{m} door") or _least(got, f"{m} door") or 0) == n, (got.order, got.left)
    assert not _said(got, "DR-02 ("), got.left


# ── 4. a window's tag, and a width printed at a leaf ─────────────────────────

def test_a_mark_on_the_layer_of_the_window_tags_is_in_no_number_of_doors(tmp_path):
    """No window schedule is read, the windows are lettered as the doors are, and one window stands beside a door with no tag."""
    s = Sheet("", layers={"door": "A-DOOR", "iden": "A-DOOR-TAG", "glaz": "A-WINDOW", "pane": "A-WINDOW-TAG", "wall": "A-WALL"})

    def by_a_window():
        s.door(32)
        s.walls(48, run=20)
        o = s.origin
        s.origin = (o[0] + 90, o[1])
        _window(s, "none", 40)
        s.box(20, 24, "A", layer="pane")
        s.origin = o
    _place(s, [lambda: s.door(36, None, "A")] * 2 + [lambda: s.door(30, None, "B")] * 3 + [by_a_window])
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    assert (_sure(got, "Type A door") or _least(got, "Type A door")) == 2, (got.order, got.left)
    assert _sure(got, "Type B door") == 3 and _said(got, "A (1): this mark stands on the layer of the window tags"), (got.order, got.left)


@pytest.mark.parametrize("near", [True, False])
def test_a_width_printed_at_a_leaf_whose_opening_was_not_read_leaves_that_width_at_least(near, tmp_path):
    """A strip as long as the width printed at it, at the end of a wall and with no swing: it may be a door that wide."""
    s = Sheet("")

    def leaf():
        s.wall(-60, 0)
        s.leaf((0, 0), 90, 28, -1)
        s.text(14 if near else 14 + 90, 16, '28"', 8)
    _place(s, [lambda: s.door(28, '28"')] * 3 + [lambda: s.door(36, '36"')] * 3 + [leaf])
    got = Read(s.read(tmp_path), [])
    what = 'Doors with no tag, by width 28" doors'
    assert _sure(got, 'Doors with no tag, by width 36" doors') == 3, (got.order, got.left)
    assert (_least(got, what) if near else _sure(got, what)) == 3, (got.order, got.at_least_widths, got.left)


# ── 5. what a real sheet prints with the letters of a door mark ──────────────

@pytest.mark.parametrize("a, dn", [(45, True), (-45, True), (135, True), (30, True), (45, False)])
def test_a_letter_of_a_word_written_on_the_slant_is_no_door_tag(a, dn, tmp_path):
    """SLOPE DN on the slant, each letter its own piece: the D is the word's. A D alone on the slant beside no word stays."""
    def draw(s):
        s.cell(400, 400)
        c = s.at(0, 0)
        for k, ch in enumerate("DN" if dn else "D"):
            at = fitz.Point(c.x + 6.6 * k, c.y)
            s.page.insert_text(at, ch, fontsize=9, morph=(fitz.Point(c.x, c.y), fitz.Matrix(a)))
    _s, page = _page(tmp_path, draw)
    assert _open(page, ["D"]) == ({} if dn else {"D": 1})


@pytest.mark.parametrize("words, open_", [("DOOR TAG", {}), ("DOOR NUMBER", {}), ("DOOR", {"A": 1}), ("WINDOW TAG", {"A": 1}), ("TO REMAIN", {"A": 1})])
def test_the_row_of_a_legend_that_says_door_tag_is_no_tag(words, open_, tmp_path):
    def draw(s):
        s.cell(400, 400)
        s.box(0, 0, "A", shape="circle")
        s.text(26, 0, words, 8)
    _s, page = _page(tmp_path, draw)
    assert _open(page, ["A"]) == open_


def _bubble(s, x, y, mark, lines=((0, 1), (1, 0)), n=24):
    """A diamond with a mark and a line from each named corner."""
    s.outline([(x - 8, y), (x, y - 8), (x + 8, y), (x, y + 8)], "note")
    s.text(x, y, mark, 7)
    for u, v in lines:
        s.line((x + 8 * u, y + 8 * v), (x + (8 + n) * u, y + (8 + n) * v), "note", 0.25)


@pytest.mark.parametrize("through", [True, False])
def test_a_bubble_whose_line_runs_through_a_wall_is_the_walls(through, tmp_path):
    """Two lines leave the diamond at the corner of a room, and one or both run through a wall: wall types 1 and 2. Lines that end short of
    the wall say nothing."""
    s = Sheet("")

    def corner(mark):
        s.door(36, None, "1" if mark == "1" else "2")
        s.wall(-60, -22)
        _bubble(s, *((-40, -14) if through else (-18, -24)), mark, n=24 if through else 6)
    _place(s, [lambda: corner("1")] * 3 + [lambda: corner("2")] * 3)
    got = Read(s.read(tmp_path), [_marks(**{"1": 36, "2": 36})])
    if through:
        assert _sure(got, "Type 1 door") == 3 and _sure(got, "Type 2 door") == 3, (got.order, got.left)
    else:
        assert _sure(got, "Type 1 door") is None and _said(got, "1 (3): "), (got.order, got.left)


def test_a_line_that_runs_through_a_doorway_is_not_a_wall_types(tmp_path):
    """The line of an odd outline runs through the doorway itself, not the wall."""
    s = Sheet("")

    def through_the_door():
        s.door(36)
        _bubble(s, 18, -24, "A", ((0, 1),), 36)
    _place(s, [lambda: (s.door(36), s.box(18, 24, "A", shape="circle"))] * 3 + [lambda: (s.door(30), s.box(15, 24, "B", shape="circle"))] * 3
           + [through_the_door])
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    assert _sure(got, "Type A door") is None and _sure(got, "Type B door") == 3, (got.order, got.left)


def test_door_marks_whose_tags_are_all_on_the_windows_layer_are_still_doors(tmp_path):
    """The outside doors D1 have their tags on the layer of the window tags, the others on the doors'."""
    s = Sheet("", layers={"door": "A-DOOR", "iden": "A-DOOR-TAG", "glaz": "A-WINDOW", "pane": "A-WINDOW-TAG", "wall": "A-WALL"})
    _place(s, [lambda: s.door(30, None, "B")] * 3 + [lambda: (s.door(36), s.box(18, 24, "D1", layer="pane"))] * 2)
    got = Read(s.read(tmp_path), [_marks(D1=36, B=30)])
    assert _sure(got, "Type B door") == 3 and (_sure(got, "D1 door") or _least(got, "D1 door")) == 2, (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
def test_a_double_door_with_its_mark_over_each_leaf_is_one_door(mode, tmp_path):
    s = Sheet(mode)
    _place(s, [lambda: (s.pair(36), s.oval(18, 24, "D-11"), s.oval(54, 24, "D-11"))] * 2 + [lambda: s.door(30, None, "D-2")] * 3)
    got = Read(s.read(tmp_path), [_marks(**{"D-11": 72, "D-2": 30})])
    n = _sure(got, "D-11 door") or (_least(got, "D-11 door") if mode == "ncs" else None)
    assert n == 2 and _sure(got, "D-2 door") == 3 and not _said(got, "marks are printed on the plan"), (got.order, got.left)


@pytest.mark.parametrize("turn", [0, 90])
@pytest.mark.parametrize("feet, open_", [("12'-01", {}), ("BR", {"2": 1})])
def test_the_foot_of_a_fraction_is_no_door_mark(feet, open_, turn, tmp_path):
    """12'-0 1/2" comes from the page as the words 12'-01, 2 and the inch sign, the 2 lower and its box over the end of the first."""
    def draw(s):
        for x in (400, 900):
            s.cell(x, 400)
            c = s.at(0, 0)
            n = fitz.get_text_length(feet, fontsize=9)
            for words, dx, dy, size in ((feet, 0, 0, 9), ("2", n - 3.2, 3.2, 5)):
                at = (c.x + dx, c.y + dy) if not turn else (c.x + dy, c.y - dx)
                s.page.insert_text(at, words, fontsize=size, rotate=turn)
            s.line((-30, 60), (30, 60), "note")
    _s, page = _page(tmp_path, draw)
    from lib import plan_tag_symbols as pts
    assert "2" in [str(w[0]) for w in pts.word_frame(page)[0]]
    assert _open(page, ["2"]) == {k: 2 * v for k, v in open_.items()}


def test_a_bubble_drawn_in_one_stroke_with_its_line_through_a_wall_is_the_walls(tmp_path):
    s = Sheet("")

    def corner(mark):
        s.door(36, None, "1" if mark == "1" else "2")
        s.wall(-60, -22)
        s.outline([(-40, 18), (-40, -6), (-32, -14), (-40, -22), (-48, -14), (-40, -6)], "note")
        s.text(-40, -14, mark, 7)
    _place(s, [lambda: corner("1")] * 3 + [lambda: corner("2")] * 3)
    got = Read(s.read(tmp_path), [_marks(**{"1": 36, "2": 36})])
    assert _sure(got, "Type 1 door") == 3 and _sure(got, "Type 2 door") == 3, (got.order, got.left)


@pytest.mark.parametrize("ends_at_a_door", [True, False])
def test_a_bubble_whose_line_ends_far_from_every_door_is_no_door_tag(ends_at_a_door, tmp_path):
    """The doors' tags are squares. A circle round A, far from every door, with a line to a fixture. If its line goes to a door it is open."""
    s = Sheet("")

    def far():
        n = 80 if ends_at_a_door else 0
        if ends_at_a_door:
            s.door(36, None, "B")
            s.line((18, -n - 40 + 10 / s.ppi), (18, -4), "note", 0.25)
        else:
            s.line((18, -40 + 10 / s.ppi), (18, -10), "note", 0.25)
        s.box(18, -40 - n, "A", shape="circle", layer="note")
    _place(s, [lambda: s.door(36, None, "A")] * 3 + [lambda: s.door(30, None, "B")] * 3 + [far])
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    assert (_sure(got, "Type A door") == 3) != ends_at_a_door, (got.order, got.left)


@pytest.mark.parametrize("leaves", [0, 1, 3])
def test_leaves_named_for_the_width_at_them_do_not_make_a_read_sheet_unread(leaves, tmp_path):
    """Doors of which half print their width, and cabinet doors with theirs: the sheet's lines are understood as they were."""
    s = Sheet("")

    def leaf():
        s.wall(-60, 0)
        s.leaf((0, 0), 90, 24, -1)
        s.text(12, 14, '24"', 8)
    _place(s, [lambda: s.door(36, '36"')] * 3 + [lambda: s.door(30)] * 3 + [leaf] * leaves)
    got = Read(s.read(tmp_path), [])
    assert _sure(got, 'Doors with no tag, by width 36" doors') == 3 and not _said(got, "did not let us tell"), (got.order, got.left)


@pytest.mark.parametrize("to_the_door, sure", [(False, True), (True, False)])
def test_a_wall_types_outline_is_the_walls_but_where_its_line_runs_to_a_door(to_the_door, sure, tmp_path):
    """Door tags are circles; wall types stand in squares with a line into the wall. One square's line ends in a doorway."""
    s = Sheet("")

    def wall_type(mark, x=-24):
        c = s.at(x, 24)
        s.page.draw_rect(fitz.Rect(c.x - 6, c.y - 6, c.x + 6, c.y + 6), color=(0, 0, 0), width=0.5)
        s.text(x, 24, mark, 7)
        s.line((x, 24 - 6 / s.ppi), (x, 0), "note", 0.25)

    def tagged(w, mark, *more):
        s.door(w)
        s.box(w / 2, -24, mark, shape="circle")
        for m in more:
            wall_type(*m)
    _place(s, [lambda: tagged(36, "A", ("B",))] * 4 + [lambda: tagged(30, "B")] * 3 + [lambda: tagged(30, "B", ("A", 15 if to_the_door else -24))])
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    assert _sure(got, "Type B door") == 4, (got.order, got.left)
    assert (_sure(got, "Type A door") == 4) == sure and (sure or _least(got, "Type A door") == 4), (got.order, got.left)
