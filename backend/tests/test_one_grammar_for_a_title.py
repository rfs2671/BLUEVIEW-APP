"""ONE GRAMMAR FOR A TITLE, and what the ledger of sheets says with it: a clean floor phrase is read through any other
word, a word that can move or narrow a floor is asked about, and a reason given to a person is the real one. Invented
titles only."""
import asyncio  # noqa: F401 - the suite's event loop policy is set by importing it first on Windows
import itertools
import random
import re
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

from lib import plan_derive as D
from lib import plan_glyph_pass as G
from lib import plan_scale as ps
from lib import plan_set_health as H
from lib import plan_sheet_kind as K
from lib import plan_sheet_ledger as L
from lib import plan_sheet_roles as R
from lib import plan_stacks as ST
from lib import plan_structural as S
from lib import plan_takeoff_plain as PL
from lib import plan_title_floors as TF
from lib import plan_walls as W


def sheet(num, title, n=[0], **more):
    n[0] += 1
    return {"page_id": f"q{n[0]}", "file_id": "f", "file_name": "SET.pdf", "page_number": n[0], "sheet_number": num, "sheet_title": title,
            "index_state": "read", "discipline": {"A": "AR", "S": "ST", "P": "PL", "M": "ME"}.get(num[:1], ""),
            "title_read": {"status": "single", "sources": {"title_block": title}}, **more}


def the_set(*rows):
    return [sheet(*r) if isinstance(r, tuple) else r for r in rows]


def said(pages):
    """{sheet number: (group, what)}."""
    return {e["page"]["sheet_number"]: (e["group"], e["what"]) for e in L.ledger(pages)}


def short(pages):
    """The trades whose total reads "at least"."""
    return sorted({t for i in H.title_items(pages) if i["can_hold"] for t in i["trades"]})


def lines(pages):
    return [i["detail"] for i in H.title_items(pages)]


WHOLE = [("A-101", "1ST FLOOR PLAN"), ("A-102", "2ND FLOOR PLAN"), ("A-103", "3RD FLOOR PLAN"), ("A-104", "ROOF PLAN")]
FRAMES = [("S-101", "1ST FLOOR FRAMING PLAN"), ("S-102", "2ND FLOOR FRAMING PLAN"), ("S-103", "3RD FLOOR FRAMING PLAN"), ("S-104", "ROOF FRAMING PLAN")]


# ── ruling 1: the floor phrase, the rest of the title ─────────────────────

@pytest.mark.parametrize("title,floors", [
    ("2ND & 3RD FLOOR WOBBLE PLAN", ["2", "3"]),                       # (c) a word nobody knows hides nothing
    ("3RD THRU 6TH FLOOR AIR CONDITIONING PLAN", ["3", "4", "5", "6"]),
    ("TYPICAL FLOOR PLAN (3RD-6TH)", ["3", "4", "5", "6"]),
    ("5TH, 6TH & 7TH FLOOR PLAN - NEW BUILDING", ["5", "6", "7"]),
    ("FLOORS 3-6 PLAN", ["3", "4", "5", "6"]),
    ("4TH FLOOR PLAN - AT 21ST STREET", ["4"]),                         # (b) settled: a street, an issue, a pointer
    ("4TH FLOOR PLAN - 9TH SUBMISSION", ["4"]),
    ("4TH FLOOR PLAN - SEE 9TH FLOOR FOR NOTES", ["4"]),
    ("4TH FLOOR PLAN (5TH FLOOR BEAMS ABOVE)", ["4"]),
    ("BUILDING 2 - 4TH FLOOR PLAN", ["4"]), ("4TH FLOOR WASTE PLAN - APARTMENTS 4A TO 4D", ["4"])])
def test_a_clean_floor_phrase_is_read_through_the_rest_of_the_title(title, floors):
    assert R.title_levels(title) == floors
    assert PL.floor_keys(title) == floors
    assert TF.coverage(title)[0] != "partial"


@pytest.mark.parametrize("title", [
    "2ND THRU 8TH FLOOR PLAN (EVEN FLOORS)", "2ND THRU 8TH FLOOR PLAN EXCEPT 5TH FLOOR", "4TH FLOOR PLAN - SIMILAR TO 9TH FLOOR",
    "MATCH 4TH FLOOR PLAN", "SEE 4TH FLOOR PLAN", "4TH FLOOR PLAN - 9TH", "HUNDRED FIRST FLOOR PLAN"])
def test_a_word_that_can_move_a_floor_is_asked_with_the_true_reason(title):
    assert R.title_levels(title) == [] and PL.floor_keys(title) == ["Other"] and W.floor_of(title) is None
    group, what = said(the_set(*WHOLE, ("A-109", title)))["A-109"]
    assert group == "named" and "cannot be told" in what and "names no level" not in what


def test_property_a_word_with_no_digit_hides_no_floor_and_a_narrowing_one_is_never_a_whole_floor():
    rng = random.Random(11)
    forms = [("{o} FLOOR", 1), ("{o} & {p} FLOOR", 2), ("{o}-{p} FLOOR", 2), ("FLOOR {n}", 1)]
    plain = "QUARTZ VELVET RESIDENTIAL PROPOSED MASONRY OVERALL WASTE VENT AMENITY DUCTWORK SHEAR".split()
    part = ["PARTIAL", "WING A", "- EAST", "AREA B", "PART 2", "ZONE 1"]
    nth = lambda n: f"{n}{'TH' if n % 100 in (11, 12, 13) else {1: 'ST', 2: 'ND', 3: 'RD'}.get(n % 10, 'TH')}"
    for _ in range(1500):
        n = rng.randint(2, 40)
        form, many = rng.choice(forms)
        phrase = form.format(o=nth(n), p=nth(n + 1), n=n)
        want = [str(n), str(n + 1)][:many]
        w = rng.sample(plain, rng.randint(0, 2))
        title = f"{phrase} {' '.join(w)} PLAN" if rng.random() < .5 else f"{' '.join(w)} {phrase} PLAN {rng.choice(['', '- ' + rng.choice(plain)])}"
        assert R.title_levels(title) == want, title
        assert D.title_ordinal(title) == (n if many == 1 else None), title
        assert W.floor_of(title) == (f"FLOOR_{n}" if many == 1 else None), title
        assert TF.coverage(f"{title} {rng.choice(part)}")[0] != "whole", title


def test_property_the_closed_parser_and_the_one_reader_never_disagree():
    words = ["1ST", "2ND", "3RD", "4TH", "TENTH", "FLOOR", "FLOOR", "PLAN", "&", "-", ",", "THRU", "ROOF", "CELLAR", "FRAMING", "TYPICAL", "PROPOSED"]
    rng, agreed = random.Random(5), 0
    for _ in range(15000):
        t = " ".join(rng.choice(words) for _ in range(rng.randint(2, 6)))
        p = TF.parse(t)
        nums = sorted(int(x[6:]) for x in p["tokens"] if x.startswith("FLOOR_"))
        mine = TF.floors_read(t).numbers
        if p["status"] == "named" and nums and mine:
            agreed += 1
            assert sorted(mine) == nums, t
    assert agreed > 200


@pytest.mark.parametrize("title,level", [("2ND FLOOR STEEL FRAMING PLAN", "FLOOR_2"), ("CELLAR WASTE AND VENT PLAN", "CELLAR"),
                                         ("BUILDING 2 - 4TH FLOOR PLAN", "FLOOR_4"), ("4TH FLOOR PLAN REV 3", "FLOOR_4")])
def test_the_framing_and_the_riser_steps_read_the_same_floor(title, level):
    assert S.title_level(title) == level and ST.title_level(title)[0] == level and TF.coverage(title)[0] == "whole"


def test_the_floors_own_plan_comes_before_one_titled_for_another_subject():
    pages = [{"sheet_number": n, "sheet_title": t} for n, t in (("A-101", "1ST FLOOR PLAN"), ("A-102", "2ND FLOOR PLAN"), ("A-112", "2ND FLOOR WOBBLE PLAN"))]
    got = ST.pair_by_title_level([{"sheet_number": "P-102", "sheet_title": "2ND FLOOR WASTE PLAN"}], pages)
    assert [(p["sheet_number"], a["sheet_number"]) for p, a, _o in got["pairs"]] == [("P-102", "A-102")]


# ── ruling 2: two names of one floor ──────────────────────────────────────

@pytest.mark.parametrize("title,floors", [("LEVEL 02 - SECOND FLOOR PLAN", ["2"]), ("2ND FLOOR PLAN (LEVEL 2)", ["2"]), ("GROUND FLOOR (1ST FLOOR) PLAN", ["1"]),
                                          ("LEVEL 02 - 3RD FLOOR PLAN", [])])
def test_a_second_name_is_an_alias_and_only_a_disagreement_is_asked(title, floors):
    assert R.title_levels(title) == floors
    if not floors:
        assert "do not agree" in TF.floor_reason(title)


# ── ruling 3 ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("title", ["2ND THRU 6TH FLOOR RISER PLAN (EVEN FLOORS)", "LEVEL 5 PLAN & NOTES", "PLAN AND ELEVATIONS",
                                   "2ND FLOOR & POWER PLAN", "GROUND FLOOR PLAN AND ELEVATION", "2ND FLOOR MECHANICAL LAYOUT & DETAILS"])
def test_a_plan_with_a_floor_is_named_and_not_set_aside_as_a_document(title):
    assert said(the_set(*WHOLE[:1], ("A-109", title)))["A-109"][0] == "named"


@pytest.mark.parametrize("title", ["SITE PLAN, FLOOR LOADS", "RISER DIAGRAM", "WALL SECTIONS", "1ST FLOOR POWER PLAN", "CELLAR & 1ST FLOOR LIGHTING PLAN"])
def test_a_document_or_another_purpose_is_still_set_aside(title):
    assert said(the_set(*WHOLE, ("A-109", title)))["A-109"][0] == "aside"


# ── ruling 4 ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("title", ["STAIR FLOOR PLANS", "ELEVATOR FLOOR PLANS", "APARTMENT FLOOR PLANS", "ACCESSIBLE UNIT FLOOR PLANS", "BATHROOM FLOOR PLANS",
                                   "KITCHEN FLOOR PLANS", "STAIR A FLOOR PLANS", "STAIR & ELEVATOR PLANS", "FLOOR PLANS"])
def test_a_complete_set_never_reads_at_least_for_a_room_s_plans(title):
    pages = the_set(*WHOLE, ("A-501", title))
    assert short(pages) == [], lines(pages)
    if title != "FLOOR PLANS":
        assert said(pages)["A-501"][0] == "aside"


@pytest.mark.parametrize("title", ["APARTMENT HOUSE FLOOR PLANS", "STAIR & FLOOR PLANS"])
def test_a_buildings_plans_are_not_a_rooms(title):
    assert said(the_set(*WHOLE[:2], ("A-501", title)))["A-501"][0] == "named"


# ── ruling 5 ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", ["STAIR A DN 16", "16R DN", "DN 16R", "18 RISERS DN", "STAIR B\nDN", "ROOF DRAIN\n16R DN", "BULKHEAD", "STAIR BULKHEAD",
                                  "BULKHEAD 93.37'", "ELEVATOR MACHINE ROOM", "2 BULKHEAD PLAN",
                                  "BULKHEAD ROOF FRAMING PLAN", "DN 16\n\nPARAPET\n\nSTAIR AREA: 71 SQ. FT."])
def test_a_bulkhead_is_proved_by_a_stair_or_its_name(text):
    assert L.shows_bulkhead({"sheet_title": "ROOF PLAN", "raw_text": f"ROOF PLAN\n\n{text}\n\nPARAPET"})


@pytest.mark.parametrize("text", ["DN 8", "DN 16", "4\" LEADER DN 12", "LEADER\nDN 12", "SLOPE\nDN 12", "SLOPE DN 12", "PITCH DN 10", "GUTTER DN 24",
                                  "ROOF DRAIN DN 6", "ROOF HATCH LADDER DN 10R", "SHIP LADDER\n10R DN", "ROOF HATCH\nDN 12R", "STAIR\nROOF DRAIN DN 6",
                                  "SEE A-105 FOR BULKHEAD PLAN", "SEE A-105 FOR\nBULKHEAD PLAN", "BULKHEAD\nDOOR", "SLOPE\nDN 12\n\nSTAIR AREA: 71 SQ. FT.",
                                  "DN 16\n\nSEE A-501 FOR STAIR DETAILS", "PARAPET ABOVE BULKHEAD DOOR", "BULKHEAD FLASHING"])
def test_nothing_else_on_a_roof_proves_one(text):
    assert not L.shows_bulkhead({"sheet_title": "ROOF PLAN", "raw_text": f"ROOF PLAN\n\n{text}\n\nPARAPET"})


# ── ruling 6 ──────────────────────────────────────────────────────────────

def _drawing(title, note=True, box=(50.0, 20.0, 1200.0, 1600.0)):
    return NS(title=title, drawing_bbox=box, bbox=box, note=object() if note else None)


class _Page:
    width, height, rotation, _box, frame_refusal = 2592.0, 1728.0, 0, None, None


def resolve(pages, drawings):
    with patch.object(ps, "read_sheet", return_value=NS(viewports=drawings)):
        return G.resolve_arch_only(R.pair_generic(pages), lambda p: _Page())


BOTH = ["ROOF AND BULKHEAD PLAN", "ROOF AND BULKEAD PLAN", "ROOF & BULKHEAD PLAN", "ROOF/BULKHEADS PLAN"]


@pytest.mark.parametrize("title", BOTH)
def test_one_drawing_of_the_roof_and_the_bulkhead_serves_both(title):
    assert sorted(R.title_levels(title)) == ["bulkhead", "roof"] and W.floor_of(title) == "ROOF"
    read, paired, _f = resolve(the_set(("A201", "1ST FLOOR PLAN"), ("A204", title)), [_drawing(title)])
    assert [(p["sheet_number"], p["sheet_reading"]["level"]) for p in read if p["sheet_number"] == "A204"] == [("A204", "roof")]
    assert not paired["not_apart"]
    pages = the_set(*WHOLE[:3], ("A-104", title), *FRAMES[:3], ("S-104", title.replace("PLAN", "FRAMING PLAN")))
    assert short(pages) == [] and said(pages)["S-104"][0] == "used", lines(pages)
    # the bulkhead's own framing sheet goes on that one drawing too: the building's order holds, and the structure step takes it
    pages = the_set(*WHOLE[:3], ("A-104", title), *FRAMES, ("S-105", "BULKHEAD FRAMING PLAN"))
    from lib.plan_structural import pair_by_level
    got = {p["s"]["sheet_number"]: p["a"]["sheet_number"] for p in pair_by_level(pages)["pairs"]}
    assert (got["S-104"], got["S-105"]) == ("A-104", "A-104")
    assert short(pages) == [] and said(pages)["S-105"][0] == "used", lines(pages)


def test_two_drawings_go_by_their_captions_and_none_is_a_refusal_with_that_reason():
    pages = the_set(("A201", "1ST FLOOR PLAN"), ("A204", BOTH[0]))
    right = (1300.0, 20.0, 2500.0, 1600.0)
    read, paired, _f = resolve(pages, [_drawing("ROOF PLAN"), _drawing("BULKHEAD PLAN", box=right)])
    assert sorted(p["sheet_number"] for p in read) == ["A201", "A204 [level bulkhead]", "A204 [level roof]"]
    read, paired, _f = resolve(pages, [_drawing(""), _drawing("", box=right)])
    assert [p["sheet_number"] for p in read] == ["A201"]
    assert [(p["sheet_number"], step) for p, step in paired["not_apart"]] == [("A204", "captions")]


@pytest.mark.parametrize("both", [BOTH[0], "ROOF & STAIR BULKHEAD PLAN"])
def test_a_roof_with_a_plan_of_its_own_is_not_counted_twice(both):
    pages = the_set(("A201", "1ST FLOOR PLAN"), ("A204", "ROOF PLAN"), ("A205", both))
    got = R.pair_generic(pages)
    assert [p["sheet_number"] for p in got["arch_only"]] == ["A201", "A204"] and not got["refused"]
    right = (1300.0, 20.0, 2500.0, 1600.0)
    read, _p, _f = resolve(pages, [_drawing("ROOF PLAN"), _drawing("BULKHEAD PLAN", box=right)])
    assert [p["sheet_number"] for p in read] == ["A201", "A204", "A205 [level bulkhead]"]


@pytest.mark.parametrize("title", BOTH + ["ROOF & STAIR BULKHEAD PLAN"])
@pytest.mark.parametrize("a,p", [("A-10{}", "P-10{}"), ("A-20{}", "P-20{}")])
def test_the_plumbing_roof_plan_keeps_its_partner(title, a, p):
    arch = [{"sheet_number": a.format(i), "sheet_title": t} for i, t in ((1, "1ST FLOOR PLAN"), (2, "2ND FLOOR PLAN"), (3, "3RD FLOOR PLAN"), (4, title))]
    plumbing = [{"sheet_number": p.format(i), "sheet_title": f"{t} PLUMBING PLAN"} for i, t in ((1, "1ST FLOOR"), (2, "2ND FLOOR"), (3, "3RD FLOOR"), (4, "ROOF"))]
    got = ST.pair_by_title_level(plumbing, arch)
    assert [x["sheet_number"] for x, _a, _o in got["pairs"]] == [x["sheet_number"] for x in plumbing], got["refused"]


# ── ruling 7 ──────────────────────────────────────────────────────────────

def failures(*rows):
    pages = [dict(p, _id=p["page_id"]) for p in the_set(*rows)]
    with patch.object(ps, "read_sheet", return_value=NS(viewports=[])):
        got = G.run_pass(pages, lambda p: _Page(), [])
    return [(f["sheet"], f["step"]) for f in _found(got) if f["step"] in ("floors", "captions")]


def _found(o):
    if isinstance(o, dict):
        if "step" in o and "sheet" in o:
            yield o
        for v in o.values():
            yield from _found(v)
    elif isinstance(o, list):
        for v in o:
            yield from _found(v)


@pytest.mark.parametrize("rows,sheets", [
    ([("A201", "1ST FLOOR PLAN"), ("A202", "5TH THRU 7TH FLOOR PLAN - EAST")], set()),
    ([("A201", "5TH THRU 7TH FLOOR PLAN"), ("A221", "5TH THRU 7TH FLOOR PLAN")], set()),
    ([("A201", "1ST FLOOR PLAN"), ("A202", "2ND & 3RD FLOOR PLAN")], {("A202", "floors")}),
    ([("A201", "1ST FLOOR PLAN"), ("A204", "ROOF AND BULKHEAD PLAN")], {("A204", "captions")})])
def test_could_not_be_told_apart_is_said_only_of_drawings_not_told_apart(rows, sheets):
    assert set(failures(*rows)) == sheets


def test_a_partial_plan_says_so_in_the_list():
    got = said(the_set(*WHOLE, ("A-112", "2ND FLOOR PLAN - WEST WING"), ("P-102", "2ND FLOOR PLUMBING PLAN - AREA A")))
    assert "only part of its floor" in got["A-112"][1] and "only part of its floor" in got["P-102"][1]


def test_a_floor_without_a_plan_is_not_counted_as_a_sheet():
    pages = the_set(*WHOLE, *FRAMES[:2])
    row = PL.Item(**{f: None for f in PL.Item._fields})._replace(set_key="filed", trade=PL.TRADE_NAME["Structure"], qty=5, floors=(("1", 5),), checked=True,
                                                               minimum=False, caveat="", minimum_why="")
    _rows, left = PL._with_unread([row], H.unread_list(H.title_items(pages)))
    assert [(n.count, n.noun) for n in left] == [(2, ("floor without a plan", "floors without a plan"))]
    assert "sheet" not in PL._left_words(left, True)


# ── ruling 8 ──────────────────────────────────────────────────────────────

def test_a_page_whose_bubbles_cannot_be_read_twice_is_named_and_shortens_nothing():
    def broken(p):
        raise MemoryError()
    pages = the_set(("A-501", "DETAILS"))
    with patch.object(H, "_bubble_refs_parallel", lambda ps_, o: [H.UNREAD for _ in ps_]):
        got = H.missing_references(pages, {"A-501"}, broken)
    assert [(i["kind"], i["sheet"], i["can_hold"]) for i in got] == [(H.SHEET_NOT_READ, "A-501", False)]
    line = H.grouped(H.unread_list(got))
    assert len(line) == 1 and "callout bubbles could not be read" in line[0]["why"] and not line[0]["quantity"]


# ── ruling 9 ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("extra,word", [("LEVEL 4 PLAN", "level 4"), ("MEZZANINE PLAN", "mezzanine"), ("LOW ROOF PLAN", "low roof"), ("SETBACK ROOF PLAN", "setback roof"),
                                        ("2ND FLOOR ROOF PLAN", "2nd floor roof")])
def test_a_level_one_trade_alone_draws_is_missed_by_the_others(extra, word):
    pages = the_set(*WHOLE, ("A-105", extra), *FRAMES)
    assert "S" in short(pages), lines(pages)
    assert any(word in x.lower() and "structural" in x for x in lines(pages)), lines(pages)
    assert len([x for x in lines(pages) if "architectural" in x]) == 0        # its own sheet says it for that trade


@pytest.mark.parametrize("name", ["GROUND FLOOR", "LEVEL 2", "LOBBY FLOOR"])
def test_another_name_of_a_floor_a_trade_has_is_no_missing_floor(name):
    pages = the_set(*WHOLE, ("A-105", f"{name} PLAN"), *FRAMES)
    assert "S" not in short(pages), lines(pages)


@pytest.mark.parametrize("num", ["G-103", "L-103", "C-103", "T-103"])
def test_a_floor_plan_under_another_trades_number_is_named(num):
    pages = the_set(*WHOLE[:2], (num, "3RD FLOOR PLAN"), WHOLE[3])
    assert said(pages)[num][0] == "named" and short(pages) == ["A"]


@pytest.mark.parametrize("title", ["1ST FLOOR LANDSCAPE PLAN", "ROOF PLANTING PLAN", "GRADING PLAN"])
def test_a_landscape_plan_is_not(title):
    assert said(the_set(*WHOLE, ("L-101", title)))["L-101"][0] == "aside"


def test_a_sheet_of_several_floors_is_not_the_one_floor_its_number_says():
    got = D.pair_plan_sheets(the_set(("A-100.00", "FLOOR PLANS & ELEVATIONS"), ("M-100.00", "CELLAR MECHANICAL PLAN"), ("M-101.00", "1ST FLOOR MECHANICAL PLAN")))
    assert not got["pairs"] and [m["sheet_number"] for m in got["unpaired_mech"]] == ["M-100.00", "M-101.00"]


@pytest.mark.parametrize("title,floor", [("5TH, 6TH, 7TH FLOOR PLAN", None), ("4TH FLOOR WOBBLE PLAN", "FLOOR_4"), ("3RD FLOOR MEZZ. PLAN", "MEZZANINE"),
                                         ("4TH FLOOR PLAN SEE 9TH FLOOR FOR NOTES", "FLOOR_4"), ("4TH FLOOR ROOF PLAN", None)])
def test_a_wall_stands_on_the_floor_the_same_reader_reads(title, floor):
    assert W.floor_of(title) == floor


# ── the whole promise, over invented sets ─────────────────────────────────

def test_every_complete_set_reads_exact_and_every_missing_plan_reads_at_least():
    rng = random.Random(3)
    nth = {1: "1ST", 2: "2ND", 3: "3RD"}
    for k in range(120):
        top = rng.randint(2, 6)
        floors = [f"{nth.get(n, f'{n}TH')} FLOOR" for n in range(1, top + 1)] + ["ROOF"]
        words = {"A": rng.choice(["PLAN", "PLAN - AMENITY", "PLAN REV 2"]), "S": rng.choice(["FRAMING PLAN", "STEEL FRAMING PLAN", "SHEAR WALL PLAN"]),
                 "P": rng.choice(["PLUMBING PLAN", "WASTE AND VENT PLAN"])}
        rows = [(f"{t}-{100 + i}", f"{f} {w}") for t, w in words.items() for i, f in enumerate(floors)]
        extra = [("A-501", rng.choice(["STAIR FLOOR PLANS", "WALL SECTIONS", "FLOOR PLANS", "UNIT FLOOR PLANS"]))]
        assert short(the_set(*rows, *extra)) == [], rows
        gone = rng.randrange(len(rows))
        left = the_set(*(r for i, r in enumerate(rows) if i != gone))
        # a framing plan is counted on the architect's plan of its floor: without that plan neither trade is whole
        assert short(left) == (["A", "S"] if rows[gone][0][0] == "A" else [rows[gone][0][0]]), (rows[gone], lines(left))


def test_no_step_names_a_sheet_without_a_word_of_why():
    for a, b in itertools.product(["LEVEL 3", "GROUND FLOOR", "2ND THRU 4TH FLOOR", "FLOOR"], ["PLAN", "PLAN (EVEN)", "PLAN AND NOTES", "PLANS", "PLAN - EAST"]):
        for _n, (group, what) in said(the_set(("A-101", "1ST FLOOR PLAN"), ("A-102", f"{a} {b}"))).items():
            assert group == "used" or (what and not re.search(r"\[|none is picked", what, re.I)), (a, b, what)
