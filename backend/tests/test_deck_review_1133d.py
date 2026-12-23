"""The fourth independent review of #1133 (2026-12-22): a slab figure settles only when its clause matches a CLOSED template,
a figure over six feet is never a slab, a derived TYPICAL proposal never takes part in settling (as a fact or as a second
source), a structural sheet is never cited as the architect's, and a section whose marks are not the sheet's own text is
never proof (an empty mark list is not proof). Each test was shown failing on ec0c1538 first.
Run alone: python -m pytest tests/test_deck_review_1133d.py -q -p no:randomly"""
import asyncio
import os
import re
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from lib import plan_deck_height as dh
from lib import plan_title_floors as TF
from tests.test_deck_review_1133 import TYPES, iv, levels, note

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402

K = "SLAB THICKNESS AT FLOOR, U.O.N.: "


def _facts(title, text, **kw):
    facts, un = dh.slab_facts_ex([note("S-103", title, text, "p3", **kw)])
    return facts, [u for u in un if u["why"] != "other"]          # "other": shown beside the question, never an ask


# ── P1-F / P1-G: the closed template ───────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    '3 1/2" N.W. CONC. ON 2" METAL DECKING', '3 1/2" N.W. CONC. ON 2" MTL. DK.', '3 1/4" LWC; 3" COMPOSITE DECK',
    '3 1/4" LIGHTWEIGHT CONCRETE. 3" COMPOSITE METAL DECK BELOW', '3 1/2" TOTAL ABOVE 2" DECK', '3 1/2" OVERALL TOPPING ON 2" DECK',
    '3 1/4" (SEE NOTE 4) ON 3" COMPOSITE DECK', '3 1/4" LW CONC. SEE DECK NOTES', '3 1/4" LW CONC. TOPPING (6 1/4" TOTAL)',
    '3 1/4" TOPPING, 6 1/4" TOTAL', '3 1/4" LWC TOPPING OVER 3" 3VLI20', '8" (SEE PLAN)', '8" - VERULAM BRAND', '8"; 3" AT BULKHEAD',
    '8" ROOF DECK', '8" DECK', '8" OVERALL'])
def test_f_any_other_clause_is_asked_with_the_note_shown_never_settled(text):
    facts, un = _facts("3RD FLOOR FRAMING PLAN", K + text)
    assert facts == [], text
    assert [u["why"] for u in un] in (["deck"], ["note"]), text


@pytest.mark.parametrize("text,total", [
    ('8"', 8), ('8" 1 S-202.00', 8), ('8" N.W. CONC.', 8), ('8" LWC', 8), ('6 1/4" LW CONC', 6.25), ('8" NWC', 8),
    ('6 1/4" TOTAL (3 1/4" ON 3" DECK)', 6.25), ('6 1/4" (3 1/4" LW CONC. ON 3" COMPOSITE DECK)', 6.25), ('5" TOTAL ON 1 1/2" COMPOSITE METAL DECK', 5)])
def test_f_the_template_forms_settle_exactly_their_figure(text, total):
    facts, un = _facts("3RD FLOOR FRAMING PLAN", K + text)
    assert [float(f["inches"]) for f in facts] == [total] and not un, text


@pytest.mark.parametrize("key", ["SLAB THICKNESS AT FLOOR, U.O.N.: ", "SLAB THICKNESS: ", "SLAB THICKNESS AT FLOOR, TYP.: ", "5. SLAB THICKNESS AT FLOOR, U.O.N.: ",
                                 "NOTE 3: SLAB THICKNESS: "])
def test_g_the_key_forms(key):
    facts, un = _facts("3RD FLOOR FRAMING PLAN", key + '8"')
    assert [float(f["inches"]) for f in facts] == [8] and not un, key
    facts, un = _facts("3RD FLOOR FRAMING PLAN", key + '8" MTL. DK.')
    assert facts == [] and [u["why"] for u in un] == ["deck"], key


# ── P1-1: a keyed note applies only to the level it names, and only if the sheet covers it ─────────────────────

def test_p1_1_an_at_roof_note_on_a_third_floor_plan_settles_nothing_and_says_why():
    facts, un = _facts("3RD FLOOR FRAMING PLAN", "SLAB THICKNESS AT ROOF, U.O.N.: 10\"")
    assert facts == [] and [u["why"] for u in un] == ["note"] and "no such level" in un[0]["reason"]


def test_p1_1_an_at_roof_note_on_a_plan_that_covers_the_roof_applies_to_the_roof_only():
    facts, un = _facts("3RD FLOOR & ROOF FRAMING PLAN", "SLAB THICKNESS AT ROOF, U.O.N.: 10\"")
    assert [(float(f["inches"]), f["slab_tokens"]) for f in facts] == [(10.0, ["ROOF"])]
    assert [u["why"] for u in un] == ["note"] and "FLOOR_3" in un[0]["reason"]      # the 3rd floor is listed, never dropped


def test_p1_1_a_record_with_both_keys_gives_two_facts_each_with_its_own_scope():
    facts, un = _facts("3RD FLOOR & ROOF FRAMING PLAN", "SLAB THICKNESS AT FLOOR: 8\" SLAB THICKNESS AT ROOF: 10\"")
    assert sorted((float(f["inches"]), tuple(f["slab_tokens"])) for f in facts) == [(8.0, ("FLOOR_3",)), (10.0, ("ROOF",))] and not un


def test_p1_1_a_floor_key_on_a_roof_plan_is_the_plans_own_note():
    facts, un = _facts("ROOF FRAMING PLAN", "SLAB THICKNESS AT FLOOR, U.O.N.: 10\"")
    assert [(float(f["inches"]), f["slab_tokens"]) for f in facts] == [(10.0, ["ROOF"])] and not un


# ── P1-2: the template is anchored; every note in the record is read ───────────────────────────────────────────

@pytest.mark.parametrize("text", ['TOPPING SLAB THICKNESS: 3"', 'BALCONY SLAB THICKNESS: 6"', 'MIN. SLAB THICKNESS: 6"', 'CONCRETE TOPPING SLAB THICKNESS: 3"',
                                  'AT PODIUM, SLAB THICKNESS: 12"'])
def test_p1_2_anything_before_the_note_but_a_note_number_is_asked(text):
    facts, un = _facts("3RD FLOOR FRAMING PLAN", text)
    assert facts == [] and [u["why"] for u in un] in (["deck"], ["note"]), text


def test_p1_2_every_note_in_a_record_is_read_and_conflicting_figures_are_asked():
    facts, un = _facts("3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8" SLAB THICKNESS: 8"')
    assert [float(f["inches"]) for f in facts] == [8] and not un
    facts, un = _facts("3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8" SLAB THICKNESS: 10"')
    assert facts == [] and [u["why"] for u in un] == ["note"]
    facts, un = _facts("3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8" SLAB THICKNESS: 3" TOPPING')
    assert facts == [] and un


# ── P1-3: only the exact detail-callout forms are allowed after the figure ───────────────────────────────────────

@pytest.mark.parametrize("tail", [' DK-1', ' MD-3', ' PT-1', ' 1 DK-1', ' A-301'])
def test_p1_3_a_deck_or_pt_mark_is_not_a_callout(tail):
    facts, un = _facts("3RD FLOOR FRAMING PLAN", K + '8"' + tail)
    assert facts == [] and un, tail


def test_p2_5_a_pipe_inside_a_clause_is_asked():
    facts, un = _facts("3RD FLOOR FRAMING PLAN", K + '8" | SEE DECK SCHEDULE')
    assert facts == [] and un


# ── P2-6: a figure over the cap is listed with its reason, never as 'no slab read' ───────────────────────────────────

def test_p2_6_a_keyed_figure_over_the_cap_is_lost_with_its_reason_and_the_sheet_is_not_unread():
    r = note("S-103", "3RD FLOOR FRAMING PLAN", K + "10'-6\"", "p3")
    facts, un = dh.slab_facts_ex([r])
    assert facts == [] and [u["why"] for u in un] == ["note"] and "over 72 in" in un[0]["reason"]
    named = dh.unread_structural([{"sheet_number": "S-103", "sheet_title": r["sheet_title"], "page_id": "p3", "discipline": "ST"}], facts, [r], un)
    assert [u["why"] for u in named] == ["note"]


def test_g_a_roof_deck_note_is_asked():
    facts, un = _facts("ROOF FRAMING PLAN", K + '3 1/2" N.W. CONC. ON 3" METAL ROOF DECK')
    assert facts == [] and [u["why"] for u in un] == ["deck"]


# ── the cap: over six feet is not a slab, keyed or not ────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [K + "10'-6\"", K + "12'-0\"", K + "90\""])
def test_a_keyed_figure_over_six_feet_is_never_a_slab(text):
    assert _facts("3RD FLOOR FRAMING PLAN", text)[0] == []


def test_the_architects_figure_over_six_feet_is_never_a_slab():
    for d in ("5'-4\" SLAB TO SLAB", "4'-6\" SLAB TO UNDERSIDE OF DECK"):
        f = dh.slab_facts([note("A-501", "ASSEMBLIES", f"FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: {d}", "pa", disc="AR", rt="schedule")])
        assert f == [], d


# ── titles the closed vocabulary does not read are listed, never scoped ────────────────────────────────────────────

def test_a_see_bracket_is_a_reference_and_not_a_floor():
    facts, _un = _facts("3RD FLOOR FRAMING PLAN (SEE 5TH FLOOR FOR TRANSFER GIRDERS)", K + '14"')
    assert facts and "5" not in str([f.get("floors") for f in facts])


@pytest.mark.parametrize("title", ["2ND CELLAR FRAMING PLAN", "LOW ROOF FRAMING PLAN OVER 2ND FLOOR", "TYPICAL FLOOR FRAMING PLAN (EXCEPT 5TH FLOOR)",
                                   "PARKING FRAMING PLAN - 4 LEVELS",
                                   "3RD FLOOR FRAMING PLAN - BEAM B1", "ROOF PLAN ABOVE 2ND FLOOR"])
def test_a_title_with_a_word_outside_the_vocabulary_settles_no_floor(title):
    facts, un = _facts(title, K + '14"')
    assert facts == [] and [u["why"] for u in un] == ["title"], title
    lv = {"sheet": "A-301", "title": "BUILDING SECTION", "levels": [], "intervals": [iv(n, n + 1) for n in range(1, 6)], "proof": True}
    b = dh.build_questions("P", lv, facts, TYPES)
    assert all(q["state"] == "ask" for q in b["questions"]), title


# ── P1-H: a derived TYPICAL proposal is never a source of any kind ──────────────────────────────────────────

def _typ_rows(t5):
    return [note("S-102", "2ND-4TH FLOOR FRAMING PLAN", K + '8"', "p2"), note("S-103", "TYPICAL FLOOR FRAMING PLAN", K + '9"', "p3"),
            note("S-105", t5, K + '9"', "p5", tier="vision_read")]


@pytest.mark.parametrize("t5", ["LEVEL 5 - AREA A", "5TH FLOOR FRAMING PLAN"])
def test_h_a_typical_proposal_never_settles_the_slab_above_the_floor_below(t5):
    rows = _typ_rows(t5)
    ivs = [iv(n, n + 1, 144) for n in range(1, 6)]
    facts, _ = dh.slab_facts_ex(rows, storeys=[x["to_token"] for x in ivs], titles=rows)
    assert any(f.get("proposed") for f in facts)
    b = dh.build_questions("P", {"sheet": "A-301", "title": "BUILDING SECTION", "levels": [], "intervals": ivs, "proof": True}, facts, TYPES)
    q = next(q for q in b["questions"] if q["level_token"] == "FLOOR_4")
    assert q["state"] == "ask" and q["settled"] is None


def test_h_a_proposal_is_not_a_second_source_and_is_not_an_architect_view():
    iv5 = iv(4, 5, 144)
    struct = {"inches": __import__("fractions").Fraction(9), "sheet": "S-105", "slab_tokens": ["FLOOR_5"], "structural": True, "proposed": False,
              "read_by": "vision", "kind": "floor", "sheet_title": "5TH FLOOR FRAMING PLAN", "others": [], "uon": True}
    typ = dict(struct, sheet="S-103", structural=False, proposed=True, read_by="text", sheet_title="TYPICAL FLOOR FRAMING PLAN")
    sv = dh.structural_view(iv5, [struct, typ])
    assert sv and sv[0]["second"] == [] and not sv[0]["proof"]
    assert dh.architect_view(iv5, [struct, typ]) == []
    assert dh.settle(iv5, [struct, typ]) is None


def test_h_a_structural_sheets_figure_is_never_cited_as_the_architects():
    struct_unscoped = {"inches": __import__("fractions").Fraction(9), "sheet": "S-103", "slab_tokens": ["FLOOR_5"], "structural": False,
                       "proposed": False, "on_structural": True, "read_by": "text", "kind": "floor", "sheet_title": "5TH FLOOR", "others": []}
    assert dh.architect_view(iv(4, 5, 144), [struct_unscoped]) == []


# ── P1-I: the section's proof is the rows the marks were derived from ─────────────────────────────────────────

PID = ObjectId()
_SPEC = [("SECOND FLOOR", 1, "text_layer"), ("(+10' - 0\")", 2, "text_layer"), ("THIRD FLOOR", 3, "text_layer"), ("(+20' - 0\")", 4, "vision_read"),
         ("FOURTH FLOOR", 5, "text_layer"), ("(+30' - 0\")", 6, "text_layer"),
         ("+110.000", 10, "text_layer"), ("+120.000", 11, "text_layer"), ("+130.000", 12, "text_layer")]


def _proof(spec, ts="vector"):
    db = AsyncFakeDB()
    sec = ObjectId()
    for q, o, tier in spec:
        db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PID), "page_id": str(sec), "quote": q, "ordinal": o, "tier": tier,
                                        "source": tier, "record_type": "text", "sheet_number": "A-301", "sheet_title": "BUILDING SECTION"})
    with patch.object(server, "db", db):
        return asyncio.new_event_loop().run_until_complete(server._deck_levels_are_proof(str(PID), str(sec), {str(sec): ts}))


def test_i_a_picture_read_height_piece_beside_a_text_name_is_not_proof():
    assert _proof(_SPEC) is False


def test_i_the_same_section_all_text_is_proof():
    assert _proof([(q, o, "text_layer") for q, o, _ in _SPEC]) is True


def test_i_no_marks_from_the_proof_rows_is_not_proof():
    spec = [("SECOND FLOOR", 1, "vision_read"), ("(+10' - 0\")", 2, "vision_read"), ("THIRD FLOOR", 3, "vision_read"), ("(+20' - 0\")", 4, "vision_read"),
            ("+110.000", 10, "vision_read"), ("+120.000", 11, "vision_read")]
    assert _proof(spec) is False


def test_i_rows_that_yield_no_marks_at_all_are_not_proof():
    assert _proof([("(+10' - 0\")", 2, "text_layer")]) is False        # [] == [] is not success
    assert _proof([]) is False


def test_i_a_picture_page_is_never_proof():
    assert _proof([(q, o, "text_layer") for q, o, _ in _SPEC], ts="ocr") is False


def test_p1_4_a_picture_read_row_whose_ordinal_collides_with_a_text_row_is_seen():
    pid, sec = str(ObjectId()), str(ObjectId())
    spec = [("SECOND FLOOR", 1, "text_layer"), ("(+10' - 0\")", 2, "text_layer"), ("THIRD FLOOR", 3, "text_layer"), ("(+20' - 0\")", 4, "text_layer"),
            ("+110.000", 10, "text_layer"), ("+120.000", 11, "text_layer"), ("+132.000", 12, "text_layer"),
            ("FOURTH FLOOR", 10, "vision_read"), ("(+32' - 0\")", 11, "vision_read")]
    db = AsyncFakeDB()
    for q, o, tier in spec:
        db["plan_records"].docs.append({"_id": ObjectId(), "project_id": pid, "page_id": sec, "quote": q, "ordinal": o, "tier": tier, "source": tier,
                                        "record_type": "text", "sheet_number": "A-301", "sheet_title": "BUILDING SECTION"})
    with patch.object(server, "db", db):
        assert asyncio.new_event_loop().run_until_complete(server._deck_levels_are_proof(pid, sec, {sec: "vector"})) is False


def test_a_legend_label_with_no_figure_after_it_is_not_a_note():
    # a label is a label only when the rows beside it were READ and print no figure (ninth review: never silently)
    for text in ("REBAR | SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH, U.O.N.: GRADE",
                 "REBAR | SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH, U.O.N.: GRADE 60"):
        facts, un = dh.slab_facts_ex([note("S-103", "3RD FLOOR FRAMING PLAN", text, "p3")], neighbour_pages=["p3"])
        assert facts == [] and un == [], text
        facts, un = _facts("3RD FLOOR FRAMING PLAN", text)
        assert facts == [] and [u["why"] for u in un] == ["note"], text          # the rows beside it were not read: it asks


# ── sixth review ───────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    'SLAB THICKNESS: 8" SLAB THICKNESS AT 8TH FLOOR: 10"', 'SLAB THICKNESS: 8" SLAB THICKNESS AT BULKHEAD: 6"', 'SLAB THICKNESS: 8" SLAB THICKNESS: 10 IN.',
    'SLAB THICKNESS: 8" SLAB THICKNESS AT ROOFS: 12"', 'SLAB THICKNESS: 8" SLAB THICKNESS (TYP.): 10"', 'SLAB THICKNESS: 8" SLAB THICKNESS - 10"',
    'SLAB THICKNESS: 8" SLAB THICKNESS: VARIES 10" AT CORE', 'SLAB THICKNESS: 8" SLAB THICKNESS= 10"', 'SLAB THICKNESS: 8" SLAB THICKNESS 10"'])
def test_s1_every_slab_thickness_occurrence_is_read_or_the_record_asks(text):
    facts, un = _facts("3RD FLOOR FRAMING PLAN", text)
    assert facts == [] and [u["why"] for u in un] == ["note"], text


S206 = ('Schedule 1 | REINFORCEMENT LEGEND: AB AT | REBAR DESIGNATION: NO. OF REBAR REBAR SIZE- LOCATION | TOP OF SLAB ELEVATION: SEE PLAN 8\u201d 6000 PSI '
        '#5@12" 0.C. SLAB BASIC TOP BARS, U.O.N.: #5@12" 0.C. | SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH, U.O.N.: ALL SLAB REINFORCEMENT '
        'U.O.N.: GRADE 60, fy = 60,000 PSI')


def test_s1_the_s206_legend_head_with_a_rebar_grade_is_skipped_not_asked():
    assert dh.read_notes(S206) == []


def test_s1_a_number_with_no_unit_in_the_value_slot_asks_because_the_template_cannot_read_it():
    for text in ('SLAB THICKNESS: 10', 'SLAB THICKNESS AT FLOOR, U.O.N.: 10', 'SLAB THICKNESS = 8.5'):
        facts, un = _facts("3RD FLOOR FRAMING PLAN", text)
        assert facts == [] and [u["why"] for u in un] == ["note"], text


def test_s1_a_figure_with_a_unit_asks_wherever_it_follows_and_in_every_unit_spelling():
    for tail in ('10"', "10 IN.", "10 INCHES", "1/2 IN", "0'-10\"", "10 FT", "10\u201d", "9 1/2\"", "\u00bd\""):
        facts, un = _facts("3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH, ALL SLAB REINFORCEMENT, GRADE 60. SEE ' + tail)
        assert facts == [] and [u["why"] for u in un] == ["note"], tail


def test_s1_a_bare_legend_label_with_nothing_numeric_after_it_is_still_skipped():
    facts, un = _facts("3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8" SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH, U.O.N.: ALL SLAB REINFORCEMENT U.O.N.')
    assert [float(f["inches"]) for f in facts] == [8] and not un


def _iv(a, b):
    from fractions import Fraction
    return {"from": a, "to": b, "from_token": a, "to_token": b, "inches": Fraction(124), "text": "10'-4\""}


def test_s2_a_lone_at_floor_on_a_plan_that_names_floors_does_not_scope_to_the_roof():
    facts, un = _facts("8TH FLOOR & ROOF FRAMING PLAN", 'SLAB THICKNESS AT FLOOR: 8"')
    assert [(float(f["inches"]), f["slab_tokens"]) for f in facts] == [(8.0, ["FLOOR_8"])]
    assert [u["why"] for u in un] == ["note"] and "ROOF" in un[0]["reason"]
    assert dh.settle(_iv("FLOOR_8", "ROOF"), facts) is None
    facts, un = _facts("ROOF & BULKHEAD FRAMING PLAN", 'SLAB THICKNESS AT FLOOR: 8"')
    assert [(float(f["inches"]), f["slab_tokens"]) for f in facts] == [(8.0, ["ROOF", "BULKHEAD"])] and not un


def test_s5_a_level_no_note_covers_is_listed_with_its_reason_never_dropped():
    facts, un = _facts("8TH FLOOR, ROOF & BULKHEAD FRAMING PLAN", 'SLAB THICKNESS AT FLOOR: 8" SLAB THICKNESS AT ROOF: 10"')
    assert sorted((float(f["inches"]), tuple(f["slab_tokens"])) for f in facts) == [(8.0, ("FLOOR_8",)), (10.0, ("ROOF",))]
    assert [u["why"] for u in un] == ["note"] and "BULKHEAD" in un[0]["reason"]


def test_s5_a_figure_under_one_inch_is_listed_with_its_reason():
    facts, un = _facts("3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS: 1/2"')
    assert facts == [] and [u["why"] for u in un] == ["note"] and "under 1 in" in un[0]["reason"]


@pytest.mark.parametrize("text", ['SLAB THICKNESS: 8 1/0"', 'SLAB THICKNESS: 0/0"', 'SLAB THICKNESS: 8" SLAB THICKNESS: 3/0"'])
def test_s4_a_zero_denominator_is_not_a_figure_and_never_crashes(text):
    facts, un = _facts("3RD FLOOR FRAMING PLAN", text)
    assert facts == [] and [u["why"] for u in un] == ["note"], text


def test_s4_a_bad_note_never_fails_the_build():
    db = AsyncFakeDB()
    pid = ObjectId()
    for q in ('SLAB THICKNESS: 8 1/0"', 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 3/0" CONCRETE SLAB'):
        db["plan_records"].docs.append(dict(note("S-103", "3RD FLOOR FRAMING PLAN", q, "p3"), _id=ObjectId(), project_id=str(pid), ordinal=0))

    async def pages(p, retrieval=False, **_how):
        return ["p3"]

    async def lev(*a, **k):
        return []
    with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", pages), patch.object(server, "_level_evidence", lev):
        asyncio.new_event_loop().run_until_complete(server._deck_build(str(pid)))     # must not raise


# ── S3: one shared fetch; the proof does not depend on storage order ─────────────────────────────────────────────

_BASE = [("SECOND FLOOR", 1, "text_layer"), ("(+10' - 0\")", 2, "text_layer"), ("THIRD FLOOR", 3, "text_layer"), ("(+20' - 0\")", 4, "text_layer"),
         ("+110.000", 20, "text_layer"), ("+120.000", 21, "text_layer"), ("+132.000", 22, "text_layer")]
_PIC = [("FOURTH FLOOR", 10, "vision_read"), ("(+32' - 0\")", 11, "vision_read")]


def _both(spec):
    pid, sec = str(ObjectId()), str(ObjectId())
    db = AsyncFakeDB()
    for q, o, tier in spec:
        db["plan_records"].docs.append({"_id": ObjectId(), "project_id": pid, "page_id": sec, "quote": q, "ordinal": o, "tier": tier, "source": tier,
                                        "record_type": "text", "sheet_number": "A-301", "sheet_title": "BUILDING SECTION"})

    async def go():
        async def cur(*a, **k):
            return [sec]
        with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", cur):
            lv = await server._level_evidence(pid, False)
            proof = await server._deck_levels_are_proof(pid, sec, {sec: "vector"})
        return tuple((i.get("from"), i.get("to"), str(i.get("inches"))) for i in (lv[0]["payload"].get("floor_to_floor") or [])) if lv else None, proof
    return asyncio.new_event_loop().run_until_complete(go())


def test_s3_the_proof_is_the_same_in_every_storage_order_and_sees_the_picture_mark():
    import random
    rng = random.Random(7)
    spec = _BASE + _PIC + [("KEY NOTE", 10, "text_layer")]
    seen = set()
    for _ in range(25):
        rng.shuffle(spec)
        seen.add(_both(list(spec)))
    assert len(seen) == 1, seen
    intervals, proof = next(iter(seen))
    assert proof is False and any(i[1] == "FOURTH FLOOR" for i in intervals or []), (intervals, proof)


def test_s3_the_proof_and_the_level_evidence_use_one_fetch():
    import inspect
    assert "_section_mark_rows" in inspect.getsource(server._level_evidence) and "_section_mark_rows" in inspect.getsource(server._deck_levels_are_proof)


def test_a_fact_for_numbered_floors_is_a_floor_fact_even_when_the_title_also_names_the_roof():
    facts, _ = _facts("8TH FLOOR & ROOF FRAMING PLAN", 'SLAB THICKNESS AT FLOOR: 8"')
    assert [(f["kind"], f["slab_tokens"]) for f in facts] == [("floor", ["FLOOR_8"])]


# ── seventh review ─────────────────────────────────────────────────────────────────────────────────────────────

def test_s1_a_head_the_template_does_not_read_asks_the_record_whatever_the_distance_to_the_digit():
    far = 'SLAB THICKNESS: 8". SLAB THICKNESS AT ' + "ALL SETBACK TERRACE AND MECHANICAL ROOF LEVELS OF THE TOWER " * 2 + 'IS 10"'
    facts, un = _facts("3RD FLOOR FRAMING PLAN", far)
    assert facts == [] and [u["why"] for u in un] == ["note"]
    # a digit in a LATER head of the record still counts
    facts, un = _facts("3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH. SLAB THICKNESS: 8"')
    assert facts == [] and [u["why"] for u in un] == ["note"]


def test_s1_a_pure_legend_label_with_no_digit_at_all_is_the_only_head_skipped():
    facts, un = _facts("3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8". SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH, U.O.N.: ALL SLAB REINFORCEMENT U.O.N.')
    assert [float(f["inches"]) for f in facts] == [8] and not un


def test_s2_inch_is_total_and_slab_facts_ex_never_raises_on_random_notes():
    import random
    assert dh._inch("8 1/0") is None and dh._inch("0/0") is None and dh._inch("3/0") is None and dh._inch("abc") is None
    rng = random.Random(7)
    atoms = ['SLAB THICKNESS', 'SLAB THICKNESS AT FLOOR', 'AT ROOF', 'AT BULKHEAD', 'U.O.N.', ':', '8"', '10"', '1/2"', '8 1/0"', '0/0"', '3/0', '(TYP.)',
             '|', '-', '1/S-202', '12 S-1', 'TOPPING', 'DECK', '\u00bd', '\u00e9', '\u4e2d', 'FLOOR TYPE: TYPICAL FLOOR', 'DESCRIPTION', '0', '999', '.', ',', '(', ')']
    titles = ["3RD FLOOR FRAMING PLAN", "8TH FLOOR & ROOF FRAMING PLAN", "ROOF & BULKHEAD", "TYPICAL FLOOR FRAMING PLAN", "2ND-4TH FLOOR", "", None, "LEVEL 3 PLAN"]
    for _ in range(4000):
        text = " ".join(rng.choice(atoms) for _ in range(rng.randint(1, 12)))
        facts, un = dh.slab_facts_ex([note("S-103", rng.choice(titles), text, "p3")])
        assert isinstance(facts, list) and isinstance(un, list)


def test_s2_a_failure_asks_the_floors_it_touches_and_never_settles_from_a_partial_view():
    from unittest.mock import patch
    recs = [note("S-103", "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8"', "p3"), note("S-104", "4TH FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8"', "p4")]
    real = dh._slab_facts_impl

    def boom(records, **kw):
        records = list(records)
        if len(records) > 1 or records[0]["sheet_number"] == "S-104":
            raise RuntimeError("boom")
        return real(records, **kw)
    with patch.object(dh, "_slab_facts_impl", boom):
        facts, lost_ = dh.slab_facts_ex(recs)
    assert facts == []                                               # not even the readable sheet settles: the batch view failed
    assert {u["sheet"] for u in lost_} == {"S-103", "S-104", None} and all(u["why"] == "note" and u["structural"] and u["tokens"] == ["*"] for u in lost_)


def test_s2_unread_structural_failing_lists_the_sheet_as_unread_with_the_reason():
    pages = [{"_id": "p1", "sheet_number": "S-201", "sheet_title": "2ND FLOOR FRAMING PLAN", "page_number": 1, "discipline": "ST", "file_id": "f"}]
    from unittest.mock import patch
    with patch.object(dh, "unread_structural", side_effect=RuntimeError("boom")):
        out = dh.unread_structural_safe(pages, [], [])
    # a failed read BLOCKS (why note, every floor): it is never the soft "unread" that lets another sheet settle
    assert out and out[0]["why"] == "note" and out[0]["structural"] and out[0]["tokens"] == ["*"] and "could not be read" in out[0].get("reason", "")


def test_s3_the_helper_does_not_shadow_the_existing_level_rows_and_asks_when_a_cap_is_reached():
    import inspect
    assert list(inspect.signature(server._level_rows).parameters) == ["project_id"]          # the older function keeps its name
    src = inspect.getsource(server._section_mark_rows)
    assert src.index("sorted(") < src.index("range(0, len(lone)")                                  # sorted BEFORE any batch is cut
    assert src.count("return None") == 3 and "LEVEL_EVIDENCE_MAX" in src         # one per capped read


def test_s3_with_400_other_heights_both_storage_orders_give_the_same_marks_and_proof():
    pid, sec, other = str(ObjectId()), str(ObjectId()), str(ObjectId())
    SEC = [("SECOND FLOOR", 1), ("(+10' - 0\")", 2), ("THIRD FLOOR", 3), ("(+20' - 0\")", 4), ("+110.000", 20), ("+120.000", 21), ("+132.000", 22)]
    OTH = [(f"(+{i}' - 0\")", 2 * i + 1) for i in range(1, 401)] + [(f"NOTE {i}", 2 * i) for i in range(1, 401)]

    def docs(page, spec):
        return [{"_id": ObjectId(), "project_id": pid, "page_id": page, "quote": q, "ordinal": o, "tier": "text_layer", "source": "text_layer",
                 "record_type": "text", "sheet_number": "A-301" if page == sec else "A-501", "sheet_title": "BUILDING SECTION" if page == sec else "WALL SECTIONS"}
                for q, o in spec]

    def run(order):
        db = AsyncFakeDB()
        db["plan_records"].docs.extend(order)

        async def go():
            async def cur(*a, **k):
                return [sec, other]
            with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", cur):
                lv = await server._level_evidence(pid, False)
                proof = await server._deck_levels_are_proof(pid, sec, {sec: "vector"})
            return (tuple((i.get("from"), i.get("to"), str(i.get("inches"))) for i in (lv[0]["payload"].get("floor_to_floor") or [])) if lv else None), proof
        return asyncio.new_event_loop().run_until_complete(go())
    a = run(docs(sec, SEC) + docs(other, OTH))
    b = run(docs(other, OTH) + docs(sec, SEC))
    assert a == b, (a, b)


# ── eighth review ───────────────────────────────────────────────────────────────────────────────────────────────

def _questions(recs, to_token="FLOOR_5"):
    """The questions a project's records give, through the library path the server uses (unread_structural_safe -> build_questions)."""
    from fractions import Fraction
    facts, un = dh.slab_facts_ex(recs)
    lv = {"sheet": "A-301", "title": "S", "levels": [], "proof": True,
          "intervals": [{"from": "4TH FLOOR", "to": "5TH FLOOR", "from_token": "FLOOR_4", "to_token": to_token, "inches": Fraction(124), "text": "10'-4\""}]}
    built = dh.build_questions("p", lv, facts, TYPES, unread=dh.unread_structural_safe([], facts, recs, unscoped=un))
    return built, facts, un


def test_inv1_one_record_that_asks_makes_the_level_ask_whatever_another_sheet_prints():
    t5 = "5TH FLOOR FRAMING PLAN"
    # two records of the SAME page: the second is asked (a figure with a unit the template does not read)
    b, facts, un = _questions([note("S-105", t5, 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "p5"),
                               note("S-105", t5, 'SLAB THICKNESS AT 5TH FLOOR (TYP.): 10"', "p5", ordinal=2)])
    assert [q["state"] for q in b["questions"]] == ["ask"], b["questions"]
    # two SHEETS: S-105 asks, S-106's 8" would settle floor 5
    b, facts, un = _questions([note("S-105", t5, 'SLAB THICKNESS AT 5TH FLOOR (TYP.): 10"', "p5"),
                               note("S-106", "5TH-7TH FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8"', "p6")])
    assert [q["state"] for q in b["questions"]] == ["ask"], b["questions"]
    assert [x["sheet"] for x in b["questions"][0]["unread_structural"]] == ["S-105"]


def test_inv1_a_floor_no_asking_record_covers_still_settles():
    b, _f, _u = _questions([note("S-105", "6TH FLOOR FRAMING PLAN", 'SLAB THICKNESS AT 6TH FLOOR (TYP.): 10"', "p6"),
                            note("S-106", "5TH FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8"', "p5")])
    assert [(q["state"], q["settled"] and q["settled"]["slab_in"]) for q in b["questions"]] == [("settled", 8)]


def test_inv1_the_real_deck_build_asks_floor_5(tmp_path):
    from fractions import Fraction
    pid = ObjectId()
    db = AsyncFakeDB()
    recs = [note("S-105", "5TH FLOOR FRAMING PLAN", 'SLAB THICKNESS AT 5TH FLOOR (TYP.): 10"', "p5"),
            note("S-106", "5TH-7TH FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8"', "p6")]
    legend = [dict(r, page_id="p1", sheet_number="A-601", sheet_title="PARTITION TYPES", discipline="AR", record_type="text", bbox=b) for r, b in
              zip((dict(quote=t["quote"]) for t in [{"quote": "2HR FIRE RATED DRYWALL ASSEMBLY"},
                                                     {"quote": '2 LAYER OF 5/8" TYPE \'X\' GYPSUM WALL BOARD EACH SIDE SLAB TO UNDERSIDE OF DECK'},
                                                     {"quote": "P1A"}]), ([100, 90, 260, 100], [175, 140, 380, 157], [100, 360, 114, 370]))]
    for i, r in enumerate(recs + legend):
        db["plan_records"].docs.append(dict(r, _id=ObjectId(), project_id=str(pid), ordinal=i))

    async def pages(p, retrieval=False, **_how):
        return ["p5", "p6", "p1"]

    async def lev(*a, **k):
        return [{"sheet_number": "A-301", "sheet_title": "S", "page_id": "pl", "payload": {"levels": [], "floor_to_floor": [
            {"from": "4TH FLOOR", "to": "5TH FLOOR", "from_token": "FLOOR_4", "to_token": "FLOOR_5", "inches": 124, "text": "10'-4\""}]}}]

    async def proof(*a, **k):
        return True
    with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", pages), patch.object(server, "_level_evidence", lev), \
            patch.object(server, "_deck_levels_are_proof", proof):
        built, _types, facts = asyncio.new_event_loop().run_until_complete(server._deck_build(str(pid)))
    assert [(q["floor"], q["state"]) for q in built["questions"]] == [("4th floor", "ask")], built["questions"]


def test_inv1_broad_retrieval_fetches_every_slab_thickness_wording_and_an_unread_one_asks():
    rx = re.compile(dh.retrieval_regex(), re.I)
    for text in ('SLAB THK. 9 IN. AT CORE', 'DECK THICKNESS 3 1/2"', 'THICKNESS OF SLAB: 250MM', 'TOPPING THK 3"', "SLAB THICKNESS 9"):
        assert rx.search(text), text
    # a structural record the narrow readers do not take, with a digit, is asked: never dropped
    f, u = dh.slab_facts_ex([note("S-105", "5TH FLOOR FRAMING PLAN", 'THK. OF SLAB AT CORE 9 IN.', "p5")])
    assert f == [] and [x["why"] for x in u] == ["note"]
    # without a digit it is only a label
    f, u = dh.slab_facts_ex([note("S-105", "5TH FLOOR FRAMING PLAN", 'SLAB THK. SEE PLAN', "p5")])
    assert f == [] and u == []


NON_FIGURES = ["GRADE 60", "GR. 60", "#5 BARS", '#5@12" O.C.', "6000 PSI", "60,000 PSI", "f'c = 4000 PSI", "fy = 60 KSI", "ASTM A615", "ACI 318",
               "SEE 5/S-501", "S-202", "A-501.00", "SEE DETAIL 5", "SEE NOTE 3"]
FIGURES = ["9", "9-INCH", "8 1/2-INCH", "250MM", "250 MM", "9.5", "09", "9 IN", '9"', "(IN.) 9", "9 1/2", "3/4", "0'-9", "9CM", "9 INCHES"]


@pytest.mark.parametrize("tail", NON_FIGURES)
def test_inv2_a_known_non_figure_leaves_the_head_a_label(tail):
    assert dh.read_notes('SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH, ALL SLAB REINFORCEMENT: ' + tail) == [], tail


@pytest.mark.parametrize("fig", FIGURES)
def test_inv2_any_other_number_after_an_unread_head_asks(fig):
    for pre in ('SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH. SLAB THICKNESS AT 5TH FLOOR: ',
                'SLAB THICKNESS: 8". SLAB THICKNESS (IN.) AT CORE = ', 'SLAB THICKNESS AT FLOOR, U.O.N.: STRENGTH. SEE NOTE 3. SLAB THICKNESS AT BULKHEAD '):
        notes = dh.read_notes(pre + fig)
        assert any(n["comp"] and n["comp"][0] == "ask" for n in notes), (pre, fig)


def test_inv2_number_format_fuzz():
    import random
    rng = random.Random(8)
    units = ["", '"', "\u201d", " IN", " IN.", "-IN", "-INCH", " INCH", " INCHES", " MM", "MM", " CM", " FT", "'", "'-0\"", " 1/2\"", " 1/2", "-1/2\""]
    for _ in range(3000):
        fig = str(rng.choice([6, 7, 8, 9, 10, 12, 14, 0.5, 8.5, 250, 305])) + rng.choice(units)
        pre = rng.choice(['SLAB THICKNESS AT FLOOR, U.O.N.: SLAB CONCRETE STRENGTH. SLAB THICKNESS AT 5TH FLOOR: ', 'SLAB THICKNESS (TYP.): ',
                          'SLAB THICKNESS: 8". SLAB THICKNESS AT CORE = ', 'SLAB THICKNESS VARIES: '])
        notes = dh.read_notes(pre + fig)
        # whatever the unit, the figure is either READ (a note with inches) or the record ASKS: it is never silently skipped
        assert notes, (pre, fig)


@pytest.mark.parametrize("title", ["CELLAR & 1ST FLOOR FRAMING PLAN", "MEZZANINE & 1ST FLOOR FRAMING PLAN", "LEVEL 1 FRAMING PLAN", "BASEMENT & 1ST FLOOR FRAMING PLAN"])
def test_inv3_a_title_that_names_a_level_the_slab_path_does_not_place_asks_the_whole_sheet(title):
    f, u = dh.slab_facts_ex([note("S-101", title, 'SLAB THICKNESS: 6"', "p1")])
    assert f == [] and [x["why"] for x in u] == ["title"], title
    b, _f, _u = _questions([note("S-101", title, 'SLAB THICKNESS: 6"', "p1"),
                            note("S-102", "1ST FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8"', "p2")], to_token="FLOOR_1") if "LEVEL" not in title else (None, None, None)
    if b:
        assert [q["state"] for q in b["questions"]] == ["ask"]


def test_inv3_a_sheet_of_only_a_level_of_its_own_covers_no_storey():
    # ... but its note is NEVER dropped (ninth review): the slab above a cellar is the 1st floor's, so that floor asks; any other own level asks all
    for title, want in (("CELLAR PLAN", ["FLOOR_1"]), ("BASEMENT FLOOR PLAN", ["FLOOR_1"]), ("MEZZANINE PLAN", None)):
        f, u = dh.slab_facts_ex([note("S-001", title, 'SLAB THICKNESS: 6"', "p0")])
        assert f == [] and [x["tokens"] for x in u] == [want] and u[0]["why"] == "title", title


def test_p2_the_failure_fallback_names_the_sheet_and_never_says_no_slab_is_printed():
    recs = [note("S-105", "5TH FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "p5")]
    with patch.object(dh, "_slab_facts_impl", side_effect=RuntimeError("x")):
        b, facts, un = _questions(recs)
    assert facts == [] and [u["reason"] for u in un] == ["the notes on S-105 could not be read", "the notes could not be read"]
    # ruled 2026-12-22: a floor a structural plan covers is ASKED, with nothing to pick and the plan named: never left without a height
    assert not b["not_asked"] and [(x["floor"], x["options"]) for x in b["questions"]] == [("4th floor", [])]
    assert sorted(str(r["sheet"]) for r in b["questions"][0]["unread_structural"]) == ["", "S-105"]


def test_p2_a_dying_cursor_or_titles_iterable_never_raises():
    def gen(first):
        yield first
        raise RuntimeError("cursor died")
    r = note("S-105", "5TH FLOOR FRAMING PLAN", 'SLAB THICKNESS: 8"', "p5")
    facts, un = dh.slab_facts_ex(gen(r))
    assert facts == [] and un
    facts, un = dh.slab_facts_ex([r], titles=gen({"sheet_title": "x"}))
    assert facts == [] and [u["sheet"] for u in un] == ["S-105", None]


def test_p2_structural_elevations_never_raises_and_a_huge_figure_is_not_a_figure():
    r = note("S-1", "ROOF FRAMING PLAN", "T.O. SLAB ROOF EL. " + "9" * 5000 + "'-0\"", "p", rt="text")
    assert dh.structural_elevations([r]) == []
    assert dh.structural_elevations(None) == []
    with patch.object(dh, "_structural_elevations_impl", side_effect=RuntimeError("x")):
        assert dh.structural_elevations([r]) == []
