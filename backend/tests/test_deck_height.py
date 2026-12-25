"""HOW TALL ARE THE FULL-HEIGHT WALLS (Roy, 2026-12-18; updated 2026-12-21): the structural plans settle the slab where they
print it (no one asked, the architect's other figure is a contradiction), a person answers only what they cannot, SF after.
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
SLABS = [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202"),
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


def _shows_height(opt, height, pq=None):
    """A button never names a bare height: it names the slab, with the height in its small words; on a one-figure screen
    (a conflict too) the height is in the one line above the buttons."""
    return (opt["label"] == height or f"Walls would be {height}." in opt["detail"]
            or bool(pq and pq["one_figure"] and height in pq["where"]))


def _qs(slabs=SLABS, types=None):
    return {q["floor"]: q for q in dh.build_questions("p", LEVELS, dh.slab_facts(slabs), types or dh.full_height_types(LEGEND))["questions"]}


def _pick(floor="2nd floor"):
    """THE HEIGHT A PERSON CONFIRMED for `floor` (2026-12-22: a slab is always confirmed): the questions, the types and
    the one answer - "o1" on the ask that covers that floor (its proposal, Yes). Shared by the column takeoff tests."""
    types = dh.full_height_types(LEGEND)
    qs = list(_qs().values())
    ask = next(a for a in dh.plan_asks("p", qs, {})["asks"] if floor in (a.get("floors") or [a.get("floor")]))
    a = dh.make_answer("p", "c", ask, "o1", user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 18, tzinfo=timezone.utc))
    return types, qs, {a["_id"]: a}


def _pick_doc(q, inches, name="Roy", against=None, at=datetime(2026, 12, 20, 12, tzinfo=timezone.utc)):
    return {"_id": "old-" + q["id"], "answer": dh.PICK, "picked_inches": inches, "picked_text": dh.f2f.feet_inches(Fraction(inches).limit_denominator(16)),
            "level_token": q["level_token"], "level": q["level"], "answered_by_name": name, "answered_by_role": "Admin",
            "answered_at": at, "input_hash": "from-an-older-reading", "against_structural_in": against,
            "evidence": {dh.floor_key(q): q["evidence"]}, "picked_slab_in": q["floor_to_floor_in"] - inches}          # given while the drawings showed what they show now


def _pick(floor):
    """(full-height types, questions, answers) with `floor`'s height confirmed by a person (read by the column tests too)."""
    types, qs = dh.full_height_types(LEGEND), list(_qs().values())
    ask = next(a for a in dh.plan_asks("p", qs, {})["asks"] if a["floor"] == "the " + floor)
    y = dh.make_answer("p", "c", ask, "o1", user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 22, 12, tzinfo=timezone.utc))
    return types, qs, {y["_id"]: y}


def test_the_structural_plan_PROPOSES_the_slab_and_a_person_confirms_it():
    qs = _qs()
    second = qs["2nd floor"]                                   # the slab above it is the 3rd floor's: S-202.00
    assert second["state"] == "settled" and second["settled"]["text"] == "9'-8\"" and second["settled"]["slab_in"] == 8.0
    prov = second["settled"]["provenance"]
    assert "worked out from the drawings" in prov and "10'-4\" floor to floor (A-302.00)" in prov and "S-202.00" in prov
    assert "architect prints 8.5\" (A-401.00)" in prov and "structural figure is used" in prov
    plan = dh.plan_asks("p", list(qs.values()), {})
    assert plan["settled"] == []                                                # nothing settles silently (Roy, 2026-12-22)
    conf = [a for a in plan["asks"] if a.get("proposal")]
    assert [a["floor"] for a in conf] == ["the 2nd floor"] and dh.applied(second, {}) is None
    y = dh.make_answer("p", "c", conf[0], "o1", user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 22, 12, tzinfo=timezone.utc))
    assert dh.applied(second, {y["_id"]: y})["height_in"] == 116.0 and dh.resolve(second, {y["_id"]: y})["state"] == "confirmed"


def test_a_structural_note_read_from_a_picture_never_settles_by_itself():
    pic = [dict(r, tier="vision_read", source="vision") if r["sheet_number"] == "S-202.00" else r for r in SLABS]
    second = _qs(pic)["2nd floor"]
    assert second["state"] == "ask" and second["settled"] is None and dh.applied(second, {}) is None
    assert [x["proof"] for x in second["struct"]] == [False]
    # a person's pick that AGREES with the picture-read figure is the second source: it stands
    a = _pick_doc(second, 116.0)
    r = dh.resolve(second, {a["_id"]: a})
    assert r["state"] == "corroborated" and "the structural plan agrees" in r["answer"]["provenance"]
    # ... one that differs is a conflict: neither is applied
    b = _pick_doc(second, 115.5)
    assert dh.resolve(second, {b["_id"]: b})["state"] == "conflict" and dh.applied(second, {b["_id"]: b}) is None


def test_a_title_naming_several_floors_covers_each_and_slab_on_grade_is_never_one():
    rows = SLABS + [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-204.00", "5TH-7TH FLOOR FRAMING PLAN", page="s204")]
    got = _qs(rows)
    assert got["7th floor"]["state"] == "ask"       # S-204 frames the slabs of floors 5, 6, 7: the 7th floor's roof is not one of them
    lv = dict(LEVELS, intervals=LEVELS["intervals"] + [IV("4TH FLOOR", "5TH FLOOR", 124, "FLOOR_4", "FLOOR_5"),
                                                         IV("6TH FLOOR", "7TH FLOOR", 124, "FLOOR_6", "FLOOR_7")])
    qs = {q["floor"]: q for q in dh.build_questions("p", lv, dh.slab_facts(rows), dh.full_height_types(LEGEND))["questions"]}
    assert qs["4th floor"]["state"] == "settled" and qs["6th floor"]["state"] == "settled"
    assert "S-204.00" in qs["6th floor"]["settled"]["provenance"]


def test_a_place_the_plan_notes_otherwise_is_said_and_the_general_figure_is_not_claimed_there():
    rows = SLABS + [rec('10" THK. SLAB AT TRANSFER BEAMS', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202")]
    st = _qs(rows)["2nd floor"]["settled"]
    assert st["slab_in"] == 8.0 and [o["inches"] for o in st["others"]] == [10.0]
    assert "also prints 10\" for part of the slab, so 8\" is not claimed for that part" in st["provenance"]
    # a note that does not START at "SLAB THICKNESS" ("BALCONY SLAB THICKNESS: 6"") is not the plan's general figure: it is asked
    # and listed, never read as a thickness (the closed template is anchored)
    balcony = rec('BALCONY SLAB THICKNESS: 6"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202")
    facts, lost = dh.slab_facts_ex([balcony])
    assert facts == [] and [u["why"] for u in lost] == ["note"]
    assert _qs(SLABS + [balcony])["2nd floor"]["settled"]["slab_in"] == 8.0


def test_two_structural_sheets_that_differ_settle_nothing():
    rows = SLABS + [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 9"', "S-299.00", "3RD FLOOR FRAMING PLAN", page="s299")]
    assert _qs(rows)["2nd floor"]["state"] == "ask"


def test_floors_with_no_structural_figure_are_asked_ONCE_for_all_that_offer_the_same_heights():
    qs = _qs()
    plan = dh.plan_asks("p", list(qs.values()), {})
    # ruled 2026-12-22: nothing was read for either floor, so they are never one question because their options match
    assert [a["floor_keys"] for a in plan["asks"] if not a.get("proposal")] == [["1ST FLOOR#1"], ["7TH FLOOR#1"]]
    g = dh.group_question("p", [qs["1st floor"], qs["7th floor"]])
    assert g["group"] and g["floor_keys"] == ["1ST FLOOR#1", "7TH FLOOR#1"] and g["floor"] == "floors 1 and 7"
    pq = dh.person_question(g, {}, 1, 1)
    # ONE height is all the drawings give for them: a confirmation, not a pick (on the production path, through plan_asks)
    assert pq["confirm"] is True and pq["question"] == 'Floors 1 and 7: 8.5" slab, read from A-401.00. Correct?'
    assert pq["where"].startswith("Then the full-height walls are 9'-7 1/2\" (floor to floor ")
    assert [o["label"] for o in pq["options"]] == ['Yes, 8.5" slab']
    a = dh.make_answer("p", "c", g, "o1", user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 21, 12, tzinfo=timezone.utc))
    assert a["floor_keys"] == ["1ST FLOOR#1", "7TH FLOOR#1"] and a["group"]
    ans = {a["_id"]: a}
    assert dh.applied(qs["1st floor"], ans)["height_in"] == 115.5 and dh.applied(qs["7th floor"], ans)["height_in"] == 115.5
    assert [a["floor"] for a in dh.plan_asks("p", list(qs.values()), ans)["asks"]] == ["the 2nd floor"]   # one answer covered both; the proposal remains


def test_a_stored_pick_equal_to_the_structural_result_is_kept_and_the_structural_result_used():
    second = _qs()["2nd floor"]
    a = _pick_doc(second, 116.0)
    r = dh.resolve(second, {a["_id"]: a})
    assert r["state"] == "confirmed" and r["pick"]["raw"] is a and r["pick"]["height_in"] == 116.0
    assert "the 9'-8\" that Roy picked on Dec 20, 2026 is the same, and stays on record" in r["answer"]["provenance"]


def test_a_stored_pick_that_differs_is_never_overridden_silently_both_are_shown_and_neither_is_applied():
    second = _qs()["2nd floor"]
    a = _pick_doc(second, 115.5)                       # the architect's 8.5" slab
    ans = {a["_id"]: a}
    assert dh.resolve(second, ans)["state"] == "conflict" and dh.applied(second, ans) is None
    plan = dh.plan_asks("p", [second], ans)
    c = plan["asks"][0]
    assert c["conflict"] and [o["role"] for o in c["options"]] == ["structural", "pick"]
    assert [o["text"] for o in c["options"]] == ["9'-8\"", "9'-7 1/2\""]
    pq = dh.person_question(c, ans, 1, 1)
    assert pq["one_figure"] and pq["where"].startswith('Roy answered 8.5" on Dec 20.') and "Roy's answer: 8.5\"" in pq["read_note"]
    assert [(o["label"], o["proposed"], o["keep"]) for o in pq["options"]] == [('Yes, 8" slab', True, False), ('No, keep 8.5"', False, True)]
    assert pq["buttons"] == {"not_sure": "Not sure"}
    assert a["picked_inches"] == 115.5              # the stored row is untouched
    # choosing the structural height settles it; choosing the earlier pick AFTER seeing both is kept, not asked again
    now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    s_ = dh.make_answer("p", "c", c, "o1", user_id="u", name="Ann", role="pm", now=now)
    assert dh.resolve(second, {**ans, s_["_id"]: s_})["state"] == "confirmed"
    k_ = dh.make_answer("p", "c", c, "o2", user_id="u", name="Ann", role="pm", now=now)
    r = dh.resolve(second, {**ans, k_["_id"]: k_})
    assert r["state"] == "decided" and r["answer"]["height_in"] == 115.5 and "after being shown the structural plan" in r["answer"]["provenance"]
    assert dh.plan_asks("p", [second], {**ans, k_["_id"]: k_})["asks"] == []
    n_ = dh.make_answer("p", "c", c, dh.NOT_SURE, user_id="u", name="Ann", role="pm", now=now)
    assert dh.resolve(second, {**ans, n_["_id"]: n_})["state"] == "conflict"


def test_a_pick_with_no_structural_figure_still_stands_while_it_is_one_of_the_offered_heights():
    first = _qs()["1st floor"]
    a = _pick_doc(first, 115.5)
    assert dh.resolve(first, {a["_id"]: a})["state"] == "picked"
    b = _pick_doc(first, 114.0)                         # not an offered height any more
    assert dh.resolve(first, {b["_id"]: b})["state"] == "ask"


def test_slab_on_grade_is_kept_out_of_every_option_and_an_unplaced_or_joist_line_is_never_offered():
    extra = SLABS + [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 4"', "S-200.00", "1ST FLOOR FRAMING PLAN", page="s200"),
                     rec('FLOOR TYPE: FLOOR ABOVE OPEN AREA | DESCRIPTION: 10" IN-CAST MONOLITHIC SLAB', rt="schedule", tier="schedule_cell"),
                     rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 10" C-JOISTS', rt="schedule", tier="schedule_cell"),
                     rec('SLAB THICKNESS AT FLOOR, U.O.N.: 6"', "S-900.00", "GENERAL NOTES", page="s900")]
    qs = _qs(extra)
    every = {o["slab_in"] for q in qs.values() for o in q["options"]}
    assert every == {8.0, 8.5}
    only_joists = [rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 10" C-JOISTS', rt="schedule", tier="schedule_cell")]
    r = dh.build_questions("p", LEVELS, dh.slab_facts(only_joists), dh.full_height_types(LEGEND))
    assert r["questions"] == [] and "no printed slab or deck thickness" in r["why_none"]


def test_no_full_height_type_no_question_and_ceiling_walls_stay_refused():
    r = dh.build_questions("p", LEVELS, dh.slab_facts(SLABS), [])
    assert r["questions"] == [] and dh.NO_CEILING_HEIGHT in r["why_none"]


def test_floor_without_a_printed_slab_is_not_asked_and_says_why():
    r = dh.build_questions("p", LEVELS, [f for f in dh.slab_facts(SLABS) if f["kind"] != "roof"], dh.full_height_types(LEGEND))
    assert any("7th" in n["floor"] for n in r["not_asked"])


def test_nothing_is_picked_by_default_and_a_typed_height_is_refused():
    g = dh.group_question("p", [_qs()["1st floor"], _qs()["7th floor"]])
    pq = dh.person_question(g, {})
    assert pq["answer"] is None and pq["picked_option"] is None
    now = datetime.now(timezone.utc)
    with pytest.raises(ValueError):
        dh.make_answer("p", "c", g, "9'-9\"", user_id="u", name="N", role="pm", now=now)
    ns = dh.make_answer("p", "c", g, dh.NOT_SURE, user_id="u", name="Ann", role="pm", now=now)
    assert dh.applied(_qs()["1st floor"], {ns["_id"]: ns}) is None


def test_square_feet_for_a_settled_floor_carry_the_arithmetic_and_both_sheets():
    qs = list(_qs().values())
    types = dh.full_height_types(LEGEND)
    w = {"item": "Wall type P1A", "wall_type": "P1A", "level": "SECOND FLOOR PLAN", "track": "t", "sheet": "A-102",
         "gross_lf": 100.0, "net_lf": 90.0}
    assert dh.wall_square_feet([w], qs, {}, types) == []                            # a proposal is not counted until a person confirms it
    conf = dh.plan_asks("p", qs, {})["asks"]
    y = dh.make_answer("p", "c", next(a for a in conf if a.get("proposal")), "o1", user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 22, 12, tzinfo=timezone.utc))
    ys = {y["_id"]: y}
    got = {g["basis"]: g for g in dh.wall_square_feet([w], qs, ys, types)}
    h = 9 + 8 / 12
    assert got["Framing wall area (full height)"]["qty"] == round(100 * h, 2)
    board = got["Sheetrock board (full height, as the assembly prints it)"]
    assert board["qty"] == round(90 * h * 4, 2) and "= 3,480.00 SF" in board["arithmetic"]
    note = got["Framing wall area (full height)"]["note"]
    assert "A-302.00" in note and "S-202.00" in note and "worked out from the drawings" in note and "picked by" not in note
    assert dh.wall_square_feet([dict(w, level="FIRST FLOOR PLAN")], qs, ys, types) == []     # asked, never answered
    unmeasured = dh.wall_square_feet([dict(w, gross_lf=None, net_lf=None)], qs, ys, types)
    assert all(g["qty"] is None and g["state"] == dh.WAITING for g in unmeasured)
    # a floor in conflict makes no square feet at all
    a = _pick_doc(qs[1], 115.5)
    assert dh.wall_square_feet([w], qs, {a["_id"]: a}, types) == []


def test_square_feet_after_a_pick_still_say_who_picked():
    qs = list(_qs().values())
    types = dh.full_height_types(LEGEND)
    first = _qs()["1st floor"]
    a = dh.make_answer("p", "c", dh.plan_asks("p", qs, {})["asks"][0], "o1", user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 18, 12, tzinfo=timezone.utc))
    w = {"item": "Wall type P1A", "wall_type": "P1A", "level": "FIRST FLOOR PLAN", "track": "t", "sheet": "A-102", "gross_lf": 100.0, "net_lf": 90.0}
    got = dh.wall_square_feet([w], qs, {a["_id"]: a}, types)
    assert all("height picked by Ann, Project Manager, Dec 18, 2026, from the drawings' options" in g["note"] for g in got)
    assert first["level_token"] == "FLOOR_1"


def test_takeoff_lines_carry_the_settled_height_and_everything_else_stays_refused():
    qs = list(_qs().values())
    types = dh.full_height_types(LEGEND)
    deck0 = {"questions": qs, "answers": {}, "types": types}
    a = {"gross": 100.0, "net": 90.0, "n": 1, "file": "AR.pdf", "page": 3}
    k = ("the filed set", "filed", "A-102", "SECOND FLOOR PLAN", "P1A")
    lines, refused = [], []
    T._square_feet({k: a}, lines, refused, None, (), {}, deck0)
    assert not lines and len(refused) == 2                                   # a proposal is never counted
    y = dh.make_answer("p", "c", next(q_ for q_ in dh.plan_asks("p", qs, {})["asks"] if q_.get("proposal")), "o1", user_id="u", name="Ann", role="pm",
                       now=datetime(2026, 12, 22, 12, tzinfo=timezone.utc))
    deck = {"questions": qs, "answers": {y["_id"]: y}, "types": types}
    lines, refused = [], []
    T._square_feet({k: a}, lines, refused, None, (), {}, deck)
    assert sorted(l.basis for l in lines) == ["Framing wall area (full height)",
                                              "Sheetrock board (full height, as the assembly prints it)"] and all(l.unit == "SF" for l in lines)
    assert all("worked out from the drawings (floor to floor less the structural slab)" in l.method for l in lines) and not refused
    lines, refused = [], []
    T._square_feet({k: a}, lines, refused, None, (), {}, None)               # no deck input: as before
    assert not lines and {r.reason for r in refused} == {T.SF_REFUSED}
    k1 = (k[0], k[1], k[2], "FIRST FLOOR PLAN", "P1A")                         # asked, not answered: refused
    lines, refused = [], []
    T._square_feet({k1: dict(a)}, lines, refused, None, (), {}, deck)
    assert not lines and len(refused) == 2
    k2 = (k[0], k[1], k[2], k[3], "P9")                                      # a wall type the legend does not run to the deck
    lines, refused = [], []
    T._square_feet({k2: a}, lines, refused, None, (), {}, deck)
    assert not lines and len(refused) == 2


def test_the_walls_headline_says_how_many_floors_have_a_known_height():
    from lib import plan_takeoff_plain as PL
    nc = [PL.NotChecked("filed", "Walls", "Wall square feet: the wall height comes from the ceiling height", 3, "gap")]
    p = PL.Plain([], nc, None)
    walls = lambda h: next(t["text"] for t in PL.tallies(p, h) if t["trade"] == "Walls")
    assert walls(None) == PL.tallies(p)[0]["text"] and "heights picked" not in walls(None)    # nothing asked: unchanged
    assert walls({"picked": 0, "floors": 9}).endswith("; heights picked for 0 of 9 floors.")
    assert walls({"picked": 1, "floors": 1}).endswith("; heights picked for 1 of 1 floor.")
    assert walls({"picked": 2, "settled": 3, "waiting": 1, "floors": 6}).endswith(
        "; heights known for 5 of 6 floors (3 from the structural plans, 2 picked); 1 still need an answer.")


# ── the contradiction: the structural slab against the architect's, grouped ──

def test_the_slab_contradiction_is_one_item_per_difference_not_one_per_floor():
    from lib import plan_disagree as D
    rows = SLABS + [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-203.00", "4TH FLOOR FRAMING PLAN", page="s203"),
                    rec('SLAB THICKNESS AT FLOOR, U.O.N.: 10"', "S-205.00", "ROOF FRAMING PLAN", page="s205", tier="vision_read"),
                    rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB | UL DESIGN: UL DESIGN #D502 | FIRE RATING: 4 HR RATED',
                        "A-401.00", rt="schedule", tier="schedule_cell", page="a401")]
    facts = dh.slab_facts(rows)
    lv = dict(LEVELS, intervals=LEVELS["intervals"] + [IV("3RD FLOOR", "4TH FLOOR", 124, "FLOOR_3", "FLOOR_4")])
    items = D.slab_findings(lv, facts)
    assert len(items) == 2                                   # floors 3 and 4 together; the roof apart
    fl, roof = items
    assert fl["kind"] == D.KIND_SLAB and fl["sentence"].startswith('Not used yet: the structural plans say 8" on floors 3 and 4 (S-202.00 and S-203.00)')
    assert 'Disagrees: the architect\'s floor assembly says 8.5" (A-401.00).' in fl["sentence"]
    assert fl["sentence"].endswith("Ask the architect or engineer to correct one.") and len(fl["sentence"].split(". ")) <= 4
    assert 'A fact to check: the architect\'s 4 hour fire-rated floor assembly (UL design D502) is described with the 8.5" slab.' in fl["more"]
    assert "should" not in fl["more"] and "pass" not in fl["more"]       # a fact, not an opinion
    assert roof["sentence"].startswith('Not used yet: the structural plans say 10" on the roof (S-205.00, read from the picture)')
    assert "a person is asked" in roof["sentence"]
    assert [p["sheet"] for p in fl["places"]] == ["S-202.00", "S-203.00", "A-401.00"] and fl["places"][-1]["role"] == "flagged"
    assert fl["key"] != roof["key"]


def test_no_contradiction_where_the_sheets_agree_or_only_one_prints_a_figure():
    from lib import plan_disagree as D
    agree = [r for r in SLABS if "8.5" not in r["quote"]] + [rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8" IN-CAST MONOLITHIC SLAB', rt="schedule", tier="schedule_cell", page="a401")]
    assert D.slab_findings(LEVELS, dh.slab_facts(agree)) == []
    assert D.slab_findings(LEVELS, dh.slab_facts([r for r in SLABS if r["sheet_number"] != "S-202.00"])) == []   # no structural figure: nothing to contradict
    assert D.slab_findings(None, dh.slab_facts(SLABS)) == []


# ── a picture-read structural note is settled by a second source (2026-12-21) ──

A501_ROOF = rec('10" IN-CAST MONOLITHIC SLAB VAPOR BARRIER/AIR SEAL MEMBRANE', "A-501.00", "WALL SECTIONS", bbox=[10, 10, 90, 20], page="a501")
A501_SL4 = rec("SL-4", "A-501.00", "WALL SECTIONS", bbox=[40, 60, 60, 70], page="a501")
A501_FLOOR = rec('8" IN-CAST MONOLITHIC SLAB SOUND BLANKET', "A-501.00", "WALL SECTIONS", bbox=[110, 10, 190, 20], page="a501")
A501_SL3 = rec("SL-3", "A-501.00", "WALL SECTIONS", bbox=[140, 60, 160, 70], page="a501")
A401_SL = [rec('SL3 | FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', "A-401.00", rt="schedule", tier="schedule_cell", page="a401"),
           rec('SL4 | FLOOR TYPE: ROOF WITH TERRACE TILES | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', "A-401.00", rt="schedule", tier="schedule_cell", page="a401")]
ROOF_NOTE = rec('SLAB THICKNESS AT FLOOR, U.O.N.: 10"', "S-205.00", "ROOF FRAMING PLAN", page="s205", rt="note", tier="vision_read")
S7 = lambda *extra: dh.slab_facts([ROOF_NOTE, *A401_SL, *extra])


def _seventh(extra):
    qs = dh.build_questions("p", LEVELS, S7(*extra), dh.full_height_types(LEGEND))["questions"]
    return next(q for q in qs if q["floor"] == "7th floor")


def test_a_callout_row_is_never_the_sheets_own_text_whatever_its_tier_says():
    f = dh.slab_facts([rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", rt="callout", page="s202")])[0]
    assert f["tier"] == "text_layer" and f["record_type"] == "callout" and not dh.is_proof(f)


def test_a_callout_structural_note_alone_settles_nothing():
    rows = [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", rt="callout", page="s202")] + SLABS[1:]
    q = _qs(rows)["2nd floor"]
    assert q["state"] == "ask" and q["settled"] is None


def test_the_picture_read_roof_note_and_the_architects_detail_agree_so_the_7th_floor_is_settled_not_asked():
    q = _seventh([A501_ROOF, A501_SL4])
    assert q["state"] == "settled" and q["settled"]["text"] == "9'-6\"" and q["settled"]["second_source"] == ["A-501.00"]
    assert "the architect's detail (A-501.00) prints the same 10\"" in q["settled"]["provenance"]
    assert [a["proposal"] for a in dh.plan_asks("p", [q], {})["asks"]] == [True]        # still confirmed by a person


def test_a_different_earlier_pick_is_never_overridden_even_when_two_sheets_agree():
    q = _seventh([A501_ROOF, A501_SL4])
    a = _pick_doc(q, 115.5)                                     # 9'-7 1/2"
    before = dict(a)
    r = dh.resolve(q, {a["_id"]: a})
    assert r["state"] == "conflict" and r["answer"] is None and r["pick"]["raw"] is a and a == before     # a person's answer is never silently replaced


def test_a_picture_read_figure_with_no_second_source_and_a_different_pick_still_asks():
    q = _seventh([])                                           # the architect prints 8.5", not 10"
    assert q["state"] == "ask"
    a = _pick_doc(q, 115.5)
    assert dh.resolve(q, {a["_id"]: a})["state"] == "conflict"
    # a detail that prints a DIFFERENT thickness is not a second source either
    q2 = _seventh([dict(A501_ROOF, quote='9" IN-CAST MONOLITHIC SLAB'), A501_SL4])
    assert q2["state"] == "ask"


def test_a_callout_note_is_settled_by_the_architects_text_for_the_same_slab():
    rows = [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", rt="callout", page="s202"),
            *SLABS[1:], *A401_SL, A501_FLOOR, A501_SL3]
    q = _qs(rows)["2nd floor"]
    assert q["state"] == "settled" and q["settled"]["text"] == "9'-8\"" and q["settled"]["second_source"] == ["A-501.00"]
    assert "A-401.00" in q["settled"]["provenance"]            # the architect's other figure is still listed as a disagreement
    # another floor is never inferred from this one: the 1st floor has no structural note of its own
    assert _qs(rows)["1st floor"]["state"] == "ask"


# ── the picture of a structural note is a zoom on the notes box, not the whole sheet ──

GRID = rec("Schedule 1 | | | REINFORCEMENT LEGEND: AB AT | (readings disagree)", "S-205.00", "ROOF FRAMING PLAN", bbox=[2066, 124, 2371, 1035],
           rt="schedule", tier="ocr_grid_cell", page="s205")


def test_a_structural_note_carries_the_stored_position_of_its_notes_box():
    f = dh.slab_facts([ROOF_NOTE, GRID])[0]
    x0, y0, x1, y1 = f["region"]
    assert x0 < 2066 and x1 > 2371 and 124 + 0.5 * (1035 - 124) < y0 < 1035 and y1 > 1035       # the lower part of the grid
    assert y1 - y0 < 400                                                                         # a zoom, not the whole box
    assert dh.slab_facts([ROOF_NOTE])[0]["region"] is None                                       # no stored grid: no guess
    other = dict(GRID, page_id="another-page")
    assert dh.slab_facts([ROOF_NOTE, other])[0]["region"] is None                                # never another page's grid


def test_the_crop_zooms_on_the_region_when_the_words_are_not_in_the_text_layer():
    class Pg:
        width, height, directed_word_boxes = 2592.0, 1728.0, []

        def __init__(self):
            self.clip = None

        def render(self, clip, dpi):
            from PIL import Image
            self.clip = clip
            return Image.new("RGB", (int((clip[2] - clip[0]) * dpi / 72), int((clip[3] - clip[1]) * dpi / 72)), "white")
    zoom, whole = Pg(), Pg()
    dh.render_crop_info(zoom, 'SLAB THICKNESS AT FLOOR, U.O.N.: 10"', False, [], region=(2056, 763, 2380, 1045))
    assert zoom.clip == (2056.0, 750.0, 2380.0, 1058.0)          # the region, padded one text row (13 pt, no text layer) above and below
    dh.render_crop_info(whole, 'SLAB THICKNESS AT FLOOR, U.O.N.: 10"', False, [])
    assert whole.clip == (0.0, 0.0, 2592.0, 1728.0)                                              # no region: the sheet, as before


def test_a_merged_value_cell_with_no_label_pairing_is_not_a_slab_figure():
    # S-204 on Bailey: one OCR cell holds every VALUE of the notes box, the label cell is a separate, disputed cell
    merged = rec('TOP OF SLAB ELEVATION: SEE PLAN 8" 6000 PSI #5@12" 0.C. SLAB BASIC TOP BARS, U.O.N.: SEE PLAN', "S-204.00",
                 "5TH-7TH FLOOR FRAMING PLAN", rt="schedule", tier="ocr_grid_cell", page="s204")
    label = rec("SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH, U.O.N.: ALL SLAB REINFORCEMENT U.O.N.:", "S-204.00",
                "5TH-7TH FLOOR FRAMING PLAN", rt="schedule", tier="ocr_grid_cell", page="s204")
    assert dh.slab_facts([merged, label]) == []


def test_a_newer_not_sure_on_one_floor_withdraws_the_older_group_pick_for_that_floor():
    """Codex 1: a group pick, then the person sets ONE floor to Not sure: the floor is asked again and no SF is counted
    for it; the other floor of the group keeps the group pick. A Not sure on a conflict question is not a withdrawal
    (neither height was applied)."""
    qs = _qs()
    g = dh.group_question("p", [qs["1st floor"], qs["7th floor"]])
    t0, t1 = datetime(2026, 12, 20, 12, tzinfo=timezone.utc), datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    grp = dh.make_answer("p", "c", g, "o1", user_id="u", name="Ann", role="pm", now=t0)
    first = qs["1st floor"]
    seventh = next((v for k, v in qs.items() if k.startswith("7th")), None)
    answers = {grp["_id"]: grp}
    assert dh.applied(first, answers)["height_in"] == 115.5
    ns = dh.make_answer("p", "c", first, dh.NOT_SURE, user_id="u", name="Bob", role="pm", now=t1)
    answers[ns["_id"]] = ns
    assert dh.applied(first, answers) is None and dh.resolve(first, answers)["state"] == "ask"
    pq = dh.person_question(first, answers)
    assert pq["answer"] == "not_sure"
    if seventh is not None:
        assert dh.applied(seventh, answers)["height_in"] == 115.5          # the other floor is untouched
    # and a newer PICK on the floor beats an older Not sure
    back = dh.make_answer("p", "c", first, "o1", user_id="u", name="Bob", role="pm", now=datetime(2026, 12, 22, 12, tzinfo=timezone.utc))
    answers[back["_id"]] = back
    assert dh.applied(first, answers)["height_in"] == 115.5


def test_a_group_answered_not_sure_comes_back_as_not_sure_after_a_reload():
    """Codex 5: plan_asks rebuilds the same group; its saved Not sure must fill `answer` (the screen counts it as unsure)."""
    g = dh.group_question("p", [_qs()["1st floor"], _qs()["7th floor"]])
    assert g["group"]
    ns = dh.make_answer("p", "c", g, dh.NOT_SURE, user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 21, 12, tzinfo=timezone.utc))
    answers = {ns["_id"]: ns}
    g2 = dh.group_question("p", [_qs()["1st floor"], _qs()["7th floor"]])
    assert g2["id"] == g["id"]
    assert dh.person_question(g2, answers)["answer"] == "not_sure"
    assert dh.person_question(g2, {})["answer"] is None


def test_a_resaved_decided_floor_keeps_its_acknowledgement_until_the_structural_figure_changes():
    second = _qs()["2nd floor"]
    kept = _pick_doc(second, 115.5, against=116.0)                 # chosen after being shown the structural 9'-8"
    answers = {kept["_id"]: kept}
    assert dh.resolve(second, answers)["state"] == "decided"
    # re-save the same height from the plain floor question: pick the option that is 115.5 (a stored copy stands in for it)
    resaved = dict(kept, _id=second["id"], against_structural_slab_in=dh.carry_acknowledgement(second, answers)["against_slab"],
                   answered_at=datetime(2026, 12, 22, 12, tzinfo=timezone.utc))
    assert resaved["against_structural_slab_in"] == 8.0
    both = {kept["_id"]: kept, resaved["_id"]: resaved}
    assert dh.resolve(second, both)["state"] == "decided"
    # the structural figure changes (7"): the acknowledgement no longer matches, the conflict returns
    changed = [dict(r, quote=r["quote"].replace('U.O.N.: 8"', 'U.O.N.: 7"')) for r in SLABS]
    s2 = _qs(changed)["2nd floor"]
    assert dh.resolve(s2, both)["state"] == "conflict"
    assert dh.carry_acknowledgement(s2, both) is s2                # nothing is carried onto a changed figure


def test_every_line_of_the_disagreement_list_matches_what_resolve_did_for_each_floor_it_names():
    """Codex 8: 'Used: ...' on a floor means resolve() applied the structural height there. Two floors with the same figures
    but a different proof must not share a line; asserted as an identity over every floor, in either order."""
    from lib import plan_disagree as D
    lv = dict(LEVELS, intervals=LEVELS["intervals"] + [IV("3RD FLOOR", "4TH FLOOR", 124, "FLOOR_3", "FLOOR_4"),
                                                       IV("4TH FLOOR", "5TH FLOOR", 124, "FLOOR_4", "FLOOR_5")])
    arch = rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', rt="schedule", tier="schedule_cell")
    text8 = lambda n, pg: rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', f"S-20{n}.00", f"{n}TH FLOOR FRAMING PLAN", page=pg)
    pic8 = lambda n, pg: dict(text8(n, pg), tier="vision_read", source="vision")
    for rows in ([arch, text8(3, "s3"), pic8(4, "s4"), pic8(5, "s5")], [arch, pic8(3, "s3"), text8(4, "s4"), text8(5, "s5")]):
        facts = dh.slab_facts(rows)
        built = dh.build_questions("p", lv, facts, dh.full_height_types(LEGEND))
        by_tok = {q["level_token"]: q for q in built["questions"]}
        items = D.slab_findings(lv, facts)
        named = 0
        for it in items:
            toks = it["subject"].rsplit(":", 1)[1].split(",")
            for iv in lv["intervals"]:
                if str(iv.get("to_token")) not in toks or iv.get("from_token") not in by_tok:
                    continue
                named += 1
                applied = dh.resolve(by_tok[iv["from_token"]], {})["state"] == "settled"
                assert it["sentence"].startswith("Used:") == applied, (iv["from_token"], it["sentence"][:80], applied)
        assert named >= 3, named


# ── Codex 11/12: the list's wording is resolve()'s result; record order decides nothing ──

def _identity(rows, lv, answers):
    """Every line of the disagreement list matches resolve() for every floor it names: 'Used:' <=> the height applied
    on that floor IS the structural figure. Returns how many (line, floor) pairs were checked."""
    from lib import plan_disagree as D
    facts = dh.slab_facts(rows)
    built = dh.build_questions("p", lv, facts, dh.full_height_types(LEGEND))
    by_tok = {q["level_token"]: q for q in built["questions"]}
    items = D.slab_findings(lv, facts, built["questions"], answers)
    n = 0
    for it in items:
        toks = it["subject"].rsplit(":", 1)[1].split(",")
        slab = float(it["subject"].split(":")[1])
        for iv in lv["intervals"]:
            if str(iv.get("to_token")) not in toks or iv.get("from_token") not in by_tok:
                continue
            ans = dh.resolve(by_tok[iv["from_token"]], answers)["answer"]
            used = bool(ans) and abs(float(ans["height_in"]) - (float(iv["inches"]) - slab)) < 0.01
            assert it["sentence"].startswith("Used:") == used, (iv["from_token"], it["sentence"][:90], ans and ans["height_in"])
            n += 1
    return n


def test_the_disagreement_list_matches_resolve_in_every_answer_state_and_record_order():
    lv = dict(LEVELS, intervals=LEVELS["intervals"] + [IV("3RD FLOOR", "4TH FLOOR", 124, "FLOOR_3", "FLOOR_4")])
    arch = rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', rt="schedule", tier="schedule_cell")
    text8 = rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202")
    pic8 = dict(rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-203.00", "4TH FLOOR FRAMING PLAN", page="s203"), tier="vision_read", source="vision")
    base = [arch, text8, pic8]
    second = _qs(base)["2nd floor"]
    now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    conflict = dh.conflict_question("p", second, dh.pick_of(_pick_doc(second, 115.5), second))
    states = {
        "none": {},
        "settled (the stored pick equals it)": {"a": _pick_doc(second, 116.0)},
        "conflict, unanswered": {"a": _pick_doc(second, 115.5)},
        "conflict, keep mine": {"a": _pick_doc(second, 115.5), "b": dh.make_answer("p", "c", conflict, "o2", user_id="u", name="A", role="pm", now=now)},
        "conflict, use structural": {"a": _pick_doc(second, 115.5), "b": dh.make_answer("p", "c", conflict, "o1", user_id="u", name="A", role="pm", now=now)},
        "not sure": {"a": dh.make_answer("p", "c", second, dh.NOT_SURE, user_id="u", name="A", role="pm", now=now)},
    }
    for name, answers in states.items():
        for rows in (base, base[::-1]):
            assert _identity(rows, lv, answers) >= 2, name


def test_a_picture_copy_before_the_text_copy_of_the_same_note_keeps_the_proof():
    note_text = rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202")
    note_pic = dict(note_text, tier="vision_read", source="vision")
    arch = SLABS[1]
    out = []
    for rows in ([note_pic, note_text, arch], [note_text, note_pic, arch], [arch, note_pic, note_text], [arch, note_text, note_pic]):
        facts = dh.slab_facts(rows)
        qs = {q["floor"]: q for q in dh.build_questions("p", LEVELS, facts, dh.full_height_types(LEGEND))["questions"]}
        out.append((qs["2nd floor"]["state"], [(f["sheet"], float(f["inches"]), f["tier"]) for f in facts]))
    assert {o[0] for o in out} == {"settled"}, [o[0] for o in out]
    assert len({str(o[1]) for o in out}) == 1, out


# ── the property: list lines, buttons and the applied height always agree, in either record order ──

_T8 = rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202")
_P8 = dict(_T8, tier="vision_read", source="vision")
_S9 = rec('SLAB THICKNESS AT FLOOR, U.O.N.: 9"', "S-203.00", "3RD FLOOR FRAMING PLAN", page="s203")
_S8B = rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-203.00", "3RD FLOOR FRAMING PLAN", page="s203")
_STRUCT = {"none": [], "one proven": [_T8], "one picture-only": [_P8], "two that agree": [_T8, _S8B], "two that differ": [_T8, _S9]}
_T8U = rec('SLAB THICKNESS AT FLOOR: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202")
_P8U = dict(_T8, tier="vision_read", source="vision")           # the picture copy says U.O.N., the text copy does not
_STRUCT["architect plan note only"] = [rec('SLAB THICKNESS AT FLOOR: 8"', "A-103.00", "3RD FLOOR PLAN", page="a103")]
_STRUCT["same figure, text + picture (picture U.O.N.)"] = [_T8U, _P8U]
_STRUCT["same figure, text U.O.N. + picture"] = [_T8, dict(_T8U, tier="vision_read", source="vision")]
_ARCH = {"none": [], "equal": ['8"'], "different": ['8.5"']}
_ANS = ("none", "not sure", "pick = structural", "pick = architect", "kept own height (not offered)")


def _arch_row(t):
    return rec(f'FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: {t} IN-CAST MONOLITHIC SLAB', rt="schedule", tier="schedule_cell")


def _answers_for(kind, floor_q):
    if floor_q is None or kind == "none":
        return {}
    now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    if kind == "not sure":
        a = dh.make_answer("p", "c", floor_q, dh.NOT_SURE, user_id="u", name="A", role="pm", now=now)
        return {a["_id"]: a}
    inches = {"pick = structural": 116.0, "pick = architect": 115.5, "kept own height (not offered)": 117.0}[kind]
    sdeck = [x["deck_in"] for x in floor_q.get("struct") or []]
    a = _pick_doc(floor_q, inches, against=(sdeck[0] if kind.startswith("kept") and sdeck else None))
    return {a["_id"]: a}


def _snapshot(rows, answers_kind, lv=None, tok="FLOOR_2"):
    """Everything a person sees for the 2nd floor and the list, from `rows` in the order given."""
    from lib import plan_disagree as D
    lv = dict(lv or LEVELS)
    facts = dh.slab_facts(rows)
    built = dh.build_questions("p", lv, facts, dh.full_height_types(LEGEND))
    by_tok = {q["level_token"]: q for q in built["questions"]}
    fq = by_tok.get(tok)
    answers = _answers_for(answers_kind, fq)
    items = D.slab_findings(lv, facts, built["questions"], answers)
    plan = dh.plan_asks("p", built["questions"], answers)
    shown = plan["asks"] + [q for q, _r in plan["answered"]]
    pqs = [dh.person_question(dh.with_kept_option(q, answers) if hasattr(dh, "with_kept_option") else q, answers) for q in shown]
    return {"fq": fq, "answers": answers, "items": items, "pqs": pqs, "facts": facts, "built": built, "plan": plan}


def _check(rows, answers_kind, lv=LEVELS, tok="FLOOR_2"):
    s = _snapshot(rows, answers_kind, lv, tok)
    shown_qs = s["plan"]["asks"] + [q for q, _r in s["plan"]["answered"]]
    _every_button_opens_its_own_sheet(shown_qs + s["built"]["questions"])
    fq, answers = s["fq"], s["answers"]
    applied = dh.resolve(fq, answers)["answer"] if fq else None
    H = float(applied["height_in"]) if applied else None
    iv = next(i for i in dh.storey_intervals(lv) if i.get("from_token") == tok)
    figs = [float(iv["inches"]) - x["slab_in"] for x in dh.structural_view(iv, s["facts"])]
    used_lines = []
    for it in s["items"]:
        toks = it["subject"].rsplit(":", 1)[1].split(",")
        if iv["to_token"] not in toks:
            continue
        mine = figs if it["subject"].split(":")[1] == "S" else [float(iv["inches"]) - float(it["subject"].split(":")[1])]
        is_used = it["sentence"].startswith("Used:") or " chose " in it["sentence"]      # two sheets: who chose which
        want = H is not None and any(abs(H - m) < 0.01 for m in mine)
        assert is_used == want, ("list line", it["sentence"][:110], H, mine)
        used_lines.append(is_used)
    for pq in s["pqs"]:
        if pq["answer"] == "yes" and s["fq"] and pq["floor"] == s["fq"]["floor"]:
            opt = next((o for o in pq["options"] if o["id"] == pq["picked_option"]), None)
            assert opt is not None and _shows_height(opt, dh.f2f.feet_inches(Fraction(H).limit_denominator(16)), pq), ("buttons", pq["picked_option"], [(o["id"], o["label"]) for o in pq["options"]], H)
    return s


def _stable(s):
    return (str(sorted(i["sentence"] for i in s["items"])), str([(p["id"], p["answer"], p["picked_option"], [o["label"] for o in p["options"]]) for p in s["pqs"]]),
            str([(f["sheet"], float(f["inches"]), f["tier"]) for f in s["facts"]]))


def test_property_list_buttons_and_applied_height_agree_in_every_combination_and_order():
    n = 0
    shapes = ((LEVELS, "FLOOR_2", "3RD"), (BASE_LEVELS, "FLOOR_1", "2ND"))        # a section with a 2nd floor mark, and a BASE PLANE one
    for lv, tok, above in shapes:
        for sname, srows in _STRUCT.items():
            for aname, arch in _ARCH.items():
                for ans in _ANS:
                    rows = [dict(r, sheet_title=str(r.get("sheet_title")).replace("3RD", above)) for r in srows] + [_arch_row(t) for t in arch]
                    outs = []
                    for order in (rows, rows[::-1]):
                        try:
                            outs.append(_stable(_check(order, ans, lv, tok)))
                        except AssertionError as e:
                            raise AssertionError(f"{tok} / {sname} / arch {aname} / {ans}: {e}")
                    assert outs[0] == outs[1], f"order changes the result: {tok} / {sname} / arch {aname} / {ans}"
                    n += 1
    assert n == 2 * 8 * 3 * 5


# ── the reload property: a saved answer comes back as saved, for every kind of question ──

def _reload_cases():
    """(label, base answers, how to find the question to answer, choice) for every kind of question and every answer."""
    qs = _qs()
    first, second, seventh = qs["1st floor"], qs["2nd floor"], qs["7th floor"]
    now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    group = dh.group_question("p", [first, seventh])
    pick2 = _pick_doc(second, 115.5)
    conflict = dh.conflict_question("p", second, dh.pick_of(pick2, second))
    both = {**{d["_id"]: d for d in (_pick_doc(first, 115.5), _pick_doc(seventh, 115.5))}}
    kept = _pick_doc(second, 117.0, against=116.0)
    cases = []
    for o in group["options"]:
        cases.append((f"group, pick {o['text']}", {}, group, o["id"], o["inches"]))
    cases.append(("group, not sure", {}, group, dh.NOT_SURE, None))
    for o in conflict["options"]:
        cases.append((f"conflict, pick {o['text']}", {pick2["_id"]: pick2}, conflict, o["id"], o["inches"]))
    cases.append(("conflict, not sure", {pick2["_id"]: pick2}, conflict, dh.NOT_SURE, None))
    for o in first["options"]:
        cases.append((f"single floor, pick {o['text']}", dict(both), first, o["id"], o["inches"]))
    cases.append(("single floor, not sure", dict(both), first, dh.NOT_SURE, None))
    base_k = {kept["_id"]: kept}
    sq = dh.with_kept_option(second, base_k)
    for o in sq["options"]:
        cases.append((f"decided floor, pick {o['text']}", dict(base_k), sq, o["id"], o["inches"]))
    cases.append(("decided floor, not sure", dict(base_k), sq, dh.NOT_SURE, None))
    return qs, cases, now


def _reloaded(qs, answers, saved_q):
    plan = dh.plan_asks("p", list(qs.values()), answers)
    shown = plan["asks"] + [q for q, _r in plan["answered"]]
    return plan, [(q, dh.person_question(q, answers)) for q in shown]


def test_a_saved_answer_comes_back_as_saved_after_a_reload_for_every_kind_of_question():
    qs, cases, now = _reload_cases()
    assert len(cases) >= 11
    bad = []
    for label, base, q, choice, inches in cases:
        answers = dict(base)
        mq = q if choice == dh.NOT_SURE else dh.carry_acknowledgement(q, base)      # what the answer route does
        doc = dh.make_answer("p", "c", mq, choice, user_id="u", name="A", role="pm", now=now)
        answers[doc["_id"]] = doc
        plan, shown = _reloaded(qs, answers, q)
        floors = [f for f in (q.get("floors") or [q["floor"]])]
        if choice != dh.NOT_SURE:
            # the height applies on every floor the question covered, and a shown floor highlights exactly that height
            for fq in qs.values():
                if fq["floor"] not in floors and fq["floor"] != q["floor"]:
                    continue
                ap = dh.resolve(fq, answers)["answer"]
                if not ap or abs(float(ap["height_in"]) - inches) > 0.01:
                    bad.append((label, "applied", fq["floor"], ap and ap["height_in"]))
            for fq, pq in shown:
                if fq.get("group") or fq.get("conflict") or fq["floor"] not in floors:
                    continue
                opt = next((o for o in pq["options"] if o["id"] == pq["picked_option"]), None)
                if pq["answer"] != "yes" or not opt or not _shows_height(opt, dh.f2f.feet_inches(Fraction(inches).limit_denominator(16)), pq):
                    bad.append((label, "buttons", fq["floor"], pq["answer"], pq["picked_option"]))
        else:
            # Not sure: the question is still listed, as not_sure with no height - or the structural plan settles the floor
            keys = set(q.get("floor_keys") or [dh.floor_key(q)])
            mine = [pq for fq, pq in shown if fq["id"] == q["id"] or (fq.get("group") and set(fq["floor_keys"]) & keys)
                    or (not fq.get("group") and not fq.get("conflict") and dh.floor_key(fq) in keys)]
            settled = any(sq_["floor"] == q["floor"] for sq_, _r in plan["settled"])
            if mine:
                if any(pq["answer"] != "not_sure" or pq["picked_option"] is not None for pq in mine):
                    bad.append((label, "unsure", [(pq["answer"], pq["picked_option"]) for pq in mine]))
            elif not settled:
                bad.append((label, "gone"))
            for fq in qs.values():
                if fq["floor"] in floors and dh.resolve(fq, answers)["answer"] is not None and not settled:
                    bad.append((label, "a Not sure counted as a height", fq["floor"]))
    assert not bad, bad


def test_equal_thickness_from_text_and_picture_keeps_the_proof_with_and_without_uon_in_both_orders():
    """Codex 15: only a DIFFERENT thickness is a local exception; the same figure printed twice is one figure and keeps the proof."""
    arch = SLABS[1]
    txt = lambda uon: rec('SLAB THICKNESS AT FLOOR' + (', U.O.N.' if uon else '') + ': 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202")
    pic = lambda uon: dict(txt(uon), tier="vision_read", source="vision")
    results = set()
    for ut in (False, True):
        for up in (False, True):
            for rows in ([txt(ut), pic(up), arch], [pic(up), txt(ut), arch]):
                facts = dh.slab_facts(rows)
                qs = {q["floor"]: q for q in dh.build_questions("p", LEVELS, facts, dh.full_height_types(LEGEND))["questions"]}
                results.add((ut, up, qs["2nd floor"]["state"], tuple(sorted(float(f["inches"]) for f in facts if f["tag"] == ""))))
    assert {r[2] for r in results} == {"settled"}, results


def _every_button_opens_its_own_sheet(questions):
    """Each sheet button k of each option opens facts[k]: its sheet IS sheets[k]. Returns how many buttons were checked."""
    n = 0
    for q in questions:
        for o in q["options"]:
            assert len(o["sheets"]) == len(o["facts"]), (q["floor"], o["sheets"], [f["sheet"] for f in o["facts"]])
            for k, sh in enumerate(o["sheets"]):
                assert o["facts"][k]["sheet"] == sh, (q["floor"], k, sh, o["facts"][k]["sheet"])
                n += 1
    return n


def test_a_grouped_questions_sheet_buttons_open_the_sheet_they_name_in_either_record_order():
    """Codex 18: the group sorts its sheets; the crop sources must follow, or 'See it on S-202' shows S-203."""
    lv = dict(LEVELS, intervals=LEVELS["intervals"] + [IV("3RD FLOOR", "4TH FLOOR", 124, "FLOOR_3", "FLOOR_4")])
    n203 = dict(rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-203.00", "3RD FLOOR FRAMING PLAN", page="s203"), tier="vision_read", source="vision")
    n202 = dict(rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "4TH FLOOR FRAMING PLAN", page="s202"), tier="vision_read", source="vision")
    for rows in ([n203, n202], [n202, n203]):
        facts = dh.slab_facts(rows)
        built = dh.build_questions("p", lv, facts, dh.full_height_types(LEGEND))
        asks = dh.plan_asks("p", built["questions"], {})["asks"]
        groups = [a for a in asks if a.get("group")]
        assert groups and len(groups[0]["floor_keys"]) >= 2
        assert _every_button_opens_its_own_sheet(asks + built["questions"]) >= 2
        assert [s for s in groups[0]["options"][0]["sheets"]] == sorted(groups[0]["options"][0]["sheets"], key=dh._sheet_key)


def test_every_disagreement_line_cites_exactly_the_sheets_of_every_floor_it_names_in_either_order():
    """Codex 19: a line that names floors 3 and 4 cites the union of what each floor's plans print: nothing missing,
    nothing cited that covers none of the floors."""
    import re as _re
    from lib import plan_disagree as D
    lv = dict(LEVELS, intervals=LEVELS["intervals"] + [IV("3RD FLOOR", "4TH FLOOR", 124, "FLOOR_3", "FLOOR_4"),
                                                       IV("4TH FLOOR", "5TH FLOOR", 124, "FLOOR_4", "FLOOR_5")])
    n = lambda inch, sheet, floor, pg: rec(f'SLAB THICKNESS AT FLOOR, U.O.N.: {inch}"', sheet, f"{floor} FLOOR FRAMING PLAN", page=pg)
    structural = [n(8, "S-202.00", "3RD", "a"), n(9, "S-203.00", "3RD", "b"), n(8, "S-204.00", "4TH", "c"), n(9, "S-205.00", "4TH", "d"),
                  n(8, "S-206.00", "5TH", "e"), n(8, "S-207.00", "5TH", "f")]
    arch = [rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', "A-401.00", rt="schedule", tier="schedule_cell", page="g")]
    checked = 0
    for rows in (structural + arch, (structural + arch)[::-1]):
        facts = dh.slab_facts(rows)
        built = dh.build_questions("p", lv, facts, dh.full_height_types(LEGEND))
        for it in D.slab_findings(lv, facts, built["questions"], {}):
            toks = it["subject"].rsplit(":", 1)[1].split(",")
            ivs = [iv for iv in lv["intervals"] if str(iv.get("to_token")) in toks]
            want = set()
            for iv in ivs:
                sv, av = dh.structural_view(iv, facts), dh.architect_view(iv, facts)
                if it["subject"].split(":")[1] == "S":
                    want |= {sh for x in sv for sh in x["sheets"]}
                else:
                    S = float(it["subject"].split(":")[1])
                    want |= {sh for x in sv if abs(x["slab_in"] - S) < 1e-6 for sh in x["sheets"]} | {sh for a in av for sh in a["sheets"]}
            cited = set(_re.findall(r"[A-Z]-\d{3}\.\d\d", it["sentence"]))
            assert cited == want, (it["sentence"][:150], sorted(cited), sorted(want))
            assert {pl["sheet"] for pl in it["places"]} <= want and len(it["places"]) >= 2, (it["sentence"][:80], [pl["sheet"] for pl in it["places"]])
            checked += 1
    assert checked >= 4


# ── Codex 20/21: who may settle a floor (the structural plan), and a base plane is the first storey ──

BASE_LEVELS = {"sheet": "A-302.00", "title": "SECTION", "levels": [], "intervals": [
    IV("BASE PLANE", "2ND FLOOR", 124, None, "FLOOR_2"), IV("2ND FLOOR", "3RD FLOOR", 124, "FLOOR_2", "FLOOR_3")]}


def test_an_architectural_floor_plans_slab_note_never_settles_a_floor():
    arch_note = rec('SLAB THICKNESS AT FLOOR: 8"', "A-103.00", "3RD FLOOR PLAN", page="a103")
    assembly = SLABS[1]                                                  # the architect's 8.5" assembly
    q = _qs([arch_note, assembly])["2nd floor"]
    assert q["state"] == "ask" and q["settled"] is None and q["struct"] == []        # no structural figure: a question
    assert {o["text"] for o in q["options"]} == {"9'-8\"", "9'-7 1/2\""}
    # with a structural plan that differs, the structural figure settles and the architect's note is a contradiction
    both = [arch_note.copy() | {"quote": 'SLAB THICKNESS AT FLOOR: 9"'}, SLABS[0], assembly]
    s = _qs(both)["2nd floor"]
    assert s["state"] == "settled" and s["settled"]["slab_in"] == 8.0 and "A-103" not in " ".join(s["settled"]["sheets"])
    assert "structural" not in s["settled"]["cite"].split("A-103")[-1] if "A-103" in s["settled"]["cite"] else True
    from lib import plan_disagree as D
    facts = dh.slab_facts(both)
    items = D.slab_findings(LEVELS, facts, dh.build_questions("p", LEVELS, facts, dh.full_height_types(LEGEND))["questions"], {})
    assert any("A-103.00" in it["sentence"] for it in items)


def test_a_base_plane_set_lists_its_first_floor_disagreement():
    from lib import plan_disagree as D
    rows = [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-201.00", "2ND FLOOR FRAMING PLAN", page="s201"), SLABS[1]]
    facts = dh.slab_facts(rows)
    built = dh.build_questions("p", BASE_LEVELS, facts, dh.full_height_types(LEGEND))
    first = next(q for q in built["questions"] if q["level_token"] == "FLOOR_1")
    assert first["state"] == "settled"
    items = D.slab_findings(BASE_LEVELS, facts, built["questions"], {})
    assert len(items) == 1 and items[0]["sentence"].startswith("Not used yet:") and "floor 2" in items[0]["sentence"], [i["sentence"][:80] for i in items]


# ── Codex 22: a source never affects a floor it does not cover ──

def _foreign_sources():
    """(label, rows, the levels it covers) - each source printed on a floor that is NOT the floor under test (the 2nd floor,
    whose slab above is the 3rd floor's)."""
    out = []
    for title, covers in (("4TH", {"FLOOR_4"}), ("2ND", {"FLOOR_2"})):
        t = f"{title} FLOOR FRAMING PLAN"
        out.append((f"structural text on {title}", [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-901.00", t, page="s901")], covers))
        out.append((f"structural picture on {title}", [dict(rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-902.00", t, page="s902"),
                                                           tier="vision_read", source="vision")], covers))
        out.append((f"architect plan note on {title}", [rec('SLAB THICKNESS AT FLOOR: 8"', "A-903.00", f"{title} FLOOR PLAN", page="a903")], covers))
    out.append(("architect roof assembly", [rec('FLOOR TYPE: ROOF WITH TERRACE TILES | DESCRIPTION: 8" IN-CAST MONOLITHIC SLAB', "A-904.00",
                                                 rt="schedule", tier="schedule_cell", page="a904")], {"ROOF"}))
    return out


def _floor_view(rows):
    from lib import plan_disagree as D
    facts = dh.slab_facts(rows)
    built = dh.build_questions("p", LEVELS, facts, dh.full_height_types(LEGEND))
    q = next((x for x in built["questions"] if x["level_token"] == "FLOOR_2"), None)
    res = dh.resolve(q, {}) if q else None
    view = (q and (q["state"], [(o["text"], tuple(o["sheets"])) for o in q["options"]], [x["sheets"] for x in q["struct"]],
                   res["state"], res["answer"] and res["answer"]["height_text"]))
    items = D.slab_findings(LEVELS, facts, built["questions"], {})
    return view, items


def test_a_source_never_affects_a_floor_it_does_not_cover_in_either_record_order():
    import re as _re
    bases = {"nothing": [], "structural picture on the 3rd": [dict(rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202"),
                                                                 tier="vision_read", source="vision")],
             "structural text on the 3rd": [rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202")],
             "architect assembly only": [SLABS[1]],
             "architect plan note on the 3rd": [rec('SLAB THICKNESS AT FLOOR: 8"', "A-103.00", "3RD FLOOR PLAN", page="a103")]}
    n = 0
    for bname, base in bases.items():
        for label, src, covers in _foreign_sources():
            for rows in (base + src, (base + src)[::-1]):
                with_v, with_items = _floor_view(rows)
                without_v, without_items = _floor_view(base)
                assert with_v == without_v, (bname, label, with_v, without_v)
                foreign = {_re.sub(r"\.00$", "", r["sheet_number"]) + ".00" for r in src}
                for it in with_items:
                    toks = set(it["subject"].rsplit(":", 1)[1].split(","))
                    ivs = [iv for iv in LEVELS["intervals"] if str(iv.get("to_token")) in toks]
                    # a foreign sheet may be cited only on a line that names a floor the source covers
                    if not (covers & toks):
                        assert not (set(_re.findall(r"[A-Z]-\d{3}\.\d\d", it["sentence"])) & foreign), (bname, label, it["sentence"][:140])
                n += 1
    assert n == len(bases) * len(_foreign_sources()) * 2
