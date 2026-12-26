"""A SIZE IS ONLY THE DOOR'S OWN, OR IT IS SAID (lib.plan_size_gate, second round). What a printed figure is said to be stands in the words of its
whole block and in the size of its letters; whose it is stands in the drawing: the doorway a mark is at, though no leaf is drawn in it, the box of
a fixture, the line that leads from a figure to a door. Every case here was once ordered at a wrong size, or lost without a word.
Every drawing is generated, and the words that spoil a figure are mostly made up: there is no list of them.
Run alone: python -m pytest tests/test_a_size_is_only_the_doors_own.py"""
import math
import random
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fitz = pytest.importorskip("fitz")

import test_every_printed_width_is_accounted_for as acc  # noqa: E402
import test_one_gate_for_every_door_size as g  # noqa: E402
from lib import plan_printed_widths as pw  # noqa: E402
from lib import plan_size_questions as sq  # noqa: E402
from lib import plan_takeoff_export as export  # noqa: E402

VIF, _FONT = g.VIF, g._FONT
_rnd = random.Random(20261225)
MADE_UP = ["".join(_rnd.choice("BCDFGKLMNPRSTVZ") + _rnd.choice("AEIOU") for _ in range(_rnd.randint(2, 4))) for _ in range(6)]


def _under(lines, drawn=34, x=500, first=46):
    """A door with its mark on the side away from its swing and `lines` under the mark, one below the other."""
    def build(d):
        w = drawn * d.p
        d.wall(x - 100, x + 160, 500, [(x, x + w)])
        d.door((x, 500), drawn)
        d.tag((x + w / 2, 528), "D-3")
        for n, t in enumerate(lines):
            d.text((x + w / 2, 500 + first + 10 * n), t)
    return build


def _ends(d, *at, y=500):
    """The ends of a wall, closed."""
    for x in at:
        d.line((x, y - 2.5 * d.p), (x, y + 2.5 * d.p), 1.2)


def _plan(tmp_path, build, sizes, note=VIF, eighth=False):
    d = g.Drawing(eighth=eighth)
    d.wall(1000, 1400, 900, [(1100, 1100 + 36 * d.p)])
    d.door((1100, 900), 36)
    _mark(d, (1100 + 18 * d.p, 924), "D-90")
    build(d)
    items = g._set(tmp_path, d, [["D-90", "3'-0\" x 6'-8\"", "HM", ""]] + [[m, f"{v} x 6'-8\"", "WD", note] for m, v in sizes.items()])
    return {m: g._of(items, m) for m in sizes}


def _mark(d, at, mark):
    d.tag(at, mark, "circle" if d.p < 1 else "hex", 5.5 if d.p < 1 else 8.0)


def _named(said, *figures):
    return ("to confirm" in said or "not used" in said) and any(f in said for f in figures)


# ── what the whole block of text says ──────────────────────────────────────

@pytest.mark.parametrize("between", [[], ["TYP."], ["V.I.F.", "TYP."]])
@pytest.mark.parametrize("word", ["HIGH", "H", "A.F.F.", MADE_UP[0], MADE_UP[1]])
def test_a_word_on_a_line_under_the_figure_is_said_of_the_figure(tmp_path, word, between):
    """Also when a line a door may well have, TYP., stands between them."""
    by, asked, said = g._d3(tmp_path, _under(['42"', *between, word]))
    assert not by and not asked and _named(said, '42"'), (by, said)


@pytest.mark.parametrize("between", [[], ["TYP."], ["V.I.F.", "TYP."], [MADE_UP[2]]])
@pytest.mark.parametrize("hole", ["R.O.", "M.O.", "ROUGH OPENING"])
def test_an_opening_in_the_wall_is_no_door_size_whatever_stands_between_the_figure_and_its_word(tmp_path, hole, between):
    by, _asked, said = g._d3(tmp_path, _under(['30"', *between, hole], drawn=30))
    assert not by and '30"' in said, (by, said)


@pytest.mark.parametrize("sign", [">", "<", "\u00b1", "\u00d8", "\u00ac", "\u00f7", "\u00a7", "\u00bf"])
def test_a_sign_before_the_figure_is_read(tmp_path, sign):
    by, _asked, said = g._d3(tmp_path, _under([f'{sign}30"']))
    assert not by, (by, said)


@pytest.mark.parametrize("sign", ["\u2265", "\u2264", "\u03c6", "\u2205", "\u2248"])
def test_a_sign_the_font_of_the_test_has_not_got_is_read_too(sign):
    from lib import plan_size_gate as gate
    assert gate.foreign([sign], set(), 30.0, False)


@pytest.mark.parametrize("name, size, cell, drawn", [("W.I.C.", "2'-7\" x 7'-0\"", "2'-6\" x 6'-8\"", 30), ("CLOSET", "7'-0\" x 2'-7\"", "2'-6\" x 6'-8\"", 30),
                                                     ("BATH", "3'-1\" x 7'-6\"", "3'-0\" x 7'-0\"", 36), (MADE_UP[3], "3'-1\" x 7'-6\"", "3'-0\" x 7'-0\"", 36)])
def test_the_size_of_a_room_under_its_name_is_not_the_doors(tmp_path, name, size, cell, drawn):
    by, _asked, said = g._d3(tmp_path, _under([name, size], drawn=drawn), cell=cell)
    assert not by, (by, said)


# ── every way to write a width, and nothing dropped ────────────────────────

@pytest.mark.parametrize("text, inches", [("30 IN V.I.F.", 30), ("30 IN TYP", 30), ("30-IN LEAF", 30), ("30 IN W", 30), ("2.5 FT", 30), ('2-6"', 30), ("30W", 30), ("30/80", 30), ("30 / 80", 30),
                                          ("30 1/2", 30.5), ("2-6 1/2", 30.5), ("PR-2668", None)])
def test_a_width_is_read_however_it_is_written(tmp_path, text, inches):
    by, _asked, said = g._d3(tmp_path, _under([text], drawn=30))
    assert by == [(inches, 1, 1)] if inches else "2668" in said, (by, said)


@pytest.mark.parametrize("text", ['30" STUDY', 'STAIR 30"', 'ELEV. 30"', '30" WALL CL.', '30" LONG HALL', f'{MADE_UP[4]} 30"'])
def test_a_figure_with_a_word_that_is_also_a_measure_is_named(tmp_path, text):
    by, _asked, said = g._d3(tmp_path, _under([text]))
    assert not by and _named(said, '30"'), (by, said)


def _raised(pairs, drawn):
    """`pairs` of feet and small raised inches under the mark: 3 and 0 are 3'-0"."""
    def build(d):
        _under([], drawn)(d)
        pieces = [t for n, (feet, inches) in enumerate(pairs) for t in ([(" x ", 7, 0)] if n else []) + [(str(feet), 8, 0), (str(inches), 5, 3)]]
        x = 500 + drawn * d.p / 2 - sum(_FONT.text_length(t, size) for t, size, _up in pieces) / 2
        for t, size, up in pieces:
            d.page.insert_text((x, 548 - up), t, fontsize=size, fontname="helv")
            x += _FONT.text_length(t, size)
    return build


@pytest.mark.parametrize("pairs, inches", [([(3, 0), (8, 0)], 36), ([(2, 8), (8, 0)], 32), ([(3, 0), (7, 0)], 36), ([(2, 8), (6, 8)], 32), ([(3, 0)], 36)])
def test_small_raised_digits_are_the_inches(tmp_path, pairs, inches):
    """3 with a small 0 over it, and 8 with one, is 3'-0" x 8'-0", and no 30 x 80."""
    by, _asked, said = g._d3(tmp_path, _raised(pairs, inches))
    assert by == [(inches, 1, 1)], (by, said)
    by, asked, said = g._d3(tmp_path, _raised(pairs, inches), note="", cell=f"{inches // 12}'-{inches % 12}\" x 8'-0\"")
    assert not by and not asked and "to confirm" not in said, (by, said)


@pytest.mark.parametrize("way", ["ltr", "btt", "ttb"])
def test_raised_digits_are_told_by_the_letters_whichever_way_the_text_runs(way):
    turn = {"ltr": lambda a, b, c, d: (a, b, c, d), "btt": lambda a, b, c, d: (b, -c, d, -a), "ttb": lambda a, b, c, d: (-d, a, -b, c)}[way]
    big, small, level = ("3", *turn(0, 0, 4, 6)), ("0", *turn(4.5, -2, 7, 2)), ("0", *turn(4.5, 0, 8.5, 6))

    class Page:
        def __init__(self, *got):
            self.got = got

        def letters(self):
            return list(self.got)

    def told(*got):
        box = (min(c[1] for c in got), min(c[2] for c in got), max(c[3] for c in got), max(c[4] for c in got))
        return pw.spelled_raised([("30", *box, way)], Page(*got), [(box[0], box[1])], 50.0)[0][0]
    assert told(big, small) == "3-0" and told(big, level) == "30"
    assert pw.spelled_raised([("30", 0, 0, 8, 6, way)], object(), [(0, 0)], 50.0)[0][0] == "30"


def test_a_digit_that_is_typed_small_is_the_inches():
    assert pw.flat("2\u2076 x 6\u2078") == "2-6 X 6-8" and pw.flat("30 FT\u00b2") == "30 FT\u00b2"


# ── whose it is, by the drawing ────────────────────────────────────────────

@pytest.mark.parametrize("eighth, hall", [(True, 48), (True, 60), (False, 36), (False, 48)])
@pytest.mark.parametrize("drawn, off", [(30, 0), (34, 0), (34, 10)])
def test_two_doors_that_face_each_other_over_a_hall_each_keep_their_own_width(tmp_path, eighth, hall, drawn, off):
    """The width of D-1 stands on the hall side of its wall, near the mark of D-2, whose own width stands in its swing."""
    def build(d):
        P, r, size = d.p, 12 if eighth else 11, 5.5 if eighth else 7
        y, Y = 500, 500 + hall * P
        d.wall(400, 900, y, [(500, 500 + drawn * P)])
        d.wall(400, 900, Y, [(500 + off * P, 500 + (off + 32) * P)])
        d.door((500, y), drawn, 0, -90)
        d.door((500 + off * P, Y), 32, 0, 90)
        _mark(d, (500 + 18 * P, y - 22 * P), "D-1")
        _mark(d, (500 + (off + 16) * P, Y - 2.5 * P - r), "D-2")
        d.text((500 + drawn * P / 2, y + 2.5 * P + size * 0.8 + 1), '30"', size)
        d.text((500 + (off + 15) * P, Y + 4 * P + size), "2'-8\"", size)
    got = _plan(tmp_path, build, {"D-1": "2'-10\"", "D-2": "2'-10\""}, eighth=eighth)
    assert got["D-2"][0] in ([(32, 1, 1)], []) and got["D-1"][0] in ([(30, 1, 1)], []), got
    assert (got["D-2"][0] or _named(got["D-2"][2], "2'-8\"")) and (got["D-1"][0] or _named(got["D-1"][2], '30"')), got


@pytest.mark.parametrize("kind", ["cased", "pocket"])
@pytest.mark.parametrize("own, side", [('30"', 1), ('30"', -1), (None, -1)])
@pytest.mark.parametrize("pier, two", [(8, False), (16, True), (30, False)])
def test_a_mark_at_a_doorway_with_no_leaf_is_not_the_mark_of_the_next_door(tmp_path, kind, own, side, pier, two):
    """A cased opening and a pocket door are doors: the unmarked door beside them does not take their mark, nor give them its width, and the
    width on the other side of the wall is theirs."""
    def build(d):
        P, y, X, wide = d.p, 500, 500 + (34 + pier) * d.p, 60 if two else 32
        d.wall(400, 900, y, [(500, 500 + 34 * P), (X, X + wide * P)])
        _ends(d, 500, 500 + 34 * P, X, X + wide * P)
        d.tag((500 + 17 * P, y + side * 22), "D-1")
        if own:
            d.text((500 + 17 * P, y - side * 12), own)
        if kind == "pocket":
            for e in (-1, 1):
                d.line((500 + 10 * P, y + e), (500 + 34 * P, y + e), 0.4, True)
        if two:
            d.door((X, y), 30, 0, 90)
            d.door((X + 60 * P, y), 30, 180, 90)
        else:
            d.door((X + wide * P, y), 32, 180, 90)
        d.text((X + wide * P / 2, y + 14), "5'-0\"" if two else "2'-8\"")
    by, _asked, said = _plan(tmp_path, build, {"D-1": "2'-10\""})["D-1"]
    assert by == [(30, 1, 1)] or not by and _named(said, own) if own else not by, (by, said)


def test_a_pier_between_two_doors_is_no_wall_end_and_a_leaf_no_leader(tmp_path):
    """What is told of plain doors stays told: each keeps its mark and its width, in every hall."""
    lost = seen = 0
    for seed in range(1000, 1060):
        made = g._corridor(seed)
        if not made:
            continue
        d, rows, truth = made
        items = g._set(tmp_path, d, rows)
        for mark, (printed, said, _text) in truth.items():
            if printed and printed != said:
                seen += 1
                lost += not g._of(items, mark)[0]
    assert seen >= 10 and lost <= 0.1 * seen, (lost, seen)


def test_a_line_drawn_past_the_mark_of_a_door_that_is_not_found_is_named(tmp_path):
    """Where the doorway is, is not known, so nothing says that the length of the line is not its width."""
    def build(d):
        d.wall(400, 900, 500)
        d.tag((525, 528), "D-1")
        d.line((504, 553), (504 + 28 * d.p, 553), 0.3)
        d.text((525, 547), "2'-4\"")
    by, _asked, said = _plan(tmp_path, build, {"D-1": "2'-10\""})["D-1"]
    assert not by and _named(said, "2'-4\""), (by, said)


def _a_pair(at, mark, text, eighth=False):
    def build(d):
        w = 30 * d.p
        d.wall(380, 980, 500, [(500, 500 + 2 * w)])
        d.door((500, 500), 30, 0, -90)
        d.door((500 + 2 * w, 500), 30, 180, -90)
        d.text((500 + w + at[0] * w, 500 + at[1] * w), text, 5)
        _mark(d, (500 + w + mark[0] * w, 500 + mark[1] * w), "D-1")
    return build


@pytest.mark.parametrize("text", ["5-0", "5'-0\"", "5068"])
@pytest.mark.parametrize("far", [1.6, 2.0, 2.2])
def test_the_width_of_a_pair_by_a_mark_whose_door_is_not_read_is_named(tmp_path, text, far):
    """No leaf was found for the mark, so nothing says that its door has only one. (The mark that stands nearest is read as the pair's by
    the joined reader of doors: it is then the pair it is, of two leaves of 30.)"""
    by, _asked, said = _plan(tmp_path, _a_pair((0, far), (0, far + 14 / 45), text), {"D-1": "4'-0\""})["D-1"]
    assert not by and _named(said, text) or far < 2 and by == [(30, 2, 1)], (by, said)


@pytest.mark.parametrize("at", [(0, 0.35), (0, 0.45)])
@pytest.mark.parametrize("mark", [(0, -0.6), (0.3, -0.6), (1.0, 0.5)])
def test_a_width_with_no_inch_marks_behind_a_pair_is_used_where_the_leaves_measure_it(tmp_path, at, mark):
    """5-0 is written as only a length is: it is weighed as far from the door as any other figure, though not on its own word."""
    by, _asked, said = _plan(tmp_path, _a_pair(at, mark, "5-0", True), {"D-1": "4'-0\""}, eighth=True)["D-1"]
    assert by == [(30, 2, 1)], (by, said)


@pytest.mark.parametrize("dy", [0.5, 0.6, 0.75])
def test_a_width_with_no_inch_marks_near_the_mark_of_a_pair_is_named(tmp_path, dy):
    """Too far from the leaves to be weighed, and by the mark: a pair can be so wide, though one leaf cannot."""
    by, _asked, said = _plan(tmp_path, _a_pair((0, dy), (1.0, 0.5), "5-0", True), {"D-1": "4'-0\""}, eighth=True)["D-1"]
    assert by == [(30, 2, 1)] or not by and _named(said, "5-0"), (by, said)


def test_a_wall_that_ends_at_a_door_is_no_leader(tmp_path):
    """The mark stands at a cased opening. The wall beside that opening runs to the next door, as a leader would."""
    def build(d):
        P = d.p
        d.wall(420, 900, 500, [(500, 500 + 34 * P)])
        d.line((420, 496.25), (420, 503.75), 1.2)
        for x in (416.25, 423.75):
            d.line((x, 500 + 24 * P), (x, 700), 1.2)
        d.door((420, 500), 24, 90, 180)
        d.text((404, 518), "2'-0\"", 6)
        d.tag((506, 484), "D-1", "box")
    by, _asked, said = _plan(tmp_path, build, {"D-1": "2'-10\""})["D-1"]
    assert not by, (by, said)


@pytest.mark.parametrize("text", ["3-0", "3'-0\"", "3'-0\" x 6'-8\""])
def test_a_width_over_the_leaf_of_a_pocket_door_is_not_lost(tmp_path, text):
    """The leaf is drawn part way in its pocket, and its line is as long as the figure says: that is the door, and no dimension of another thing."""
    def build(d):
        P = d.p
        d.wall(400, 900, 500, [(500, 500 + 30 * P)])
        _ends(d, 500, 500 + 30 * P)
        for e in (-1, 1):
            d.line((500, 500 + e), (500 + 36 * P, 500 + e), 0.4, True)
        d.tag((500 + 15 * P, 522), "D-1")
        d.text((500 + 18 * P, 490), text)
    by, _asked, said = _plan(tmp_path, build, {"D-1": "2'-6\""})["D-1"]
    assert by == [(36, 1, 1)] or not by and _named(said, text), (by, said)


@pytest.mark.parametrize("wide, deep", [(24, 24), (30, 25), (36, 28), (33, 31)])
@pytest.mark.parametrize("at", [(4, 42), (40, 4)])
@pytest.mark.parametrize("eighth", [False, True])
def test_the_width_in_the_box_of_a_fixture_is_the_fixtures(tmp_path, wide, deep, at, eighth):
    def build(d):
        P, size = d.p, 5.5 if eighth else 7
        d.wall(350, 900, 500, [(500, 500 + 34 * P)])
        d.door((500, 500), 34, 0, 90)
        _mark(d, (500 + 17 * P, 480), "D-1")
        a, b = 500 + at[0] * P, 500 + at[1] * P
        ring = [(a, b), (a + wide * P, b), (a + wide * P, b + deep * P), (a, b + deep * P)]
        for p, q in zip(ring, ring[1:] + ring[:1]):
            d.line(p, q)
        d.text((a + wide * P / 2, b + deep * P / 2), f'{wide}"', size)
    by, asked, said = _plan(tmp_path, build, {"D-1": "2'-8\""}, eighth=eighth)["D-1"]
    assert not by and not asked, (by, said)


@pytest.mark.parametrize("eighth", [False, True])
@pytest.mark.parametrize("out, up", [(60, 65), (-60, 65), (60, -65)])
@pytest.mark.parametrize("led", ["width", "mark"])
def test_a_width_at_the_end_of_a_leader_is_the_width_of_the_door_it_leads_to(tmp_path, eighth, out, up, led):
    def build(d):
        P, size, x, y = d.p, 5.5 if eighth else 7, 500, 500
        d.wall(350, 900, y, [(x, x + 34 * P), (x + 42 * P, x + 72 * P)])
        d.door((x, y), 34, 0, 90)
        d.door((x + 72 * P, y), 30, 180, 90)
        _mark(d, (x + 57 * P, y - 20), "D-2")
        d.text((x + 58 * P, y + 4 * P + size), "2'-6\"", size)
        far, leaf, home, inside = (x + out * P, y + up * P), (x + P, y + 20 * P) if up > 0 else (x + 17 * P, y), (x + 17 * P, y - 20), (x + 17 * P, y + 4 * P + size)
        _mark(d, home if led == "width" else far, "D-1")
        d.text(far if led == "width" else inside, "2'-10\"", size)
        k = 16 / math.dist(far, leaf)
        d.line((far[0] + (leaf[0] - far[0]) * k, far[1] + (leaf[1] - far[1]) * k), leaf, 0.3)
    got = _plan(tmp_path, build, {"D-1": "2'-8\"", "D-2": "2'-8\""}, eighth=eighth)
    assert got["D-1"][0] == [(34, 1, 1)] and got["D-2"][0] == [(30, 1, 1)], got


# ── what the person reads ──────────────────────────────────────────────────

def _many(doors, note, cell="2'-10\" x 6'-8\""):
    """doors: [(the text under the mark or None, how wide it is drawn, the next line or None)]."""
    def build(d):
        for i, (t, drawn, more) in enumerate(doors):
            x, y, w = 100 + 230 * (i % 6), 140 + 130 * (i // 6), drawn * d.p
            d.wall(x - 60, x + 130, y, [(x, x + w)])
            d.door((x, y), drawn)
            d.tag((x + w / 2, y + 28), "D-3")
            for n, line in enumerate(t for t in (t, more) if t):
                d.text((x + w / 2, y + 46 + 11 * n), line)
    return build, note, cell


def _items(tmp_path, doors, note, cell="2'-10\" x 6'-8\""):
    d = g.Drawing()
    _many(doors, note)[0](d)
    return g._set(tmp_path, d, [["D-1", "3'-0\" x 6'-8\"", "HM", ""], ["D-3", cell, "WD", note]])


@pytest.mark.parametrize("note", [VIF, ""])
def test_a_clear_opening_leaves_nothing_to_confirm(tmp_path, note):
    """32" CLEAR at a door of 3'-0" is what stays free when it stands open. It is named, and it is no doubt about the size."""
    for text in ('32" CLEAR', "R.O. 3'-2\""):
        items = _items(tmp_path, [(text, 36, None)] * 3, note, "3'-0\" x 6'-8\"")
        by, _said, said = g._of(items, "D-3")
        assert not by and not sq.every("p", items) and "to confirm" not in said and "not used" in said, said


@pytest.mark.parametrize("texts", [[f"APT {n}-{i}" for n in range(1, 4) for i in range(1, 9)], [f"{i // 12}'-{i % 12}\" {w}" for i, w in zip(range(26, 38), MADE_UP * 2)]])
def test_many_doubts_of_one_kind_are_one_sentence(tmp_path, texts):
    items = _items(tmp_path, [(t, 34, None) for t in texts], VIF)
    by, _asked, said = g._of(items, "D-3")
    lines = [f"{ln.check} {ln.reason}" for ln in g.acc._order(items, "D-3")]           # the type's floor line says it too, each for itself
    assert not by and all(ln.count("not used") <= 1 and len(ln) < 700 for ln in lines), lines
    assert "more are printed near them" in said, said


def test_a_number_that_equals_the_schedule_and_is_not_the_doors_is_not_called_a_print(tmp_path):
    items = _items(tmp_path, [('30"', 30, None)] * 2 + [("APT 2-10", 34, None), ('34" ' + MADE_UP[5], 34, None)], "")
    ask, = [q for q in sq.every("p", items) if q["tag"] == "D-3"]
    assert "prints 2'-10\"" not in ask["help"] and "no width that is surely its own" in ask["help"], ask["help"]


def test_a_door_with_an_unproven_figure_is_not_told_to_have_none(tmp_path):
    """The figure stands on the plan for everybody to see."""
    items = _items(tmp_path, [('30"', 30, None)] * 2 + [('30"', 34, MADE_UP[0]), (None, 34, None)], "")
    ask, = [q for q in sq.every("p", items) if q["tag"] == "D-3"]
    answer = {ask["group_id"]: dict(sq.answer_doc(ask, "plan:1x30"), answered_by="1", answered_by_name="A", answered_by_role="admin", answered_at="2026-12-24T18:00:00+00:00")}
    told = " ".join(f"{ln.check} {ln.reason}" for ln in export.build([dict(i) for i in sq.apply("p", items, answer)]).lines if ln.tag == "D-3")
    assert "surely" in ask["help"] and "surely" in told, (ask["help"], told)
    assert not re.search(r"doors? with no width printed(?! that is surely)", ask["help"] + told), (ask["help"], told)


@pytest.mark.parametrize("note", ["", VIF])
def test_a_width_that_is_not_used_is_named_too_where_two_schedules_give_the_type(tmp_path, note):
    p, row = acc.Sheet(), acc._row
    p.put("D-1", 36, '36"')
    p.put("D-2", 36, '36"')
    for drawn, *text in ((36, '36"'), (36, '36"'), (34, f'30" {MADE_UP[1]}'), (34,)):
        p.put("D-3", drawn, *text)
    items = acc._job(tmp_path, [(acc.two.BLDG_A, "A-900", acc.COLS, [row("D-1", 36), row("D-3", 34, note)]),
                                (acc.two.BLDG_B, "B-900", acc.COLS, [row("D-1", 36), row("D-3", 36, "")])], {acc.FIRST: p})
    got = export.build([dict(i) for i in items])
    told = " ".join(f"{ln.check} {ln.reason}" for ln in [*got.lines, *got.refused] if ln.tag == "D-3")
    assert _named(told, '30"') and MADE_UP[1] in told, told
