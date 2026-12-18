"""HOW TALL ARE THE FULL-HEIGHT WALLS (Roy, 2026-12-18): options from the drawings, a person picks, SF only after.
Run alone: python -m pytest tests/test_deck_height.py"""
from datetime import datetime, timezone
from fractions import Fraction

import pytest

from lib import plan_deck_height as dh
from lib import plan_takeoff_trades as T


def rec(quote, sheet="A-401.00", title="WALLS AND FLOOR SCHEDULE", bbox=None, rt="text", tier="text_layer", page="p1"):
    return {"quote": quote, "sheet_number": sheet, "sheet_title": title, "bbox": bbox, "record_type": rt,
            "tier": tier, "source": tier, "page_id": page, "page_number": 1, "file_id": "f", "file_hash": "h"}


WALL = '2 LAYER OF 5/8" TYPE \'X\' GYPSUM WALL BOARD EACH SIDE SLAB TO UNDERSIDE OF DECK (SCRIBE PIT PENETRATION)'
LEGEND = [rec("2HR FIRE RATED DRYWALL ASSEMBLY", bbox=[100, 90, 260, 100]),
          rec(WALL, bbox=[175, 140, 380, 157]),
          rec("P1A", bbox=[100, 360, 114, 370])]
IV = lambda frm, to, inches, ft=None, tt=None: {"from": frm, "to": to, "from_token": ft, "to_token": tt,
                                                 "inches": Fraction(inches), "text": dh.f2f.feet_inches(Fraction(inches))}
LEVELS = {"sheet": "A-302.00", "title": "SECTION", "levels": [], "intervals": [
    IV("ELEVATOR PIT", "1ST FLOOR", 66, None, "FLOOR_1"),
    IV("1ST FLOOR", "2ND FLOOR", 124, "FLOOR_1", "FLOOR_2"),
    IV("2ND FLOOR", "3RD FLOOR", 124, "FLOOR_2", "FLOOR_3"),
    IV("7TH FLOOR", "ROOF", 124, "FLOOR_7", "ROOF")]}
SLABS = [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN"),
         rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', rt="schedule", tier="schedule_cell"),
         rec('FLOOR TYPE: ROOF WITH TERRACE TILES | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', rt="schedule", tier="schedule_cell"),
         rec('FLOOR TYPE: PROPOSED SLAB-ON-GRADE | DESCRIPTION: 4" IN-CAST MONOLITHIC SLAB', rt="schedule", tier="schedule_cell")]


def test_only_a_slab_to_deck_assembly_is_a_full_height_type():
    t = dh.full_height_types(LEGEND)
    assert len(t) == 1 and t[0]["tags"] == ["P1A"] and t[0]["layers_per_side"] == 2 and t[0]["each_side"]
    ceiling = [rec('2 LAYERS OF 5/8" TYPE \'X\' GYPSUM WALL BOARD UNDERSIDE OF DECK', bbox=[1, 2, 3, 4])]
    assert dh.full_height_types(ceiling) == []                      # a ceiling board is not a wall
    assert dh.full_height_types([dict(r, sheet_title="DETAILS") for r in LEGEND]) == []   # not a wall-type sheet


def test_slab_on_grade_is_never_a_floors_slab():
    kinds = {(f["kind"], float(f["inches"])) for f in dh.slab_facts(SLABS)}
    assert kinds == {("floor", 8.0), ("floor", 8.5), ("roof", 8.5)}


def test_options_are_floor_to_floor_less_each_distinct_slab_with_the_sheets():
    qs = dh.build_questions("p", LEVELS, dh.slab_facts(SLABS), dh.full_height_types(LEGEND))["questions"]
    by = {q["floor"]: q for q in qs}
    third = by["2nd floor"]
    assert [o["text"] for o in third["options"]] == ["9'-8\"", "9'-7 1/2\""]
    assert "10'-4\" floor to floor, 8\" slab per S-202.00" in third["options"][0]["cite"]
    assert [o["text"] for o in by["7th floor"]["options"]] == ["9'-7 1/2\""]     # one candidate: still asked
    assert len(qs) == 3 and not any("pit" in f for f in by)                   # the pit is not a floor


def test_no_full_height_type_no_question_and_ceiling_walls_stay_refused():
    r = dh.build_questions("p", LEVELS, dh.slab_facts(SLABS), [])
    assert r["questions"] == [] and dh.NO_CEILING_HEIGHT in r["why_none"]


def test_floor_without_a_printed_slab_is_not_asked_and_says_why():
    r = dh.build_questions("p", LEVELS, [f for f in dh.slab_facts(SLABS) if f["kind"] != "roof"], dh.full_height_types(LEGEND))
    assert any("7th floor" in n["floor"] for n in r["not_asked"]) or any("7th" in n["floor"] for n in r["not_asked"])


def test_nothing_is_picked_by_default_and_a_typed_height_is_refused():
    q = dh.build_questions("p", LEVELS, dh.slab_facts(SLABS), dh.full_height_types(LEGEND))["questions"][1]
    pq = dh.person_question(q, {})
    assert pq["answer"] is None and pq["picked_option"] is None
    now = datetime.now(timezone.utc)
    with pytest.raises(ValueError):
        dh.make_answer("p", "c", q, "9'-9\"", user_id="u", name="N", role="pm", now=now)
    a = dh.make_answer("p", "c", q, "o1", user_id="u", name="Ann", role="pm", now=now)
    assert a["picked_text"] == "9'-8\"" and a["answered_by_name"] == "Ann" and a["answered_by_role"] == "Project Manager"
    assert dh.applied(q, {q["id"]: a}) is a
    assert dh.applied(dict(q, input_hash="other"), {q["id"]: a}) is None      # the drawings changed: not applied
    ns = dh.make_answer("p", "c", q, dh.NOT_SURE, user_id="u", name="Ann", role="pm", now=now)
    assert dh.applied(q, {q["id"]: ns}) is None


def _pick(floor="2nd floor"):
    types = dh.full_height_types(LEGEND)
    qs = dh.build_questions("p", LEVELS, dh.slab_facts(SLABS), types)["questions"]
    q = next(x for x in qs if x["floor"] == floor)
    a = dh.make_answer("p", "c", q, "o1", user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 18, tzinfo=timezone.utc))
    return types, qs, {q["id"]: a}


def test_square_feet_only_after_a_pick_with_the_arithmetic_and_the_label():
    types, qs, answers = _pick()
    w = {"item": "Wall type P1A", "wall_type": "P1A", "level": "SECOND FLOOR PLAN", "track": "t", "sheet": "A-102",
         "gross_lf": 100.0, "net_lf": 90.0}
    assert dh.wall_square_feet([w], qs, {}, types) == []                     # never before an answer
    got = {g["basis"]: g for g in dh.wall_square_feet([w], qs, answers, types)}
    h = 9 + 8 / 12
    assert got["Framing wall area (full height)"]["qty"] == round(100 * h, 2)
    assert got["Sheetrock, one side (full height)"]["qty"] == round(90 * h * 2, 2)
    assert got["Sheetrock, both sides (full height)"]["qty"] == round(90 * h * 4, 2)
    assert "height picked by Ann, Project Manager, Dec 18, 2026, from the drawings' options" in got["Framing wall area (full height)"]["note"]
    other = dict(w, level="FIRST FLOOR PLAN")
    assert dh.wall_square_feet([other], qs, answers, types) == []            # another floor has no pick
    unmeasured = dh.wall_square_feet([dict(w, gross_lf=None, net_lf=None)], qs, answers, types)
    assert all(g["qty"] is None and g["state"] == dh.WAITING for g in unmeasured)


def test_takeoff_lines_carry_a_pick_and_everything_else_stays_refused():
    types, qs, answers = _pick()
    deck = {"questions": qs, "answers": answers, "types": types}
    a = {"gross": 100.0, "net": 90.0, "n": 1, "file": "AR.pdf", "page": 3}
    k = ("the filed set", "filed", "A-102", "SECOND FLOOR PLAN", "P1A")
    lines, refused = [], []
    T._square_feet({k: a}, lines, refused, None, (), {}, deck)
    assert sorted(l.basis for l in lines) == ["Framing wall area (full height)", "Sheetrock, both sides (full height)",
                                              "Sheetrock, one side (full height)"] and all(l.unit == "SF" for l in lines)
    assert not refused
    lines, refused = [], []
    T._square_feet({k: a}, lines, refused, None, (), {}, None)               # no deck input: as before
    assert not lines and {r.reason for r in refused} == {T.SF_REFUSED}
    lines, refused = [], []
    T._square_feet({k: dict(a)}, lines, refused, None, (), {}, {"questions": qs, "answers": {}, "types": types})
    assert not lines and len(refused) == 2
    k2 = (k[0], k[1], k[2], k[3], "P9")                                      # a wall type the legend does not run to the deck
    lines, refused = [], []
    T._square_feet({k2: a}, lines, refused, None, (), {}, deck)
    assert not lines and len(refused) == 2
