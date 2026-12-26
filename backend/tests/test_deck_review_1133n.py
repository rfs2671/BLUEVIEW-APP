"""Why the app asks, what each button stands for, which picture opens, and a note read twice (2026-12-22)."""
from __future__ import annotations

import pytest

from lib import plan_deck_height as dh
from tests.test_deck_review_1133g import Job, arch, iv, note, rec

PLAN = "2ND FLOOR FRAMING PLAN"
BOX = [2056, 736, 2380, 1046]                                     # where the source note is


def _ask(recs, ivs=None):
    j = Job().build(recs, ivs)
    return j, [dh.person_question(q, j.a, i, len(j.plan()["asks"])) for i, q in enumerate(j.plan()["asks"], 1)]


def unread_plan(sheet="S-201"):
    return {"sheet_number": sheet, "sheet_title": PLAN, "page_id": sheet, "page_number": 1, "file_id": "f1", "file_hash": "h1",
            "discipline": "ST"}


def _after_no(recs):
    """the structural figure is proposed; a No turns the floor into an ask"""
    j = Job().build(recs)
    j.answer(j.plan()["asks"][0], "not_sure")
    return j.screen()[0]


def test_the_ask_names_the_sheets_that_print_each_figure_and_puts_the_structural_button_first():
    pq = _after_no([note("S-202", 2, 8), note("S-212", 2, 8), arch("8.5")])
    assert pq["slab_ask"]
    assert pq["where"] == 'S-202 and S-212 print 8". The architect\'s A-601 prints 8.5".' and 'said 8" was not right.' in pq["changed"], (pq["where"], pq["changed"])
    assert [o["label"] for o in pq["options"]] == ['8" slab', '8.5" slab']
    assert [o["source"] for o in pq["options"]] == ["S-202 and S-212", "architect's A-601"]


def test_a_thinner_architect_figure_still_comes_after_the_structural_one():
    pq = _after_no([note("S-202", 2, 10), arch(8)])
    assert [o["label"] for o in pq["options"]] == ['10" slab', '8" slab']
    assert [o["source"] for o in pq["options"]] == ["S-202", "architect's A-601"]


def test_a_proposal_says_which_sheet_each_other_figure_is_from():
    _j, (pq,) = _ask([note("S-202", 2, 8), arch("8.5")])
    assert [o["label"] for o in pq["options"]] == ['Yes, 8" slab', '8.5" slab']
    assert pq["options"][1]["detail"] == "Architect's A-601."


def test_with_only_the_architects_figures_the_ask_says_which_plan_was_not_read():
    j = Job()
    facts, un = dh.slab_facts_ex([arch(8), arch("8.5")], storeys=["FLOOR_2"])
    lv = {"sheet": "A-301", "title": "S", "levels": [], "intervals": [iv(1, 2)], "proof": True}
    built = dh.build_questions("p", lv, facts, [{"sheet": "A-601", "title": "T", "tags": ["P1A"], "layers_per_side": 1, "layers_side1": 1}],
                               unread=dh.unread_structural_safe([unread_plan()], facts, [], unscoped=un))
    pq = dh.person_question(dh.plan_asks("p", built["questions"], {})["asks"][0], {})
    assert pq["where"] == ('The architect\'s A-601 prints 8" and 8.5". The app could not read the slab note on S-201. Please read it in the picture.'), pq["where"]
    assert pq["pictures"][0]["sheet"] == "S-201" and pq["pictures"][0]["part"] == "unread"


def test_a_rejected_proposal_still_names_the_sheets_and_says_it_was_rejected():
    j = Job().build([note("S-202", 2, 8)])
    j.answer(j.plan()["asks"][0], "not_sure")
    pq = j.screen()[0]
    assert pq["where"] == 'S-202 prints 8".' and 'said 8" was not right.' in pq["changed"], (pq["where"], pq["changed"])


@pytest.mark.parametrize("recs", [
    [note("S-202", 2, 8)],                                        # a proposal
    [arch(8)],                                                    # one figure only: "is that right?"
    [note("S-202", 2, 8), arch(10)],                              # a structural plan against the architect
    [arch(8), arch(10)],                                          # an ask
])
def test_every_slab_question_opens_on_a_slab_note_never_on_the_wall_drawing(recs):
    _j, shown = _ask(recs)
    assert shown
    for pq in shown:
        assert pq["pictures"] and pq["pictures"][0]["part"] in ("slab", "unread", "note"), pq["pictures"]


def test_the_read_structural_note_opens_before_a_plan_that_was_not_read():
    j, _ = _ask([note("S-202", 2, 8), arch("8.5")])
    q = dict(j.plan()["asks"][0])
    q["unread_structural"] = [dict(unread_plan(), sheet="S-209", why="unread", structural=True, tokens=["FLOOR_2"], quote="")]
    first = dh.person_question(q, {})["pictures"][0]
    assert first["part"] == "slab" and first["sheet"] == "S-202"


def _copy(text, bbox, sheet="S-202", **kw):
    return rec(sheet, PLAN, f"Schedule 1 | | | {text} |", sheet, rt="schedule", tier="ocr_grid_cell", bbox=bbox, **kw)


def _lists(extra, src_kw=None):
    src = note("S-202", 2, 8, bbox=BOX, **(src_kw or {}))
    _j, (pq,) = _ask([src, extra])
    return [n["quote"] for n in pq["notes"]], [n["quote"] for n in pq["also_notes"]], pq["also_line"]


@pytest.mark.parametrize("bbox", [[2060, 123, 2372, 1039], [2100, 800, 2200, 850], [2000, 1000, 2100, 1100]])
def test_the_same_note_read_twice_is_not_an_other_note(bbox):
    counted, also, line = _lists(_copy('TOP OF SLAB: SEE PLAN 8" 6000 PSI', bbox))
    assert counted == [] and any('8"' in q for q in also)
    assert line == "Also on these sheets: 1 more slab note", line               # the last line claims nothing


@pytest.mark.parametrize("text,bbox", [
    ('SLAB 8" AND 10" AT BAY', [2060, 123, 2372, 1039]),          # a second, different figure inside the box
    ('SLAB 10" AT EAST', [2060, 123, 2372, 1039]),                # a different figure inside the box
    ('SLAB 8" AT ROOF DECK', [100, 100, 300, 200]),               # the same figure somewhere else on the sheet
])
def test_a_note_with_another_figure_or_another_place_stays_counted(text, bbox):
    counted, _also, _line = _lists(_copy(text, bbox))
    assert len(counted) == 1, counted


def test_the_same_box_on_another_sheet_stays_counted():
    counted, _also, _line = _lists(_copy('SLAB 8" NOTE', [2060, 123, 2372, 1039], sheet="S-212"))
    assert len(counted) == 1
