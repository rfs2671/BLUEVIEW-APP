"""PR #1133, ruled 2026-12-22: a floor with no slab question is never silent. It is named with the true reason on the
questions screen, on its takeoff line and in the export, and a person who knows the slab can still enter it."""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction

from lib import plan_deck_height as dh
from tests.test_deck_review_1133g import TYPES, Job, iv, note, rec

WT = sorted(t for x in TYPES for t in x.get("tags") or [])[0]


def head(sheet, t):
    return rec(sheet, t, "SLAB THICKNESS AT FLOOR, U.O.N.:", sheet, bbox=[100, 100, 300, 112])


def page(sheet, t):
    return {"sheet_number": sheet, "sheet_title": t, "_id": sheet, "discipline": "ST"}


def whys(recs, pages):
    j = Job().build(recs, [iv(2, 3)], pages)
    assert not j.plan()["asks"], j.screen()
    return j, j.built["not_asked"][0]["why"]


def test_the_reason_is_the_true_one():
    assert whys([], [])[1] == "No structural plan for this floor was found in the set."
    assert whys([], [page("S-205.00", "FRAMING PLAN PART A")])[1] == (       # untied: none-was-found is not said
        "S-205.00 is a structural plan, but the app could not tell which floor it is.")
    noted = dh._why_not_asked([{"sheet": "S-205.00", "why": "floor", "structural": True, "quote": "x"}], {"S-205.00"})
    assert noted.endswith("S-205.00 has a slab note, but the app could not tell which floor it is."), noted
    assert whys([], [page("S-203", "3RD FLOOR FRAMING PLAN")])[1] == (
        "S-203 is the plan for this floor, but the app found no slab note on it.")
    why = whys([head("S-001", "GENERAL NOTES")], [page("S-001", "GENERAL NOTES")])[1]
    assert why.startswith("The slab note on S-001 could not be read.") and "No structural plan for this floor" in why, why


def test_only_floors_with_a_full_height_wall_are_listed():
    j, why = whys([], [])
    list_ = lambda walls: dh.no_slab_floors(j.built, {}, TYPES, walls)
    assert [(x["floor"], x["why"]) for x in list_(None)] == [("2nd floor", why)]          # nothing measured: cannot rule it out
    assert list_({"FLOOR_2": {"XX9"}}) == []                                              # measured: no full-height type on it
    assert len(list_({"FLOOR_2": {WT}})) == 1 and len(list_({"FLOOR_2": {""}})) == 1      # an untyped wall: cannot rule it out
    assert dh.no_slab_floors(dict(j.built, quiet=[]), {}, TYPES, None) == []
    assert dh.no_slab_line({"floor": "roof level (walls up to the bulkhead)", "why": why}) == (
        "The roof level (walls up to the bulkhead): no structural plan for this floor was found in the set.")
    assert dh.no_slab_line({"floor": "3rd floor", "why": "S-205.00 has a slab note."}) == "The 3rd floor: S-205.00 has a slab note."


def test_a_person_can_still_enter_the_slab():
    j, _why = whys([], [])
    q = dh.no_slab_floors(j.built, {}, TYPES, None)[0]["question"]
    shown = dh.person_question(q, {})
    from datetime import datetime, timezone
    doc, _ = dh.write_answer("p", "c", None, [q], {}, "slab:8", question_id=q["id"], evidence=shown["evidence"],
                             floor_revs=shown["floor_revs"], user_id="Ann", name="Ann", role="admin",
                             now=datetime(2026, 12, 22, tzinfo=timezone.utc))
    answers = {doc["_id"]: doc}
    built = dh.with_answered(j.built, answers)
    got = dh.applied(built["questions"][0], answers)
    assert got["height_in"] == 116.0
    said = dh.provenance(got)
    assert said.startswith('Ann entered 8" (') and "no drawing was read for this floor's slab" in said, said
    assert dh.no_slab_floors(built, answers, TYPES, None) == []
    asks = dh.plan_asks("p", built["questions"], answers)
    assert not asks["asks"]                                                                # never an open question


def test_the_takeoff_line_says_the_same_reason():
    from lib import plan_takeoff_trades as tt
    j, why = whys([], [])
    deck = {"questions": [], "answers": {}, "types": TYPES, "no_slab": {"FLOOR_2": ("2nd floor", why)}}
    a = {"file": "f.pdf", "page": 1, "n": 2, "gross": 40.0, "net": 36.0}
    refused, lines = [], []
    agg = {("filed", "filed", "A-100", "2ND FLOOR PLAN", WT): a, ("filed", "filed", "A-100", "2ND FLOOR PLAN", "XX9"): a}
    tt._square_feet(agg, lines, refused, None, [], {}, deck)
    assert not lines
    mine = {r.reason for r in refused if r.item == f"Wall type {WT}"}
    assert mine == {f"Square feet not given: the slab above the 2nd floor is not known. {why}"}, mine
    assert {r.reason for r in refused if r.item == "Wall type XX9"} == {tt.SF_REFUSED}
    from lib import plan_wall_confirm as wc
    # a finished floor as lib.plan_wall_confirm.takeoff writes it (merged with the walls lane: status / by / counted / excluded)
    t = {"apartments": 0, "floors": [{"name": "floor 2", "floors": [2], "typical": False, "state": "complete",
                                      "status": wc.FROM_DRAWINGS, "by": [], "counted": [], "excluded": [], "excluded_lf": 0.0,
                                      "lf_by_type": {WT: 10.0}, "lf_total": 10.0, "sheet": "A-100", "sheet_title": "2ND FLOOR PLAN"}]}
    out = wc.takeoff_text(t, deck)
    assert any(why in x and "square feet" in x.lower() for x in out), out


def test_the_reason_reaches_the_plain_page_and_the_export():
    from lib import plan_takeoff_export as tx
    from lib import plan_takeoff_plain as pl
    from lib import plan_takeoff_trades as tt
    why = "No structural plan for this floor was found in the set."
    reason = f"Square feet not given: the slab above the 2nd floor is not known. {why}"
    line = tt.TLine(tt.WALLS, f"Wall type {WT}", "", "Net SF (sheetrock)", "2ND FLOOR PLAN", "A-100", "filed", None, "SF",
                    "not made", "p. 1", "", tt.REFUSED, "", reason)
    takeoff = tx.Takeoff([], [], tt.Result([], [line], [], []), None)
    notes = [n.what for n in pl.plain(takeoff, None).not_checked]
    assert any("the slab above the 2nd floor is not known" in x and why in x for x in notes), notes


def test_the_route_lists_them_and_takes_the_entry():
    from tests.test_deck_review_1133k import _routes
    R = _routes()
    h = R.Harness()
    h.slabs = []
    R.server._DECK_BUILT.clear()
    body = R.run(h.again("admin", "GET", "deck-height-questions")).json()
    rows = body["no_slab"]
    assert rows and not body["questions"] and all(x["line"].startswith("The ") and x["other"]["label"] == "Enter the slab thickness"
                                                  for x in rows), body
    x = next(r for r in rows if r["floor"] == "1st floor")
    r = R.run(h.again("admin", "POST", f"deck-height-questions/{x['question_id']}/answer",
                      json={"choice": "slab:8", "evidence": x["evidence"], "floor_revs": x["floor_revs"]}))
    assert r.status_code == 200 and r.json()["picked"] and "no drawing was read" in r.json()["provenance"], r.text
    after = R.run(h.again("admin", "GET", "deck-height-questions")).json()
    assert "1st floor" not in [y["floor"] for y in after["no_slab"]]
    assert [q["answer"] for q in after["questions"]] == ["yes"]
