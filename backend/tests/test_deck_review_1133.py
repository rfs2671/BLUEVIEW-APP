"""The independent review of #1133 (2026-12-21): what a structural plan's TITLE scopes, how a thickness is read, which
phrases are fetched, and when a line may say "Used". Each test names the defect it pins and was shown failing first.
Run alone: python -m pytest tests/test_deck_review_1133.py -q -p no:randomly"""
import itertools
import re
from fractions import Fraction

import pytest

from lib import plan_deck_height as dh
from lib import plan_disagree as pdis


def iv(a, b, inches=124, fa=None, fb=None):
    ft, i = divmod(inches, 12)
    return {"from": fa or f"FLOOR {a}", "to": fb or f"FLOOR {b}",
            "from_token": a if isinstance(a, str) and not a.isdigit() else f"FLOOR_{a}",
            "to_token": b if isinstance(b, str) and not b.isdigit() else f"FLOOR_{b}",
            "inches": Fraction(inches), "text": f"{ft}'-{i}\""}


def levels(*ivs):
    return {"sheet": "A-301", "title": "BUILDING SECTION", "levels": [], "intervals": list(ivs)}


def note(sheet, title, text, page, tier="text_layer", disc="ST", rt="note", **kw):
    return dict({"quote": text, "sheet_number": sheet, "sheet_title": title, "page_id": page, "page_number": 1,
                 "record_type": rt, "tier": tier, "source": tier, "discipline": disc, "file_id": "f1"}, **kw)


TYPES = [{"sheet": "A-601", "title": "PARTITION TYPES", "tags": ["P1A"], "layers_per_side": 1, "each_side": True,
          "layers_side1": 1, "layers_side2": 1, "quote": "SLAB TO UNDERSIDE OF DECK", "page_id": "pw", "page_number": 1}]

# ── P1-1: one title-scope parser ────────────────────────────────────────────────────────────────

ORD_STYLES = {
    "suffix": lambda n: {1: "1ST", 2: "2ND", 3: "3RD"}.get(n, f"{n}TH"),
    "word": lambda n: ["", "FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH", "EIGHTH", "NINTH"][n],
    "bare": lambda n: str(n),
}
LIST_SEPS = [", ", " & ", " AND ", ", & ", ", AND "]
RANGE_SEPS = ["-", " - ", " TO ", " THRU ", " THROUGH "]
STRUCTS = [
    [("r", 3, 7)], [("n", 2), ("n", 4)], [("n", 5), ("n", 6), ("n", 7)], [("r", 3, 7), ("n", 9)],
    [("n", 2), ("r", 4, 6)], [("r", 2, 3), ("r", 5, 6)], [("n", 3)],
]
AFTER_WORDS = ["FLOOR", "FLOORS", "LEVEL", "LEVELS"]
BEFORE_WORDS = ["FLOORS", "LEVEL"]
TAILS = [("", []), (" & ROOF", ["ROOF"]), (", ROOF AND BULKHEAD", ["ROOF", "BULKHEAD"])]


def _expected(struct):
    out = set()
    for t in struct:
        out |= {t[1]} if t[0] == "n" else set(range(t[1], t[2] + 1))
    return out


def _scope_titles():
    for struct, ls, rs, style, tail in itertools.product(STRUCTS, LIST_SEPS, RANGE_SEPS, ORD_STYLES, TAILS):
        o = ORD_STYLES[style]
        parts = []
        for t in struct:
            parts.append(o(t[1]) if t[0] == "n" else o(t[1]) + rs + o(t[2]))
        chain = ""
        for i, p in enumerate(parts):
            chain += (ls if i else "") + p
        want = [f"FLOOR_{n}" for n in sorted(_expected(struct))] + tail[1]
        for w in AFTER_WORDS:
            yield f"{chain} {w}{tail[0]} FRAMING PLAN", want
        for w in BEFORE_WORDS:
            yield f"{w} {chain}{tail[0]} FRAMING PLAN", want


def test_title_scope_property_every_separator_ordinal_and_floor_word():
    """A LIST (commas, &, AND) is exactly the floors named; a RANGE (-, TO, THRU) is inclusive; a roof or bulkhead beside
    them is its own level. Was: '2ND & 4TH' read as 2..4; '5TH, 6TH & 7TH' lost the 5th; 'FLOORS 3-7' named nothing."""
    bad, n = [], 0
    for title, want in _scope_titles():
        n += 1
        got = dh.slab_tokens_of_title(title)
        if sorted(got) != sorted(want):
            bad.append((title, got, want))
    assert n > 5000
    assert not bad, (len(bad), bad[:12])


@pytest.mark.parametrize("title,want", [
    ("2ND & 4TH FLOOR FRAMING PLAN", ["FLOOR_2", "FLOOR_4"]),
    ("5TH, 6TH & 7TH FLOOR FRAMING PLAN", ["FLOOR_5", "FLOOR_6", "FLOOR_7"]),
    ("3RD-7TH & ROOF FRAMING PLAN", ["FLOOR_3", "FLOOR_4", "FLOOR_5", "FLOOR_6", "FLOOR_7", "ROOF"]),
    ("FLOORS 3-7 FRAMING PLAN", ["FLOOR_3", "FLOOR_4", "FLOOR_5", "FLOOR_6", "FLOOR_7"]),
    ("2ND FLOOR & 4TH FLOOR FRAMING PLAN", ["FLOOR_2", "FLOOR_4"]),
    ("LEVEL 3 FRAMING PLAN", ["FLOOR_3"]),
    ("3RD-7TH FRAMING PLAN", ["FLOOR_3", "FLOOR_4", "FLOOR_5", "FLOOR_6", "FLOOR_7"]),
    ("2ND & 4TH FRAMING PLAN", ["FLOOR_2", "FLOOR_4"]),
    ("3 & 4 FRAMING PLAN", []),                         # a bare number with no floor word is not a floor
    ("FLOOR FRAMING PLAN", []), ("PHASE 3 FRAMING PLAN", []), ("FIRST AID STATION", []),
    ("7TH-5TH FLOOR FRAMING PLAN", []),                 # a backwards range names nothing rather than guessing
    ("CELLAR TO 3RD FLOOR FRAMING PLAN", ["FLOOR_3"]),  # never the floors in between that it does not name
])
def test_title_scope_named_cases(title, want):
    assert sorted(dh.slab_tokens_of_title(title)) == sorted(want)


# ── P1-2: a qualified roof is not the main roof ──────────────────────────────────────────────────

@pytest.mark.parametrize("title,want", [
    ("ROOF FRAMING PLAN", ["ROOF"]), ("MAIN ROOF FRAMING PLAN", ["ROOF"]), ("ROOF PLAN", ["ROOF"]),
    ("BULKHEAD ROOF FRAMING PLAN", ["BULKHEAD"]), ("STAIR BULKHEAD ROOF FRAMING PLAN", ["BULKHEAD"]),
    ("LOW ROOF FRAMING PLAN", []), ("UPPER ROOF FRAMING PLAN", []), ("MECH ROOF FRAMING PLAN", []),
    ("MECHANICAL ROOF FRAMING PLAN", []), ("PENTHOUSE ROOF FRAMING PLAN", []), ("HIGH ROOF FRAMING PLAN", []),
    ("ROOF & BULKHEAD FRAMING PLAN", ["ROOF", "BULKHEAD"]), ("BULKHEAD & LOW ROOF FRAMING PLAN", ["BULKHEAD"]),
    ("BULKHEAD FRAMING PLAN", ["BULKHEAD"]), ("7TH FLOOR & ROOF FRAMING PLAN", ["FLOOR_7", "ROOF"]),
])
def test_a_qualified_roof_never_stands_for_the_main_roof(title, want):
    assert sorted(dh.slab_tokens_of_title(title)) == sorted(want)


def test_r1_a_two_floor_list_does_not_settle_the_floor_between():
    recs = [note("S-202", "2ND & 4TH FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "p2")]
    b = dh.build_questions("P", levels(iv(1, 2), iv(2, 3), iv(3, 4), iv(4, 5)), dh.slab_facts(recs), TYPES)
    got = {q["floor"]: dh.resolve(q, {}) for q in b["questions"]}
    # S-202 frames the 2nd and 4th floors' slabs only: the walls under them (the 1st and 3rd floors) are settled, the others are not
    assert got["1st floor"]["state"] == "settled" and got["3rd floor"]["state"] == "settled"
    assert all(got[k]["state"] != "settled" for k in ("2nd floor", "4th floor") if k in got)
    assert "2nd floor" not in got or got["2nd floor"]["answer"] is None


def test_r2_the_bulkhead_slab_is_not_the_roofs():
    recs = [note("S-207", "ROOF FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 10"', "p7", tier="text_layer"),
            note("S-208", "BULKHEAD ROOF FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 6"', "p8")]
    lv = levels(iv(7, "ROOF", 124, fb="ROOF"), iv("ROOF", "BULKHEAD", 120, fa="ROOF", fb="BULKHEAD ROOF"))
    facts = dh.slab_facts(recs)
    b = dh.build_questions("P", lv, facts, TYPES)
    got = {q["floor"]: dh.resolve(q, {}) for q in b["questions"]}
    seventh = got["7th floor"]
    assert seventh["state"] == "settled" and seventh["answer"]["picked_inches"] == 124 - 10
    assert not [f for f in pdis.slab_findings(lv, facts, b["questions"], {}) if "two structural sheets" in f["sentence"]]


# ── P2-6: a printed thickness is read whole ────────────────────────────────────────────────────────

FORMS = [("8", 8), ("8.5", 8.5), ("8 1/2", 8.5), ("8-1/2", 8.5), ("8\u00bd", 8.5), ("8 \u00bd", 8.5), ("8-\u00bd", 8.5),
         ("9-1/2", 9.5), ("10", 10), ("12 3/4", 12.75), ("6 1/4", 6.25), ("7\u00be", 7.75), ("4.5", 4.5)]
PATTERNS = [
    (dh._NOTE, 'SLAB THICKNESS AT FLOOR, U.O.N.: {}"', "n"),
    (dh._NOTE, 'SLAB THICKNESS: {}\u201d', "n"),
    (dh._LOCAL, '{}" THK. SLAB AT TRANSFER BEAMS', 1),
    (dh._LOCAL, '{}" THICK CONCRETE SLAB', 1),
    (dh._SLAB_IN, '{}" CONCRETE SLAB W/ FINISH FLOOR', 1),
    (dh._SLAB_IN, '{}\u201d IN-CAST MONOLITHIC SLAB', 1),
    (dh._DETAIL_SLAB, '{}" IN-CAST MONOLITHIC SLAB', 1),
    (dh._DETAIL_SLAB, '{}" THICK ON SITE-POURED CONCRETE SLAB', 1),
]


def test_every_printed_form_of_a_thickness_is_read_whole_by_every_pattern():
    bad = []
    for pat, tmpl, grp in PATTERNS:
        for txt, want in FORMS:
            m = pat.search(tmpl.format(txt))
            got = float(dh._inch(m.group(grp))) if m else None
            if got != want:
                bad.append((tmpl.format(txt), got, want))
    assert not bad, bad


def test_a_fraction_alone_is_never_the_tail_of_it():
    """5/8" is five eighths (a board), not an 8" slab; 1/2" likewise."""
    for txt, want in (('5/8" THK. GYP. BD.', Fraction(5, 8)), ('1/2" THICK PLYWOOD', Fraction(1, 2))):
        m = dh._LOCAL.search(txt)
        assert m and dh._inch(m.group(1)) == want, txt
    recs = [note("S-202", "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "p2"),
            note("S-202", "3RD FLOOR FRAMING PLAN", '5/8" THK. SLAB EDGE BOARD', "p2", rt="text")]
    f = dh.slab_facts(recs)
    assert [float(x["inches"]) for x in f] == [8.0] and f[0]["others"] == []
    assert dh.slab_facts([note("S-202", "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 1/2"', "p2")]) == []


@pytest.mark.parametrize("txt,want", [(t, w) for t, w in FORMS])
def test_r5_r6_a_structural_figure_in_any_form_is_the_figure_and_disagrees_with_the_architect(txt, want):
    recs = [note("S-202", "3RD FLOOR FRAMING PLAN", f'SLAB THICKNESS AT FLOOR, U.O.N.: {txt}"', "p2"),
            note("S-202", "3RD FLOOR FRAMING PLAN", '10" THK. SLAB AT TRANSFER BEAMS', "p2", rt="text"),
            {"quote": 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 3 1/2" CONCRETE SLAB W/ FINISH FLOOR', "sheet_number": "A-501",
             "sheet_title": "FLOOR ASSEMBLIES", "page_id": "p5", "record_type": "schedule", "tier": "schedule_cell"}]
    facts = dh.slab_facts(recs)
    st = [f for f in facts if f["structural"]]
    assert [float(f["inches"]) for f in st] == [want]
    assert [float(f["inches"]) for f in facts if not f["structural"]] == [3.5]
    assert [o["inches"] for o in st[0]["others"]] == ([10.0] if want != 10 else [])


# ── P2-4 / P2-5: what is fetched, and when a line may say "Used" ──────────────────────────────────────

import asyncio  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402
from unittest.mock import patch  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from tests import test_deck_height as U  # noqa: E402

PID = ObjectId()

#: every compiled pattern in the module that is NOT a trigger for fetching a record: each is read only inside a record some
#: other pattern already fetched (a fire rating beside the thickness, the layers of a full-height assembly ...). A NEW pattern
#: is in neither list, so this test fails until someone decides which it is - it can never be silently unfetched.
NOT_A_TRIGGER = {"_FIRE", "_UL", "_LAYERS", "_EACH_SIDE", "_WALLISH_SHEET", "_RANGE_SEP", "_CHAIN_AFTER",
                 "_CHAIN_BEFORE", "_CHAIN_PLAIN"}
#: read by POSITION beside a trigger, fetched with it (legend_context_regex) for the pages a trigger was found on
CONTEXT = {"_TAG", "_HEADER"}
TRIGGERS = {"_NOTE", "_LOCAL", "_FLOOR_TYPE", "_DESC", "_SLAB_IN", "_DETAIL_SLAB", "_SL_TAG", "FULL_HEIGHT"}


def test_every_pattern_the_deck_path_reads_is_a_trigger_or_a_named_non_trigger():
    pats = {n for n, v in vars(dh).items() if isinstance(v, re.Pattern)}
    assert pats - TRIGGERS - CONTEXT - NOT_A_TRIGGER == set(), pats - TRIGGERS - CONTEXT - NOT_A_TRIGGER
    rx = dh.retrieval_regex()
    for n in sorted(TRIGGERS):
        assert getattr(dh, n).pattern in rx, f"{n} is a trigger but retrieval_regex() does not fetch it"
    ctx = dh.legend_context_regex()
    for n in sorted(CONTEXT):
        assert getattr(dh, n).pattern in ctx, f"{n} is read by position but legend_context_regex() does not fetch it"
    assert "\\u" not in rx and "\\u" not in ctx      # MongoDB's PCRE has no \uXXXX escape: the characters themselves


@pytest.mark.parametrize("phrase", [
    '5/8" TYPE X GYP. BD. EACH SIDE, SLAB TO DECK ABOVE', "SLAB TO STRUCTURE ABOVE", "FLOOR TO THE DECK ABOVE",
    "SLAB TO UNDERSIDE OF DECK", "FLOOR TO UNDERSIDE OF THE STRUCTURE", "slab to underside of slab above"])
def test_every_full_height_phrasing_is_fetched_and_makes_a_type(phrase):
    assert dh.FULL_HEIGHT.search(phrase)
    assert re.search(dh.retrieval_regex(), phrase, re.I), phrase
    db = AsyncFakeDB()
    legend = [U.rec("2HR FIRE RATED DRYWALL ASSEMBLY", sheet="A-601", title="PARTITION TYPES", bbox=[100, 90, 260, 100], page="pw"),
              U.rec(phrase, sheet="A-601", title="PARTITION TYPES", bbox=[175, 140, 380, 157], page="pw"),
              U.rec("P1A", sheet="A-601", title="PARTITION TYPES", bbox=[100, 360, 114, 370], page="pw")]
    for i, r in enumerate(legend):
        db["plan_records"].docs.append(dict(r, _id=ObjectId(), project_id=str(PID), ordinal=i))

    async def pages(pid, retrieval=False):
        return ["pw"]

    async def no_levels(*a, **k):
        return None
    with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", pages), \
            patch.object(server, "_level_evidence", no_levels):
        _built, types, _facts = asyncio.new_event_loop().run_until_complete(server._deck_build(str(PID)))
    assert len(types) == 1 and types[0]["tags"] == ["P1A"], types


def test_r4_with_no_full_height_type_no_line_says_used():
    recs = [note("S-202", "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "p2"),
            {"quote": 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', "sheet_number": "A-501",
             "sheet_title": "FLOOR ASSEMBLIES", "page_id": "p5", "record_type": "schedule", "tier": "schedule_cell"}]
    lv = levels(iv(2, 3))
    facts = dh.slab_facts(recs)
    built = dh.build_questions("P", lv, facts, [])
    assert built["questions"] == []
    out = pdis.slab_findings(lv, facts, built["questions"], {})
    assert out and not [f for f in out if f["sentence"].startswith("Used")], [f["sentence"] for f in out]
    assert "no wall height" in out[0]["sentence"].lower()
    # with a type, the same drawings DO settle the floor, and the line says so
    built = dh.build_questions("P", lv, facts, TYPES)
    out = pdis.slab_findings(lv, facts, built["questions"], {})
    assert out[0]["sentence"].startswith("Used")


def test_a_big_legend_page_is_not_refused_for_its_unrelated_lines():
    """The second fetch (the legend's headers and tags) takes only the words the readers use by position, so a detail sheet
    with thousands of other text lines cannot push the build over the cap and refuse every question."""
    db = AsyncFakeDB()
    legend = [U.rec("2HR FIRE RATED DRYWALL ASSEMBLY", sheet="A-601", title="PARTITION TYPES", bbox=[100, 90, 260, 100], page="pw"),
              U.rec("SLAB TO UNDERSIDE OF DECK", sheet="A-601", title="PARTITION TYPES", bbox=[175, 140, 380, 157], page="pw"),
              U.rec("P1A", sheet="A-601", title="PARTITION TYPES", bbox=[100, 360, 114, 370], page="pw")]
    noise = [U.rec(f"GENERAL NOTE {i}: COORDINATE WITH OWNER", sheet="A-601", title="PARTITION TYPES", bbox=[1, i, 2, i + 1], page="pw")
             for i in range(60)]
    for i, r in enumerate(legend + noise):
        db["plan_records"].docs.append(dict(r, _id=ObjectId(), project_id=str(PID), ordinal=i))

    async def pages(pid, retrieval=False):
        return ["pw"]

    async def no_levels(*a, **k):
        return None
    with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", pages), \
            patch.object(server, "_level_evidence", no_levels), patch.object(server, "LEVEL_EVIDENCE_MAX", 30):
        built, types, _facts = asyncio.new_event_loop().run_until_complete(server._deck_build(str(PID)))
    assert "read safely" not in str(built.get("why_none")) and len(types) == 1 and types[0]["tags"] == ["P1A"]


# ── P1-3: a note the vision model read off a scanned sheet is not the sheet's own text ───────────────────

from tests import test_plan_extract as PE  # noqa: E402
from lib import plan_records  # noqa: E402

SCAN_NOTES = '{"notes": [{"number": "3", "text": "SLAB THICKNESS AT FLOOR, U.O.N.: 8\\""}]}'
PAGE = {"project_id": "P", "file_id": "f1", "page_id": "p3", "page_number": 3, "sheet_number": "S-202",
        "sheet_title": "3RD FLOOR FRAMING PLAN", "discipline": "ST"}


def _scanned_fields():
    out = asyncio.run(PE.pe.extract_page(image_b64="x", page_text="", vlm_call=PE._vlm({
        "title_block": (PE.GOOD_TITLE, "stop"), "schedules": ('{"schedules": []}', "stop"),
        "notes": (SCAN_NOTES, "stop"), "elements": ('{"elements": []}', "stop")})))
    return out["fields"]


def test_r3_a_scanned_page_carries_a_page_level_vision_marker_into_every_record():
    fields = _scanned_fields()
    assert fields.get("read_by") == "vision"
    recs = plan_records.build_records(fields, page=PAGE, raw_text="")
    assert recs and all(r.get("read_by") == "vision" for r in recs), [(r["record_type"], r.get("read_by")) for r in recs]


def test_r3_a_vector_page_records_are_byte_identical_to_before():
    """No marker on a text-layer page: its records gain no key, so nothing downstream (search_plans included) sees a change."""
    fields = plan_records.json.loads(plan_records.json.dumps(PE.pe.EMPTY_FIELDS)) if hasattr(plan_records, "json") else dict(PE.pe.EMPTY_FIELDS)
    fields.update({"notes": [{"number": "3", "text": 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"'}], "notes_source": "text"})
    recs = plan_records.build_records(fields, page=PAGE, raw_text='3. SLAB THICKNESS AT FLOOR, U.O.N.: 8"')
    assert recs and not any("read_by" in r for r in recs)
    assert "read_by" not in PE.pe.EMPTY_FIELDS


def test_r3_a_scanned_note_is_never_proof_and_never_settles_a_floor():
    recs = plan_records.build_records(_scanned_fields(), page=PAGE, raw_text="")
    facts = dh.slab_facts(recs)
    assert facts and [dh.is_proof(f) for f in facts] == [False]
    b = dh.build_questions("P", levels(iv(2, 3)), facts, TYPES)
    q = b["questions"][0]
    assert dh.resolve(q, {})["state"] == "ask" and q["struct"][0]["proof"] is False


def test_r3_is_proof_refuses_the_marker_whatever_the_tier_says():
    base = {"tier": "text_layer", "record_type": "note"}
    assert dh.is_proof(base) is True
    assert dh.is_proof(dict(base, read_by="vision")) is False


def test_r3_a_legacy_record_of_a_scanned_page_is_marked_from_the_page_index():
    """Records stored before the marker existed carry none; the page's own text_source (document_page_index) says it was not
    a text-layer page, and _deck_build stamps the marker on them at read time."""
    db = AsyncFakeDB()
    scanned, vector = ObjectId(), ObjectId()
    db["document_page_index"].docs.append({"_id": scanned, "project_id": str(PID), "text_source": "ocr"})
    db["document_page_index"].docs.append({"_id": vector, "project_id": str(PID), "text_source": "vector"})
    for pid, sheet in ((scanned, "S-202"), (vector, "S-203")):
        db["plan_records"].docs.append(dict(
            note(sheet, "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', str(pid)),
            _id=ObjectId(), project_id=str(PID), ordinal=0))

    async def pages(pid, retrieval=False):
        return [str(scanned), str(vector)]

    async def no_levels(*a, **k):
        return None
    with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", pages), \
            patch.object(server, "_level_evidence", no_levels):
        _built, _types, facts = asyncio.new_event_loop().run_until_complete(server._deck_build(str(PID)))
    proof = {f["sheet"]: dh.is_proof(f) for f in facts}
    assert proof == {"S-202": False, "S-203": True}, proof


def test_a_callout_or_scanned_figure_is_captioned_as_read_from_the_picture():
    """The caption under a place says what the sentence says: a figure that is not the sheet's own text (a callout row, a
    page the vision model read, a picture tier) is "read from the picture of the sheet"."""
    for kw in ({"rt": "callout"}, {"read_by": "vision"}, {"tier": "vision_read"}):
        rt = kw.pop("rt", "note")
        recs = [note("S-202", "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "p2", rt=rt, **kw),
                {"quote": 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', "sheet_number": "A-501",
                 "sheet_title": "FLOOR ASSEMBLIES", "page_id": "p5", "record_type": "schedule", "tier": "schedule_cell"}]
        facts = dh.slab_facts(recs)
        out = pdis.slab_findings(levels(iv(2, 3)), facts, dh.build_questions("P", levels(iv(2, 3)), facts, TYPES)["questions"], {})
        places = [p for f in out for p in f["places"] if p["sheet"] == "S-202"]
        assert places and all("read from the picture" in p["what"] for p in places), (kw, [p["what"] for p in places])
    # and the sheet's own text is not captioned that way
    recs = [note("S-202", "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "p2"),
            {"quote": 'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', "sheet_number": "A-501",
             "sheet_title": "FLOOR ASSEMBLIES", "page_id": "p5", "record_type": "schedule", "tier": "schedule_cell"}]
    facts = dh.slab_facts(recs)
    out = pdis.slab_findings(levels(iv(2, 3)), facts, dh.build_questions("P", levels(iv(2, 3)), facts, TYPES)["questions"], {})
    assert all("picture" not in p["what"] for f in out for p in f["places"] if p["sheet"] == "S-202")
