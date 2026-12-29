"""A closet belongs to the room its door opens toward, and its area is the closet's own, never that room's.

Every plan here is made up in code: walls of two lines, a leaf, the swing drawn round its hinge, words. What the door does not prove is
listed or asked as before. Run alone: python -m pytest tests/test_a_closet_belongs_to_the_room_its_door_opens_to.py"""
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import plan_areas as A  # noqa: E402
from lib import plan_closets as K  # noqa: E402
from lib import plan_room_questions as rq  # noqa: E402
from lib import plan_takeoff_plain as plain  # noqa: E402
from test_a_name_in_the_same_place_is_not_asked import Page, WHY, asked, figs, path, rooms, text  # noqa: E402

S = 1.5                                                 # points an inch: 1/4" = 1'-0"


def turned(p, k):
    """The plan turned k quarter turns round a point of the sheet (words stay upright)."""
    for _ in range(k):
        p = (1200 - p[1], p[0])
    return p


class Plan:
    """Inches from a corner; the closet's front wall runs along y = 0..4, the closet is above it (y < 0), the room below."""

    def __init__(self, turn=0):
        self.k, self.lines, self.words = turn, [], text('SCALE: 1/4" = 1\'-0"', 2000, 2300, 9)

    def at(self, x, y):
        return turned((600 + x * S, 600 + y * S), self.k)

    def line(self, *pts, **kw):
        self.lines.append(path(*[self.at(*p) for p in pts], **kw))

    def wall(self, x0, y0, x1, y1):
        self.line((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))

    def say(self, x, y, *lines, h=6.0):
        """Lines of print one under another, upright on the sheet however the plan is turned."""
        cx, cy = self.at(x, y)
        for i, t in enumerate(lines):
            self.words += text(t, cx, cy + (i - len(lines) / 2) * 1.2 * h, h)

    def leaf(self, hinge, length, deg, shut_deg, swing=True):
        """A leaf standing at `deg` from its hinge, and the swing to where it is shut."""
        a, (x, y), t = math.radians(deg), hinge, 1.75
        u, n = (math.cos(a), math.sin(a)), (-math.sin(a) * t / 2, math.cos(a) * t / 2)
        e = (x + u[0] * length, y + u[1] * length)
        self.line((x + n[0], y + n[1]), (e[0] + n[0], e[1] + n[1]), (e[0] - n[0], e[1] - n[1]), (x - n[0], y - n[1]), (x + n[0], y + n[1]))
        if swing:
            m = 18
            for i in range(m):
                p, q = (math.radians(deg + (shut_deg - deg) * j / m) for j in (i, i + 1))
                self.line((x + length * math.cos(p), y + length * math.sin(p)), (x + length * math.cos(q), y + length * math.sin(q)))


def plan(door="out", *, closet="CLOSET", fig="12 SF", room="BEDROOM 2", room_fig="150 SF", turn=0, second="", extra="", w=72.0, deep=24.0):
    p = Plan(turn)
    # the room: 72 + 24 wide each side, 110 deep; its own door is shut off by the walls here
    p.wall(-34, -(deep + 4), -30, 118), p.wall(w + 30, -(deep + 4), w + 34, 118), p.wall(-30, 114, w + 30, 118), p.wall(-30, -(deep + 4), w + 30, -deep)
    p.wall(-4, -deep, 0, 4)                             # the closet's two side walls
    if not second:
        p.wall(w, -deep, w + 4, 4)
    else:                                               # a second door, in the side wall (one: its leaf is a single line, shut by a sill)
        p.wall(w, -deep, w + 4, -deep + 2), p.wall(w, -2, w + 4, 4)
        if second == "side":
            p.leaf((w + 4, -2), deep - 4, 0, -90)
        else:
            r = deep - 4
            p.line((w, -2), (w, -2 - r)), p.line((w + 4, -2), (w + 4 + r, -2))
            for i in range(18):
                a, b = (math.radians(-5 * j) for j in (i, i + 1))
                p.line((w + 4 + r * math.cos(a), -2 + r * math.sin(a)), (w + 4 + r * math.cos(b), -2 + r * math.sin(b)))
    a, b = (w / 2 - 15, w / 2 + 15) if door in ("out", "in", "out120", "plain") else (w / 2 - 24, w / 2 + 24)
    if door == "shut":
        a = b = w / 2
    p.wall(0, 0, a, 4), p.wall(b, 0, w, 4)
    if door == "out":
        p.leaf((a, 4), 30, 90, 0)
    if door == "out120":
        p.leaf((a, 4), 30, 60, 0)
    if door == "in":
        p.leaf((a, 0), min(30, deep - 2), -90, 0) if deep > 32 else p.leaf((a, 0), 30, -40, 0)
    if door == "pair":
        p.leaf((a, 4), 24, 60, 0), p.leaf((b, 4), 24, 120, 180)
    if door == "bifold":                                # two leaves to a side, folded out into the room
        for x, s in ((a, 1), (b, -1)):
            c = (x + s * 6.0, 4 + math.sqrt(12 ** 2 - 6 ** 2))
            p.leaf((x, 4), 12, 60 if s > 0 else 120, 0, swing=False), p.leaf(c, 12, -60 if s > 0 else -120, 0, swing=False)
    if door == "slide":
        p.wall(a, 1, a + 26, 2.4), p.wall(b - 26, 2.8, b, 4.2)
    p.say(w / 2, -deep / 2, *[t for t in (closet, fig) if t])
    if extra:
        p.say(10, -deep / 2, extra)
    if room:
        p.say(w / 2, 80, room, room_fig)
    return p


def read(p):
    return A.area_rows(A.stated_only(Page(p.words + rooms(), p.lines), WHY),
                       {"file_id": "f", "file_hash": "h", "page_number": 1, "page_id": "1", "sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN"}, track="filed")


@pytest.mark.parametrize("turn", range(4))
@pytest.mark.parametrize("door", ["out", "out120", "pair"])
@pytest.mark.parametrize("name", ["CLOSET", "CL.", "WIC", "CLOSET #1"])
def test_a_named_closet_is_listed_with_the_room_its_door_opens_to(name, door, turn):
    rows = read(plan(door, closet=name, turn=turn))
    assert figs(rows, 12.0) == [("plan", "CLOSET OF BEDROOM 2")]
    assert figs(rows, 150.0) == [("plan", "BEDROOM 2")]             # the room's own area is untouched
    assert asked(rows) == []


@pytest.mark.parametrize("turn", range(4))
@pytest.mark.parametrize("door", ["out", "out120", "pair"])
def test_a_figure_with_no_name_behind_such_a_door_is_that_rooms_closet(door, turn):
    rows = read(plan(door, closet="", turn=turn))
    assert figs(rows, 12.0) == [("plan", "CLOSET OF BEDROOM 2")] and asked(rows) == []
    assert "door opens toward BEDROOM 2" in next(r for r in rows if r["payload"]["printed_sf"] == 12.0)["payload"]["why"]


@pytest.mark.parametrize("closet", ["CLOSET", ""])
@pytest.mark.parametrize("turn", range(4))
def test_folding_leaves_drawn_on_the_rooms_side_open_to_that_room(turn, closet):
    assert figs(read(plan("bifold", closet=closet, turn=turn)), 12.0) == [("plan", "CLOSET OF BEDROOM 2")]


@pytest.mark.parametrize("kw", [dict(door="in"), dict(door="slide"), dict(door="plain"), dict(door="shut"), dict(door="out", second="side"), dict(door="out", second="line", deep=30.0, fig="15 SF"),
                                dict(door="out", room=""), dict(door="out", room="BEDROOM 2", also="LIVING ROOM")], ids=str)
@pytest.mark.parametrize("closet", ["CLOSET", ""])
def test_what_the_door_does_not_prove_stays_as_it_was(kw, closet):
    kw = dict(kw)
    door, also = kw.pop("door"), kw.pop("also", "")
    p = plan(door, closet=closet, **kw)
    if also:
        p.say(10, 60, also)
    rows = read(p)
    assert figs(rows, float(kw.get("fig", "12").split()[0])) == ([("plan", "CLOSET")] if closet else [("unread", "(no room name read)")])
    assert len(asked(rows)) == (0 if closet else 1)


def test_an_unnamed_place_that_prints_what_it_is_or_is_large_or_of_another_size_is_no_closet():
    for kw in (dict(extra="HWH"), dict(extra="W/D"), dict(fig="18 SF"), dict(fig="6 SF"), dict(fig="40 SF", deep=80.0)):
        rows = read(plan("out", closet="", **kw))
        sf = float(kw.get("fig", "12 SF").split()[0])
        assert figs(rows, sf) == [("unread", "(no room name read)")], kw


def test_where_the_side_is_likely_the_question_offers_that_rooms_closet_first():
    p = plan("out", closet="", fig="18 SF")                         # the door proves the side, the drawn size not the closet
    assert asked(read(p))[0][0] == "CLOSET OF BEDROOM 2"


def test_nothing_is_counted_twice_and_the_closet_stays_in_its_own_group():
    rows = [r for r in read(plan("pair")) if A.stated_kind(r) == "plan"]
    assert sorted(r["payload"]["printed_sf"] for r in rows) == [12.0, 120.0, 150.0, 310.0]
    for room in ("BEDROOM 2", "OFFICE", "STORAGE", "LAUNDRY", "CORRIDOR"):
        assert plain.area_group(f"CLOSET OF {room}") == plain.area_group("CLOSET")


def test_one_rooms_closet_is_never_offered_as_a_name_for_another_figure():
    names = rq._names(read(plan("out")))["filed"]
    assert "CLOSET" in names and not any(" OF " in n for n in names)


def test_a_sheet_without_a_scale_or_without_lines_reads_as_it_did():
    p = plan("out", closet="")
    p.words = [w for w in p.words if w[2] < 2290]                   # (the scale note)
    assert figs(read(p), 12.0) == [("unread", "(no room name read)")]
    p = plan("out")
    p.lines = []
    assert figs(read(p), 12.0) == [("plan", "CLOSET")]


def test_a_figure_with_no_name_stays_a_question_where_the_apartment_table_lists_closets(monkeypatch):
    """The table's own CLOSET row may be this very place: naming the figure too would count its area twice."""
    was, said = K.settle, [("plan", "CLOSET OF BEDROOM 2")]
    for listed, want in ((["KITCHEN"], said), (["CLOSET", "KITCHEN"], [("unread", "(no room name read)")])):
        monkeypatch.setattr(K, "settle", lambda page, rooms, unread, _listed, listed=listed: was(page, rooms, unread, listed))
        assert figs(read(plan("out", closet="")), 12.0) == want


@pytest.mark.parametrize("kw", [dict(extra="E"), dict(extra="X"), dict(room="CORRIDOR"), dict(room="PUBLIC HALL"), dict(fig="25 SF", deep=50.0)], ids=str)
def test_a_shaft_a_place_off_a_corridor_or_one_as_deep_as_a_small_bath_is_not_called_a_closet(kw):
    sf = float(kw.get("fig", "12 SF").split()[0])
    assert figs(read(plan("out", closet="", **kw)), sf) == [("unread", "(no room name read)")]


# ---- a closet with no area printed is listed, never as a number

def listed(rows):
    return [(r["payload"]["closets"], r["payload"]["why"]) for r in rows if A.stated_kind(r) == "no_area"]


@pytest.mark.parametrize("turn", range(4))
@pytest.mark.parametrize("name", ["CLOSET", "CL.", "CL", "WIC"])
def test_a_closet_with_no_area_is_listed_with_its_room_and_no_number(name, turn):
    rows = read(plan("pair", closet=name, fig="", turn=turn))
    assert listed(rows) == [(1, "no area is printed for 1 closet on this plan (1 opens to BEDROOM 2)")]
    r = next(r for r in rows if r["payload"].get("closets"))
    assert (r["payload"]["printed_sf"], r["payload"]["computed_sf"], r["status"]) == (None, None, A.REFUSED)
    assert A.stated_text(r) == {"kind": "no_area", "figure": None, "detail": "",
                                "sentence": "No area is printed for 1 closet on this plan (1 opens to BEDROOM 2). In no total."}
    assert sorted(x["payload"]["printed_sf"] for x in rows if A.stated_kind(x) == "plan") == [120.0, 150.0, 310.0]
    assert asked(rows) == []


def test_a_closet_whose_room_the_door_does_not_say_is_listed_too():
    p = plan("pair", fig="", room="")
    assert listed(read(p)) == [(1, "no area is printed for 1 closet on this plan (for 1 the door does not say which room)")]


@pytest.mark.parametrize("kw", [dict(), dict(closet="CL."), dict(closet="")], ids=str)
def test_a_closet_with_an_area_is_not_said_to_have_none(kw):
    assert listed(read(plan("pair", **kw))) == []


def test_a_centre_line_or_a_word_in_a_schedule_is_no_closet():
    p = plan("pair", fig="", closet="")
    p.say(400, 400, "CL.")                                          # beside a line, in no place
    p.wall(700, 700, 800, 720), p.say(750, 712, "CLOSET")           # a schedule's box
    assert listed(read(p)) == []
    p = plan("pair", fig="", closet="CLOSET")
    p.wall(700, 700, 800, 720), p.say(750, 712, "CLOSET", h=4.0)
    assert [n for n, _w in listed(read(p))] == [1]
    p = plan("pair", fig="", closet="CL", w=180.0, deep=70.0)       # a centre line in a room with one door
    assert listed(read(p)) == []
