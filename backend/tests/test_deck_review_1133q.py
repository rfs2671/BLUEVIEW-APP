"""The last review of the slab questions (2026-12-22): three ways a printed thickness was hidden or not offered, and five
smaller ones. Each is a general rule, checked over layouts and record orders, not one sheet's shape."""
from __future__ import annotations

import random
from datetime import timedelta
from fractions import Fraction

import pytest

from lib import plan_deck_height as dh
from tests.test_deck_review_1133g import S3, T0, Job, arch, iv, note, rec

HEAD = "SLAB THICKNESS AT FLOOR, U.O.N.:"
PAGES = [{"sheet_number": "S-203", "sheet_title": S3[1], "_id": "p3", "discipline": "ST"}]


def st(text, **kw):
    return rec(*S3[:2], text, "p3", **kw)


def head(box=(100, 100, 300, 112)):
    return st(HEAD, bbox=list(box))


def at(text, x=305, y=100, w=30):
    return st(text, bbox=[x, y, x + w, y + 12])


def job(recs, intervals=None, pages=PAGES):
    return Job().build(recs, intervals or [iv(2, 3)], pages)


def buttons(j):
    """the slab thicknesses the floor's question offers, "It could be" ones included"""
    out = set()
    for a in j.plan()["asks"]:
        for o in dh.person_question(a, j.a)["options"]:
            out.add(o["label"].replace("Yes, ", "").replace("It could be ", "").split('"')[0])
    return out


def screen_words(j):
    return str(j.screen()) + str([q["evidence"]["text"] for q in j.qs])


# ── P1-1: a foundation sheet is a general sheet; its title only stops it blocking the floors above ──────────────

FP = [{"sheet_number": "S-100", "sheet_title": "FOUNDATION PLAN", "_id": "f", "discipline": "ST"}]


def found(text):
    return rec("S-100", "FOUNDATION PLAN", text, "f")


@pytest.mark.parametrize("text", ['ALL FLOOR SLABS SHALL BE 10" THK. U.O.N.', 'TYPICAL SUPERSTRUCTURE SLAB 10" THICK',
                                  'SLAB THICKNESS, U.O.N.: 24"', 'FOUNDATION AND FLOOR SLABS 12" THK.', '2ND FLOOR SLAB 10" THK.'])
def test_a_note_on_a_foundation_plan_that_is_not_the_foundations_reaches_the_upper_floors(text):
    j = job([note("S-202", 2, 8), note("S-203", 3, 8), found(text)], [iv(1, 2), iv(2, 3)], FP)
    top = next(q for q in j.qs if q["level_token"] == "FLOOR_2")
    assert any("S-100" in t for t in top["evidence"]["text"]), (text, top["evidence"]["text"])


@pytest.mark.parametrize("text", ['36" THK. MAT SLAB', 'FOOTING SLAB 24" THK.', '5" SLAB ON GRADE', '5" S.O.G. SLAB', 'FOUNDATION SLAB 24"'])
def test_a_foundation_note_never_blocks_or_changes_the_proposal_above_it(text):
    j = job([note("S-202", 2, 8), note("S-203", 3, 8), found(text)], [iv(1, 2), iv(2, 3)], FP)
    top = next(q for q in j.qs if q["level_token"] == "FLOOR_2")
    # listed like any general sheet's note; the floor above still proposes its own sheet's figure and nothing else
    assert any("S-100" in t for t in top["evidence"]["text"]) and top["state"] == "settled" and not top["unread_structural"], (text, top)
    assert [o["slab_in"] for o in top["options"]] == [8.0], (text, top["options"])


# ── P1-2: the next note in the box does not stop a clear figure being read ──────────────────────────────────────

@pytest.mark.parametrize("under", ["BEAMS 12x24 U.O.N.", "5. SEE ARCH FOR 2 HR WALLS", "COLUMNS SEE SCHEDULE", "LAP SPLICE 48 BAR DIA.",
                                   "CAMBER L/360", '2. TOP BARS #5 @ 12" O.C.', 'COVER 3/4" U.O.N.'])
def test_the_figure_beside_the_head_is_read_whatever_stands_under_it(under):
    j = job([head(), at('10"'), at(under, 100, 116, 200)])
    assert [o["label"] for o in j.screen()[0]["options"]] == ['Yes, 10" slab'], j.screen()
    assert under in screen_words(j)


def test_two_figures_where_one_is_read_are_both_offered():
    j = job([head(), at('10"'), at('WALLS 12" THK. U.O.N.', 100, 116, 200)])
    assert buttons(j) == {"10", "12"} and j.screen()[0]["question"] == "The 2nd floor: how thick is the slab over it?"


def test_one_figure_that_is_not_a_plain_note_is_offered_and_never_proposed():
    j = job([head(), at('WALLS 12" THK. U.O.N.', 100, 116, 200)])
    assert buttons(j) == {"12"} and not any(a.get("proposal") for a in j.plan()["asks"]) and j.states() == ["ask"]


def test_property_every_figure_on_the_heads_line_or_directly_under_it_is_a_button():
    rng = random.Random(1133)
    others = ["BEAMS 12x24", '#5 @ 12" O.C.', "SEE SCHEDULE", "CAMBER L/360", "CONCRETE 5000 PSI", "NOTE 4"]
    shapes = ['{}"', 'WALLS {}" THK.', '{}" SLAB AT CORE', 'PROVIDE {}" SLAB', '{}"  TYP.', '({}")']
    for seed in range(400):
        recs, seen = [head()], set()
        for slot in rng.sample(("beside", "under"), rng.randint(1, 2)):
            v = rng.choice([6, 8, 10, 12, 14])
            text = rng.choice(shapes).format(v)
            seen.add(str(v))
            recs.append(at(text) if slot == "beside" else at(text, rng.choice([100, 150, 240]), rng.choice([114, 120, 134]), 60))
        for _ in range(rng.randint(0, 4)):                       # other notes further down the column
            recs.append(at(rng.choice(others), 100, rng.choice([160, 175, 190, 220]), 200))
        rng.shuffle(recs)
        j = job(recs)
        assert seen <= buttons(j), (seed, [r["quote"] for r in recs], seen, buttons(j), j.built["not_asked"])


# ── P1-3: a value outside the box, or with no position, is in the evidence and the list ─────────────────────────

def _away(kind, text):
    if kind == "no position":
        return st(text)
    x, y = {"left": (60, 100), "far right": (1200, 100), "five lines under": (100, 172), "just above": (100, 84)}[kind]
    return at(text, x, y)


@pytest.mark.parametrize("where", ["left", "far right", "five lines under", "just above", "no position"])
def test_an_edited_figure_outside_the_box_asks_again(where):
    j = job([arch(8), head(), _away(where, '10"')])
    assert any('10"' in str(n["quote"]) for s in j.screen() for n in s["notes"] + s["general_notes"] + s["also_notes"]), where
    j.answer(j.plan()["asks"][0], j.plan()["asks"][0]["options"][0]["id"])
    assert j.applied()[0] is not None
    j.build([arch(8), head(), _away(where, '12"')], [iv(2, 3)], PAGES)
    assert j.applied()[0] is None, where


def test_a_head_with_no_position_keeps_the_rows_on_its_page_in_the_evidence():
    nb = st(HEAD)
    j = job([arch(8), nb, at('10"')])
    j.answer(j.plan()["asks"][0], j.plan()["asks"][0]["options"][0]["id"])
    j.build([arch(8), nb, at('12"')], [iv(2, 3)], PAGES)
    assert j.applied()[0] is None


# ── P2: order, lines, words ─────────────────────────────────────────────────────────────────────────────────────

def _hashes(recs):
    return [(q["key"], q["evidence"]["hash"], q["id"]) for q in Job().build(recs, [iv(2, 3)], PAGES).qs]


def test_the_order_records_come_in_changes_nothing_however_many_there_are():
    rng = random.Random(7)
    recs = [arch(8), head()] + [at(f"LINE {i} IS {i}", 100 + (i % 3) * 60, 116 + 13 * (i // 3), 55) for i in range(45)]
    want = _hashes(recs)
    for _ in range(60):
        r = [dict(x) for x in recs]
        rng.shuffle(r)
        assert _hashes(r) == want


def test_one_line_moved_a_third_of_a_point_changes_nothing():
    row = [arch(8), head(), at('8"', 305, 100.4), at("10", 340, 100.6), at("CORE 12", 400, 99.6)]
    moved = [dict(x, bbox=[x["bbox"][0], x["bbox"][1] + .3, x["bbox"][2], x["bbox"][3] + .3]) if x.get("bbox") else x for x in row]
    assert _hashes(row) == _hashes(moved)


@pytest.mark.parametrize("before,after,said", [
    ("PROVIDE 1'-2\" SLAB", "PROVIDE 1'-6\" SLAB", "S-203 now prints 1'-6\" (it printed 1'-2\")."),
    ("SLAB DEPTH: 1'-2\"", "SLAB DEPTH: 2'-2\"", "S-203 now prints 2'-2\" (it printed 1'-2\")."),
    ('PROVIDE 10" SLAB', None, "A slab note on S-203 changed.")])
def test_what_changed_prints_the_whole_figure_and_never_calls_an_old_one_new(before, after, said):
    n8 = st('SLAB THICKNESS AT FLOOR, U.O.N.: 8"')
    j = job([arch(8), n8, st(before)])
    j.answer(j.plan()["asks"][0], j.plan()["asks"][0]["options"][0]["id"])
    j.build([arch(8), n8, st(after)] if after else [arch(8), n8, st(before), st(before)], [iv(2, 3)], PAGES)
    changed = j.screen()[0]["changed"]
    assert said in changed, changed


def test_two_roofs_keep_their_own_printed_names():
    def lv(a, at_, b, bt, inches):
        return {"from": a, "to": b, "from_token": at_, "to_token": bt, "inches": Fraction(inches), "text": f"{inches // 12}'-{inches % 12}\""}
    j = Job().build([rec("S-207", "ROOF FRAMING PLAN", 'SLAB THICKNESS AT ROOF, U.O.N.: 8"', "r1"),
                     rec("S-208", "BULKHEAD FRAMING PLAN", 'SLAB THICKNESS, U.O.N.: 10"', "r2")],
                    [lv("LOWER ROOF", "ROOF", "MAIN ROOF", "ROOF", 124), lv("MAIN ROOF", "ROOF", "BULKHEAD", "BULKHEAD", 130)])
    assert [s["question"].split(":")[0] for s in j.screen()] == ["The lower roof", "The main roof"]


@pytest.mark.parametrize("choice", [dh.UNSURE, dh.NOT_SURE])
def test_not_sure_after_a_yes_says_who_said_what_and_who_was_not_sure(choice):
    j = job([st('SLAB THICKNESS AT FLOOR, U.O.N.: 8"')] if choice == dh.UNSURE else [arch(8)])
    j.answer(j.plan()["asks"][0], j.plan()["asks"][0]["options"][0]["id"], name="Ann")
    day = (T0 + timedelta(minutes=1)).strftime("%b %d").replace(" 0", " ")
    j.answer(j.qs[0], dh.UNSURE, name="Bob")
    pq = j.screen()[0]
    assert pq["changed"] == f'Ann said 8" on {day}. Bob was not sure.', pq["changed"]
    j.answer(j.plan()["asks"][0], dh.UNSURE, name="Cy")
    assert j.screen()[0]["changed"] == f'Ann said 8" on {day}. Cy was not sure.', j.screen()[0]["changed"]
