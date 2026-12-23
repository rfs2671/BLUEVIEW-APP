"""The ninth independent review of #1133 (2026-12-22): ONE accounting invariant. Every record a structural sheet prints that mentions
slab / deck / topping / thickness and holds a digit ends in exactly one of
  (a) a fact,  (b) an ask scoped to the floors its sheet places (plus the floors the record itself names; every floor when the title
  cannot be placed; the floor above a cellar for a cellar-only plan),  (c) "not a slab figure" with a reason from a closed list, and only
  when EVERY digit is consumed by an anchored non-figure token.
Nothing is dropped by a skip, a narrow regex or a fallback. Each behaviour test was shown failing on 5436493d first.
Run alone: python -m pytest tests/test_deck_review_1133e.py -q -p no:randomly"""
import random
from fractions import Fraction

import pytest

from lib import plan_deck_height as dh
from tests.test_deck_review_1133 import TYPES, note

K = "SLAB THICKNESS AT FLOOR, U.O.N.: "


def _ask_levels(recs):
    """{token} the questions' blockers cover after reading `recs` through the library path the server uses."""
    facts, un = dh.slab_facts_ex(recs)
    unread = dh.unread_structural_safe([], facts, recs, unscoped=un)
    return facts, un, unread


def _state(recs, to_token, f2f=124):
    facts, un, unread = _ask_levels(recs)
    lv = {"sheet": "A-301", "title": "S", "levels": [], "proof": True,
          "intervals": [{"from": "x", "to": "y", "from_token": "FLOOR_0", "to_token": to_token, "inches": Fraction(f2f), "text": "10'-4\""}]}
    built = dh.build_questions("p", lv, facts, TYPES, unread=unread)
    return [q["state"] for q in built["questions"]] or ["not_asked"], built


P5 = ("S-105", "5TH FLOOR FRAMING PLAN")
SETTLES = note(P5[0], P5[1], K + '8"', "p5")


# ── R3: the non-figure list is ANCHORED ─────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tail", ['AT EAST BAYS: 10.', 'AT STAIR CORE (10)', 'AT BAY A 10"', 'AT GRID D 12"', ': #8', 'AT CORE TYPE 10', 'AT CORE 10)',
                                  '(IN.): 10.', 'AT CORE F C 10"', 'AT CORE: 9 1/2.', 'AT CORE NOTE 10', 'AT CORE DETAIL 8"', 'AT CORE SHALL BE 10.',
                                  ': 12. SEE 1ST FLOOR'])
def test_r3_a_bare_number_after_a_head_is_never_a_note_number_a_grade_or_a_callout(tail):
    recs = [SETTLES, note("S-105A", P5[1], "SLAB THICKNESS " + tail, "p5b")]
    st, built = _state(recs, "FLOOR_5")
    assert st == ["ask"], (tail, st)


@pytest.mark.parametrize("tail", ["GRADE 60", "GR. 60", '#5@12" O.C.', "#5 BARS", "6000 PSI", "f'c = 4000 PSI", "ASTM A615", "ACI 318", "SEE 5/S-501",
                                  "SEE DETAIL 5", "SEE NOTE 3", "S-202.00"])
def test_r3_an_anchored_non_figure_still_leaves_the_head_a_label(tail):
    recs = [SETTLES, note("S-105A", P5[1], "SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH, ALL SLAB REINFORCEMENT: " + tail, "p5b")]
    assert dh.read_notes(recs[1]["quote"]) == [], tail


def test_r3_a_note_number_counts_only_at_the_start_of_the_record():
    assert dh.account_text("5. SLAB BASIC TOP BARS, U.O.N.: SEE PLAN")[0] == "non_figure"
    assert dh.account_text("SLAB THICKNESS AT CORE: 5. SEE PLAN")[0] == "figure"
    assert dh.account_text("SLAB THICKNESS AT CORE: 10.")[0] == "figure"


# ── R2: a record a reader regex matches but no reader reads asks ───────────────────────────────────────────────────

@pytest.mark.parametrize("text", ['SLAB AT CORE: 10" THK.', "SLAB THK. AT SL-2 AREA = 10 IN.", "FLOOR TYPE: F2 SLAB THICKNESS 10 IN",
                                  "DESCRIPTION: SLAB 10 THICK", '10" CONCRETE SLAB AT CORE', '10" IN-CAST MONOLITHIC SLAB AT CORE'])
def test_r2_a_record_that_matches_a_reader_but_gives_no_fact_asks_its_floors(text):
    recs = [SETTLES, note("S-105A", P5[1], text, "p5b")]
    st, built = _state(recs, "FLOOR_5")
    assert st == ["ask"], (text, st)


@pytest.mark.parametrize("text", ['12" THK. SLAB AT 5TH FLOOR TRANSFER AREA', '12" IN-CAST MONOLITHIC SLAB AT 5TH FLOOR',
                                  'SLAB AT 5TH FLOOR TRANSFER: 12" CONCRETE SLAB, THICKENED'])
def test_r2_a_detail_sheet_whose_record_names_a_floor_asks_that_floor(text):
    recs = [SETTLES, note("S-501", "TYPICAL DETAILS", text, "p9", rt="text")]
    st, built = _state(recs, "FLOOR_5")
    assert st == ["ask"], (text, st)


def test_r2_the_record_names_a_floor_the_sheet_does_not_place():
    recs = [note("S-103", "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT 7TH FLOOR: 10"', "p3"), note("S-107", "7TH FLOOR FRAMING PLAN", K + '8"', "p7")]
    assert _state(recs, "FLOOR_7")[0] == ["ask"]


# ── R4: a head with no figure on its row is never silently a label ──────────────────────────────────────────────────

def _head_and_value(value_text, head_box=(100, 100, 300, 112), value_box=(100, 114, 140, 126), page="pw"):
    head = note("S-105W", P5[1], "SLAB THICKNESS AT FLOOR, U.O.N.:", page, bbox=list(head_box), ordinal=1)
    val = note("S-105W", P5[1], value_text, page, bbox=list(value_box), ordinal=2)
    return head, val


def test_r4_a_head_without_a_figure_asks_when_the_rows_beside_it_were_not_read():
    head, _val = _head_and_value('10"')
    facts, un = dh.slab_facts_ex([head])
    assert facts == [] and [u["why"] for u in un] == ["note"] and "beside" in un[0]["reason"]


def test_r4_the_figure_in_the_next_row_is_read_with_its_head():
    head, val = _head_and_value('10"')
    facts, un = dh.slab_facts_ex([head, val], neighbour_pages=["pw"])
    assert [(float(f["inches"]), f["slab_tokens"]) for f in facts] == [(10.0, ["FLOOR_5"])] and un == []


def test_r4_the_figure_to_the_right_on_the_same_line_is_read_with_its_head():
    head, val = _head_and_value('10"', value_box=(305, 100, 340, 112))
    facts, un = dh.slab_facts_ex([head, val], neighbour_pages=["pw"])
    assert [float(f["inches"]) for f in facts] == [10.0] and un == []


def test_r4_two_figure_rows_beside_the_head_cannot_be_joined_so_it_asks():
    head, val = _head_and_value('10"', value_box=(305, 100, 340, 112))
    other = note("S-105W", P5[1], '12"', "pw", bbox=[345, 100, 385, 112], ordinal=3)
    facts, un = dh.slab_facts_ex([head, val, other], neighbour_pages=["pw"])
    # neither figure is read; both are offered (never settled), and the head stays listed
    assert sorted(float(f["inches"]) for f in facts) == [10.0, 12.0] and all(f["seen_only"] for f in facts)
    assert [u["why"] for u in un] == ["note"]


def test_r4_only_the_line_directly_under_the_head_is_read():
    head, val = _head_and_value('10"')
    other = note("S-105W", P5[1], '12"', "pw", bbox=[100, 128, 140, 140], ordinal=3)
    facts, un = dh.slab_facts_ex([head, val, other], neighbour_pages=["pw"])
    assert [float(f["inches"]) for f in facts] == [10.0] and not any(f["seen_only"] for f in facts) and un == []


def test_r4_a_head_with_no_figure_anywhere_beside_it_is_a_label_only_when_the_rows_were_read():
    head, _ = _head_and_value("x")
    far = note("S-105W", P5[1], '10"', "pw", bbox=[900, 900, 940, 912], ordinal=3)
    facts, un = dh.slab_facts_ex([head, far], neighbour_pages=["pw"])
    assert facts == [] and un == []
    facts, un = dh.slab_facts_ex([head, far])
    assert facts == [] and [u["why"] for u in un] == ["note"]


def test_r4_the_server_fetches_the_rows_beside_a_head_and_reads_them_with_it():
    import asyncio
    from unittest.mock import patch
    from bson import ObjectId
    import server
    from async_fake_mongo import AsyncFakeDB
    pid = str(ObjectId())
    db = AsyncFakeDB()
    head, val = _head_and_value('10"')
    for i, r in enumerate([head, val]):
        db["plan_records"].docs.append(dict(r, _id=ObjectId(), project_id=pid, ordinal=i + 1))
    db["plan_records"].docs[1]["quote"] = '10"'

    async def pages(p, retrieval=False, **_how):
        return ["pw"]

    async def no_levels(*a, **k):
        return None
    with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", pages), patch.object(server, "_level_evidence", no_levels):
        built, _types, facts = asyncio.new_event_loop().run_until_complete(server._deck_build(pid))
    assert [float(f["inches"]) for f in facts] == [10.0]


# ── R5: an own-level plan is never skipped ───────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("title", ["CELLAR FRAMING PLAN", "BASEMENT PLAN", "SUB-CELLAR PLAN", "CELLAR PLAN"])
@pytest.mark.parametrize("text", ['SLAB THICKNESS AT 1ST FLOOR: 12"', K + '12"', '12" THK. SLAB AT 1ST FLOOR', "SLAB THICKNESS: 12. SEE 1ST FLOOR"])
def test_r5_a_cellar_plan_note_asks_the_floor_above_it(title, text):
    recs = [note("S-101", title, text, "p1"), note("S-102", "1ST FLOOR FRAMING PLAN", K + '8"', "p2")]
    assert _state(recs, "FLOOR_1")[0] == ["ask"], (title, text)


def test_r5_a_level_the_slab_path_does_not_place_asks_every_floor():
    for title in ("MEZZANINE PLAN", "LOW ROOF FRAMING PLAN", "PENTHOUSE PLAN"):
        recs = [note("S-101", title, K + '12"', "p1"), note("S-102", "1ST FLOOR FRAMING PLAN", K + '8"', "p2")]
        assert _state(recs, "FLOOR_1")[0] == ["ask"], title


# ── R6: a failed read BLOCKS ──────────────────────────────────────────────────────────────────────────────────────────

def test_r6_the_unread_fallback_blocks_the_floors_it_covers():
    from unittest.mock import patch
    recs = [SETTLES]
    facts, un = dh.slab_facts_ex(recs)
    pages = [{"_id": "p5", "sheet_number": "S-105", "sheet_title": P5[1], "page_number": 1, "discipline": "ST", "file_id": "f"}]
    with patch.object(dh, "unread_structural", side_effect=RuntimeError("boom")):
        unread = dh.unread_structural_safe(pages, facts, recs)
    lv = {"sheet": "A-301", "title": "S", "levels": [], "proof": True,
          "intervals": [{"from": "4TH FLOOR", "to": "5TH FLOOR", "from_token": "FLOOR_4", "to_token": "FLOOR_5", "inches": Fraction(124), "text": "10'-4\""}]}
    built = dh.build_questions("p", lv, facts, TYPES, unread=unread)
    assert [q["state"] for q in built["questions"]] == ["ask"] or built["not_asked"]
    assert not [q for q in built["questions"] if q["state"] == "settled"]


def test_r6_a_failed_slab_reading_with_only_architect_rows_still_asks_never_says_no_thickness_is_printed():
    from unittest.mock import patch
    recs = [note("A-105", "5TH FLOOR PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "pa", disc="AR", rt="note")]
    with patch.object(dh, "_slab_facts_impl", side_effect=RuntimeError("x")):
        facts, un = dh.slab_facts_ex(recs)
    unread = dh.unread_structural_safe([], facts, recs, unscoped=un)
    lv = {"sheet": "A-301", "title": "S", "levels": [], "proof": True,
          "intervals": [{"from": "4TH FLOOR", "to": "5TH FLOOR", "from_token": "FLOOR_4", "to_token": "FLOOR_5", "inches": Fraction(124), "text": "10'-4\""}]}
    built = dh.build_questions("p", lv, facts, TYPES, unread=unread)
    assert not built["not_asked"] and built["questions"][0]["options"] == []                    # asked, never "no height"
    assert built["questions"][0]["unread_structural"]


def test_p2_a_blocker_record_carries_its_quote_and_its_reason():
    recs = [SETTLES, note("S-105A", P5[1], 'SLAB THICKNESS AT BAY A 10"', "p5b")]
    facts, un, unread = _ask_levels(recs)
    lv = {"sheet": "A-301", "title": "S", "levels": [], "proof": True,
          "intervals": [{"from": "4TH FLOOR", "to": "5TH FLOOR", "from_token": "FLOOR_4", "to_token": "FLOOR_5", "inches": Fraction(124), "text": "10'-4\""}]}
    built = dh.build_questions("p", lv, [], TYPES, unread=unread)
    for x in built["not_asked"]:
        assert x["records"] and all(r.get("quote") is not None and r.get("reason") for r in x["records"]), x
    for u in unread:
        assert u["reason"] and u["quote"] is not None


# ── the ACCOUNTING INVARIANT, as a property over random records x titles x layouts ───────────────────────────────────

TITLES = ["5TH FLOOR FRAMING PLAN", "3RD-5TH FLOOR FRAMING PLAN", "ROOF FRAMING PLAN", "CELLAR FRAMING PLAN", "MEZZANINE PLAN", "TYPICAL DETAILS", "GENERAL NOTES",
          "TYPICAL FLOOR FRAMING PLAN", "2ND FLOOR LEVEL PLAN", "", "BULKHEAD FRAMING PLAN", "1ST FLOOR FRAMING PLAN"]
FIGURES = ['SLAB THICKNESS AT FLOOR, U.O.N.: {n}"', 'SLAB THICKNESS AT CORE: {n}.', 'SLAB THICKNESS AT BAY A {n}"', '{n}" THK. SLAB AT 4TH FLOOR',
           '{n}" CONCRETE SLAB', 'SLAB AT CORE {n} IN.', 'DECK {n}" THICK', 'SLAB THICKNESS: ({n})', 'SLAB THK. AT CORE = {n} IN.', 'TOPPING {n}" THK.',
           'SLAB THICKNESS AT 5TH FLOOR: {n}"', 'SLAB THICKNESS (IN.): {n}.', '{n}" IN-CAST MONOLITHIC SLAB', 'SLAB THICKNESS AT CORE TYPE {n}']
NON_FIGURES = ["5. SLAB BASIC TOP BARS, U.O.N.: SEE PLAN", "SLAB CONCRETE STRENGTH, U.O.N.: 6000 PSI", "ALL SLAB REINFORCEMENT U.O.N.: GRADE 60, fy = 60,000 PSI",
               'SLAB BASIC BOTTOM BARS, U.O.N.: #5@12" O.C.', "TOP OF SLAB ELEVATION: SEE PLAN 1 S-202.00", "SLAB OPENING AT BATHROOM", "S-300 = EDGE OF SLAB",
               "TOP OF SLAB ELEV. SHALL BE 43.37' NAVD 88' U.O.N.", '6" THICK SOG. SEE FO. DWGS FOR INFO.', "2.1. SLAB AND BEAM TOP & BOTTOM REINFORCEMENT",
               'STAIR SLAB THICKNESS: 7"', '3 4" THICK DRAGONBOARD SEE S-1XX SERIES FOR DETAILS']


def _page_of(i):
    return f"pg{i}"


def _outcome(r, facts, un):
    pg = r["page_id"]
    if any(f["page_id"] == pg for f in facts):
        return "fact"
    if any(u["page_id"] == pg for u in un):
        return "ask"
    return "non_figure"


def test_the_accounting_invariant_over_random_records_titles_and_layouts():
    rng = random.Random(1133)
    for it in range(1500):
        recs = []
        want = {}
        for i in range(rng.randint(1, 4)):
            title = rng.choice(TITLES)
            bearing = rng.random() < 0.6
            n = rng.choice([4, 6, 8, 9, 10, 12, 14, 8.5, 250])
            text = rng.choice(FIGURES).format(n=n) if bearing else rng.choice(NON_FIGURES)
            if rng.random() < 0.3:
                text = f"{rng.randint(1, 9)}. " + text
            r = note(f"S-{100 + i}", title, text, _page_of(i), rt=rng.choice(["note", "text", "callout"]),
                     bbox=[rng.randint(0, 500), rng.randint(0, 500), 0, 0] if rng.random() < 0.5 else None)
            if r["bbox"] is not None:
                r["bbox"] = [r["bbox"][0], r["bbox"][1], r["bbox"][0] + 80, r["bbox"][1] + 12]
            else:
                del r["bbox"]
            recs.append(r)
            want[r["page_id"]] = (bearing, title, text)
        L = []
        facts, un = dh._slab_facts_impl(list(recs), ledger=L)
        slab = [r for r in recs if dh.is_slab_record(r)]
        assert len(L) == len(slab), (it, L, [r["quote"] for r in recs])
        for r in slab:
            bearing, title, text = want[r["page_id"]]
            out = _outcome(r, facts, un)
            if bearing:
                assert out in ("fact", "ask"), (it, title, text, out)
            if out == "ask":
                unread = dh.unread_structural([], facts, recs, unscoped=un)
                mine = [u for u in unread if u["page_id"] == str(r["page_id"])]
                assert mine and all(u["structural"] for u in mine), (it, title, text)
                toks = mine[0]["tokens"]
                if "*" not in toks:
                    from lib import plan_title_floors as TF
                    placed = dh.slab_tokens_of_title(title)
                    pt = TF.parse(title)
                    if placed:
                        assert set(placed) <= set(toks), (it, title, text, toks)
                    elif pt["status"] == "named" and pt["tokens"] and all(t in dh._CELLAR_FAMILY for t in pt["tokens"]):
                        assert "FLOOR_1" in toks, (it, title, text, toks)
                    else:
                        assert dh.named_levels(text), (it, title, text, toks)
                    for t in dh.named_levels(text):
                        assert t in toks, (it, title, text, toks)
        # an ask on a floor the sheet covers makes the floor ask: never settled
        for to in ("FLOOR_1", "FLOOR_3", "FLOOR_5", "ROOF"):
            asks = [u for u in dh.unread_structural([], facts, recs, unscoped=un) if u["why"] in ("note", "deck", "title") and u["structural"]
                    and ("*" in u["tokens"] or to in u["tokens"])]
            if asks:
                st, _b = _state(recs, to)
                assert "settled" not in st, (it, to, [r["quote"] for r in recs])


def test_a_record_that_prints_a_figure_never_ends_as_not_a_slab_figure_whatever_surrounds_it():
    rng = random.Random(7)
    pre = ["", "5. ", "NOTE 3: ", "GENERAL NOTES: 5. ", "1 S-202.00 "]
    post = ["", " 1 S-202.00", " SEE 5/S-501", " GRADE 60", " 6000 PSI", " (SEE DETAIL 5)", " #5@12\" O.C."]
    for _ in range(3000):
        n = rng.choice([4, 6, 8, 9, 10, 12, 14])
        core = rng.choice(['SLAB THICKNESS AT CORE: {n}"', '{n}" THK. SLAB', 'SLAB AT CORE {n} IN.', 'DECK {n}" THICK', 'SLAB THICKNESS AT CORE ({n})',
                           'SLAB THICKNESS AT CORE TYPE {n}', 'SLAB THICKNESS AT CORE DETAIL {n}"', 'SLAB THICKNESS AT CORE #{n}']).format(n=n)
        text = rng.choice(pre) + core + rng.choice(post)
        assert dh.account_text(text)[0] == "figure", text
