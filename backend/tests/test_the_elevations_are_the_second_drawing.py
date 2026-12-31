"""EXACT NEEDS A SECOND DRAWING WITH THE SAME NUMBER, OR A PERSON WHO LOOKED AT THAT COUNT (ruling 2026-12-31).

The elevations are such a drawing: each mark on them is held to the tag at the same place along the wall of the floor's plan. The same ones: exact.
Something else at a place both drawings prove: one contradiction for the architect, with its floors and both pictures. What no elevation can show,
or what is not proven, is no contradiction: the count is "at least" and says why. The building here is made up."""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_counted_on_plans as pcp              # noqa: E402
from lib import plan_disagree as pd                       # noqa: E402
from lib import plan_elevation_marks as pem               # noqa: E402
from lib import plan_sheet_check as sc                    # noqa: E402
from lib import plan_spot_questions as psq                # noqa: E402
from lib import plan_takeoff_export as pte                # noqa: E402
from lib import plan_takeoff_plain as ptp                 # noqa: E402
from lib import plan_width_questions as pwq               # noqa: E402

DOORS, WINDOWS = "DOOR SCHEDULE", "WINDOW SCHEDULE"
P, E = 18.0, 6.0                                          # points a foot on the plans and on the elevations
WIDE, DEEP = 100.0, 60.0                                  # the building, in feet
#: feet along the south wall (from its left) and along the east wall (from the south), and the mark there
SOUTH = [(6, "W-1"), (14, "W-2"), (25, "W-1"), (33, "D-6"), (47, "W-3"), (58, "W-1"), (71, "W-2"), (80, "W-3"), (93, "W-1")]
EAST = [(8, "W-2"), (21, "W-1"), (35, "D-5"), (52, "W-3")]
SIZES = {"D5": {"said": "3'-0\" x 8'-0\"", "width_in": 36.0, "pair": False}, "D6": {"said": "2'-10\" x 8'-0\"", "width_in": 34.0, "pair": False}}
LEVELS = {"1": 0.0, "2": 12.0, "3": 22.0, "4": 32.0, "5": 42.0}


def mark(m, x, y, upright=False):
    w, h = (6, 14) if upright else (14, 6)
    return {"mark": m, "flat": pem._flat(m), "kind": "door" if m[0] == "D" else "window", "x": x, "y": y, "box": [x - w / 2, y - h / 2, x + w / 2, y + h / 2]}


def plan(sheet, floors, south=SOUTH, east=EAST, inside=()):
    ms = [mark(m, 200 + ft * P, 200 + DEEP * P) for ft, m in south] + [mark(m, 200 + WIDE * P, 200 + (DEEP - ft) * P, True) for ft, m in east]
    return {"sheet": sheet, "page": {"file_id": "f", "file_hash": "h", "page_number": int(sheet[-1])}, "floors": list(floors), "ppf": P,
            "marks": ms + [mark(m, 200 + x * P, 200 + y * P) for m, x, y in inside], "others": [],
            "openings": lambda x, y, flat: [y if flat else x]}                    # (here every tag stands in the line of its own opening)


def ground(f):
    return 900 - (LEVELS[f] + 5) * E


def elevation(sheet, wall, at, title=""):
    """`at`: {floor: [(feet along, mark)]}"""
    ms = [dict(mark(m, 300 + ft * E, ground(f)), storey=f) for f, row in at.items() for ft, m in row]
    return {"sheet": sheet, "page": {"file_id": "f", "file_hash": "h", "page_number": 20 + int(sheet[-1])}, "title": title or f"{wall} ELEVATION", "titles": [],
            "ppf": E, "marks": ms, "levels": 5, "strokes": lambda: [], "spots": lambda: []}


def the_job(south=None, east=None, plans=None):
    fl = ["2", "3", "4", "5"]
    plans = plans or [plan("A-102", ["2"]), plan("A-103", ["3", "4"]), plan("A-105", ["5"])]
    return plans, [elevation("A-201", "SOUTH", {f: (south or {}).get(f, SOUTH) for f in fl}), elevation("A-202", "EAST", {f: (east or {}).get(f, EAST) for f in fl})]


def swapped(row, ft, new):
    return [(a, new if a == ft else m) for a, m in row if not (a == ft and new is None)]


def rows_of(plans, **px):
    return [{"record_type": "glyph", "glyph_status": "resolved", "label": m["mark"], "sheet_number": p["sheet"], "ordinal": i, "page_id": p["sheet"],
             "payload": dict({"kind": "opening", "family": DOORS if m["kind"] == "door" else WINDOWS, "track": "filed", "label_at": [m["x"], m["y"]]},
                             **({"typical_levels": p["floors"]} if len(p["floors"]) > 1 else {}), **px)}
            for p in plans for i, m in enumerate(p["marks"])]


def of_the_plans(plans, left=(), unread=(), **sheet):
    """what the pass proves of the plans themselves (lib.plan_counted_on_plans); `left`: {(sheet, mark): the places it is drawn with no tag}, None: not known"""
    left = dict(left)
    return {"sheets": [dict({"sheet": p["sheet"], "levels": p["floors"], "title": True, "part": False, "drawn": {
        f"{m['kind']} {m['mark']}": left.get((p["sheet"], m["mark"]), []) for m in p["marks"] if left.get((p["sheet"], m["mark"]), []) is not None}}, **sheet) for p in plans],
        "unread": [list(u) for u in unread], "levels": sorted({f for p in plans for f in p["floors"]})}


def the_set(plans, facts, more=(), rows=None, own=True):
    health = [{"record_type": "set_health", "kind": sc.HEALTH, "sheet": p["sheet"], "subject": p["sheet"], "track": "filed", "places": [], "doubts": [], "reads": [],
               "marks": {m["mark"]: DOORS if m["kind"] == "door" else WINDOWS for m in p["marks"]}, "unlearned": []} for p in plans]
    if facts:
        pem.put(health, [facts], [], sc.HEALTH)
        own = of_the_plans(plans) if own is True else own
        if own:
            pcp.put(health, own, sc.HEALTH)
    return (rows_of(plans) if rows is None else rows) + health + list(more)


def say(recs, m, sheet=None):
    """(exact or at least, why) of a mark's count on a sheet, or in the building"""
    got = [r for r in sc.mark_open(recs) if r.get("label") == m and sheet in (None, r["sheet_number"])]
    key = "open_any" if sheet is None else "open"
    least = any(r["payload"].get(key) for r in got)
    from lib import plan_schedule_exact as pse
    return ("at least", pte._untagged_check(got, sheet is None)) if least else ("exact", pse.said(got, sheet is None))


# ── the same number: exact, both sheets named ──

def test_the_same_marks_at_the_same_places_make_the_count_exact():
    plans, elevs = the_job()
    facts, found = pem.compare(plans, elevs, SIZES)
    assert found == [] and facts["elevations"] == ["A-201", "A-202"]
    assert say(the_set(plans, facts), "W-1", "A-103") == ("exact", "the plan A-103 and the elevations A-201 and A-202 show the same number: 5")
    assert say(the_set(plans, facts), "W-1") == ("exact", "the plans and the elevations (A-201 and A-202) show the same number: 20")


def test_without_the_elevations_a_count_of_the_plans_alone_is_at_least_however_it_was_read():
    plans, _elevs = the_job()
    want = ("at least", "at least this many: only the plans say it, the app found no second drawing that gives the number")
    assert say(the_set(plans, None), "W-1", "A-102") == want == say(the_set(plans, None), "W-1")


def test_a_mark_printed_twice_on_one_spot_counts_once():
    plans, elevs = the_job()
    twice = dict(elevs[0]["marks"][3], x=elevs[0]["marks"][3]["x"] + 4)
    elevs[0]["marks"].append(twice)
    facts, found = pem.compare(plans, elevs, SIZES)
    assert found == [] and say(the_set(plans, facts), "D-6")[0] == "exact"


# ── what the app knows of the plans holds, also where the elevations show the same ──

@pytest.mark.parametrize("how, why, floors", [
    ({"left": {("A-102", "W-1"): [[400, 500]]}}, "1 window drawn like this one on sheet A-102 has no tag", ["A-102"]),
    ({"unread": [("A-112", ["2"])]}, "sheet A-112 may show this floor too and was not read", ["A-102"]),
    ({"unread": [("A-112", [])]}, "sheet A-112 may show this floor too and was not read", ["A-102", "A-103", "A-105"]),
    ({"title": False}, "the title of sheet A-102 is not proven, so its floor is not certain", ["A-102", "A-103", "A-105"]),
    ({"part": True}, "sheet A-102 shows a part of the floor", ["A-102", "A-103", "A-105"]),
])
def test_a_gap_the_app_knows_is_not_closed_by_the_elevations(how, why, floors):
    plans, elevs = the_job()
    facts, _found = pem.compare(plans, elevs, SIZES)
    recs = the_set(plans, facts, own=of_the_plans(plans, **how))
    assert say(recs, "W-1", "A-102") == ("at least", "at least this many: " + why) and say(recs, "W-1") == ("at least", "at least this many: " + why)
    assert [p["sheet"] for p in plans if say(recs, "W-1", p["sheet"])[0] == "at least"] == floors


def test_what_the_app_could_only_not_look_for_is_what_the_elevations_settle():
    plans, elevs = the_job()
    facts, _found = pem.compare(plans, elevs, SIZES)
    recs = the_set(plans, facts, own=of_the_plans(plans, left={("A-102", "W-1"): None}))
    assert say(recs, "W-1", "A-102")[0] == "exact" == say(recs, "W-1")[0]


def test_a_floor_no_plan_was_read_of_and_a_drawing_with_no_tag_elsewhere_hold_the_building_only():
    plans, elevs = the_job()
    facts, _found = pem.compare(plans, elevs, SIZES)
    for own, why in ((dict(of_the_plans(plans), levels=["2", "3", "4", "5", "6"]), "no plan of 6th floor was read for its windows"),
                     (of_the_plans(plans, unread=[("A-106", ["6"])]), "sheet A-106 may show more floors and was not read")):
        recs = the_set(plans, facts, own=own)
        assert all(say(recs, "W-1", p["sheet"])[0] == "exact" for p in plans) and say(recs, "W-1") == ("at least", "at least this many: " + why)


def test_where_nothing_is_known_of_the_plans_the_elevations_settle_nothing():
    plans, elevs = the_job()
    facts, _found = pem.compare(plans, elevs, SIZES)
    for sheet in ("A-102", None):
        assert say(the_set(plans, facts, own=None), "W-1", sheet) == ("at least", "at least this many: " + pcp.NOT_CHECKED)


@pytest.mark.parametrize("flags", [{"untagged": 2, "untagged_any": 2}, {"doubt": [": a tag may be one more"], "doubt_any": [": a tag may be one more"]},
                                   {"alone": None, "alone_any": None, "waiting": True, "waiting_any": True}, {"count_basis": "tag_symbol_ocr"}])
def test_a_place_that_is_open_or_a_door_with_no_tag_is_not_closed_by_the_elevations(flags):
    plans, elevs = the_job()
    facts, _found = pem.compare(plans, elevs, SIZES)
    recs = sc._opened(the_set(plans, facts))
    how = dict(check=sc.HEALTH, refused=psq.KIND, unlisted=sc.UNLISTED)
    on = lambda rs: [r["payload"] for r in rs if r.get("label") == "W-1"]                     # noqa: E731
    assert not any(p["open"] or p["open_any"] for p in on(pem.settle(recs, **how)))
    recs = [dict(r, payload={k: v for k, v in dict(r["payload"], **flags).items() if v is not None}) if r.get("label") == "W-1" and r["sheet_number"] == "A-102" else r for r in recs]
    after = pem.settle(recs, **how)
    assert all(r["payload"]["open"] is (r["sheet_number"] == "A-102") and r["payload"]["open_any"] for r in after if r.get("label") == "W-1")


# ── two numbers: one contradiction, both pictured ──

def test_one_more_on_the_elevation_between_two_proven_ones():
    plans, elevs = the_job(south={"2": SOUTH + [(52, "W-1")]})
    facts, found = pem.compare(plans, elevs, SIZES)
    item, = found
    assert item["kind"] == pem.KIND and item["floors"] == ["2"] and item["track"] == "filed"
    assert item["sentence"].startswith("South, 2nd floor: 5 W-1 on the plan and 6 on the elevations.") and "Ask the architect" in item["sentence"]
    a, b = item["places"]
    assert (a["sheet"], a["role"], b["sheet"], b["role"]) == ("A-102", "flagged", "A-201", "reference")
    assert a["box"][0] < 200 + 52 * P < a["box"][2] and a["box"][1] < 200 + DEEP * P < a["box"][3]           # the empty place on the plan
    assert say(the_set(plans, facts), "W-1", "A-102") == ("at least", "at least this many: the plan shows 5 and the elevations 6 (A-201), ask the architect")
    assert say(the_set(plans, facts), "W-1", "A-103")[0] == "exact"
    assert say(the_set(plans, facts), "W-1") == ("at least", "at least this many: the plans show 20 and the elevations 21 (A-201), ask the architect")


def test_one_opening_with_two_marks_is_said_once_with_its_floors_and_both_sizes():
    fl = ["2", "3", "4", "5"]
    plans, elevs = the_job(south={f: swapped(SOUTH, 33, "D-5") for f in fl})
    facts, found = pem.compare(plans, elevs, SIZES)
    item, = found
    assert item["floors"] == fl and item["sentence"] == (
        "South, floors 2 to 5: 4 doors are marked D-6 on the plan (A-102, A-103 and A-105) and D-5 on the elevation (A-201), 1 on each floor. "
        "In the schedule D-6 is 2'-10\" x 8'-0\" and D-5 is 3'-0\" x 8'-0\". Ask the architect which mark is meant.")
    assert [p["printed"] for p in item["places"]] == ["D-6", "D-5"]
    want = "at least this many: the plan calls 1 door D-6, the elevation A-201 D-5: 1 door, type not certain, ask the architect"
    recs = the_set(plans, facts)
    assert say(recs, "D-6", "A-103") == ("at least", want) == say(recs, "D-5", "A-103")
    assert say(recs, "D-6")[1] == "at least this many: the plans call 4 doors D-6, the elevation A-201 D-5: 4 doors, type not certain, ask the architect"


@pytest.mark.parametrize("pair", [True, False])
def test_what_is_drawn_is_said_where_one_is_a_pair_and_the_other_a_single_door(pair):
    sizes = {"D8": {"said": "6'-0\" x 9'-0\"", "width_in": 72.0, "pair": False}, "D5": SIZES["D5"]}
    base = swapped(SOUTH, 33, "D-8")
    plans = [plan("A-102", ["2"], base), plan("A-103", ["3", "4"]), plan("A-105", ["5"])]
    _p, elevs = the_job(south={"2": swapped(SOUTH, 33, "D-5")})
    x, y = 300 + 33 * E, ground("2")
    elevs[0]["strokes"] = lambda: [(x + d * E, y - 20, y + 20) for d in ((-3, 0, 3) if pair else (-3, 3))]
    item, = pem.compare(plans, elevs, sizes)[1]
    assert ("It is drawn as a pair; the schedule has D-5 as a single 3'-0\" door." in item["sentence"]) is pair
    assert ("In the schedule D-8 is 6'-0\" x 9'-0\" and D-5 is 3'-0\" x 8'-0\"" in item["sentence"]) is not pair


# ── a contradiction is listed only where all of it is proven ──

FL = ["2", "3", "4", "5"]


def _compared(plans, south, *more, levels=5):
    elevs = [elevation("A-201", "SOUTH", {f: south for f in FL}), elevation("A-202", "EAST", {f: EAST for f in FL}), *more]
    for e in elevs:
        e["levels"] = levels
    return pem.compare(plans, elevs, SIZES)


def _with_inside(*inside):
    return [plan("A-102", ["2"], inside=inside), plan("A-103", ["3", "4"], inside=inside), plan("A-105", ["5"], inside=inside)]


@pytest.mark.parametrize("deep", [14, 18, 21, 26, 36])
@pytest.mark.parametrize("before", [(), (("D-5", 50, 4),), (("D-6", 51, 12),), (("W-2", 49.5, 12),)], ids=["nothing", "loggia door", "inside door", "side window"])
def test_a_window_at_the_back_of_a_court_is_on_both_drawings_however_deep_it_is(deep, before):
    """the elevation shows it between two of the front wall, the plan has it far behind them: one number, no contradiction"""
    plans = _with_inside(("W-1", 52, DEEP - deep), *[(m, x, DEEP - d) for m, x, d in before])
    facts, found = _compared(plans, SOUTH + [(52, "W-1")])
    assert [f["sentence"] for f in found] == [] and "ask the architect" not in say(the_set(plans, facts, own=None), "W-1", "A-102")[1]


def test_one_the_plan_has_deep_behind_that_place_is_none_the_plan_lacks_though_the_numbers_differ():
    plans = _with_inside(("W-1", 52, DEEP - 28), ("W-1", 40, DEEP - 30))
    assert _compared(plans, SOUTH + [(52, "W-1")])[1] == []


@pytest.mark.parametrize("deep", [1.0, 2.5, 3.5])
def test_an_inside_door_behind_the_outer_wall_is_not_missing_on_the_elevation(deep):
    plans = _with_inside(("D-5", 40, DEEP - deep))
    facts, found = _compared(plans, SOUTH)
    assert found == [] and say(the_set(plans, facts, own=None), "D-5", "A-102")[1].startswith("at least this many: the elevations show 1 of the 2 with a tag")


def test_an_inside_door_behind_the_outer_wall_is_not_the_opening_the_elevation_marks_otherwise():
    plans = _with_inside(("D-6", 40, DEEP - 3))
    assert _compared(plans, SOUTH + [(40, "D-5")])[1] == []


def test_a_door_of_that_mark_farther_in_may_be_the_one_the_elevation_marks():
    """the elevation has D-5 where the plan's front wall has D-6, and the plan has a D-5 of its own right behind: which of the two it shows is not known"""
    row = swapped(SOUTH, 33, "D-5")
    behind, elsewhere = ("D-5", 34, DEEP - 25), [("D-5", 80, DEEP - 30), ("D-5", 60, DEEP - 30)]          # (so the two numbers differ either way)
    assert len(_compared(_with_inside(*elsewhere), row)[1]) == 1
    assert _compared(_with_inside(*elsewhere, behind), row)[1] == []


@pytest.mark.parametrize("lines", [[], [0.0, 60.0]])
def test_a_tag_whose_opening_is_not_made_out_is_in_no_proven_wall(lines):
    """the drawing at the tag was not read, or two walls stand there: no contradiction, and the count is not all clear either"""
    plans = [plan("A-102", ["2"]), plan("A-103", ["3", "4"]), plan("A-105", ["5"])]
    old = plans[0]["openings"]
    plans[0]["openings"] = lambda x, y, flat: [y + v for v in lines] if abs(x - 200 - 33 * P) < 1 else old(x, y, flat)
    _p, elevs = the_job(south={"2": swapped(SOUTH, 33, "D-5")})
    facts, found = pem.compare(plans, elevs, SIZES)
    assert found == [] and say(the_set(plans, facts), "D-6", "A-102") == ("at least", "at least this many: the app could not match every one of them with the elevations")
    assert say(the_set(plans, facts), "D-6", "A-103")[0] == "exact"


def test_two_marks_that_only_changed_places_give_the_same_two_numbers():
    row = swapped(swapped(SOUTH, 58, "W-2"), 71, "W-1")
    plans, elevs = the_job(south={"2": row})
    facts, found = pem.compare(plans, elevs, SIZES)
    assert found == [] and say(the_set(plans, facts), "W-1", "A-102")[0] == "at least"


# two elevations of one wall

def _twice(title, first, second):
    return _compared(_with_inside(), first, elevation("A-301", title, {f: second for f in FL}))


@pytest.mark.parametrize("title", ["SOUTH", "FRONT"])
def test_two_elevations_of_one_wall_that_say_the_same_are_one(title):
    row = swapped(SOUTH, 33, "D-5")
    item, = _twice(title, row, row)[1]
    assert "4 doors are marked D-6 on the plan (A-102, A-103 and A-105) and D-5 on the elevation (A-201)" in item["sentence"]


@pytest.mark.parametrize("title", ["SOUTH", "FRONT"])
@pytest.mark.parametrize("second, said", [
    (SOUTH + [(52, "W-1")], "4 places are marked W-1 on A-301 and have no mark on A-201"),
    (swapped(SOUTH, 58, "W-2"), "4 places are marked W-1 on A-201 and W-2 on A-301")])
def test_two_elevations_of_one_wall_that_differ_are_said_so_without_the_plan(title, second, said):
    """one of them is older: which, nobody can tell from the drawings"""
    plans = _with_inside()
    facts, found = _twice(title, SOUTH, second)
    item, = found
    assert item["floors"] == FL and item["sentence"].endswith(f"floors 2 to 5: the elevations A-201 and A-301 differ here: {said}, 1 on each floor. Ask the architect which one is right.")
    assert "plan" not in item["sentence"] and [p["sheet"] for p in item["places"]] in (["A-201", "A-301"], ["A-301", "A-201"])
    assert say(the_set(plans, facts), "W-1", "A-102") == ("at least", "at least this many: the app could not match every one of them with the elevations")


def test_one_mark_less_on_one_of_two_elevations_is_nothing_the_plan_is_held_to():
    assert _twice("SOUTH", SOUTH, swapped(SOUTH, 58, None))[1] == []


def test_a_second_elevation_of_the_wall_that_shows_nothing_of_the_floor_does_not_say_the_same():
    row = swapped(SOUTH, 33, "D-5")
    bare = elevation("A-301", "SOUTH", {f: row for f in FL if f != "2"})
    item, = _compared(_with_inside(), row, bare)[1]
    assert item["floors"] == ["3", "4", "5"]


def test_an_elevation_that_was_not_placed_may_show_the_same_wall():
    odd = elevation("A-301", "COURT", {f: [(5, "W-7"), (17, "W-8"), (31, "W-7"), (44, "W-8"), (70, "D-6")] for f in FL})
    plans = _with_inside(("W-7", 30, 20), ("W-8", 40, 25))
    row = swapped(SOUTH, 33, "D-5")
    assert len(_compared(plans, row)[1]) == 1 and _compared(plans, row, odd)[1] == []


# the floors of an elevation

def test_an_elevation_whose_floors_fit_better_one_floor_lower_is_not_read():
    """floors 3 to 5 of it are the building's 2 to 4: read one too high, the top floor would "differ\""""
    plans = [plan("A-102", ["2"]), plan("A-103", ["3", "4"]), plan("A-105", ["5"], swapped(SOUTH, 47, "W-1"))]
    elevs = [elevation("A-201", "SOUTH", {f: SOUTH for f in FL[1:]}), elevation("A-202", "EAST", {f: EAST for f in FL})]
    facts, found = pem.compare(plans, elevs, SIZES)
    assert found == [] and facts["elevations"] == ["A-202"] and say(the_set(plans, facts), "D-6", "A-103")[0] == "at least"


@pytest.mark.parametrize("levels, listed", [(5, 1), (2, 1), (1, 0), (0, 0)])
def test_floors_that_are_printed_are_proven(levels, listed):
    row = swapped(SOUTH, 33, "D-5")
    same = [plan("A-102", ["2"]), plan("A-103", ["3", "4"]), plan("A-105", ["5"])]
    # (every floor alike, and only two of them drawn: they would fit one floor lower just as well)
    elevs = [elevation("A-201", "SOUTH", {f: row for f in FL[1:3]}), elevation("A-202", "EAST", {f: EAST for f in FL})]
    for e in elevs:
        e["levels"] = levels
    assert len(pem.compare(same, elevs, SIZES)[1]) == listed


def test_floors_the_marks_of_another_floor_tell_apart_are_proven_too():
    other = [(a + 3, m) for a, m in SOUTH[::-1] for a in [WIDE - a]]
    plans = [plan("A-102", ["2"], other), plan("A-103", ["3"]), plan("A-104", ["4"], other), plan("A-105", ["5"], other)]
    elevs = [elevation("A-201", "SOUTH", {"2": other, "3": swapped(SOUTH, 33, "D-5"), "4": other, "5": other}), elevation("A-202", "EAST", {f: EAST for f in FL})]
    for e in elevs:
        e["levels"] = 0
    assert [i["floors"] for i in pem.compare(plans, elevs, SIZES)[1]] == [["3"]]


# ── what is not proven is never a contradiction ──

def test_a_tag_round_the_corner_of_a_court_is_on_no_elevation_and_that_is_said():
    inside = [("W-1", 25, 25)]                             # (a tag of each front stands before it)
    plans, elevs = the_job(plans=[plan("A-102", ["2"], inside=inside), plan("A-103", ["3", "4"]), plan("A-105", ["5"])])
    facts, found = pem.compare(plans, elevs, SIZES)
    assert found == []
    assert say(the_set(plans, facts, own=None), "W-1", "A-102") == ("at least", "at least this many: the elevations show 5 of the 6, the other is in a wall no elevation shows")


def test_an_opening_the_elevation_draws_without_its_tag_is_not_said_to_be_on_no_elevation():
    """a tag the architect left off the elevation: the opening may well be drawn, so only what was found is said"""
    plans, elevs = the_job(south={"2": swapped(SOUTH, 58, None)})
    x, y = 300 + 58 * E, ground("2")
    elevs[0]["spots"] = lambda: [(x - 9, y - 12, x + 9, y + 12)]                                       # the window itself
    facts, found = pem.compare(plans, elevs, SIZES)
    assert found == []
    recs = the_set(plans, facts, own=None)
    assert say(recs, "W-1", "A-102") == ("at least", "at least this many: the elevations show 4 of the 5 with a tag, and the app found none for the other one "
                                                     "(in a court or recess, or drawn there with no tag)")
    assert say(the_set(plans, facts), "W-1", "A-103")[0] == "exact" and "with a tag" in say(recs, "W-1")[1]


def test_a_door_that_no_elevation_carries_may_also_be_inside():
    plans, elevs = the_job(plans=[plan("A-102", ["2"], inside=[("D-6", 40, 30), ("D-6", 60, 28)]), plan("A-103", ["3", "4"]), plan("A-105", ["5"])])
    facts, _found = pem.compare(plans, elevs, SIZES)
    assert say(the_set(plans, facts, own=None), "D-6", "A-102")[1] == ("at least this many: the elevations show 1 of the 3 with a tag, and the app found none for the other 2 "
                                                              "(inside the building, in a court or recess, or drawn there with no tag)")


def test_a_mark_no_elevation_carries_is_not_said_to_be_unmatched():
    """interior doors no schedule lists: their places are not kept, and no elevation has their mark"""
    plans, elevs = the_job(plans=[plan("A-102", ["2"], inside=[("S-18", 40, 30), ("S-18", 60, 30)]), plan("A-103", ["3", "4"]), plan("A-105", ["5"])])
    facts, _found = pem.compare(plans, elevs, SIZES)
    gone = [dict(r, payload=dict(r["payload"], label_at=[1.0, 1.0])) if r["label"] == "S-18" else r for r in rows_of(plans)]
    for sheet in ("A-102", None):
        assert say(the_set(plans, facts, rows=gone, own=None), "S-18", sheet) == (
            "at least", "at least this many: the app found none of them on the elevations, and no second drawing that gives the number")


def test_no_elevation_can_show_inside_doors():
    inside = [("D-4", 40, 30), ("D-4", 60, 30)]
    plans, elevs = the_job(plans=[plan("A-102", ["2"], inside=inside), plan("A-103", ["3", "4"]), plan("A-105", ["5"])])
    facts, found = pem.compare(plans, elevs, dict(SIZES, D4={"said": "", "width_in": None, "pair": False, "inside": True}))
    assert found == []
    want = ("at least", "at least this many: no elevation can show inside doors, and the schedule gives no number")
    assert say(the_set(plans, facts, own=None), "D-4", "A-102") == want == say(the_set(plans, facts, own=None), "D-4")


def _blank_wall(elevs, on=True):
    elevs[0]["spots"] = lambda: [] if on else [(0, 0, 2000, 2000)]


@pytest.mark.parametrize("what, listed", [("bare", True), ("covered", False), ("beside a loose mark", False)])
def test_on_the_plan_only_is_a_contradiction_only_where_the_wall_is_bare(what, listed):
    south = swapped(SOUTH, 58, None) + ([(66, "W-9")] if what == "beside a loose mark" else [])
    plans, elevs = the_job(south={"2": south})
    _blank_wall(elevs, what != "covered")
    facts, found = pem.compare(plans, elevs, SIZES)
    assert bool(found) is listed
    state, why = say(the_set(plans, facts), "W-1", "A-102")
    assert state == "at least" and ("shows a bare wall, ask the architect" in why) is listed
    if listed:
        assert "South, 2nd floor: 5 W-1 on the plan and 4 on the elevations." in found[0]["sentence"]


def test_a_mark_the_plan_may_have_there_is_no_contradiction():
    plans, elevs = the_job(south={"2": SOUTH + [(52, "W-1")]})
    plans[0]["others"] = [[200 + 53 * P, 200 + DEEP * P]]
    facts, found = pem.compare(plans, elevs, SIZES)
    assert found == [] and say(the_set(plans, facts), "W-1", "A-102") == ("at least", "at least this many: the app could not match every one of them with the elevations")


def test_an_elevation_at_no_proven_place_says_nothing_and_blocks_its_marks():
    plans, elevs = the_job()
    odd = elevation("A-203", "NORTH", {"2": [(5, "W-2"), (90, "W-2")]})
    facts, found = pem.compare(plans, elevs + [odd], SIZES)
    recs = the_set(plans, facts)
    assert found == [] and say(recs, "W-2")[0] == "at least" and say(recs, "W-1")[0] == "exact"
    assert pem.compare(plans, [odd], SIZES) == (None, [])


def test_walls_named_the_wrong_way_round_prove_nothing():
    plans, elevs = the_job()
    elevs[1]["title"] = "NORTH ELEVATION"                 # it stands along the side beside the south wall's
    assert pem.compare(plans, elevs, SIZES) == (None, [])


def test_two_plans_of_one_floor_are_not_compared():
    plans, elevs = the_job()
    again = dict(copy.deepcopy(plans[1]), sheet="A-109", floors=["4"])
    facts, found = pem.compare(plans + [again], elevs, SIZES)
    assert found == [] and say(the_set(plans + [again], facts), "W-1", "A-103")[0] == "at least"


def test_an_elevation_of_another_file_is_never_held_to_these_plans(monkeypatch):
    """an older issue's elevations are in a file of their own"""
    plans, elevs = the_job()
    opened = []
    pages = [dict(p["page"], sheet_number=p["sheet"], sheet_title="SECOND FLOOR PLAN") for p in plans] + [
        dict(e["page"], file_id="old", sheet_number=e["sheet"], sheet_title=e["title"]) for e in elevs]
    got = pem.read([(p["sheet_number"], p) for p in pages[:3]], pages, lambda p: opened.append(p), rows_of(plans), [], [], sc.HEALTH)
    assert got == (None, []) and opened == []


# ── what else holds a count open, and what a person says ──

def test_a_place_that_waits_for_an_answer_still_holds_the_floor_open():
    plans, elevs = the_job()
    facts, _found = pem.compare(plans, elevs, SIZES)
    recs = [dict(r, open=1) if r.get("kind") == sc.HEALTH and r["sheet"] == "A-102" else r for r in the_set(plans, facts)]
    state, why = say(recs, "W-1", "A-102")
    assert state == "at least" and "waiting for an answer" in why
    assert say(recs, "W-1", "A-103")[0] == "exact" and say(recs, "W-1")[0] == "at least"


def test_a_place_that_waits_on_another_sheet_of_the_set_holds_the_building_open_and_no_floor():
    plans, elevs = the_job()
    recs = the_set(plans, pem.compare(plans, elevs)[0], more=[{"record_type": "set_health", "kind": sc.HEALTH, "sheet": "SP-1", "subject": "SP-1", "track": "filed", "doubts": [], "reads": [],
                   "marks": {}, "unlearned": [], "places": [{"x": 50.0, "y": 50.0, "families": [WINDOWS], "words": "", "plain": False}]}])
    for m in ("W-1", "D-6"):
        state, why = say(recs, m)
        assert state == "at least" and "waiting for an answer" in why, m
        assert say(recs, m, "A-102")[0] == "exact"


def test_a_count_that_changed_since_the_elevations_were_read_is_not_settled_by_them():
    plans, elevs = the_job()
    facts, _found = pem.compare(plans, elevs, SIZES)
    rows = [r for i, r in enumerate(rows_of(plans)) if i]
    assert say(the_set(plans, facts, rows=rows), "W-1", "A-102")[0] == "at least"


def _looked(rows, sheet, marks):
    seen = {("filed", sheet): {"marks": set(marks), "widths": False}}
    return sc._looked_at(rows, seen)


def test_a_person_who_looked_settles_the_marks_and_the_drawing_they_were_shown_and_no_other():
    plans, _elevs = the_job()
    recs = _looked(the_set(plans, None), "A-102", ["W-1"])
    assert say(recs, "W-1", "A-102") == ("exact", "")
    assert say(recs, "W-2", "A-102")[0] == "at least" and say(recs, "W-1", "A-103")[0] == "at least" and say(recs, "W-1")[0] == "at least"


def test_a_contradiction_stands_beside_what_a_person_said_of_the_plan():
    plans, elevs = the_job(south={"2": SOUTH + [(52, "W-1")]})
    facts, _found = pem.compare(plans, elevs, SIZES)
    assert "ask the architect" in say(_looked(the_set(plans, facts), "A-102", ["W-1"]), "W-1", "A-102")[1]


def test_the_yes_to_every_tag_is_circled_is_that_look():
    plans, _elevs = the_job()
    recs = the_set(plans, None)
    item = next(r for r in recs if r.get("kind") == sc.HEALTH and r["sheet"] == "A-102")
    item.update(reads=[{"x": m["x"], "y": m["y"], "mark": m["mark"], "noun": m["kind"]} for m in plans[0]["marks"]], shapes={}, excused=[], sheet_title="2")
    page = {"_id": "p", "page_id": "p", "file_id": "f", "file_hash": "h", "page_number": 1, "sheet_number": "A-102"}
    doc = sc.build("p", item, page, None, now="2026-12-31T00:00:00+00:00")
    for answer, state in ((psq.YES, "exact"), (psq.NOT_SURE, "at least")):
        doc["completeness"] = {"answer": answer, "tags": sc.signature(doc)}
        got = sc.apply(recs, [doc], {("h", 1): page})
        assert say(got, "W-1", "A-102")[0] == state and say(got, "W-1", "A-103")[0] == "at least"


def test_a_count_of_width_tags_or_drawn_doors_is_at_least_until_somebody_looked():
    base = {"record_type": "set_health", "kind": sc.PLAN_TAGS, "sheet": "A-102", "track": "filed", "subject": '36"', "count": 4, "counted": True, "levels": ["2"]}
    for more, least in (({"class": "width"}, True), ({"class": "elevator"}, True), ({"class": "untagged", "person_confirmed": True}, False), ({"class": "width", "looked": True}, False)):
        h, = sc.mark_open([dict(base, **more)])
        assert bool(h.get("open")) is least


# ── the reasons in the plain takeoff, and the three sentences ──

@pytest.mark.parametrize("why", ["the plan shows 5 and the elevations 6 (A-201), ask the architect", "no elevation can show inside doors, and the schedule gives no number",
                                 "the elevations show 5 of the 6, the other is in a wall no elevation shows",
                                 "the app found none of them on the elevations, and no second drawing that gives the number",
                                 "the plan calls 1 door D-6, the elevation A-201 D-5: 1 door, type not certain, ask the architect"])
def test_the_plain_takeoff_says_the_same_reason(why):
    ln = pte.Line("t", "DOOR SCHEDULE", "D-6", "Building", "", 5, "ea", "", "A-102", "", f"checked; at least this many: {why}", "", "", True)
    assert ptp._at_least_why([ln]) == f"At least this many - {why}"


def test_a_pair_is_said_as_a_pair():
    one = {"count": 33, "levels": ["2"], "leaves": 2}
    assert pwq._adds([one], 33) == "A Yes adds 33 pairs of doors to the takeoff."
    assert pwq._adds([dict(one, count=1)], 1) == "A Yes adds 1 pair of doors to the takeoff."
    assert pwq._adds([dict(one, leaves=1)], 33) == "A Yes adds 33 doors to the takeoff."


def test_the_list_of_drawings_that_disagree_shows_it():
    from lib import review_queue
    assert pem.KIND in pd.FINDING_KINDS and pem.KIND in review_queue.SET_HEALTH_INFO


# ── the page: marks, levels, tables ──

class Page:
    drawings = ()
    width, height = 2000.0, 1200.0

    def __init__(self, words, drawings=()):
        self.drawings = list(drawings)
        self.directed_word_boxes = [(t, x, y, x + 5 * len(t), y + 8, "ltr") for t, x, y in words]


def _levels(two=False):
    out = []
    for f, (name, ft) in {"2": ("2ND FLOOR", 12), "3": ("3RD FLOOR", 22), "4": ("4TH FLOOR", 32), "5": ("ROOF", 42)}.items():
        y = 900 - ft * E
        out += [(name, 50, y), (f"+{ft}'-0\"", 50, y + 9)] + ([(f"+{ft + 104.5:.3f}'", 50, y + 18)] if two else [])
    return Page(out).directed_word_boxes


@pytest.mark.parametrize("two", [False, True])
def test_the_floors_of_an_elevation_are_its_printed_levels(two):
    """also where each name has two figures under it, above the ground and above the sea"""
    got = pem.floors_of(_levels(two))
    assert got and abs(got["ppf"] - E) < 0.01 and [s for _y, s in got["lines"]] == ["2", "3", "4", "roof"]
    assert pem.storey_at(got, 900 - 17 * E) == "2" and pem.storey_at(got, 900 - 22 * E) is None and pem.storey_at(got, 900 - 5 * E) == "1"


def test_levels_that_do_not_stand_where_they_say_prove_nothing():
    assert pem.floors_of(Page([("2ND FLOOR", 50, 800), ("+12'-0\"", 50, 809), ("3RD FLOOR", 50, 700), ("+22'-0\"", 50, 709), ("4TH FLOOR", 50, 690), ("+32'-0\"", 50, 699)]).directed_word_boxes) is None


# ── from the pages to the takeoff's words ──

def _outer_walls(p, deep=0.0, half=27.0, thick=9.0):
    """the two outer walls of a plan, each with an opening where its tags stand: two caps, and the faces of the wall running on from them"""
    out = []

    def line(a, b):
        out.append({"layer": "", "width": 1.0, "colour": (0, 0, 0), "filled": False, "items": [("l", a, b)]})
    for up in (False, True):
        ms = sorted(m["y"] if up else m["x"] for m in p["marks"] if ((m["box"][3] - m["box"][1]) > (m["box"][2] - m["box"][0])) is up)
        at = (200 + WIDE * P if up else 200 + DEEP * P) + deep
        put = lambda u, v: (v, u) if up else (u, v)                                        # noqa: E731
        ends = [ms[0] - half - 60, *[x for u in ms for x in (u - half, u + half)], ms[-1] + half + 60]
        for a, b in zip(ends[::2], ends[1::2]):
            for v in (at - thick, at + thick):
                line(put(a, v), put(b, v))
            for u in (a, b):
                line(put(u, at - thick), put(u, at + thick))
    return out


def test_the_line_of_the_wall_a_tag_stands_at_is_read_off_the_drawing():
    p, ppi = plan("A-102", ["2"]), P / 12
    south, east = 200 + DEEP * P, 200 + WIDE * P
    lines = pem._openings(Page([], _outer_walls(p)), ppi)
    for ft, _m in SOUTH:
        assert lines(200 + ft * P, south + 20, True) == [south]                             # (the tag stands beside it)
    for ft, _m in EAST:
        assert lines(east - 20, 200 + (DEEP - ft) * P, False) == [east]
    assert lines(200 + 40 * P, south, True) == [] == lines(200 + 6 * P, south - 90, True)   # (solid wall; five feet inside it)
    both = pem._openings(Page([], _outer_walls(p) + _outer_walls(p, -54)), ppi)
    assert both(200 + 6 * P, south - 27, True) == [south - 54, south]                       # (a door in the wall behind it: both, and neither is proven)


def _pages(monkeypatch, south=None, same_file=True):
    from lib import plan_scale
    monkeypatch.setattr(plan_scale, "read_sheet", lambda pg: pg)
    monkeypatch.setattr(plan_scale, "proven_ppi", lambda pg: P / 12)
    plans, elevs = the_job(south=south)
    titles = {"A-102": "SECOND FLOOR PLAN", "A-103": "3RD & 4TH FLOOR PLAN", "A-105": "FIFTH FLOOR PLAN"}
    level = [w for f, ft in LEVELS.items() for w in ((f"{f}{'ST' if f == '1' else 'ND' if f == '2' else 'RD' if f == '3' else 'TH'} FLOOR", 100, 900 - ft * E - 4),
                                                    (f"+{ft:.0f}'-0\"", 100, 900 - ft * E + 5))] + [("ROOF", 100, 900 - 52 * E - 4), ("+52'-0\"", 100, 900 - 52 * E + 5)]
    opened = {}
    for p in plans:
        p["page"].update(sheet_number=p["sheet"], sheet_title=titles[p["sheet"]], sheet_reading={"levels": p["floors"]})
        opened[p["page"]["page_number"]] = Page([(m["mark"], m["x"] - 2.5 * len(m["mark"]), m["y"] - 4) for m in p["marks"]], _outer_walls(p))
    for e in elevs:
        e["page"].update(sheet_number=e["sheet"], sheet_title=e["title"], file_id="f" if same_file else "old")
        opened[e["page"]["page_number"]] = Page(level + [(m["mark"], m["x"] - 2.5 * len(m["mark"]), m["y"] - 4) for m in e["marks"]])
    return plans, [p["page"] for p in plans] + [e["page"] for e in elevs], lambda p: opened[p["page_number"]]


SCHEDULE = {"name": "DOOR SCHEDULE", "columns": ["DOOR NO.", "SIZE", "TYPE"], "rows": [["D-5", "3'-0\" x 8'-0\"", "EXTERIOR"], ["D-6", "2'-10\" x 8'-0\"", "EXTERIOR"]]}


@pytest.mark.parametrize("odd", [False, True])
def test_the_reading_puts_the_facts_and_the_contradictions_beside_the_sheets_own_checks(monkeypatch, odd):
    plans, pages, open_page = _pages(monkeypatch, {"3": swapped(SOUTH, 33, "D-5"), "4": swapped(SOUTH, 33, "D-5")} if odd else None)
    recs = the_set(plans, None)
    health = [r for r in recs if r["record_type"] == "set_health"]
    pem.put(health, *pem.read([(p["sheet"], p["page"]) for p in plans], pages, open_page, rows_of(plans), health, [SCHEDULE], sc.HEALTH), sc.HEALTH)
    pcp.put(health, of_the_plans(plans), sc.HEALTH)
    said = [h["sentence"] for h in health if h["kind"] == pem.KIND]
    recs = rows_of(plans) + [dict(h, record_type="set_health") for h in health]
    assert say(recs, "W-1") == ("exact", "the plans and the elevations (A-201 and A-202) show the same number: 20")
    if odd:
        assert said == ["South, floors 3 and 4: 2 doors are marked D-6 on the plan (A-103) and D-5 on the elevation (A-201), 1 on each floor. In the schedule "
                        "D-6 is 2'-10\" x 8'-0\" and D-5 is 3'-0\" x 8'-0\". Ask the architect which mark is meant."]
        assert say(recs, "D-6", "A-102")[0] == "exact" and say(recs, "D-6", "A-103")[0] == "at least"
    else:
        assert said == [] and say(recs, "D-6")[0] == "exact"


def test_the_glyph_pass_asks_the_elevations_after_every_plan_is_read():
    """the step is in the pass itself, and what goes wrong in it takes no count away"""
    import inspect
    from lib import plan_glyph_pass
    src = inspect.getsource(plan_glyph_pass.run_pass)
    assert src.index("plan_schedule_exact.put(") < src.index("plan_elevation_marks.put(") < src.index('summary["mech_scales"] = []')
