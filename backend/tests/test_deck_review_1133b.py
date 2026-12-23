"""The second independent review of #1133 (2026-12-22): the deck path scopes a title with the ONE shared parser
(lib.plan_title_floors), a composite deck is topping plus deck, feet-and-inches are one figure, elevations compare like with
like, provenance follows a figure through every copy, a one-figure question reads as a confirmation on every path, and a
floor-to-floor read from a picture never settles a height alone. Each test was shown failing on d5a7ae7e first.
Run alone: python -m pytest tests/test_deck_review_1133b.py -q -p no:randomly"""
import asyncio
import os
import sys
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import pytest

from lib import plan_deck_height as dh
from lib import plan_disagree as pdis
from tests.test_deck_review_1133 import TYPES, iv, levels, note

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402

NOTE8 = 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"'


def _fl(*ns):
    return [f"FLOOR_{n}" for n in ns]


# ── B: the deck path scopes a title with the shared parser, for structural sheets and architect notes ───────────────

TITLE_CASES = [
    ("STRUCTURAL ROOF FRAMING PLAN", ["ROOF"]), ("PARTIAL ROOF FRAMING PLAN", ["ROOF"]), ("2ND/3RD FLOOR FRAMING PLAN", _fl(2, 3)),
    ("2ND FLOOR THRU 6TH FLOOR FRAMING PLAN", _fl(2, 3, 4, 5, 6)),
]
#: forms with no witness in the corpus are deleted from the title parser: the note is listed as unscoped, never settled
DELETED_TITLE_CASES = [
    "S-1 - 6TH FLOOR FRAMING PLAN", "TYPICAL ROOF FRAMING PLAN", "FRAMING PLAN AT ROOF",
    "2ND FLR./3RD FLR. FRAMING PLAN", "2ND FL.-6TH FL. FRAMING PLAN", "3RD FLOOR (4TH-6TH SIMILAR) FRAMING PLAN", "2ND FLOOR (4TH SIM.) FRAMING PLAN",
]


@pytest.mark.parametrize("title", DELETED_TITLE_CASES)
def test_b1_a_note_on_a_deleted_title_form_settles_nothing(title):
    assert dh.slab_facts([note("S-106", title, NOTE8, "p6")]) == []
    assert dh.slab_facts([note("A-106", title, NOTE8, "p6", disc="AR")]) == []


@pytest.mark.parametrize("title,want", TITLE_CASES)
def test_b1_a_structural_note_is_scoped_by_the_shared_parser(title, want):
    f = dh.slab_facts([note("S-106", title, NOTE8, "p6")])
    assert [x["slab_tokens"] for x in f] == [want], title
    assert f[0]["structural"]


@pytest.mark.parametrize("title,want", TITLE_CASES)
def test_b1_an_architect_note_is_scoped_by_the_same_parser(title, want):
    f = dh.slab_facts([note("A-106", title, NOTE8, "p6", disc="AR")])
    assert [x["slab_tokens"] for x in f] == [want], title
    assert not f[0]["structural"]


@pytest.mark.parametrize("title", ["BUILDING 1 - 6TH FLOOR FRAMING PLAN", "TOWER 2 - 5TH FLOOR FRAMING PLAN", "PHASE 2 - 3RD FLOOR FRAMING PLAN",
                                   "AREA 3 - 4TH FLOOR FRAMING PLAN", "UNIT 4 - 2ND FLOOR FRAMING PLAN"])
def test_b1_a_noun_prefix_is_not_vocabulary_so_the_note_is_listed_never_scoped(title):
    facts, unscoped = dh.slab_facts_ex([note("S-106", title, NOTE8, "p6")])
    assert facts == [] and [u["sheet"] for u in unscoped] == ["S-106"]


def test_b1_a_transfer_slab_under_a_building_prefix_settles_no_other_floor():
    recs = [note("S-106", "6TH FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 12"', "p6"),
            note("A-501", "ASSEMBLIES", 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 8" CONCRETE SLAB', "pa", disc="AR", rt="schedule")]
    lv = levels(*[iv(n, n + 1) for n in range(1, 7)])
    qs = {q["floor"]: q for q in dh.build_questions("P", lv, dh.slab_facts(recs), TYPES)["questions"]}
    assert qs["5th floor"]["state"] == "settled" and qs["5th floor"]["settled"]["slab_in"] == 12
    assert all(qs[k]["state"] == "ask" for k in ("1st floor", "2nd floor", "3rd floor", "4th floor"))


def test_b2_a_note_on_a_title_that_cannot_be_read_into_floors_is_listed_never_dropped():
    recs = [note("S-110", "2ND FLOOR TO ROOF FRAMING PLAN", NOTE8, "p10", file_hash="h")]
    facts, unscoped = dh.slab_facts_ex(recs)
    assert facts == [] and [(u["sheet"], u["why"]) for u in unscoped] == [("S-110", "title")]
    assert unscoped[0]["page_id"] == "p10" and unscoped[0]["file_hash"] == "h"


def test_b2_a_bare_typical_floor_covers_the_floors_no_other_sheet_names_when_that_can_be_derived():
    recs = [note("S-103", "TYPICAL FLOOR FRAMING PLAN", NOTE8, "p3"),
            note("S-102", "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 9"', "p2")]
    facts, unscoped = dh.slab_facts_ex(recs, storeys=_fl(2, 3, 4, 5))
    got = {f["sheet"]: f["slab_tokens"] for f in facts}
    assert got == {"S-103": _fl(2, 4, 5), "S-102": _fl(3)} and unscoped == []
    # nothing else is named: not derivable, so it is listed, not guessed
    facts, unscoped = dh.slab_facts_ex(recs[:1], storeys=_fl(2, 3, 4, 5))
    assert facts == [] and [(u["sheet"], u["why"]) for u in unscoped] == [("S-103", "title")]
    facts, unscoped = dh.slab_facts_ex(recs[:1])
    assert facts == [] and len(unscoped) == 1


def test_b2_an_unscoped_note_is_named_in_the_question_with_its_sheet_shown():
    recs = [note("S-110", "2ND FLOOR TO ROOF FRAMING PLAN", NOTE8, "p10", file_id="f1"),
            note("A-501", "ASSEMBLIES", 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 8.5" CONCRETE SLAB', "pa", disc="AR", rt="schedule")]
    facts, unscoped = dh.slab_facts_ex(recs)
    pages = [{"_id": "p10", "sheet_number": "S-110", "sheet_title": "2ND FLOOR TO ROOF FRAMING PLAN", "discipline": "ST",
              "file_id": "f1", "page_number": 1}]
    un = dh.unread_structural(pages, facts, recs, unscoped=unscoped)
    built = dh.build_questions("P", levels(iv(2, 3)), facts, TYPES, unread=un)
    p = dh.person_question(dh.plan_asks("P", built["questions"], {})["asks"][0], {})
    assert "The structural plan S-110 prints a slab note, but its title does not say which floors it covers; here it is." in p["unread_note"]
    assert [u["sheet"] for u in p["unread"]] == ["S-110"]


# ── P1-2: a composite deck is the topping plus the deck ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,total", [
    ('SLAB THICKNESS AT FLOOR, U.O.N.: 5" TOTAL ON 1 1/2" COMPOSITE METAL DECK', 5),
    ('SLAB THICKNESS AT FLOOR, U.O.N.: 7 1/2" (4 1/2" LW CONC. ON 3" COMPOSITE DECK)', 7.5),
    ('SLAB THICKNESS AT FLOOR, U.O.N.: 5" (3" CONC. ON 2" METAL DECK)', 5)])
def test_c1_a_composite_slab_settles_only_on_an_explicit_total(text, total):
    f = dh.slab_facts([note("S-103", "3RD FLOOR FRAMING PLAN", text, "p3")])
    assert [float(x["inches"]) for x in f] == [total]
    lv = levels(iv(2, 3, 136))
    q = dh.build_questions("P", lv, f, TYPES)["questions"][0]
    assert q["settled"]["slab_in"] == total


@pytest.mark.parametrize("text", [
    'SLAB THICKNESS AT FLOOR, U.O.N.: 3 1/2" N.W. CONC. ON 1 1/2" COMPOSITE METAL DECK',
    'SLAB THICKNESS AT FLOOR, U.O.N.: 3" CONC. ON 2" METAL DECK', 'SLAB THICKNESS AT FLOOR, U.O.N.: 4 1/2" LW CONC. ON 3" COMPOSITE DECK'])
def test_c1_a_topping_on_a_deck_with_no_stated_total_is_asked_never_summed(text):
    facts, unscoped = dh.slab_facts_ex([note("S-103", "3RD FLOOR FRAMING PLAN", text, "p3")])
    assert facts == [] and [(u["sheet"], u["why"]) for u in unscoped] == [("S-103", "deck")]


def test_c1_a_composite_note_with_no_printed_deck_depth_is_not_settled_it_is_asked_and_shown():
    text = 'SLAB THICKNESS AT FLOOR, U.O.N.: 3 1/2" N.W. CONC. ON COMPOSITE METAL DECK'
    recs = [note("S-103", "3RD FLOOR FRAMING PLAN", text, "p3", file_id="f1"),
            note("A-501", "ASSEMBLIES", 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 8" CONCRETE SLAB', "pa", disc="AR", rt="schedule")]
    facts, unscoped = dh.slab_facts_ex(recs)
    assert [f["sheet"] for f in facts] == ["A-501"] and [(u["sheet"], u["why"]) for u in unscoped] == [("S-103", "deck")]
    pages = [{"_id": "p3", "sheet_number": "S-103", "sheet_title": "3RD FLOOR FRAMING PLAN", "discipline": "ST", "file_id": "f1", "page_number": 1}]
    built = dh.build_questions("P", levels(iv(2, 3, 136)), facts, TYPES, unread=dh.unread_structural(pages, facts, recs, unscoped=unscoped))
    q = built["questions"][0]
    assert q["state"] == "ask"
    p = dh.person_question(dh.plan_asks("P", built["questions"], {})["asks"][0], {})
    assert "S-103" in p["unread_note"] and "deck depth" in p["unread_note"] and [u["sheet"] for u in p["unread"]] == ["S-103"]


def test_c1_a_figure_that_only_mentions_a_deck_elsewhere_is_not_composite():
    # closed template: a clause that says anything else (here a deck) is asked with the note shown, never settled
    f, un = dh.slab_facts_ex([note("S-103", "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8" TO UNDERSIDE OF DECK ABOVE', "p3")])
    assert f == [] and [(u["sheet"], u["why"]) for u in un] == [("S-103", "deck")]


def test_c1_an_architect_assembly_on_metal_deck_without_a_total_is_asked():
    facts, unscoped = dh.slab_facts_ex([note("A-501", "ASSEMBLIES", 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 3 1/2" CONCRETE SLAB ON 1 1/2" METAL DECK',
                                             "pa", disc="AR", rt="schedule")])
    assert facts == [] and [u["why"] for u in unscoped] == ["deck"]


# ── P2-9: feet-and-inches are one figure; "=" and ":" both introduce it ────────────────────────────────────────

@pytest.mark.parametrize("text,inches", [
    ('SLAB THICKNESS U.O.N.: 1\'-0"', 12), ('SLAB THICKNESS: 0\'-8"', 8), ('SLAB THICKNESS = 9"', 9), ('SLAB THICKNESS U.O.N. = 8 1/2"', 8.5),
    ('SLAB THICKNESS: 1\'-2"', 14), ('SLAB THICKNESS AT FLOOR: 8"', 8)])
def test_f1_a_structural_note_reads_feet_inches_and_either_separator(text, inches):
    f = dh.slab_facts([note("S-103", "3RD FLOOR FRAMING PLAN", text, "p3")])
    assert [float(x["inches"]) for x in f] == [inches], text


@pytest.mark.parametrize("desc,inches", [('1\'-2" CONCRETE SLAB', 14), ('0\'-8" CONCRETE SLAB', 8), ('1\'-0" IN-CAST MONOLITHIC SLAB', 12),
                                           ('8 1/2" CONCRETE SLAB', 8.5)])
def test_f1_an_assembly_reads_feet_inches_as_one_figure(desc, inches):
    f = dh.slab_facts([note("A-501", "ASSEMBLIES", f"FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: {desc}", "pa", disc="AR", rt="schedule")])
    assert [float(x["inches"]) for x in f] == [inches], desc


def test_f1_a_figure_that_is_a_height_not_a_slab_is_never_a_slab():
    f = dh.slab_facts([note("A-501", "ASSEMBLIES", 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 3/4" FINISH, 10\'-4 1/2" SLAB', "pa", disc="AR", rt="schedule")])
    assert f == []


# ── P2-8: elevations are "T.O." / "TOP OF" only, and compared like with like ───────────────────────────────────

def _t(sheet, text, page="p1"):
    return {"quote": text, "sheet_number": sheet, "sheet_title": "GENERAL NOTES", "page_id": page, "page_number": 1,
            "record_type": "text", "tier": "text_layer", "discipline": "ST", "file_id": "f1"}


def test_e1_the_word_to_is_not_a_top_of_slab_elevation():
    rows = [_t("S-001", "1ST FLOOR TO 2ND FLOOR: 12'-0\""), _t("S-001", "2ND FLOOR TO 3RD FLOOR: 10'-0\""), _t("S-001", "3RD FLOOR TO 4TH FLOOR: 10'-0\"")]
    assert dh.structural_elevations(rows) == []
    assert dh.structural_elevations([_t("S-2", "T.O. SLAB 2ND FLOOR EL. 12'-0\""), _t("S-2", "TOP OF SLAB 3RD FLOOR EL. 22'-0\"")])


def test_e1_steel_is_never_compared_with_slab():
    lv = levels(iv(3, 4, 120))
    mixed = dh.structural_elevations([_t("S-201", "T.O. STEEL 3RD FLOOR EL. 21'-2\"", "p2"), _t("S-201", "T.O. SLAB 4TH FLOOR EL. 32'-0\"", "p2")])
    assert pdis.elevation_findings(lv, mixed) == []
    same = dh.structural_elevations([_t("S-201", "T.O. SLAB 3RD FLOOR EL. 21'-2\"", "p2"), _t("S-201", "T.O. SLAB 4TH FLOOR EL. 32'-0\"", "p2")])
    out = pdis.elevation_findings(lv, same)
    assert len(out) == 1 and "S-201" in out[0]["sentence"]
    steel = dh.structural_elevations([_t("S-201", "T.O. STEEL 3RD FLOOR EL. 21'-2\"", "p2"), _t("S-201", "T.O. STEEL 4TH FLOOR EL. 32'-0\"", "p2")])
    assert len(pdis.elevation_findings(lv, steel)) == 1


# ── P2-6 / P2-7 / P2-5 ────────────────────────────────────────────────────────────────────────────────────────────

def _picture_case(**kw):
    recs = [note("S-103", "3RD FLOOR FRAMING PLAN", NOTE8, "p3", **kw),
            note("A-501", "ASSEMBLIES", 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 8.5" CONCRETE SLAB', "pa", disc="AR", rt="schedule")]
    return recs


@pytest.mark.parametrize("kw", [{"read_by": "vision"}, {"tier": "vision_read"}, {"rt": "callout"}])
def test_p6_the_picture_caption_follows_the_figure_through_every_copy(kw):
    recs = _picture_case(**kw)
    facts = dh.slab_facts(recs)
    lv = levels(iv(2, 3), iv(3, 4))
    built = dh.build_questions("P", lv, facts, TYPES)
    q = next(x for x in built["questions"] if x["floor"] == "2nd floor")
    for o in q["options"]:
        if "S-103" in o["sheets"]:
            assert "read from the picture" in o["cite"], o["cite"]
            assert all(f.get("read_by") == kw.get("read_by") or f.get("tier") == kw.get("tier", f.get("tier")) for f in o["facts"])
            assert {"read_by", "record_type", "glyph_exact"} <= set(o["facts"][0])
    # a group of two floors that offer the same heights
    lv2 = levels(iv(2, 3), iv(4, 3))
    recs2 = [dict(recs[0], sheet_title="2ND & 4TH FLOOR FRAMING PLAN")] + recs[1:]
    built2 = dh.build_questions("P", levels(iv(1, 2), iv(3, 4)), dh.slab_facts([dict(recs[0], sheet_title="2ND & 4TH FLOOR FRAMING PLAN")] + recs[1:]), TYPES)
    ask = dh.plan_asks("P", built2["questions"], {})["asks"]
    assert ask and ask[0].get("group")
    for o in ask[0]["options"]:
        if "S-103" in o["sheets"]:
            assert "read from the picture" in o["cite"] and "read_by" in o["facts"][0]
    p = dh.person_question(ask[0], {})
    # the button's small text is only the height; HOW it was read is behind "Why is the app asking?" (Roy, 2026-12-22)
    assert not any("picture" in o["detail"] for o in p["options"])
    assert "from a picture of the sheet" in p["why"] and "S-103" in p["why"], p["why"]
    # a stored pick that differs from it: the conflict question keeps the caption
    pick = {"height_in": 100.0, "height_text": "8'-4\"", "cite": "x", "slab_in": 24.0, "answered_by_name": "A", "answered_by_role": "PM", "answered_at": "2026-12-01"}
    c = dh.conflict_question("P", built2["questions"][0], pick)
    assert any("read from the picture" in o["cite"] for o in c["options"] if "S-103" in o["sheets"])


def test_p7_the_architects_only_sentence_is_not_printed_when_a_structural_option_is_offered():
    recs = [note("S-105", "5TH-6TH FLOOR FRAMING PLAN - SHEET 1 OF 2", NOTE8, "pA", tier="vision_read"),
            note("A-501", "ASSEMBLIES", 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 9" CONCRETE SLAB', "pa", disc="AR", rt="schedule")]
    pages = [{"_id": "pA", "sheet_number": "S-105", "sheet_title": "5TH-6TH FLOOR FRAMING PLAN - SHEET 1 OF 2", "discipline": "ST", "file_id": "f1", "page_number": 1},
             {"_id": "pB", "sheet_number": "S-106", "sheet_title": "5TH-6TH FLOOR FRAMING PLAN - SHEET 2 OF 2", "discipline": "ST", "file_id": "f1", "page_number": 2}]
    facts = dh.slab_facts(recs)
    un = dh.unread_structural(pages, facts, recs)
    assert un == []                                    # sheet 2 of 2 belongs to a plan whose note WAS read: it has no slab note of its own
    built = dh.build_questions("P", levels(iv(4, 5), iv(5, 6)), facts, TYPES, unread=un)
    for a in dh.plan_asks("P", built["questions"], {})["asks"]:
        p = dh.person_question(a, {})
        assert "all there is to pick from" not in p["where"], p["where"]
        assert any(o["sheets"] == ["S-105"] for o in p["options"])


def test_p7_only_a_slab_framing_plan_is_named_unread():
    facts = dh.slab_facts([])
    pages = [{"_id": "p1", "sheet_number": "S-301", "sheet_title": "5TH FLOOR COLUMN SCHEDULE", "discipline": "ST", "file_id": "f", "page_number": 1},
             {"_id": "p2", "sheet_number": "S-302", "sheet_title": "5TH FLOOR SLAB DETAILS", "discipline": "ST", "file_id": "f", "page_number": 2},
             {"_id": "p3", "sheet_number": "S-105", "sheet_title": "5TH FLOOR FRAMING PLAN", "discipline": "ST", "file_id": "f", "page_number": 3}]
    assert [u["sheet"] for u in dh.unread_structural(pages, facts, [])] == ["S-105"]


def test_p7_with_no_structural_option_the_architects_figures_sentence_stays():
    recs = [note("A-501", "ASSEMBLIES", 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 9" CONCRETE SLAB', "pa", disc="AR", rt="schedule")]
    pages = [{"_id": "pA", "sheet_number": "S-105", "sheet_title": "5TH FLOOR FRAMING PLAN", "discipline": "ST", "file_id": "f1", "page_number": 1}]
    facts = dh.slab_facts(recs)
    built = dh.build_questions("P", levels(iv(4, 5)), facts, TYPES, unread=dh.unread_structural(pages, facts, recs))
    p = dh.person_question(dh.plan_asks("P", built["questions"], {})["asks"][0], {})
    assert "The structural plan S-105 covers these floors but its slab note could not be read" in p["unread_note"]


def test_p5_a_one_figure_question_reads_as_a_confirmation_on_the_production_path():
    recs = [note("A-501", "ASSEMBLIES", 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 8" CONCRETE SLAB', "pa", disc="AR", rt="schedule")]
    # one floor, and two floors that offer the same single height: both go through plan_asks
    for lv in (levels(iv(3, 4)), levels(iv(3, 4), iv(4, 5))):
        built = dh.build_questions("P", lv, dh.slab_facts(recs), TYPES)
        asks = dh.plan_asks("P", built["questions"], {})["asks"]
        assert len(asks) == len(built["questions"])        # ruled 2026-12-22: floors never share a question because options match
        p = dh.person_question(asks[0], {})
        assert p["confirm"] is True and p["question"].endswith("Correct?"), p["question"]
        assert len(p["options"]) == 1 and p["options"][0]["label"] == p["options"][0]["label"].strip()
    # two figures: still a choice
    recs2 = recs + [note("S-103", "4TH FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 9"', "p3")]
    built = dh.build_questions("P", levels(iv(3, 4), iv(4, 5)), dh.slab_facts(recs2), TYPES)
    for a in dh.plan_asks("P", built["questions"], {})["asks"]:
        if len(a["options"]) > 1:
            assert dh.person_question(a, {})["confirm"] is False


# ── #10: a floor-to-floor read from a picture never settles a height silently ──────────────────────────────────

PID = ObjectId()


def _build(level_rows_tier, text_source, read_by=None):
    db = AsyncFakeDB()
    sec, plan = ObjectId(), ObjectId()
    db["document_page_index"].docs.append({"_id": sec, "project_id": str(PID), "text_source": text_source})
    db["document_page_index"].docs.append({"_id": plan, "project_id": str(PID), "text_source": "vector"})
    # the section's own text: each label is a piece "NAME (+rel)" followed by its elevation piece, read by page_marks (split form)
    marks = [("2ND FLOOR (+10' - 4\")", 1), ("+114.893'", 2), ("3RD FLOOR (+20' - 8\")", 3), ("+125.227'", 4)]
    for q, o in marks:
        db["plan_records"].docs.append(dict(
            {"quote": q, "sheet_number": "A-301", "sheet_title": "BUILDING SECTION", "page_id": str(sec), "page_number": 1, "ordinal": o,
             "record_type": "text", "tier": level_rows_tier, "source": level_rows_tier, "discipline": "AR", "file_id": "f1"},
            _id=ObjectId(), project_id=str(PID), **({"read_by": read_by} if read_by else {})))
    db["plan_records"].docs.append(dict(note("S-103", "3RD FLOOR FRAMING PLAN", NOTE8, str(plan)), _id=ObjectId(), project_id=str(PID), ordinal=0))
    db["plan_records"].docs.append(dict(TYPE_ROW, page_id="pw", _id=ObjectId(), project_id=str(PID), ordinal=0))

    async def pages(pid, retrieval=False, **_how):
        return [str(sec), str(plan), "pw"]

    async def lev(*a, **k):
        return [{"sheet_number": "A-301", "sheet_title": "BUILDING SECTION", "page_id": str(sec), "page_number": 1, "file_id": "f1",
                 "payload": {"floor_to_floor": [{"from": "2ND FLOOR", "to": "3RD FLOOR", "from_token": "FLOOR_2", "to_token": "FLOOR_3",
                                                 "inches": 124, "text": "10'-4\""}], "levels": []}}]
    with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", pages), patch.object(server, "_level_evidence", lev):
        built, types, facts = asyncio.new_event_loop().run_until_complete(server._deck_build(str(PID)))
    return built


TYPE_ROW = {"quote": "SLAB TO UNDERSIDE OF DECK", "sheet_number": "A-601", "sheet_title": "PARTITION TYPES", "page_number": 1,
            "record_type": "text", "tier": "text_layer", "source": "text_layer", "discipline": "AR", "file_id": "f1", "bbox": [175, 140, 380, 157]}


def test_f2f_a_floor_to_floor_read_from_a_picture_does_not_settle_the_height():
    for tier, src in (("vision_read", "vector"), ("text_layer", "ocr")):
        built = _build(tier, src)
        q = built["questions"][0]
        assert built["levels"].get("proof") is False, (tier, src)
        assert q["state"] == "ask" and q["settled"] is None, (tier, src)
        p = dh.person_question(dh.plan_asks("P", built["questions"], {})["asks"][0], {})
        said = p["read_note"] if p["one_figure"] else p["where"]
        assert "read from the picture" in said and "A-301" in said, said


def test_f2f_a_floor_to_floor_from_the_sheets_own_text_still_settles():
    built = _build("text_layer", "vector")
    assert built["levels"].get("proof") is True and built["questions"][0]["state"] == "settled"
