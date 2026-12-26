"""What a review of the drawn-door reader found wrong, each as a rule of drawing and not as one job's sheet: layer
names, one-line doors in thick walls, two tags at one door, windows, frames, the ways a width is written, sample doors
in a legend, doors to be removed, and what the page says of each. Synthetic drawings only.
Run alone: python -m pytest tests/test_what_the_first_review_of_drawn_doors_found.py"""
import math
import re
import sys
from pathlib import Path

import pytest

pytest.importorskip("fitz")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from door_sheet import MODES, PPI, Read, Sheet, schedule  # noqa: E402

D1 = {"D1": "3'-0\"", "D2": "2'-8\"", "D3": "2'-6\""}
W36, W32 = 'Doors with no tag, by width 36" doors', 'Doors with no tag, by width 32" doors'
CELLS = [(230 + 370 * i, 230 + 360 * j) for j in range(4) for i in range(6)]


def _plan(tmp_path, mode, fn, *schedules, n=6, layers=None, title="2ND FLOOR PLAN", base=4, turned=True):
    """`base` ordinary doors that print 36" and `n` of `fn`, on one sheet."""
    s = Sheet(mode, layers=layers)
    for c in CELLS[:base]:
        s.cell(*c).door(36, '36"')
    for k in range(n):
        fn(s.cell(*CELLS[6 + k], (0, 90, 180, 270)[k % 4] if turned else 0))
    return Read(s.read(tmp_path), schedules, title)


def _said(got, words):
    return [x for x in got.left if words in x]


# ── 1. a layer's kind is a whole word of its own name, never letters of the file it came from ──

@pytest.mark.parametrize("sheet", ["XR", "RESIDENTIAL PLAN", "XREF-PRESIDENT", "COTTAGE FLOORS", "UNIT-DIMS", "FURNITURE",
                                   "TYPICAL TEXTURES"])
@pytest.mark.parametrize("own", [dict(door="A-DOOR", iden="A-DOOR-IDEN", wall="A-WALL"), dict(door="DOORS", wall="WALLS")])
@pytest.mark.parametrize("one_line", [False, True])
def test_the_name_of_the_linked_file_does_not_say_what_a_layer_holds(sheet, own, one_line, tmp_path):
    layers = {k: f"{sheet}|{v}" for k, v in own.items()}
    got = _plan(tmp_path, "ncs", (lambda s: s.line_door(32)) if one_line else (lambda s: s.door(36, '36"')), layers=layers)
    assert (got.confirmed, got.named) == ((4, 6) if one_line else (10, 0)), got.left


@pytest.mark.parametrize("name,kind", [
    ("A-DOOR", "door"), ("XR|A-Door", "door"), ("MONTAGUE$0$A-DOOR", "door"), ("A_DOOR_FULL", "door"),
    ("RESIDENTIAL|DOORS", "door"), ("A-DOOR-IDEN", None), ("X|DOORTAG", None), ("DOOR TAGS", None), ("A-DOOR-TEXT", None),
    ("DOOR SCHEDULE", None), ("DOOR & WINDOW", "door"), ("DOORS-WINDOWS", "door"), ("A-DOOR-DEMO", None),
    ("OUTDOOR FURNITURE", None), ("DOORDIMS", None), ("PRESIDENTIAL DOORS|A-WALL", None)])
def test_which_layers_hold_doors(name, kind):
    from types import SimpleNamespace
    from lib import plan_door_leaves as dl
    assert dl.door_layers(SimpleNamespace(drawings=[{"layer": name}])) == ([name] if kind else [])


# ── 2, 3. a one-line door is seen in any wall and beside any other door ───

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("thick", [4, 6, 8, 10, 12])
def test_a_one_line_door_is_named_in_a_wall_of_any_thickness(mode, thick, tmp_path):
    def one(s):
        s.thick = thick
        s.line_door(32)
    got = _plan(tmp_path, mode, one)
    assert (got.confirmed, got.named) == (4, 6), got.left


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("deg", [30, 45, 60, 75])
@pytest.mark.parametrize("stop", [0.0, 0.5])
def test_a_one_line_door_that_is_not_square_open_is_named(mode, deg, stop, tmp_path):
    """The jamb's own line goes on where the arc ends (`stop`: the frame's, inches), and is no part of it."""
    def one(s):
        s.walls(32)
        n, a = 32 - 2 * stop, math.radians(deg)
        s.line((stop, 0), (stop + n * math.cos(a), n * math.sin(a)))
        s.arc((stop, 0), n, 0, deg)
    got = _plan(tmp_path, mode, one)
    assert got.confirmed + sum(got.at_least_widths.values()) == 4 and got.named == 6, got.left


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("post", [3.5, 4.5, 6])
def test_two_one_line_doors_back_to_back_are_both_named(mode, post, tmp_path):
    def two(s):
        w = 32
        s.wall(-26, 0)
        s.wall(w, w + post)
        s.wall(2 * w + post, 2 * w + post + 26)
        s.line((w, 0), (w, w))
        s.arc((w, 0), w, 180, 90)
        s.line((w + post, 0), (w + post, w))
        s.arc((w + post, 0), w, 0, 90)
    got = _plan(tmp_path, mode, two, n=5)
    assert (got.confirmed, got.named) == (4, 10), got.left


@pytest.mark.parametrize("mode", ["", "doors"])
def test_a_one_line_door_beside_a_read_door_is_named(mode, tmp_path):
    def two(s):
        s.wall(-26, 0)
        s.wall(32, 36)
        s.wall(68, 94)
        s.door(32, '32"', hand=-1, walls=False)
        s.line((36, 0), (36, 32))
        s.arc((36, 0), 32, 0, 90)
    got = _plan(tmp_path, mode, two)                     # six more may be 32" wide: that number is a minimum
    assert (got.order, got.at_least_widths, got.named) == ({W36: 4}, {W32: 6}, 6), got.left


# ── 4, 5. a mark and a width at one door are one door ─────────────────────

@pytest.mark.parametrize("mode", MODES)
def test_a_mark_and_a_width_tag_at_one_door_are_one_door(mode, tmp_path):
    def both(s):
        s.door(36, tag="D1")
        s.oval(18, 52, '36"')
    got = _plan(tmp_path, mode, both, schedule(D1))
    assert got.order == {"D1 door": 6, W36: 4}, got.left
    assert not _said(got, "no door is drawn")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("end", [(1.5, 30), (25.5, 25.5), (18, -2), (16, 16)])
@pytest.mark.parametrize("pen", [0.25, 0.6])
def test_a_mark_on_a_leader_names_the_door_that_prints_its_width(mode, end, pen, tmp_path):
    def lead(s):
        s.door(36, '36"')
        n = math.dist(end, (60, 110))
        s.line(end, (60 - (60 - end[0]) * 9 / n, 110 - (110 - end[1]) * 9 / n), "iden", pen)
        s.oval(60, 110, "D1")
    got = _plan(tmp_path, mode, lead, schedule(D1))
    assert got.order == {"D1 door": 6, W36: 4}, got.left
    assert not _said(got, "no door is drawn")


@pytest.mark.parametrize("mode", MODES)
def test_a_mark_set_off_from_a_door_that_prints_its_width_is_never_a_sure_second_door(mode, tmp_path):
    def off(s):
        s.door(36, '36"')
        s.oval(20, 120, "D1")
    got = _plan(tmp_path, mode, off, schedule(D1))
    assert got.confirmed <= 10 and not _said(got, "no door could be read at these marks. Check"), (got.order, got.left)
    assert got.at_least_widths.get(W36) == 4 or got.order.get(W36) == 4, (got.order, got.left)


# ── 6, 7. a window, a stair and an appliance are not doors ────────────────

def _casement(s, words=None):
    """A sash standing open with its swing, in a wall whose opening the window's own lines close."""
    s.walls(36)
    for y in (-5, -3.5, 0):
        s.line((0, y), (36, y), "glaz")
    s.leaf((0, -5), -60, 34, 1, "glaz")
    s.arc((0, -5), 34, -60, 0, "glaz")
    if words:
        s.text(18, 12, words)


@pytest.mark.parametrize("mode", MODES)
def test_a_casement_window_that_prints_a_size_is_not_a_door(mode, tmp_path):
    """It is said that it MAY be a window, so the number of the doors that wide is a minimum (the fifth review: doors with a
    threshold were told so, and the count without them was called sure)."""
    got = _plan(tmp_path, mode, lambda s: _casement(s, '36"'))
    assert not got.order and got.at_least_widths == {W36: 4}, got.left
    assert _said(got, "6 drawn openings may be windows"), got.left
    assert not re.search(r"\d+ doors? ha(s|ve) no tag", " ".join(got.left)), got.left


@pytest.mark.parametrize("mode", MODES)
def test_a_window_mark_never_says_its_door_could_not_be_read(mode, tmp_path):
    def one(s):
        _casement(s, '36"')
        s.oval(18, 24, "W1")
    got = _plan(tmp_path, mode, one, schedule(D1))
    assert not _said(got, "W1 (6): the doors"), got.left


@pytest.mark.parametrize("mode", MODES)
def test_a_door_over_a_threshold_is_a_door(mode, tmp_path):
    def sill(s):
        s.door(36, '36"')
        s.line((0, -5), (36, -5))
        s.line((0, 0), (36, 0))
    assert _plan(tmp_path, mode, sill).order == {W36: 10}


def _pie(s, treads=3):
    s.line((0, 0), (38, 0), "none")
    s.line((0, 0), (0, 38), "none")
    s.arc((0, 0), 38, 0, 90, "none")
    for k in range(1, treads):
        a = math.radians(90 * k / treads)
        s.line((0, 0), (38 * math.cos(a), 38 * math.sin(a)), "none")


def _curved_ramp(s):
    for r in (40, 45):
        s.arc((0, 0), r, 0, 90, "none")
    s.line((0, 0), (45, 0), "none")
    s.line((0, 0), (0, 45), "none")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("draw", [_pie, lambda s: (_pie(s, 1), s.text(14, 14, "90\u00b0")), _curved_ramp], ids=["winders", "angle", "ramp"])
def test_a_quarter_circle_closed_on_both_sides_is_no_door(mode, draw, tmp_path):
    got = _plan(tmp_path, mode, draw)
    assert (got.confirmed, got.named) == (4, 0), got.left


@pytest.mark.parametrize("mode", MODES)
def test_a_swing_at_no_wall_opening_is_said_to_be_perhaps_a_door(mode, tmp_path):
    def fridge(s):
        s.wall(-5, 60, -5, 0)
        s.poly([(4, 0), (36, 0), (36, 28), (4, 28)], "none")
        s.line((4, 30), (4, 60), "none")
        s.arc((4, 30), 30, 0, 90, "none")
    got = _plan(tmp_path, mode, fridge)
    assert got.confirmed == 4 and got.named == 6
    assert _said(got, "may be a door") and not _said(got, "doors have no tag and are not in this count: a door swing")


# ── 8. an ordinary door open wide holds no second door ────────────────────

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("deg", [90, 135, 180, "both ways"])
def test_a_door_open_wide_is_one_door_and_no_doubt(mode, deg, tmp_path):
    def one(s):
        if deg == "both ways":
            s.walls(32)
            s.leaf((0, -2.5), 90, 32, -1)
            s.arc((0, -2.5), 32, -90, 90)
            s.text(16, 18, '32"')
        elif deg == 180:
            s.wall(-40, 0)
            s.wall(32, 72)
            s.leaf((0, 1), 180, 32, -1)
            s.arc((0, 1), 32, 0, 180)
            s.text(16, 18, '32"')
        else:
            s.door(32, '32"', deg=deg)
    got = _plan(tmp_path, mode, one)
    assert got.order == {W36: 4, W32: 6}, got.left
    assert not _said(got, "another door")


# ── 9. a door's frame is not a door ───────────────────────────────────────

def _frame(s, w):
    for a, d in ((0, 1), (w, -1)):
        s.poly([(a, -s.thick - .75), (a + d * 1.5, -s.thick - .75), (a + d * 1.5, .75), (a, .75)], "door")


@pytest.mark.parametrize("mode", ["doors", "ncs"])
@pytest.mark.parametrize("thick", [5, 8, 10, 12, 14])
@pytest.mark.parametrize("swing", [True, False])
@pytest.mark.parametrize("words", [dict(text='36"'), dict(tag="D1")])
def test_a_door_frame_on_the_door_layer_is_no_door(mode, thick, swing, words, tmp_path):
    def one(s):
        s.thick = thick
        s.walls(36)
        s.leaf((.5, 0), 90, 35, -1)
        if swing:
            s.arc((.5, 0), 35, 0, 90)
        s.says(18, 22, words.get("text"), words.get("tag"))
        _frame(s, 36)
    got = _plan(tmp_path, mode, one, schedule(D1))
    assert got.order == ({W36: 10} if "text" in words else {"D1 door": 6, W36: 4}), got.left
    assert got.named == 0 and not _said(got, "opposite ways") and not _said(got, "another door"), got.left


# ── 10. the ways a door's width is written ────────────────────────────────

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("words", ["2'-8\"", "2'-8\" x 6'-8\"", "2'8\"", '32"x80"', '32" x 80"', "2868", '32" W.', "32 IN.",
                                   '32" WIDE', '32" DOOR', "(1)32\""])
def test_a_width_is_read_however_it_is_written(mode, words, tmp_path):
    got = _plan(tmp_path, mode, lambda s: s.door(32, words))
    assert got.order == {W36: 4, W32: 6}, got.left


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("words", ['(2)30"', '2-30"', 'PR. 30"', '30" PR.', '60"', "5'-0\"", 'PAIR 2\'-6"'])
def test_a_pairs_width_is_read_however_it_is_written(mode, words, tmp_path):
    got = _plan(tmp_path, mode, lambda s: s.pair(30, words))
    assert got.order == {W36: 4, 'Doors with no tag, by width pair of 30" doors': 6}, got.left


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("words", ['30"/2-30"', '32"+12"', "2'-8\"/3'-0\""])
def test_a_text_at_a_door_that_is_no_width_known_is_not_said_to_be_missing(mode, words, tmp_path):
    got = _plan(tmp_path, mode, lambda s: s.door(32, words), n=3)
    assert (got.confirmed, got.named) == (4, 3), got.left
    assert not _said(got, "no width is printed"), got.left


@pytest.mark.parametrize("mode", MODES)
def test_a_dimension_beside_a_door_is_not_its_width(mode, tmp_path):
    got = _plan(tmp_path, mode, lambda s: (s.door(36), s.text(18, 21, "2'-1\"")), n=3)
    assert W36 in got.order and got.order[W36] == 4 or got.at_least_widths.get(W36) == 4, (got.order, got.left)
    assert got.named == 3 and not _said(got, "the text at this door says"), got.left


def _dimension(s, x0, x1, y, words, end, above=True):
    """A dimension from x0 to x1: its line, its ends and its number over it, under it or in a break of it."""
    m = (x0 + x1) / 2
    if end == "broken":
        s.line((x0, y), (m - 9, y), "dim", 0.2)
        s.line((m + 9, y), (x1, y), "dim", 0.2)
    else:
        s.line((x0, y), (x1, y), "dim", 0.2)
    for x, way in ((x0, 1), (x1, -1)):
        if end == "arrow":
            s.line((x, y), (x + 4 * way, y - 1), "dim", 0.2)
            s.line((x, y), (x + 4 * way, y + 1), "dim", 0.2)
        else:
            s.line((x - 2, y + 2), (x + 2, y - 2), "dim", 0.2)
    s.text(m, y if end == "broken" else y - 6 if above else y + 6, words)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("end", ["slash", "arrow", "broken"])
def test_a_dimension_as_long_as_the_door_is_wide_is_not_its_printed_width(mode, end, tmp_path):
    got = _plan(tmp_path, mode, lambda s: (s.door(36), _dimension(s, -4, 32, 58, "3'-0\"", end)), n=4, turned=False)
    assert got.at_least_widths == {W36: 4} and not got.order, (got.order, got.left)
    why = [r.minimum_why for r in got.page.rows if r.minimum]
    assert why == ["At least this many - 4 more doors may be this wide and are not counted (A-101.00). "
                   "See the Not checked list"]
    assert got.named == 4 and _said(got, "no width is printed"), got.left


# ── 11, 12, 13. two doors beside each other ───────────────────────────────

@pytest.mark.parametrize("mode", ["", "doors"])
@pytest.mark.parametrize("w", [33, 34, 35, 36, 37, 38])
def test_a_door_that_prints_nothing_does_not_take_its_neighbours_width(mode, w, tmp_path):
    def two(s):
        s.wall(-12, 0)
        s.wall(w, w + 12)
        s.leaf((0, 1), 90, w, -1)
        s.arc((0, 1), w, 0, 90)
        s.line((-24, 1), (-49.5, 26.5))
        s.arc((-24, 1), 36, 135, 180)
        s.text(-46, 14, '36"')
    got = _plan(tmp_path, mode, two, n=3)
    assert got.order.get(W36, 4) == 4 and got.named == 6, (got.order, got.left)


@pytest.mark.parametrize("mode", ["", "doors"])
def test_two_marks_and_two_doors_face_to_face_are_two_doors(mode, tmp_path):
    """Across a corridor the nearest tag of one door may be the only tag of the other: each door gets one."""
    def two(s):
        s.door(36)
        s.wall(-30, 0, -70, -65)
        s.wall(36, 66, -70, -65)
        s.leaf((0, -70), -90, 36, 1)
        s.arc((0, -70), 36, -90, 0)
        s.oval(18, -20, "D1")                                   # the lower door's, in the corridor
        s.oval(18, 32, "D2")                                    # nearer the lower door than its own
        s.oval(80, -50, "D1")
    got = _plan(tmp_path, mode, two, schedule(D1), n=3)
    assert not _said(got, "no door could be read at this mark. Check"), got.left
    assert got.confirmed + got.at_least + sum(got.at_least_widths.values()) >= 4


@pytest.mark.parametrize("mode", MODES)
def test_a_mark_in_a_doorway_names_that_door_and_not_the_next_one(mode, tmp_path):
    """The mark stands in the first door's opening; the leaf of that door is further from it than the closed place of a
    one-line door in the wall behind."""
    def two(s):
        s.door(36)
        s.oval(18, -2.5, "D1")
        for x0, x1 in ((-30, 0), (32, 66)):
            s.wall(x0, x1, -16, -11)
        s.line((0, -16), (0, -48))
        s.arc((0, -16), 32, 0, -90)
    got = _plan(tmp_path, mode, two, schedule(D1), n=3, turned=False)
    # (the marks say "at least": the door in the wall behind stands beside them, and nothing says it is not of their type)
    assert got.order == {W36: 4} and got.at_least_widths.get("D1 door", got.at_least) == 3, (got.order, got.left)
    assert got.named == 3 and not got.check, (got.left, got.check)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("dashed", [False, True])
def test_the_way_round_a_stairs_landing_is_no_door(mode, dashed, tmp_path):
    """Two flights beside a wall, their treads, and the two quarter circles that show the landing's width."""
    def stair(s):
        s.wall(-5, 0, 0, 150)
        s.wall(77, 82, 0, 150)
        s.wall(36, 41, 40, 150)
        s.wall(-5, 82, -5, 0)
        for k in range(8):
            s.line((0, 40 + 11 * k), (36, 40 + 11 * k), "stair", 0.35)
            s.line((41, 40 + 11 * k), (77, 40 + 11 * k), "stair", 0.35)
        for c, a in ((36, 180), (41, 0)):
            # (as drawn by hand: the arc ends a little past its first tread)
            pts = [(c + 36 * math.cos(t), 40 - 36 * math.sin(t))
                   for t in (math.radians(a + (90 - a) * k / 36 + (6 if a else -6) * (36 - k) / 36) for k in range(37))]
            for k in range(0, 36, 2 if dashed else 1):
                s.line(pts[k], pts[k + 1], "stair", 0.35)
    got = _plan(tmp_path, mode, stair, n=4, turned=False)
    assert (got.confirmed, got.named) == (4, 0), got.left
    assert not _said(got, "door swing"), got.left


@pytest.mark.parametrize("mode", MODES)
def test_a_mark_and_a_width_far_apart_are_two_doors_labels(mode, tmp_path):
    """The mark stands between its own door and the leaf of the door above, which has its width on the other side."""
    def two(s):
        s.door(32)
        s.oval(16, -30, '32"')                              # the upper door's, across its wall
        s.oval(16, 60, "D1")                                # the lower door's
        for x0, x1 in ((-30, 0), (36, 66)):
            s.wall(x0, x1, 80, 85)
        s.leaf((0, 85), 90, 36, -1)
        s.arc((0, 85), 36, 0, 90)
    got = _plan(tmp_path, mode, two, schedule(D1), n=3, turned=False)
    assert got.order.get("D1 door", got.at_least) == 3, (got.order, got.left)
    assert got.order.get(W32, got.order.get('Door tags by width 32" doors')) == 3, (got.order, got.left)
    assert got.order.get(W36) == 4 and got.named == 0, (got.order, got.left)


# ── 14. the sample door of a legend ───────────────────────────────────────

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("head", ["LEGEND", "SYMBOL LEGEND", "DOOR LEGEND:"])
@pytest.mark.parametrize("tag", [None, "D1"])
def test_the_sample_door_of_a_legend_is_no_door(mode, head, tag, tmp_path):
    s = Sheet(mode)
    for c in CELLS[:9]:
        s.cell(*c).door(36, '36"')
    s.cell(1900, 1300).text(18, -40, head, size=12)
    s.door(36, None if tag else '36"', tag)
    s.text(130, 12, "NEW DOOR, WIDTH AS SHOWN")
    got = Read(s.read(tmp_path), [schedule(D1)])
    assert got.order == {W36: 9} and got.named == 0, (got.order, got.left)


# ── 15. a sheet drawn for several floors ──────────────────────────────────

@pytest.mark.parametrize("mode", MODES)
def test_a_sheet_of_four_floors_says_its_doors_are_on_each(mode, tmp_path):
    got = _plan(tmp_path, mode, lambda s: s.line_door(32), n=2, title="3RD THRU 6TH FLOOR PLAN")
    assert _said(got, "2 doors have no tag") and "on each of 4 floors" in _said(got, "2 doors have no tag")[0], got.left


# ── 16. what the width question says ──────────────────────────────────────

def _asked(tmp_path, doors, layers="doors"):
    from lib import plan_width_questions as q
    s = Sheet(layers)
    for k, (leaf, gap, text) in enumerate(doors):
        s.cell(*CELLS[k])
        s.walls(gap)
        s.leaf(((gap - leaf) / 2, 0), 90, leaf, -1)
        s.arc(((gap - leaf) / 2, 0), leaf, 0, 90)
        if text:
            s.text(gap / 2, 20, text)
    got = Read(s.read(tmp_path))
    return got, q.questions("p", got.items)


def test_a_narrow_leaf_does_not_take_a_wide_doors_frame(tmp_path):
    """The 36" doors are drawn 34" in a 36" gap; a closet leaf drawn 18" in an 18" gap is 18", not 20"."""
    got, asked = _asked(tmp_path, [(34, 36, '36"')] * 5 + [(18, 18, None)] * 3)
    assert [q["question"] for q in asked if '18"' in q["question"]], asked
    assert not any('20"' in q["question"] for q in asked)


def test_an_opening_as_wide_as_the_leaf_and_wider_behind_its_frame_gives_no_width_to_ask():
    """An 18" leaf between posts 18" apart in a wall opening of 20": on a sheet that draws its 36" doors 34" it may be an
    18" door or a 20" one, and no width is said to be read."""
    from lib import plan_plan_tags as ppt
    entrance = [(34.0, 36.0, False)] * 5
    assert ppt._from_drawing({"drawn_in": 18.0, "gaps": [18.0, 20.2]}, entrance) is None
    assert ppt._from_drawing({"drawn_in": 18.0, "gaps": [20.2]}, entrance) == 20
    assert ppt._from_drawing({"drawn_in": 18.0, "gaps": [18.0]}, entrance) == 18
    assert ppt._from_drawing({"drawn_in": 18.0, "gaps": [18.0, 20.2]}, [*entrance, (18.0, 18.0, True)]) == 18
    # (a sheet that draws every door so: its printed ones say what the wider opening is)
    assert ppt._from_drawing({"drawn_in": 22.0, "gaps": [22.0, 24.0]}, [(34.0, 36.0, True), (28.0, 30.0, True)]) == 24


def test_a_leaf_and_a_gap_that_disagree_give_no_width_to_ask(tmp_path):
    got, asked = _asked(tmp_path, [(34, 36, '36"')] * 5 + [(20.7, 25, None)] * 3)
    assert not asked and got.named == 3, (asked, got.left)


# ── 17. every tag that takes a drawn door is listed ───────────────────────

@pytest.mark.parametrize("n", [1, 6])
def test_a_one_letter_door_tag_with_no_schedule_is_counted_as_a_type(n, tmp_path):
    got = _plan(tmp_path, "ncs", lambda s: s.door(32, tag="A"), n=n)
    lines = {k: v for k, v in got.order.items() if k != W36}
    assert list(lines.values()) == [n] and re.search(r"\bA\b", next(iter(lines))), (got.order, got.left)
    assert any("size not shown" in str(r) for r in got.page.rows), got.page.rows


# ── 18. doors drawn to be removed ─────────────────────────────────────────

@pytest.mark.parametrize("tag", ["D1", None])
def test_a_door_on_a_layer_named_to_remove_is_asked_about(tag, tmp_path):
    layers = {"door": "XR|A-Door", "iden": "XR|A-Door-Iden", "wall": "XR|A-Wall", "gone": "TO REMOVE"}
    s = Sheet("ncs", layers=layers)
    for c in CELLS[:4]:
        s.cell(*c).door(36, tag="D1")
    for c in CELLS[6:9]:
        s.cell(*c)
        s.walls(36)
        s.leaf((0, 0), 90, 36, -1, "gone")
        s.arc((0, 0), 36, 0, 90, "gone")
        s.says(18, 22, None, tag)
    got = Read(s.read(tmp_path), [schedule(D1)])
    said = _said(got, "to be removed")
    assert said and "TO REMOVE" in said[0] and "3 doors" in said[0], got.left
    assert not _said(got, "no door is drawn")
    assert got.order.get("D1 door") == (None if tag else 4), got.order


# ── 19, 20. what stands beside a number ───────────────────────────────────

def test_a_counted_door_is_never_listed_as_not_in_the_totals(tmp_path):
    from lib import plan_takeoff_plain as plain
    got = _plan(tmp_path, "ncs", lambda s: s.line_door(32, tag="D2"), schedule(D1))
    assert got.order["D2 door"] == 6
    assert not _said(got, "counted by their tags"), got.left
    assert any("could not be read" in x.what for x in got.page.to_check), got.page.to_check
    page = plain.html(got.page) if not isinstance(got.page, str) else got.page
    at = page.index("could not be read; they are counted")
    head = page[:at].rfind("<h")
    assert "Counted, but check" in page[head:at]
    import io
    import openpyxl
    from lib import plan_takeoff_export as export
    book = openpyxl.load_workbook(io.BytesIO(export.write(got.takeoff, project_name="x")))
    for ws in book:
        said = " ".join(str(c) for r in ws.iter_rows(values_only=True) for c in r if c)
        assert ws.title != export.details(export.REFUSED_SHEET) or "counted by their tags" not in said


@pytest.mark.parametrize("mode", MODES)
def test_a_width_is_a_minimum_while_a_door_as_wide_is_left_out(mode, tmp_path):
    got = _plan(tmp_path, mode, lambda s: s.door(36), n=1)
    assert W36 not in got.order and got.at_least_widths == {W36: 4}, (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
def test_a_width_is_sure_when_the_door_left_out_is_another_size(mode, tmp_path):
    got = _plan(tmp_path, mode, lambda s: s.door(24), n=1)
    assert got.order == {W36: 4} and not got.at_least_widths, (got.order, got.left)


@pytest.mark.parametrize("mode", ["", "doors"])
@pytest.mark.parametrize("thick", [4.0, 5.0, 8.0])
@pytest.mark.parametrize("between", [3.5, 5.0, 8.0])
@pytest.mark.parametrize("across", [False, True])
def test_two_one_line_doors_with_a_piece_of_wall_between_are_two(mode, thick, between, across, tmp_path):
    """Hinged at the far sides, one swings into the room and one, `across`, out of it: two doorways, two doors."""
    def two(s):
        s.thick = thick
        s.wall(-26, 0)
        s.wall(32, 32 + between)
        s.wall(64 + between, 90 + between)
        far = 64 + between
        y, way = (-thick, -1) if across else (0, 1)
        s.line((0, 0), (0, 32))
        s.arc((0, 0), 32, 0, 90)
        s.line((far, y), (far, y + 32 * way))
        s.arc((far, y), 32, 180, 180 - 90 * way)
        s.thick = 5.0
    got = _plan(tmp_path, mode, two)
    assert got.order == {W36: 4} and got.named == 12, (got.order, got.left)


@pytest.mark.parametrize("mode", ["", "doors"])
def test_two_one_line_leaves_in_one_doorway_that_swing_apart_are_one_pair(mode, tmp_path):
    def pair(s):
        s.walls(64)
        s.line((0, 0), (0, 32))
        s.arc((0, 0), 32, 0, 90)
        s.line((64, -5), (64, -37))
        s.arc((64, -5), 32, 180, 270)
    got = _plan(tmp_path, mode, pair)
    assert got.order == {W36: 4} and got.named == 6, (got.order, got.left)


# ── 21. a wall tag and a section's line over a door's swing ───────────────

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("off", [0.0, -1.5, 2.0])
@pytest.mark.parametrize("y", [30.5, 28.0])
@pytest.mark.parametrize("one_line", [False, True])
def test_a_wall_tag_and_a_section_line_over_two_swings_make_no_third_door(mode, off, y, one_line, tmp_path):
    """Two doors hung back to back in frames, their swings round the corners of the leaves. The dashes of a section's
    line run from the end of one swing to the end of the other, and a wall's tag lies over one: two doors, nothing to
    check."""
    def two(s):
        s.wall(-74, -46)
        s.wall(-10, -2)
        s.wall(34, 60)
        for hinge, way in ((0, 1), (-12, -1)):
            if one_line:
                s.line((hinge, 0), (hinge, 32))
            else:
                s.poly([(hinge, 0), (hinge, 32), (hinge + 2 * way, 32), (hinge + 2 * way, 0)])
            s.curve((hinge, 0), 32, 0 if way > 0 else 180, 90)
            for x in (hinge - 2 * way, hinge + 32 * way):
                s.poly([(x, 0), (x + 2 * way, 0), (x + 2 * way, -5), (x, -5)])
            s.oval(hinge + 16 * way, 0, "D1")
        x, d = 6.75, 6.75
        s.poly([(x - d, y), (x, y + d), (x + d, y), (x, y - d)], "note", 0.3)
        s.line((x - 14, y), (x + d, y), "note", 0.3)
        round_ = [(x + 1.8 * math.sin(math.radians(a)), y + 0.7 + 1.3 * math.cos(math.radians(a))) for a in range(0, 181, 9)]
        s.poly([(x - 1.8, y - 3), (x - 1.8, y + 2), *round_, (x - 1.4, y - 0.6), (x - 1.4, y - 3)], "note", 0.3)
        for a, b in ((-22, -13), (-10.8, -9), (-7.8, -6), (-3, 6), (9, 10.8), (13.8, 15.6), (18.6, 27.6), (30.6, 32.4)):
            s.poly([(a + off, 32), (b + off, 32), (b + off, 31.5), (a + off, 31.5)], "note", 0.3)
            s.line((a + off, 31.5), (b + off, 32), "note", 0.3)
    s = Sheet(mode)
    for k in range(4):
        s.cell(*CELLS[k]).door(36, '36"')
    for k in range(4):
        two(s.cell(420 + 420 * k, 900, (0, 180)[k % 2]))
    got = Read(s.read(tmp_path), [schedule(D1)])
    assert got.order.get("D1 door") == 8, (got.order, got.left)
    assert not _said(got, "may hold") and not _said(got, "may each hold"), got.left
    assert one_line or not got.check and got.order[W36] == 4, (got.order, got.check)


def test_a_swing_is_read_where_a_frame_and_dashes_carry_its_line_on(tmp_path):
    """The frame's side runs on from one end of a swing and the dashes of a section's line from the other, each nearly
    on its circle: the swing is still the one quarter circle that is drawn."""
    from lib import plan_door_leaves as dl
    s = Sheet("").cell(600, 600)
    s.curve((0, 0), 32, 0, 90)
    s.line((32, 0), (32, -5))
    s.line((-6, 32), (-7.8, 32))
    s.line((-10.8, 32), (-12.6, 31.5))
    s.poly([(0, 0), (0, 32), (2, 32), (2, 0)])
    page = s.read(tmp_path)
    got = [x for x in dl.swings(page, 1.5) if math.dist(x["hinge"], (600, 600)) < 1.5]
    assert len(got) == 1 and abs(got[0]["r"] - 48) < 0.5 and abs(got[0]["sweep"] - 90) < 4, got


@pytest.mark.parametrize("thick", [1.5, 2.0, 3.0])
@pytest.mark.parametrize("ppi", [0.75, 1.5, 3.0])
def test_a_swing_drawn_round_the_corner_of_the_leaf_gives_its_hinge(thick, ppi):
    """Marks that happen to lie a leaf's length from the other end are no swing."""
    from lib import plan_door_leaves as dl
    r = 32 * ppi
    turns = [(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in range(0, 91, 5)]
    drawings = [{"items": [("l", p, q) for p, q in zip(turns, turns[1:])]}]
    tip = (thick * ppi / 2, r)
    for a in (8, 18, 55, 66, 85, 95):                           # pieces of a wall tag, of text, of a wall
        x, y = tip[0] + r * math.sin(math.radians(a)), tip[1] - r * math.cos(math.radians(a))
        ux, uy = math.cos(math.radians(a)), math.sin(math.radians(a))
        drawings.append({"items": [("l", (x - ux, y - uy), (x + ux, y + uy))]})
    leaf = {"a": tip, "b": (tip[0], 0.0), "len": r, "thick": thick * ppi}
    assert dl.swing_of(leaf, dl._Ink(drawings), ppi) == leaf["b"], leaf
    assert leaf["open"] >= 80, leaf


@pytest.mark.parametrize("side", [1, -1])
def test_a_few_marks_round_the_corner_of_a_sliding_panel_are_no_swing(side):
    """An elevator's panel has walls and tags about it: a mark here and there a panel's length from its corner makes
    no swinging door of it."""
    from lib import plan_door_leaves as dl
    drawings = []
    for a in (7, 15, 72, 95):
        x, y = 63 * math.cos(math.radians(a)), side * (1.75 + 63 * math.sin(math.radians(a)))
        ux, uy = -math.sin(math.radians(a)), side * math.cos(math.radians(a))
        drawings.append({"items": [("l", (x - ux, y - uy), (x + ux, y + uy))]})
    leaf = {"a": (0.0, 0.0), "b": (63.0, 0.0), "len": 63.0, "thick": 3.5}
    assert dl.swing_of(leaf, dl._Ink(drawings), 1.5) is None, leaf
