"""EVERY FIGURE AT A DOOR IS USED, ASKED OR NAMED, AND ONLY THE DOOR'S OWN IS USED (lib.plan_size_gate, third round). A length is typed over its line,
or past an end of it, and the line runs along the text or up the sheet beside it; an appliance stands on any wall; two digits and two small ones over
each other are a fraction; a width with no unit is a width in brackets too. And where no leaf is read, or a word stands with the figure, or a
bracket touches it, the order says so: it is never quiet about a figure.
Every drawing is generated and the words that spoil a figure are made up.
Run alone: python -m pytest tests/test_every_figure_at_a_door_is_used_asked_or_named.py"""
import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fitz = pytest.importorskip("fitz")

import test_a_size_is_only_the_doors_own as own  # noqa: E402
import test_one_gate_for_every_door_size as g  # noqa: E402
from lib import plan_door_leaves as dl  # noqa: E402
from lib import plan_printed_widths as pw  # noqa: E402
from lib import plan_size_gate as gate  # noqa: E402

VIF, _FONT, _named, _under = g.VIF, g._FONT, own._named, own._under
_rnd = random.Random(20261226)
MADE_UP = ["".join(_rnd.choice("BCDFGKLMNPRSTVZ") + _rnd.choice("AEIOU") for _ in range(_rnd.randint(2, 4))) for _ in range(6)]


def _feet(inches):
    return f"{inches // 12}'-{inches % 12}\""


# ── a figure at a line as long as it says ──────────────────────────────────

def _dimension(inches, where, side, ends, text=None):
    """A short dimension at the jamb of a 34" door, its figure past one end of its line: there is no room over it."""
    def build(d):
        w, long, x = 34 * d.p, inches * d.p, 500
        d.wall(x - 120, x + 220, 500, [(x, x + w)])
        d.door((x, 500), 34)
        d.tag((x + w / 2, 528), "D-3")
        a, b, y = (x - long, x, 486) if where == "hinge" else (x + w, x + w + long, 514)
        d.line((a - 2, y), (b + 2, y), 0.3)
        for n, e in enumerate((a, b)):
            q = 1 if n == 0 else -1
            if ends == "tick":
                d.line((e - 2.5, y + 2.5), (e + 2.5, y - 2.5), 0.7)
            else:
                d.line((e, y), (e + 4 * q, y - 1.4), 0.3)
                d.line((e, y), (e + 4 * q, y + 1.4), 0.3)
            d.line((e, y - 4), (e, 496 if y < 500 else 504), 0.25)
        t = _feet(inches)
        half = _FONT.text_length(t, 7) / 2
        d.text((a - 5 - half if side == "left" else b + 5 + half, y), t)
        if text:
            d.text((x + 0.42 * w, 500 - 0.55 * w), text)
    return build


@pytest.mark.parametrize("ends", ["tick", "arrow"])
@pytest.mark.parametrize("where, side", [("hinge", "left"), ("latch", "left")])
@pytest.mark.parametrize("inches", [12, 18, 24])
def test_a_length_typed_past_the_end_of_its_line_is_not_the_doors_width(tmp_path, inches, where, side, ends):
    by, asked, said = g._d3(tmp_path, _dimension(inches, where, side, ends))
    assert not by and not asked, (by, said)
    by, _asked, said = g._d3(tmp_path, _dimension(inches, where, side, ends, "2'-6\""))
    assert by == [(30, 1, 1)] or inches == 24 and where == "latch" and not by and _named(said, "2'-6\""), (by, said)      # 2'-0" stands in the doorway itself
    by, _asked, said = g._d3(tmp_path, _dimension(inches, where, side, ends, f'30" {MADE_UP[0]}'))
    assert not by and '30"' in said and "at the door itself" not in said, (by, said)


def _at_line(rnd, off_by=0.0):
    """A figure and a line drawn as long as it says (or `off_by` of that longer), any way round, with other lines about; (mark, lines, ppi)."""
    ppi, h = rnd.choice((1.5, 0.75, 2.25)), rnd.uniform(4, 8)
    v = rnd.choice((18, 21, 24, 28, 30, 32, 34, 36, 40))
    long, half = v * ppi * (1 + off_by), 0.5 * h * rnd.uniform(3, 5)
    if rnd.random() < 0.5:                          # over the line's middle
        y, x = rnd.uniform(0.6, 1.4) * h, rnd.uniform(-0.1, 0.1) * long
    else:                                           # past one of its ends
        y, x = rnd.uniform(-0.8, 0.8) * h, rnd.choice((-1, 1)) * (long / 2 + half + rnd.uniform(0.1, 1.8) * h)
    lines = [(-long / 2, 0.0, long / 2, 0.0)]
    for e in (-long / 2, long / 2):
        kind = rnd.choice(("tick", "bar", "none"))
        if kind != "none":
            lines.append((e - 2, 2, e + 2, -2) if kind == "tick" else (e, -0.6 * h, e, 0.6 * h))
    box = (x - half, y - h / 2, x + half, y + h / 2)
    if rnd.random() < 0.5:                          # the line runs up the sheet, and the figure is level
        wide, tall = 2 * half, h
        x, y = (rnd.choice((-1, 1)) * (wide / 2 + rnd.uniform(0.1, 1.2) * h), rnd.uniform(-0.1, 0.1) * long)
        box, lines = (x - wide / 2, y - tall / 2, x + wide / 2, y + tall / 2), [(b, a, d, c) for a, b, c, d in lines]
    way = rnd.choice(("level", "up"))
    if way == "up":                                 # the same, read up the sheet; the lines come turned with it
        box = (box[1], box[0], box[3], box[2])
    k = {"v": float(v), "h": h, "box": list(box), "all": list(box), "way": way, "at": ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), "text": f'{v}"'}
    return k, lines, ppi


def test_a_figure_at_a_line_as_long_as_it_says_is_told_whichever_way_the_two_run():
    rnd = random.Random(7)
    for n in range(1200):
        k, lines, ppi = _at_line(rnd)
        assert gate.at_a_line(k, lines, ppi), (n, k, lines, ppi)
    for n in range(1200):
        k, lines, ppi = _at_line(rnd, rnd.choice((-0.3, -0.2, 0.2, 0.3)))
        assert not gate.at_a_line(k, lines, ppi), (n, k, lines, ppi)


@pytest.mark.parametrize("text, inches", [('18"', 18), ("1'-6\"", 18), ('16"', 16)])
def test_a_width_that_few_doors_have_is_a_doors_only_where_the_leaf_is_that_wide(tmp_path, text, inches):
    by, asked, said = g._d3(tmp_path, _under([text]))
    assert not by and not asked and _named(said, text), (by, said)
    by, _asked, said = g._d3(tmp_path, _under([text], drawn=inches))
    assert by == [(inches, 1, 1)], (by, said)


# ── a figure in a thing that is as wide as it says ─────────────────────────

@pytest.mark.parametrize("edges", [4, 3])
@pytest.mark.parametrize("wide, deep", [(30, 25), (33, 30), (36, 30)])
@pytest.mark.parametrize("drawn, off", [(32, 6), (34, 6), (32, 16), (34, 16)])
def test_the_width_of_an_appliance_on_a_wall_that_runs_up_the_sheet_is_no_door_width(tmp_path, drawn, off, wide, deep, edges):
    """A range `wide` inches wide against that wall, its figure level inside it; the door is in the next room, its hinge by the same wall."""
    def build(d):
        p, x, y = d.p, 520, 600
        d.wall(350, 900, y, [(x, x + drawn * p)])
        face = x - 8 * p
        for q in (face - 2.5 * p, face + 2.5 * p):
            d.line((q, 400), (q, y - 2.5 * p), 1.2)
        d.door((x, y), drawn)
        d.tag((x + 20 * p, y - 14 * p), "D-3")
        x1, y1 = face - 2.5 * p, y - (2.5 + off) * p
        x0, y0 = x1 - deep * p, y1 - wide * p
        for a, b in [((x0, y0), (x0, y1)), ((x0, y0), (x1, y0)), ((x0, y1), (x1, y1)), ((x1, y0), (x1, y1))][:edges]:
            d.line(a, b, 0.4)
        d.text(((x0 + x1) / 2, (y0 + y1) / 2), f'{wide}"')
    by, asked, said = g._d3(tmp_path, build)
    assert not by and not asked, (by, said)


# ── nothing at a mark is lost ──────────────────────────────────────────────

@pytest.mark.parametrize("eighth", [False, True])
@pytest.mark.parametrize("lines", [[MADE_UP[1], '30"'], ['30"', MADE_UP[2]], [f'30" {MADE_UP[3]}'], [MADE_UP[1], "TYP.", "2668"], ["TYP.", "2'-6\"", MADE_UP[4]]])
def test_a_figure_by_a_mark_with_another_word_is_named(tmp_path, lines, eighth):
    def build(d):
        w = 34 * d.p
        d.wall(400, 660, 500, [(500, 500 + w)])
        d.door((500, 500), 34)
        own._mark(d, (500 + w / 2, 528), "D-3")
        for n, t in enumerate(lines):
            d.text((500 + w / 2, 546 + 10 * n), t)
    by, asked, said = g._d3(tmp_path, build, eighth=eighth)
    assert not by and not asked and _named(said, '30"', "2668", "2'-6\""), (by, said)
    assert "is printed with it" in said, said


@pytest.mark.parametrize("leaf", ["none", "one line"])
def test_a_figure_round_a_mark_whose_leaf_is_not_read_is_named(tmp_path, leaf):
    """No sheet of these has a leaf that can be read: a mark over the wall and the width in the swing, a hand's breadth lower."""
    d = g.Drawing()
    at = {"D-3": (400, 24), "D-4": (560, 32), "D-5": (720, 30)}
    d.wall(300, 900, 500, [(x, x + w * d.p) for x, w in at.values()])
    for m, (x, w) in at.items():
        if leaf != "none":
            d.line((x, 500), (x, 500 + w * d.p), 0.5, True)
            pts = [(x + w * d.p * math.sin(math.radians(6 * i)), 500 + w * d.p * math.cos(math.radians(6 * i))) for i in range(16)]
            for a, b in zip(pts, pts[1:]):
                d.line(a, b, 0.3, True)
        d.tag((x + w * d.p / 2, 480), m)
        d.text((x + 0.42 * w * d.p, 516), f'{w}"' + (f" {MADE_UP[5]}" if m == "D-5" else ""))
    items = g._set(tmp_path, d, [[m, "3'-0\" x 6'-8\"", "WD", VIF] for m in at])
    for m, (_x, w) in at.items():
        by, _asked, said = g._of(items, m)
        assert by == [(w, 1, 1)] and m != "D-5" or f'{w}"' in said, (m, by, said)


@pytest.mark.parametrize("wide", [24, 30, 36])
@pytest.mark.parametrize("off", [3, 5, 7])
def test_a_mark_in_a_box_beside_a_narrow_opening_keeps_the_width(tmp_path, wide, off):
    """An edge of the box runs in the wall's gap: it is no wall, and no dimension that hides the figure."""
    def build(d):
        w = wide * d.p
        d.wall(400, 660, 500, [(500, 500 + w)])
        d.tag((500 + w / 2, 500 + off * d.p), "D-3", "box")
        d.text((500 + w / 2, 500 + min(-(2.5 * d.p + 8), off * d.p - 19)), f'{wide}"')
    by, _asked, said = g._d3(tmp_path, build)
    assert by == [(wide, 1, 1)] or not by and _named(said, f'{wide}"'), (by, said)


# ── how a figure is written ────────────────────────────────────────────────

def _touched(rnd):
    """(a text, True where all that touches the figure says nothing about it)."""
    figure = rnd.choice(("2668", "2-6", "2-6x6-8", "2-6 x 6-8", "30x80", "2'-6\"", '30"'))
    left, right = rnd.choice((("(", ")"), ("[", "]"), ("", ","), ("", "."), ("", ";"), ("(", " TYP.)"), ("D-3 (", ")"), ("D-3/", ""), ("", ":")))
    if rnd.random() < 0.5:
        return left + figure + right, True
    word = rnd.choice(MADE_UP)[:3]
    if figure == "2-6":                             # RO-2-6 is a number of another kind
        return figure + rnd.choice((f"-{word}", "*", f" {word}")), False
    return rnd.choice((f"{figure}-{word}", f"{figure}*", f"#{figure}", f"({figure} {word})", f"{word} {figure}")), False


def test_what_touches_a_figure_never_hides_it(tmp_path):
    rnd = random.Random(11)
    for n in range(26):
        text, clean = _touched(rnd)
        by, asked, said = g._d3(tmp_path / str(n) if (tmp_path / str(n)).mkdir() is None else tmp_path, _under([text]))
        assert not asked and (by == [(30, 1, 1)] if clean else not by and _named(said, "2668", "2-6", "30x80", "2'-6\"", '30"')), (text, clean, by, said)


@pytest.mark.parametrize("sign", ["-", "- ", "(-", "--", "\u2013"])
@pytest.mark.parametrize("figure", ["2'-6\"", '30"'])
def test_a_level_below_zero_is_no_width(tmp_path, sign, figure):
    by, asked, said = g._d3(tmp_path, _under([sign + figure + (")" if "(" in sign else "")]))
    assert not by and not asked and _named(said, figure), (by, said)


@pytest.mark.parametrize("text", ['D-3 - 30"', "D-3 - 2'-6\"", 'D-3-30"'])
def test_a_dash_after_the_mark_is_no_minus_sign(tmp_path, text):
    by, _asked, said = g._d3(tmp_path, _under([text]))
    assert by == [(30, 1, 1)], (by, said)


def test_what_is_written_as_a_length_and_has_no_reading_is_named(tmp_path):
    for n, text in enumerate(("2'-61\"", "2.6 x 6.8")):
        (tmp_path / str(n)).mkdir()
        by, asked, said = g._d3(tmp_path / str(n), _under([text]))
        assert not by and not asked and _named(said, text), (by, said)
        assert '61" is' not in said.replace(text, ""), said
    assert not pw.marks([("2'-61\"", 0.0, 0.0, 20.0, 7.0, "ltr")])


def test_nothing_is_as_wide_as_zero():
    assert not [k for t in ('0"', "0'-0\"") for k in pw.marks([(t, 0.0, 0.0, 20.0, 7.0, "ltr")], doubts=True)]
    assert [k["clear"] for k in pw.marks([("2'-61\"", 0.0, 0.0, 20.0, 7.0, "ltr")], doubts=True)] == ["unread"]


def _stacked(head, over, under, tail='"', space=0.0):
    """`head`, a small figure over another one, and the inch sign, right under the mark."""
    def build(d):
        _under([])(d)
        x = 512
        d.page.insert_text((x, 548), head, fontsize=7, fontname="helv")
        x += _FONT.text_length(head, 7) + 0.6 + space
        for t, y in ((over, 544.8), (under, 549.2)):
            d.page.insert_text((x, y), t, fontsize=4, fontname="helv")
        x += max(_FONT.text_length(t, 4) for t in (over, under)) + 0.6
        d.page.insert_text((x, 548), tail, fontsize=7, fontname="helv")
    return build


@pytest.mark.parametrize("space", [0.0, 2.4])
@pytest.mark.parametrize("head, over, under, inches", [("2'-8", "1", "2", 32.5), ("2'-6", "1", "4", 30.25), ("32", "1", "2", 32.5), ("2'-7", "3", "4", 31.75), ("2'-8", "5", "16", 32.3125)])
def test_two_small_figures_over_each_other_are_a_fraction(tmp_path, head, over, under, inches, space):
    by, _asked, said = g._d3(tmp_path, _stacked(head, over, under, space=space))
    assert by == [(round(inches, 1), 1, 1)], (by, said)


@pytest.mark.parametrize("way", ["ltr", "btt", "ttb"])
def test_a_fraction_is_told_by_the_letters_whichever_way_the_text_runs(way):
    turn = {"ltr": lambda a, b, c, d: (a, b, c, d), "btt": lambda a, b, c, d: (b, -c, d, -a), "ttb": lambda a, b, c, d: (-d, a, -b, c)}[way]
    ink = [("3", 0, 0, 4, 6), ("2", 4.5, 0, 8.5, 6), ("1", 9, -1, 10.5, 2.2), ("2", 9, 3.8, 11, 7), ("7", 40, 0, 44, 6)]

    class Page:
        def letters(self):
            return [(t, *turn(*b)) for t, *b in ink]
    words = [("321", *turn(0, -1, 10.5, 6), way), ("2", *turn(9, 3.8, 11, 7), way), ('"', *turn(12, 0, 13, 2), way), ("7", *turn(40, 0, 44, 6), way)]
    got = pw.spelled_raised(words, Page(), [(0.0, 0.0)], 60.0)
    assert [w[0] for w in got] == ["32 1/2", '"', "7"]
    assert [w[0] for w in pw.spelled_raised(words, object(), [(0.0, 0.0)], 60.0)] == ["321", "2", '"', "7"]


# ── whose it is ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("drawn4", [30, 32])
@pytest.mark.parametrize("leaves", [1, 2])
def test_a_width_over_its_own_doorway_is_not_the_door_round_the_corners(tmp_path, drawn4, leaves):
    """3'-0" stands over D-4, whose leaf is drawn short; round the corner D-2 is drawn 36" wide and prints nothing."""
    def build(d):
        p = d.p
        a = 500 + 14 * p
        d.wall(500, 900, 500, [(a, a + drawn4 * p)])
        d.door((a + drawn4 * p, 500), drawn4, 180, 90)
        d.tag((a + 0.38 * drawn4 * p, 528), "D-4")
        d.text((a + drawn4 * p / 2, 500 - (2.5 * p + 6)), "3'-0\"")
        b, wide = 500 + 7 * p, 36 * leaves * p
        for x in (500 - 2.5 * p, 500 + 2.5 * p):
            d.line((x, 500), (x, b), 1.2)
            d.line((x, b + wide), (x, 850), 1.2)
        for y in (b, b + wide):
            d.line((500 - 2.5 * p, y), (500 + 2.5 * p, y), 1.2)
        d.door((500, b), 36, 90, 180)
        if leaves == 2:
            d.door((500, b + wide), 36, -90, 180)
        d.tag((500 - 36 * p - 18, b + wide / 2), "D-2")
    got = own._plan(tmp_path, build, {"D-4": "2'-8\"", "D-2": "5'-0\"" if leaves == 2 else "2'-10\""})
    (by4, _a, said4), (by2, _b, said2) = got["D-4"], got["D-2"]
    assert not by2, (by2, said2)
    assert by4 == [(36, 1, 1)] or not by4 and _named(said4, "3'-0\""), (by4, said4)


@pytest.mark.parametrize("wide, narrow", [(36, 18), (36, 12), (34, 14), (36, 24)])
@pytest.mark.parametrize("mark", ["over the wide leaf", "in the middle"])
@pytest.mark.parametrize("both", [True, False])
def test_two_leaves_of_two_widths_in_one_opening_are_not_one_door_of_the_wide_one(tmp_path, wide, narrow, mark, both):
    whole = wide + narrow

    def build(d):
        x, p = 500, d.p
        d.wall(400, 700, 500, [(x, x + whole * p)])
        d.door((x, 500), wide, 0, 90)
        d.door((x + whole * p, 500), narrow, 180, 90)
        d.tag((x + (wide if mark == "over the wide leaf" else whole) * p / 2, 480), "D-3")
        d.text((x + wide * p / 2, 514), f'{wide}"')
        if both:
            d.text((x + (wide + narrow / 2) * p, 514), f'{narrow}"')
    by, asked, said = g._d3(tmp_path, build, cell=f"{_feet(whole)} x 6'-8\"")
    assert not by and not asked and _named(said, f'{wide}"') and _feet(whole) in said, (by, said)


def test_two_single_doors_with_a_jamb_between_them_are_no_such_pair(tmp_path):
    def build(d):
        p = d.p
        d.wall(400, 760, 500, [(500, 500 + 36 * p), (500 + 41 * p, 500 + 61 * p)])
        d.door((500, 500), 36, 0, 90)
        d.door((500 + 61 * p, 500), 20, 180, 90)
        d.tag((500 + 18 * p, 480), "D-3")
        d.text((500 + 18 * p, 514), '36"')
    by, _asked, said = g._d3(tmp_path, build, cell="3'-4\" x 6'-8\"")
    assert by == [(36, 1, 1)], (by, said)


@pytest.mark.parametrize("lying", [40, 49, 22])
@pytest.mark.parametrize("read_shut", [False, True])
def test_the_face_of_a_wall_that_was_read_as_a_leaf_is_no_second_leaf(lying, read_shut):
    """A door 34" wide in a doorway of 36", and beyond its jamb a piece of wall that the reader took for a leaf that lies in the line of the wall;
    and the same piece standing square to it, whose swing would shut away from the door."""
    p, x, y = 1.5, 500.0, 500.0
    d = g.Drawing()
    end = x + 38 * p + lying * p
    d.wall(400, end, y, [(x, x + 36 * p)])
    d.line((end, y - 40 * p), (end, y + 40 * p), 1.2)           # the wall it runs to
    walls = dl._Walls(d.read().drawings, p)
    door = {"a": (x, y), "b": (x + 29 * p, y - 17 * p), "len": 34 * p, "hinge": (x, y)}
    if read_shut:
        door["shut"] = (x + 34 * p, y)

    def told(wall):
        return gate._with_other_leaf([{"leaves": [lf], "n": 1, "tags": t, "way": None, "drawn_in": lf["len"] / p} for lf, t in ((door, [{"text": "D-3", "x": x + 20, "y": y + 20}]), (wall, []))],
                                     p, lambda: walls)[0].get("other")
    assert told({"a": (end, y), "b": (x + 38 * p, y), "len": lying * p, "hinge": None}) is None
    assert told({"a": (end, y), "b": (end, y - lying * p), "len": lying * p, "hinge": (end, y), "shut": (end + lying * p, y)}) is None


@pytest.mark.parametrize("read_hinge", ["the hinge", "the free end", None])
def test_a_leaf_that_stands_at_a_doorway_is_in_it_though_the_swing_was_read_round_its_free_end(read_hinge):
    """A leaf 34" long, half open in a gap of 36": no mark at it stands at a doorway with no leaf, nor at the wider one its frame leaves."""
    p, x, y = 1.5, 500.0, 500.0
    d = g.Drawing()
    d.wall(400, 700, y, [(x, x + 36 * p)])
    for e in (x - 10 * p, x + 46 * p):              # the outer edge of a wide frame
        d.line((e, y - 2.5 * p), (e, y + 2.5 * p), 1.2)
    hinge, tip = (x + 1.2 * p, y), (x + 1.2 * p + 34 * p * math.cos(math.radians(33)), y - 34 * p * math.sin(math.radians(33)))
    leaf = {"a": hinge, "b": tip, "len": 34 * p, "hinge": {"the hinge": hinge, "the free end": tip}.get(read_hinge)}
    walls = dl._Walls(d.read().drawings, p)
    at = (x + 18 * p, y + 20)
    door = {"leaves": [leaf], "n": 1, "tags": [], "way": None, "drawn_in": 34.0}
    thin = gate._Bare([{"leaves": [dict(leaf, a=(0.0, 0.0), b=(51.0, 0.0), hinge=None)], "n": 1, "way": None}], walls, p)
    thin.weight = 1.0
    assert thin.near(at), "the gap of the wall is a doorway where no leaf stands in it"
    bare = gate._Bare([door], walls, p)
    bare.weight = 1.0
    assert not bare.near(at)


def test_no_figure_at_any_mark_goes_without_a_word(tmp_path):
    """Forty doors in lines, whatever is typed with the width, wherever it stands by the mark, and whether a leaf is drawn: the width is the
    door's, or its line shows the figure."""
    rnd, words, lost = random.Random(5), MADE_UP + ["TYP.", "WD", "V.I.F."], []
    for sheet in range(5):
        d = g.Drawing()
        told = {}
        for n in range(8):
            m, w, x, y = f"D-{11 + n}", rnd.choice((24, 28, 30, 32, 36)), 200 + 340 * (n % 4), 300 + 360 * (n // 4)
            d.wall(x - 110, x + 170, y, [(x, x + w * d.p)])
            if rnd.random() < 0.5:
                d.door((x, y), rnd.choice((w, 34)))
            d.tag((x + w * d.p / 2, y + 28), m)
            text = rnd.choice((f'{w}"', _feet(w), f"{w // 12}-{w % 12}", f"{w // 12}{w % 12}68" if w % 12 < 10 else f'{w}"'))
            lines = [text] if rnd.random() < 0.3 else [f"({text})"] if rnd.random() < 0.3 else [rnd.choice(words), text] if rnd.random() < 0.5 else [f"{text} {rnd.choice(words)}"]
            top = y + 46 if rnd.random() < 0.7 else y - 0.55 * 34 * d.p
            for i, t in enumerate(lines):
                d.text((x + w * d.p * rnd.uniform(0.4, 0.6), top + 10 * i), t)
            told[m] = (w, text, lines)
        (tmp_path / str(sheet)).mkdir()
        items = g._set(tmp_path / str(sheet), d, [[m, "2'-10\" x 6'-8\"", "WD", VIF] for m in told])
        for m, (w, text, lines) in told.items():
            by, _asked, said = g._of(items, m)
            if by and by != [(w, 1, 1)] or not by and text not in said:
                lost.append((sheet, m, w, lines, by, said[-200:]))
    assert not lost, lost
