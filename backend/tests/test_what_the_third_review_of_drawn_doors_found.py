"""What the third review of the drawn doors found, each on a drawing made here, and the one gate that every door number
passes last (lib.plan_door_ledger). Synthetic drawings only.
Run alone: python -m pytest tests/test_what_the_third_review_of_drawn_doors_found.py"""
import math
import re
import sys
from pathlib import Path

import pytest

pytest.importorskip("fitz")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from door_sheet import MODES, Read, schedule  # noqa: E402
from office_plan import Office  # noqa: E402

FEET = {36: "3'-0\"", 32: "2'-8\"", 30: "2'-6\"", 24: "2'-0\"", 18: "1'-6\""}
WIDE = (36, 32, 30)
W36, W30, W18 = (f'Doors with no tag, by width {w}" doors' for w in (36, 30, 18))
PAIRS = 'Doors with no tag, by width pair of 36" doors'
PLAIN = dict(ppi=1.5, thick=5, wall_as="rect", leaf_as="masked", arc_as="lines", sill=False, frame=False, shape="circle")


def _rows(marks, widths=WIDE, name="DOOR SCHEDULE"):
    return schedule({m: FEET[w] for m, w in zip(marks, widths)}, name=name)


def _plan(tmp_path, mode, draw, n, lists=(), **manner):
    """`n` places, each drawn by `draw(sheet, k)` in its own cell, the cells turned."""
    s = Office(mode or "none", **dict(PLAIN, **manner))
    for k in range(n):
        s.cell(260 + 310 * (k % 7), 220 + 330 * (k // 7), (0, 90, 180, 270)[k % 4])
        draw(s, k)
    return Read(s.read(tmp_path), list(lists))


def _hang(s, kind, w, text=None, tag=None, shape=None, y=16, **more):
    """A door of `kind` in its own piece of wall, with a printed width or a tag in the swing."""
    gap = {"pair": 2 * w, "uneven": w + 18, "sliding": 2 * w - 2}.get(kind, w)
    s.band(-40, 0)
    s.band(gap, gap + 40)
    s.draw(kind, w, gap, 1)
    if text:
        s.text(gap / 2, y, text, 7)
    if tag:
        s.tag(gap / 2, y, tag, shape or s.shape, **more)


def _said(got, words):
    return [x for x in got.left + got.check if words in x]


# ── marks and what looks like one ──

@pytest.mark.parametrize("marks", [("D1", "D2", "D3"), ("1", "2", "3"), ("A", "B", "C")])
@pytest.mark.parametrize("mode", MODES[:2])
def test_door_circles_in_a_line_are_no_grid_bubbles(mode, marks, tmp_path):
    """Six doors in one corridor wall, each with its mark in a circle at the same height."""
    s = Office(mode or "none", **PLAIN)
    for k in range(6):
        s.cell(300 + 230 * k, 500)
        _hang(s, "single", WIDE[k % 3], tag=marks[k % 3])
    got = Read(s.read(tmp_path), [_rows(marks)])
    assert sorted(got.order.values()) == [2, 2, 2] and not got.at_least_widths, (got.order, got.left)
    assert not _said(got, "no door tag for it is drawn"), got.left


def test_circles_that_stand_free_are_a_grids_only_when_their_labels_run_on():
    """The order is the one along the row, whatever order they were read in."""
    from lib import plan_tag_symbols as pts

    def row(labels):
        return sorted(({"text": t, "x": 100.0 + 90 * k, "y": 50.0, "box": (91.0 + 90 * k, 41.0, 109.0 + 90 * k, 59.0),
                        "shape": "circle"} for k, t in enumerate(labels)), key=lambda c: c["text"])
    assert len(pts.grid_bubbles(row("ABCDE"))) == len(pts.grid_bubbles(row("54321"))) == 5
    assert pts.grid_bubbles(row("BADCE")) == []


@pytest.mark.parametrize("mode", MODES[:2])
def test_a_wall_type_with_a_doors_letter_is_no_door(mode, tmp_path):
    """Doors A and B in circles; wall types A and C in hexagons, on walls with no door."""
    def draw(s, k):
        _hang(s, "single", 36, tag="AB"[k % 2])
        if k < 4:
            s.band(76, 170)
            s.line((150, 0), (150, 8), "note", 0.3)
            s.tag(150, 14, "AC"[k % 2], "hexagon", "note")
    got = _plan(tmp_path, mode, draw, 8, [_rows("ABCD", (36, 36, 36, 36))])
    assert got.order == {"Type A door": 4, "Type B door": 4} and not got.at_least_widths, (got.order, got.left)


@pytest.mark.parametrize("mode", MODES[:2])
def test_a_wall_type_with_a_doors_number_takes_no_door_row_away(mode, tmp_path):
    """Doors 1, 2, 3 in hexagons, six of each; wall type 2 in diamonds near the doors."""
    def draw(s, k):
        _hang(s, "single", WIDE[k % 3], tag="123"[k % 3], shape="hexagon")
        s.line((60, 0), (60, 8), "note", 0.3)
        s.tag(60, 14, "2", "diamond", "note")
    got = _plan(tmp_path, mode, draw, 18, [_rows("123")])
    assert {r.what: r.qty for r in got.page.rows} == {f"Type {n} door": 6 for n in "123"}, (got.order, got.left)
    assert not _said(got, "marked twice"), got.left


@pytest.mark.parametrize("mode", MODES[:2])
def test_a_mark_of_two_figures_is_not_said_against_its_own_row(mode, tmp_path):
    got = _plan(tmp_path, mode, lambda s, k: _hang(s, "single", WIDE[k % 3], tag=f"0{k % 3 + 1}"), 12, [_rows(("01", "02", "03"))])
    assert {r.what: (r.qty, r.checked) for r in got.page.rows} == {f"0{n} door": (4, True) for n in (1, 2, 3)}, got.left
    assert not _said(got, "not in the count") and not _said(got, "is counted by hand"), got.left


@pytest.mark.parametrize("mode", MODES)
def test_a_mark_two_schedules_list_is_told_by_the_doors_or_named(mode, tmp_path):
    """Doors A, B, C in circles, windows A, B, C in hexagons, a schedule for each."""
    def draw(s, k):
        _hang(s, "single", WIDE[k % 3], tag="ABC"[k % 3])
        for y in (-5, -2.5, 0):
            s.line((76, y), (106, y), "glaz", 0.3)
        s.band(106, 126)
        s.tag(91, -16, "ABC"[(k + 1) % 3], "hexagon", "glaz tag")
    got = _plan(tmp_path, mode, draw, 18, [_rows("ABC"), _rows("ABC", name="WINDOW SCHEDULE")])
    doors = {r.what: r.qty for r in got.page.rows if "indow" not in r.what}
    assert set(doors.values()) <= {6}, (doors, got.left)
    for mark in "ABC":                                      # counted, or said: never silent
        assert f"Type {mark} door" in doors or any(re.search(rf"\b{mark}\b.*count", x) for x in got.left), (mark, got.left)
        assert any(re.search(rf"\b{mark}\b.*windows", x) for x in got.left) or any(
            f"{mark} window" in r.what for r in got.page.rows), (mark, got.left)


@pytest.mark.parametrize("mode", MODES)
def test_a_mark_over_its_width_in_one_bubble_is_one_tag(mode, tmp_path):
    def draw(s, k):
        _hang(s, "single", WIDE[k % 3])
        s.tag(WIDE[k % 3] / 2, 16, f'{WIDE[k % 3]}"', "circle", over=f"D{k % 3 + 1}")
    got = _plan(tmp_path, mode, draw, 6, [_rows(("D1", "D2", "D3"))])
    assert got.order == {f"D{n} door": 2 for n in (1, 2, 3)} and not got.at_least_widths, (got.order, got.left)
    assert not [x for x in got.left if '"D' in x or "no door tag" in x or "not in the door schedule" in x], got.left


# ── doors of another kind than their width says ──

@pytest.mark.parametrize("mode", MODES)
def test_a_pair_with_a_threshold_is_a_pair(mode, tmp_path):
    """Five single doors, three pairs, two pairs of two widths, every doorway with its two threshold lines."""
    def draw(s, k):
        kind = "pair" if k < 3 else "uneven" if k < 5 else "single"
        _hang(s, kind, 36, '(2)36"' if kind == "pair" else '36"')
    got = _plan(tmp_path, mode, draw, 10, sill=True)
    assert got.order == {W36: 5, PAIRS: 3} and got.named == 2, (got.order, got.at_least_widths, got.left)


def test_a_width_bubble_at_another_kind_of_door_counts_no_plain_door(tmp_path):
    kinds = ("uneven",) * 3 + ("pocket",) * 2 + ("folding",) * 2 + ("single",) * 5
    got = _plan(tmp_path, "ncs", lambda s, k: _hang(s, kinds[k], 30 if kinds[k] in ("pocket", "folding") else 36, shape="box",
                                                    tag='30"' if kinds[k] in ("pocket", "folding") else '36"',
                                                    y=26 if kinds[k] == "folding" else 14), 12)
    rows = {r.what: r.qty for r in got.page.rows}
    assert not [w for w in rows if '30"' in w and "liding" not in w], (rows, got.left)
    assert sum(q for w, q in rows.items() if '36"' in w) == 5, (rows, got.left)


@pytest.mark.parametrize("mode", ["doors", "ncs"])
def test_a_pocket_door_is_said_to_be_one(mode, tmp_path):
    """Three pocket doors, half of each panel in the wall, 30" printed; five plain doors."""
    got = _plan(tmp_path, mode, lambda s, k: _hang(s, "pocket" if k < 3 else "single", 30 if k < 3 else 36,
                                                   '30"' if k < 3 else '36"'), 8)
    assert got.order == {W36: 5} and got.named == 3 and _said(got, "pocket"), (got.order, got.left)


def test_two_line_leaves_with_no_swing_are_named(tmp_path):
    """Eight doors whose leaf is two lines with nothing across its ends, no swing drawn, the width printed."""
    def draw(s, k):
        s.band(-40, 0)
        s.band(36, 76)
        for x in (0, 1.75):
            s.line((x, 0), (x, 36))
        s.text(20, 16, '36"', 7)
    got = _plan(tmp_path, "", draw, 8)
    assert got.confirmed + sum(got.at_least_widths.values()) + got.named == 8, (got.order, got.left)


def test_a_number_at_a_door_that_is_not_read_is_said_once(tmp_path):
    """Every door has its own number; the last is a folding door of two-line leaves with no swing."""
    marks = [str(101 + k) for k in range(8)]

    def draw(s, k):
        if k < 7:
            return _hang(s, "single", 36, tag=marks[k])
        s.band(-40, 0)
        s.band(36, 76)
        for x, tip in ((0, 9), (18, 27)):
            for y in (0, 1.5):
                s.line((x, y), (tip, 15.6 + y))
                s.line((tip, 15.6 + y), (x + 18, y))
        s.tag(18, 34, marks[k], "circle")
    got = _plan(tmp_path, "", draw, 8, [_rows(marks, (36,) * 8)])
    assert len(_said(got, marks[7])) == 1 and not _said(got, "no door is drawn"), (got.order, got.left)


# ── walls that are none, and doors that are none ──

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("sills", [(-5,), (0, -5)])
def test_a_sill_line_between_a_mark_and_its_door_is_no_wall(mode, sills, tmp_path):
    """The door swings in; its mark and its width stand outside, behind the sill line of its own doorway."""
    def draw(s, k):
        s.shape = "box"
        _hang(s, "single", 36)
        for y in sills if k > 5 else ():
            s.line((-3, y), (39, y), "note", 0.6)
        s.text(18, -13, '36"', 7)
        s.tag(18, -26, "D1" if k < 6 else "D2", "box")
    got = _plan(tmp_path, mode, draw, 9, [_rows(("D1", "D2"), (36, 36))])
    assert got.order == {"D1 door": 6, "D2 door": 3} and not got.at_least_widths, (got.order, got.left)
    assert not _said(got, "side of a wall"), got.left


@pytest.mark.parametrize("rods", [(-18,), (-17, -19)])
def test_a_closets_rod_is_no_wall(rods, tmp_path):
    def draw(s, k):
        s.shape = "box"
        _hang(s, "single", 36)
        for y in rods if k > 5 else ():
            s.line((-20, y), (56, y), "note", 0.6)
        s.text(18, -10, '36"', 7)
        s.tag(18, -28, "D1" if k < 6 else "D2", "box")
    got = _plan(tmp_path, "", draw, 9, [_rows(("D1", "D2"), (36, 36))])
    assert got.order == {"D1 door": 6, "D2 door": 3}, (got.order, got.left)


@pytest.mark.parametrize("mode", MODES[:2])
def test_a_mark_the_schedule_leaves_out_is_on_one_line(mode, tmp_path):
    """Nine S36 in the schedule; three S18 that are not, each with its size printed at the door."""
    def draw(s, k):
        s.shape = "box"
        w, mark = (18, "S18") if k > 8 else (36, "S36")
        _hang(s, "single", w)
        s.text(w / 2, -13, f'{w}" x 84"', 7)
        s.tag(w / 2, 14, mark, "box")
    got = _plan(tmp_path, mode, draw, 12, [_rows(("S36", "S24"), (36, 24))])
    counted = sum(got.order.values()) + sum(got.at_least_widths.values())
    assert got.order.get("S36 door") == 9 and counted <= 12 and W18 not in got.order, (got.order, got.left)
    if counted == 12:
        assert not _said(got, "so it is not counted"), got.left


def test_the_two_boards_of_a_wall_are_no_sliding_door(tmp_path):
    """A partition drawn by its layers, cut where a label stands: two strips 48" long, one on each face of the wall."""
    def draw(s, k):
        if k:
            return _hang(s, "single", 36, '36"')
        for x0, x1 in ((-60, 0), (0, 48), (56, 130)):
            for y in (0, -4.8):
                s.outline([(x0, y), (x1, y), (x1, y + 0.8), (x0, y + 0.8)], "wall", 0.5)
        s.wall(-70, -60, -30, 30)
        s.wall(130, 140, -30, 30)
    got = _plan(tmp_path, "", draw, 7)
    assert got.order == {W36: 6} and not _said(got, "sliding panels"), (got.order, got.left)


# ── true words ──

def test_the_letters_of_a_mark_in_a_table_or_another_outline_are_not_called_its_tags(tmp_path):
    """D1 to D3 stand at doors in boxes; D4 is only a room's, in hexagons."""
    def draw(s, k):
        s.shape = "box"
        if k < 9:
            return _hang(s, "single", WIDE[k % 3], tag=f"D{k % 3 + 1}")
        s.tag(0, 0, "D4", "hexagon", "note")
    got = _plan(tmp_path, "", draw, 11, [_rows(("D1", "D2", "D3", "D4"), (36, 32, 30, 24))])
    assert got.order == {f"D{n} door": 3 for n in (1, 2, 3)}, (got.order, got.left)
    assert not re.search(r"D4 on .*plan shows \d+ tag", " ".join(got.left)), got.left


def test_the_reason_a_mark_was_not_found_is_kept_for_a_letter():
    from lib import plan_takeoff_plain as plain
    said = "type C is in the door schedule, but no type C door tag was found on floor 3 and the roof."
    assert plain.short_reason("Doors & windows", said) == said


def test_a_schedule_with_a_long_title_keeps_its_reason():
    from lib import plan_takeoff_plain as plain
    raw = ("W2 (WINDOW SCHEDULE - DOOR & WINDOW SCHEDULE): in the schedule, but not counted - no plan prints it in a tag "
           "symbol")
    assert plain.short_reason("Doors & windows", raw).startswith("In the window schedule, but no window tag for it")


def test_a_window_is_not_called_a_door_by_its_schedules_title(tmp_path):
    def draw(s, k):
        s.shape = "box"
        _hang(s, "single", 36, tag="D1")
        for y in (-5, -2.5, 0):
            s.line((76, y), (106, y), "glaz", 0.3)
        s.band(106, 126)
        s.tag(91, -16, "W1", "hexagon", "glaz tag")
    windows = schedule({"W1": "4'-0\"", "W2": "4'-0\""}, name="WINDOW SCHEDULE - DOOR & WINDOW SCHEDULE")
    got = _plan(tmp_path, "ncs", draw, 4, [_rows(("D1",), (36,)), windows])
    assert _said(got, "W2 is in the window schedule, but no W2 window tag was found"), got.left
    assert not _said(got, "W2 is in the door schedule"), got.left


def test_two_plans_at_two_scales_are_said_so(tmp_path):
    s = Office("none", **PLAIN)
    for k in range(4):
        _hang(s.cell(300 + 300 * k, 400), "single", 36, '36"')
    s.page.insert_text((300, 1200), "SCALE: 3/32\" = 1'-0\"", fontsize=9)
    got = Read(s.read(tmp_path), [_rows(("D1", "D2"))])
    assert _said(got, "this sheet has plans at two different scales") and not got.order, got.left


@pytest.mark.parametrize("mode", MODES)
def test_one_mark_on_doors_of_two_widths_is_said(mode, tmp_path):
    """Eight doors F drawn 32" and two drawn 24": the count is ten, and the two are named."""
    got = _plan(tmp_path, mode, lambda s, k: _hang(s, "single", 24 if k > 7 else 32, tag="F1", shape="box"), 10,
                [_rows(("F1", "F2"), (32, 36))])
    assert got.order == {"F1 door": 10} and _said(got, "these doors are drawn about 2"), (got.order, got.left)
    assert got.named == 0


def test_a_pair_of_two_widths_is_told_by_its_leaves():
    from lib import plan_door_leaves as dl
    o = {"n": 2, "unread": True, "arcs": [((0, 0), 54.0, []), ((9, 9), 27.0, [])], "leaves": [], "drawn_in": 27.0}
    assert dl.drawn_words(o, 1.5) == 'a pair of 36" and 18" leaves'
    assert dl.drawn_words(dict(o, arcs=[((0, 0), 54.0, []), ((9, 9), 54.0, [])], drawn_in=36.0), 1.5) == 'a pair of 36"'


# ── the gate itself ──

PPI = 1.5


def _door(x, tag=None, kind=None, n=1, width=None, unread=False):
    """One door as the leaf reader gives it, 36" wide, its hinge at (x, 100)."""
    lf = {"a": (x, 100.0), "b": (x, 154.0), "len": 54.0, "hinge": (x, 100.0), "sweep": (1.0, 0.0), "open": 90}
    return {"leaves": [lf] * n, "n": n, "kind": kind, "centre": (x + 27.0, 127.0), "box": (x, 100.0, x + 54.0, 154.0),
            "drawn_in": 36.0, "width_in": width, "why": None, "sliding": False, "hinges": None, "gaps": [36.0],
            "wall_gaps": [], "doorways": [((x, 100.0), (x + 54.0, 100.0))], "on_layer": False, "strips": [],
            "tags": [tag] if tag else [], "unread": unread, "arcs": []}


def _tag(text, x, y=127.0):
    return {"text": text, "x": x, "y": y, "box": (x - 9, y - 6, x + 9, y + 6)}


def _held(found, entries, read=True):
    from lib import plan_door_ledger as pdl
    got = pdl.of_sheet(found, entries, read=read, ppi=PPI)
    return {tuple(r["row"]): r for r in got["rows"]}


def _entry(row, t):
    from lib import plan_door_ledger as pdl
    return pdl.entry(row, (t["x"], t["y"]), t["box"])


def test_the_gate_lets_a_mark_with_its_own_doors_pass():
    tags = [_tag("D1", 130.0), _tag("D1", 430.0)]
    assert not _held([_door(100.0, tags[0]), _door(400.0, tags[1])], [_entry(("mark", "D1"), t) for t in tags])


def test_the_gate_lowers_a_row_with_a_tag_at_no_door():
    tags = [_tag("D1", 130.0), _tag("D1", 1430.0)]
    row = _held([_door(100.0, tags[0])], [_entry(("mark", "D1"), t) for t in tags])[("mark", "D1")]
    assert (row["tags"], row["proven"]) == (2, 1) and row["why"]


def test_the_gate_lowers_a_row_beside_a_door_nothing_explains():
    tags = [_tag("D1", 130.0)]
    row = _held([_door(100.0, tags[0]), _door(160.0)], [_entry(("mark", "D1"), tags[0])])[("mark", "D1")]
    assert row["proven"] == 1 and any("beside" in w for w in row["why"])


def _still(o):
    """The same door with no swing drawn."""
    return dict(o, leaves=[dict(lf, hinge=None, sweep=None, open=None) for lf in o["leaves"]])


def _untagged(o, n=1):
    from lib import plan_door_ledger as pdl
    return pdl.entry(("untagged", n, 36.0), o["box"][:2], o["box"], words='36"')


def test_the_gate_wants_a_swing_or_a_doorway_of_a_door_with_no_tag():
    """The wide leaf of a pair of two widths, drawn with no swing, is no single door of its width."""
    whole = [_door(100.0, width=36.0), _still(_door(400.0, width=36.0)), dict(_door(700.0, width=36.0), gaps=[])]
    assert not _held(whole, [_untagged(o) for o in whole])
    bare = dict(_still(_door(1000.0, width=36.0)), gaps=[])
    row = _held([*whole, bare], [_untagged(o) for o in [*whole, bare]])[("untagged", 1, 36.0)]
    assert (row["tags"], row["proven"]) == (4, 3) and row["why"]


def test_the_gate_lowers_a_width_when_a_door_of_it_was_left_out():
    """A door of the same printed width under a mark that is counted nowhere; and, where no swings are drawn, a leaf of this
    width that reads as a pocket door."""
    one = _door(100.0, width=36.0)
    row = _held([one, _door(400.0, _tag("B", 430.0), width=36.0)], [_untagged(one)])[("untagged", 1, 36.0)]
    assert row["proven"] == 1 and row["why"]
    pocket = _still(_door(400.0, kind="pocket"))
    assert _held([_still(one), pocket], [_untagged(one)])[("untagged", 1, 36.0)]["proven"] == 1
    assert not _held([one, pocket], [_untagged(one)])


def test_the_wide_leaf_of_a_pair_is_no_sure_single_door():
    """A leaf of another width at the other end of one doorway as wide as both: with the scale at 1 point an inch, a 36"
    leaf and an 18" leaf in a 54" doorway. A leaf that swings shut in a doorway of its own is a single door."""
    from lib import plan_door_leaves as dl

    def leaf(x, length, ways):
        return {"a": (x, 0.0), "b": (x, length), "len": length, "hinge": None, "ways": ways}

    def mate(ways, narrow=18.0, swing=False):
        wide, other = leaf(0.0, 36.0, ways), leaf(54.0, narrow, [((54.0, 0.0), (0.0, 0.0))])
        if swing:
            wide.update(hinge=(0.0, 0.0), sweep=(1.0, 0.0))
        out = [{"n": 1, "kind": None, "sliding": False, "leaves": [wide]}]
        dl._mates(out, [wide, other], None, 0.0, 1.0)
        return bool(out[0].get("mate"))
    assert mate([((0.0, 0.0), (54.0, 0.0))])
    assert mate([((0.0, 0.0), (36.0, 0.0))])
    assert not mate([((0.0, 0.0), (36.0, 0.0))], swing=True)
    assert not mate([((0.0, 0.0), (54.0, 0.0))], narrow=36.0)

    whole = _door(100.0, width=36.0)
    half = dict(_door(400.0, width=36.0), mate=True)
    row = _held([whole, half], [_untagged(whole), _untagged(half)])[("untagged", 1, 36.0)]
    assert (row["tags"], row["proven"]) == (2, 1) and row["why"]


def test_a_width_is_no_sure_number_where_the_sheet_ties_it_to_another_door():
    """A mark whose own symbol is drawn round the door counted by its width; a mark between that door and a pair; two
    widths printed at doors that are drawn the same; a door of the width that is named and not counted."""
    from lib import plan_door_ledger as pdl
    one, two = _door(100.0, width=36.0), _door(400.0, width=36.0)
    row = ("untagged", 1, 36.0)
    assert not _held([one, two], [_untagged(one), _untagged(two)])

    away = _tag("D1", 700.0)
    other = _door(660.0, away, width=36.0)
    mark = pdl.entry(("mark", "D1"), (700.0, 127.0), away["box"], symbol=two["box"])
    assert _held([one, two, other], [_untagged(one), _untagged(two), mark])[row]["proven"] == 1

    near = _tag("D1", 462.0)
    pair = _door(490.0, near, kind="uneven", n=2)
    assert _held([one, two, pair], [_untagged(one), _untagged(two), _entry(("mark", "D1"), near)])[row]["proven"] == 1

    odd = _door(700.0, width=32.0)
    narrow = pdl.entry(("untagged", 1, 32.0), odd["box"][:2], odd["box"], words='32"')
    held = _held([one, two, odd], [_untagged(one), _untagged(two), narrow])
    assert held[row]["proven"] == 2 and held[row]["why"] and held[("untagged", 1, 32.0)]["proven"] == 0

    left = _held([one, two], [_untagged(one)])[row]
    assert left["proven"] == 1 and left["why"]


def test_a_bare_number_at_a_door_of_another_kind_needs_the_rows_own_size():
    """A window's or a wall's number in the door marks' outline stands at folding and sliding doors as well."""
    from lib import plan_plan_tags as ppt
    numbers = {"1": {"family": "DOOR SCHEDULE", "width": 36.0}, "4": {"family": "DOOR SCHEDULE", "width": 28.0}}
    ones = [dict(_tag("1", x), shape="oval") for x in (130.0, 430.0, 730.0)]
    four = dict(_tag("4", 1030.0), shape="oval")

    def fold(leaf):
        lf = {"a": (1000.0, 100.0), "b": (1000.0, 100.0 + leaf * PPI), "len": leaf * PPI, "hinge": None}
        return dict(_door(1000.0, four, kind="folding"), leaves=[lf, lf], drawn_in=leaf)
    for leaf, sure in ((15.0, 0), (14.0, 1)):                 # 30" in all, and 28"
        doors = [_door(x, t) for x, t in zip((100.0, 400.0, 700.0), ones)] + [fold(leaf)]
        items, _loose = ppt._numbers_at_doors(None, doors, numbers, [*ones, four], False)
        by = {(it["subject"], it["counted"]): it["count"] for it in items}
        assert by[("1", True)] == 3 and by.get(("4", True), 0) == sure and by.get(("4", False), 0) == 1 - sure


def test_two_tags_read_as_one_text_lower_the_rows_they_may_belong_to():
    from lib import plan_door_ledger as pdl
    row, one = ("mark", "1"), _tag("1", 120.0)
    run = _door(400.0, _tag("21", 420.0))
    got = pdl.of_sheet([_door(100.0, one), run], [_entry(row, one)], read=True, ppi=PPI, sizes={"1": 36.0})["rows"]
    assert [(r["proven"], r["why"]) for r in got] == [(1, ["1 more tag holds this number with another figure"])]
    other = pdl.of_sheet([_door(100.0, one), run], [_entry(row, one)], read=True, ppi=PPI, sizes={"1": 24.0})["rows"]
    # (a door of another size is not that mark's; the mark's own door is drawn far from its size, and the gate says so)
    assert [r["why"] for r in other] == [["1 of them stands at a door drawn another width than the schedule gives"]]

    wide, tag = ("width", 1, 36.0), _tag('36"', 120.0)
    both = _door(400.0, _tag('36"36"', 420.0))
    assert _held([_door(100.0, tag, width=36.0), both], [_entry(wide, tag)])[wide]["why"]
    assert not _held([_door(100.0, tag, width=36.0), _door(400.0, _tag('30"', 420.0), kind="folding")], [_entry(wide, tag)])


def test_a_width_that_is_not_drawn_as_at_the_sheets_other_doors_may_be_another_doors():
    from lib import plan_door_ledger as pdl
    row, pairs = ("untagged", 1, 36.0), ("untagged", 2, 36.0)
    rest = [dict(_door(300.0 * i, width=36.0), drawn_in=33.0) for i in range(1, 6)]
    stray = dict(_door(2100.0, width=30.0), drawn_in=29.0, gaps=[32.0])
    odd = pdl.entry(("untagged", 1, 30.0), stray["box"][:2], stray["box"], words='30"')
    rest = [dict(o, gaps=[36.0]) for o in rest]
    held = _held([*rest, stray], [*map(_untagged, rest), odd])
    assert held[("untagged", 1, 30.0)]["proven"] == 0 and row not in held
    # a pair of the same size that is named and not counted makes the number of the pairs a minimum
    pair = _door(300.0, width=36.0, n=2)
    assert not _held([pair], [_untagged(pair, 2)])
    assert _held([pair, _door(900.0, kind="two ways", n=2)], [_untagged(pair, 2)])[pairs]["proven"] == 1


def test_a_leaf_drawn_a_little_long_in_a_doorway_of_its_printed_width_is_sure():
    from lib import plan_door_ledger as pdl
    rest = [dict(_door(300.0 * i, width=36.0), drawn_in=33.0, gaps=[36.0]) for i in range(1, 7)]
    long = dict(_door(2400.0, width=24.0), drawn_in=24.0, gaps=[24.0])
    own = pdl.entry(("untagged", 1, 24.0), long["box"][:2], long["box"], words='24"')
    assert not _held([*rest, long], [*map(_untagged, rest), own])


def test_a_width_at_an_unread_door_as_wide_as_two_leaves_is_not_a_single_doors():
    row, a, b = ("width", 1, 30.0), _tag('30"', 120.0), _tag('30"', 720.0)
    one, two = (dict(_still(_door(x, t, unread=True)), drawn_in=w) for x, t, w in ((100.0, a, 30.0), (700.0, b, 60.0)))
    got = _held([one, two], [_entry(row, a), _entry(row, b)], read=False)[row]
    assert (got["tags"], got["proven"]) == (2, 1)


def test_a_door_left_out_for_its_size_holds_the_mark_of_that_size():
    """A wall's number at a door hides the door's own: the mark whose size the door has is no sure number."""
    from lib import plan_door_ledger as pdl
    t = _tag("03", 120.0)
    own, lost = (dict(_door(x, k), gaps=[30.0], drawn_in=30.0) for x, k in ((100.0, t), (700.0, _tag("01", 720.0))))
    rows = lambda sizes: [(r["row"][1], r["proven"], len(r["why"])) for r in                 # noqa: E731
                          pdl.of_sheet([own, lost], [_entry(("mark", "03"), t)], read=True, ppi=PPI, sizes=sizes)["rows"]]
    assert rows({"01": 36.0, "03": 30.0}) == [("03", 1, 1)]
    assert not rows({"01": 30.0, "03": 30.0})


def test_one_number_beside_one_swing_that_is_not_read_is_not_counted():
    from lib import plan_plan_tags as ppt
    tags = [dict(_tag("2", 420.0 * i), shape="round") for i in (1, 2)]
    doors = [dict(_door(400.0 * i, t, unread=True), arcs=[((400.0 * i, 100.0), 54.0, None)]) for i, t in zip((1, 2), tags)]
    row = {"2": {"family": "door", "width": 36.0}}
    counted = lambda ds, ts: sum(it["count"] for it in ppt._numbers_at_doors(None, ds, row, ts, False)[0] if it["counted"])   # noqa: E731
    assert counted(doors[:1], tags[:1]) == 0 and counted(doors, tags) == 2
    assert counted([dict(doors[0], unread=False)], tags[:1]) == 1


def test_a_width_run_together_with_a_letter_is_no_mark_and_holds_the_width():
    from lib import plan_plan_tags as ppt
    assert all(ppt._INCHES.search(x) for x in ('36"C', '3\'-0"W2', '136"', '36"36"')) and not ppt._INCHES.search("D36")
    row, tag = ("width", 1, 36.0), _tag('36"', 120.0)
    for text in ('36"C', '136"'):
        assert _held([_door(100.0, tag, width=36.0), _door(400.0, _tag(text, 420.0))], [_entry(row, tag)])[row]["why"]
    # a second tag of the width at a pair of two widths belongs to a door that is left out
    odd = _door(400.0, _tag('36"', 420.0), kind="uneven", n=2)
    assert not _held([_door(100.0, tag, width=36.0), odd], [_entry(row, tag)])
    two = dict(odd, tags=[*odd["tags"], _tag('36"', 440.0)])
    assert _held([_door(100.0, tag, width=36.0), two], [_entry(row, tag)])[row]["why"]


def test_the_outline_at_the_swings_is_the_doors_where_the_doors_are_not_read():
    from lib import plan_door_ledger as pdl
    door = _tag("E", 120.0)
    walls = [dict(_entry(("mark", "D"), _tag("D", x)), look="diamond") for x in (900.0, 1300.0, 1700.0)]
    entries = [dict(_entry(("mark", "E"), door), look="circle"), *walls]
    got = pdl.of_sheet([_door(100.0, door, unread=True)], entries, read=False, ppi=PPI, not_doors=["diamond"])
    assert {tuple(r["row"]): r["proven"] for r in got["rows"]} == {("mark", "D"): 0}
    assert [it["subject"] for it in got["items"]] == ["D"]


def test_a_mark_of_single_doors_at_a_pair_and_a_mark_that_mostly_stands_at_no_door():
    from lib import plan_door_ledger as pdl
    tags = [_tag("A", 100.0 + 300 * i) for i in range(3)]
    doors = [dict(_door(100.0 + 300 * i, t), gaps=[36.0]) for i, t in enumerate(tags)]
    entries = [_entry(("mark", "A"), t) for t in tags]
    rows = lambda ds, es, w: [(r["proven"], r["tags"]) for r in                     # noqa: E731
                              pdl.of_sheet(ds, es, read=True, ppi=PPI, sizes={"A": w})["rows"]]
    assert not rows(doors, entries, 36.0)
    assert rows([*doors[:2], dict(doors[2], n=2)], entries, 36.0) == [(2, 3)]
    assert not rows([dict(o, n=2) for o in doors], entries, 36.0)       # (all of them pairs: the schedule gives the leaf)
    lost = [_entry(("mark", "A"), _tag("A", x)) for x in (3000.0, 3400.0)]
    assert rows(doors[:1], [entries[0], *lost], 36.0) == [(1, 3)]
    assert rows(doors[:1], [entries[0], *lost], 32.0) == [(0, 3)]


def test_a_mark_with_no_door_beside_a_door_of_its_size_that_has_another_mark():
    from lib import plan_door_ledger as pdl
    b, c = _tag("B", 110.0), _tag("C", 170.0)
    door = dict(_door(100.0, b), gaps=[30.0])
    entries = [_entry(("mark", "B"), b), _entry(("mark", "C"), c)]
    rows = lambda sizes: {tuple(r["row"]): r["proven"] for r in                    # noqa: E731
                          pdl.of_sheet([door], entries, read=True, ppi=PPI, sizes=sizes)["rows"]}
    assert rows({"B": 32.0, "C": 30.0}) == {("mark", "B"): 0, ("mark", "C"): 0}
    assert ("mark", "B") not in rows({"B": 30.0, "C": 36.0})


def test_a_width_at_doors_that_could_not_be_read_keeps_its_tag_count_as_a_minimum():
    row, tag = ("width", 1, 36.0), _tag('36"', 120.0)
    got = _held([_still(_door(100.0, tag, unread=True))], [_entry(row, tag)], read=False)[row]
    assert (got["tags"], got["proven"]) == (1, 1) and got["why"]


def test_a_tag_beside_a_door_that_could_not_be_read_is_not_said_to_have_no_door():
    from lib import plan_plan_tags as ppt
    said = [it["detail"] for it in ppt.tags_with_no_door([dict(_tag("D1", 100.0), near_unread=True), _tag("D1", 900.0),
                                                          dict(_tag('36"', 100.0), near_unread=True)])]
    assert [("could be read" in d, "is drawn at" in d) for d in said] == [(False, True), (True, False), (True, False)]


def test_tags_on_a_sheet_where_no_hinged_door_is_read_are_not_called_tags_with_no_door():
    from lib import plan_plan_tags as ppt
    tag = _tag("A", 100.0)
    swing = dict(_door(100.0, tag), unread=True)
    panels = dict(_door(400.0), sliding=True)
    assert not ppt.doors_read([swing, panels], [])
    assert not ppt.doors_read([], [tag])
    tagged = dict(_door(400.0, _tag("B", 420.0)), sliding=True)
    assert ppt.doors_read([tagged], []) and not ppt.doors_read([tagged], [tag])
    assert ppt._INCHES.search('36"36"') and not ppt._INCHES.search("D36")
    assert not ppt.doors_read([swing], [])                      # something is drawn like a door, and no door is read
    assert ppt.doors_read([], []) and ppt.doors_read([dict(_door(100.0, tag), width_in=36.0), swing], [tag])


def test_the_gate_never_lets_one_door_carry_two_numbers():
    """A door counted by its mark, and again by the width printed at it."""
    t = _tag("D1", 130.0)
    o = _door(100.0, t, width=36)
    from lib import plan_door_ledger as pdl
    got = _held([o], [_entry(("mark", "D1"), t), pdl.entry(("untagged", 1, 36), o["box"][:2], o["box"], words='36"')])
    assert got and sum(r["tags"] - r["proven"] for r in got.values()) >= 1, got


def test_on_a_sheet_that_is_not_read_proven_tags_stand():
    tags = [_tag("D1", 130.0), _tag("D1", 430.0)]
    assert not _held([], [_entry(("mark", "D1"), t) for t in tags], read=False)


def test_on_a_sheet_that_is_not_read_two_tags_in_one_doorway_are_not_both_sure():
    tags = [_tag("D1", 130.0), _tag("D2", 145.0)]
    got = _held([], [_entry(("mark", t["text"]), t) for t in tags], read=False)
    assert sum(r["tags"] - r["proven"] for r in got.values()) >= 1, got


# ── the readers behind it ──

def test_two_lines_a_walls_thickness_apart_are_a_wall_and_one_line_is_none():
    from lib import plan_door_leaves as dl

    def walls(lines):
        w = dl._Walls([{"items": [("l", _P(*a), _P(*b))], "layer": None, "width": 1.0, "colour": (0, 0, 0), "color": (0, 0, 0)}
                       for a, b in lines], PPI)
        w.leaf_weight = 0.0
        return w
    o = _door(100.0)
    p = (127.0, 20.0)
    assert not dl.wall_between(p, o, walls([((40.0, 60.0), (240.0, 60.0))]))
    assert dl.wall_between(p, o, walls([((40.0, 60.0), (240.0, 60.0)), ((40.0, 67.5), (240.0, 67.5))]))


class _P(tuple):
    """A point as the page gives it."""

    def __new__(cls, x, y):
        return super().__new__(cls, (x, y))

    x, y = property(lambda s: s[0]), property(lambda s: s[1])


def test_the_rows_of_the_gate_reach_the_page(tmp_path):
    """Four marks at doors and one where nothing is drawn: the row is a minimum, says why, and the place is named."""
    def draw(s, k):
        s.shape = "box"
        if k < 6:
            return _hang(s, "single", 36, '36"' if k < 2 else None, tag=None if k < 2 else "D1")
        s.tag(0, 0, "D1", "box")
    got = _plan(tmp_path, "", draw, 7, [_rows(("D1", "D2"))])
    (row,) = [r for r in got.page.rows if r.what.startswith("D1")]
    assert row.minimum and row.qty == 4 and not math.isnan(row.qty), (row, got.left)
    assert _said(got, "D1 (1): "), got.left


def test_the_gate_lowers_the_sure_doors_of_a_line_with_no_number():
    """"D: at least 1. 2 doors drawn with no tag may be of this type" is the one door two marks stand at."""
    from lib import plan_door_ledger as pdl, plan_takeoff_export as X

    def line(tag, least, scope=X.FLOOR, sheets="A-1"):
        return X.Line("T", "DOOR SCHEDULE", tag, scope, "", None, "ea", "set", sheets, "", "", "",
                      f"{tag}: at least {least}. 2 doors drawn with no tag may be of this type (on A-1)")
    refused = [line("D1", 1), line("D2", 6), line("D3", 4), line("D2", 6, sheets="A-2"), line("D2", 12, X.BUILDING, "A-1, A-2")]
    led = {"track": "t", "sheet": "A-1", "rows": [{"row": ["mark", "D1"], "tags": 1, "proven": 0, "why": ["x"]},
                                                  {"row": ["mark", "D2"], "tags": 6, "proven": 5, "why": ["x"]}]}
    pdl.gate([], refused, [led], label_of=lambda t: "set", type_name=str, kind_of=lambda i: "door", trade="T",
             floor=X.FLOOR, building=X.BUILDING)
    assert [ln.reason.split(". ")[0].split(" doors")[0] for ln in refused] == [
        "2", "D2: at least 5", "D3: at least 4", "D2: at least 6", "D2: at least 11"]
