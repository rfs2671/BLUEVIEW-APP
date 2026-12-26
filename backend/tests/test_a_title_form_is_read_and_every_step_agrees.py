"""The forms a title takes in a set nobody has seen: read when the grammar allows, asked about with the true reason when it does
not; and what the ledger says of a sheet is what the counting steps do with it. Invented titles only."""
import asyncio
import itertools
import random
from unittest.mock import patch

import pytest

from lib import plan_derive as D
from lib import plan_empty as EMPTY
from lib import plan_model3d as M3
from lib import plan_plumbing_fixtures as PF
from lib import plan_set_health as H
from lib import plan_set_questions as Q
from lib import plan_sheet_kind as K
from lib import plan_sheet_ledger as L
from lib import plan_sheet_roles as R
from lib import plan_stacks as ST
from lib import plan_structural as S
from lib import plan_takeoff_plain as PL
from lib import plan_takeoff_trades as TT
from lib import plan_title_floors as TF
from lib import plan_walls as W
from tests.async_fake_mongo import AsyncFakeDB
from tests.test_one_grammar_for_a_title import FRAMES, WHOLE, lines, said, sheet, short, the_set

TRADE = {"A": "PLAN", "S": "FRAMING PLAN", "M": "HVAC PLAN", "P": "PLUMBING PLAN"}
ORD = {1: "1ST", 2: "2ND", 3: "3RD"}


def nth(n):
    return ORD.get(n, f"{n}TH")


def readers(title):
    """The floors each reader of a title says it names (walls and stacks read one floor or none)."""
    one = [x[6:] if x and x.startswith("FLOOR_") else x for x in (W.floor_of(title), S.title_level(title))]
    return R.title_levels(title), PL.floor_keys(title), one


def rest(letter, but=()):
    """A whole set of one trade beside an architect's, without the floors in `but`."""
    return [(f"{letter}-10{i}", f"{nth(i)} FLOOR {TRADE[letter]}") for i in (1, 2, 3) if i not in but] + [(f"{letter}-104", f"ROOF {TRADE[letter]}")]


# ── titles: a floor after the word FLOOR, a plain number, two spellings ───

@pytest.mark.parametrize("title", [f"FLOOR 3 - FLOOR 6 {t}" for t in TRADE.values()] + [
    "FLOOR 3 - FLOOR 6 MECHANICAL PLAN", "FLOOR 3 TO FLOOR 6 DUCTWORK PLAN", "FLOOR 3 THRU FLOOR 6 SANITARY PLAN",
    "3RD UNTIL 6TH FLOOR HVAC PLAN", "3RD UP TO 6TH FLOOR HVAC PLAN"])
def test_a_range_of_floors_is_every_floor_whatever_trade_follows(title):
    levels, keys, one = readers(title)
    assert levels == keys == ["3", "4", "5", "6"] and one == [None, None]


@pytest.mark.parametrize("title", ["{} UP TO 5TH FLOOR", "UNTIL 5TH FLOOR {}", "THRU 5TH FLOOR {}", "THROUGH 5TH FLOOR {}", "{} DOWN TO 5TH FLOOR"])
@pytest.mark.parametrize("trade", TRADE.values())
def test_a_range_with_no_first_floor_is_never_the_plan_of_its_last(title, trade):
    from lib import plan_floor_phrase as P
    got = P.read(title.format(trade))
    assert got.numbers is None and got.why


@pytest.mark.parametrize("form", ["{n} FLOOR", "FLOOR {w}", "FLOOR NO. {n}", "FLOOR: {n}", "FLOOR #{n}", "{n}'{s} FLOOR", "{o} ({W}) FLOOR", "{W} ({o}) FLOOR",
                                  "{o}-FLOOR", "2) {o} FLOOR", "1. {W} FLOOR"])
@pytest.mark.parametrize("n,word,said_as", [(1, "ONE", "FIRST"), (2, "TWO", "SECOND"), (3, "THREE", "THIRD")])
@pytest.mark.parametrize("trade", TRADE.values())
def test_every_way_to_write_one_floor(form, n, word, said_as, trade):
    title = form.format(n=n, w=word, W=said_as, o=nth(n), s=nth(n)[-2:]) + " " + trade
    assert readers(title) == ([str(n)], [str(n)], [str(n), str(n)]), title


@pytest.mark.parametrize("title,floor", [("LOBBY LEVEL (1ST FLOOR) PLAN", "1"), ("STREET LEVEL 1ST FLOOR PLAN", "1"), ("1ST FLOOR PLAN 1 OF 1", "1"),
                                         ("TOWNHOUSE 3 - 4TH FLOOR PLAN", "4"), ("2ND FLOOR PLAN - TWO UNITS", "2"), ("2ND FLOOR PLAN - 2,500 SF", "2"),
                                         ("2ND FLOOR PLAN - 50%", "2"), ("2ND FLOOR PLAN - SCALE 1:50", "2"), ("2ND FLOOR PLAN - NFPA 13R", "2"), ("2ND FLOOR PLAN - PAA 1", "2"),
                                         ("SITE 2 - 1ST FLOOR PLAN", "1")])
def test_a_number_that_is_no_floor_hides_none(title, floor):
    assert R.title_levels(title) == [floor] and said(the_set(("A-101", title)))["A-101"] == ("used", "the floor plan")


@pytest.mark.parametrize("title", ["2 FLOOR PLANS", "2F PLAN", "2FL PLAN", "2/F PLAN", "2D FLOOR PLAN", "2. FLOOR PLAN", "FLOOR PLANS - 1, 2 & ROOF",
                                   "FLOOR PLANS - CELLAR, 1, 2, 3 & ROOF"])
def test_a_number_that_may_be_a_floor_or_a_count_is_asked(title):
    pages = the_set(("A-101", title))
    assert R.title_levels(title) == [] and "nothing says whether" in said(pages)["A-101"][1]
    assert short(pages) == ["A"]


def test_controls_a_count_of_floors_and_a_clean_list():
    assert R.title_levels("FLOORS 1, 2 & ROOF PLANS") == ["1", "2", "roof"]
    assert R.title_levels("NEW 4 FLOOR BUILDING - ROOF PLAN") == ["roof"]
    assert R.title_levels("1. MECHANICAL 34TH FLOOR PLAN") == ["34"]


def test_the_main_level_and_the_second_floor_do_not_agree():
    assert R.title_levels("MAIN LEVEL 2ND FLOOR PLAN") == [] and "do not agree" in TF.floor_reason("MAIN LEVEL 2ND FLOOR PLAN")


# ── titles: more floors than are named ────────────────────────────────────

MORE = ["TYPICAL FLOOR {t} (2ND FLOOR UP)", "2ND FLOOR {t} (TYP. UPPER FLOORS)", "2ND FLOOR {t} (TYP. FOR ALL)", "TYPICAL FLOOR {t} STARTING AT 2ND FLOOR",
        "2ND FLOOR {t} + 3 MORE", "2ND FLOOR {t} THRU TOP", "TYPICAL FLOOR {t} (2ND FLOOR +)", "2ND FLOOR {t} (REPEATS 4 TIMES)"]


@pytest.mark.parametrize("form,letter", itertools.product(MORE, "AM"))
def test_a_title_that_says_more_floors_is_asked_and_the_total_is_at_least(form, letter):
    title = form.format(t=TRADE[letter])
    pages = the_set(*(WHOLE if letter == "M" else ()), *[r for r in rest(letter) if r[0][-1] in "14"], (f"{letter}-102", title))
    assert R.title_levels(title) == [], title
    assert "its title says" in said(pages)[f"{letter}-102"][1] and letter in short(pages)


@pytest.mark.parametrize("title", ["2ND FLOOR TYPICAL PLAN", "TYPICAL (2ND) FLOOR PLAN", "2ND FLOOR PLAN TO TOP OF SLAB"])
def test_a_typical_word_alone_adds_no_floor(title):
    assert R.title_levels(title) == ["2"] and said(the_set(("A-102", title)))["A-102"][0] == "used"


# ── titles: what the job is, and what the plan is for ─────────────────────

@pytest.mark.parametrize("title", ["1ST FLOOR PLAN - KITCHEN & BATHROOM RENOVATION", "KITCHEN & BATHROOM RENOVATION - 1ST FLOOR PLAN",
                                   "1ST FLOOR PLAN KITCHEN RENOVATION", "1ST FLOOR PLAN - MIXED OCCUPANCY", "1ST FLOOR PLAN - R-2 OCCUPANCY",
                                   "1ST FLOOR PLAN - OCCUPANCY GROUP B", "1ST FLOOR PLAN - USE GROUP R-2",
                                   "USE GROUP R-2 1ST FLOOR PLAN", "1ST FLOOR PLAN (SMOKE DETECTORS)"])
def test_a_word_of_the_job_sets_no_floor_plan_aside(title):
    pages = the_set(("A-101", title), ("A-102", "2ND FLOOR PLAN"), ("A-103", "ROOF PLAN"))
    assert said(pages)["A-101"] == ("used", "the floor plan") and lines(pages) == []


@pytest.mark.parametrize("title,why", [("FURNITURE - 2ND FLOOR PLAN", "furniture"), ("2ND FLOOR PLAN - FINISHES", "finish")])
def test_a_purpose_beside_a_clean_floor_plan_is_named_until_that_floor_has_its_plan(title, why):
    alone = the_set(("A-101", "1ST FLOOR PLAN"), ("A-110", title), ("A-104", "ROOF PLAN"))
    assert said(alone)["A-110"][0] == "named" and why in said(alone)["A-110"][1] and short(alone) == ["A"]
    both = the_set(*WHOLE, ("A-110", title))
    assert said(both)["A-110"][0] == "aside" and why in said(both)["A-110"][1] and lines(both) == []      # and the reason stays the real one


def test_a_very_long_title_is_judged_quickly():
    import time
    t = time.time()
    for x in ("1ST FLOOR PLAN - " + "KITCHEN & " * 4000, "KITCHEN " * 5000 + "- 1ST FLOOR PLAN", "PLAN " * 5000):
        TF.readable(x), TF._part_of(x)
    assert time.time() - t < 5


# ── titles: part of a floor, one list for every trade ─────────────────────

PART = ["PART 2ND FLOOR {t}", "2ND FLOOR {t} - NORTH EAST QUAD", "2ND FLOOR {t} - SOUTH OF LINE 5", "2ND FLOOR {t} - FRONT", "2ND FLOOR {t} - REAR",
        "2ND FLOOR {t} - LEFT", "2ND FLOOR {t} - SIDE A", "2ND FLOOR {t} - LOBBY ONLY", "2ND FLOOR LOBBY {t}", "2ND FLOOR KITCHEN {t}",
        "2ND FLOOR {t} - LOBBY", "2ND FLOOR {t} - STAIR A", "2ND FLOOR {t} - ROOM 204", "2ND FLOOR {t} - CORE", "2ND FLOOR {t} - CLUSTER B",
        "2ND FLOOR {t} - CENTRAL", "2ND FLOOR LAUNDRY {t}", "2ND FLOOR {t} - TENANT SPACE", "2ND FLOOR MECHANICAL ROOM {t}", "2ND FLOOR TERRACE {t}"]


@pytest.mark.parametrize("form,letter", itertools.product(PART, "AMPS"))
def test_a_part_is_refused_whole_in_every_trade(form, letter):
    title = form.format(t=TRADE[letter])
    p = sheet(f"{letter}-102", title)
    pages = the_set(*(WHOLE if letter != "A" else ()), *rest(letter, but=(2,)), p)
    assert K.part_why(p), title
    group, what = said(pages)[f"{letter}-102"]
    # an enlarged kitchen plan is that room's own drawing: set aside, and the floor it leaves without a plan is said
    assert (group == "named" and "it shows only part of its floor" in what) or ("KITCHEN" in title and "room" in what), (title, what)
    assert letter in short(pages), (title, what)
    pr = D.pair_plan_sheets(pages)
    got = [q["sheet_number"] for pair in pr["pairs"] for q in pair] + [q["sheet_number"] for k in ("arch_only", "unpaired_mech") for q in pr.get(k) or []]
    assert f"{letter}-102" not in got and f"{letter}-102" not in [x["s"]["sheet_number"] for x in S.pairing_of(pages)["pairs"]]
    assert PF.sheet_kind(p) != "plan"


@pytest.mark.parametrize("title", ["2ND FLOOR PLAN - FOR REFERENCE ONLY", "2ND FLOOR CORE & SHELL PLAN", "2ND FLOOR PLAN & TERRACE", "2ND FLOOR PLAN - OAK TERRACE",
                                   "2ND FLOOR PLAN - LOBBY & STORES", "2ND FLOOR MECHANICAL PLAN"])
def test_what_only_looks_like_a_part_is_whole(title):
    assert K.part_why(sheet("A-102", title)) is None


# ── titles: sheets counted n OF m, a foundation, a ceiling's framing, small roofs ──

def test_sheets_counted_n_of_m_each_with_a_floor_of_its_own():
    names = [t for _n, t in WHOLE]
    pages = the_set(*[(f"A-10{i}", f"{t} ({i} OF 9)") for i, t in enumerate(names, 1)])
    assert {g for g, _w in said(pages).values()} == {"used"} and short(pages) == []
    halves = the_set(("A-101", "1ST FLOOR PLAN (1 OF 2)"), ("A-102", "1ST FLOOR PLAN (2 OF 2)"))
    assert {g for g, _w in said(halves).values()} == {"named"}
    lone = the_set(("A-101", "1ST FLOOR PLAN (1 OF 2)"), ("M-101", "1ST FLOOR HVAC PLAN (2 OF 2)"))
    assert {g for g, _w in said(lone).values()} == {"named"}      # a count without the word SHEET is of one trade's sheets


@pytest.mark.parametrize("title", ["FOUNDATION PLAN AND 1ST FLOOR PLAN", "FOUNDATION & CELLAR PLAN"])
def test_an_architects_foundation_and_floor_makes_no_structural_set(title):
    pages = the_set(("A-101", title), ("A-102", "2ND FLOOR PLAN"), ("A-103", "ROOF PLAN"))
    assert said(pages)["A-101"][0] == "named" and len(lines(pages)) == 1 and "structural" not in lines(pages)[0].lower() and short(pages) == ["A"]
    assert said(the_set(*WHOLE, *FRAMES, ("S-100", "FOUNDATION PLAN")))["S-100"][0] == "aside"


def test_the_framing_of_a_ceiling_is_no_ceiling_plan():
    pages = the_set(*WHOLE, *FRAMES, ("S-110", "1ST FLOOR CEILING FRAMING PLAN"))
    group, what = said(pages)["S-110"]
    assert group == "named" and "frames the ceiling" in what and "S-110" not in [p["s"]["sheet_number"] for p in S.pairing_of(pages)["pairs"]]


@pytest.mark.parametrize("roof", ["CANOPY", "PORCH", "GARAGE", "EMR"])
def test_a_small_roof_is_not_the_buildings_roof(roof):
    assert R.title_levels(f"{roof} ROOF PLAN") == [] and f"{roof.lower()} roof" in TF.floor_reason(f"{roof} ROOF PLAN")
    assert not [i for i in H.title_items(the_set(*WHOLE, ("A-110", f"{roof} ROOF PLAN"), *rest("M"))) if i["subject"].startswith("gap")]


def test_no_reason_carries_the_programs_working():
    for t in ("2ND FLOOR STAIR AND ELEVATOR PLAN", "1ST FLOOR & CELLAR STRUCTURAL PLAN - OPTION 1"):
        for i in H.title_items(the_set(*WHOLE, *FRAMES, ("A-110", t), ("S-110", t))):
            assert "not shown to be a plan of the whole floor (" not in i["detail"], i["detail"]


# ── sets: the two plumbing steps ──────────────────────────────────────────

def plumb(*titles, prefix="P"):
    return the_set(*WHOLE, *[(f"{prefix}-10{i}", t) for i, t in enumerate(titles, 1)])


@pytest.mark.parametrize("prefix", ["P", "PL"])
@pytest.mark.parametrize("forms", [["PLUMBING 1ST FLOOR", "PLUMBING 2ND FLOOR", "PLUMBING 3RD FLOOR", "PLUMBING ROOF"],
                                   ["1ST FLOOR PLUMBING PLAN & DETAILS", "2ND FLOOR PLUMBING PLAN & SECTIONS", "3RD FLOOR PLUMBING PLAN", "ROOF PLUMBING PLAN"],
                                   ["1ST FLOOR SANITARY PLAN", "2ND FLOOR SANITARY PLAN", "3RD FLOOR SANITARY PLAN", "ROOF SANITARY PLAN"]])
def test_a_plumbing_plan_said_to_be_used_is_read_by_both_steps(forms, prefix):
    pages = plumb(*forms, prefix=prefix)
    ps = [p for p in pages if p["sheet_number"].startswith(prefix)]
    assert {said(pages)[p["sheet_number"]] for p in ps} == {("used", "the plumbing plan")} and short(pages) == []
    assert [PF.sheet_kind(p) for p in ps] == ["plan"] * 4 and all(map(ST.is_plan, ps))


def test_a_plan_one_step_leaves_out_says_which_quantity():
    pages = the_set(*WHOLE, *rest("P", but=(2,)), ("A-402", "2ND FLOOR PLUMBING PLAN"))
    e = next(e for e in L.ledger(pages) if e["page"]["sheet_number"] == "A-402")
    assert (e["group"], e["what"]) == ("used", "the plumbing plan, but its pipe stacks are not counted") and "P" in short(pages)


def test_the_ledger_and_the_steps_agree_over_invented_plumbing_titles():
    rng = random.Random(3)
    kinds = ["PLUMBING PLAN", "SANITARY PLAN", "PLUMBING PLAN & DETAILS", "PLUMBING PLAN - NORTH", "PLUMBING RISER PLAN", "PLUMBING DETAILS", "PLUMBING LEGEND"]
    for _ in range(150):
        rows = [(f"{rng.choice(['P', 'PL', 'A'])}-{20 + i}{i}", f"{nth(rng.randint(1, 4))} FLOOR {rng.choice(kinds)}") for i in range(5)]
        pages = the_set(*WHOLE, *rows)
        fixtures = {p["page_id"] for p in pages if PF.sheet_kind(p) == "plan"}
        stacks = {p["page_id"] for p in ST.plumbing_per_track([("filed", pages)])["filed"] if ST.is_plan(p)}
        for e in L.ledger(pages):
            if e["what"].startswith("the plumbing plan"):
                assert (e["key"] in fixtures and e["key"] in stacks) == (e["what"] == "the plumbing plan"), (e["name"], e["what"], rows)
                assert e["key"] in fixtures | stacks


def test_a_plumbing_plan_with_no_floor_in_its_title_is_read_by_its_drawings():
    pages = the_set(*WHOLE, ("P-101", "PLUMBING PLAN"))
    e = next(e for e in L.ledger(pages) if e["page"]["sheet_number"] == "P-101")
    assert e["group"] == "used" and e["step"] == "by_drawing" and short(pages) == ["P"]      # its pipes are not


def test_plumbing_plans_in_a_second_set_only_are_read_for_it():
    a, b = the_set(*WHOLE), the_set(*WHOLE, *rest("P"))
    own = ST.plumbing_per_track([("filed", a), ("post_co", b)])
    assert own["filed"] == [] and [p["sheet_number"] for p in own["post_co"]] == ["P-101", "P-102", "P-103", "P-104"]
    both = ST.plumbing_per_track([("filed", b), ("post_co", a)])
    assert both["post_co"] == both["filed"] and len(both["filed"]) == 4         # a set without its own is read with the filed set's


def test_the_fixtures_step_takes_no_part_and_opens_no_part():
    opened = []

    def open_page(p):
        opened.append(p["sheet_number"])
        raise RuntimeError("no drawing in this test")
    PF.run_plumbing([("filed", the_set(*WHOLE, *rest("P", but=(2,)), ("P-102", "2ND FLOOR PLUMBING PLAN - NORTH")))], open_page)
    assert "P-102" not in opened and "P-101" in opened


# ── sets: floors other trades prove, second series, one number twice, an answer ──

@pytest.mark.parametrize("kind", ["FIRE ALARM", "POWER", "LIGHTING"])
def test_a_floor_only_another_trade_draws_makes_the_totals_at_least(kind):
    pages = the_set(*WHOLE, *rest("M"), ("E-100", f"CELLAR {kind} PLAN"))
    assert short(pages) == ["A", "M"]
    said_ = [x for x in lines(pages) if "cellar" in x]
    assert said_ and not any("E-100" in x for x in lines(pages))
    assert short(the_set(*WHOLE, *rest("M"), ("E-101", f"1ST FLOOR {kind} PLAN"))) == []


@pytest.mark.parametrize("title", ["CELLAR EGRESS PLAN", "CELLAR REFLECTED CEILING PLAN", "CELLAR FINISH PLAN", "CELLAR DEMOLITION PLAN"])
def test_a_plan_for_another_purpose_proves_no_floor(title):
    assert not [i for i in H.title_items(the_set(*WHOLE, ("A-201", title))) if i["subject"].startswith("gap")]


def numbered(*rows):
    """A set whose numbers carry a revision (A-101.00), which the pairing of plans goes by."""
    return the_set(*[(n + ".00", t) for n, t in rows])


def test_two_mechanical_sheets_with_one_number_leave_the_floor_plan_read():
    pages = numbered(*WHOLE, *rest("M"), ("M-102", "2ND FLOOR HVAC PLAN (REVISED)"))
    got = D.pair_plan_sheets(pages)
    assert "A-102.00" in [p["sheet_number"] for p in got["arch_only"]] and said(pages)["A-102.00"] == ("used", "the floor plan")
    assert short(pages) == ["M"]


def test_a_second_mechanical_series_is_one_plain_line():
    n = [f"{nth(i)} FLOOR" for i in range(1, 9)] + ["ROOF"]
    pages = numbered(*[(f"A-{101 + i}", f"{f} PLAN") for i, f in enumerate(n)], *[(f"M-{101 + i}", f"{f} DUCTWORK PLAN") for i, f in enumerate(n)],
                     *[(f"M-{201 + i}", f"{f} PIPING PLAN") for i, f in enumerate(n)])
    said_ = H.grouped(H.unread_list(H.title_items(pages)))
    assert len(said_) == 1 and "9 sheets" in said_[0]["why"] and "numbered another way" in said_[0]["why"], [x["why"] for x in said_]


def test_an_office_answer_of_include_is_not_asked_again():
    pages = numbered(*WHOLE, *rest("M")) + the_set(*[(f"A.1.{i}", t) for i, (_n, t) in enumerate(WHOLE, 1)])
    refused = [(p, w) for p, w, role in D.pair_plan_sheets(pages)["refused"] if role == D.ROLE_ARCHITECTURAL]
    asked = Q.detect("p", "filed", refused)
    assert asked and lines(pages)
    inn = Q.included(pages, [dict(q, answer=Q.INCLUDE) for q in asked])
    assert len(inn) == 4 and not Q.included(pages, [dict(q, answer="exclude") for q in asked])
    assert H.title_items(pages, None, (), (), inn) == []


def test_a_page_mark_is_no_sheets_name():
    pages = [sheet("3", "SHED LAYOUT"), sheet("1 OF 3", "SHED LAYOUT 2")]
    assert [e["name"] for e in L.ledger(pages)] == [f"SET.pdf p{p['page_number']} ({p['sheet_number']})" for p in pages]


def test_a_title_read_two_ways_that_both_set_it_aside_is_no_question():
    both = sheet("A-501", None, title_read={"status": "conflict", "sources": {"title_block": "WALL DETAILS", "drawing_list": "DETAILS AND SECTIONS"}})
    one = sheet("A-502", None, title_read={"status": "conflict", "sources": {"title_block": "WALL DETAILS", "drawing_list": "2ND FLOOR PLAN"}})
    got = said(the_set(*WHOLE, both, one))
    assert got["A-501"] == ("aside", "a detail sheet") and got["A-502"][0] == "named"


@pytest.mark.parametrize("title,why", [("SECTION 504 UNIT TABLE", "a table"), ("FINISHES SCHEDULE", "a schedule sheet"), ("ADA DETAILS", "a detail sheet")])
def test_a_document_goes_aside_as_what_it_is(title, why):
    assert said(the_set(*WHOLE, ("A-600", title)))["A-600"] == ("aside", why)


# ── the real sets: the bulkhead and its top, an empty reading, a page added later ──

@pytest.mark.parametrize("a,s", [("T.O. BULKHEAD PLAN", "BULKHEAD FRAMING PLAN"), ("BULKHEAD PLAN", "T.O. BULKHEAD FRAMING PLAN")])
def test_the_bulkhead_and_its_top_are_one_place_when_a_set_draws_one_of_them(a, s):
    pages = the_set(*WHOLE, *FRAMES, ("A-105", a), ("S-105", s))
    assert ("S-105", "A-105") in [(p["s"]["sheet_number"], p["a"]["sheet_number"]) for p in S.pairing_of(pages)["pairs"]] and short(pages) == []


def test_the_bulkhead_and_its_top_stay_two_places_when_a_set_draws_both():
    pages = the_set(*WHOLE, *FRAMES, ("A-105", "BULKHEAD PLAN"), ("A-106", "T.O. BULKHEAD PLAN"), ("S-105", "BULKHEAD FRAMING PLAN"),
                    ("S-106", "T.O. BULKHEAD FRAMING PLAN"))
    got = {p["s"]["sheet_number"]: p["a"]["sheet_number"] for p in S.pairing_of(pages)["pairs"]}
    assert got["S-105"] == "A-105" and got["S-106"] == "A-106"


def test_a_wall_on_the_bulkheads_top_plan_stands_on_the_bulkhead():
    top = "T.O. BULKHEAD PLAN"
    assert W.floor_of(top) == "BULKHEAD" and W.floor_of("ROOF & T.O. BULKHEAD PLAN") == "ROOF"
    assert W.floor_of(top, ["ROOF PLAN", top]) == "BULKHEAD" and W.floor_of(top, ["BULKHEAD PLAN", top]) is None
    wall = W.wall_rows({"refusal": "no layer"}, {"sheet_title": top}, beside=["BULKHEAD PLAN"])[0]
    assert wall["payload"]["floor"] is None and M3._own_level_of(dict(wall, record_type="wall")) is None
    assert M3._own_level_of({"record_type": "wall", "sheet_title": top, "payload": {}}) == "BULKHEAD"


def test_an_empty_answer_counts_only_that_trades_sheets_and_says_when_nobody_looked():
    pages = the_set(*WHOLE, ("SD-005", "1ST FLOOR SITE CONNECTION PLAN"), ("SP-101", "1ST FLOOR SPRINKLER PLAN"), ("1 OF 3", "MECHANICAL FORM"))
    why = EMPTY.why_by_trade(pages)
    assert "SD-005" not in why["Structure"] and "SP-101" not in why["Structure"] and "1 OF 3" not in why["Equipment"]
    assert set(EMPTY.why_by_trade(pages, (), False).values()) == {"the drawings have not been read for it yet"}


def test_a_hold_down_line_names_the_sheet_its_words_were_read_from():
    base = {"record_type": "structure", "track": "filed", "tag": "SW1", "placement": "placed", "registration": {"usable": True, "anchors": 99, "anchor_fraction": 0.9, "margin": 9.0},
            "s_sheet": {"sheet_number": "S-101", "sheet_title": "1ST FLOOR FRAMING PLAN"}, "a_sheet": {"sheet_number": "A-101"}}
    rows = [dict(base, element="shear_wall", attrs={"length_in": 96, "schedule": {"a": 1}}),
            dict(base, element="hold_down", attrs={"spec": [{"text": "HD", "detail": "3", "sheet": "S-501"}]})]
    text = " ".join(map(str, TT.structure_lines(rows, {})))
    assert "as S-501 3 says" in text and "check the set's hold-down detail" not in text


def _server_db():
    import server
    db = AsyncFakeDB()
    return server, db


def _m106_pages():
    return [{"_id": "a", "file_id": "f", "page_number": 1, "sheet_number": "M-105", "file_name": "ME.pdf"},
            {"_id": "b", "file_id": "f", "page_number": 2, "sheet_number": "M-106", "file_name": "ME.pdf"}]


@pytest.mark.parametrize("stored", ["the pass's own list", "only its rows"])
def test_a_page_added_to_a_set_after_the_pass_is_not_a_symbol_not_found(stored):
    server, db = _server_db()
    ps = _m106_pages()
    tracks = [("filed", ps), ("post_co", ps)]
    if stored == "only its rows":
        db[server.PLAN_RECORDS].docs.extend({"project_id": "p", "record_type": "glyph", "sheet_number": n, "page_id": i, "payload": {"track": t}}
                                            for i, n, t in (("a", "M-105", "filed"), ("a", "M-105", "post_co"), ("b", "M-106", "filed")))
    else:       # a re-index gave the pages new ids since: the list keeps file and page
        db[server.GLYPH_PASS_RUNS].docs.append({"project_id": "p", "result": "ok", "pages_read": {"filed": ["f:1", "f:2"], "post_co": ["f:1"]}})
    with patch.object(server, "db", db):
        late = asyncio.run(server._pages_added_since_the_pass("p", tracks))
    assert late == {"post_co": {"b": "M-106"}}
    items = H.later_items(ps, late)
    assert [i["detail"] for i in items] == ["M-106: not read for this drawing set yet"] and items[0]["track"] == "post_co"
    assert H.unread_list(items)[0]["quantity"] is True        # what is on it is in no number of that set yet


def test_a_sheet_every_set_was_read_for_is_never_called_unread():
    server, db = _server_db()
    ps = _m106_pages()
    db[server.PLAN_RECORDS].docs.extend({"project_id": "p", "record_type": "glyph", "sheet_number": "M-106", "page_id": "b", "payload": {"track": t}}
                                        for t in ("filed", "post_co"))
    with patch.object(server, "db", db):
        assert asyncio.run(server._pages_added_since_the_pass("p", [("filed", ps), ("post_co", ps)])) == {}
