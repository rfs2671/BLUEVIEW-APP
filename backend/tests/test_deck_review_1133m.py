"""The slab note lists a person reads (2026-12-22): count only what could state a thickness; the fingerprint keeps the safety."""
from __future__ import annotations

import random

import pytest

from lib import plan_deck_height as dh
from tests.test_deck_review_1133g import Job, arch, note, rec

PLAN = "2ND FLOOR FRAMING PLAN"
LEGEND = ("Schedule 1 | | | LEGEND INDICATES CHANGE IN ELEVATION | | INDICATES ADDITIONAL SLAB REINFORCEMENT | | "
          "INDICATES SLAB OR WALL OPENING")


def on_plan(text, **kw):
    return rec("S-202", PLAN, text, "S-202", **kw)


def general(text, **kw):
    return rec("S-500", "TYPICAL CONCRETE DETAILS", text, "S-500", **kw)


@pytest.mark.parametrize("text", [
    'PROVIDE 12" SLAB AT CORE', "PROVIDE 12'' SLAB", "SLAB IS 8 INCH", "SLAB 8 IN. THICK", "200 MM SLAB", "EIGHT INCH SLAB",
    "FILL 0'-8\" AT SLAB", "8 1/2\" SLAB", "SLAB THK 8", "THICKNESS: 10", "8 THK SLAB", "TOPPING 3", "3 DECK",
    "TWO-RUN STAIR REINFORCEMENT FOR SLAB t=7\"", '1 1/2" = 8" SLAB',
])
def test_a_note_that_could_state_a_thickness_is_counted(text):
    assert dh.thickness_figures(text), text


@pytest.mark.parametrize("text", [
    LEGEND, "SLAB BASIC BOTTOM BARS, U.O.N.: #5@12\" O.C.", "SLAB CONCRETE STRENGTH: 6000 PSI 1 S-202.00",
    "6. SLAB CONCRETE STRENGTH, U.O.N.: 6000 PSI", "SLAB THICKNESS: SEE PLAN", "1 1/2\" = 1'-0\" IN CONCRETE SLAB TYPICAL STUD S-401 3",
    "1.. SEE FLOOR PLANS FOR SHEAR WALL LOCATIONS AND THICKNESS.", "Schedule 1 EXTEND SLAB REINF. D/2 | |",
    "TABLE 1 - MINIMUM EXTENSIONS IN SLABS (REFER TO ACI 318-14, TABLE 8.7.4.1.3)", "3/4\" = 1'-0\" DROP IN TOP OF SLAB",
])
def test_a_note_with_no_thickness_is_not_counted(text):
    assert dh.thickness_figures(text) == [], (text, dh.thickness_figures(text))


def test_only_the_full_drawing_scale_is_a_marker():
    assert dh.unmarked_numbers("SECTION AT SLAB 1 1/2\" = 1'-0\"") == []
    assert dh.unmarked_numbers("SECTION AT SLAB 1 1/2\" = 1'") != []
    assert dh.unmarked_numbers("SECTION AT SLAB 1 1/2\"") != []


def _screen(recs):
    j = Job().build(recs)
    return j, j.screen()


def test_the_record_the_question_was_read_from_is_not_counted_unless_it_holds_a_second_figure():
    used = on_plan('SLAB THICKNESS AT FLOOR, U.O.N.: 8" 1 S-202.00')
    _j, (pq,) = _screen([used])
    assert pq["notes"] == [] and pq["notes_line"] == "" and not any("THICKNESS" in n["quote"] for n in pq["also_notes"])
    two = on_plan('SLAB THICKNESS AT FLOOR, U.O.N.: 8" AND 10" AT EAST BAY 1 S-202.00')
    _j, (pq,) = _screen([used, two])
    assert [n["quote"] for n in pq["notes"]] == [two["quote"]]


def test_the_notes_with_no_thickness_stay_reachable_in_their_own_list():
    recs = [note("S-202", 2, 8), on_plan('PROVIDE 12" SLAB AT CORE'), on_plan("SLAB BASIC BOTTOM BARS: #5@12\" O.C.")]      # ruled: a framing plan's bubble is counted (1133p)
    _j, (pq,) = _screen(recs)
    assert pq["notes_line"] == "1 other slab note on these sheets"
    assert pq["also_line"] == "Also on these sheets: 1 more slab note" and "#5@12" in pq["also_notes"][0]["quote"]
    assert pq["notes"][0]["n"] != pq["also_notes"][0]["n"]


def test_a_general_sheet_is_counted_on_every_slab_question():
    from tests.test_deck_review_1133g import iv
    ivs = [iv(1, 2), iv(2, 3, 130)]
    recs = [note("S-202", 2, 8), note("S-203", 3, 8), general('THICKEN SLAB TO 12" AT PITS'), general(LEGEND, rt="schedule")]
    j = Job().build(recs, ivs)
    first, second = [dh.person_question(q, {}, i, 2) for i, q in enumerate(j.plan()["asks"], 1)]
    assert first["general_line"] == "1 general slab note for every floor" and first["notes"] == []
    # ruled 2026-12-22: every slab question carries the same one closed line
    assert second["general_line"] == first["general_line"] and second["general_notes"] == first["general_notes"]


def test_table_syntax_is_never_shown_and_the_figure_row_is_what_is_shown():
    t = on_plan('Schedule 1 | | | MARK | SIZE | | SB1 | SLAB 14" THICK | | SB2 | BEAM', rt="schedule",
                payload={"columns": [{"header": "MARK"}, {"header": "SIZE"}], "rows": [["SB1", 'SLAB 14" THICK'], ["SB2", "BEAM"]]})
    _j, (pq,) = _screen([note("S-202", 2, 8), t])
    assert [n["quote"] for n in pq["notes"]] == ['SLAB 14" THICK']          # the cell that holds the figure
    _j, (pq,) = _screen([note("S-202", 2, 8), general(LEGEND, rt="schedule")])
    shown = pq["notes"] + pq["general_notes"] + pq["also_notes"]
    assert shown and not any("|" in n["quote"] or "Schedule 1" in n["quote"] for n in shown), shown


WORDS = ["INDICATES", "CHANGE", "IN", "ELEVATION", "SLAB", "OPENING", "WALL", "COLUMN", "REINFORCEMENT", "LEGEND", "SEE", "PLAN"]


def _hashes(recs):
    return [q["evidence"]["hash"] for q in Job().build(recs).qs]


@pytest.mark.parametrize("seed", range(200))
def test_property_a_note_without_numbers_never_asks_again_and_gaining_or_losing_one_always_does(seed):
    rnd = random.Random(seed)
    words = lambda: "SLAB " + " ".join(rnd.choice(WORDS) for _ in range(rnd.randint(1, 8)))
    table = rnd.random() < 0.5
    wrap = (lambda t: f"Schedule {rnd.randint(1, 9)} | | {t} |") if table else (lambda t: t)
    kw = {"rt": "schedule"} if table else {}
    where = rnd.choice([on_plan, general])
    base = [note("S-202", 2, 8)]
    plain = where(wrap(words()), **kw)
    was = _hashes(base + [plain])
    assert was == _hashes(base + [where(wrap(words()), **kw)]) == _hashes(base), plain["quote"]
    n = rnd.randint(1, 40)
    figure = rnd.choice([f'{n}"', f"{n}", f"{n} INCH", f"{n} MM", f"({n})", "EIGHT INCH"])
    parts = words().split(" ")
    parts.insert(rnd.randint(1, len(parts)), figure)
    gained = where(wrap(" ".join(parts)), **kw)
    assert _hashes(base + [gained]) != was, gained["quote"]


def test_a_conflict_opens_on_the_slab_note_never_on_the_wall_drawing():
    j = Job().build([note("S-202", 2, 8), arch(10)])
    q = j.qs[0]
    pick = {"height_in": 114.0, "height_text": "9'-6\"", "slab_in": 10.0, "answered_by_name": "Ann", "answered_at": "2026-12-22"}
    pq = dh.person_question(dh.conflict_question("p", q, pick), {})
    assert pq["pictures"] and pq["pictures"][0]["part"] == "slab" and pq["pictures"][0]["structural"]
