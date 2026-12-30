"""THE DUCTS AND SPRINKLER PIPES THAT RUN SIDEWAYS, on made-up plans (no customer drawing): what is taken, what must never be, the printed sizes, and what is
stored for the 3D view when a sheet can or cannot be read."""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_sleeve_duct_and_riser_holes import Page as Drawn  # noqa: E402
from lib import plan_duct_marks as D  # noqa: E402
from lib import plan_run_lines as RL  # noqa: E402

K = 12.0 / 18.0                 # inches per point at 1/4" = 1'-0"
BACKEND = Path(__file__).resolve().parents[1]


class Page(Drawn):
    def pen(self, a, b, w=1.5, **k):
        self.line(a, b, **k)
        self.drawings[-1]["width"] = w

    def word(self, text, x, y, high=6.0):
        """One word with its middle at (x, y)."""
        wide = 0.6 * high * len(text)
        self.directed_word_boxes.append((text, x - wide / 2, y - high / 2, x + wide / 2, y + high / 2, "ltr"))

    def duct(self, a, b, wide_in, ends=(True, True), **k):
        """A duct drawn with its width: two lines, and the seams at its ends."""
        L, w = math.dist(a, b), wide_in / K / 2
        n = (-(b[1] - a[1]) / L * w, (b[0] - a[0]) / L * w)
        p = [(q[0] + s * n[0], q[1] + s * n[1]) for q, s in ((a, 1), (b, 1), (b, -1), (a, -1))]
        self.pen(p[0], p[1], 0.7, **k)
        self.pen(p[2], p[3], 0.7, **k)
        for on, x, y in ((ends[0], p[3], p[0]), (ends[1], p[1], p[2])):
            if on:
                self.pen(x, y, 0.7, **k)


def ducts(p, legend=None):
    return RL.ducts(p, D.read(p, True)["marks"], legend, K)


def pipes(p):
    return RL.sprinkler(p, D.read(p, False)["marks"])


def long(lines):
    return sum(math.dist(a, b) for q in lines for a, b in zip(q["pts"], q["pts"][1:]))


# ── ducts drawn as one line ─────────────────────────────────────────────────

def one_line():
    """Two registers on a main that goes to a duct through the slab: 6 and 5 inches, then 8x6."""
    p = Page()
    for x, y in ((200, 200), (400, 300)):
        p.box(x, y, 14, 14, cross=2)
    p.box(700, 200, 16, 14, cross=2)
    p.pen((207, 200), (400, 200))
    p.pen((400, 293), (400, 200))
    p.pen((400, 200), (692, 200))
    p.word("6Ø", 300, 194)
    p.word("8X6", 550, 194)
    p.word("5Ø", 409, 250)
    return p


def test_a_duct_drawn_as_one_line_is_taken_with_the_size_lettered_along_each_stretch():
    got = ducts(one_line())
    assert sorted(q["size"] for q in got["lines"]) == ['5"Ø', '6"Ø', "8x6"]
    assert long(got["lines"]) == pytest.approx(193 + 93 + 292, abs=6)
    assert all(q["system"] is None and q["kind"] == "run" for q in got["lines"])           # no print says which air it carries


def test_a_damper_across_a_duct_is_no_duct():
    p = one_line()
    want = ducts(p)["lines"]
    for a, b in (((688, 188), (688, 212)), ((688, 212), (683, 219)), ((683, 219), (693, 219)), ((693, 219), (688, 212))):
        p.pen(a, b)
    p.word("8X6", 702, 205)                                # the size of the damper stands beside its bar
    assert ducts(p)["lines"] == want


def test_the_slashes_of_two_risers_on_a_duct_are_no_ducts():
    p = Page()
    for x, y in ((200, 200), (400, 300)):
        p.box(x, y, 14, 14, cross=2)
    way = [(207, 200), (300, 200), (300, 252), (302, 255.5), (300, 259), (300, 300), (393, 300)]
    for a, b in zip(way, way[1:]):
        p.pen(a, b)
    for x, y in ((250, 194), (308, 225), (308, 280), (350, 294)):
        p.word("6Ø", x, y)
    for x0, x1 in ((291, 298), (302, 311)):                # the outlines on both sides, joined by a short line
        for a, b in (((x0, 252), (x1, 252)), ((x1, 252), (x1, 259)), ((x1, 259), (x0, 259)), ((x0, 259), (x0, 252))):
            p.pen(a, b)
    p.pen((298, 259), (291, 252))
    p.pen((302, 259), (311, 252))
    p.pen((298, 255.5), (302, 255.5))
    got = ducts(p)["lines"]
    assert [q["size"] for q in got] == ['6"Ø'] and long(got) == pytest.approx(93 + 100 + 93, abs=3)


def test_two_ducts_that_end_at_two_risers_side_by_side_are_not_one():
    """The kitchen's duct comes down to its riser, the bathroom's up to the riser under it: nothing is drawn between, and the two airs never meet."""
    p = Page()
    p.box(400, 200, 14, 14, cross=2)
    p.box(400, 500, 14, 14, cross=2)
    p.box(600, 337, 15, 15, cross=1)
    p.box(600, 352.5, 15, 12, cross=1)
    for a, b in (((407, 200), (600, 200)), ((600, 200), (600, 329.5)), ((600, 358.5), (600, 500)), ((407, 500), (600, 500))):
        p.pen(a, b)
    for d in p.drawings:                                   # one pen for the ducts, the risers and their slashes
        d["width"] = 1.5
    p.word("6Ø", 500, 194)
    p.word("5Ø", 500, 494)
    got = ducts(p)["lines"]
    assert sorted(q["size"] for q in got) == ['5"Ø', '6"Ø']
    assert not any(min(a[1], b[1]) < 345 < max(a[1], b[1]) for q in got for a, b in zip(q["pts"], q["pts"][1:]))
    assert long(got) == pytest.approx(193 + 129.5 + 141.5 + 193, abs=2)


def test_a_level_size_nearer_to_an_upright_duct_is_not_the_level_ducts():
    p = one_line()
    p.directed_word_boxes.append(("8X6", 588, 230, 594, 250, "ttb"))                       # some sizes of the sheet are lettered upright
    p.pen((600, 200), (600, 293))
    p.box(600, 300, 14, 14, cross=2)
    p.directed_word_boxes = [w for w in p.directed_word_boxes if w[0] != "6Ø"]
    p.box(380, 228, 8, 8, cross=2)
    p.word("6Ø", 390, 211)                                 # beside the upright duct at 400, and under the level one
    assert not any(q["size"] == '6"Ø' for q in ducts(p)["lines"])


def test_a_size_that_could_be_the_short_branchs_is_not_given_to_the_main():
    p = Page()
    p.box(200, 200, 14, 14, cross=2)
    p.box(420, 182, 12, 12, cross=2)
    p.box(700, 200, 16, 14, cross=2)
    p.pen((207, 200), (420, 200))
    p.pen((420, 200), (692, 200))
    p.pen((420, 188), (420, 200))
    p.word("5Ø", 412, 194)
    p.word("10X6", 421, 207)
    assert all(q["size"] is None for q in ducts(p)["lines"])


@pytest.mark.parametrize("what", ["dimension", "leader", "wall", "no register", "equipment", "door", "pale"])
def test_what_is_no_duct_is_never_taken(what):
    p = Page()
    if what == "dimension":
        p.pen((200, 200), (500, 200), 0.4)
        for x in (200, 500):
            p.pen((x - 3, 203), (x + 3, 197), 0.4)
        p.word("8X6", 350, 194)
    if what == "leader":
        p.note(400, 150, ["8X6", "TYP."], to=((250, 300), 0.0))
    if what == "wall":
        p.pen((200, 200), (600, 200))
        p.pen((200, 209), (600, 209))
        p.word("CORRIDOR", 400, 230)
    if what == "no register":
        p.pen((200, 200), (600, 200))
        p.word("BEDROOM", 400, 230)
    if what == "equipment":
        p.box(300, 300, 90, 30, cross=0)
        p.box(300, 300, 84, 24, cross=0)
        p.word("AC-1", 300, 300)
    if what == "door":
        p.pen((300, 300), (300, 250))
        p.line(*[(300 + 50 * math.sin(t * math.pi / 40), 300 - 50 * math.cos(t * math.pi / 40)) for t in range(21)])
    if what == "pale":                                         # the architect's plan behind it
        p.pen((207, 200), (692, 200), colour=(190, 190, 190))
        p.box(200, 200, 14, 14, cross=2, colour=(190, 190, 190))
        p.box(700, 200, 16, 14, cross=2, colour=(190, 190, 190))
        p.word("8X6", 450, 194)
    assert ducts(p)["lines"] == []
    assert ducts(p)["why"]


# ── ducts drawn with their width ────────────────────────────────────────────

def two_lines(second=True):
    """A 12 inch wide duct from one register to another, its size printed in it."""
    p = Page()
    p.duct((200, 200), (600, 200), 12)
    p.box(192, 200, 16, 18, cross=2)
    if second:
        p.box(608, 200, 16, 18, cross=2)
    p.word("12X8", 400, 200)
    return p


def test_a_duct_drawn_as_two_lines_has_its_middle_its_width_and_its_size():
    got = ducts(two_lines())
    assert [q["size"] for q in got["lines"]] == ["12x8"]
    q = got["lines"][0]
    assert q["width_pt"] == pytest.approx(18.0, abs=0.3)
    assert all(abs(y - 200) < 0.5 for _x, y in q["pts"]) and long([q]) == pytest.approx(400, abs=20)
    assert got["size_order"] == "width first"                       # it is drawn as wide as its first figure


def test_a_size_that_is_not_the_drawn_width_is_not_that_ducts():
    p = Page()
    p.duct((200, 200), (600, 200), 12)
    p.box(192, 200, 16, 18, cross=2)
    p.box(608, 200, 16, 18, cross=2)
    p.word("20X16", 400, 200)
    assert all(q["size"] is None for q in ducts(p)["lines"])


def test_two_ducts_that_cross_stay_two():
    p = two_lines()
    p.duct((400, 50), (400, 188), 6, ends=(True, False))
    p.duct((400, 212), (400, 400), 6, ends=(False, True))
    p.box(400, 42, 12, 16, cross=2)
    p.box(400, 408, 12, 16, cross=2)
    p.word("6Ø", 400, 120)
    got = ducts(p)["lines"]
    level = [q for q in got if abs(q["pts"][0][1] - q["pts"][-1][1]) < 1]
    assert {q["size"] for q in level} == {"12x8"}
    assert all(q["width_pt"] == pytest.approx(9.0, abs=0.3) for q in got if q not in level)


def test_a_size_alone_between_two_lines_of_a_wall_is_no_duct():
    p = Page()
    p.pen((200, 500), (800, 500), 0.7)
    p.pen((200, 512), (800, 512), 0.7)
    p.word("8X6", 500, 506)
    assert ducts(p)["lines"] == []


def test_the_two_lines_of_a_wall_or_a_tub_are_no_duct_even_beside_a_real_one():
    p = two_lines()
    p.pen((200, 500), (800, 500), 0.7)                                                      # a wall
    p.pen((200, 509), (800, 509), 0.7)
    p.box(300, 650, 90, 45, cross=0)                                                       # a tub
    p.box(300, 650, 80, 35, cross=0)
    got = ducts(p)["lines"]
    assert [q["size"] for q in got] == ["12x8"] and all(y < 300 for q in got for _x, y in q["pts"])


# ── the air it carries, and which figure is the width ───────────────────────

def riser(x, y, tag, *notes, w=12.0, h=12.0):
    """A duct through the slab as lib.plan_duct_marks reads one: `notes`: (way, width, depth)."""
    return {"tag": tag, "at": [x, y], "shape": "rect", "w": w, "h": h, "d": None, "service": None, "lines": [f'{a}"X{b}" {way.upper()}' for way, a, b in notes],
            "says": [{"floors": None, "way": way, "size": (a, b), "kind": "rect"} for way, a, b in notes]}


def offset(one="KE 7-80", two="KE 7-120"):
    """The sheet of `two_lines`, and a duct drawn as one thick line from the riser it comes up at to the riser it goes on in."""
    p = two_lines()
    p.word("12X8", 520, 200)
    for x in (300, 700):
        p.box(x, 400, 12, 12, cross=2)
    p.pen((306, 400), (694, 400), 1.5)
    return p, [riser(300, 400, one, ("down", 8, 6)), riser(700, 400, two, ("up", 8, 6))]


@pytest.mark.parametrize("one, two, taken", [("KE 7-80", "KE 7-120", True), ("KE 7-80", "KE 8-80", False), ("KE 7", "KE 8", False), ("KE 7", "TE 7", False)])
def test_a_line_between_two_risers_is_a_duct_when_both_are_the_same_riser_whatever_air_each_carries(one, two, taken):
    p, marks = offset(one, two)
    got = [q for q in RL.ducts(p, marks, None, K)["lines"] if q["pts"][0][1] == 400]
    assert bool(got) == taken and all(q["size"] == "8x6" for q in got)


def test_a_duct_that_runs_into_the_side_of_an_offset_is_taken():
    p, marks = offset()
    p.duct((500, 300), (500, 400), 6, ends=(True, False))
    p.box(500, 293, 10, 12, cross=2)
    got = [q for q in RL.ducts(p, marks, None, K)["lines"] if abs(q["pts"][0][0] - 500) < 1 and abs(q["pts"][-1][0] - 500) < 1]
    assert len(got) == 1 and got[0]["width_pt"] == pytest.approx(9.0, abs=0.3)


def test_two_lines_across_a_duct_are_no_duct_though_the_size_stands_in_them():
    p = two_lines()
    p.pen((394, 195), (394, 205), 0.7)                     # 8 inches apart, as the size in them says
    p.pen((406, 195), (406, 205), 0.7)
    p.word("12X8", 520, 200)
    got = ducts(p)["lines"]
    assert got and all(abs(y - 200) < 0.5 for q in got for _x, y in q["pts"])


def test_the_short_neck_into_the_lower_of_two_risers_is_read_along_the_duct_not_across_it():
    p, k = Page(), 0.92
    p.duct((200, 200), (600, 200), 16 * K / k)
    for x in (192, 608):
        p.box(x, 200, 16, 18, cross=2)
    for x in (400, 520):
        p.word("16X8", x, 200)

    def path(*pts):
        for a, b in zip(pts, pts[1:]):
            p.pen(a, b, 0.7)
    p.box(311, 508, 10, 14, cross=2)                       # up from a register, round a cut corner, and into the lower of two risers
    p.duct((311, 500), (311, 399), 5.5 * K, ends=(True, False))
    path((319.2, 393.6), (316.9, 393.6), (313.7, 396.8), (313.7, 399.1), (308.2, 399.1), (308.2, 394.6), (314.6, 388.1), (319.2, 388.1), (319.2, 393.6))
    path((324.4, 393.6), (319.2, 393.6), (319.2, 388.1), (324.4, 388.1), (324.4, 393.6))
    for x, y, r in ((327.6, 375.9, 4.35), (328.8, 391.0, 3.3)):          # each in its frame, a duct's width apart
        p.box(x, y, 2 * r, 2 * r, cross=2)
        f = r + 1.1
        path((x - f, y - f), (x + f, y - f), (x + f, y + f), (x - f, y + f), (x - f, y - f))
    got = [q for q in RL.ducts(p, D.read(p, True)["marks"], None, k)["lines"] if q["pts"][0][1] > 250]
    assert got and min(y for q in got for _x, y in q["pts"]) > 390 and long(got) == pytest.approx(120, abs=6)


def test_a_small_box_between_two_ducts_does_not_take_the_side_of_one():
    p = two_lines()
    p.duct((200, 230), (600, 230), 6, ends=(False, False))
    p.word("6X6", 300, 230)
    p.word("12X8", 520, 200)
    p.box(606, 230, 12, 11, cross=2)
    p.pen((396, 218), (396, 225.5), 0.7)
    p.pen((403, 218), (403, 225.5), 0.7)
    p.pen((396, 218), (403, 218), 0.7)
    got = ducts(p)["lines"]
    assert long(q for q in got if abs(q["pts"][0][1] - 230) < 1) == pytest.approx(400, abs=20)
    assert all(abs(y - 200) < 1 or abs(y - 230) < 1 for q in got for _x, y in q["pts"])


def test_a_duct_broken_in_two_and_drawn_with_its_middle_line_is_one_duct_and_the_gap_is_none():
    p = Page()
    p.box(192, 200, 16, 18, cross=2)
    p.box(608, 200, 16, 18, cross=2)
    p.duct((200, 200), (230, 200), 12, ends=(False, True))
    p.pen((200, 200), (230, 200), 0.7)
    p.duct((242, 200), (600, 200), 12, ends=(True, False))
    p.word("12X8", 400, 200)
    p.duct((200, 230), (600, 230), 12, ends=(False, False))
    p.box(192, 230, 16, 18, cross=2)
    p.word("12X8", 400, 230)
    got = ducts(p)["lines"]
    assert len(got) == 2 and all(abs(a[1] - b[1]) < 0.5 and q["width_pt"] == pytest.approx(18, abs=0.3) for q in got for a, b in zip(q["pts"], q["pts"][1:]))
    assert sorted(round(q["pts"][0][1]) for q in got) == [200, 230] and long(got) == pytest.approx(800, abs=30)


def test_a_branch_ends_at_the_middle_of_the_duct_it_enters_not_past_it():
    p = Page()
    p.pen((400, 100), (400, 300), 0.7)                     # a 18 inch duct that goes on 10 inches wide, flush at its right side
    p.pen((427, 100), (427, 420), 0.7)
    p.pen((400, 300), (412, 312), 0.7)
    p.pen((400, 300), (427, 300), 0.7)
    p.pen((412, 312), (427, 312), 0.7)
    p.pen((412, 312), (412, 420), 0.7)
    p.duct((300, 288), (400, 288), 10, ends=(True, False))
    p.box(413.5, 92, 27, 16, cross=2)
    p.box(419.5, 428, 15, 16, cross=2)
    p.box(292, 288, 16, 15, cross=2)
    p.word("18X12", 413, 200)
    p.word("10X10", 419, 370)
    p.word("10X10", 350, 288)
    got = ducts(p)["lines"]
    branch = [q for q in got if min(x for x, _y in q["pts"]) < 310]
    assert len(branch) == 1 and all(abs(y - 288) < 1 for _x, y in branch[0]["pts"]) and max(x for x, _y in branch[0]["pts"]) == pytest.approx(413.5, abs=1)


def test_the_neck_of_a_register_whose_duct_is_read_is_not_counted_as_missed():
    p = two_lines()
    p.word("12X8", 520, 200)
    p.pen((604, 196), (622, 196), 0.7)                     # drawn through the register, narrower than the duct
    p.pen((604, 204), (622, 204), 0.7)
    got = ducts(p)
    assert got["lines"] and got["unread"] == []


def test_the_air_is_named_only_from_the_legend():
    p = one_line()
    p.box(700, 200, 20, 18, cross=0)
    p.word("KE-1", 700, 184)
    assert {q["system"] for q in ducts(p)["lines"]} == {None}
    assert {q["system"] for q in ducts(p, {"KE": "exhaust air"})["lines"]} == {"exhaust air"}


def test_the_legend_is_read_from_its_own_rows():
    p = Page()
    p.note(100, 100, ["ABBREVIATIONS", "KE KITCHEN EXHAUST", "SA SUPPLY AIR", "OA OUTSIDE AIR", "AC AIR CONDITIONING UNIT"])
    assert RL.legend_of(p, {"KE", "SA", "OA", "AC", "TE"}) == {"KE": "exhaust air", "SA": "supply air", "OA": "outside air"}


# ── sprinkler ───────────────────────────────────────────────────────────────

def sprinklers():
    p = Page()
    p.pen((200, 300), (800, 300), 2.0)
    for x in (250, 400, 550, 700):
        p.pen((x, 300), (x, 220), 2.0)
        p.ring(x, 216, 4.0)
        p.ring(x, 216, 2.0)
    p.word('2"', 325, 294)
    p.word('1"', 408, 260)
    p.note(860, 240, ['4" SPR RISER UP/DN'], to=((800, 300), 5.0))
    p.ring(800, 300, 5.0)
    return p


def test_a_sprinkler_pipe_runs_to_its_heads_and_carries_the_size_printed_along_it():
    got = pipes(sprinklers())
    assert len(got["heads"]) == 4 and {q["system"] for q in got["lines"]} == {"sprinkler"}
    size = {q["size"] for q in got["lines"] if abs(q["pts"][0][0] - 400) < 1 and abs(q["pts"][-1][0] - 400) < 1}
    assert size == {'1"'}
    assert any(q["size"] == '2"' for q in got["lines"])
    assert all(q["size"] is None for q in got["lines"] if abs(q["pts"][0][0] - 700) < 1 and abs(q["pts"][-1][0] - 700) < 1)       # none is printed there


def test_a_valve_drawn_like_a_head_between_two_larger_ones_is_no_head():
    p = sprinklers()
    p.pen((800, 305), (800, 340), 2.0)
    p.ring(800, 346, 4.0)
    p.ring(800, 346, 2.0)
    p.ring(780, 346, 6.0)
    p.ring(820, 346, 6.0)
    assert len(pipes(p)["heads"]) == 4
    p = sprinklers()                                       # the same two beyond a real head
    p.ring(680, 200, 6.0)
    p.ring(720, 200, 6.0)
    assert len(pipes(p)["heads"]) == 4


def test_two_ducts_drawn_as_one_line_each_side_by_side_are_not_the_two_sides_of_one():
    p = Page()
    p.box(200, 220, 14, 60, cross=2)
    p.box(700, 220, 16, 60, cross=2)
    for y in (200, 240):
        p.pen((207, y), (692, y))
        p.word("6Ø", 450, y - 6)
    got = ducts(p)["lines"]
    assert sorted((q["size"], round(q["pts"][0][1])) for q in got) == [('6"Ø', 200), ('6"Ø', 240)]


def test_a_branch_drawn_on_for_a_bit_along_its_main_is_not_there_twice():
    p = sprinklers()
    p.pen((330, 300.5), (321, 300.5), 2.0)
    p.pen((330, 300.5), (330, 360), 2.0)
    p.ring(330, 364, 4.0)
    p.ring(330, 364, 2.0)
    got = pipes(p)["lines"]
    flat = sum(abs(a[0] - b[0]) for q in got for a, b in zip(q["pts"], q["pts"][1:]))
    assert flat == pytest.approx(600, abs=3) and any(max(y for _x, y in q["pts"]) > 355 for q in got)


def test_dimensions_between_the_heads_are_no_pipe():
    p = sprinklers()
    for a, b in ((250, 400), (400, 550), (550, 700)):
        p.pen((a, 180), (b, 180), 0.4)
        p.word("10'-0\"", (a + b) / 2, 174)
    assert all(y > 200 for q in pipes(p)["lines"] for _x, y in q["pts"])


def test_a_meter_on_the_water_service_is_no_head():
    p = sprinklers()
    p.pen((200, 600), (500, 600), 2.0)
    p.ring(350, 600, 4.0)
    p.ring(350, 600, 2.0)
    got = pipes(p)
    assert len(got["heads"]) == 4 and all(y < 500 for q in got["lines"] for _x, y in q["pts"])


def test_round_columns_without_a_pipe_are_no_sprinkler_plan():
    p = Page()
    for x in (250, 400, 550, 700):
        p.ring(x, 216, 4.0)
    p.pen((200, 300), (800, 300), 2.0)
    got = pipes(p)
    assert got["lines"] == [] and "could not be told" in got["why"]


# ── what is stored ──────────────────────────────────────────────────────────

SCALE, REG = {"a5": 1.5}, {"usable": True, "rms_in": 0.2, "scale": 1.0, "dx": 10.0, "dy": -5.0}


def sheet(pid="m5", floors=("5",), trade="mechanical", **k):
    return {"page_id": pid, "sheet": "M-105", "title": "5TH FLOOR", "trade": trade, "floors": list(floors), "regs": {"a5": dict(REG)}, "why_not": None, "file_name": "m.pdf", **k}


def stored(sh, got, **k):
    return RL.rows("filed", [sh], {} if got is None else {sh["page_id"]: got}, {f: "a5" for f in sh["floors"]}, SCALE, lambda s, a: lambda p: True, **k)


def test_a_row_is_on_the_architects_page_and_a_typical_sheet_names_each_floor():
    got = RL.of_sheet(one_line(), None, True, [], K)
    row, = stored(sheet(floors=("5", "6", "7")), got)
    assert (row["record_type"], row["track"], row["trade"], row["frame"], row["arch_page_id"]) == ("model3d_lines", "filed", "mechanical", "arch_page_pt", "a5")
    assert row["levels"] == ["FLOOR_5", "FLOOR_6", "FLOOR_7"] and row["level"] == "FLOOR_5" and row["why_none"] is None
    from lib.plan_stacks import to_arch
    want = {tuple(round(v, 2) for v in to_arch(x, y, REG)) for q in got["lines"] for x, y in q["pts"]}
    assert {tuple(p) for q in row["lines"] for p in q["pts"]} == want
    assert row["registration"]["usable"] and row["registration"]["rms_in"] == 0.2
    a, b, c, d, e, f = row["registration"]["matrix"]       # who shows the row can check the line-up it was placed with
    assert {(round(a * x + c * y + e, 2), round(b * x + d * y + f, 2)) for q in got["lines"] for x, y in q["pts"]} == want


def test_an_offset_that_a_typical_plan_notes_for_one_floor_stands_on_that_floor_only():
    p = one_line()
    p.box(550, 340, 16, 14, cross=1)
    p.pen((550, 332), (550, 200))
    p.note(600, 380, ["7FL 10X8 UP"], to=((550, 340), 9.0))
    rows = stored(sheet(floors=("5", "6", "7")), RL.of_sheet(p, None, True, D.read(p, True)["marks"], K))
    from lib.plan_stacks import to_arch
    x = to_arch(550, 300, REG)[0]
    at = lambda r: [q for q in r["lines"] if abs(q["pts"][0][0] - x) < 1 and abs(q["pts"][-1][0] - x) < 1]          # noqa: E731
    assert [(r["levels"], len(at(r))) for r in rows] == [(["FLOOR_5", "FLOOR_6", "FLOOR_7"], 0), (["FLOOR_7"], 1)]
    assert all("floors" not in q for r in rows for q in r["lines"])


def test_a_riser_noted_with_its_size_at_other_floors_does_not_take_its_duct_off_the_floors_of_the_plan():
    """"3FL 8X8 DN 10X8 UP, 4FL 10X10 UP" on the plan of floors 2 and 3 is the riser on its way up, and no word of the duct that enters it."""
    p = one_line()
    p.box(550, 340, 16, 14, cross=1)
    p.pen((550, 332), (550, 200))
    p.note(600, 380, ["3FL 8X8 DN 10X8 UP", "4FL 10X10 UP"], to=((550, 340), 9.0))
    got = RL.of_sheet(p, None, True, D.read(p, True)["marks"], K)
    assert any(q.get("floors") for q in got["lines"])
    row, = stored(sheet(floors=("2", "3")), got)
    assert row["levels"] == ["FLOOR_2", "FLOOR_3"] and len(row["lines"]) == len(got["lines"])


@pytest.mark.parametrize("change, said", [({"regs": {}}, "architect"), ({"regs": {"a5": {"usable": False, "refused": "it is drawn turned"}}}, "turned"), ({"why_not": "it draws 3 plans on one sheet"}, "3 plans")])
def test_a_sheet_that_is_not_lined_up_gives_no_line_and_says_why(change, said):
    row, = stored(sheet(**change), RL.of_sheet(one_line(), None, True, [], K))
    assert row["lines"] == [] and said in row["why_none"]


def test_a_sheet_whose_reading_fails_says_so_and_keeps_what_it_had():
    class Broken:
        drawings = [{"items": [("l", None, None)], "rect": None}]
        directed_word_boxes = []
    got = RL.of_sheet(Broken(), None, True, [], K)
    assert got["failed"] and got["lines"] == []
    row, = stored(sheet(), got)
    assert row["not_read"] and row["why_none"]
    had = dict(stored(sheet(), RL.of_sheet(one_line(), None, True, [], K))[0], _id=1)
    assert [len(r["lines"]) for r in RL.kept([row], [had], ["m5"])] == [len(had["lines"])]
    assert RL.kept([row], [had], ["another page"]) == [row]                                 # the sheet was taken out of the set
    assert RL.kept([row], [], ["m5"]) == [row]


def test_a_failed_step_keeps_every_row_of_the_sheets_still_in_the_set():
    had = [dict(stored(sheet(p), None)[0], not_read=False, _id=p) for p in ("m5", "gone")]
    out = RL.kept([], had, ["m5"], failed=True)
    assert [r["page_id"] for r in out] == ["m5"] and "_id" not in out[0]
    assert RL.kept([], had, ["m5"]) == []                                                   # a good reading without the sheet replaces them


def test_one_pipe_on_two_sheets_of_a_floor_is_stored_once():
    got = RL.of_sheet(one_line(), None, True, [], K)
    a, b = sheet("m5"), sheet("m5b")
    out = RL.rows("filed", [a, b], {"m5": got, "m5b": got}, {"5": "a5"}, SCALE, lambda s, p: lambda q: True)
    assert sum(len(r["lines"]) for r in out) == len(got["lines"])
    assert [r["why_none"] for r in out if not r["lines"]] == ["its lines are drawn on another sheet of the same floor, and are shown from there"]


def test_an_electrical_and_a_lighting_plan_each_say_what_they_are():
    pages = [{"page_id": "e1", "sheet_number": "E-101", "sheet_title": "1ST FLOOR ELECTRICAL PLAN"}, {"page_id": "e2", "sheet_number": "E-100.00", "sheet_title": "LIGHTING PLAN"},
             {"page_id": "a3", "sheet_number": "A.3.2", "sheet_title": "FOURTH FLOOR REFLECTED CEILING PLAN AND LIGHTING PLAN"}, {"page_id": "x", "sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN"},
             {"page_id": "y", "sheet_number": "E-200", "sheet_title": "LIGHTING SCHEDULE"}, {"page_id": "z", "sheet_number": "EN-1", "sheet_title": "ENERGY ANALYSIS"}]
    out = {r["page_id"]: r for r in RL.other_rows([("filed", pages)], [])}
    assert set(out) == {"e1", "e2", "a3"} and all(r["trade"] == "electrical" and r["lines"] == [] for r in out.values())
    assert out["e1"]["why_none"] == "the app does not read electrical plans yet" and out["e1"]["levels"] == ["FLOOR_1"]
    assert out["e2"]["why_none"] == out["a3"]["why_none"] == "this is a lighting plan: it shows lights and switches, not where the electric runs"
    assert out["a3"]["levels"] == ["FLOOR_4"]


def test_no_clash_no_take_off_and_no_sleeve_reads_these_lines():
    """Only the pass step that stores them, the step that has the sheets open, the reader's own second file, and the 3D model may name the reader or its rows."""
    may = {"plan_run_lines.py", "plan_run_plans.py", "plan_sleeve_store.py", "plan_sleeve_ducts.py"}
    for f in sorted((BACKEND / "lib").glob("*.py")):
        if f.name in may or f.name.startswith("plan_model3d"):
            continue
        assert not re.search(r"plan_run_lines|plan_run_plans|model3d_lines", f.read_text(encoding="utf-8")), f.name
    # and the step that has the sheets open keeps nothing of them in the sleeve drawing
    store = (BACKEND / "lib" / "plan_sleeve_store.py").read_text(encoding="utf-8")
    assert "pack(lines)" not in store and 'held["runs"]' not in store
