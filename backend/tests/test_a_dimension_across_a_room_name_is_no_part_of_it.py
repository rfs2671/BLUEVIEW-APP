"""A dimension line runs through the room, so its figure often lands on the room's name. The name is still the name.

One plan left 13 printed rooms out of its areas ("the label runs into a printed dimension"): stairs, refuse rooms, a
bicycle room, each a whole word with a dimension over or beside it. Every label here is generated: any room, figure, size of
print and place. A name that may have lost a word is still not read.
Run alone: python -m pytest tests/test_a_dimension_across_a_room_name_is_no_part_of_it.py"""
import os
import random
import sys

import pytest

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from lib import plan_areas as A  # noqa: E402

NAMES = ["STAIRS", "KITCHENETTE", "REFUSE RM", "BICYCLE ROOM", "BATHROOM", "BEDROOM #2", "LIVING ROOM", "KITCHEN / DINING", "STORAGE",
         "ELEV LOBBY", "LAUNDRY"]
DIMS = ["11'-11\"", "20'-3\"", "24\" x 84\"", "6\"", "2' - 6\"", "17'-4\""]


def line(text, x, y, h, dy=0.0):
    out = []
    for w in text.split():
        wd = 0.6 * h * len(w)
        out.append((w, x, y + dy, x + wd, y + dy + h, "ltr"))
        x += wd + 0.28 * h
    return out


def mid(ws):
    return (ws[0][1] + ws[-1][3]) / 2


def label(name, fig, x, y, h):
    top = line(name, x, y, h)
    low = line(fig, 0, y + 1.2 * h, h)
    dx = mid(top) - mid(low)
    return top, [(w[0], w[1] + dx, w[2], w[3] + dx, w[4], w[5]) for w in low]


class Page:
    def __init__(self, ws):
        self.directed_word_boxes = ws


def read(ws):
    out = []
    for r in A.stated_only(Page(ws), "the rooms on this plan were not outlined"):
        k = A.stated_kind({"status": r["status"], "payload": dict(r, printed_sf=r["printed"], computed_sf=None)})
        out.append((k, r["name"], r["printed"]))
    return out


@pytest.mark.parametrize("unit", ["SF", " SF", " SQ. FT."])
@pytest.mark.parametrize("seed", range(30))
def test_a_dimension_over_or_beside_a_whole_name_is_told_apart(seed, unit):
    r = random.Random(seed)
    h, name, fig = r.uniform(5, 13), NAMES[seed % len(NAMES)], r.randint(12, 900)
    top, low = label(name, f"{fig}{unit}", r.uniform(200, 900), r.uniform(200, 900), h)
    dim = line(r.choice(DIMS), 0, top[0][2], h, r.choice([-1, 1]) * r.uniform(0.2, 0.45) * h)
    # it ends over the name's first letters, or begins at its last ones
    at = top[0][1] + r.uniform(-0.8, 0.8) * h - dim[-1][3] if r.random() < 0.5 else top[-1][3] - r.uniform(-0.8, 0.8) * h - dim[0][1]
    dim = [(w[0], w[1] + at, w[2], w[3] + at, w[4], w[5]) for w in dim]
    assert read(top + low + dim) == [("plan", name, float(fig))]


@pytest.mark.parametrize("dim", DIMS)
def test_a_dimension_printed_right_over_the_name_on_its_own_baseline(dim):
    top, low = label("STAIRS", "53SF", 400, 400, 9.5)
    over = line(dim, top[0][1] + 1, 400, 9.5)
    assert read(top + low + over) == [("plan", "STAIRS", 53.0)]


@pytest.mark.parametrize("line_, why", [
    ("CLOSET 4'-2\"", "one line of print: the figure is the name's own"),
    ("MASTER 12'-0\" BEDROOM", "a word outside the lists"),
    ("SHARED STAIRS 9'-0\"", "a word outside the lists"),
])
def test_a_line_that_cannot_be_told_apart_is_still_not_read(line_, why):
    top, low = label(line_, "53SF", 400, 400, 9.5)
    got = read(top + low)
    assert [k for k, _n, _v in got] == ["unread"], (why, got)


def test_a_dimension_that_only_touches_the_name_is_not_told_apart():
    """One line, one size, and the first letter a hair over the name's last one: it may be the name's own ("ROOM 5'-8\"")."""
    top, low = label("REFUSE ROOM", "53SF", 400, 400, 9.5)
    for gap in (-1.0, 0.0, 2.5, 5.0):
        dim = line("5'-8\"", top[-1][3] + gap, 400, 9.5)
        assert [k for k, _n, _v in read(top + low + dim)] == ["unread"], gap


def test_a_word_the_lists_do_not_hold_is_never_dropped_from_the_name():
    top, low = label("TENANT STORAGE", "53SF", 400, 400, 9.5)
    dim = line("8'-0\"", top[-1][3] - 3, 400, 9.5, -3)
    assert [k for k, _n, _v in read(top + low + dim)] == ["unread"]


@pytest.mark.parametrize("name", ["INDOOR RECREATION AREA", "OUTDOOR RECREATION AREA", "WAITING AREA", "LAUNDRY AREA", "SEATING AREA"])
def test_a_space_is_read_the_same_whether_its_figure_is_one_word_or_two(name):
    for fig in ("785SF", "785 SF"):
        top, low = label(name, fig, 400, 400, 9.5)
        assert read(top + low) == [("plan", name, 785.0)], fig


@pytest.mark.parametrize("name", ["FLOOR AREA", "LOT AREA", "WINDOW AREA", "OCCUPANT LOAD AREA", "RECREATION AREA REQUIRED", "ZONING AREA"])
def test_an_area_that_is_no_space_is_not_one(name):
    for fig in ("785SF", "785 SF"):
        top, low = label(name, fig, 400, 400, 9.5)
        assert all(k != "plan" for k, _n, _v in read(top + low)), fig


def test_the_two_figures_of_a_calculation_under_a_space_are_no_rooms():
    top, low = label("RECREATION AREA", "1064SF X 9.5% = 101SF", 400, 400, 9.5)
    assert all(k != "plan" for k, _n, _v in read(top + low))
