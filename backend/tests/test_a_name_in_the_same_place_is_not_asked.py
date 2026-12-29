"""A figure with no name of its own, in a place the drawing closes off, where one name is printed: nobody is asked what it says.

"15 SF" stands in each of three numbered bicycle spaces and "BICYCLE PARKING" once across them. Every sheet here is made up in
code: lines, words, any size of print. What is not proven is still asked, with the printed names first.
Run alone: python -m pytest tests/test_a_name_in_the_same_place_is_not_asked.py"""
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import plan_areas as A  # noqa: E402
from lib import plan_room_questions as rq  # noqa: E402

WHY = "the rooms on this plan were not outlined"


def text(t, cx, y, h):
    ws = t.split()
    x = cx - (sum(0.6 * h * len(w) for w in ws) + 0.3 * h * (len(ws) - 1)) / 2
    out = []
    for w in ws:
        out.append((w, x, y, x + 0.6 * h * len(w), y + h, "ltr"))
        x += 0.6 * h * len(w) + 0.3 * h
    return out


def path(*pts, colour=(0, 0, 0)):
    return {"items": [("l", a, b) for a, b in zip(pts, pts[1:])], "colour": colour, "filled": False, "width": 0.5,
            "rect": (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))}


def box(x0, y0, x1, y1, **kw):
    return path((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0), **kw)


class Page:
    def __init__(self, words, drawings=()):
        self.directed_word_boxes, self.drawings = words, list(drawings)


#: the set's other rooms, far away: a bedroom and a lobby
def rooms(h=9.0):
    return text("BEDROOM", 2000, 2000, h) + text("120 SF", 2000, 2000 + 1.2 * h, h) + text("LOBBY", 2300, 2000, h) + text("310 SF", 2300, 2000 + 1.2 * h, h)


def bays(name="BICYCLE PARKING", h=9.0, n=3, fig="15 SF", closed=True):
    w, x, y = 8 * h, 400.0, 400.0
    ws = [t for i in range(n) for t in text(fig, x + (i + 0.5) * w, y + 1.5 * h, h) + text(str(i + 1), x + (i + 0.5) * w, y + 4 * h, 1.6 * h)]
    ws += text(name, x + n * w / 2, y + 7 * h, 1.4 * h) if name else []
    lines = [path((x + i * w, y), (x + i * w, y + 11 * h)) for i in range(n + 1)] + [path((x, y), (x + n * w, y))]
    return ws, lines + ([path((x, y + 11 * h), (x + n * w, y + 11 * h))] if closed else [])


def read(ws, lines):
    return A.area_rows(A.stated_only(Page(ws + rooms(), lines), WHY),
                       {"file_id": "f", "file_hash": "h", "page_number": 1, "page_id": "1", "sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN"}, track="filed")


def figs(rows, sf):
    return [(A.stated_kind(r), r["payload"]["name"]) for r in rows if r["payload"]["printed_sf"] == sf]


def asked(rows):
    us = rq.asked(rows, {})["units"]
    return [[c["value"] for c in rq.person_question(u, {}, 1, 1)["choices"]] for u in us]


@pytest.mark.parametrize("name", ["BICYCLE PARKING", "PARKING", "BIKE PARKING AREA", "REAR YARD", "PLANTING AREA", "LOADING BERTH"])
@pytest.mark.parametrize("seed", range(4))
def test_one_space_that_is_no_room_is_listed_with_its_reason_and_not_asked(name, seed):
    r = random.Random(f"{name}{seed}")
    rows = read(*bays(name, r.uniform(5, 12), r.choice([1, 3, 5])))          # (the name's print does not reach the outer ones)
    got = figs(rows, 15.0)
    assert got and set(got) == {("not_room", name)}
    assert asked(rows) == []
    said = next(A.stated_text(x)["sentence"] for x in rows if x["payload"]["printed_sf"] == 15.0)
    assert f'"{name}", which is no room' in said


def test_a_name_in_two_lines_is_one_name():
    ws, lines = bays("", n=1)
    rows = read(ws + text("BICYCLE", 436, 455, 9) + text("PARKING", 436, 466, 9), lines)
    assert figs(rows, 15.0) == [("not_room", "BICYCLE PARKING")]


@pytest.mark.parametrize("name", ["STORAGE", "BEDROOM", "LAUNDRY", "BICYCLE ROOM", "RECREATION AREA"])
def test_a_rooms_name_is_never_given_to_a_figure_only_offered_first(name):
    """The figure may be a closet's that prints no name: a guess never beats a tag, however closed the place."""
    rows = read(*bays(name, n=1, fig="64 SF"))
    assert figs(rows, 64.0) == [("unread", "(no room name read)")] and [c[0] for c in asked(rows)] == [name]


def nook(name, gap):
    """A place 200 x 160 with `name` in it, and in its corner a closet that prints only its area; `gap`: the closet's open doorway."""
    ws = text(name, 280, 330, 9) + text("12 SF", 365, 222, 9)
    return ws, [box(200, 200, 400, 360), path((330, 200), (330, 250))] + (
        [path((330, 250), (365 - gap / 2, 250)), path((365 + gap / 2, 250), (400, 250))] if gap else [path((330, 250), (400, 250))])


@pytest.mark.parametrize("gap", [0, 14, 25, 40])
@pytest.mark.parametrize("name", ["BEDROOM", "BICYCLE PARKING", "REAR YARD"])
def test_a_closet_that_opens_into_a_named_place_is_not_that_place(name, gap):
    rows = read(*nook(name, gap))
    assert figs(rows, 12.0) == [("unread", "(no room name read)")] and len(asked(rows)) == 1
    if gap:                                             # (closed off, the closet has nothing to do with the name)
        assert asked(rows)[0][0] == name


def test_a_closet_of_the_same_figure_beside_the_row_is_not_one_of_the_spaces():
    ws, lines = bays(n=3)
    shut = [box(616, 380, 680, 440)]                    # beside the last space, in line with its figure, of another size
    rows = read(ws + text("15 SF", 648, 413.5, 9), lines + shut)
    assert sorted(figs(rows, 15.0)) == [("not_room", "BICYCLE PARKING")] * 3 + [("unread", "(no room name read)")]


def test_another_figure_in_the_row_is_not_taken_for_one_of_the_spaces():
    ws, lines = bays(n=5)
    ws = [("22",) + w[1:] if w[0] == "15" and w[1] < 436 else w for w in ws]
    rows = read(ws, lines)
    assert figs(rows, 22.0)[0][0] == "unread" and set(figs(rows, 15.0)) == {("not_room", "BICYCLE PARKING")}


def test_two_figures_under_one_rooms_name_are_asked_with_it_first():
    ws, lines = bays("STORAGE", n=1, fig="64 SF")
    rows = read(ws + text("22 SF", 436, 484, 9), lines)
    assert figs(rows, 64.0)[0][0] == "unread" and [c[0] for c in asked(rows)] == ["STORAGE"]


def test_two_names_in_the_place_are_both_offered_first():
    ws, lines = bays("STORAGE", n=1, fig="64 SF")
    rows = read(ws + text("LAUNDRY", 436, 484, 9), lines)
    assert figs(rows, 64.0)[0][0] == "unread"
    assert [set(c[:2]) for c in asked(rows)] == [{"STORAGE", "LAUNDRY"}]


def test_a_place_that_is_not_closed_is_asked_with_the_printed_name_first():
    rows = read(*bays(closed=False))
    assert {k for k, _n in figs(rows, 15.0)} == {"unread"}
    assert [c[0] for c in asked(rows)] == ["BICYCLE PARKING"]


def test_a_name_behind_a_wall_is_not_this_places():
    ws, lines = bays("", n=1)
    rows = read(ws + text("BICYCLE PARKING", 560, 440, 9), lines + [box(500, 400, 640, 499)])
    assert {k for k, _n in figs(rows, 15.0)} == {"unread"}


@pytest.mark.parametrize("other", ["TENANT STORAGE", "PROVIDE BIKE RACK"])
def test_a_line_that_may_be_another_name_proves_nothing(other):
    ws, lines = bays()
    rows = read(ws + text(other, 508, 484, 6), lines)
    assert "unread" in {k for k, _n in figs(rows, 15.0)}


def dimension(x0, x1, y, t, h=9.0, ticks=True):
    lines = [path((x0, y), (x1, y))] + [path((x - 4, y + 4), (x + 4, y - 4)) for x in ((x0 + 20, x1 - 20) if ticks else ())]
    return text(t, (x0 + x1) / 2, y - 1.4 * h, h), lines


def test_a_dimension_line_between_the_figure_and_the_name_closes_nothing_off():
    """The line runs across all three spaces and through the walls: the figures are under the name all the same."""
    ws, lines = bays()
    dw, dl = dimension(380, 640, 455, "9'-0\"")
    assert figs(read(ws + dw, lines + dl), 15.0) == [("not_room", "BICYCLE PARKING")] * 3
    # with no ticks nothing shows that it is one: it may be a wall
    _w, bare = dimension(380, 640, 455, "9'-0\"", ticks=False)
    assert {k for k, _n in figs(read(ws + dw, lines + bare), 15.0)} == {"unread"}


def test_a_name_across_a_dimension_line_is_another_name_of_the_place():
    ws, lines = bays("STORAGE", n=1, fig="64 SF")
    dw, dl = dimension(380, 492, 476, "8'-0\"", h=5)
    rows = read(ws + dw + text("LAUNDRY", 436, 484, 9), lines + dl)
    assert figs(rows, 64.0)[0][0] == "unread" and {"STORAGE", "LAUNDRY"} == set(asked(rows)[0][:2])


def test_a_line_drawn_in_white_closes_nothing():
    ws, lines = bays(closed=False)
    assert {k for k, _n in figs(read(ws, lines + [path((400, 499), (616, 499), colour=(255, 255, 255))]), 15.0)} == {"unread"}


def test_picking_a_space_that_is_no_room_counts_nothing():
    from datetime import datetime, timezone
    rows = read(*bays(closed=False))
    u = rq.asked(rows, {})["units"][0]
    a = dict(rq.make_answer("p", "c", u, "yes", choice="BICYCLE PARKING", user_id="1", name="Ann Lee", role="pm", now=datetime(2026, 12, 28, tzinfo=timezone.utc)), rev=1)
    new = rq.apply(rows, {u["id"]: a})
    assert set(figs(new, 15.0)) == {("not_room", "BICYCLE PARKING")}


def test_a_figure_with_its_own_name_is_read_as_before():
    ws, lines = bays("", n=1)
    rows = read([w for w in ws if w[0] not in ("15", "SF")] + text("CLOSET", 436, 412, 9) + text("15 SF", 436, 423, 9), lines)
    assert figs(rows, 15.0) == [("plan", "CLOSET")]
