"""A named floor beside a numbered one, a plan of part of a floor, a job's name, a set with a floor missing in every trade: what is
read, what is asked, and what the totals say of it. Invented titles only."""
import asyncio  # noqa: F401 - the suite's event loop policy is set by importing it first on Windows
import itertools
import random
import re
from types import SimpleNamespace

import pytest

from lib import plan_plumbing_fixtures as PF
from lib import plan_set_health as H
from lib import plan_sheet_kind as K
from lib import plan_sheet_ledger as L
from lib import plan_sheet_roles as R
from lib import plan_stacks as ST
from lib import plan_structural as S
from lib import plan_takeoff_plain as PL
from lib import plan_title_floors as TF
from lib import plan_walls as W
from tests.test_one_grammar_for_a_title import FRAMES, WHOLE, said, sheet, short, the_set

ORD = {1: "1ST", 2: "2ND", 3: "3RD"}
KIND = {"A": "PLAN", "M": "MECHANICAL PLAN", "P": "PLUMBING PLAN", "S": "FRAMING PLAN"}


def nth(n):
    return ORD.get(n, f"{n}TH")


def run(letter, floors, form="{} FLOOR", first=101, roof=True):
    """One trade's plans, one number after the other: `floors` by number or by name, and the roof."""
    names = [form.format(nth(f) if "FLOOR" in form else f) if isinstance(f, int) else f for f in floors] + (["ROOF"] if roof else [])
    return [(f"{letter}-{first + i}.00", f"{n} {KIND[letter]}") for i, n in enumerate(names)]


NO_TITLE = {"status": "missing", "sources": {}}


def unread(num, **more):
    return dict(sheet(num, None), title_read=NO_TITLE, **more)


def one_title(title, letter="A"):
    """What the page list says of one sheet, alone."""
    return L.ledger([sheet(letter + "-105", title)])[0]


def not_counted(title, letter="A"):
    """No reader says a floor, and the sheet is named to the person."""
    e = one_title(title, letter)
    return not R.title_levels(title) and not TF.levels_said(title) and W.floor_of(title) is None and e["group"] == "named"


def grouped(pages, **more):
    return H.grouped(H.unread_list(H.title_items(pages, **more)))


def plain(pages, *trades, **more):
    un = H.unread_list(H.title_items(pages, **more))
    return PL._with_unread([PL.Item("filed", t, "x", 10, "each", True, "", (("1", 5), ("2", 5))) for t in trades], un)


# ── a floor with a name and no number ─────────────────────────────────────

NAMED = ["PARLOR FLOOR & 2ND FLOOR", "2ND FLOOR & PARLOR FLOOR", "2ND FLOOR & LOFT", "GARAGE LEVEL & 1ST FLOOR", "1ST FLOOR AND PLAZA LEVEL",
         "3RD FLOOR & MECHANICAL FLOOR", "2ND FLOOR & PARLOR", "2ND FLOOR & GARDEN", "12TH FLOOR & SKY LOBBY", "3RD FLOOR & TIER 2"]


@pytest.mark.parametrize("letter,trade", [("A", "PLAN"), ("P", "WATER PLAN"), ("P", "PLUMBING PLAN"), ("S", "STRUCTURAL PLAN"), ("M", "HVAC PLAN")])
@pytest.mark.parametrize("floors", NAMED)
def test_a_named_floor_beside_a_numbered_one_is_never_counted_as_the_numbered_alone(floors, letter, trade):
    assert not_counted(f"{floors} {trade}", letter)


@pytest.mark.parametrize("title", ["2ND FLOOR SLAB PLAN & COMMERCIAL FLOOR SLAB PLAN", "5TH FL. WATER PLAN & MECHANICAL FLOOR WATER PLAN", "4TH FLOOR HVAC PLAN & GARDEN HVAC PLAN",
                                   "4TH FLOOR FRAMING PLAN & MECHANICAL FLOOR FRAMING PLAN", "4TH FLOOR PLAN & PARLOR PLAN", "4TH FLOOR FRAMING PLAN & PARLOR FRAMING PLAN",
                                   "5TH FL. LOFT MECHANICAL PLAN"])
def test_a_named_floor_behind_the_other_plans_own_plan_is_seen(title):
    assert not_counted(title, "M") and "has a name and no number" in one_title(title, "M")["what"]


@pytest.mark.parametrize("title,floors", [("2ND FLOOR MECHANICAL & PLUMBING PLAN", ["2"]), ("2ND FLOOR & ROOF PLAN", ["2", "roof"]),
                                          ("CELLAR & 1ST FLOOR PLAN", ["cellar", "1"]), ("2ND FLOOR GARDEN APARTMENTS PLAN", ["2"])])
def test_a_trade_and_a_level_the_app_knows_are_no_named_floor(title, floors):
    assert sorted(R.title_levels(title)) == sorted(floors)


@pytest.mark.parametrize("name", ["GARDEN FLOOR", "PARLOR FLOOR", "PLAZA LEVEL", "AMENITY LEVEL", "P1 LEVEL"])
def test_a_whole_floor_with_only_a_name_is_said_and_makes_the_total_at_least(name):
    pages = the_set(*WHOLE, ("A-105", f"{name} PLAN"))
    group, what = said(pages)["A-105"]
    assert group == "named" and "no numbered floor" in what
    assert "A" in short(pages)


# ── numbers that are no floors ────────────────────────────────────────────

@pytest.mark.parametrize("scale", ["1/4\"=1'-0\"", "1/8\" = 1'-0\"", "3/16\"=1'-0\"", "SCALE: 1/4\"=1'-0\"", "1:100"])
@pytest.mark.parametrize("floors,want", [("3RD, 4TH & 5TH FLOOR PLAN", ["3", "4", "5"]), ("3RD-5TH FLOOR PLAN", ["3", "4", "5"]), ("FLOORS 3-5", ["3", "4", "5"]),
                                         ("FLOORS 3, 4 & 5", ["3", "4", "5"])])
def test_a_scale_behind_the_floors_takes_none_of_them(floors, want, scale):
    assert R.title_levels(f"{floors} {scale}") in (want, [])           # never fewer floors than the title names
    if floors.endswith("PLAN"):
        assert R.title_levels(f"{floors} {scale}") == want


@pytest.mark.parametrize("title", ["HOUSES 1-4 - 2ND FLOOR PLAN", "STATION 4 - 2ND FLOOR PLAN", "2ND FLOOR PLAN - R-2", "2ND FLOOR PLAN - 2 HR RATED WALLS",
                                   "2ND FLOOR PLAN (24X36)", "FIRST BAPTIST CHURCH - 2ND FLOOR PLAN", "2ND FLOOR PLAN - FIRST NATIONAL BANK",
                                   "24 UNIT BUILDING - 2ND FLOOR PLAN", "3 FAMILY HOUSE - 2ND FLOOR PLAN"])
def test_a_number_of_the_job_hides_no_floor(title):
    assert R.title_levels(title) == ["2"] and one_title(title)["group"] == "used"


@pytest.mark.parametrize("title", ["2ND FLOOR PLAN - PHASE 2", "THIRD WARD SCHOOL 7TH FL. PLAN", "2ND & 3RD HOTEL FLOOR PLAN", "2ND - 5TH HOTEL FLOORS PLAN"])
def test_a_job_is_taken_out_only_where_it_cannot_be_a_floor(title):
    assert one_title(title)["group"] == "named"


@pytest.mark.parametrize("title", ["7TH FLOOR PLAN - 3 REQ'D", "3RD FLOOR STRUCTURAL PLAN - 4 TIMES"])
def test_a_plan_built_several_times_is_asked_and_not_counted_once(title):
    assert not_counted(title)


# ── part of a floor ───────────────────────────────────────────────────────

PART = ["2ND FLOOR PLAN - CORE ONLY", "2ND FLOOR PLAN - SW CORNER", "2ND FLOOR PLAN - UPPER LEFT", "2ND FLOOR PLAN - TENANT B", "2ND FLOOR PLAN (1/2)",
        "2ND FLOOR POOL AREA PLAN", "FLOOR 3 LOBBY PLAN", "2ND FLOOR PLUMBING PLAN (A OF B)", "2ND FLOOR PLAN - 'A'", "2ND FLOOR HVAC PLAN - PERIMETER",
        "2ND FLOOR PART WATER PLAN", "2ND FLOOR PLAN - PART.", "PT. 2ND FLOOR FRAMING PLAN", "FLOOR 7 NORTH HVAC PLAN", "2ND FLOOR PATIO PLAN",
        "WEST WING - 2ND FLOOR PLAN"]


@pytest.mark.parametrize("title", PART)
def test_a_plan_of_part_of_a_floor_is_refused_whole_by_every_step(title):
    assert K.part_why({"sheet_title": title}) and not TF.levels_said(title)
    for letter in "AMPS":
        rows = {"A": WHOLE[:1] + WHOLE[2:], "S": WHOLE, "P": WHOLE, "M": WHOLE}[letter]
        pages = the_set(*rows, (letter + "-105", title))
        assert said(pages)[letter + "-105"][0] == "named"
        assert PF.sheet_kind(pages[-1]) != "plan"
        assert not [x for x in S.pairing_of(pages)["pairs"] if x["s"] is pages[-1]]


@pytest.mark.parametrize("title", ["WEST END AVENUE - 2ND FLOOR PLAN", "HALF MOON HOTEL - 2ND FLOOR PLAN", "SOUTH TOWER - 2ND FLOOR PLAN", "2ND FLOOR PLAN - NORTH STREET SCHOOL",
                                   "2ND FLOOR PLAN - TENANT FIT-OUT", "2ND FLOOR LAB PLAN", "2ND FLOOR OFFICE PLAN"])
def test_a_jobs_name_or_a_word_nobody_limits_a_floor_with_is_no_part(title):
    assert TF.coverage(title)[0] == "whole" and one_title(title)["group"] == "used"


@pytest.mark.parametrize("extra", [" - SOUTH TOWER", " 3/16\"=1'-0\"", " 12/01/2020"])
def test_a_framing_plan_is_paired_through_a_tower_a_scale_and_a_date(extra):
    pages = the_set(*WHOLE, *[(n, t + extra) for n, t in FRAMES])
    assert len(S.pairing_of(pages)["pairs"]) == 4


def test_property_no_part_word_is_ever_used_as_the_whole_floor():
    rng = random.Random(7)
    forms = ["{f} {t} - {w} ONLY", "{f} {t} ({w} ONLY)"]
    for form, w, t in itertools.product(forms, ["CORE", "LOBBY", "KITCHEN", "BATHROOM", "CORRIDOR", "STAIR", "TERRACE"], KIND.values()):
        title = form.format(f=f"{nth(rng.randint(1, 20))} FLOOR", t=t, w=w)
        assert not TF.levels_said(title) and K.part_why({"sheet_title": title}), title


# ── a plan made for something else is counted by nobody; a note on a trade's plan hides nothing ──

@pytest.mark.parametrize("title", ["2ND FLOOR PLUMBING DEMO PLAN", "2ND FLOOR DEMOLITION PLUMBING PLAN", "2ND FLOOR BATHROOM PLUMBING PLAN"])
def test_a_plumbing_sheet_the_list_sets_aside_gives_no_fixture_and_no_stack(title):
    page = sheet("P-105", title)
    assert one_title(title, "P")["group"] != "used" and PF.sheet_kind(page) is None
    assert not ST.is_plan(page) or K.part_why(page)


@pytest.mark.parametrize("title", ["2ND FLOOR PLUMBING PLAN - ADA", "2ND FLOOR SANITARY PLAN WITH FURNITURE LAYOUT", "2ND FLOOR PLUMBING PLAN & KITCHEN DETAILS",
                                   "2ND FLOOR WATER PLAN"])
def test_a_note_on_a_trades_plan_does_not_make_it_another_plan(title):
    page = sheet("P-105", title)
    assert one_title(title, "P")["group"] == "used" and PF.sheet_kind(page) == "plan" and ST.is_plan(page)


@pytest.mark.parametrize("word", ["DEMO", "DEMOLITION"])
def test_a_demolition_framing_plan_is_not_the_floors_framing(word):
    pages = the_set(*WHOLE, *FRAMES[:1], ("S-102", f"2ND FLOOR {word} FRAMING PLAN"), *FRAMES[2:])
    got = S.pairing_of(pages)
    assert "S-102" not in {x["s"]["sheet_number"] for x in got["pairs"]}
    assert any("a demolition plan" in x["reason"] for x in got["refused"])
    assert "S" in short(pages)


# ── a floor missing from every trade, or standing on a sheet nobody read ──

@pytest.mark.parametrize("form", ["{} FLOOR", "LEVEL {}"])
def test_a_floor_missing_in_every_trade_is_noticed_however_floors_are_called(form):
    pages = the_set(*run("A", [1, 2, 4, 5], form), *run("M", [1, 2, 4, 5], form))
    assert short(pages) == ["A", "M"]
    text = " ".join(i["why"] for i in grouped(pages))
    assert re.search(r"No architectural plan is used for (floor|level) 3", text) and re.search(r"No mechanical plan is used for (floor|level) 3", text)
    whole = the_set(*run("A", [1, 2, 3, 4], form), *run("M", [1, 2, 3, 4], form))
    assert short(whole) == []


def test_a_cellar_and_a_second_floor_with_no_first_say_so():
    assert "A" in short(the_set(*run("A", ["CELLAR", 2, 3, 4])))
    assert short(the_set(*run("A", ["CELLAR", 1, 2, 3]))) == []


@pytest.mark.parametrize("bad", [{"index_state": "failed"}, {}])
def test_a_sheet_nobody_could_read_where_the_roof_or_the_cellar_stands_leaves_the_total_short(bad):
    pages = [*the_set(*run("A", [1, 2, 3], roof=False)), unread("A-104.00", **bad)]
    assert "A" in short(pages)
    assert "A" in short([unread("A-100", **bad), *the_set(*WHOLE)])
    # behind the roof's plan nothing of a floor can stand
    assert short([*the_set(*WHOLE), unread("A-105", **bad)]) == []


# ── mechanical plans ──────────────────────────────────────────────────────

def test_a_mechanical_plan_that_is_read_is_never_called_not_used():
    pages = the_set(*run("A", [1, 2, 3]), *run("M", [1, 2, 3]))
    pages[5].update(sheet_title=None, title_read=NO_TITLE)
    what = {e["name"]: e for e in L.ledger(pages)}["M-102.00"]["what"]
    text = " ".join(i["why"] for i in grouped(pages))
    assert "read as a mechanical plan by its number alone" in what
    assert "not used" not in text.lower() and "not counted" not in text.lower()


def test_mechanical_plans_in_the_architects_run_are_one_line_with_the_true_reason():
    assert "titled as a mechanical plan under an architectural sheet's number" in one_title("2ND FLOOR MECHANICAL PLAN")["what"]
    pages = the_set(*run("A", range(1, 7)), *[(f"A-{111 + i}", f"{nth(i + 1)} FLOOR MECHANICAL PLAN") for i in range(6)])
    got = grouped(pages)
    assert len(got) == 1 and len(got[0]["sheets"]) == 6
    assert "one trade's plans under another trade's numbers" in got[0]["why"] and "discipline cannot be read" not in got[0]["why"]


# ── structure ─────────────────────────────────────────────────────────────

def test_a_typical_framing_plan_moves_the_later_numbers_and_the_roof_still_pairs():
    arch = [("A-101", "CELLAR PLAN"), *[(f"A-10{i + 1}", f"{nth(i)} FLOOR PLAN") for i in range(1, 6)], ("A-107", "ROOF PLAN"), ("A-108", "BULKHEAD PLAN")]
    frame = [("S-102", "1ST FLOOR FRAMING PLAN"), ("S-103", "2ND FLOOR FRAMING PLAN"), ("S-104", "3RD-5TH FLOOR FRAMING PLAN"),
             ("S-105", "ROOF FRAMING PLAN"), ("S-106", "BULKHEAD FRAMING PLAN")]
    got = {x["s"]["sheet_number"]: x["a"]["sheet_number"] for x in S.pairing_of(the_set(*arch, *frame))["pairs"]}
    assert got["S-105"] == "A-107" and got["S-106"] == "A-108"


def test_a_number_that_only_skips_never_refuses_and_one_out_of_the_climb_does():
    """The title names the floor (ruling): S-109 skips numbers and says nothing against its title; a roof numbered between two floors does."""
    frame = [("S-101", "1ST FLOOR FRAMING PLAN"), ("S-102", "2ND FLOOR FRAMING PLAN"), ("S-103", "3RD FLOOR FRAMING PLAN"), ("S-109", "ROOF FRAMING PLAN")]
    got = {x["s"]["sheet_number"]: x["a"]["sheet_title"] for x in S.pairing_of(the_set(*WHOLE, *frame))["pairs"]}
    assert "ROOF" in got["S-109"]
    frame = [("S-101", "1ST FLOOR FRAMING PLAN"), ("S-102", "ROOF FRAMING PLAN"), ("S-103", "2ND FLOOR FRAMING PLAN"), ("S-104", "3RD FLOOR FRAMING PLAN")]
    got = S.pairing_of(the_set(*WHOLE, *frame))
    assert "S-102" not in {x["s"]["sheet_number"] for x in got["pairs"]} and any("S-102" in x["reason"] for x in got["refused"])


def test_a_partial_framing_plan_beside_the_whole_one_shortens_nothing():
    part = [("S-110", "2ND FLOOR FRAMING PLAN - PART A"), ("S-111", "2ND FLOOR FRAMING PLAN - PART B")]
    pages = the_set(*WHOLE, *FRAMES, *part)
    assert "S" not in short(pages) and said(pages)["S-110"][0] == "named"
    assert "S" in short(the_set(*WHOLE, *[f for f in FRAMES if f[0] != "S-102"], *part))


# ── the list a person reads ───────────────────────────────────────────────

def test_one_file_a_sheet_gives_as_short_a_list_as_one_file():
    one = the_set(*run("A", range(1, 9)), *[(f"A-{121 + i}", f"{nth(i + 1)} FLOOR MECHANICAL PLAN") for i in range(8)])
    many = [dict(p, file_id=p["sheet_number"], file_name=p["sheet_number"] + ".pdf", page_number=1) for p in one]
    assert len(grouped(many)) == len(grouped(one)) == 1


def _letter():
    return dict(sheet("", None), sheet_number=None, is_document=True, sheet_type="other", text_layer_chars=2400, raw_text="This agreement is made. " * 60, title_read=NO_TITLE)


def test_a_letter_beside_a_complete_set_keeps_it_ready():
    pages = the_set(*WHOLE, *run("M", [1, 2, 3]))
    for more, ready in (([], True), ([_letter()], True)):
        rows, out = plain(pages + more, "Equipment")
        s = PL.summary(PL.Plain(rows, out, None))
        assert (s["not_checked"] == 0) is ready and all(r.checked for r in rows)
    pages = the_set(*WHOLE, *[m for m in run("M", [1, 2, 3]) if m[0] != "M-102.00"])
    rows, out = plain(pages, "Equipment")
    assert PL.summary(PL.Plain(rows, out, None))["not_checked"] > 0


def _by_caption(p):
    return dict(p, title_read={"status": "single", "sources": {"caption": [p["sheet_title"]]}})


def test_a_name_from_a_drawings_caption_does_not_shorten_a_complete_set():
    pages = the_set(*WHOLE, *run("P", [1, 2, 3]))
    pages = [_by_caption(p) if p["sheet_number"][0] == "P" else p for p in pages]
    assert short(pages) == []


@pytest.mark.parametrize("title", ["UNDERGROUND PLUMBING PLAN", None])
def test_an_underground_plan_with_no_title_leaves_the_stacks_at_least(title):
    pages = the_set(*run("A", [1, 2, 3]), *run("P", [1, 2, 3], first=201))
    low = sheet("P-200.00", title) if title else unread("P-200.00")
    rows, _out = plain([*pages, low], "Plumbing pipes (stacks)", "Plumbing")
    stacks = next(r for r in rows if r.trade == "Plumbing pipes (stacks)")
    assert bool(stacks.minimum_why) is (title is None)


# ── the ledger asks what the fixture step did ─────────────────────────────

def _fixture_rows(pages, status="refused", refused=""):
    return [dict(track="filed", scope="fixtures", status=status, mark="", refused=refused, places=[
        {"file_id": p["file_id"], "file_name": p["file_name"], "page_number": p["page_number"], "sheet_number": p["sheet_number"]}]) for p in pages]


def _plumbing():
    pages = the_set(*WHOLE, *[(f"P-10{i}", "PLUMBING PLAN") for i in (1, 2, 3)])       # each drawing on them is titled for its floor
    return pages, [p for p in pages if p["sheet_number"][0] == "P"]


def test_a_plan_whose_fixtures_the_step_refused_is_not_called_counted():
    pages, own = _plumbing()
    rows = _fixture_rows(own, refused="its symbols name two different fixtures")
    entries, *_ = L.read(pages, [("filed", pages)], [], fixture_rows=rows)
    assert {(e["group"], e["what"]) for e in entries if e["name"].startswith("P-")} == {("named", "the last reading counted no fixture from it")}
    got = [i for i in H.title_items(pages, [("filed", pages)], [], fixture_rows=rows) if i["trades"]]
    assert got and all(i["only"] == ["Plumbing"] for i in got)      # the stacks and the drains are read from other sheets
    rows = _fixture_rows(own, status="counted", refused="")
    entries, *_ = L.read(pages, [("filed", pages)], [], fixture_rows=rows)
    assert {e["group"] for e in entries} == {"used"}


def test_no_rows_is_an_answer_and_nobody_asked_is_another():
    pages, _own = _plumbing()
    asked = {e["name"]: e["what"] for e in L.read(pages, [("filed", pages)], [], fixture_rows=[])[0]}
    never = {e["name"]: e["what"] for e in L.read(pages, [("filed", pages)], [])[0]}
    line = next(i["why"] for i in H.grouped(H.unread_list(H.title_items(pages, [("filed", pages)], [], fixture_rows=[]))) if "P-101" in i["sheets"])
    assert "3 sheets" in line and "their fixtures are not read yet" in line
    assert "not read yet" in asked["P-101"] and "fixtures are counted" in never["P-101"]


# ── what the stacks and a second drawing set say ──────────────────────────

def test_a_page_added_after_the_reading_leaves_its_trade_at_least_in_that_set():
    pages = the_set(("M-105", "5TH FLOOR MECHANICAL PLAN"), ("M-106", "6TH FLOOR MECHANICAL PLAN"), ("M-601", "MECHANICAL SCHEDULES"))
    ids = {n: p["page_id"] for n, p in (("M-106", pages[1]), ("M-601", pages[2]))}
    items = H.later_items([dict(p, _id=p["page_id"]) for p in pages], {"post_co": {ids["M-106"]: "M-106", ids["M-601"]: "M-601"}})
    by = {i["detail"].split(":")[0]: i for i in items}
    assert by["M-106"]["trades"] == ["M"] and by["M-106"]["can_hold"] and by["M-106"]["track"] == "post_co"
    assert not by["M-601"]["can_hold"]


def test_the_stacks_reason_names_the_tags_and_their_sheets_and_stays_short():
    def line(item, sheet_, **more):
        return SimpleNamespace(trade="Plumbing stacks", track="filed", item=item, sheet=sheet_, **more)
    refused = [line(f"Stack SS{i}", f"P-20{i % 3}.00") for i in range(1, 10)] + [line("Stack WS1", "P-201.00")]
    trades = SimpleNamespace(lines=[line("Stack WS1", "P-202.00")], refused=refused)
    why = PL._risers_missing(trades, line("Distinct stacks", ""))
    assert why.startswith("At least this many - 9 riser tags not counted: SS1 on P-201") and why.endswith("and 3 more")
    assert "WS1" not in why and ".00" not in why           # it is placed on a floor: the total of distinct stacks holds it
    assert "10 riser tags" in PL._risers_missing(trades, line("Stack crossings", ""))


def test_property_no_reader_takes_long_over_a_long_title():
    import time
    rng = random.Random(3)
    words = "2ND 3RD FLOOR FLOORS & AND - , ( ) PLAN PARLOR GARDEN SANITARY WATER PART A OF B FIRST CHURCH SCHOOL NORTH UNIT 4 1/4\" = WITH KITCHEN HALF".split()
    titles = [" ".join(rng.choice(words) for _ in range(400)) for _ in range(12)] + ["2ND " * 400, "FIRST CHURCH " * 200, "A " * 900, "2ND FLOOR PLAN - " + "WEST END " * 200,
                                                                                    "KITCHEN & " * 200, "FLOOR SANITARY " * 100]
    for t in titles:
        at = time.perf_counter()
        one_title(t)
        assert time.perf_counter() - at < 5, t[:60]


def test_a_page_with_only_named_sheets_does_not_ask_anyone_to_check_them():
    rows, out = plain(the_set(*WHOLE, *run("M", [1, 2, 3])) + [_letter()], "Equipment")
    page = PL.html(PL.Plain(rows, out, None))
    assert "Not checked (0)" in page and "NOT in the numbers above" not in page and PL.NAMED_TITLE in page
