"""The exact forms that mark a number (ruled 2026-12-22): each both ways. A note is uncounted only when ALL its numbers are marked."""
from __future__ import annotations

import pytest

from lib import plan_deck_height as dh


def numbers(text, sheet="S-501", title="TYPICAL CONCRETE DETAILS", tokens=("*",)):
    return dh._note_numbers({"full": text, "sheet": sheet, "title": title, "tokens": list(tokens)}, ("S", "A"))


MARKED = ["BARS SHALL BE 90° HOOKED", "BEND 45DEG AT SLAB", "REFER TO ACI 318-14 FOR SLAB", "ASTM A615 SLAB REBAR", "AISC 360 SLAB",
          "NYC BC 1905.2 SLAB", "SLAB PER BC 1905", "SLAB SECTION 3", "SLAB TABLE 8.7", "SEE FIG 2 FOR SLAB", "SLAB DETAIL 4",
          "SLAB PER 8.7.4.1.3", "ANGLE AT SLAB EDGE 3 S-501", "ANGLE AT SLAB EDGE 12 S-501.00", "EXTEND SLAB REINF. D/2", "SLAB SPAN L/4",
          'SLAB #5@12" 0.C.', "SLAB #5@12 0.C.", "T/SLAB +10'-8\"", "T/SLAB EL. -0'-2\""]


@pytest.mark.parametrize("text", MARKED)
def test_the_exact_form_is_marked(text):
    assert numbers(text) == [], (text, numbers(text))


NOT_MARKED = ['BEND 90 SLAB', "SLAB 90 DEGRADE", "SLAB 318-14", "SLAB 14 ACI", "SLAB 8.7", "SLAB TABLE 8\"", "SLAB DETAIL 10 INCHES",
              "SLAB 10 S-202", "SLAB 100 S-501", "EXTEND D/12 SLAB", "SLAB AB/2", "SLAB 0.C.", "SLAB 12 0.C.", "T/SLAB 10\"", "T/SLAB +10",
              "T/SLAB +10\"", 'STAIR REINFORCEMENT FOR SLAB t=7"', "BARS 90° HOOKED IN 10 SLAB"]


@pytest.mark.parametrize("text", NOT_MARKED)
def test_anything_else_keeps_the_whole_note_counted(text):
    assert numbers(text) != [], text


@pytest.mark.parametrize("sheet,title,tokens", [("S-202", "3RD FLOOR FRAMING PLAN", ["FLOOR_3"]), ("S-501", "FRAMING PLAN", ["*"]),
                                                ("S-503", "TYPICAL CONCRETE DETAILS", ["*"])])
def test_a_bubble_needs_a_general_or_details_sheet_and_that_sheets_own_number(sheet, title, tokens):
    assert numbers("SLAB AT EDGE 3 S-501" if sheet == "S-503" else f"SLAB 10 {sheet}", sheet, title, tokens) != []


def test_the_source_notes_own_callout_is_not_a_second_number_and_the_ask_says_to_read_the_picture():
    from tests.test_deck_review_1133g import Job, rec
    for text in ['SLAB THICKNESS AT FLOOR, U.O.N.: 8" 1 S-202.00', '5. SLAB THICKNESS AT FLOOR, U.O.N.: 8"']:
        j = Job().build([rec("S-202", "2ND FLOOR FRAMING PLAN", text, "S-202")])
        pq = j.screen()[0]
        assert pq["notes"] == [] and pq["also_notes"] == [], (text, pq["notes"], pq["also_notes"])


# ── ruled 2026-12-22: the number beside the note's OWN sheet number is a drawing mark ───────────────────────────

OWN = [("S-202", 'SLAB REINFORCEMENT #5@12" O.C. 1 S-202.00'), ("S-202", 'SLAB THICKNESS 8" 1 S-202'),
       ("S-202", "SLAB CONCRETE 5000 PSI 1 S-202"), ("S-202", "SLAB ON PLAN 2 S-202.00"), ("S-202", "SLAB EDGE O.C. 12 S-202"),
       ("S-501", "IN CONCRETE SLAB TYPICAL STUD S-501 3"), ("S-501", "SLAB TYPICAL STUD S-501.00 12")]
NOT_OWN = [("S-202", "SLAB 10 S-202"), ("S-202", 'SLAB 8" 1 S-203'), ("S-202", 'SLAB 8" 100 S-202'), ("S-202", "SLAB PSI 1 S-2020"),
           ("S-202", "SLAB S-202 3 BARS"), ("S-202", "SLAB S-203 3"), ("S-202", "SLAB S-202 300"), ("S-202", "SLAB S-202 8\""),
           ("S-202", "SLAB SPLAN 1 S-202"), ("S-202", "SLAB S-202.5 3")]


def _plan_note(sheet, text):
    return dh._note_numbers({"full": text, "sheet": sheet + ".00", "title": "3RD FLOOR FRAMING PLAN", "tokens": ["FLOOR_3"]}, ("S", "A"))


@pytest.mark.parametrize("sheet,text", OWN)
def test_a_mark_beside_the_notes_own_sheet_number_is_not_a_count(sheet, text):
    got = [x for x in _plan_note(sheet, text) if x in ("1", "2", "3", "12") and "@12" not in text]
    assert got == [], (text, _plan_note(sheet, text))


@pytest.mark.parametrize("sheet,text", NOT_OWN)
def test_every_other_number_beside_a_sheet_number_is_still_counted(sheet, text):
    assert _plan_note(sheet, text) != [], text


# ── one template for one figure: "No" turns it down, "Not sure" turns nothing down ──────────────────────────────

def _one_figure_jobs():
    from tests.test_deck_review_1133g import Job, arch, note
    return [("a structural proposal", Job().build([note("S-202", 2, 8)])), ("the only figure, an architect's", Job().build([arch(8)]))]


def test_both_one_figure_screens_are_the_same_screen():
    for name, j in _one_figure_jobs():
        q = j.plan()["asks"][0]
        pq = dh.person_question(q, {})
        assert pq["one_figure"] and pq["question"].endswith('8" slab, read from ' + pq["question"].split("read from ")[1]), name
        assert pq["question"].startswith("The 1st floor: 8\" slab, read from ") and pq["question"].endswith(". Correct?"), pq["question"]
        assert pq["where"].startswith("Then the full-height walls are ") and pq["where"].endswith("Nothing is counted until you confirm it.")
        assert pq["buttons"] == {"no": "No, that is not right", "not_sure": "Not sure"}, name
        assert [o["label"] for o in pq["options"] if o["proposed"]] == ['Yes, 8" slab'], name


def test_not_sure_on_a_one_figure_screen_turns_nothing_down():
    for name, j in _one_figure_jobs():
        q = j.plan()["asks"][0]
        row = j.answer(q, dh.UNSURE)
        assert row["answer"] == dh.NOT_SURE and row["rejected_slab_in"] is None and row["picked_inches"] is None, name
        again = dh.person_question(j.plan()["asks"][0], j.a)
        assert again["one_figure"] and again["answer"] == "not_sure" and not again["rejected"], name


def test_no_on_a_one_figure_screen_turns_the_floor_into_the_ask():
    for name, j in _one_figure_jobs():
        row = j.answer(j.plan()["asks"][0], dh.NOT_SURE)
        assert row["rejected_slab_in"] == 8.0 and row["picked_inches"] is None, name
        pq = dh.person_question(j.plan()["asks"][0], j.a)
        assert pq["question"] == "The 1st floor: how thick is the slab?" and 'You said 8" slab' not in pq["question"], name
        assert pq["slab_ask"] and not pq["one_figure"] and 'was not right' in pq["where"], (name, pq["where"])
        # "Not sure" on the ask keeps the No; picking the figure then stands
        j.answer(j.plan()["asks"][0], dh.NOT_SURE)
        assert dh.person_question(j.plan()["asks"][0], j.a)["rejected"], name
        j.answer(j.plan()["asks"][0], j.plan()["asks"][0]["options"][0]["id"])
        assert not j.plan()["asks"], name


def test_not_sure_through_the_route_leaves_the_proposal_a_proposal():
    from tests.test_deck_review_1133g import _listed, _post, _routes
    R = _routes()
    h = R.Harness()
    q = next(x for x in _listed(R, h) if x["proposal"])
    r = _post(R, h, "admin", q, dh.UNSURE)
    assert r.status_code == 200 and r.json()["answer"] == "not_sure", r.text
    again = next(x for x in _listed(R, h) if x["id"] == q["id"])
    assert again["proposal"] and again["answer"] == "not_sure" and not any(x["rejected"] for x in _listed(R, h))
    assert _post(R, h, "admin", again, "o1").status_code == 200
