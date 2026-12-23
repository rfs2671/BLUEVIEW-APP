"""Re-review of 9bd794b2 (2026-12-22): the evidence never interprets, everything it holds can be opened, and nothing that could be a
second thickness sits only in the last, uncounted line."""
from __future__ import annotations

import random
import re

import pytest

from lib import plan_deck_height as dh
from tests.test_deck_review_1133g import Job, arch, iv, note, rec

PLAN = "3RD FLOOR FRAMING PLAN"
PAGES = [{"sheet_number": "S-203", "sheet_title": PLAN, "_id": "p3", "discipline": "ST"}]
N8 = 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"'


def st(text, **kw):
    return rec("S-203", PLAN, text, "p3", **kw)


def at(text, x, y=100, w=20):
    return st(text, bbox=[x, y, x + w, y + 12])


HEAD = st("SLAB THICKNESS AT FLOOR, U.O.N.:", bbox=[100, 100, 300, 112])


def arch_deck(t):
    return rec("A-601", "ASSEMBLIES", f'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: {t}" CONCRETE SLAB ON METAL DECK', "a2", disc="AR",
               rt="schedule")


def build(recs, ivs=None, pages=PAGES):
    return Job().build(recs, ivs or [iv(2, 3)], pages)


def stands_after_change(r1, r2):
    """a person answers on the first drawing; is that answer still applied on the second?"""
    j = build(r1)
    a = j.plan()["asks"]
    assert a, j.built["not_asked"]
    j.answer(a[0], a[0]["options"][0]["id"])
    assert j.applied()[0] is not None
    j.build(r2, [iv(2, 3)], PAGES)
    return j.applied()[0] is not None


def shown(j):
    """[(question, the texts that can be opened from it: listed with their crop address, or a source a button opens)]"""
    out = []
    for q in j.plan()["asks"]:
        pq = dh.person_question(q, j.a)
        lst = dh._listed(q.get("unread_structural") or [], q.get("other_notes") or [])
        listed = [lst[n["n"]] for n in pq["notes"] + pq["general_notes"] + pq["also_notes"]]
        texts = {dh._note_key(u["sheet"], u.get("full") or u.get("quote")) for u in listed}
        assert len(q["options"]) == 0 or pq["pictures"]
        texts |= {dh._note_key(f["sheet"], f["quote"]) for o in q["options"] for f in o.get("facts") or []}
        out.append((q, texts))
    return out


def assert_reachable(j):
    for q, texts in shown(j):
        for ev in (q.get("evidence_by") or {"": q.get("evidence")}).values():
            missing = [row for row in ev["text"] if row not in texts]
            assert not missing, (q["floor"], missing)


def places(j, text):
    q = j.plan()["asks"][0]
    pq = dh.person_question(q, j.a)
    lst = dh._listed(q.get("unread_structural") or [], q.get("other_notes") or [])
    mine = lambda rows: any(text in str(lst[n["n"]].get("full") or "") for n in rows)
    return mine(pq["notes"] + pq["general_notes"]), mine(pq["also_notes"])


# ── the evidence never interprets ───────────────────────────────────────────

CHANGES = [("SLAB THK. - 10", "SLAB THK. - 12"), ("SLAB TYP. - 8 THK", "SLAB TYP. - 12 THK"), ("CONC. SLAB TYP. - 10", "CONC. SLAB TYP. - 14"),
           ("SLAB T-10", "SLAB T-14"), ("+/- 1'-2\" THICK SLAB AT CORE", "+/- 1'-6\" THICK SLAB AT CORE"), ("SLAB (+1'-2\") THICK", "SLAB (+1'-6\") THICK"),
           ("SLAB THK 10%", "SLAB THK 12%"), ("DROP PANEL SLAB DP-10 THK", "DROP PANEL SLAB DP-12 THK"), ('SLAB 10/S-501', "SLAB 12/S-501"),
           ("SLAB #10 THK", "SLAB #12 THK"), ('SLAB #5@10"', 'SLAB #5@14"'), ('10" FLAT PLATE', '12" FLAT PLATE'), ('MAT 36"', 'MAT 42"'),
           ("CONC FLR DEPTH 10", "CONC FLR DEPTH 12"), ("SLAB SEVENTEEN INCHES", "SLAB NINETEEN INCHES"), ("SLAB TWENTY-TWO", "SLAB THIRTY")]


@pytest.mark.parametrize("a,b", CHANGES)
def test_a_changed_number_is_asked_again(a, b):
    assert not stands_after_change([arch(8), st(a)], [arch(8), st(b)]), (a, b)


@pytest.mark.parametrize("a,b", [("5", "7"), ("5", "12")])
def test_a_changed_architect_note_that_was_shown_is_asked_again(a, b):
    assert not stands_after_change([st(N8), arch_deck(a)], [st(N8), arch_deck(b)])
    assert not stands_after_change([st(N8)], [st(N8), arch_deck(b)])


@pytest.mark.parametrize("values,changed", [(["10"], ["12"]), (['8"', '10"'], ['8"', '14"']), (['8"'], ['14"'])])
def test_a_head_and_its_value_rows_are_one_note_in_the_evidence(values, changed):
    rows = lambda vs: [arch(8), HEAD] + [at(v, 305 + 35 * i) for i, v in enumerate(vs)]
    assert not stands_after_change(rows(values), rows(changed))


@pytest.mark.parametrize("values", [["10"], ['8"', '10"'], ['8"', '14"']])
def test_a_head_without_exactly_one_inch_figure_asks_and_shows_the_rows(values):
    j = build([arch(8), HEAD] + [at(v, 305 + 35 * i) for i, v in enumerate(values)])
    assert j.states() == ["ask"]
    q = j.plan()["asks"][0]
    said = " ".join(str(u.get("full")) for u in q["unread_structural"] + q["other_notes"])
    assert all(v in said for v in values), said
    assert_reachable(j)


def test_a_value_two_rows_under_its_head_still_goes_with_it():
    j = build([arch(8), HEAD, at("U.O.N.", 100, 116, 60), at("12", 100, 132)])
    assert j.states() == ["ask"] and any("12" in r for r in j.qs[0]["evidence"]["text"])


# ── a second thickness, in many forms ───────────────────────────────────────

_WORDS = dict(enumerate("TEN ELEVEN TWELVE THIRTEEN FOURTEEN FIFTEEN SIXTEEN SEVENTEEN EIGHTEEN NINETEEN".split(), 10)) | {20: "TWENTY", 30: "THIRTY", 40: "FORTY"} | dict(enumerate("ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE".split(), 1))


def _word(n):
    return _WORDS[n] if n in _WORDS else f"{_WORDS[n - n % 10]}-{_WORDS[n % 10]}"


FORMS = [
    lambda n: f"SLAB SHALL BE {_word(n)} INCHES", lambda n: f"SLAB {_word(n)} AT CORE", lambda n: f"SLAB SHALL BE {_word(n)} ({n}) INCHES",
    lambda n: f"SLAB THK. - {n}", lambda n: f"CONC. SLAB TYP. - {n}", lambda n: f"CONC. SLAB U.O.N. - {n}", lambda n: f"SLAB S1: {n}",
    lambda n: f"SLAB T-{n}", lambda n: f"SLAB THK-{n}", lambda n: f"SLAB TYP-{n}", lambda n: f"SLAB DEPTH = {n}", lambda n: f"{n} CONC. SLAB",
    lambda n: f"PLANK {n}", lambda n: f"MAT {n}", lambda n: f'{n}" FLAT PLATE', lambda n: f"SLAB +/- {n} INCHES",
    lambda n: f"EXIST. SLAB DEPTH +/- {n // 12}'-{n % 12}\"", lambda n: f'CONC. SLAB - {n}" THK.', lambda n: f"SLAB {n}.5 THK",
    lambda n: f"SLAB {n / 12:.2f}'", lambda n: f"SLAB DEPTH -{n}", lambda n: f"SLAB (-{n})", lambda n: f"T/SLAB +{n}.50",
    lambda n: f"Schedule 1 | MARK | THK | S1 | {n}", lambda n: f"Schedule 2 | SLAB MARK | THICKNESS (IN) | S1 | {n} | #5@12\" O.C.",
    lambda n: f'PROVIDE {n}" SLAB AT CORE', lambda n: f"SLAB AT CORE {n} S-501.00",
]


def _records(form, n):
    text = FORMS[form](n)
    return [st(text, rt="schedule" if text.startswith("Schedule") else "note")], text


@pytest.mark.parametrize("seed", range(len(FORMS) * 4))
def test_property_a_second_thickness_is_read_asked_or_counted_and_a_new_number_asks_again(seed):
    rng = random.Random(seed)
    form = seed % len(FORMS)
    n, m = rng.sample(range(10, 47), 2)
    recs, text = _records(form, n)
    j = build([st(N8), arch(8)] + recs)
    counted, uncounted = places(j, text)
    asked = j.states() == ["ask"]
    read = any(o.get("slab_in") == n for q in j.plan()["asks"] for o in q["options"])
    assert read or asked or counted, (text, j.states(), uncounted)
    assert not (uncounted and not counted and not asked and not read), text
    assert_reachable(j)
    assert not stands_after_change([st(N8), arch(8)] + recs, [st(N8), arch(8)] + _records(form, m)[0]), (text, m)


@pytest.mark.parametrize("seed", range(120))
def test_property_everything_the_evidence_holds_can_be_opened_from_the_question(seed):
    rng = random.Random(1000 + seed)
    pool = [st(N8), arch(8), arch("8.5"), arch_deck(5), HEAD, at("12", 305), st("SLAB REINF. #5@12\" O.C."), st("SLAB CONCRETE 6000 PSI"),
            st('10" THK. SLAB AT CORE'), st("COMPACTED FILL IN 6 LIFTS"), st("BASE PLATE 3/4\""), st('SLAB THICKNESS 8" AND 10" AT BAY 2'),
            rec("S-500", "TYPICAL CONCRETE DETAILS", "ALL SLABS SHALL BE 10 U.O.N.", "S-500"), rec("S-501", "SECTIONS", "SLAB OPENING 2", "S-501"),
            note("S-202", 2, 8), st("T.O. SLAB EL. +10'-8\"")]
    recs = rng.sample(pool, rng.randrange(2, 9))
    j = build(recs, [iv(1, 2), iv(2, 3, 130)])
    assert_reachable(j)


# ── listing ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", ["THK-10 SLAB", "SLAB TYP-10", "SLAB DP-10", "SLAB DEPTH +10.50", "SLAB EL. THK +1'-2\""])
def test_a_letters_number_is_a_sheet_only_for_this_sets_sheets_and_a_sign_only_an_elevation_when_said(text):
    assert dh.unmarked_numbers(text, prefixes=("S", "A")) != []


@pytest.mark.parametrize("text", ["SLAB SEE S-501", "T.O. SLAB EL. +10'-8\"", "SLAB ELEV. -0'-2\"", "1ST & 4TH LAYERS OF SLAB", "ONE WAY SLAB"])
def test_marked_numbers_are_still_not_counted(text):
    assert dh.unmarked_numbers(text, prefixes=("S",)) == []


def test_a_notes_own_list_number_is_not_counted():
    for t in ["10. SLAB ON DECK", "NOTE 3: SLAB REINFORCEMENT", "1.. SEE PLANS FOR SLAB THICKNESS"]:
        assert dh._note_numbers({"full": t}, ("S",)) == [], t


def test_every_slab_question_carries_the_general_line():
    g = rec("S-500", "TYPICAL CONCRETE DETAILS", "ALL SLABS SHALL BE 10 U.O.N.", "S-500")
    j = Job().build([note("S-202", 2, 8), note("S-203", 3, 8), g], [iv(1, 2), iv(2, 3, 130)])
    lines = [pq["general_line"] for pq in j.screen()]
    assert lines == ["1 general slab note for every floor"] * 2
    j.answer(j.plan()["asks"][0], dh.NOT_SURE)
    assert all(pq["general_line"] == lines[0] for pq in j.screen())


def test_the_last_line_claims_nothing():
    j = build([st(N8), st("SLAB REINF. #5@12\" O.C."), st("SLAB CONCRETE 6000 PSI")])
    assert j.screen()[0]["also_line"] == "Also on these sheets: 2 more slab notes"


@pytest.mark.parametrize("text", ['MAT 36"', "BASE PLATE 2", "SLAB DEPTH 10", "DEPTH: 10", "CONC FLR 10", "CONCRETE FLOOR - 10"])
def test_the_server_fetches_every_word_the_evidence_uses(text):
    assert re.search(dh.retrieval_regex(), text, re.I), text


# ── "Not sure" and the foundation plan ──────────────────────────────────────

def test_not_sure_never_replaces_who_picked():
    j = Job().build([note("S-202", 2, 8)])
    j.answer(j.plan()["asks"][0], "o1", name="Ann")
    j.build([note("S-202", 2, 10)])
    row = j.answer(j.plan()["asks"][0], dh.NOT_SURE, name="Bob")
    assert row["answered_by_name"] == "Ann" and row["unsure_by_name"] == "Bob"
    assert 'Ann said 8".' in j.screen()[0]["read_note"] and j.screen()[0]["changed"].endswith("Bob was not sure."), j.screen()[0]["read_note"]
    assert dh.answer_words(row).startswith("Bob answered Not sure")


def _with_foundation(title):
    f = rec("S-100", title, '36" THK. MAT SLAB', "f")
    pages = [{"sheet_number": "S-100", "sheet_title": title, "_id": "f", "discipline": "ST"}]
    return Job().build([note("S-202", 2, 8), note("S-203", 3, 8), f], [iv(1, 2), iv(2, 3, 130)], pages)


@pytest.mark.parametrize("title", ["FOUNDATION PLAN", "MAT SLAB PLAN", "FOOTING PLAN", "FOUNDATION & PILE CAP PLAN", "FOUNDATION PLAN PART 1 OF 2"])
def test_a_foundation_plan_does_not_make_the_floors_above_ask(title):
    j = _with_foundation(title)
    assert j.states() == ["ask", "propose"], (title, j.states())
    upper = j.qs[1]
    # ruled 2026-12-22: listed on the floors above like any general sheet's note; it never blocks or changes their proposal
    assert not upper["unread_structural"] and any("MAT SLAB" in r for r in upper["evidence"]["text"])
    assert [o["slab_in"] for o in upper["options"]] == [8.0]
    assert any("MAT SLAB" in r for r in j.qs[0]["evidence"]["text"])


@pytest.mark.parametrize("title", ["FDN. PLAN", "FOUNDATION AND 3RD FLOOR PLAN", "FOUNDATION PLAN AT ADDITION"])
def test_a_title_that_does_not_say_so_in_known_words_stays_could_not_tell(title):
    assert _with_foundation(title).states()[1] == "ask", title
