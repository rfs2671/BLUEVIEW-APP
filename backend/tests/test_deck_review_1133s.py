"""The delta review of the slab questions (2026-12-22): no rule guesses any more. Every slab question takes any thickness a
person enters; a foundation sheet is a general sheet; a figure that was not read is never on a Yes button; a kept answer
comes back on the conflict screen; a floor a structural slab head covers is always asked."""
from __future__ import annotations

import random
from fractions import Fraction

import pytest

from lib import plan_deck_height as dh
from lib import plan_disagree as pdis
from tests.test_deck_review_1133g import S3, Job, arch, iv, note, rec

HEAD = "SLAB THICKNESS AT FLOOR, U.O.N.:"
PAGES = [{"sheet_number": "S-203", "sheet_title": S3[1], "_id": "p3", "discipline": "ST"}]


def st(text, **kw):
    return rec(*S3[:2], text, "p3", **kw)


def head():
    return st(HEAD, bbox=[100, 100, 300, 112])


def at(text, x=305, y=100, w=60):
    return st(text, bbox=[x, y, x + w, y + 12])


def plan(t):
    return st(f'{HEAD} {t}"')


class J(Job):
    """as production: the head's page was fetched whole"""
    def build(self, recs, ivs=None, pages=PAGES):
        ivs = ivs or [iv(2, 3)]
        facts, un = dh.slab_facts_ex(recs, storeys=[i["to_token"] for i in ivs], neighbour_pages={"p3"})
        self.facts, self.lv = facts, {"sheet": "A-301", "title": "S", "levels": [], "intervals": ivs, "proof": True}
        from tests.test_deck_review_1133g import TYPES
        self.built = dh.build_questions("p", self.lv, facts, TYPES, unread=dh.unread_structural_safe(pages, facts, recs, unscoped=un),
                                        texts=dh.slab_texts(recs, {"p3"}))
        self.qs = self.built["questions"]
        return self

    def ask(self):
        return self.plan()["asks"][0]

    def listed(self):
        return pdis.slab_findings(self.lv, self.facts, self.qs, self.a)


def _label(screen):
    """"Another thickness" only where a thickness is offered."""
    return "Another thickness" if screen["options"] else "Enter the slab thickness"


# ── 1: any thickness ────────────────────────────────────────────────────────────────────────────────────────────

def test_every_slab_question_has_another_thickness_as_its_last_choice():
    for j in (J().build([plan(8)]), J().build([arch(8)]), J().build([head()])):
        for s in j.screen():
            assert s["other"]["label"] == _label(s) and s["other"]["floor_to_floor_in"] == 124.0
    j = J().build([plan(8)])
    j.answer(j.ask(), dh.NOT_SURE)
    assert j.screen()[0]["other"]["label"] == _label(j.screen()[0])


@pytest.mark.parametrize("choice,deck,words", [("slab:10", 114, '10"'), ("slab:10.25", 113.75, '10.25"'), ("slab:36.75", 87.25, '36.75"'),
                                               ("slab:4", 120, '4"')])
def test_an_entered_thickness_is_the_persons_own_answer(choice, deck, words):
    j = J().build([head()])
    j.answer(j.ask(), choice, name="Ann")
    got = j.applied()[0]
    assert got["height_in"] == deck and got["provenance" if "provenance" in got else "answer"]
    said = dh.provenance(got)
    assert f"Ann entered {words}" in said and "drawings' options" not in said, said
    assert not j.plan()["asks"]


@pytest.mark.parametrize("choice", ["slab:3", "slab:37", "slab:10.3", "slab:0", "slab:", "slab:-4", "slab:1000"])
def test_a_thickness_outside_the_picker_is_refused(choice):
    j = J().build([head()])
    with pytest.raises(dh.Refused):
        j.answer(j.ask(), choice)
    assert j.applied() == [None]


def test_a_thickness_that_leaves_no_wall_height_is_refused():
    j = J().build([head()], [iv(2, 3, 30)])
    for c in ("slab:30", "slab:36"):
        with pytest.raises(dh.Refused):
            j.answer(j.ask(), c)
    assert j.applied() == [None]


def test_an_entered_thickness_against_the_structural_plan_stands_and_is_listed():
    j = J().build([plan(8)])
    j.answer(j.ask(), "slab:10", name="Ann")
    assert j.applied()[0]["height_in"] == 114 and "contradicts" in j.applied()[0]["provenance"]
    said = " ".join(i["sentence"] for i in j.listed())
    assert 'Ann entered a 10" slab on floor 3' in said and '8" (S-203)' in said, said


# ── 2: a foundation sheet is a general sheet ────────────────────────────────────────────────────────────────────

FP = [{"sheet_number": "S-100", "sheet_title": "FOUNDATION PLAN", "_id": "f", "discipline": "ST"}]


@pytest.mark.parametrize("text", ['ALL SLABS 10" THK. U.O.N., EXCEPT SLAB ON GRADE', 'TYP. SLAB 10" THK. (SEE MAT\'L SPEC)',
                                  'CONC. SLABS 10" THK. TYP. ABOVE FOUNDATION', 'MAT 36" THK. ALL OTHER SLABS 10" THK.',
                                  'SLABS ABOVE MAT: 10" THK.', '36" THK. SLAB', 'S.O.G. 6" THK.', 'MAT FOUNDATION 36" THK. SLAB',
                                  'SLAB THICKNESS (EXCEPT MAT): 10"', 'TYP. 10" SLAB AT LEVELS 2-7, 36" MAT'])
def test_a_foundation_sheets_note_is_listed_on_every_floor_and_never_blocks_or_changes_a_proposal(text):
    recs = [note("S-202", 2, 8), note("S-203", 3, 8), rec("S-100", "FOUNDATION PLAN", text, "f")]
    j = Job().build(recs, [iv(1, 2), iv(2, 3, 130)], FP)
    top = j.qs[1]
    assert top["state"] == "settled" and [o["slab_in"] for o in top["options"]] == [8.0], (text, top["options"])
    assert any(text in u["full"] for u in top["other_notes"]), (text, top["other_notes"])
    assert any("S-100" in row for row in top["evidence"]["text"]), top["evidence"]["text"]
    pq = dh.person_question(next(a for a in j.plan()["asks"] if "FLOOR 2#1" in a["floor_keys"]), j.a)
    assert not pq["unread_note"]


# ── 3: a figure that was not read is never on the Yes button ────────────────────────────────────────────────────

def test_a_figure_seen_but_not_read_is_an_it_could_be_choice_on_the_open_question():
    for text in ('CONCRETE COVER: 1 1/2"', 'WALLS 12" THK. U.O.N.', '10" AT CORE ONLY'):
        j = J().build([head(), at(text, 100, 116, 150)])
        pq = j.screen()[0]
        assert not pq["one_figure"] and pq["question"] == "The 2nd floor: how thick is the slab over it?", pq["question"]
        assert [o["label"].startswith("It could be ") and o["label"].endswith('" (seen near the note)') for o in pq["options"]] == [True]


def test_at_most_four_seen_figures_the_nearest_first():
    rows = [head()] + [at(f'{v}" AT BAY', 100, 116 + 16 * i, 60) for i, v in enumerate((6, 7, 9, 11, 13, 15))]
    labels = [o["label"] for o in J().build(rows).screen()[0]["options"]]
    assert len(labels) == 4 and {x.split()[3] for x in labels} == {'6"', '7"', '9"', '11"'}, labels


def test_a_seen_figure_never_appears_on_the_one_figure_screen():
    n = rec("S-213", S3[1], f'{HEAD} 8"', "p9")
    pq = J().build([n, head(), at("10")]).screen()[0]
    if pq["one_figure"]:
        assert not any("It could be" in o["label"] for o in pq["options"]), pq["options"]


# ── 4: a kept answer comes back on its own screen; roofs are told apart ─────────────────────────────────────────

def _kept():
    j = J().build([plan(8)])
    j.answer(j.ask(), "o1", name="Ann")
    j.build([plan(10)])
    keep = next(o for o in dh.person_question(j.ask(), j.a)["options"] if o["keep"])
    j.answer(j.ask(), keep["id"], name="Bob")
    assert j.applied()[0]["height_in"] == 116
    return j


@pytest.mark.parametrize("recs,ivs", [([plan(10), st('PROVIDE 6" SLAB AT STAIR')], None), ([plan(12)], None),
                                      ([plan(10)], [iv(2, 3, 130)]), ([plan(12)], [iv(2, 3, 130)]), ([plan(10), arch(8)], None)])
def test_a_kept_answer_the_drawings_change_under_comes_back_with_keep(recs, ivs):
    j = _kept()
    j.build(recs, ivs)
    assert j.applied() == [None]
    pq = j.screen()[0]
    assert pq["conflict"] and [o["label"] for o in pq["options"] if o["keep"]] == ['No, keep 8"'], (pq["question"], pq["options"])
    keep = next(o for o in pq["options"] if o["keep"])
    j.answer(j.ask(), keep["id"], name="Cy")
    assert j.applied()[0]["height_in"] == float(j.qs[0]["floor_to_floor_in"]) - 8


def test_the_architects_other_figure_prefills_another_thickness_and_is_named():
    j = J().build([plan(8), arch(9)])
    j.answer(j.ask(), "o1" if j.ask()["options"][0]["slab_in"] == 8 else "o2")
    j.build([plan(10), arch(9)])
    other = j.screen()[0]["other"]
    assert other["prefill"] == 9.0 and other["note"] == 'The architect\'s A-601 prints 9".', other


def test_two_roofs_are_listed_apart():
    def lv(a, at_, b, bt, inches):
        return {"from": a, "to": b, "from_token": at_, "to_token": bt, "inches": Fraction(inches), "text": f"{inches // 12}'-{inches % 12}\""}
    ivs = [lv("LOWER ROOF", "ROOF", "MAIN ROOF", "ROOF", 124), lv("MAIN ROOF", "ROOF", "BULKHEAD", "BULKHEAD", 130)]
    r = [rec("S-207", "ROOF FRAMING PLAN", 'SLAB THICKNESS AT ROOF, U.O.N.: 8"', "r1"), rec("S-208", "BULKHEAD FRAMING PLAN", 'SLAB THICKNESS, U.O.N.: 8"', "r2")]
    j = Job().build(r, ivs)
    while j.plan()["asks"]:
        j.answer(j.plan()["asks"][0], "slab:10", name="Ann")
    facts, _un = dh.slab_facts_ex(r, storeys=["ROOF", "BULKHEAD"])
    said = " ".join(i["sentence"] for i in pdis.slab_findings({"sheet": "A", "title": "S", "levels": [], "intervals": ivs, "proof": True}, facts, j.qs, j.a))
    assert said.count("Ann entered") == 2 or ("roof" in said and "bulkhead" in said), said


# ── 5 and the whole: every floor with a head has a question, and it can be settled at the true thickness ────────

W = ['10"', '8"', "10", "BEAMS 12x24 U.O.N.", '#5 @ 12" O.C.', 'COVER 3/4"', 'WALLS 12" THK.', "CONCRETE 5000 PSI", "SEE PLAN",
     '3 1/4" LW CONC. ON 3" DECK', 'T = 10"', '14" AT CORE', "REINF. #5 @ 12 E.W."]
G = ['36" THK. MAT SLAB', '36" THK. SLAB', 'ALL SLABS 10" THK.', 'SLAB ON GRADE 6"']


def _layout(R):
    rs = []
    if R.random() < .4:
        rs.append(arch(8))
    if R.random() < .3:
        rs.append(rec("S-213", S3[1], f'{HEAD} 8"', "p9"))
    if R.random() < .2:
        rs.append(rec("S-100", "FOUNDATION PLAN", R.choice(G), "f"))
    has_head = R.random() < .85
    if has_head:
        rs.append(head())
        y = 100
        for i in range(R.randint(0, 4)):
            own = i == 0 and R.random() < .7
            x, y = 305 if own else 100, y if own else y + 16
            rs.append(at(R.choice(W), x, y))
    return rs, has_head


def test_property_every_floor_with_a_head_is_asked_can_be_settled_and_nothing_applies_without_a_tap():
    R = random.Random(11)
    for seed in range(1500):
        rs, has_head = _layout(R)
        j = J().build(rs)
        if has_head:
            assert j.qs, (seed, [r["quote"] for r in rs], j.built["not_asked"])
        if not j.qs:
            continue
        assert j.applied() == [None], (seed, [r["quote"] for r in rs], j.applied())
        true = R.choice((8, 10, 12))
        ask = j.ask()
        pq = dh.person_question(ask, j.a)
        assert pq["other"]["label"] == _label(pq), seed
        assert not any("It could be" in o["label"] for o in pq["options"] if pq["one_figure"]), (seed, pq["options"])
        j.answer(ask, f"slab:{true}")
        got = j.applied()[0]
        assert got and got["height_in"] == 124 - true and not j.plan()["asks"], (seed, [r["quote"] for r in rs], got)
