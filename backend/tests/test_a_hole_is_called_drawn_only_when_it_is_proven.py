"""A missing hole is the worst mistake of a sleeve drawing. On made-up plans of many shapes: a duct is called drawn already only when both plans print its tag, or when
it stands at the same place among the other ducts; and a note that says UP, DN or THRU is read over all its lines and listed when it is not understood."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_duct_and_riser_holes as U  # noqa: E402
from lib import plan_duct_marks as D  # noqa: E402

PPI = U.PPI
ROW = {"KE 1": (100, 60, "16X10", 16, 10), "TE 1": (120, 60, "10X10", 10, 10), "SA 1": (300, 160, "12X12", 12, 12), "KE 2": (500, 60, "16X10", 16, 10), "TE 2": (480, 60, "10X10", 10, 10)}


def plan(f, names, way, tags, move=(0.0, 0.0), ok=True, **k):
    """A mechanical plan of the named ducts, drawn `move` inches aside on its paper. `tags`: how each name is printed."""
    ms = [U.mark(x + move[0], y + move[1], f"{s} {way}", w, h, tag=tags(n)) for n in names for x, y, s, w, h in [ROW[n]]]
    return U.sheet(f, ms, ok=ok, dx=0.0 if not ok else move[0] * PPI, dy=0.0 if not ok else move[1] * PPI, **k)


def told(d):
    """{(the place of the note on its sheet, in inches): (settled, reason)} of a floor's list."""
    return {(round(n["at_sheet_pt"][0] / PPI), round(n["at_sheet_pt"][1] / PPI)): (n["settled"], n["reason"]) for n in d["duct_info"]["not_placed"]}


def hole(d, x, y):
    return next(r["no"] for r in d["ducts"] if abs(r["at_pt"][0] - x * PPI) < 2 and abs(r["at_pt"][1] - y * PPI) < 2)


whole, letters, none = (lambda n: n), (lambda n: n.split()[0]), (lambda n: None)


@pytest.mark.parametrize("tags", [whole, letters, none])
@pytest.mark.parametrize("move", [(0, 0), (4, 13), (-90, 35)])
def test_another_duct_of_the_same_size_does_not_hide_the_missing_one(tags, move):
    """The plan below draws TE 1 and not TE 2, the plan of this floor TE 2 and not TE 1, and the one cannot be laid on the other: TE 1 has no hole."""
    d = U.floors([plan("1", ["KE 1", "KE 2", "SA 1", "TE 1"], "UP", tags, move, ok=False), plan("2", ["KE 1", "KE 2", "SA 1", "TE 2"], "DN", tags)])["2"]
    assert len(d["ducts"]) == 4 and d["duct_info"]["counts"]["not_placed"] == 1
    at = {n: told(d)[(ROW[n][0] + move[0], ROW[n][1] + move[1])] for n in ("KE 1", "KE 2", "SA 1", "TE 1")}
    assert not at["TE 1"][0] and "10X10 UP" in at["TE 1"][1] and "M-101" in at["TE 1"][1] and "drawn already" not in at["TE 1"][1]
    for n in ("KE 1", "KE 2", "SA 1"):
        assert at[n][0] and f"drawn already, {hole(d, *ROW[n][:2])}:" in at[n][1]                          # each names its own hole, not all of its size


@pytest.mark.parametrize("tags", [whole, letters, none])
@pytest.mark.parametrize("low, up", [(False, True), (True, False)])
def test_the_same_ducts_on_both_plans_are_all_drawn_already(tags, low, up):
    d = U.floors([plan("1", ROW, "UP", tags, (0 if low else 7, 0), ok=low), plan("2", ROW, "DN", tags, (0 if up else 7, 0), ok=up)])["2"]
    assert len(d["ducts"]) == 5 and not U.reasons(d) and len(U.reasons(d, True)) == 5
    for n, (x, y, *_r) in ROW.items():
        assert f"drawn already, {hole(d, x, y)}:" in told(d)[(x + 7, y)][1]


def test_one_duct_without_a_tag_and_with_no_other_beside_it_is_listed():
    d = U.floors([plan("1", ["SA 1"], "UP", none, ok=False), plan("2", ["SA 1"], "DN", none)])["2"]
    (ok, why), = told(d).values()
    assert not ok and "of the same size is drawn, D-1," in why and "a hole may be missing" in why


@pytest.mark.parametrize("a, b, same", [("KE 1", "KE 1", True), ("KE 1-160", "KE 1-240", True), ("KE 1", "KE 2", False), ("KE", "KE", False), ("KE ?", "KE ?", False), ("KE 1", None, False), ("KE 1", "TE 1", False)])
def test_one_tag_with_its_number_on_both_plans_is_one_duct(a, b, same):
    d = U.floors([plan("1", ["SA 1"], "UP", lambda n: a, ok=False), plan("2", ["SA 1"], "DN", lambda n: b)])["2"]
    (ok, why), = told(d).values()
    assert ok == same and ("prints the same tag" in why) == same


def test_a_tag_that_stands_at_two_ducts_does_not_say_which():
    """KE 8 at two ducts of one size: each plan draws another of them, and neither place is known from the other sheet."""
    d = U.floors([plan("1", ["KE 1"], "UP", lambda n: "KE 8", ok=False), plan("2", ["KE 2", "SA 1"], "DN", lambda n: "KE 8")])["2"]
    assert not next(iter(told(d).values()))[0]


def test_a_row_of_like_ducts_is_not_matched_one_place_along():
    """Five alike at one distance; the notes of the first three are read below and of the last three here, while both sheets draw all five."""
    five = [(100 + 80 * k, 60, 12, 12) for k in range(5)]
    ms = lambda ks, way: [U.mark(five[k][0], 60, f"12X12 {way}", 12, 12) for k in ks]
    d = U.floors([U.sheet("1", ms((0, 1, 2), "UP"), ok=False, boxes=five), U.sheet("2", ms((2, 3, 4), "DN"), boxes=five)])["2"]
    assert len(d["ducts"]) == 3 and len(U.reasons(d)) == 3 and not U.reasons(d, True)


def test_a_note_whose_leader_was_lost_is_the_duct_of_its_tag_where_its_own_plan_draws_one():
    lost = dict(U.mark(150, 90, "10X8 UP / 8X8 DN", 8, 8, tag="KE 8-200"), why="its leader ends between two marks")
    low = U.sheet("1", [U.mark(100, 60, "8X8 UP", 8, 8, tag="KE 8-160"), U.mark(400, 60, "8X8 UP", 8, 8, tag="KE 8-160")])
    here = [U.mark(400, 60, "10X8 UP / 8X8 DN", 10, 8, tag="KE 8-200")]
    d = U.floors([low, U.sheet("2", here, lost=[lost], boxes=[(100, 60, 10, 8), (400, 60, 10, 8)])])["2"]
    assert len(d["ducts"]) == 2 and not U.reasons(d) and any(f"drawn already, {hole(d, 100, 60)}:" in t for t in U.reasons(d, True))


@pytest.mark.parametrize("seed", range(30))
def test_on_random_plans_no_duct_is_ever_called_the_hole_of_another(seed):
    """Two plans of one set of ducts, each with some notes that were not read: whatever is called drawn is drawn at that very place, and every other is listed."""
    r = random.Random(seed)
    spots = [(60 + 40 * i + r.randrange(-9, 9), 40 + 50 * j + r.randrange(-9, 9)) for i in range(12) for j in range(4)]
    ducts = [(*p, *r.choice([(12, 12), (16, 10), (10, 8)])) for p in r.sample(spots, r.randrange(3, 10))]
    tag = r.choice([lambda k: None, lambda k: f"KE {k}", lambda k: "KE", lambda k: f"KE {k // 2}"])
    low, up = [sorted(r.sample(range(len(ducts)), r.randrange(1, len(ducts) + 1))) for _ in "12"]
    move = (r.randrange(-20, 20), r.randrange(-20, 20))
    ms = lambda ks, way, m: [U.mark(ducts[k][0] + m[0], ducts[k][1] + m[1], f"{ducts[k][2]}X{ducts[k][3]} {way}", *ducts[k][2:], tag=tag(k)) for k in ks]
    d = U.floors([U.sheet("1", ms(low, "UP", move), ok=False), U.sheet("2", ms(up, "DN", (0, 0))), U.sheet("3", ms(range(len(ducts)), "UP", (0, 0)))])["2"]          # the last shows which tags two ducts share
    got = told(d)
    assert len(got) == len(low)
    for k in low:
        ok, why = got[(ducts[k][0] + move[0], ducts[k][1] + move[1])]
        if ok:
            assert k in up and f"drawn already, {hole(d, *ducts[k][:2])}:" in why, (seed, why)


# ── a note is read whole ────────────────────────────────────────────────────

def drawn(lines, trade=True, box=True, extra=()):
    pg = U.Page()
    if box:
        pg.box(300, 340, 18, 12, cross=2)
    pg.note(340, 300, lines, to=((300, 340), 7.6))
    for x, y, ls in extra:
        pg.note(x, y, ls)
    return D.read(pg, trade)


@pytest.mark.parametrize("lines, size", [(['3" EXHAUST AIR', "FROM", "GWH UP."], (3,)), (["12X8", "FROM LAUNDRY", "UP"], (12, 8)), (["UP TO", "KITCHEN HOOD", "18X12"], (18, 12)), (["12X8 EXHAUST", "SEE DETAIL 4", "THRU"], (12, 8)),
                                         (["RANGE HOOD", "EXH. DN"], None), (["BOILER FLUE THRU"], None)])
def test_a_note_that_goes_up_or_down_is_never_dropped(lines, size):
    got = drawn(lines)
    assert not got["marks"] and len(got["lost"]) == 1
    x, = got["lost"]
    assert x["lines"] == lines and x["why"] and x["ends"] == [[300, 340]]
    assert {tuple(s["size"]) if s["size"] else None for s in x["says"]} == {size}


def test_a_note_of_known_words_over_three_lines_is_a_duct():
    got = drawn(["12X8", "KITCHEN EXHAUST", "UP"])
    m, = got["marks"]
    assert not got["lost"] and [(s["way"], s["size"]) for s in m["says"]] == [("up", (12, 8))]


@pytest.mark.parametrize("lines", [["UP 16"], ["DN 16R"], ["UP"], ["STAIR A", "DN"], ["SLOPE", "DN"], ["ROOF LADDER UP"]])
def test_what_is_walked_on_is_no_duct(lines):
    assert drawn(lines, box=False) ["lost"] == [] and drawn(lines)["lost"] == []


def test_a_text_about_the_work_is_no_note_at_a_duct():
    text = ["PROVIDE FLEXIBLE CONNECTIONS BETWEEN ALL FANS AND DUCTWORK OF 12X8 AND LARGER AND LINE ALL DUCTS", "DOWN TO THE FIRST ELBOW AS THE SPECIFICATION SAYS"]
    many = [f"{k}. TEST 10X{k + 4}" if k % 2 else f"{k}. FROM THE FAN UP" for k in range(1, 12)]
    got = drawn(["12X8 UP"], extra=[(600, 300, text), (600, 500, many)])
    assert len(got["marks"]) == 1 and not got["lost"]


def test_a_note_lettered_in_strokes_with_a_gap_is_read_whole():
    """Each line is its own heap of strokes, and only the last one says a direction."""
    pg = U.Page()
    pg.ring(300, 340, 5)
    for k, t in enumerate(['3" EXHAUST A', "FROM", "GWH UP"]):
        U._stroked(pg, t, 340, 300 + 12.0 * k)
    pg.note(340, 312, [], to=((300, 340), 5.2))
    x, = D.read(pg, True)["lost"]
    assert x["lines"][0].startswith('3"') and x["lines"][-1].endswith("UP") and [(s["way"], s["size"]) for s in x["says"]] == [("up", (3,))]


def test_the_note_that_is_not_understood_is_in_the_list_of_the_slab_above():
    x, = drawn(['3" EXHAUST AIR', "FROM", "GWH UP."])["lost"]
    d = U.floors([U.sheet("1", lost=[x]), U.sheet("2", [U.mark(300, 60, "12X8 UP", 12, 8)])])
    assert any("GWH UP" in t and "M-101" in t and "goes up through this slab" in t for t in U.reasons(d["2"])) and d["2"]["duct_info"]["counts"]["not_placed"] == 1


def test_the_number_of_a_tag_is_kept():
    pg = U.Page()
    pg.box(300, 340, 18, 12, cross=2)
    pg.ring(330, 304, 8)
    U._stroked(pg, "KE", 326, 297, h=5)
    pg.line((322, 304), (338, 304))
    U._stroked(pg, "2", 328.4, 306, h=5)
    U._stroked(pg, '12"X8"UP', 344, 301)
    pg.note(324, 304, [], to=((300, 340), 7.6))
    m, = D.read(pg, True)["marks"]
    assert m["tag"] == "KE 2"


# ── told of by both plans and drawn from neither ───────────────────────────

def _split(d):
    """The list of a floor: (what the plan below sends up, what this floor's plan draws), each [(settled, reason)]."""
    ns = [(n["settled"], n["reason"]) for n in d["duct_info"]["not_placed"]]
    return [n for n in ns if "goes up through this slab" in n[1]], [n for n in ns if "goes up through this slab" not in n[1]]


@pytest.mark.parametrize("tags", [none, letters])
def test_two_that_neither_plan_could_place_are_both_listed_and_each_says_which_it_may_be(tags):
    """TE 1 below and TE 2 here, one size and no number: they may be two ducts, and as many of a size proved that they were one."""
    d = U.floors([plan("1", ["TE 1"], "UP", tags, ok=False), plan("2", ["TE 2"], "DN", tags, ok=False)])["2"]
    (low,), (here,) = _split(d)
    called = " called TE" if tags is letters else ""
    assert not low[0] and f"It may be the same duct as the 10 x 10 in one{called} that M-102 draws coming up through it" in low[1] and '"10X10 UP" on M-101' in low[1]
    assert not here[0] and f"It may be the same duct as the 10 x 10 in one{called} that M-101 sends up from the floor below" in here[1]
    assert d["duct_info"]["counts"]["not_placed"] == 2


def test_the_same_printed_tag_makes_them_one():
    d = U.floors([plan("1", ["TE 1", "KE 1"], "UP", whole, ok=False), plan("2", ["TE 1", "KE 1"], "DN", whole, ok=False)])["2"]
    low, here = _split(d)
    assert all(ok and "counted once, with the one that M-102 draws coming up through it, which is in this list: both print the tag" in t for ok, t in low) and len(low) == 2
    assert not any(ok or "may be the same" in t for ok, t in here) and d["duct_info"]["counts"]["not_placed"] == len(here) == 2


def test_a_tag_of_two_ducts_and_two_numbers_do_not():
    eight = lambda n: "KE 8"                                                                                            # noqa: E731
    d = U.floors([plan("1", ["KE 1"], "UP", eight, ok=False), plan("2", ["KE 1", "KE 2"], "DN", eight, ok=False)])["2"]
    assert d["duct_info"]["counts"]["not_placed"] == 3 and "one of the 2 ducts of 16 x 10 in called KE 8 that M-102 draws" in _split(d)[0][0][1]
    d = U.floors([plan("1", ["KE 1"], "UP", whole, ok=False), plan("2", ["KE 2"], "DN", whole, ok=False)])["2"]
    assert d["duct_info"]["counts"]["not_placed"] == 2 and not any("may be the same" in r for r in U.reasons(d))


def test_the_same_place_among_the_others_makes_them_one():
    """Four risers on both plans; this floor's plan calls the fourth a riser and says no way, so a person is asked: the one below is that one, by its place."""
    at = [(100, 60), (180, 60), (180, 200), (330, 160)]
    low = U.sheet("1", [U.mark(x + 7, y, '2" UP', d=4) for x, y in at], "sprinkler", ok=False)
    here = U.sheet("2", [U.mark(x, y, '2" DN' if k < 3 else '2" RISER', d=4) for k, (x, y) in enumerate(at)], "sprinkler")
    d = U.floors([low, here])["2"]
    got = {n["at_sheet_pt"][0]: n for n in d["duct_info"]["not_placed"] if "goes up through this slab" in n["reason"]}
    four = got[round(337 * PPI, 2)]
    assert four["settled"] and "it stands at the same place among the other risers" in four["reason"] and "counted once" in four["reason"]


def test_one_mark_on_the_sheet_of_both_floors_is_one_riser():
    m = U.mark(100, 60, '2" UP/DN', d=4)
    d = U.floors([U.sheet(["1", "2"], [m], "sprinkler", ok=False)])["2"]
    low, here = _split(d)
    assert low[0][0] and "it is one mark on SP-101, which is the sheet of both floors" in low[0][1] and d["duct_info"]["counts"]["not_placed"] == 1


def test_fuzz_the_list_and_the_holes_are_never_fewer_than_the_ducts():
    """Ducts of few sizes; each plan draws some of them, with tags or without, and may or may not lie on the architect's plan. What goes through the slab is each
    duct that one of the two plans draws: the holes and the open rows are never fewer. (They stand further apart than a riser may step aside.)"""
    rnd = random.Random(30)
    for i in range(250):
        n = rnd.randint(1, 6)
        size = [rnd.choice(((10, 10), (12, 8))) for _ in range(n)]
        at = [(80 + 190 * k + rnd.randint(-20, 20), 60 + 40 * rnd.randint(0, 3)) for k in range(n)]
        tags = rnd.choice((lambda k: f"KE {k}", lambda k: "KE", lambda k: None, lambda k: f"KE {k}" if k % 2 else None))
        low, here = [[k for k in range(n) if rnd.random() < .7] for _ in range(2)]
        make = lambda f, ks, way, ok: U.sheet(f, [U.mark(*at[k], f"{size[k][0]}X{size[k][1]} {way}", *size[k], tag=tags(k)) for k in ks], ok=ok)      # noqa: E731
        d = U.floors([make("1", low, "UP", rnd.random() < .4), make("2", here, "DN", rnd.random() < .3)])["2"]
        assert len(d["ducts"]) + d["duct_info"]["counts"]["not_placed"] >= len(set(low) | set(here)), i
