"""WHICH FLOORS A PLAN STANDS FOR IS DECIDED IN ONE PLACE, WHOEVER THE SHEET IS PAIRED WITH (2027-01-01).

An architect's sheet TYPICAL 3RD-7TH FLOOR PLAN was counted for each of its floors when it stood alone, and once, as final, when a mechanical
sheet carried its number: the pair was made from the number and its title's floors were dropped. Two floors side by side on one sheet were
both given to the first. And a floor drawn twice on one sheet, its reflected ceiling plan beside its plan, had every door and wall twice.

Every sheet here is made in code: outlines, captions and a scale under each."""
from __future__ import annotations

import copy
import itertools
import os
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import _generated_plan_set as gen  # noqa: E402
from lib import plan_derive as D  # noqa: E402
from lib import plan_glyph_pass as GP  # noqa: E402
from lib import plan_isolation as I  # noqa: E402
from lib import plan_set_health as H  # noqa: E402
from lib import plan_sheet_roles as R  # noqa: E402


class Pg(gen.FakePage):
    rotation, _box, frame_refusal, frame_shift, path, page_number = 0, None, None, None, "", 1

    def close(self):
        pass


def drawn(*captions, wide=630, high=405, no_scale=()):
    """a sheet with one outlined plan for each caption, side by side, its caption and its scale under it (`no_scale`: those that print none)"""
    pg = Pg()
    gen.title_block(pg)
    for i, text in enumerate(captions):
        x, y = 150 + i * (wide + 120), 300
        for d in (0, 6):
            pg.poly("A-WALL", [(x + d, y + d), (x + wide - d, y + d), (x + wide - d, y + high - d), (x + d, y + high - d)])
        for k in (0.15, 0.4, 0.55, 0.82):
            for d in (0, 4):
                pg.line("A-WALL", (x + k * wide + d, y + 6), (x + k * wide + d, y + high - 6))
        pg.words(text, x + 60, y + high + 45)
        if i not in no_scale:
            pg.words("SCALE: 1/8\" = 1'-0\"", x + 60, y + high + 60)
    boxed(pg)
    return pg


def boxed(pg):
    for d in pg.drawings:
        xs, ys = zip(*(p for it in d["items"] for p in it[1:]))
        d["rect"] = (min(xs), min(ys), max(xs), max(ys))


def row(number, title, k):
    return {"sheet_number": number, "sheet_title": title, "page_number": k, "page_id": f"pg{k}", "_id": f"pg{k}", "file_id": "f1", "file_name": "SET.pdf",
            "discipline": {"A": "AR", "M": "ME", "P": "PL", "S": "ST", "E": "EL", "F": "FP"}[number[0]]}


def read(*sheets):
    """`sheets`: (number, title) of a sheet with that one drawing, or (number, title, [captions]). -> the pass's own reading of which drawing stands for which floor"""
    rows = [row(s[0], s[1], k) for k, s in enumerate(sheets, 1)]
    pages = {f"pg{k}": drawn(*(s[2] if len(s) > 2 else [s[1]])) for k, s in enumerate(sheets, 1)}
    alone, paired, _framed = GP.resolve_arch_only(D.pair_plan_sheets(rows), GP.masked(lambda p: pages[p["page_id"]]))
    return alone, paired


def floors_of(q):
    r = q.get("sheet_reading") or {}
    return q.get("typical_levels") or ([r["level"]] if r.get("level") else None) or R.title_levels(q.get("printed_sheet_title") or q["sheet_title"])


def counted(got):
    """{(trade, floor): how many drawings are counted for it}"""
    alone, paired = got
    used = [*alone, *(x for pair in paired["pairs"] for x in pair), *paired["unpaired_mech"]]
    return Counter((str(q["sheet_number"])[0], f) for q in used for f in floors_of(q))


def refused(got):
    return {str(p["sheet_number"]): why for p, why, _role in got[1]["refused"]}


FIRST = [("A-101.00", "1ST FLOOR PLAN"), ("M-101.00", "1ST FLOOR MECHANICAL PLAN")]
ONE_TO_SEVEN = {**{("A", str(f)): 1 for f in (1, 3, 4, 5, 6, 7)}, **{("M", str(f)): 1 for f in (1, 3, 4, 5, 6, 7)}}


# ── a typical floor, whoever carries its number ─────────────────────────────

@pytest.mark.parametrize("title,floors", [("TYPICAL 3RD-7TH FLOOR", "34567"), ("3RD & 4TH FLOOR", "34"), ("3RD, 4TH AND 5TH FLOOR", "345"), ("3RD THRU 6TH FLOOR", "3456")])
@pytest.mark.parametrize("partner", [(), ("M",), ("P",), ("S",), ("E",), ("F",), ("M", "P"), ("M", "P", "S", "E", "F"), ("P", "S", "E", "F")])
def test_a_typical_plan_is_every_floor_of_its_title(title, floors, partner):
    trade = {"M": "MECHANICAL", "P": "PLUMBING", "S": "FRAMING", "E": "ELECTRICAL", "F": "SPRINKLER"}
    sheets = [*FIRST, ("A-103.00", f"{title} PLAN"), *((f"{'FP' if t == 'F' else t}-103.00", f"{title} {trade[t]} PLAN") for t in partner)]
    for order in (sheets, sheets[::-1]):
        got = read(*order)
        want = {("A", "1"): 1, ("M", "1"): 1, **{("A", f): 1 for f in floors}, **({("M", f): 1 for f in floors} if "M" in partner else {})}
        assert counted(got) == want and not refused(got)


def test_the_pair_their_number_says_is_kept_and_both_carry_the_floors():
    alone, paired = read(*FIRST, ("A-103.00", "TYPICAL 3RD-7TH FLOOR PLAN"), ("M-103.00", "TYPICAL 3RD-7TH FLOOR MECHANICAL PLAN"))
    assert not alone and not paired["unpaired_mech"]
    a, m = next(p for p in paired["pairs"] if p[0]["sheet_number"] == "A-103.00")
    assert a["typical_levels"] == m["typical_levels"] == list("34567") and not m.get("generic_numbering")
    assert GP.typical_pages([a]) == {"pg3": list("34567")}        # (every door, window, wall and room row of it says so: mark_typical)
    from lib import plan_emit
    got = plan_emit.glyph_rows({"records": [{"tag": "EF-1", "glyph_status": "resolved"}]}, mech=m, arch=a, family="FANS", pass_key="k", units={}, widest_door={})
    assert got[0]["payload"]["typical_levels"] == list("34567")


def test_a_mechanical_plan_of_one_of_the_floors_is_of_that_floor_alone():
    sheets = [*FIRST, ("A-103.00", "TYPICAL 3RD-7TH FLOOR PLAN"), ("M-103.00", "3RD FLOOR MECHANICAL PLAN")]
    got = read(*sheets)
    assert counted(got) == {**{k: v for k, v in ONE_TO_SEVEN.items() if k[0] == "A"}, ("M", "1"): 1, ("M", "3"): 1}
    rows = [row(*s[:2], k) for k, s in enumerate(sheets, 1)]
    said = [x for x in H.title_items(rows, [("filed", rows)]) if x["trades"] == ["M"]]
    assert ["4" in x["floors"] and "7" in x["floors"] and "3" not in x["floors"] and "No mechanical plan is used for floors" in x["detail"] for x in said] == [True]


def test_an_architects_plan_of_one_of_the_floors_is_of_that_floor_alone():
    sheets = [*FIRST, ("A-103.00", "3RD FLOOR PLAN"), ("M-103.00", "TYPICAL 3RD-7TH FLOOR MECHANICAL PLAN")]
    assert counted(read(*sheets)) == {**{k: v for k, v in ONE_TO_SEVEN.items() if k[0] == "M"}, ("A", "1"): 1, ("A", "3"): 1}
    rows = [row(*s[:2], k) for k, s in enumerate(sheets, 1)]
    assert [x["trades"] for x in H.title_items(rows, [("filed", rows)]) if "floors" in x["detail"] and "7" in x["detail"]] == [["A"]]


def test_a_typical_mechanical_plan_with_no_partner_is_every_floor_of_its_title():
    got = read(*FIRST, ("M-103.00", "TYPICAL 3RD-7TH FLOOR MECHANICAL PLAN"))
    assert {f for t, f in counted(got) if t == "M"} == set("134567")


def test_one_floor_is_never_in_two_mechanical_plans():
    got = read(*FIRST, ("A-103.00", "3RD-7TH FLOOR PLAN"), ("M-103.00", "3RD-7TH FLOOR MECHANICAL PLAN"), ("M-104.00", "4TH FLOOR MECHANICAL PLAN"))
    assert counted(got)[("M", "4")] == 1 and "M-104.00 is a plan of some of these floors too" in refused(got)["M-103.00"]


def test_a_typical_title_on_the_sheet_and_another_under_the_drawing_is_refused_by_name():
    got = read(*FIRST, ("A-103.00", "3RD-7TH FLOOR PLAN", ["3RD-6TH FLOOR PLAN"]), ("M-103.00", "3RD-7TH FLOOR MECHANICAL PLAN"))
    assert "A-103.00" in refused(got) and ("A", "3") not in counted(got) and got[1]["not_apart"]


# ── equal numbers are a hint, the floors decide ─────────────────────────────

def test_equal_numbers_of_two_floors_are_no_pair():
    got = read(*FIRST, ("A-103.00", "3RD FLOOR PLAN"), ("M-103.00", "CELLAR MECHANICAL PLAN"))
    assert counted(got) == {("A", "1"): 1, ("M", "1"): 1, ("A", "3"): 1, ("M", "cellar"): 1}
    assert [(a["sheet_number"], m["sheet_number"]) for a, m in got[1]["pairs"]] == [("A-101.00", "M-101.00")]


@pytest.mark.parametrize("title", ["MECHANICAL SCHEDULES", "MECHANICAL NOTES & LEGEND", "MECHANICAL DETAILS"])
def test_a_schedule_of_the_same_number_is_no_partner_and_no_plan(title):
    got = read(*FIRST, ("A-103.00", "3RD FLOOR PLAN"), ("M-103.00", title, []))
    assert counted(got) == {("A", "1"): 1, ("M", "1"): 1, ("A", "3"): 1} and not refused(got)


def test_a_mechanical_plan_that_names_no_floor_is_not_guessed_beside_a_typical_one():
    got = read(*FIRST, ("A-103.00", "3RD-7TH FLOOR PLAN"), ("M-103.00", "MECHANICAL FLOOR PLAN"))
    assert "names no floor" in refused(got)["M-103.00"] and {f for t, f in counted(got) if t == "A"} == set("134567")


@pytest.mark.parametrize("a,m", [("3RD FLOOR PLAN", "3RD FLOOR MECHANICAL PLAN"), ("3RD FLOOR PLAN", "MECHANICAL PLAN"), ("", "3RD FLOOR MECHANICAL PLAN"),
                                 ("ROOF PLAN", "ROOF MECHANICAL PLAN"), ("ROOF AND BULKHEAD PLAN", "ROOF MECHANICAL PLAN"), ("ROOF PLAN", "ROOF & BULKHEAD MECHANICAL PLAN")])
def test_a_pair_of_one_floor_goes_on_as_it_was(a, m):
    rows = [row(*s, k) for k, s in enumerate([*FIRST, ("A-103.00", a), ("M-103.00", m)], 1)]
    assert [(x is rows[2], y is rows[3]) for x, y in D.pair_plan_sheets(rows)["pairs"] if x["sheet_number"] == "A-103.00"] == [(True, True)]
    got = read(*FIRST, ("A-103.00", a or "PLAN", [a or "PLAN"]), ("M-103.00", m))
    assert ("A-103.00", "M-103.00") in [(x["sheet_number"], y["sheet_number"]) for x, y in got[1]["pairs"]]


# ── two floors on one sheet ─────────────────────────────────────────────────

def test_two_floors_side_by_side_are_two_floors_with_a_partner_as_without():
    sheet = ("A-103.00", "3RD & 4TH FLOOR PLANS", ["3RD FLOOR PLAN", "4TH FLOOR PLAN"])
    for more in ([], [("M-103.00", "3RD & 4TH FLOOR MECHANICAL PLANS", ["3RD FLOOR MECHANICAL PLAN", "4TH FLOOR MECHANICAL PLAN"])]):
        got = read(*FIRST, sheet, *more)
        assert [(q["sheet_number"], floors_of(q)) for q in got[0] if "103" in q["sheet_number"]] == [("A-103.00 [level 3]", ["3"]), ("A-103.00 [level 4]", ["4"])]
        assert set(refused(got)) == ({"M-103.00"} if more else set())       # (its marks are read off the whole sheet: named, never given to one floor)


def test_two_floors_on_the_architects_sheet_and_one_on_the_other():
    got = read(*FIRST, ("A-103.00", "3RD & 4TH FLOOR PLANS", ["3RD FLOOR PLAN", "4TH FLOOR PLAN"]), ("M-103.00", "3RD FLOOR MECHANICAL PLAN"), ("M-104.00", "4TH FLOOR MECHANICAL PLAN"))
    assert counted(got) == {("A", "1"): 1, ("M", "1"): 1, **{(t, f): 1 for t in "AM" for f in "34"}} and not refused(got)


# ── one floor drawn twice on one sheet ──────────────────────────────────────

AGAIN = ["3RD FLOOR REFLECTED CEILING PLAN", "REFLECTED CEILING PLAN", "3RD FLOOR FINISH PLAN", "3RD FLOOR FURNITURE PLAN", "3RD FLOOR DEMOLITION PLAN", "EXISTING 3RD FLOOR PLAN",
         "3RD FLOOR DIMENSION PLAN", "EXISTING / DEMOLITION PLAN", "3RD FLR. R.C.P.", "3RD FLOOR LIGHTING & POWER PLAN", "PROPOSED 3RD FLOOR REFLECTED CEILING PLAN"]
#: a word that names a part of the building, or that nobody knows: the other drawing may be another part
MAY_BE_ANOTHER_PART = ["3RD FLOOR PLAN - EAST", "3RD FLOOR PLAN PART B", "3RD FLOOR ANNEX PLAN", "3RD FLOOR PLAN TOWER B", "PARTIAL 3RD FLOOR PLAN", "3RD FLOOR REFLECTED CEILING PLAN - EAST",
                       "3RD FLOOR PLAN 2", "3RD FLOOR PLAN NORTH OF MATCH LINE", "EAST WING 3RD FLOOR FINISH PLAN", "3RD FLOOR LOBBY FINISH PLAN"]


def held(got):
    return [(str(p["sheet_number"]), list(f)) for p, f, _on in got[1]["drawn_twice"]]


def as_it_is(got):
    """the third floor's sheet, which is read whole: both drawings are on the page its reader is given"""
    q = next(x for x in [*got[0], *(a for a, _m in got[1]["pairs"])] if "103" in x["sheet_number"])
    return q["sheet_number"] == "A-103.00" and not q.get("viewport_bbox") and not q.get("viewport_others")


@pytest.mark.parametrize("second", [*AGAIN, *MAY_BE_ANOTHER_PART])
@pytest.mark.parametrize("first_drawn", [True, False])
@pytest.mark.parametrize("partner", [True, False])
def test_a_floor_in_two_drawings_is_read_from_both_and_held(second, first_drawn, partner):
    """No drawing is left out on the word of its caption: a finish plan may be of the other half of the floor, and a half left out is missing without a word."""
    caps = ["PROPOSED 3RD FLOOR PLAN", second]
    got = read(*FIRST, ("A-103.00", "3RD FLOOR PLAN", caps if first_drawn else caps[::-1]), *([("M-103.00", "3RD FLOOR MECHANICAL PLAN")] if partner else []))
    assert not refused(got) and counted(got)[("A", "3")] == 1 and counted(got)[("M", "3")] == int(partner)
    assert held(got) == [("A-103.00", ["3"])] and as_it_is(got)


@pytest.mark.parametrize("pair", [("3RD FLOOR PLAN - OPTION A", "3RD FLOOR PLAN - OPTION B"), ("3RD FLOOR PLAN", "3RD FLOOR PLAN"), ("3RD FLOOR PLAN", "ENLARGED 3RD FLOOR PLAN"), ("3RD FLOOR PLAN", "3RD FLOOR PARKING LAYOUT"),
                                  ("3RD FLOOR PLAN", "PROPOSED 3RD FLOOR PLAN"), ("3RD FLOOR PLAN", "3RD FLOOR CONSTRUCTION PLAN"), ("3RD FLOOR CONSTRUCTION PLAN", "3RD FLOOR FINISH PLAN"),
                                  ("EXISTING 3RD FLOOR PLAN", "PROPOSED 3RD FLOOR PLAN"), ("3RD FLOOR REFLECTED CEILING PLAN", "3RD FLOOR FINISH PLAN")])
@pytest.mark.parametrize("partner", [True, False])
def test_two_drawings_of_a_floor_that_nobody_can_choose_between_keep_their_count_and_settle_nothing(pair, partner):
    got = read(*FIRST, ("A-103.00", "3RD FLOOR PLAN", list(pair)), *([("M-103.00", "3RD FLOOR MECHANICAL PLAN")] if partner else []))
    assert counted(got)[("A", "3")] == 1 and counted(got)[("M", "3")] == int(partner) and not refused(got) and not got[1].get("not_apart")
    assert held(got) == [("A-103.00", ["3"])] and as_it_is(got)


def read_page(title, page):
    alone, paired, _ = GP.resolve_arch_only(D.pair_plan_sheets([row("A-101.00", title, 1)]), GP.masked(lambda _p: page))
    return [f for _p, f, _on in paired["drawn_twice"]]


@pytest.mark.parametrize("no_scale", [(1,), (0,), (0, 1)])
@pytest.mark.parametrize("second", ["1ST FLOOR REFLECTED CEILING PLAN", "REFLECTED CEILING PLAN", "1ST FLOOR PLAN", "PARTITION PLAN", "R.C.P."])
def test_a_second_drawing_is_seen_by_its_caption_when_no_scale_is_printed_under_it(no_scale, second):
    assert read_page("1ST FLOOR PLAN", drawn("1ST FLOOR PLAN", second, no_scale=no_scale)) == [["1"]]


@pytest.mark.parametrize("line", ["SEE 1ST FLOOR PLAN FOR DIMENSIONS", "1ST FLOOR PLAN NOTES", "KEY PLAN", "TYPICAL BATHROOM PLAN", "2ND FLOOR PLAN", "ALL WORK ON THE 1ST FLOOR PLAN SHALL BE VERIFIED"])
def test_a_line_that_is_no_caption_of_the_floor_holds_nothing(line):
    assert not read_page("1ST FLOOR PLAN", drawn("1ST FLOOR PLAN", line, no_scale=(1,)))


def test_the_name_in_the_title_block_and_a_line_in_the_notes_are_no_captions():
    """one plan with its caption; the sheet's own name stands under it again and in the notes, and no second drawing is there"""
    for scale in ((), (0,)):
        pg = drawn("1ST FLOOR PLAN", no_scale=scale)
        for x, y in ((210, 1040), (1300, 900), (1300, 400)):
            pg.words("1ST FLOOR PLAN", x, y)
        assert not read_page("1ST FLOOR PLAN", pg)


@pytest.mark.parametrize("first,second,twice", [
    *((("1ST FLOOR PLAN", t, True)) for t in ("CONSTRUCTION PLAN", "PARTITION PLAN", "LEVEL 1 PLAN", "R.C.P.", "1ST FLOOR PLAN WITH LEGEND", "1ST FLOOR NOTES AND PLAN", "PLAN - NORTH WING", "APARTMENT 1A PLAN", "AREA A PLAN", "PLAN - NORTH AREA", "FURNITURE PLAN", "GROUND FLOOR PLAN")),
    ("CONSTRUCTION PLAN", "REFLECTED CEILING PLAN", True), ("PROPOSED PLAN", "EXISTING PLAN", True),
    *((("1ST FLOOR PLAN", t, False)) for t in ("KEY PLAN", "SITE PLAN", "PLOT PLAN", "ROOF PLAN", "CELLAR FLOOR PLAN", "2ND FLOOR PLAN", "LEVEL 2 PLAN", "ENLARGED BATHROOM PLAN", "TYPICAL BATHROOM PLAN", "STAIR A PLAN", "ELEVATOR PIT PLAN",
                                               "1ST FLOOR STAIR DETAIL", "PARTITION TYPES", "FLOOR FINISH SCHEDULE", "WALL SECTION AT 1ST FLOOR", "ZONING LOT PLAN", "TYPICAL KITCHEN LAYOUT", "STREET TREE PLAN", "MEZZANINE PLAN",
                                               "1ST FLOOR MEZZANINE PLAN", "1ST FLOOR PLAN LEGEND", "GENERAL NOTES", "AREA PLAN"))])
def test_on_a_sheet_of_one_floor_a_plan_of_it_need_not_name_it(first, second, twice):
    assert read_page("1ST FLOOR PLAN", drawn(first, second)) == ([["1"]] if twice else [])


def test_the_walls_of_a_sheet_that_is_no_floors_plan_are_held_too():
    """(titled OPTION A, it is not used as the floor's plan, and its walls are read all the same)"""
    got = read(*FIRST, ("A-103.00", "3RD FLOOR PLAN - OPTION A", ["3RD FLOOR PLAN - OPTION A", "3RD FLOOR PLAN - OPTION B"]))
    assert "A-103.00" in refused(got) and held(got) == [("A-103.00", ["3"])]
    got = read(*FIRST, ("A-103.00", "3RD FLOOR PLAN - OPTION A"))
    assert "A-103.00" in refused(got) and not held(got)


def one_drawing(*captions):
    """a sheet whose drawings run into each other, so that they are read as one"""
    pg = drawn(captions[0], wide=1500, high=405)
    for k, text in enumerate(captions[1:], 1):
        pg.words(text, 210 + 500 * k, 750)
        pg.words("SCALE: 1/8\" = 1'-0\"", 210 + 500 * k, 765)
    return pg


@pytest.mark.parametrize("captions,floors", [(["1ST FLOOR PLAN", "1ST FLOOR PARKING LAYOUT"], ["1"]), (["1ST FLOOR", "1ST FLOOR PARKING"], ["1"]), (["1ST FLOOR PLAN", "1ST FLOOR LOBBY SECTION"], None),
                                             (["1ST FLOOR PLAN", "STAIR A PLAN"], None), (["1ST FLOOR PLAN - TOWER A", "1ST FLOOR PLAN - TOWER B"], ["1"])])
def test_a_part_drawn_again_that_is_not_told_apart_is_held(monkeypatch, captions, floors):
    sheet = one_drawing(*captions)
    alone, paired, _ = GP.resolve_arch_only(D.pair_plan_sheets([row("A-101.00", "1ST FLOOR PLAN", 1)]), GP.masked(lambda p: sheet))
    assert len(alone) == 1 and alone[0]["sheet_number"] == "A-101.00" and not paired["refused"]
    assert [f for _p, f, _on in paired["drawn_twice"]] == ([floors] if floors else [])


@pytest.mark.parametrize("pair,twice", [(("3RD FLOOR PLAN - TOWER A", "3RD FLOOR PLAN - TOWER B"), True), (("3RD FLOOR PLAN EAST", "3RD FLOOR PLAN WEST"), True), (("3RD FLOOR PLAN", "TYPICAL STAIR SECTION"), False),
                                        (("3RD FLOOR PLAN", "SITE PLAN"), False), (("3RD FLOOR PLAN", "3RD FLOOR BATHROOM ELEVATIONS"), False)])
def test_two_parts_of_a_floor_are_both_read_and_held_and_another_kind_of_drawing_is_no_part(pair, twice):
    got = read(*FIRST, ("A-103.00", "3RD FLOOR PLAN", list(pair)), ("M-103.00", "3RD FLOOR MECHANICAL PLAN"))
    a, _m = next(p for p in got[1]["pairs"] if p[0]["sheet_number"] == "A-103.00")
    assert not a.get("viewport_bbox") and not refused(got) and held(got) == ([("A-103.00", ["3"])] if twice else [])


def test_a_roof_beside_the_roof_with_its_bulkhead_is_two_places():
    for partner in ([], [("M-105.00", "ROOF MECHANICAL PLAN")]):
        got = read(*FIRST, ("A-105.00", "ROOF AND BULKHEAD PLAN", ["ROOF PLAN", "ROOF AND BULKHEAD PLAN"]), *partner)
        assert not held(got)


def test_a_typical_floor_beside_its_ceiling_plan():
    for more in ([], [("M-103.00", "TYPICAL 3RD-7TH FLOOR MECHANICAL PLAN")]):
        got = read(*FIRST, ("A-103.00", "TYPICAL 3RD-7TH FLOOR PLAN", ["TYPICAL 3RD-7TH FLOOR PLAN", "TYPICAL 3RD-7TH FLOOR REFLECTED CEILING PLAN"]), *more)
        assert not refused(got) and {f for (t, f), n in counted(got).items() if t == "A" and n == 1} == set("134567")
        q = next(x for x in [*got[0], *(a for a, _m in got[1]["pairs"])] if "103" in x["sheet_number"])
        assert q["typical_levels"] == list("34567") and as_it_is(got) and held(got) == [("A-103.00", list("34567"))]


def test_two_floors_each_with_its_ceiling_plan():
    got = read(*FIRST, ("A-103.00", "3RD & 4TH FLOOR PLANS", ["3RD FLOOR PLAN", "4TH FLOOR PLAN", "3RD FLOOR REFLECTED CEILING PLAN"]))
    assert not refused(got) and counted(got) == {("A", "1"): 1, ("M", "1"): 1, ("A", "3"): 1, ("A", "4"): 1}
    assert held(got) == [("A-103.00", ["3"])] and got[1]["drawn_twice"][0][2] == ["3", "4"]
    # the third floor is read from both its drawings, and the fourth from its own alone
    by = {q["sheet_reading"]["level"]: q for q in got[0] if "103" in q["sheet_number"]}
    left = [min(v["viewport_bbox"][0] for v in by.values())]
    assert len(by["3"]["viewport_others"]) == 1 and len(by["4"]["viewport_others"]) == 2 and left[0] == by["3"]["viewport_bbox"][0]


def test_a_mechanical_sheet_that_shows_its_floor_twice_settles_nothing():
    for a in ([], [("A-103.00", "3RD FLOOR PLAN")]):
        got = read(*FIRST, *a, ("M-103.00", "3RD FLOOR MECHANICAL PLANS", ["3RD FLOOR DUCT PLAN", "3RD FLOOR PIPING PLAN"]))
        assert counted(got)[("M", "3")] == 1 and not refused(got) and held(got) == [("M-103.00", ["3"])] and counted(got)[("A", "3")] == len(a)


def a_line(trade, tag, qty, sheets, *, unit="ea", level="", **k):
    from lib import plan_takeoff_export as E
    return E.Line(trade, {"Doors & windows": "DOOR SCHEDULE", "Equipment": "FAN SCHEDULE"}.get(trade, trade), tag, "Floor" if level else "Building", level, qty, unit, "DOB Filed", sheets, "", "", "", **k)


def test_the_lines_of_such_a_sheet_keep_their_number_and_say_why_they_are_open():
    from lib import plan_takeoff_export as E, plan_takeoff_plain as P
    lines = [a_line("Doors & windows", "D1", 5, "A-101.00, A-102.00"), a_line("Doors & windows", "D1", 3, "A-101.00", level="1ST FLOOR PLAN"), a_line("Doors & windows", "D1", 2, "A-102.00", level="2ND FLOOR PLAN"),
             a_line("Doors & windows", "D2", 4, "A-102.00"), a_line("Doors & windows", "D2", 4, "A-102.00", level="2ND FLOOR PLAN"),
             a_line("Equipment", "EF-1", 2, "A-101.00, M-101.00"), a_line("Equipment", "EF-1", 2, "A-101.00, M-101.00", level="1ST FLOOR PLAN")]
    item = lambda sheet: {"kind": H.SHEET_NOT_READ, "sheet": sheet, "track": "filed", "subject": f"{I.TWICE} SET.pdf p1", "detail": f"{sheet}: {I.drawn_twice(['1'])}", "floors": ["1"]}      # noqa: E731
    say = "Two drawings of the 1st floor are on this sheet, and if they show the same part, some of these are counted twice"
    rows = lambda *sheets: {r.what.split(" ")[0]: r for r in P.plain(E.Takeoff(lines, [], not_read=H.unread_list([item(s) for s in sheets]))).rows}      # noqa: E731
    before, a, m = rows(), rows("A-101.00"), rows("M-101.00")
    assert all(r.checked for r in before.values()) and len(before) == 3, before
    for got, open_ in ((a, {"D1"}), (m, {"EF-1"})):
        assert {k for k, r in got.items() if not r.checked} == open_
        for k in open_:
            r = got[k]
            assert r.qty == before[k].qty and say in r.checked_text and "counted so far, not settled" in r.checked_text and "at least" not in r.checked_text.lower()
            assert P.floor_cells(r, ["1", "2"])[0].endswith("so far, not settled")
    assert P.floor_cells(a["D1"], ["1", "2"])[1] == 2        # (the floor that is drawn once stands)
    none = P.Item("filed", "Doors and windows", "D9 door", None, "each", False, "Not counted for the whole building - the roof not read", (("1", 1), ("2", 4)), not_counted=("Roof",))
    got = P._drawn_twice([none], H.unread_list([item("A-101.00")]))[0][0]
    assert P.floor_cells(got, ["1", "2"]) == ["1 so far, not settled", 4, P.NOT_COUNTED_CELL] and got.why.startswith(none.why) and say in got.why
    both = P.plain(E.Takeoff(lines, [], not_read=H.unread_list([item("A-101.00"), dict(item("A-102.00"), subject=f"{I.TWICE} SET.pdf p2", floors=["2"])]))).rows
    d1 = next(r for r in both if r.what.startswith("D1"))
    assert "Two drawings of each of floors 1 and 2 are on these sheets, and if they show the same part, some" in d1.checked_text and "(sheets A-101.00 and A-102.00)" in d1.checked_text and d1.qty == 5


@pytest.mark.parametrize("marks", [("WH-1", "WH-2"), ("WH-1", "WH-2", "WH-3")])
def test_a_mark_that_is_not_settled_is_not_settled_in_whatever_order_it_is_asked_about(marks):
    """(the marks of a question are gone through one by one: after an ordinary one, a mark drawn twice got the take-off's number as well)"""
    from lib import plan_chat_counts as cc
    from lib.plan_floor_once import DRAWN_TWICE
    from tests import test_count_questions as Q, test_two_drawing_tracks as T

    def named(x, mark):
        return {k: named(v, mark) for k, v in x.items()} if isinstance(x, dict) else [named(v, mark) for v in x] if isinstance(x, list) else x.replace("WH-1", mark) if isinstance(x, str) else x

    for twice in marks:
        rows = Q.rows_of("filed", "100", [(200 + 300 * n, y) for n in range(len(marks)) for y in (200, 500)])
        mine = [k for k, r in enumerate(rows) if r.get("label")]
        assert len(mine) == 2 * len(marks)
        for n, k in enumerate(mine):
            rows[k] = named(rows[k], marks[n // 2])
            rows[k]["payload"].update({"tag_printed": True, **({DRAWN_TWICE: I.drawn_twice(["1"], "sheet M-100.00")} if marks[n // 2] == twice else {})})
        rows = T._numbered(rows)
        pages = sorted({r["page_id"] for r in rows})
        recs = [*rows, Q.census("family", pages, len(rows), "filed", family=Q.FAM, tags=list(marks), qty={m: "7" for m in marks}), Q.census("refusals", pages, 0, "filed")]
        for subject in ("wall heaters", " and ".join(marks), " and ".join(marks[::-1])):
            assert [r["mark"] for r in cc.not_settled(recs, subject)] == [twice]
            others = [r["mark"] for r in [*cc.settled(recs, None, {}, subject), *cc.at_least(recs, subject), *cc.also_printed(recs, subject)]]
            assert sorted(others) == sorted(set(marks) - {twice}), (subject, twice, others)


def test_a_mark_that_is_not_settled_in_one_schedule_is_not_called_at_least_from_another(monkeypatch):
    from lib import plan_chat_counts as cc
    from tests import test_the_assistant_says_the_takeoffs_count as A
    assert [r["mark"] for r in cc.at_least(A.lowest(), "WH-1")] == ["WH-1"]
    monkeypatch.setattr(cc, "not_settled", lambda _rows, _subject: [{"mark": "WH-1"}])
    assert not cc.at_least(A.lowest(), "WH-1")


def test_a_long_caption_is_read_at_once():
    """(a caption of many apartments and one unknown word was tried in every way it can be cut into words: no end in sight at eight of them)"""
    import time
    named = "PLAN OF " + " ".join(f"APT {n} UNIT" for n in range(30))
    start = time.monotonic()
    assert R.drawn_again(["1"], [], ["1ST FLOOR PLAN", named])[0] == ["1"] and not R.drawn_again(["1"], [], ["1ST FLOOR PLAN", named + " ZEBRA"])[0]
    assert time.monotonic() - start < 2


def test_the_3d_says_that_a_floor_stands_in_it_with_both_drawings():
    """(it drew 16 doors for 8, and its list of what is missing named the sheet as one that is not shown, or said nothing)"""
    item = {"kind": H.SHEET_NOT_READ, "sheet": "A-101.00", "track": "filed", "subject": f"{I.TWICE} SET.pdf p1", "detail": f"A-101.00: {I.drawn_twice(['1'])}", "floors": ["1"]}
    was = {"status": "ready", "reason": None, "tracks": [{"track": "filed", "refused": [], "typical": ["Floors 5, 6 share one plan."]}, {"track": "post_co", "refused": []}]}
    got = H.add_to_model(was, [item])
    assert got["tracks"][0] == {"track": "filed", "refused": [], "typical": ["Floors 5, 6 share one plan.", "Sheet A-101.00: Two drawings of the 1st floor are on this sheet, "
                                                                             "and if they show the same part, it is shown twice here."]}
    assert got["tracks"][1] == was["tracks"][1] and "not_read" not in got and was["tracks"][0]["typical"] == ["Floors 5, 6 share one plan."]
    unread = dict(item, sheet="A-102.00", subject="walls SET.pdf p2", detail="A-102.00: its walls could not be read")
    both = H.add_to_model(was, [item, unread])
    assert len(both["tracks"][0]["typical"]) == 2 and [r["what"] for r in both["tracks"][0]["refused"]] == ["A-102.00"] == [r["what"] for r in both["not_read"]]
    none = {"status": "not_ready", "reason": "no plans", "tracks": []}
    assert H.add_to_model(none, [item]) == none


def test_every_floor_of_such_a_sheet_is_held():
    """(a sheet of floors 1 and 2 with the first drawn twice: the line says which floor is there twice, and the second floor's number is not settled either)"""
    from lib import plan_takeoff_export as E, plan_takeoff_plain as P
    lines = [a_line("Doors & windows", "D1", 9, "A-101.00, A-103.00"), *(a_line("Doors & windows", "D1", n, s, level=f) for n, s, f in ((3, "A-101.00", "1ST FLOOR PLAN"), (2, "A-101.00", "2ND FLOOR PLAN"), (4, "A-103.00", "3RD FLOOR PLAN"))),
             a_line("Doors & windows", "D2", 2, "A-101.00"), a_line("Doors & windows", "D2", 2, "A-101.00", level="2ND FLOOR PLAN")]
    failure = {"sheet": "A-101.00", "file_name": "SET.pdf", "page_number": 9, "step": I.TWICE, "floors": ["1"], "on": ["1", "2"], "why": f"A-101.00: {I.drawn_twice(['1'])}"}
    rows = {r.what.split(" ")[0]: r for r in P.plain(E.Takeoff(lines, [], not_read=H.unread_list(H.sheets_not_read({"filed": {"sheet_failures": [failure]}})))).rows}
    assert P.floor_cells(rows["D1"], ["1", "2", "3"])[:3] == ["3 so far, not settled", "2 so far, not settled", 4]
    assert not rows["D2"].checked and rows["D2"].qty == 2 and "Two drawings of the 1st floor are on this sheet" in rows["D2"].checked_text


def test_the_first_page_the_details_and_the_assistant_say_the_same_of_every_line_of_such_a_sheet(monkeypatch):
    """One sheet of the 1st and 2nd floor with the 1st drawn twice, and the roof on a sheet of its own: one set of rows, given three ways."""
    import io
    import openpyxl
    from lib import plan_takeoff_export as E, plan_takeoff_plain as P
    from tests import test_count_questions as Q, test_the_assistant_says_the_takeoffs_count as A, test_two_drawing_tracks as T
    monkeypatch.setitem(Q.TITLES, "102", "SECOND FLOOR HVAC PLANS")
    first, second, roof = Q.rows_of("filed", "100", [(200, 200), (500, 200), (200, 500)]), Q.rows_of("filed", "102", [(900, 300), (900, 600)]), Q.rows_of("filed", "105", [(300, 300)])
    for r in second:
        r.update(page_id=first[0]["page_id"], page_number=1, sheet_number="M-100.00 [level 2]")
    for r in first:
        r.update(sheet_number="M-100.00 [level 1]")
    sheet = {"page_id": first[0]["page_id"], "file_id": "f-mh", "file_name": "MECH.pdf", "page_number": 1, "sheet_number": "M-100.00"}

    def three(twice):
        rows = T._numbered(copy.deepcopy([*first, *second, *roof]))
        GP.mark_drawn_twice(rows, twice)
        pages = sorted({r["page_id"] for r in rows})
        recs = [*rows, Q.census("family", pages, len(rows), "filed", family=Q.FAM, tags=["WH-1"], qty={"WH-1": "6"}), Q.census("refusals", pages, 0, "filed")]
        for r in rows:
            r["payload"]["tag_printed"] = True
        failures = [{"sheet": p["sheet_number"], "file_name": "MECH.pdf", "page_number": 1, "step": I.TWICE, "floors": f, "on": on, "why": f"{p['sheet_number']}: {I.drawn_twice(f)}"} for p, f, on in twice]
        tk = E.build(recs, [], {}, not_read=H.unread_list(H.sheets_not_read({"filed": {"sheet_failures": failures}})))
        item = next(r for r in P.plain(tk).rows if "WH-1" in r.what)
        page = dict(zip(("1", "2", "roof"), P.floor_cells(item, ["1", "2", "Roof"])))
        ws = next(w for w in openpyxl.load_workbook(io.BytesIO(E.write(tk))) if w.title == E.details("Equipment"))
        lines = [dict(zip([c.value for c in ws[4]], r)) for r in ws.iter_rows(min_row=5, values_only=True)]
        chat = A.Chat(recs)
        return item, page, [ln for ln in lines if "WH-1" in " ".join(map(str, ln.values()))], chat, chat.ask("WH-1")

    item, page, lines, chat, shown = three([])
    assert item.checked and item.qty == 6 and list(page.values()) == [3, 2, 1] and not any("not settled" in str(ln) for ln in lines)
    assert "not settled" not in shown and "no settled number" not in shown and chat.sent("There are 6 WH-1.")[1] == "grounded"

    item, page, lines, chat, shown = three([(sheet, ["1"], ["1", "2"])])
    say = "wo drawings of the 1st floor are on"
    assert not item.checked and item.qty == 6 and say in item.checked_text and page == {"1": "3 so far, not settled", "2": "2 so far, not settled", "roof": 1}
    of = lambda words: [ln for ln in lines if words in str(ln).upper()]      # noqa: E731
    for its in (of("FIRST FLOOR"), of("SECOND FLOOR"), of("'BUILDING'")):
        assert len(its) == 1 and "not settled" in str(its[0]) and say in str(its[0]), lines
    assert len(of("ROOF")) == 1 and "not settled" not in str(of("ROOF")[0]), lines
    assert "WH-1: no settled number" in shown and say in shown
    for text in ("There are 6 WH-1.", "WH-1: at least 6.", "The first floor has 3 WH-1.", "The second floor has 2 WH-1."):
        assert chat.sent(text)[1] != "grounded", text


def test_a_total_is_held_as_its_own_lines_are():
    import io
    import openpyxl
    from lib import plan_takeoff_export as E, plan_takeoff_trades as TT
    line = lambda item, sheet: TT.TLine(**{**dict.fromkeys(TT.TLine._fields, ""), **TT.TLine._field_defaults, "trade": TT.WALLS, "item": item, "sheet": sheet, "track": "filed", "qty": 10.0, "unit": "LF"})      # noqa: E731
    totals = [TT.Total(TT.WALLS, item, "length", "filed", 10.0, "LF", 1, "") for item in ("P1", "P2")]
    tk = E.Takeoff([], [], trades=TT.Result([line("P1", "A-101.00"), line("P2", "A-102.00")], [], totals, []),
                   not_read=H.unread_list(H.sheets_not_read({"filed": {"sheet_failures": [{"sheet": "A-101.00", "file_name": "SET.pdf", "page_number": 9, "step": I.TWICE, "floors": ["1"], "why": I.drawn_twice(["1"])}]}})))
    ws = openpyxl.load_workbook(io.BytesIO(E.write(tk)))[E.details(E.TOTALS_SHEET)]
    said = {r[1]: str(r) for r in ws.iter_rows(min_row=5, values_only=True)}
    assert "not settled" in said["P1"] and "wo drawings of the 1st floor" in said["P1"] and "not settled" not in said["P2"]


def test_the_pass_writes_the_sheet_and_its_floors_for_the_takeoff():
    item = H.sheets_not_read({"filed": {"sheet_failures": [{"sheet": "A-101.00", "file_name": "SET.pdf", "page_number": 9, "step": I.TWICE, "floors": ["1"], "why": f"A-101.00: {I.drawn_twice(['1'])}"}]}})
    assert H.unread_list(item)[0]["floors"] == ["1"] and H.unread_list(item)[0]["step"] == I.TWICE
    assert [I.drawn_twice(f).split(" are ")[0] for f in (["3"], ["3", "4"], ["roof"])] == ["two drawings of the 3rd floor", "two drawings of each of floors 3 and 4", "two drawings of the roof"]


# ── what a person is given of such a line, wherever he reads it ─────────────

def a_takeoff(*, twice=(), lines=()):
    from lib import plan_takeoff_export as E
    lines = list(lines) or [a_line("Doors & windows", "D1", 5, "A-101.00, A-102.00"), a_line("Doors & windows", "D1", 3, "A-101.00", level="1ST FLOOR PLAN"),
                            a_line("Doors & windows", "D1", 2, "A-102.00", level="2ND FLOOR PLAN")]
    item = lambda step, sheet, f, why: {"kind": H.SHEET_NOT_READ, "sheet": sheet, "track": "filed", "subject": f"{step} SET.pdf p1", "detail": f"{sheet}: {why}", "floors": [f]}      # noqa: E731
    return E.Takeoff(lines, [], not_read=H.unread_list([item(I.TWICE, s, f, I.drawn_twice([f])) for s, f in twice]))


def test_no_way_out_of_the_app_calls_such_a_number_at_least():
    import io
    import re
    import openpyxl
    from lib import plan_takeoff_export as E, plan_takeoff_pick as K, plan_takeoff_plain as P
    tk = a_takeoff(twice=[("A-101.00", "1")])
    src = K.source(tk)
    assert [(r.qty, r.minimum, r.checked) for r in src.plain.rows] == [(5, False, False)]
    for floors in ((), ("1",), ("1", "2")):
        for r in K.view(K.pick(src, floors=floors))["rows"]:
            assert r["so_far"] and not r["at_least"] and not r["checked"] and "wo drawings of the 1st floor" in r["why"] and "at least" not in r["why"].lower(), r
            # (the screen takes the start away and shows 160 letters of the rest: takeoffPick.js, rowWhy)
            assert re.fullmatch(r"Not finished\. \d+ counted so far, not settled: Two drawings of .{1,120} counted twice \(sheet A-101\.00\)", r["why"]), r["why"]
    other = K.view(K.pick(src, floors=("2",)))["rows"]
    assert [(r["qty"], r["checked"], r.get("so_far")) for r in other] == [(2, True, None)]        # (the floor that is drawn once is settled)
    page = re.sub(r"<[^>]+>", " ", P.html(src.plain))
    legend = [m.start() for m in re.finditer(r"(?i)at least", page) if "that there may be more on it" not in page[m.start():m.start() + 60]]
    assert not legend and "counted so far, not settled" in page and "wo drawings of the 1st floor" in page
    for ws in openpyxl.load_workbook(io.BytesIO(E.write(tk))):
        for cells in ws.iter_rows(values_only=True):
            said = " | ".join(str(c) for c in cells if c is not None)
            assert "at least" not in said.lower() or "that there may be more on it" in said, (ws.title, said)
            if ws.title.startswith("Details") and " D1 " in f" {said} " and "1ST FLOOR" in said:
                assert "not settled" in said and "wo drawings of the 1st floor" in said, (ws.title, said)


def test_the_assistant_gives_no_number_that_may_be_counted_twice():
    from lib import plan_floor_once as FO
    from tests import test_the_assistant_says_the_takeoffs_count as A
    rows = A.proven("7")
    first = {r["page_id"] for r in rows if r.get("record_type") == "glyph"}
    for r in rows:
        if r.get("record_type") == "glyph" and r["page_id"] == sorted(first)[0]:
            r["payload"][FO.DRAWN_TWICE] = I.drawn_twice(["1"])
    c = A.Chat(rows)
    shown = c.ask("WH-1")
    assert "no settled number, because" in shown and "wo drawings of the 1st floor" in shown and "at least" not in shown.split("WH-1: no settled number")[1].split("\n")[0]
    for text in ("WH-1: at least 5.", "There are 5 WH-1.", A.BOTH):
        assert c.sent(text)[1] != "grounded", text
    assert all(FO.DRAWN_TWICE not in r.get("payload", {}) for r in FO.as_counted(rows))


# ── whatever the titles, no sheet is read twice for a floor ─────────────────

def test_no_floor_is_read_twice_whatever_carries_the_number():
    titles = ["1ST FLOOR", "2ND FLOOR", "3RD-5TH FLOOR", "TYPICAL 2ND & 3RD FLOOR", "ROOF", ""]
    for a2, a3, m2, m3 in itertools.product(titles[1:5], titles[2:], titles[1:], titles[2:]):
        sheets = [*FIRST, ("A-102.00", f"{a2} PLAN"), ("A-103.00", f"{a3} PLAN".strip()), ("M-102.00", f"{m2} MECHANICAL PLAN".strip()), ("M-103.00", f"{m3} MECHANICAL PLAN".strip())]
        got = read(*sheets)
        twice = {k: n for k, n in counted(got).items() if n > 1}
        assert not {k for k in twice if k[0] == "A"}, (sheets, twice)
        assert not {k for k in twice if k[0] == "M"} or a_claim(sheets), (sheets, twice)
        ids = [q["page_id"] for q in [*got[0], *(x for p in got[1]["pairs"] for x in p), *got[1]["unpaired_mech"], *(p for p, _w, _r in got[1]["refused"])] if not q.get("viewport_bbox")]
        assert len(ids) == len(set(ids)), sheets


def a_claim(sheets):
    """two mechanical sheets titled for the same one floor: two plans of it (ducts and pipes) are usual, and the schedule's count tells"""
    one = [R.title_levels(t) for n, t, *_ in sheets if n[0] == "M"]
    return any(x == y for x, y in itertools.combinations(one, 2) if x)


# ── what hangs on a sheet of several drawings ───────────────────────────────

BESIDE = ("A-101.00", "1ST AND 2ND FLOOR PLANS", ["1ST FLOOR PLAN", "2ND FLOOR PLAN"])


@pytest.mark.parametrize("step", ["walls", "stairs"])
@pytest.mark.parametrize("partner", [True, False])
def test_the_walls_and_stairs_of_every_floor_on_a_sheet_are_read(monkeypatch, step, partner):
    """(only the first plan of a page was read: the second floor's walls were missing, and the total was final)"""
    from lib import plan_stairs, plan_walls
    pages = {"pg1": drawn(*BESIDE[2]), "pg2": drawn("1ST FLOOR MECHANICAL PLAN")}
    opener = GP.masked(lambda p: pages[p["page_id"]])
    rows = [row(*BESIDE[:2], 1), *([row("M-101.00", "1ST FLOOR MECHANICAL PLAN", 2)] if partner else [])]
    alone, paired, _ = GP.resolve_arch_only(D.pair_plan_sheets(rows), opener)
    plans = [*alone, *(a for a, _m in paired["pairs"])]
    assert len(plans) == 2
    seen = []
    monkeypatch.setattr(plan_walls, "floor_walls", lambda pg, **_k: seen.append(tuple(pg.keep_bbox)) or {"refusal": "not read here"})
    monkeypatch.setattr(plan_stairs, "read_page", lambda pg: seen.append(tuple(pg.keep_bbox)) or {})
    monkeypatch.setattr(plan_stairs, "stair_rows", lambda *_a, **_k: [])
    floors = [{"arch_p": p} for p in plans]
    for _twice in (floors, [*floors, *floors]):           # (and no plan is read twice)
        seen.clear()
        GP.floor_wall_rows(_twice, opener) if step == "walls" else plan_stairs.floor_stair_rows(_twice, opener)
        assert sorted(seen) == sorted(tuple(p["viewport_bbox"]) for p in plans)


@pytest.mark.parametrize("captions,plans", [
    (["3RD FLOOR PLAN"], []),
    (["3RD FLOOR PLAN", "3RD FLOOR REFLECTED CEILING PLAN"], []),
    (["3RD FLOOR REFLECTED CEILING PLAN", "3RD FLOOR PLAN"], []),
    (["1ST FLOOR PLAN", "2ND FLOOR PLAN"], [("1", "1ST FLOOR PLAN"), ("2", "2ND FLOOR PLAN")]),
    (["1ST FLOOR PLAN", "1ST FLOOR REFLECTED CEILING PLAN", "2ND FLOOR PLAN", "2ND FLOOR REFLECTED CEILING PLAN"], [("1", "1ST FLOOR PLAN"), ("2", "2ND FLOOR PLAN")])])
def test_the_3d_opens_the_same_drawing_the_floor_was_read_from(captions, plans):
    from lib import plan_model3d_views as V
    wide = 630 if len(captions) < 3 else 330
    sheet = drawn(*captions, wide=wide)
    assert [(p["level"], p["title"]) for p in V.drawn_on(sheet)] == plans
    title = "1ST AND 2ND FLOOR PLANS" if len(plans) == 2 else "3RD FLOOR PLAN"
    alone, paired, _ = GP.resolve_arch_only(D.pair_plan_sheets([row("A-103.00", title, 1)]), GP.masked(lambda p: sheet))
    assert len(alone) == max(1, len(plans))
    for p in alone:
        v = V.view_of(p["sheet_number"])
        assert (v is None) == (not plans)
        if v:
            its = V.Views(lambda _p: sheet)(p)
            assert (tuple(its.keep_bbox), sorted(map(tuple, its._others))) == (tuple(p["viewport_bbox"]), sorted(map(tuple, p["viewport_others"])))


# ── a person's answers ──────────────────────────────────────────────────────

@pytest.mark.parametrize("sheets,same", [
    ([("A-103.00", "3RD FLOOR PLAN"), ("M-103.00", "3RD FLOOR MECHANICAL PLAN")], True),
    ([("A-103.00", "TYPICAL 3RD-7TH FLOOR PLAN"), ("M-103.00", "TYPICAL 3RD-7TH FLOOR MECHANICAL PLAN")], True),
    ([("A-103.00", "TYPICAL 3RD-7TH FLOOR PLAN"), ("M-103.00", "3RD FLOOR MECHANICAL PLAN")], True),
    ([("A-103.00", "ROOF AND BULKHEAD PLAN"), ("M-103.00", "ROOF MECHANICAL PLAN")], True),
    ([("A-103.00", "3RD FLOOR PLAN", ["3RD FLOOR PLAN", "3RD FLOOR REFLECTED CEILING PLAN"]), ("M-103.00", "3RD FLOOR MECHANICAL PLAN")], True),
    ([("A-103.00", "3RD AND 4TH FLOOR PLANS", ["3RD FLOOR PLAN", "4TH FLOOR PLAN"]), ("M-103.00", "3RD FLOOR MECHANICAL PLAN")], False)])
def test_an_answer_keeps_its_place_where_the_plan_is_still_one_sheet(sheets, same):
    """An answer hangs on the set, the sheet's number, the page and the place. Sheets that paired by their number keep all four; only a sheet
    now read one drawing at a time has another number behind it, and is asked again (what was counted on it was wrong)."""
    from lib import plan_sheet_check, plan_spot_questions as Q
    ids = lambda number: (plan_sheet_check.check_id("p", "filed", number, Q.page_hash("h", 1)), Q.group_id("p", "filed", number, "D1", Q.page_hash("h", 1)))      # noqa: E731
    alone, paired = read(*sheets)
    mine = [q for q in [*alone, *(a for a, _m in paired["pairs"])] if q["page_id"] == "pg1"]
    assert mine and all((ids(q["sheet_number"]) == ids("A-103.00")) == same for q in mine)
