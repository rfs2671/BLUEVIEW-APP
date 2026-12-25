"""A level that two whole-floor plans of one trade both print is contested, whatever the level: the order of the numbers settles it or both are
refused, and no sheet is ever paired with another floor's plan for a copied title. Invented sheet lists only."""
import itertools
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_sheet_kind as K  # noqa: E402
from lib import plan_stacks as SK  # noqa: E402
from lib import plan_structural as ST  # noqa: E402

LOW, HIGH = ("SUBCELLAR", "CELLAR", "BASEMENT"), ("ROOF", "BULKHEAD")


def nth(n):
    return f"{n}{'TH' if 10 <= n % 100 <= 20 else {1: 'ST', 2: 'ND', 3: 'RD'}.get(n % 10, 'TH')}"


def words(x):
    return f"{nth(x)} FLOOR" if isinstance(x, int) else x if isinstance(x, str) else f"{nth(x[0])}-{nth(x[-1])} FLOOR"


def pg(number, title, x=None):
    return {"sheet_number": number, "sheet_title": title, "page_id": number, "file_id": number[0], "file_name": number[0], "page_number": 1, "track": "t", "x": x}


def series(letter, first, levels, word=""):
    return [pg(f"{letter}-{first + i}.00", f"{words(x)} {word}PLAN", x) for i, x in enumerate(levels)]


def pairs(sheets, arch):
    """([(sheet, plan)], {sheet number: why}) of the trade's own pairing."""
    if sheets[0]["sheet_number"][0] == "P":
        got = SK.pair_by_title_level(sheets, arch)
        return [(p, a) for p, a, _o in got["pairs"]], {p["sheet_number"]: w for p, w in got["refused"]}
    pages = arch + sheets
    got = ST.pair_by_level(pages, series=ST.plan_series(pages, "S"), arch_series=ST.plan_series(pages, "A"))
    return [(q["s"], q["a"]) for q in got["pairs"]], {r["page"]["sheet_number"]: r["reason"] for r in got["refused"]}


def floors(x):
    return set(x) if isinstance(x, (tuple, list)) else {x}


def wrong(got):
    return [(p["sheet_number"], a["sheet_number"]) for p, a in got if not floors(p["x"]) & floors(a["x"])]


BUILDINGS = [[*low, *range(1, 3), *mezz, *range(3, top + 1), *high] for top, low, mezz, high in (
    (1, (), (), ("ROOF",)), (2, ("CELLAR",), (), ()), (3, (), (), ()), (3, ("CELLAR",), (), HIGH), (4, (), ("MEZZANINE",), ("ROOF",)), (5, ("CELLAR",), (), ("ROOF",)),
    (6, ("CELLAR", "BASEMENT"), ("MEZZANINE",), HIGH), (12, ("CELLAR",), (), HIGH), (14, (), (), ("ROOF",)))]
TRADES = [("P", 200, "SANITARY "), ("P", 100, "PLUMBING "), ("S", 100, "FRAMING "), ("S", 200, "FRAMING ")]


@pytest.mark.parametrize("levels", BUILDINGS, ids=lambda v: f"{len(v)} sheets")
@pytest.mark.parametrize("trade", TRADES, ids=lambda t: f"{t[0]}-{t[1]}")
def test_a_title_copied_from_the_next_sheet_never_pairs_a_sheet_with_another_floor(levels, trade):
    arch = series("A", 100, levels)
    whole, _why = pairs(series(*trade[:2], levels, trade[2]), arch)
    assert len(whole) == len(levels) and not wrong(whole)
    for i, j in itertools.permutations(range(len(levels)), 2):
        if abs(i - j) != 1:
            continue
        for on_the_architects in (False, True):
            a, mine = series("A", 100, levels), series(*trade[:2], levels, trade[2])
            it = (a if on_the_architects else mine)
            it[i]["sheet_title"] = it[j]["sheet_title"]
            got, why = pairs(mine, a)
            assert not wrong(got), (i, j, on_the_architects, wrong(got))
            used = {p["sheet_number"] for p, _a in got}
            assert used | set(why) == {p["sheet_number"] for p in mine}, "every sheet is used or named"
            if not on_the_architects:
                assert it[i]["sheet_number"] not in used
                both = why[it[i]["sheet_number"]]
                assert all(s["sheet_number"] in both for s in (it[i], it[j])) and "say" in both, both


def test_the_order_of_the_numbers_settles_it_where_one_level_waits_for_a_sheet():
    levels = ["CELLAR", 1, 2, 3, 4, 5, "ROOF"]
    for i, j in ((3, 4), (5, 4), (6, 5), (1, 0), (0, 1), (5, 6)):
        arch, mine = series("A", 100, levels), series("P", 200, levels, "SANITARY ")
        mine[i]["sheet_title"] = mine[j]["sheet_title"]
        got, why = pairs(mine, arch)
        assert {p["sheet_number"] for p, _a in got} == {p["sheet_number"] for k, p in enumerate(mine) if k != i}, (i, j, why)
        assert f"is {K.said_words(K.floors_of(arch[i]['sheet_title']))}, which no other sheet prints" in why[mine[i]["sheet_number"]]


@pytest.mark.parametrize("trade", TRADES[:1] + TRADES[2:3], ids=lambda t: t[0])
def test_a_floor_that_no_sheet_prints_settles_nothing_where_the_numbers_pass_a_sheet_over(trade):
    """1, 2, (no 103), 5, 5: the 4th floor's own sheet may be the one that is not here, and the last title a copy on a floor above."""
    letter, first, word = trade
    for number, settled in ((first + 3, False), (first + 2, True)):
        arch = [pg("A-101.00", "1ST FLOOR PLAN", 1), pg("A-102.00", "2ND FLOOR PLAN", 2), pg("A-103.00", "3RD FLOOR PLAN", 3),
                pg(f"A-{number - first + 102}.00", "5TH FLOOR PLAN", 4 if settled else 5), pg(f"A-{number - first + 103}.00", "5TH FLOOR PLAN", 5 if settled else 6)]
        got, why = pairs(series(letter, first, [1, 2, 3, 5], word), arch)
        assert not wrong(got) and len(got) == (4 if settled else 3), (got, why)
        assert settled or "both say 5TH FLOOR; one title may be wrong" in why[f"{letter}-{first + 3}.00"], why


def test_where_nothing_settles_it_both_are_refused_with_the_plain_reason():
    arch, mine = series("A", 100, [1, 2, 3, 4]), series("P", 200, [4, 4], "SANITARY ")
    got, why = pairs(mine, arch)
    assert got == [] and all("Sheets P-200.00 and P-201.00 both say 4TH FLOOR; one title may be wrong" in w for w in why.values()), why
    # no level waits for a sheet: a second sheet of the same floor, and nothing says which of them is it
    mine = series("P", 200, [1, 2, 3, 3, 4], "SANITARY ")
    got, why = pairs(mine, arch)
    assert {p["sheet_number"] for p, _a in got} == {"P-200.00", "P-201.00", "P-204.00"} and set(why) == {"P-202.00", "P-203.00"}, why


def test_titles_that_slipped_by_one_are_refused_up_to_the_level_no_sheet_prints():
    arch = series("A", 100, [1, 2, 3, 4, 5, 6, "ROOF"])
    mine = series("P", 200, [1, 2, 3, 4, 5, 6, "ROOF"], "SANITARY ")
    for k in (3, 4, 5):                                           # the 4th to 6th floors print 3RD to 5TH
        mine[k]["sheet_title"] = f"{nth(k)} FLOOR SANITARY PLAN"
    got, why = pairs(mine, arch)
    assert not wrong(got) and {"P-202.00", "P-203.00", "P-204.00", "P-205.00"} <= set(why), (wrong(got), why)
    assert {p["sheet_number"] for p, _a in got} == {"P-200.00", "P-201.00", "P-206.00"}


def test_one_slip_anywhere_in_a_set_of_any_shape():
    rng = random.Random(1226)
    settled = cases = 0
    for _k in range(600):
        top = rng.randint(2, 13)
        levels, i = [x for x in LOW if rng.random() < 0.3], 1
        at = rng.randint(1, top) if rng.random() < 0.3 else None
        while i <= top:
            n = 1 if i == 1 or i == at else rng.choice((1, 1, 1, 1, 2, 3))
            run = tuple(range(i, min(i + n, top + 1)))
            levels.append(run[0] if len(run) == 1 else run)
            i += len(run)
            if at in run:
                levels.append("MEZZANINE")
        levels += [x for x in HIGH if rng.random() < 0.7]
        if len(levels) < 3:
            continue
        flat = [f for x in levels for f in (x if isinstance(x, tuple) else (x,))]
        letter, first, word = rng.choice(TRADES)
        own = flat if rng.random() < 0.6 else levels              # one sheet a floor over the typical plan, or the same sheets
        arch, mine = series("A", 100, levels), series(letter, first, own, word)
        got, why = pairs(mine, arch)
        assert not wrong(got) and not why, (levels, why)
        side = arch if rng.random() < 0.4 else mine
        i = rng.randrange(len(side))
        j = i + rng.choice((-1, 1))
        if not 0 <= j < len(side):
            continue
        side[i]["sheet_title"] = side[j]["sheet_title"]
        got, why = pairs(mine, arch)
        assert not wrong(got), (levels, own, side[i]["sheet_number"], side[i]["sheet_title"], wrong(got))
        cases += 1
        settled += side is mine and side[j]["sheet_number"] in {p["sheet_number"] for p, _a in got}
    assert cases > 400 and settled > 150                          # the right one of the two is still used where the numbers bear it out


# -- pairs that are right keep working ------------------------------------------------------------------------------------------------------

FOUR = [1, 2, 3, 4]


@pytest.mark.parametrize("name, mine, n", [
    ("sanitary and water in two series", series("P", 200, FOUR, "PLUMBING ") + series("P", 100, FOUR, "PLUMBING "), 8),
    ("sanitary and water in one series", series("P", 200, FOUR, "SANITARY ") + series("P", 210, FOUR, "WATER "), 8),
    ("a revised sheet", series("P", 200, FOUR, "SANITARY ") + [pg("P-202.01", "3RD FLOOR SANITARY PLAN", 3)], 5),
    ("an enlarged plan", series("P", 200, FOUR, "SANITARY ") + [pg("P-210.00", "ENLARGED 3RD FLOOR SANITARY PLAN", 3), pg("P-211.00", "PARTIAL 3RD FLOOR SANITARY PLAN", 3)], 6),
    ("a typical sheet and a floor of its own", [pg("P-201.00", "1ST FLOOR SANITARY PLAN", 1), pg("P-202.00", "2ND-4TH FLOOR SANITARY PLAN", (2, 3, 4)),
                                                pg("P-203.00", "3RD FLOOR SANITARY PLAN", 3)], 4),
    ("the framing as it is beside the new", series("S", 100, FOUR, "FRAMING ") + [pg("S-110.00", "EXISTING 3RD FLOOR FRAMING PLAN", 3)], 4),
    ("the elevator's bulkhead beside the bulkhead", series("S", 100, [*FOUR, "ROOF", "BULKHEAD"], "FRAMING ") + [
        pg("S-110.00", "ELEVATOR BULKHEAD FRAMING PLAN", "BULKHEAD")], 7)])
def test_two_right_sheets_of_a_floor_are_not_contested(name, mine, n):
    got, why = pairs(mine, series("A", 100, [*FOUR, "ROOF", "BULKHEAD"]))
    assert len(got) == n and not wrong(got) and not any("both say" in w for w in why.values()), (name, why)


# -- every plan of a floor is used, or named ------------------------------------------------------------------------------------------------

def framing(*rows):
    return [pg(n, t) for n, t in rows]


A5 = [pg(f"A-10{i}.00", f"{nth(i)} FLOOR PLAN", i) for i in range(1, 6)] + [pg("A-106.00", "ROOF PLAN", "ROOF")]


@pytest.mark.parametrize("name, sheets, used", [
    ("the roof in the next series", [(f"S-10{i}", f"{nth(i)} FLOOR FRAMING PLAN") for i in range(1, 6)] + [("S-201", "ROOF FRAMING PLAN")], 6),
    ("the floor is the first digit", [(f"S-{i}01", f"{nth(i)} FLOOR FRAMING PLAN") for i in range(1, 6)], 5),
    ("the first floor with the foundations", [("S-101", "1ST FLOOR FRAMING PLAN")] + [(f"S-20{i}", f"{nth(i)} FLOOR FRAMING PLAN") for i in range(2, 6)], 5),
    ("the plans of the bars first", [(f"S-10{i}", f"{nth(i)} FLOOR SLAB REINFORCING PLAN") for i in range(1, 6)]
     + [(f"S-20{i}", f"{nth(i)} FLOOR FRAMING PLAN") for i in range(1, 6)], 5),
    ("a title that is not read, in another series", [(f"S-10{i}", f"{nth(i)} FLOOR FRAMING PLAN") for i in range(1, 6)] + [("S-201", "UPPER ROOF FRAMING PLAN")], 5)])
def test_every_framing_plan_ends_paired_or_named(name, sheets, used):
    mine = framing(*sheets)
    got, why = pairs(mine, A5)
    assert len(got) == used and all(p["sheet_title"].split(" FR")[0] in a["sheet_title"] for p, a in got), (name, why)
    assert {p["sheet_number"] for p, _a in got} | set(why) == {p["sheet_number"] for p in mine}, (name, why)
    if "bars" in name:
        assert all(n.startswith("S-20") for n in (p["sheet_number"] for p, _a in got)) and "S-203 is the plan of floor 3" in why["S-103"], why


def test_a_copied_title_across_two_series_that_share_the_building_is_contested_too():
    mine = framing(("S-101", "1ST FLOOR FRAMING PLAN"), ("S-201", "1ST FLOOR FRAMING PLAN"), ("S-301", "3RD FLOOR FRAMING PLAN"), ("S-401", "4TH FLOOR FRAMING PLAN"))
    got, why = pairs(mine, A5)
    assert {(p["sheet_number"], a["sheet_number"]) for p, a in got} == {("S-101", "A-101.00"), ("S-301", "A-103.00"), ("S-401", "A-104.00")} and "S-201" in why, why
