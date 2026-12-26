"""What the takeoff prints about sheets and walls it cannot place exactly. A sheet of the roof and its bulkhead is read once and
never stops the download; walls with no type hold back the numbers of the types they may be of; square feet made from a
confirmed slab are on the first page; nothing says "nothing counted" beside a number. Every record here is made up.
Run alone: python -m pytest tests/test_a_number_is_whole_or_says_what_is_missing.py"""
import random
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

BACKEND = Path(__file__).resolve().parents[1]
for p in (str(BACKEND), str(BACKEND / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from lib import plan_empty, plan_sheet_roles as roles, plan_takeoff_export as X, plan_takeoff_plain as PL  # noqa: E402
import test_takeoff_trade_sheets as TS  # noqa: E402

LEVELS = ["cellar", "basement", "mezzanine", "penthouse", "roof", "bulkhead", "elevator_bulkhead", "stair_bulkhead"] + \
         [str(n) for n in range(1, 13)]


def tags(levels, n=2, title="PROPOSED PLAN", **kw):
    return {"kind": "tags_counted_from_plans", "class": "elevator", "kind_of": "elevator door", "subject": "Elevator doors", "sheet": "A-009",
            "track": "filed", "levels": levels, "floor": title, "count": n, "counted": True, "detail": "one at each shaft",
            "record_type": "set_health", **kw}


# ── a sheet that shows the roof and its bulkhead ─────────────────────────────

def test_the_roof_and_its_bulkhead_are_one_place_counted_once():
    out = X.build([tags(["bulkhead", "roof"], title="PROPOSED ROOF/BULKHEAD FLOOR PLAN")])
    assert [(l.level, l.qty, l.minimum) for l in out.lines] == [("PROPOSED ROOF/BULKHEAD FLOOR PLAN", 2, False)]
    row = next(r for r in PL.plain(out).rows if "levator" in r.what)
    assert (row.qty, row.checked, [f for f, _v in row.floors]) == (2, True, ["Roof"])


def test_a_sheet_of_the_cellar_and_the_first_floor_is_at_least():
    out = X.build([tags(["cellar", "1"], title="CELLAR AND FIRST FLOOR PLAN")])
    assert [(l.qty, l.minimum) for l in out.lines] == [(2, True)]
    row = next(r for r in PL.plain(out).rows if "levator" in r.what)
    assert row.qty == 2 and row.minimum and "A-009" in row.minimum_why and "counted once" in row.minimum_why


def test_floors_five_six_and_seven_are_counted_on_each():
    out = X.build([tags(["5", "6", "7"], title="5TH, 6TH, 7TH FLOOR PLAN")])
    assert [(l.level, l.qty, l.minimum) for l in out.lines] == [("fifth floor", 2, False), ("sixth floor", 2, False), ("seventh floor", 2, False)]


@pytest.mark.parametrize("seed", range(60))
def test_any_levels_a_title_can_name_give_a_list(seed):
    """Whatever levels a sheet is for and whatever kind of count it holds: the list is made, and nothing is multiplied unless
    every level is a numbered floor."""
    rnd = random.Random(seed)
    levels = rnd.sample(LEVELS, rnd.randint(1, 4))
    n = rnd.randint(1, 9)
    kind = rnd.choice(["elevator", "untagged", "width", "number", "sliding"])
    h = tags(levels, n, **{"class": kind, "kind_of": "door", "subject": '36" doors', "family": "Door tags with a number", "sizes": [[1, 36.0, n]]})
    more = tags(rnd.sample(LEVELS, rnd.randint(1, 3)), 1, **{"class": "untagged", "kind_of": "door", "subject": "width not read", "sheet": "A-010",
                                                            "counted": False, "sizes": [[1, 36.0, 1]], "detail": "1 door has no tag"})
    out = X.build([h, more])
    got = [l for l in out.lines if l.sheets == "A-009" and l.qty] if hasattr(out.lines[0], "sheets") else [l for l in out.lines if l.qty]
    many = len(levels) if len(levels) > 1 and all(x.isdigit() for x in levels) else 1
    assert sum(l.qty for l in got) == n * many
    assert all(l.minimum for l in got) == (many == 1 and len(levels) > 1 and not roles.roof_and_bulkhead(levels))
    PL.html(PL.plain(out), project_name="x", generated="y")


# ── walls the drawing gives no type ──────────────────────────────────────────

def thick(row, inches):
    row["payload"]["thick_in"] = inches
    return row


def lengths(*walls, **kw):
    out = X.build([], None, None, [], light_rows=[], wall_rows=list(walls), stack_rows=[], structure_rows=[], **kw)
    return {r.what: r for r in PL.plain(out).rows}


def test_a_type_is_at_least_while_a_floor_shows_no_types():
    r = lengths(thick(TS.wall("a", "P2", 60.0), 4.9), thick(TS.wall("b", None, 300.0, status="untyped", sheet="A-102.00", page="pg2"), 4.9))
    row = r["Wall type P2 (length) (at least)"]
    assert row.qty == 60 and row.minimum and "300 ft more has no type on the drawing" in row.minimum_why
    assert r["Walls, type not shown (length)"].qty == 300


def test_a_wall_drawn_much_thicker_holds_no_partition_back():
    r = lengths(thick(TS.wall("a", "P2", 60.0), 4.9), thick(TS.wall("b", None, 300.0, status="untyped"), 12.0))
    assert r["Wall type P2 (length)"].checked


@pytest.mark.parametrize("seed", range(40))
def test_the_feet_that_may_be_of_a_type(seed):
    rnd = random.Random(seed)
    own = [rnd.choice([3.6, 4.9, 6.5, 8.0]) for _ in range(rnd.randint(1, 3))]
    loose = [(rnd.choice([0.0, 3.6, 4.9, 5.4, 6.5, 8.0, 12.0]), rnd.randint(1, 90)) for _ in range(5)]
    want = sum(lf for t, lf in loose if not t or min(abs(t - x) for x in own) <= 1.0)
    assert PL.may_be_of(own, loose) == want
    assert PL.may_be_of([], loose) == sum(lf for _t, lf in loose)          # a type whose thickness was not read
    assert PL.may_be_of(own, []) == 0


# ── square feet from a slab a person confirmed ───────────────────────────────

def sf(level, qty, item="Wall type 2", basis="Framing wall area (full height)", note="height picked by Ann Lee, 9'-4\""):
    return NS(trade="Walls", basis=basis, track="Filed set (filed)", item=item, unit="SF", qty=qty, level=level, sheet="A-101", typical=(),
              note=note, status="Verified", reason="", detail="", held_lf=None, held_why="", held_tag="", header_lf=0.0, openings_lf=None, thicks=())


def no_sf(level, item="Wall type 2", basis="Gross SF (framing, plus headers)"):
    return NS(**{**vars(sf(level, None, item, basis, "")), "reason": "Square feet not given: the wall's own height is not known", "status": "Refused"})


def takeoff(lines, refused=(), types=()):
    return NS(lines=[], refused=[], deck={"types": [{"tags": list(types)}]}, trades=NS(lines=lines, totals=[], refused=list(refused)))


def test_square_feet_made_from_the_confirmed_slab_are_on_the_first_page():
    rows = {r.what: r for r in PL.plain(takeoff([sf("SECOND FLOOR PLAN", 933.33), sf("THIRD FLOOR PLAN", 900.0)])).rows}
    r = rows["Wall type 2 framing wall area"]
    assert (r.qty, r.unit, r.checked) == (1833.33, "SF", True) and [f for f, _v in r.floors] == ["2", "3"]
    assert "Wall square feet" not in rows


def test_a_floor_with_no_height_makes_them_at_least():
    rows = {r.what: r for r in PL.plain(takeoff([sf("SECOND FLOOR PLAN", 933.33)], [no_sf("THIRD FLOOR PLAN")], ["2"])).rows}
    r = rows["Wall type 2 framing wall area (at least)"]
    assert r.minimum and "no wall height yet for floor 3" in r.minimum_why and "Wall square feet" not in rows


def test_no_square_feet_says_which_kind_of_height_is_missing():
    rows = {r.what: r for r in PL.plain(takeoff([], [no_sf("SECOND FLOOR PLAN"), no_sf("SECOND FLOOR PLAN", "Wall type 3")], ["2"])).rows}
    why = rows["Wall square feet"].why
    assert "ceiling height is not on the drawings (3)" in why and "how thick the slab is" in why and "(2)" in why
    only = {r.what: r for r in PL.plain(takeoff([], [no_sf("SECOND FLOOR PLAN")], ["2"])).rows}["Wall square feet"].why
    assert "ceiling" not in only and only.startswith("Not given")


# ── "nothing counted" is said of nothing only ────────────────────────────────

PAGES = [{"sheet_number": "A-101", "sheet_title": "FIRST FLOOR PLAN", "page_number": 1}, {"sheet_number": "S-101", "sheet_title": "FIRST FLOOR FRAMING PLAN", "page_number": 2}]


def test_an_at_least_count_is_a_count():
    out = X.build([tags(["cellar", "1"], title="CELLAR AND FIRST FLOOR PLAN")])
    s = PL.summary(PL.plain(out))
    assert s["checked"] == 0 and [t["at_least"] for t in s["by_trade"]] == [1]
    assert plan_empty.takeoff_summary(s, PAGES) == s


def test_concrete_and_board_follow_the_trade_they_are_measured_with():
    some = {"checked": 0, "by_trade": [{"trade": "Structure", "text": "Structure: 0 of 2 types counted.", "counted": 0, "of": 2, "unit": "types"},
                                       {"trade": "Walls", "text": "Walls: 0 of 3 types counted.", "counted": 0, "of": 3, "unit": "types"}]}
    said = [t["trade"] for t in plan_empty.takeoff_summary(some, PAGES)["by_trade"]]
    assert not {"Concrete", "Masonry", "Sheetrock"} & set(said) and "Equipment" in said
    assert {"Concrete", "Masonry", "Sheetrock"} <= {t["trade"] for t in plan_empty.takeoff_summary({"checked": 0, "by_trade": []}, PAGES)["by_trade"]}


def test_before_the_first_reading_the_building_only_waits():
    none = {"status": "not_ready", "reason": "no plan rows are stored for this track: the glyph pass has not read it", "tracks": []}
    assert plan_empty.model_answer(none, PAGES, (), False)["reason"] == "The drawings have not been read yet."
    assert "Walls:" in plan_empty.model_answer(none, PAGES, (), True)["reason"]
