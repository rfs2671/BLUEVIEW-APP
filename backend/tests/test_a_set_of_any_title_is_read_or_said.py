"""The second round on the one grammar of titles and the ledger of sheets: a floor that is only mentioned is asked about, a plan
of part of a floor is never the floor's in any pairing, a framing plan the structure step refuses is named, and a total is "at
least" for exactly the trades that may miss something. Invented titles, sheets and numbers only."""
import itertools
import random

import pytest

from lib import plan_floor_phrase as FP
from lib import plan_set_health as H
from lib import plan_sheet_ledger as L
from lib import plan_sheet_roles as R
from lib import plan_stacks as ST
from lib import plan_structural as S
from lib import plan_takeoff_plain as PL
from lib import plan_title_floors as TF

DISC = {"A": "AR", "S": "ST", "P": "PL", "M": "ME"}
KW = {"A": "PLAN", "S": "FRAMING PLAN", "M": "MECHANICAL PLAN", "P": "PLUMBING PLAN"}
FLOORS = ("1ST FLOOR", "2ND FLOOR", "3RD FLOOR", "ROOF")


def sheet(num, title, n=[0], **more):
    n[0] += 1
    return {"page_id": f"q{n[0]}", "file_id": "f", "file_name": "SET.pdf", "page_number": n[0], "sheet_number": num, "sheet_title": title,
            "index_state": "read", "discipline": DISC.get(str(num)[:1], ""),
            "title_read": {"status": "single" if title else "missing", "sources": {"title_block": title} if title else {}}, **more}


def the_set(trades="AS", floors=FLOORS, first=101, but=None):
    """Every trade draws every floor. `but` {sheet number: its title instead, None: no such sheet}."""
    out = []
    for t in trades:
        for i, f in enumerate(floors):
            num = f"{t}-{first + i}"
            title = (but or {}).get(num, f"{f} {KW[t]}")
            if title is not None:
                out.append(sheet(num, title))
    return out


def said(pages):
    return {e["name"]: (e["group"], e["what"]) for e in L.ledger(pages)}


def short(pages):
    return "".join(sorted({t for i in H.title_items(pages) if i["can_hold"] for t in i["trades"]}))


def lines(pages):
    return [u["why"] for u in H.grouped(H.unread_list(H.title_items(pages)))]


# ── a floor that is only mentioned, or has no number, is asked ────────────

ASKED = """GROUND THRU 5TH FLOOR PLAN|LOBBY & 2ND FLOOR PLAN|MAIN & 2ND FLOOR PLAN|2ND THRU TOP FLOOR PLAN|3RD FLOOR AND ABOVE HVAC PLAN
3RD FLOOR AND BELOW HVAC PLAN|4TH FLOOR AND REMAINING FLOORS PLAN|4TH FLOOR PLAN - TYPICAL ALL FLOORS
4TH FLOOR PLAN - TYPICAL ALL RESIDENTIAL FLOORS|EACH 2ND FLOOR PLAN|EVERY SECOND FLOOR PLAN|PIPING BELOW 1ST FLOOR PLUMBING PLAN
STEEL OVER 2ND FLOOR FRAMING PLAN|2ND FLOOR PLAN W/ 3RD FLOOR BEAMS SHOWN DASHED|5TH FLOOR FRAMING PLAN REPLACES 8TH FLOOR PLAN
3RD FLOOR COOLING PLAN SERVING 4TH FLOOR|2ND FLOOR FRAMING PLAN & 3RD FLOOR SLAB OPENINGS|2ND FLOOR PLAN & 3RD FLOOR STAIR PLAN
2ND FLOOR PLAN & 3RD FLOOR CEILING PLAN|2ND FLOOR PLAN & 3RD FLOOR PART PLAN|ROOF HVAC PLAN & 7TH FLR MECHANICAL ROOM
2ND THRU 6TH FLOOR, LESS 4TH FLOOR|2ND THRU 6TH FLOOR PLAN, 4TH FLOOR DIFFERS|2ND THRU 6TH FLOORS ALTERNATING"""


@pytest.mark.parametrize("title", [t for ln in ASKED.split("\n") for t in ln.split("|")])
def test_a_floor_that_is_mentioned_or_has_no_number_is_asked(title):
    assert R.title_levels(title) == [] and PL.floor_keys(title) == ["Other"]
    assert TF.floors_unread_why(title), title
    pages = the_set("A", but={"A-102": title})
    assert said(pages)["A-102"][0] == "named" and "A" in short(pages)


READ = {"P.S. 48 - 1ST FLOOR PLAN": ["1"], "4-STORY RESIDENTIAL BUILDING - 1ST FLOOR PLAN": ["1"], "DORMITORY 3 2ND FLOOR PLAN": ["2"],
        "1ST FLOOR PLAN - PRICING SET 2": ["1"], "2ND FLOOR PLAN (EL. 38.17')": ["2"], "1ST FLOOR FRAMING PLAN EL. 102.50": ["1"],
        "1ST FLOOR PLAN - 2 UNITS": ["1"], "GROUND / 1ST FLOOR PLAN": ["1"], "123 MAIN STREET, 2ND FLOOR PLAN": ["2"],
        "2ND FLOOR AND 3RD FLOOR HVAC": ["2", "3"], "ROOF PLAN & 7TH FLOOR PLAN": ["7", "roof"], "UNITS 2-5 FLOOR 03 PLAN": ["3"],
        "2ND FLOOR PLAN - BLOCK 1234 LOT 5": ["2"], "2ND FLOOR PLAN (3RD FLOOR BEAMS ABOVE)": ["2"]}


@pytest.mark.parametrize("title,floors", READ.items())
def test_a_settled_number_hides_no_floor(title, floors):
    assert R.title_levels(title) == floors and TF.coverage(title)[0] != "partial"


def test_property_a_second_floor_is_one_only_when_both_are_said_to_be_drawn():
    """Two floors in one title: both, when they are one list or each has its own plan; else none is read."""
    rng = random.Random(8)
    for _ in range(400):
        a, b = rng.sample(range(1, 12), 2)
        x, y = (f"{n}{ {1: 'ST', 2: 'ND', 3: 'RD'}.get(n, 'TH')} FLOOR" for n in (a, b))
        both = sorted((str(a), str(b)), key=int)
        for t in (f"{x} & {y} PLAN", f"{x} PLAN & {y} PLAN", f"{x} FRAMING PLAN AND {y} FRAMING PLAN"):
            assert R.title_levels(t) == both, t
        for t in (f"{x} PLAN {w} {y}" for w in ("REPLACES", "SERVING", "W/", "WITH", "SAME AS", "ZORBING", "UNDER")):
            assert R.title_levels(t) == [], t


@pytest.mark.parametrize("title,name", [("3RD FLOOR SETBACK ROOF FRAMING PLAN", "setback roof"), ("LOW ROOF @ 4TH FLOOR PLAN", "low roof"),
                                        ("4TH FLOOR LOWER ROOF PLAN", "low roof")])
def test_a_roof_over_part_of_a_floor_is_not_that_floor(title, name):
    assert R.title_levels(title) == [] and list(TF.unnumbered_floors(title)) == [name]
    t = "4TH FLOOR & SETBACK ROOF PLAN"          # a floor beside one is still read
    assert R.title_levels(t) == ["4"] and list(TF.unnumbered_floors(t)) == ["setback roof"] and FP._read(t).numbers == (4,)


# ── a plan of part of a floor, in every pairing ───────────────────────────

PARTS = ["N.E.", "SUITE 200", "SECTION A", "AREA 'C'", "POD 2", "GRID A-F", "COLUMN LINES 1-9", "(1 OF 2)", "SHEET 1 OF 2", "PHASE 2", "UNIT 2"]


@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("trade,first", [("A", 101), ("M", 101), ("M", 301), ("S", 101), ("P", 101)])
def test_a_plan_of_part_of_a_floor_is_refused_whole(part, trade, first):
    num = f"{trade}-{first + 1}"
    pages = the_set("A") + the_set(trade, first=first, but={num: f"2ND FLOOR {KW[trade]} - {part}"}) if trade != "A" else \
        the_set("A", but={num: f"2ND FLOOR PLAN - {part}"})
    group, what = said(pages)[num]
    assert group == "named" and short(pages) == trade, lines(pages)
    assert "part of its floor" in what or "phase 2 only" in what or "cannot be told" in what, what


@pytest.mark.parametrize("trade", "MSP")
def test_a_room_named_behind_a_trades_plan_makes_it_that_rooms(trade):
    num = f"{trade}-102"
    pages = the_set("A" + trade, but={num: f"2ND FLOOR {KW[trade]} - ELEVATOR LOBBY"})
    assert said(pages)[num][0] == "named" and short(pages) == trade


@pytest.mark.parametrize("title", ["2ND FLOOR PLAN - AMENITY AREAS", "2ND FLOOR PLAN - ZONE R6", "2ND FLOOR PLAN - 4 UNITS"])
def test_what_is_no_part_is_not_called_one(title):
    pages = the_set("AS", but={"A-102": title})
    assert said(pages)["A-102"][0] == "used" and short(pages) == ""


def test_a_count_of_the_whole_set_says_nothing_of_a_floor():
    pages = [dict(p, sheet_title=f"{p['sheet_title']} - SHEET {i + 1} OF 8") for i, p in enumerate(the_set("AS"))]
    assert {g for g, _w in said(pages).values()} == {"used"} and short(pages) == ""


# ── the structure step says which framing plans are counted ───────────────

def test_a_framing_plan_the_structure_step_refuses_is_named_and_shortens():
    pages = the_set("AS", but={"A-102": None})
    group, what = said(pages)["S-102"]
    assert group == "named" and "no architectural plan is titled for its floor alone" in what and "S" in short(pages)


def test_one_plan_titled_for_several_floors_carries_the_framing_of_each():
    """The typical floor ruling: an architectural plan titled for floors 2 to 4 is the plan of each floor its title names."""
    pages = the_set("AS", but={"A-102": "2ND THRU 4TH FLOOR PLAN"})
    assert said(pages)["S-102"] == ("used", "the framing plan")
    assert ("S-102", "A-102") in [(x["s"]["sheet_number"], x["a"]["sheet_number"]) for x in S.pairing_of(pages)["pairs"]]


def test_property_every_framing_plan_is_used_exactly_when_it_is_paired():
    rng = random.Random(4)
    for _ in range(80):
        nums = [f"{t}-{101 + i}" for t in "AS" for i in range(4)]
        words = ["2ND FLOOR PARTITION PLAN", "ZEBRA PLAN", "2ND-3RD FLOOR PLAN", None, "LEVEL 3 PLAN", "2ND FLOOR PLAN - NORTH"]
        pages = the_set("AS", but={n: rng.choice(words) for n in rng.sample(nums, 2)})
        paired = {x["s"]["sheet_number"] for x in S.pairing_of(pages)["pairs"]}
        frames = {e["name"]: e for e in L.ledger(pages) if e["name"].startswith("S") and e["what"].startswith("the framing plan")}
        assert set(frames) == paired
        if {p["sheet_number"] for p in pages if p["sheet_number"][0] == "S" and "FRAMING" in p["sheet_title"]} - paired:
            assert "S" in short(pages), lines(pages)


@pytest.mark.parametrize("title", ["2ND FLOOR PLAN - NEW BUILDING", "2ND FLOOR LAYOUT PLAN", "2ND FLOOR PARTITION PLAN", "2ND FLOOR GENERAL PLAN",
                                   "2ND FLOOR DIMENSION PLAN", "2ND FLOOR PLAN - ISSUED FOR PERMIT", "2ND FLOOR PLAN - BLOCK 1234 LOT 5"])
def test_an_architects_plan_worded_another_way_still_carries_its_framing(title):
    pages = the_set("AS", but={"A-102": title})
    assert [x["s"]["sheet_number"] for x in S.pairing_of(pages)["pairs"]] == ["S-101", "S-102", "S-103", "S-104"]
    assert short(pages) == "", lines(pages)


def test_a_foundation_plan_is_set_aside_and_shortens_nothing():
    pages = the_set("AS", but={"S-101": "FOUNDATION PLAN"})
    group, what = said(pages)["S-101"]
    assert group == "aside" and "foundation" in what and "not counted" in what and short(pages) == ""


@pytest.mark.parametrize("trade", "SP")
def test_the_lowest_level_under_two_names_is_one_place(trade):
    pages = the_set("A", ("CELLAR",) + FLOORS) + the_set(trade, ("BASEMENT",) + FLOORS)
    assert said(pages)[f"{trade}-101"][0] == "used"
    got = S.pairing_of(pages)["pairs"] if trade == "S" else ST.pair_by_title_level([p for p in pages if p["sheet_number"][0] == "P"],
                                                                                 [p for p in pages if p["sheet_number"][0] == "A"])["pairs"]
    assert len(got) == 5


def test_a_bulkhead_and_its_own_roof_are_two_levels():
    pages = the_set("AS", FLOORS + ("BULKHEAD", "BULKHEAD ROOF"))
    assert R.title_levels("BULKHEAD ROOF PLAN") == ["bulkhead_top"] and short(pages) == "" and lines(pages) == []


def test_the_roof_and_the_top_of_the_bulkhead_leave_no_bulkhead_out():
    pages = the_set("A", FLOORS + ("TOP OF BULKHEAD",)) + the_set("S")
    assert "A" not in short(pages + [sheet("S-105", "BULKHEAD FRAMING PLAN")]), lines(pages)


def test_any_bulkhead_proves_a_roof():
    pages = the_set("AS", FLOORS[:3] + ("BULKHEAD ROOF",))
    assert short(pages) == "AS" and any("for the roof" in x for x in lines(pages))


# ── a typical floor that is not said ──────────────────────────────────────

@pytest.mark.parametrize("trade", "AMSP")
def test_a_typical_floor_of_no_named_floors_shortens_its_trade(trade):
    num = f"{trade}-203" if trade == "M" else f"{trade}-103"
    pages = the_set("A") + the_set("M", first=201) if trade == "M" else the_set("A" if trade == "A" else "A" + trade)
    pages = [dict(p, sheet_title=f"TYPICAL FLOOR {KW[trade]}", title_read={}) if p["sheet_number"] == num else p for p in pages]
    group, what = said(pages)[num]
    assert group == "named" and "names no floor" in what and trade in short(pages)


def test_a_typical_floor_paired_by_number_is_counted_once_and_says_so():
    pages = [dict(p, sheet_number=p["sheet_number"] + ".00") for p in the_set("AM", but={"A-103": "TYPICAL FLOOR PLAN", "M-103": "TYPICAL FLOOR MECHANICAL PLAN"})]
    for num in ("A-103.00", "M-103.00"):
        group, what = said(pages)[num]
        assert group == "used" and "counted once" in what
    assert short(pages) == "AM" and not any("Not used" in x for x in lines(pages))


def test_a_plan_kept_by_its_number_says_which_floor_cannot_be_told():
    pages = [dict(p, sheet_number=p["sheet_number"] + ".00") for p in the_set("AM", but={"M-103": "3RD FLOOR AND ABOVE HVAC PLAN"})]
    group, what = said(pages)["M-103.00"]
    assert group == "used" and "which floor it shows cannot be told" in what and "ABOVE" in what
    assert "M" in short(pages) and not any("Not used" in x for x in lines(pages))


def test_an_untitled_sheet_between_two_floor_plans_shortens_and_one_after_them_does_not():
    pages = the_set("A", ("1ST FLOOR", "2ND FLOOR", "ROOF", "BULKHEAD"), but={"A-103": None, "A-104": "ROOF PLAN"}) + [sheet("A-103", None)]
    assert short(pages) == "A", lines(pages)                # no other sheet says there is a 3rd floor
    assert short(the_set("AS") + [sheet("A-109", None)]) == ""


# ── what shortens nothing ─────────────────────────────────────────────────

@pytest.mark.parametrize("num,title", [("M-201", "BOILER ROOM PLAN"), ("P-201", "WATER METER ROOM PLAN"), ("P-201", "PUMP ROOM PLAN"),
                                       ("A-301", "LAUNDRY ROOM PLAN")])
def test_a_rooms_plan_is_set_aside_even_with_a_bulkhead(num, title):
    pages = the_set("AS", FLOORS + ("BULKHEAD",)) + the_set("MP") + [sheet(num, title)]
    assert said(pages)[num] == ("aside", "the plan of one room or one part of the building") and short(pages) == ""


def test_a_roof_terrace_is_no_floor_the_others_lack():
    assert short(the_set("AS") + [sheet("A-109", "ROOF TERRACE PLAN")]) == ""


def test_an_untitled_mechanical_page_is_not_the_mechanical_plan_by_its_number():
    pages = [dict(p, sheet_number=p["sheet_number"] + ".00") for p in the_set("AM", but={"M-104": None})] + [sheet("M-104.00", None)]
    assert said(pages)["M-104.00"][0] == "named"


# ── the list a person reads ───────────────────────────────────────────────

def test_sheets_with_one_kind_of_trouble_are_one_line_in_words_for_all_of_them():
    pages = the_set("A") + [sheet(f"A-{110 + i}", t) for i, t in enumerate(("4TH THRU TOP FLOOR PLAN", "LOBBY & 6TH FLOOR PLAN", "7TH FLOOR AND ABOVE PLAN"))]
    got = [x for x in lines(pages) if "A-110" in x]
    assert len(got) == 1 and "3 sheets (A-110, A-111, A-112)" in got[0]
    assert "cannot be told from its title" in got[0] and "TOP" not in got[0] and "ABOVE" not in got[0]


def test_property_the_list_is_short_whatever_the_titles():
    rng = random.Random(2)
    titles = [t for ln in ASKED.split("\n") for t in ln.split("|")] + [f"2ND FLOOR PLAN - {p}" for p in PARTS] + ["ZEBRA PLAN", "FLOOR PLAN", "TYPICAL FLOOR PLAN"]
    for _ in range(40):
        pages = the_set("AS") + [sheet(f"A-{110 + i}", rng.choice(titles)) for i in range(25)]
        got = lines(pages)
        assert len(got) <= 12, got
        named = {e["name"] for e in L.ledger(pages) if e["group"] == "named"}
        items = {i["sheet"] for i in H.title_items(pages)}
        assert named <= items


def test_a_sheet_that_is_named_is_not_also_a_missing_floor():
    pages = the_set("AP", but={"P-101": "GROUND FLOOR PLUMBING PLAN"})
    assert len(lines(pages)) == 1 and "P-101" in lines(pages)[0]


def test_a_floor_another_drawing_set_holds_is_said_with_that_sheet():
    filed = the_set("AM", FLOORS + ("BULKHEAD",))
    second = [dict(p, file_name="TWO.pdf", file_id="g") for p in the_set("A", FLOORS + ("BULKHEAD",))]
    tracks = [("filed", filed), ("second", second + [p for p in filed if p["sheet_number"][0] == "M" and p["sheet_number"] != "M-105"])]
    got = [i["detail"] for i in H.title_items(filed + second, tracks) if "mechanical" in i["detail"]]
    assert got == ["No mechanical plan of this drawing set is used for the bulkhead: M-105 of another drawing set is titled for it"]


def test_framing_lent_to_a_second_set_is_judged_by_that_sets_own_plans():
    filed = the_set("AS")
    second = [dict(p, file_name="TWO.pdf", file_id="g") for p in the_set("A", but={"A-102": None})]
    e = {x["name"]: x for x in L.ledger(filed + second, [("filed", filed), ("second", second)])}
    assert e["S-101"]["short"] == {"filed": [], "second": []}
    assert e["S-102"]["group"] == "used" and e["S-102"]["short"] == {"filed": [], "second": ["S"]}
    got = [i for i in H.title_items(filed + second, [("filed", filed), ("second", second)]) if i["sheet"] == "S-102"]
    assert [i["track"] for i in got] == ["second"] and "not in every drawing set" in got[0]["detail"] and "Not used" not in got[0]["detail"]


# ── a riser is on the floor its sheet is titled for ───────────────────────

def arch_and_plumbing(arch, plumbing):
    return ST.pair_by_title_level([{"sheet_number": f"P-{201 + i}", "sheet_title": f"{t} PLUMBING PLAN"} for i, t in enumerate(plumbing)],
                                  [{"sheet_number": f"A-{101 + i}", "sheet_title": f"{t} PLAN"} for i, t in enumerate(arch)])


def test_a_plan_drawn_for_several_floors_is_the_plan_of_each():
    got = arch_and_plumbing(["1ST FLOOR", "2ND-4TH FLOOR", "5TH FLOOR", "ROOF"], ["1ST FLOOR", "2ND FLOOR", "3RD FLOOR", "4TH FLOOR", "5TH FLOOR", "ROOF"])
    assert [(p["sheet_number"], a["sheet_number"]) for p, a, _o in got["pairs"]] == [
        ("P-201", "A-101"), ("P-202", "A-102"), ("P-203", "A-102"), ("P-204", "A-102"), ("P-205", "A-103"), ("P-206", "A-104")] and not got["refused"]


def test_a_sheet_out_of_the_buildings_order_is_still_refused():
    names = ["1ST FLOOR", "2ND FLOOR", "3RD FLOOR", "4TH FLOOR", "5TH FLOOR"]
    got = arch_and_plumbing(names, ["1ST FLOOR", "5TH FLOOR", "2ND FLOOR", "3RD FLOOR", "4TH FLOOR"])
    assert "P-202" not in {p["sheet_number"] for p, _a, _o in got["pairs"]} and [p["sheet_number"] for p, _w in got["refused"]] == ["P-202"]


def test_property_the_sheets_that_are_paired_never_cross():
    """The title names the floor and the number only contradicts it (one rule since the sheets are lined up by their titles), and what the older
    order rule promised still holds: of the sheets that are paired, no two climb the building against each other."""
    rng = random.Random(6)
    names = ["1ST FLOOR", "2ND FLOOR", "3RD FLOOR", "4TH FLOOR", "5TH FLOOR", "6TH FLOOR", "7TH FLOOR", "ROOF"]
    for _ in range(300):
        # a right set with one title wrong: a set whose titles are all over the place has no order for a number to stand against
        mine = list(names)
        i, j = rng.sample(range(8), 2)
        if rng.random() < 0.5:
            mine[i], mine[j] = mine[j], mine[i]
        else:
            mine[i] = mine[j]
        got = arch_and_plumbing(names, mine)
        at = [int(a["sheet_number"][2:]) for _p, a, _o in sorted(got["pairs"], key=lambda r: r[0]["sheet_number"])]
        assert at == sorted(set(at)) and len(at) >= 4, (mine, at)


# ── a second drawing set is lent the mechanical plans of its own floors ───

def test_mechanical_plans_are_lent_by_their_floor_not_by_their_number():
    import server
    own = the_set("A", first=100)                       # this architect's 1ST FLOOR is A-100
    filed = the_set("M")
    got = server._filed_mech_for(own, filed, lambda p: False)
    assert [p["sheet_title"] for p in got] == [p["sheet_title"] for p in filed]
    got = server._filed_mech_for(own[:2], filed, lambda p: True)
    assert [p["sheet_title"] for p in got] == ["1ST FLOOR MECHANICAL PLAN", "2ND FLOOR MECHANICAL PLAN"]


# ── the whole promise ─────────────────────────────────────────────────────

def test_property_a_missing_or_unread_plan_shortens_exactly_the_trades_that_lose_something():
    rng = random.Random(9)
    for _ in range(120):
        trades = "A" + "".join(t for t in "MPS" if rng.random() < .7)
        pages = the_set(trades)
        assert short(pages) == "" and lines(pages) == []
        gone = rng.choice(pages)
        t = gone["sheet_number"][0]
        how = rng.choice(["left out", "part", "untitled", "asked"])
        i = pages.index(gone)
        if how == "left out":
            pages.pop(i)
        else:
            title = {"part": f"{gone['sheet_title']} - NORTH", "untitled": None, "asked": gone["sheet_title"].replace("PLAN", "PLAN SERVING 9TH FLOOR")}[how]
            pages[i] = dict(gone, sheet_title=title, title_read={})
        got = short(pages)
        # the framing of a floor is counted on the architect's plan of it
        assert t in got and set(got) <= ({"A", "S"} if t == "A" else {t}) | (set(trades) if how == "asked" else set()), (gone["sheet_title"], how, got, lines(pages))


def test_a_reason_is_said_for_every_sheet_that_is_not_used():
    for a, b in itertools.product(["2ND FLOOR", "LEVEL 2", "TYPICAL FLOOR", "LOBBY FLOOR", "ROOF"], PARTS + ["WEST", "AS NOTED", "EVEN"]):
        for t in "AMSP":
            for name, (group, what) in said(the_set("A" + t.replace("A", ""), but={f"{t}-102": f"{a} {KW[t]} {b}"})).items():
                assert group == "used" or (what and "no step reads it" not in what), (t, a, b, what)
