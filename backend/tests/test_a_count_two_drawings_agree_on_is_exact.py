"""A COUNT IS EXACT WHEN TWO DRAWINGS SAY IT (ruling 2026-12-27): the tags read on a floor's plan are the numbers its schedule lists
for the floor, or as many as the quantity the schedule prints. Each near miss stays "at least"."""
import itertools
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_openings as popen                    # noqa: E402
from lib import plan_sheet_check as sc                    # noqa: E402
from lib import plan_spot_questions as psq                # noqa: E402
from lib import plan_takeoff_export as pte                # noqa: E402

DOORS, WINDOWS = "DOOR SCHEDULE", "WINDOW SCHEDULE"
HEAD = ["DOOR NO.", "AREA", "WIDTH", "HEIGHT", "TYPE"]
FLOORS = {"A-101": ("FIRST FLOOR PLAN", "1ST FLOOR", ["101", "102", "103", "104"]),
          "A-102": ("SECOND FLOOR PLAN", "2ND FLOOR", ["201", "202", "203"]),
          "A-100": ("CELLAR PLAN", "CELLAR", ["C01", "C02"])}
WINS = {"W5": {"A-101": 2, "A-102": 3}, "W6": {"A-101": 1}}


def page(sheet, title, status="settled", **more):
    return dict({"sheet_number": sheet, "sheet_title": title, "title_read": {"status": status}, "page_id": "p-" + sheet}, **more)


def door_schedule(places=True, total=None, **more):
    rows = [[m, "ROOM", "3'-0\"", "7'-0\"", "D1"] for _t, _p, ms in FLOORS.values() for m in ms]
    return dict({"name": DOORS, "columns": HEAD, "rows": rows, "tier": "schedule_cell", "sheet_number": "A-600"},
                **({"row_places": [[m, p] for _t, p, ms in FLOORS.values() for m in ms]} if places else {}),
                **({"printed_total": total} if total is not None else {}), **more)


def window_schedule(qty=None, **more):
    qty = qty or {m: sum(on.values()) for m, on in WINS.items()}
    return dict({"name": WINDOWS, "columns": ["TYPE", "WIDTH", "HEIGHT", "COUNT"], "tier": "schedule_cell", "sheet_number": "A-600",
                 "rows": [[m, "4'-0\"", "5'-0\"", str(n)] for m, n in qty.items()]}, **more)


_N = itertools.count()


def tag(mark, sheet, family, **more):
    i = next(_N)
    return {"record_type": "glyph", "glyph_status": "resolved", "label": mark, "sheet_number": sheet, "page_id": "p-" + sheet,
            "sheet_title": FLOORS[sheet][0], "ordinal": i,
            "payload": dict({"kind": "opening", "family": family, "track": "filed", "label_at": [20.0 * i, 30.0]}, **more)}


def drawn():
    return [tag(m, s, DOORS) for s, (_t, _p, ms) in FLOORS.items() for m in ms] + [
        tag(m, s, WINDOWS) for m, on in WINS.items() for s, n in on.items() for _ in range(n)]


def the_set(rows=None, schedules=None, status="settled", read=None, unread=(), more=(), item=None):
    """The records a question is answered from: the rows, and each sheet's own check with no outline learned for either kind."""
    from lib import plan_schedule_exact as pse
    rows = drawn() if rows is None else rows
    schedules = [door_schedule(), window_schedule()] if schedules is None else schedules
    fams = popen.families(schedules)
    for f in fams.values():                     # the numbers are marks once the plans' tags have proven them (popen.prove_marks)
        f["tags"] = list(f["tags"]) + [t for t in f.get("numeric") or [] if t not in f["tags"]]
    pages = [page(s, t, status) for s, (t, _p, _m) in FLOORS.items()]
    on = [(p["sheet_number"], p) for p in pages if p["sheet_number"] in (read or FLOORS)]
    kinds = {m: f for f, fam in fams.items() for m in fam["tags"]}
    health = [dict(dict(record_type="set_health", kind=sc.HEALTH, sheet=s, subject=s, track="filed", places=[], doubts=[], reads=[],
                        marks=kinds, unlearned=sorted(fams)), **(item or {})) for s, _p in on]
    pse.put(health, pse.facts(fams, schedules, on, list(unread), pages), sc.HEALTH)
    return rows + health + list(more)


def open_marks(records, any_=False):
    out = sc.mark_open(records)
    return {(r["sheet_number"], r["label"]) for r in out if r.get("label") and r["payload"].get("open_any" if any_ else "open")}


def on_floor(sheet, marks=None):
    return {(sheet, m) for m in (marks or FLOORS[sheet][2])}


ALL_DOORS = set().union(*[on_floor(s) for s in FLOORS])
ALL_WINDOWS = {(s, m) for m, on in WINS.items() for s in on}


# ── exact ──────────────────────────────────────────────────────────────────

def test_every_number_read_once_and_every_quantity_equal_is_exact():
    recs = the_set()
    assert open_marks(recs) == set() and open_marks(recs, True) == set()


def test_with_no_facts_of_the_schedule_nothing_changes():
    recs = [{k: v for k, v in r.items() if k != "schedule_says"} for r in the_set()]
    assert open_marks(recs) == ALL_DOORS | ALL_WINDOWS


def test_the_floor_is_taken_from_the_number_when_no_heading_says_it():
    recs = the_set(schedules=[door_schedule(places=False), window_schedule()])
    assert open_marks(recs) == set()


def test_the_line_says_in_plain_words_why_it_is_exact():
    rows = [r for r in sc.mark_open(the_set()) if r.get("label") == "101"]
    from lib import plan_schedule_exact as pse
    said = pse.said(rows, False)
    assert "the door schedule lists the same 4 doors for the floor, each read once on its plan" in said


def test_a_door_with_no_tag_is_said_beside_the_exact_count_and_does_not_take_it_away():
    from lib import plan_schedule_exact as pse
    blank = dict(tag(None, "A-101", DOORS), glyph_status="UNREAD")
    out = sc.mark_open(the_set(rows=drawn() + [blank]))
    rows = [r for r in out if r.get("label") == "101"]
    assert not rows[0]["payload"]["open"]
    assert "1 more is drawn with no tag the app can read and is not in this number" in pse.said(rows, False)


def test_a_title_no_other_sheet_repeats_is_vouched_for_by_the_floors_own_numbers():
    recs = the_set(status="single")
    assert open_marks(recs) == set()


# ── near misses ────────────────────────────────────────────────────────────

def test_one_number_read_twice():
    recs = the_set(rows=drawn() + [tag("102", "A-101", DOORS)])
    assert open_marks(recs) & ALL_DOORS == on_floor("A-101")


def test_one_number_missing():
    recs = the_set(rows=[r for r in drawn() if r["label"] != "202"])
    assert open_marks(recs) & ALL_DOORS == on_floor("A-102") - {("A-102", "202")}


def test_one_number_no_schedule_lists():
    odd = {"record_type": "set_health", "kind": sc.UNLISTED, "sheet": "A-101", "subject": "119", "track": "filed", "family": DOORS}
    assert open_marks(the_set(more=[odd])) & ALL_DOORS == on_floor("A-101")


def test_a_number_of_another_floor_on_this_plan():
    rows = [r for r in drawn() if r["label"] != "201"] + [tag("201", "A-101", DOORS)]
    assert {("A-101", m) for m in FLOORS["A-101"][2]} <= open_marks(the_set(rows=rows))
    assert ("A-102", "202") in open_marks(the_set(rows=rows))


@pytest.mark.parametrize("total,exact", [(9, True), (8, False), (10, False), (None, True)])
def test_the_printed_total_must_equal_the_rows(total, exact):
    recs = the_set(schedules=[door_schedule(total=total), window_schedule()])
    assert (open_marks(recs) & ALL_DOORS == set()) is exact


def test_one_row_of_the_schedule_not_read():
    recs = the_set(schedules=[door_schedule(unread_rows=["10?"]), window_schedule()])
    assert open_marks(recs) & ALL_DOORS == ALL_DOORS


def test_one_floors_plan_missing():
    gone = page("A-102", FLOORS["A-102"][0])
    recs = the_set(rows=[r for r in drawn() if r["sheet_number"] != "A-102"], read=("A-101", "A-100"), unread=[gone])
    # the floors that were read are held to their own numbers; the quantity of the whole set is not proven by two floors of three
    assert open_marks(recs) == {(s, m) for s, m in ALL_WINDOWS if s != "A-102"}


def test_a_second_plan_of_the_floor_that_was_not_read():
    recs = the_set(unread=[page("A-101B", "FIRST FLOOR PLAN")])
    assert open_marks(recs) == on_floor("A-101") | ALL_WINDOWS


def test_a_quantity_for_the_set_while_one_floor_was_not_read_even_when_the_sum_fits():
    qty = {"W5": 2, "W6": 1}
    recs = the_set(rows=[r for r in drawn() if r["sheet_number"] != "A-102"], read=("A-101", "A-100"),
                   unread=[page("A-102", FLOORS["A-102"][0])], schedules=[door_schedule(), window_schedule(qty)])
    assert {("A-101", "W5"), ("A-101", "W6")} <= open_marks(recs)


@pytest.mark.parametrize("off", [-1, 1])
def test_a_quantity_that_differs_is_never_exact(off):
    recs = the_set(schedules=[door_schedule(), window_schedule({"W5": 5 + off, "W6": 1})])
    assert open_marks(recs) == {("A-101", "W5"), ("A-102", "W5")}


def test_a_typical_plan_counts_once_for_each_floor_it_names():
    rows = [r for r in drawn() if r["label"] not in WINS] + [tag("W5", "A-101", WINDOWS), tag("W6", "A-102", WINDOWS, typical_levels=["2", "3", "4"])]
    assert open_marks(the_set(rows=rows, schedules=[door_schedule(), window_schedule({"W5": 1, "W6": 3})])) == set()
    assert ("A-102", "W6") in open_marks(the_set(rows=rows, schedules=[door_schedule(), window_schedule({"W5": 1, "W6": 1})]))


@pytest.mark.parametrize("status", ["conflict", "missing", None])
def test_a_title_that_is_not_proven(status):
    assert open_marks(the_set(status=status)) == ALL_DOORS | ALL_WINDOWS


def test_another_reason_keeps_it_open():
    refused = {"record_type": "set_health", "kind": psq.KIND, "sheet": "A-101", "subject": "103", "track": "filed"}
    assert open_marks(the_set(more=[refused])) & ALL_DOORS == on_floor("A-101")
    recs = the_set()
    waits = [dict(r, places=[{"x": 1, "y": 1}], open=1) if r.get("sheet") == "A-102" else r for r in recs]
    assert on_floor("A-102") <= open_marks(waits) and ("A-101", "101") not in open_marks(waits)


def test_the_drawings_changed_after_the_count():
    changed = {"record_type": "set_health", "kind": "read_after_counts", "sheet": "", "subject": "the drawings"}
    assert open_marks(the_set(more=[changed])) == ALL_DOORS | ALL_WINDOWS


def test_a_schedule_with_no_numbers_and_no_quantity_changes_nothing():
    types = {"name": DOORS, "columns": ["MARK", "WIDTH", "HEIGHT"], "tier": "schedule_cell", "sheet_number": "A-600",
             "rows": [["D1", "3'-0\"", "7'-0\""], ["D2", "2'-6\"", "7'-0\""], ["D3", "2'-0\"", "7'-0\""]]}
    rows = [tag("D1", "A-101", DOORS), tag("D2", "A-101", DOORS), tag("D3", "A-102", DOORS)]
    assert open_marks(the_set(rows=rows, schedules=[types])) == {("A-101", "D1"), ("A-101", "D2"), ("A-102", "D3")}


def test_type_marks_that_are_small_numbers_are_not_door_numbers():
    types = {"name": DOORS, "columns": ["DOOR NO.", "WIDTH", "HEIGHT"], "tier": "schedule_cell", "sheet_number": "A-600",
             "rows": [["1", "3'-0\"", "7'-0\""], ["2", "2'-6\"", "7'-0\""], ["3", "2'-0\"", "7'-0\""], ["4", "2'-0\"", "7'-0\""]]}
    from lib import plan_schedule_exact as pse
    fams = popen.families([types])
    assert not any(f["numbered"] for f in pse.family_facts(fams, [types]))


# ── the reason of an "at least" ───────────────────────────────────────────

def test_at_least_says_the_true_reason():
    out = sc.mark_open(the_set(rows=drawn() + [tag("102", "A-101", DOORS)]))
    rows = [r for r in out if r.get("label") == "101"]
    said = pte._untagged_check(rows, False)
    assert said == "at least this many: the app could not check for tags it missed on this sheet"
    assert "waiting" not in pte._untagged_check(rows, True) and "could not be read" not in said


def test_a_place_that_does_wait_for_an_answer_still_says_so():
    recs = [dict(r, places=[{"x": 1, "y": 1}], open=1) if r.get("sheet") == "A-102" else r for r in the_set()]
    rows = [r for r in sc.mark_open(recs) if r.get("label") == "201"]
    assert pte._untagged_check(rows, False) == pte.OPEN_CHECK


# ── a quantity that does not say what it is the quantity of (review, 2026-12-27) ──

def _FIRST():
    return [tag(m, "A-101", WINDOWS) for m in ("W5", "W5", "W6", "W7")]


def _placed(qty, where):
    return window_schedule(qty, row_places=[[m, where] for m in qty])


def test_a_quantity_under_one_floors_heading_is_exact():
    assert open_marks(the_set(rows=_FIRST(), schedules=[_placed({"W5": 2, "W6": 1, "W7": 1}, "1ST FLOOR")])) == set()


@pytest.mark.parametrize("doubt", ["outline", "refused"])
def test_another_plan_of_the_floor_with_a_tag_in_doubt_keeps_it_open(monkeypatch, doubt):
    monkeypatch.setitem(FLOORS, "A-111", ("FIRST FLOOR PLAN PART 2", "1ST FLOOR", []))
    recs = the_set(rows=_FIRST(), schedules=[_placed({"W5": 2, "W6": 1, "W7": 1}, "1ST FLOOR")])
    if doubt == "outline":
        for h in recs:
            if h.get("kind") == sc.HEALTH and h["sheet"] == "A-111":
                h.update(open=1, places=[{"mark": "W5", "box": [0, 0, 9, 9]}])
    else:
        recs.append(dict(record_type="set_health", kind=psq.KIND, sheet="A-111", subject="W5", track="filed"))
    assert ("A-101", "W5") in open_marks(recs)


def test_a_quantity_under_several_floors_proves_nothing(monkeypatch):
    monkeypatch.setitem(FLOORS, "A-102", ("2ND, 3RD AND 4TH FLOOR PLAN", "2ND FLOOR", []))
    one = tag("W5", "A-102", WINDOWS, typical_levels=["2", "3", "4"])
    assert ("A-102", "W5") in open_marks(the_set(rows=[one, tag("W6", "A-101", WINDOWS), tag("W7", "A-101", WINDOWS)], schedules=[_placed({"W5": 3, "W6": 1, "W7": 1}, "2ND THRU 4TH FLOOR")]))


@pytest.mark.parametrize("headed", [True, False])
def test_the_same_mark_in_two_tables_is_no_quantity_of_the_building(headed):
    a, b = window_schedule({"W5": 2, "W6": 1, "W7": 1}), window_schedule({"W5": 2, "W6": 1, "W7": 1}, sheet_number="A-601")
    if headed:
        a, b = (dict(x, row_places=[[r[0], w] for r in x["rows"]]) for x, w in ((a, "1ST FLOOR"), (b, "2ND FLOOR")))
    assert ("A-101", "W5") in open_marks(the_set(rows=_FIRST(), schedules=[a, b]))


# ── every outline holds a tag: one drawing that agrees with itself (review, 2026-12-31) ──
ALONE = {"unlearned": [], "alone": [DOORS, WINDOWS]}


def _no_facts(recs):
    return [{k: v for k, v in r.items() if k != "schedule_says"} for r in recs]


def _said(recs, mark, whole=False):
    return pte._untagged_check([r for r in sc.mark_open(recs) if r.get("label") == mark], whole)


@pytest.mark.parametrize("item", [ALONE, {"unlearned": [], "named_at": [[400.0, 300.0]]}])
def test_that_every_outline_holds_a_tag_takes_away_a_reason_and_never_the_at_least(item):
    recs = _no_facts(the_set(item=item))
    assert open_marks(recs) == ALL_DOORS | ALL_WINDOWS == open_marks(recs, True)
    for whole in (False, True):
        assert _said(recs, "W5", whole) == "at least this many: only the plans say it, the app found no second drawing that gives the number"


@pytest.mark.parametrize("alone", [[], [WINDOWS], [DOORS, WINDOWS]])
def test_however_the_outline_was_learned_the_plans_are_one_drawing(alone):
    """ruling 2026-12-31: the rule is one for every way a plan is read"""
    recs = _no_facts(the_set(item={"unlearned": [], "alone": alone}))
    assert open_marks(recs) == ALL_DOORS | ALL_WINDOWS == open_marks(recs, True)


def test_a_schedule_with_the_same_number_makes_it_exact_and_one_with_another_does_not():
    recs = the_set(item=ALONE)
    assert open_marks(recs) == set() == open_marks(recs, True)
    recs = the_set(item=ALONE, schedules=[door_schedule(), window_schedule({"W5": 6, "W6": 1})])
    assert open_marks(recs) == {(s, "W5") for s in WINS["W5"]}
    assert "only the plans say it" in _said(recs, "W5", True)


@pytest.mark.parametrize("more, words", [
    ({"open": 1, "places": [{"x": 1, "y": 1}]}, "waiting for an answer"),
    ({"unlearned": [DOORS, WINDOWS]}, "the app could not check for tags it missed"),
    ({"doubts": [{"mark": "W5", "why": ": a tag that reads W5X2 may stand for more than one", "x": 1, "y": 1}]}, "may stand for more than one")])
def test_what_else_holds_it_open_is_the_reason_that_is_said(more, words):
    recs = _no_facts(the_set(item=dict(ALONE, **more)))
    assert words in _said(recs, "W5") and "only the plans" not in _said(recs, "W5")


def test_a_person_who_says_every_tag_has_a_circle_settles_the_floor_as_before():
    """what is exact by such an answer today stays exact"""
    item = next(r for r in _no_facts(the_set(item=ALONE)) if r.get("kind") == sc.HEALTH and r["sheet"] == "A-101")
    item = dict(item, named_at=[[400.0, 300.0]], reads=[], shapes={}, excused=[], sheet_title="1")
    page_ = {"_id": "p", "page_id": "p", "file_id": "f", "file_hash": "h", "page_number": 1, "sheet_number": "A-101"}
    doc = sc.build("p", item, page_, None, now="2026-12-31T00:00:00+00:00")
    doc["completeness"] = {"answer": psq.YES, "tags": sc.signature(doc)}
    pages = {("h", 1): page_}
    assert sc.current(doc, psq.page_of(pages, doc))
    got = {}
    for n, places in enumerate(([], [{"answer": psq.NO, "x": 400.0, "y": 300.0, "words": "C01"}])):
        doc["places"] = places
        out, = [h for h in sc.apply([item], [doc], pages) if h.get("kind") == sc.HEALTH]
        got[n] = (out["alone"], out["named_at"])
    assert got == {0: ([], [[400.0, 300.0]]), 1: ([], [])}


def test_a_mark_a_person_said_is_a_tag_is_counted_from_the_plans_alone():
    odd = {"record_type": "set_health", "kind": sc.UNLISTED, "sheet": "A-101", "subject": "C09", "track": "filed", "family": DOORS,
           "found_by_shape": True, "proven": {"count": 2, "places": [{"x": 1, "y": 1}, {"x": 90, "y": 1}]}}
    for more, least in ((odd, True), ({k: v for k, v in odd.items() if k != "found_by_shape"}, True), (dict(odd, found_by_shape=False, looked=True), False)):
        h, = [r for r in sc.mark_open(the_set(item={"unlearned": []}, more=[more])) if r.get("kind") == sc.UNLISTED]
        assert bool(h.get("open")) is least and bool(h.get("open_any")) is least
        assert ("only the plans say it" in pte._unlisted_check([h], True)) is least
