"""The third independent review of #1133 (2026-12-22): safe by design. A silently settled wrong height must be impossible;
"ask, and show the sheet" is always acceptable.

  C1  a figure that mentions a deck settles only in an explicit total form; any other mention is asked, with the note shown
  C2  a deck named in ANOTHER clause does not discard the floor's note
  C3  no 48" cap: a keyed transfer slab of 54-72" is real; an unkeyed feet-inches figure is a height
  C4/5 one role rule (lib.plan_title_floors.sheet_role) names an unread plan: LEVEL plans, "& DETAILS" plans, TYPICAL plans
  C6  the composite wording survives the group's merged cite
  C7  the question says the real reason (a picture-read floor-to-floor), not "no structural slab"
  C8  no "the the"
  C9  elevations compare floor/slab/deck tops only
  A8  a derived TYPICAL floor is a proposal a person confirms; a section naming floors does not make them someone else's
  F2F the section's marks are proof when the rows they are read from are proof
"""
import asyncio
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from lib import plan_deck_height as dh
from lib import plan_disagree as pdis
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

KEY = "SLAB THICKNESS AT FLOOR, U.O.N.: "


def _built(texts, f2f=144, **lv_kw):
    f = dh.slab_facts([note("S-103", "3RD FLOOR FRAMING PLAN", t, "p3") for t in texts])
    return dh.build_questions("P", dict(levels(iv(2, 3, inches=f2f)), **lv_kw), f, TYPES)


# ── C1 ──────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,total", [
    (KEY + '6 1/4" TOTAL ON 3" COMPOSITE METAL DECK', 6.25),
    (KEY + '6 1/4" (3 1/4" LWC ON 3" COMPOSITE METAL DECK)', 6.25),
    (KEY + '6 1/4" TOTAL (3 1/4" LW CONC. ON 3" DECK)', 6.25),
])
def test_c1_the_figure_is_the_slab_in_every_explicit_form(text, total):
    f = dh.slab_facts([note("S-103", "3RD FLOOR FRAMING PLAN", text, "p3")])
    assert [float(x["inches"]) for x in f] == [total], text


@pytest.mark.parametrize("text", [
    KEY + '5 1/2" N.W. CONC. ON 2" COMPOSITE DECK',                       # topping or total? nothing says
    KEY + '8" NWC. TOPPING SLAB AT ROOF: 3" ON 1 1/2" DECK',
    KEY + '8" (SLAB ON METAL DECK AT BULKHEAD, SEE PLAN)',               # closed template: any other clause is asked, the note shown
    KEY + '8". SEE NOTES ON S-001 FOR ROOF DECK',
    KEY + '6 1/4" (3" CONC. ON 3" DECK)',                                 # 3 + 3 is not 6 1/4: the cross-check fails
    KEY + '8" ON METAL DECK',
])
def test_c1_any_other_mention_of_a_deck_is_asked_and_the_note_is_shown(text):
    facts, unscoped = dh.slab_facts_ex([note("S-103", "3RD FLOOR FRAMING PLAN", text, "p3")])
    assert facts == [], text
    assert [(u["sheet"], u["why"]) for u in unscoped] == [("S-103", "deck")]
    assert unscoped[0]["quote"]                                           # the note itself is carried to the question


def test_c1_a_topping_is_never_given_another_clauses_deck():
    f = dh.slab_facts([note("S-103", "3RD FLOOR FRAMING PLAN", KEY + '8". ROOF SLAB: 3" ON 1 1/2" DECK', "p3")])
    assert f == []                                      # closed template: another clause's deck is in this clause, so the note is asked


def test_c1_an_architect_assembly_total_forms():
    for d, want in (('6 1/4" TOTAL SLAB (3 1/4" LW CONC ON 3" COMPOSITE DECK)', 6.25), ('6 1/4" CONCRETE SLAB (3 1/4" LW CONC ON 3" COMPOSITE DECK)', 6.25),
                    ('8" CONCRETE SLAB, PAVERS ON PEDESTALS AT ROOF DECK', 8), ('8" CONCRETE SLAB ON 2" RIGID INSULATION, NO DECK', 8)):
        f, u = dh.slab_facts_ex([note("A-501", "ASSEMBLIES", f"FLOOR TYPE: FLOOR F2 | DESCRIPTION: {d}", "pa", disc="AR", rt="schedule")])
        assert [float(x["inches"]) for x in f] == [want] and not u, d
    f, u = dh.slab_facts_ex([note("A-501", "ASSEMBLIES", 'FLOOR TYPE: FLOOR F2 | DESCRIPTION: 3 1/2" CONCRETE SLAB ON 1 1/2" METAL DECK', "pa",
                                  disc="AR", rt="schedule")])
    assert f == [] and [x["why"] for x in u] == ["deck"]


# ── C3 ──────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,inches", [(KEY + '54"', 54), (KEY + "4'-6\"", 54), (KEY + '72"', 72), ('SLAB THICKNESS: 60"', 60)])
def test_c3_a_keyed_transfer_slab_is_read_not_capped(text, inches):
    f = dh.slab_facts([note("S-103", "3RD FLOOR FRAMING PLAN", text, "p3")])
    assert [float(x["inches"]) for x in f] == [inches], text
    b = dh.build_questions("P", levels(iv(2, 3, inches=240)), f, TYPES)
    assert b["questions"] and float(b["questions"][0]["options"][0]["slab_in"]) == inches


def test_c3_an_unkeyed_height_is_still_never_a_slab():
    f = dh.slab_facts([note("A-501", "ASSEMBLIES", 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 3/4" FINISH, 10\'-4 1/2" SLAB', "pa", disc="AR", rt="schedule")])
    assert f == []


# ── C4 / C5: one role rule ──────────────────────────────────────────────────────────────────────────────────

def _pages(*titles):
    return [{"_id": f"p{i}", "sheet_number": f"S-{i + 1}", "sheet_title": t, "discipline": "ST", "file_id": "f", "page_number": i + 1}
            for i, t in enumerate(titles)]


@pytest.mark.parametrize("title", ["2ND FLOOR FRAMING PLAN & DETAILS", "3RD FLOOR FRAMING PLAN AND SECTIONS", "ROOF PLAN", "LEVEL 3 PLAN",
                                   "LEVEL 3 SLAB PLAN", "2ND FLOOR", "4TH FLOOR FRAMING PLAN, NOTES & SCHEDULES", "TYPICAL FLOOR FRAMING PLAN",
                                   "L3 FRAMING PLAN"])
def test_c4_an_unread_plan_is_named_whatever_else_its_title_says(title):
    un = dh.unread_structural(_pages(title), [], [])
    assert [u["sheet"] for u in un] == ["S-1"], title


@pytest.mark.parametrize("title", ["COLUMN SCHEDULE (FLOORS 2-5)", "2ND FLOOR SLAB DETAILS", "STAIR SECTIONS - 1ST TO 3RD FLOOR",
                                   "WALL SECTIONS", "GENERAL NOTES", "5TH FLOOR COLUMN SCHEDULE"])
def test_c4_a_schedule_section_or_detail_sheet_is_not_named(title):
    assert dh.unread_structural(_pages(title), [], []) == [], title


def test_c5_an_unread_typical_plan_covers_every_floor_and_is_named_for_all():
    un = dh.unread_structural(_pages("TYPICAL FLOOR FRAMING PLAN"), [], [])
    assert un[0]["tokens"] == ["*"] and un[0]["why"] == "unread"


def test_c5_a_note_on_a_level_titled_plan_is_scoped_and_not_lost():
    for t in ("LEVEL 3 PLAN", "LEVEL 3 SLAB PLAN"):
        f, u = dh.slab_facts_ex([note("S-103", t, KEY + '10"', "p3")])
        assert [x["slab_tokens"] for x in f] == [TF.tokens_of(t)] and not u, t
    # a range of bare level numbers has no witness: the note is listed, never settled
    f, u = dh.slab_facts_ex([note("S-103", "LEVELS 3-5 STRUCTURAL PLAN", KEY + '10"', "p3")])
    assert f == [] and [x["why"] for x in u] == ["title"]


def test_c5_the_kind_of_a_sheet_comes_from_the_parser():
    assert dh._kind_of_sheet("LEVEL 3 PLAN") == "floor"
    assert dh._kind_of_sheet("ROOF FRAMING PLAN") == "roof"
    assert dh._kind_of_sheet("BULKHEAD ROOF FRAMING PLAN") == "bulkhead"
    assert dh._kind_of_sheet("CELLAR PLAN") == ""


# ── A8: a derived typical floor is a proposal ───────────────────────────────────────────────────────────────

def _typical_set():
    titles = [note("S-102", "2ND FLOOR FRAMING PLAN", KEY + '8"', "p2"), note("S-103", "TYPICAL FLOOR FRAMING PLAN", KEY + '6"', "pt"),
              note("S-401", "STAIR SECTIONS - 1ST TO 3RD FLOOR", "x", "ps")]
    recs = [t for t in titles if t["quote"] != "x"]
    lv = levels(*[iv(n, n + 1, inches=132) for n in range(1, 6)])
    storeys = [i["to_token"] for i in dh.storey_intervals(lv)]
    f, u = dh.slab_facts_ex(recs, storeys=storeys, titles=titles)
    return lv, f, u, recs, titles


def test_a8_a_section_naming_floors_does_not_take_them_from_the_typical_plan():
    lv, f, u, recs, titles = _typical_set()
    prop = next(x for x in f if x["sheet"] == "S-103")
    assert prop["proposed"] and not prop["structural"]
    assert "FLOOR_3" in prop["slab_tokens"] and "FLOOR_2" not in prop["slab_tokens"]     # the stair section did not claim floor 3


def test_a8_a_derived_typical_floor_is_asked_with_the_typical_sheet_never_settled():
    lv, f, u, recs, titles = _typical_set()
    b = dh.build_questions("P", lv, f, TYPES)
    by = {q["level_token"]: q for q in b["questions"]}
    assert by["FLOOR_1"]["state"] == "settled"                       # the slab above the 1st floor is the 2nd floor's, which its own plan names
    for tok in ("FLOOR_2", "FLOOR_3", "FLOOR_4", "FLOOR_5"):
        assert by[tok]["state"] == "ask" and by[tok]["settled"] is None, tok
    asks = dh.plan_asks("P", [q for q in b["questions"] if q["state"] == "ask"], {})["asks"]
    p = dh.person_question(asks[0], {})
    assert p["question"].startswith("The typical framing plan S-103 prints 6\"; is it the plan for ")
    assert p["confirm"] is True


# ── C6 / C7 / C8 ────────────────────────────────────────────────────────────────────────────────────────────

def test_c6_the_composite_wording_survives_the_group_cite():
    recs = [note("S-103", "3RD FLOOR FRAMING PLAN", KEY + '5 1/2" (3 1/2" CONC. ON 2" DECK)', "p3"),
            note("A-103", "3RD FLOOR PLAN", KEY + '8"', "pa3", disc="AR")]
    b = dh.build_questions("P", dict(levels(iv(2, 3, inches=144)), proof=False), dh.slab_facts(recs), TYPES)
    floor_cite = next(o["cite"] for o in b["questions"][0]["options"] if o["slab_in"] == 5.5)
    group_cite = next(o["cite"] for o in dh.plan_asks("P", b["questions"], {})["asks"][0]["options"] if o["slab_in"] == 5.5)
    assert "topping" in floor_cite and "topping" in group_cite


def test_c7_a_picture_floor_to_floor_with_a_structural_slab_says_why_not_no_structural_slab():
    recs = [note("S-103", "3RD FLOOR FRAMING PLAN", KEY + '8"', "p3")]
    lv = dict(levels(iv(2, 3, inches=144)), proof=False)
    b = dh.build_questions("P", lv, dh.slab_facts(recs), TYPES)
    p = dh.person_question(dh.plan_asks("P", b["questions"], {})["asks"][0], {})
    assert "No structural slab" not in p["where"]
    assert "read from the picture of the section (A-301)" in p["where"] and "structural slab is printed" in p["where"]
    assert "8\"" in p["where"] and "S-103" in p["where"]


def test_c8_no_doubled_article():
    for lv in (levels(iv(2, 3)), levels(iv(6, "ROOF"))):
        b = dh.build_questions("P", lv, dh.slab_facts([note("A-110", "ROOF PLAN", KEY + '8"', "p", disc="AR"),
                                                         note("A-103", "3RD FLOOR PLAN", KEY + '8"', "p3", disc="AR")]), TYPES)
        for a in dh.plan_asks("P", b["questions"], {})["asks"]:
            pq = dh.person_question(a, {})
            assert "the the" not in (pq["question"] + pq["where"]).lower()


# ── C9 ──────────────────────────────────────────────────────────────────────────────────────────────────────

def _t(text, page="pr"):
    return note("S-301", "ROOF FRAMING PLAN", text, page, rt="text")


def test_c9_a_parapet_wall_beam_or_footing_top_is_not_a_level():
    for kind in ("PARAPET", "WALL", "BEAM", "FOOTING"):
        rows = [_t(f"TOP OF {kind} AT ROOF EL. 128'-6\""), _t(f"TOP OF {kind} AT BULKHEAD EL. 141'-0\"")]
        assert dh.structural_elevations(rows) == [], kind
    rows = [_t("T.O. SLAB ROOF EL. 128'-6\""), _t("T.O. SLAB BULKHEAD EL. 141'-0\"")]
    assert dh.structural_elevations(rows)
    lv = levels(iv("ROOF", "BULKHEAD", inches=144, fa="ROOF", fb="BULKHEAD"))
    para = dh.structural_elevations([_t("TOP OF PARAPET AT ROOF EL. 128'-6\""), _t("TOP OF PARAPET AT BULKHEAD EL. 141'-0\"")])
    assert pdis.elevation_findings(lv, para) == []


# ── the section's marks are proof when the rows they are read from are proof ────────────────────────────────

PID = ObjectId()


def _proof(rows_spec, text_source="vector"):
    db = AsyncFakeDB()
    sec = ObjectId()
    for q, o, tier in rows_spec:
        db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PID), "page_id": str(sec), "quote": q, "ordinal": o, "tier": tier,
                                        "source": tier, "record_type": "text", "sheet_number": "A-301", "sheet_title": "BUILDING SECTION"})
    with patch.object(server, "db", db):
        return asyncio.new_event_loop().run_until_complete(server._deck_levels_are_proof(str(PID), str(sec), {str(sec): text_source}))


MARKS = [("TABLE 2ND FLOOR | +110.000 | (+10' - 0\")", 1, "text_layer"), ("TABLE 3RD FLOOR | +120.000 | (+20' - 0\")", 2, "text_layer")]


def test_f2f_proof_all_text_rows_is_proof_and_a_picture_mark_is_not():
    assert _proof(MARKS) is True
    assert _proof([MARKS[0], (MARKS[1][0], 2, "vision_read")]) is False


def test_f2f_proof_a_stray_picture_row_that_no_mark_is_read_from_does_not_unsettle_it():
    stray = ("3RD FLOOR (+20' - 8\") +125.227'", 3, "vision_read")           # matches the retrieval but yields no mark of its own
    assert _proof(MARKS + [stray]) is True
    assert _proof(MARKS, text_source="ocr") is False           # a scanned page: every row is a picture
