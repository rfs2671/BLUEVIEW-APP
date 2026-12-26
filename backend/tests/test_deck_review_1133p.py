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
        assert row["answer"] == dh.NOT_SURE and row["rejected_slab_in"] is None and row["picked_slab_in"] is None, name
        again = dh.person_question(j.plan()["asks"][0], j.a)
        assert again["one_figure"] and again["answer"] == "not_sure" and not again["rejected"], name


def test_no_on_a_one_figure_screen_turns_the_floor_into_the_ask():
    for name, j in _one_figure_jobs():
        row = j.answer(j.plan()["asks"][0], dh.NOT_SURE)
        assert row["rejected_slab_in"] == 8.0 and row["picked_slab_in"] is None, name
        pq = dh.person_question(j.plan()["asks"][0], j.a)
        assert pq["question"] == "The 1st floor: how thick is the slab over it?" and 'You said 8" slab' not in pq["question"], name
        assert pq["slab_ask"] and not pq["one_figure"] and 'was not right' in pq["changed"] and "You" not in pq["where"], (name, pq["changed"])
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


# ── the structural slab changed after somebody answered: the same one-figure screen ─────────────────────────────

BANNED = ("text layer", "used: neither")


def _changed(before=10, after=8):
    from tests.test_deck_review_1133g import Job, note
    j = Job().build([note("S-202", 2, before)])
    j.answer(j.plan()["asks"][0], "o1", name="Admin")          # yes to what was printed
    j.build([note("S-202", 2, after)])
    return j


def test_a_changed_structural_slab_is_the_one_figure_screen():
    j = _changed()
    q = j.plan()["asks"][0]
    pq = dh.person_question(q, j.a)
    assert pq["one_figure"] and pq["conflict"]
    assert pq["question"] == 'The 1st floor: S-202 now prints an 8" slab. Use 8"?'
    assert pq["where"].startswith('It printed 10" when Admin answered on ')
    assert pq["where"].endswith('Full-height walls would be 9\'-8" (they were 9\'-6").'), pq["where"]
    assert [o["label"] for o in pq["options"]] == ['Yes, 8" slab', 'No, keep 10"'] and pq["buttons"] == {"not_sure": "Not sure"}
    assert pq["changed"] == "" and 'Admin said 10".' in pq["read_note"]
    assert not any(w in str(pq).lower() for w in BANNED)


def test_keeping_the_old_figure_is_a_named_answer_and_a_listed_contradiction():
    from lib import plan_disagree as D
    j = _changed()
    q = j.plan()["asks"][0]
    pq = dh.person_question(q, j.a)
    lv, facts = j.built.get("levels"), j.built.get("facts")
    row = j.answer(q, pq["options"][1]["id"], name="Bob")
    assert row["answer"] == dh.PICK and row["answered_by_name"] == "Bob" and row["picked_slab_in"] == 10.0 and row["evidence"]
    assert not j.plan()["asks"]
    ap = dh.resolve(j.qs[0], j.a)
    assert ap["state"] == "decided" and "which it contradicts" in ap["answer"]["provenance"]
    lv, facts = _levels_and_facts()
    said = [i["sentence"] for i in D.slab_findings(lv, facts, j.qs, j.a)]
    assert said == ['Bob answered a 10" slab on floor 2 on Dec 22, 2026. The structural plans print 8" (S-202). '
                    "The walls are counted 9'-6\" high, as Bob answered. Check with the engineer before you order."], said


def _levels_and_facts():
    from tests.test_deck_review_1133g import iv, note
    return {"sheet": "A-301", "title": "S", "levels": [], "intervals": [iv(1, 2)], "proof": True}, dh.slab_facts([note("S-202", 2, 8)])


def test_saying_yes_to_the_new_figure_lists_no_contradiction():
    from lib import plan_disagree as D
    j = _changed()
    q = j.plan()["asks"][0]
    j.answer(q, dh.person_question(q, j.a)["options"][0]["id"])
    lv, facts = _levels_and_facts()
    assert D.slab_findings(lv, facts, j.qs, j.a) == []


def test_not_sure_on_the_conflict_applies_neither():
    j = _changed()
    j.answer(j.plan()["asks"][0], dh.UNSURE)
    assert dh.resolve(j.qs[0], j.a)["answer"] is None and j.plan()["asks"][0]["conflict"]


def test_no_deck_button_is_ever_a_bare_height():
    import re as _re
    j = _changed()
    screens = [dh.person_question(j.plan()["asks"][0], j.a)]
    for name, job in _one_figure_jobs():
        screens.append(dh.person_question(job.plan()["asks"][0], {}))
    for pq in screens:
        assert not any(_re.match(r"\d+'-", o["label"]) for o in pq["options"]), pq["options"]
