"""A COUNT MADE BY A PERSON'S ANSWER SAYS WHOSE IT IS (2026-12-26).

The question says "It is counted as your answer, never as a tag", and the row said "Read from the drawings". A row whose every wall
was typed by a person's answer says "Checked by Ann"; one with walls the drawing tags as well says "partly checked by Ann"; one
nobody answered says what it always said.

And THE WIDEST DOOR of a set comes from its door schedules in whatever form an office draws them, never only from the one form that
draws a door in each panel.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_layer_is_named_or_asked as G  # noqa: E402
import test_a_wall_type_is_said_in_one_place as W  # noqa: E402
import test_a_wall_with_no_tag_is_asked_by_thickness as TH  # noqa: E402
from lib import plan_openings as PO  # noqa: E402


def row(rows, answers, what):
    from lib import plan_takeoff_export as X, plan_takeoff_plain as PL
    t = X.build([], wall_rows=rows, layer_answers=answers, sources={})
    X.write(t, project_name="T", generated="g")
    return next(r for r in PL.plain(t).rows if r.what.replace(" (at least)", "") == f"Wall type {what} (length)")


def picked(rows, inches, tag, name="Ann Lee"):
    u = next(u for u in TH.thick_units(rows) if u["thickness_in"] == inches)
    return {u["id"]: TH.answer(u, "yes", choice=tag, name=name)}


@pytest.mark.parametrize("name", ["Ann Lee", "Bo Ray"])
def test_walls_typed_only_by_an_answer_are_checked_by_that_person(name):
    rows = TH.two_floors()
    r = row(rows, picked(rows, 6.0, "9", name), "9")
    assert (r.qty, r.checked_by, r.part_checked_by) == (20.0, (name,), ())
    assert r.checked_text == f"Checked by {name}"


def test_walls_the_drawing_tags_and_walls_an_answer_typed_are_partly_checked():
    d, w = G.tagged("A-WALL", 100, 120, 6, text="9")
    tagged = G._rows(G.read(d, w), sheet="A-104", title="FOURTH FLOOR PLAN", page_id="p4")
    rows = TH.legend(TH.floor(TH.SET, "p2", "A-102", "SECOND FLOOR PLAN") + tagged)
    r = row(rows, picked(rows, 6.0, "9"), "9")
    assert (r.checked_by, r.part_checked_by) == ((), ("Ann Lee",)) and r.qty == 20.0
    # (nobody answered: the tagged wall alone, read from the drawings)
    r = row(rows, {}, "9")
    assert (r.checked_by, r.part_checked_by, r.qty) == ((), (), 10.0)


def test_a_yes_to_walls_drawn_off_their_legend_is_that_persons():
    rows = W.legend(W.floor([("2", 300, 120, 10)]))
    r = row(rows, W.say(W.unit(rows, "legend_mismatch"), "yes", who="Ann"), "2")
    assert (r.qty, r.checked_by) == (10.0, ("Ann",))


NONE = {"inches": None, "doors": {}, "why": "no door schedule in the set"}
TABLES = [(["MARK", "SIZE", "TYPE"], [["D1", "3'-0\" x 7'-0\"", "A"], ["D2", "2'-6\" x 6'-8\"", "B"]], 36.0),
          (["MARK", "WIDTH", "HEIGHT"], [["1", "36\"", "84\""], ["2", "60\"", "84\""]], 60.0),
          (["MARK", "WIDTH", "HEIGHT"], [["A", "2'-8\"", "7'-0\""], ["B", "5'-4\"", "7'-0\""]], 64.0)]


@pytest.mark.parametrize("cols,rows,widest", TABLES)
def test_the_widest_door_is_read_from_any_form_of_schedule(cols, rows, widest):
    s = {"name": "DOOR SCHEDULE", "columns": cols, "rows": rows, "tier": "text_layer", "sheet_number": "A-900"}
    got = PO.widest_door(PO.families([s]), NONE)
    assert (got["inches"], got["sheet"]) == (widest, "A-900")
    # a picture of a schedule proves no width, and a window is no door
    assert PO.widest_door(PO.families([dict(s, tier="vision")]), NONE) is NONE
    assert PO.widest_door(PO.families([dict(s, name="WINDOW SCHEDULE")]), NONE) is NONE
